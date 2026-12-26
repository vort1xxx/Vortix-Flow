import os
import copy
import re
import json
import time
import shutil
import zipfile
import rarfile
from datetime import datetime
from logging import getLogger

from settings import DATA, SettingsFile, Settings as sett, restore_config, set_json
from data import DATA as DATA_FILES, DataFile, Data as bot_data
from core.autobump_groups.logic import DEFAULT_CONFIG as GROUPS_DEFAULT, validate_config as validate_groups
from core.autobump_groups.storage import LOCK as GROUPS_LOCK


logger = getLogger("universal.configs")

TEMP_DIR = "temp"
CONFIGS_TEMP_DIR = os.path.join(TEMP_DIR, "configs")
BACKUPS_DIR = "bot_settings/backups"
BACKUP_PREFIX = "backup_"
BACKUP_COOLDOWN = 60
MAX_BACKUPS = 5
MAX_IMPORT_SIZE = 10 * 1024 * 1024
MAX_MEMBER_SIZE = 5 * 1024 * 1024
EXPORT_ALL_NAME = "Конфиг Playerok Universal.zip"
EXPORT_FULL_NAME = "Конфиг и данные Playerok Universal.zip"
EXPORT_COMPLETE_NAME = "Полный экспорт Playerok Universal.zip"
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FULL_EXPORT_DIRS = ("modules", "modules_off", "modules_clients", "bot_data", "bot_settings")
SUPPORTED_EXTENSIONS = (".json", ".zip", ".rar")
# Core groups have their own validating storage rather than Settings.DATA.
GROUPS_CONFIG = SettingsFile("autobump_groups", "bot_settings/autobump_groups.json", False, GROUPS_DEFAULT)
GROUPS_LEGACY = "modules/autobump_groups/module_settings/config.json"

SECRET_PATHS = [
    ("playerok", "api", "cookies"),
    ("playerok", "api", "user_agent"),
    ("playerok", "api", "proxy"),
    ("telegram", "api", "token"),
    ("telegram", "api", "proxy"),
    ("telegram", "api", "custom_api_url"),
    ("telegram", "bot", "password")
]
KEEP_ALWAYS = [
    ("playerok", "api", "api_key"),
    ("playerok", "api", "api_account_id"),
    ("telegram", "bot", "signed_users")
]


def _all_files(with_data: bool = True) -> list[SettingsFile | DataFile]:
    return list(DATA) + [GROUPS_CONFIG] + (list(DATA_FILES) if with_data else [])


def _is_data(file: SettingsFile | DataFile) -> bool:
    return isinstance(file, DataFile)


def _groups_source():
    """Find source without creating defaults or following an external symlink."""
    for relative in (GROUPS_CONFIG.path, GROUPS_LEGACY):
        source = os.path.join(PROJECT_DIR, relative)
        # Reject symlinks/junctions for the entire relative path.
        current = PROJECT_DIR
        blocked = False
        for part in relative.split("/"):
            current = os.path.join(current, part)
            if os.path.islink(current) or getattr(os.path, "isjunction", lambda _: False)(current):
                blocked = True
                break
        if not blocked and os.path.isfile(source):
            return source
    return None


def _read_groups():
    with GROUPS_LOCK:
        source = _groups_source()
        if source is None:
            return None
        with open(source, encoding="utf-8-sig") as file:
            return validate_groups(json.load(file))


def _read_file(file: SettingsFile | DataFile):
    if file.name == GROUPS_CONFIG.name:
        return _read_groups()
    return bot_data.get(file.name) if _is_data(file) else sett.get(file.name)


def _write_file(file: SettingsFile | DataFile, new: dict | list):
    # пишем через set_json, а не через Settings.set / Data.set: те глотают исключения,
    # и импорт отчитался бы «применено» там, где файл на диск не лёг
    if file.name == GROUPS_CONFIG.name:
        with GROUPS_LOCK:
            path = os.path.join(PROJECT_DIR, GROUPS_CONFIG.path)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            set_json(path, new)
        return
    os.makedirs(os.path.dirname(file.path), exist_ok=True)
    set_json(file.path, new)


def _file_by_name(name: str, with_data: bool = True) -> SettingsFile | DataFile | None:
    try: return [file for file in _all_files(with_data) if file.name == name][0]
    except: return None


def _file_by_json_name(json_name: str, with_data: bool = True) -> SettingsFile | DataFile | None:
    try:
        return [
            file for file in _all_files(with_data)
            if os.path.basename(file.path).lower() == json_name.lower()
        ][0]
    except: return None


def _file_by_member_name(member_name: str) -> SettingsFile | DataFile | None:
    # A full export contains module config.json/messages.json too. They must
    # never be interpreted as the main bot's files by the settings importer.
    parts = member_name.replace("\\", "/").split("/")
    # Only the exact historical groups location is recognized; other modules'
    # generic config.json files are never imported as the main settings.
    if "/".join(parts[-4:]).lower() == GROUPS_LEGACY:
        return GROUPS_CONFIG
    module_dirs = {"modules", "modules_off", "modules_clients", "module_settings", "module_data"}
    if any(part.lower() in module_dirs for part in parts[:-1]):
        return None
    return _file_by_json_name(parts[-1])


def _get_by_path(data: dict, path: tuple):
    current = data
    for key in path:
        if not isinstance(current, dict) or key not in current:
            return None, False
        current = current[key]
    return current, True


def _set_by_path(data: dict, path: tuple, value):
    current = data
    for key in path[:-1]:
        if not isinstance(current.get(key), dict):
            current[key] = {}
        current = current[key]
    current[path[-1]] = value


def _open_archive(path: str):
    try:
        if path.lower().endswith(".zip"):
            return zipfile.ZipFile(path)
        return rarfile.RarFile(path)
    except Exception:
        # сырое исключение библиотеки тащит в текст путь к файлу, отдаём своё
        raise Exception("❌ Не удалось открыть архив — файл битый или это не архив")


def _archive_members(archive) -> list[tuple[str, int]]:
    members = []
    for info in archive.infolist():
        if info.is_dir() or not os.path.basename(info.filename):
            continue
        members.append((info.filename, info.file_size or 0))
    return members


def _read_member(archive, name: str) -> bytes:
    # заявленному размеру из заголовка архива не доверяем: читаем потоком
    # и обрываемся на лимите, иначе распаковка может съесть память
    with archive.open(name) as f:
        raw = f.read(MAX_MEMBER_SIZE + 1)

    if len(raw) > MAX_MEMBER_SIZE:
        raise Exception(f"слишком большой (максимум {MAX_MEMBER_SIZE // 1024 // 1024} МБ)")
    return raw


def _user_dir(user_id: int | str, name: str) -> str:
    return os.path.join(CONFIGS_TEMP_DIR, str(user_id), name)


def safe_file_name(name: str) -> str:
    """
    Чистит имя присланного файла, чтобы оно не ломало разметку сообщений
    и не уводило запись за пределы папки импорта.

    :param name: Имя файла.
    :type name: `str`

    :return: Очищенное имя файла.
    :rtype: `str`
    """
    name = os.path.basename((name or "").replace("\\", "/"))
    name = re.sub(r"[^\w\s.\-()]", "_", name, flags=re.UNICODE).strip(" .")
    return name or "file"


def _prepare_dir(path: str) -> str:
    _clear_dir(path)
    os.makedirs(path, exist_ok=True)
    return path


def _clear_dir(path: str):
    try: shutil.rmtree(path)
    except: pass
    _prune_empty_dirs(os.path.dirname(path))


def _prune_empty_dirs(path: str):
    """Убирает опустевшие папки внутри temp, чтобы она не висела после выгрузки."""
    root = os.path.abspath(TEMP_DIR)
    current = os.path.abspath(path)

    while current == root or current.startswith(root + os.sep):
        try:
            if os.listdir(current):
                return
            os.rmdir(current)
        except: return

        if current == root:
            return
        current = os.path.dirname(current)


def clear_temp_dir():
    """Убирает из temp опустевшие папки и саму temp, если в ней ничего не осталось."""
    # снизу вверх, иначе пустая вложенная папка (например после падения на распаковке)
    # так и держала бы temp на диске
    for current, _, _ in os.walk(TEMP_DIR, topdown=False):
        if os.path.abspath(current) == os.path.abspath(TEMP_DIR):
            continue
        try:
            if not os.listdir(current):
                os.rmdir(current)
        except: pass

    _prune_empty_dirs(TEMP_DIR)


def _without_api_key(file, data):
    if file.name == "config":
        data = copy.deepcopy(data)
        secret, exists = _get_by_path(data, ("playerok", "api", "api_key"))
        if secret:
            _set_by_path(data, ("playerok", "api", "api_key_required"), True)
        if exists:
            _set_by_path(data, ("playerok", "api", "api_key"), "")
    return data


def _safe_config_bytes(source):
    """Preserve byte-for-byte export of legacy files; redact official keys."""
    with open(source, "rb") as stream:
        raw = stream.read()
    # Do not export malformed config containing a key on a read/parse failure.
    data = json.loads(raw.decode("utf-8-sig"))
    secret, exists = _get_by_path(data, ("playerok", "api", "api_key"))
    if not exists or not secret:
        return raw
    _set_by_path(data, ("playerok", "api", "api_key"), "")
    _set_by_path(data, ("playerok", "api", "api_key_required"), True)
    return json.dumps(data, ensure_ascii=False, indent=4).encode("utf-8")


def export_all(user_id: int | str, with_data: bool = False) -> str:
    """
    Выгружает все конфиги бота в архив.

    :param user_id: ID пользователя Telegram, который запросил выгрузку.
    :type user_id: `int` or `str`

    :param with_data: Добавить в архив файлы данных бота (bot_data).
    :type with_data: `bool`

    :return: Путь к архиву.
    :rtype: `str`
    """
    path = os.path.join(
        _prepare_dir(_user_dir(user_id, "export")),
        EXPORT_FULL_NAME if with_data else EXPORT_ALL_NAME
    )

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in _all_files(with_data):
            data = _read_file(file)
            if data is None:
                continue
            archive.writestr(
                file.path,
                json.dumps(_without_api_key(file, data), ensure_ascii=False, indent=4)
            )
    return path


def _export_directory(archive: zipfile.ZipFile, directory: str) -> bool:
    source = os.path.join(PROJECT_DIR, directory)
    is_junction = getattr(os.path, "isjunction", lambda _: False)
    if not os.path.isdir(source) or os.path.islink(source) or is_junction(source):
        return False

    def on_error(error):
        raise error

    for current, directories, files in os.walk(source, followlinks=False, onerror=on_error):
        directories[:] = sorted(
            name for name in directories
            if name != "__pycache__"
            and not os.path.islink(os.path.join(current, name))
            and not is_junction(os.path.join(current, name))
        )
        # Include directory entries so empty module/data folders survive transfer.
        archive.write(current, os.path.relpath(current, PROJECT_DIR).replace(os.sep, "/"))
        for name in sorted(files):
            path = os.path.join(current, name)
            if name == ".instance.lock" or name.endswith((".pyc", ".pyo")) or os.path.islink(path):
                continue
            relative = os.path.relpath(path, PROJECT_DIR).replace(os.sep, "/")
            if relative == "bot_settings/config.json":
                archive.writestr(relative, _safe_config_bytes(path))
            else:
                archive.write(path, relative)
    return True


def export_complete(user_id: int | str) -> str:
    """Export complete module, settings and data directories for manual transfer."""
    path = os.path.join(_prepare_dir(_user_dir(user_id, "export")), EXPORT_COMPLETE_NAME)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        found = [_export_directory(archive, directory) for directory in FULL_EXPORT_DIRS]
        if not any(found):
            raise Exception("❌ Не найдены папки модулей, данных или настроек для полного экспорта")
        # A legacy installation may not have migrated groups yet. Include the
        # canonical config in the archive without changing the running bot.
        if GROUPS_CONFIG.path not in archive.namelist():
            groups = _read_groups()
            if groups is not None:
                archive.writestr(GROUPS_CONFIG.path, json.dumps(groups, ensure_ascii=False, indent=4))
    return path


def export_file(user_id: int | str, name: str = "config") -> str:
    """
    Выгружает один конфиг бота в файл.

    :param user_id: ID пользователя Telegram, который запросил выгрузку.
    :type user_id: `int` or `str`

    :param name: Название конфига.
    :type name: `str`

    :return: Путь к файлу.
    :rtype: `str`
    """
    file = _file_by_name(name)
    if not file:
        raise Exception(f"❌ Конфиг {name} не найден")

    data = _read_file(file)
    if data is None:
        raise Exception(f"❌ Не удалось прочитать конфиг {os.path.basename(file.path)}")

    path = os.path.join(
        _prepare_dir(_user_dir(user_id, "export")),
        os.path.basename(file.path)
    )
    with open(path, "w", encoding="utf-8") as f:
        json.dump(_without_api_key(file, data), f, ensure_ascii=False, indent=4)
    return path


def clear_export_dir(user_id: int | str):
    """Удаляет папку с выгруженными конфигами пользователя."""
    _clear_dir(_user_dir(user_id, "export"))


def _rotate_backups():
    try:
        for name in list_backups()[MAX_BACKUPS:]:
            try: os.remove(os.path.join(BACKUPS_DIR, name))
            except: pass
    except Exception as e:
        logger.debug(f"Не удалось почистить старые бэкапы конфигов: {e}")


def _backup_path() -> str:
    now = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    prefix = f"{BACKUP_PREFIX}{now}"

    try: existing = os.listdir(BACKUPS_DIR)
    except: existing = []

    # счётчик берём монотонным (max + 1), а не первым свободным именем:
    # ротация освобождает самое старое имя, и первый свободный бэкап занял бы его снова,
    # после чего был бы удалён следующей же ротацией
    counter = 0
    for name in existing:
        if not name.startswith(prefix) or not name.lower().endswith(".zip"):
            continue

        tail = name[len(prefix):-len(".zip")]
        if not tail:
            counter = max(counter, 1)
        elif tail.startswith("_") and tail[1:].isdigit():
            counter = max(counter, int(tail[1:]))

    if not counter:
        return os.path.join(BACKUPS_DIR, f"{prefix}.zip")
    # счётчик паддим, иначе сортировка по имени поставит _2 выше _10
    return os.path.join(BACKUPS_DIR, f"{prefix}_{counter + 1:02d}.zip")


def make_backup() -> str | None:
    """
    Создаёт бэкап текущих конфигов и данных бота и удаляет самые старые.

    :return: Путь к бэкапу или None, если создать не удалось.
    :rtype: `str` or `None`
    """
    try:
        os.makedirs(BACKUPS_DIR, exist_ok=True)
        path = _backup_path()

        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            for file in _all_files():
                if file.name == GROUPS_CONFIG.name:
                    groups = _read_groups()
                    if groups is not None:
                        archive.writestr(file.path, json.dumps(groups, ensure_ascii=False, indent=4))
                    continue
                if not os.path.exists(file.path):
                    continue
                if file.name == "config":
                    archive.writestr(file.path, _safe_config_bytes(file.path))
                else:
                    archive.write(file.path, file.path)

        _rotate_backups()
        return path
    except Exception as e:
        logger.error(f"Не удалось создать бэкап конфигов: {e}")
        return None


def list_backups() -> list[str]:
    """
    Возвращает названия имеющихся бэкапов, от свежего к старому.

    :return: Названия файлов бэкапов.
    :rtype: `list` of `str`
    """
    try:
        # только свои имена: посторонний zip в папке не должен попасть ни в отчёт, ни под ротацию
        backups = [
            name for name in os.listdir(BACKUPS_DIR)
            if name.startswith(BACKUP_PREFIX) and name.lower().endswith(".zip")
        ]
    except:
        return []

    # имя бэкапа лексикографически монотонно, поэтому сортируем по нему, а не по mtime
    backups.sort(reverse=True)
    return backups


def recent_backup() -> str | None:
    """
    Возвращает путь к бэкапу, созданному только что, если такой есть.

    Нужен, чтобы повторные нажатия кнопки не забивали все слоты
    одинаковыми копиями и не вытесняли бэкапы, снятые перед импортом.

    :return: Путь к свежему бэкапу или None, если такого нет.
    :rtype: `str` or `None`
    """
    backups = list_backups()
    if not backups:
        return None

    path = os.path.join(BACKUPS_DIR, backups[0])
    try:
        if time.time() - os.path.getmtime(path) < BACKUP_COOLDOWN:
            return path
    except:
        return None
    return None


def prepare_import_dir(user_id: int | str) -> str:
    """
    Готовит чистую папку под импортируемый файл пользователя.

    :param user_id: ID пользователя Telegram, который прислал файл.
    :type user_id: `int` or `str`

    :return: Путь к папке.
    :rtype: `str`
    """
    return _prepare_dir(_user_dir(user_id, "import"))


def clear_import_dir(user_id: int | str):
    """Удаляет папку с импортируемыми файлами пользователя."""
    _clear_dir(_user_dir(user_id, "import"))


def peek_import(path: str) -> list[str]:
    """
    Смотрит, какие конфиги бота лежат внутри импортируемого файла.

    :param path: Путь к файлу или архиву.
    :type path: `str`

    :return: Названия найденных конфигов.
    :rtype: `list` of `str`
    """
    names = []

    if path.lower().endswith(".json"):
        file = _file_by_json_name(os.path.basename(path))
        if file:
            names.append(file.name)
        return names

    with _open_archive(path) as archive:
        for member_name, _ in _archive_members(archive):
            file = _file_by_member_name(member_name)
            if file and file.name not in names:
                names.append(file.name)
    return names


def _keep_current_values(file: SettingsFile | DataFile, new: dict, keep_secrets: bool) -> dict:
    if file.name != "config":
        return new

    current = sett.get(file.name) or {}
    paths = list(KEEP_ALWAYS)
    if keep_secrets:
        paths += SECRET_PATHS

    # A redacted API-key archive cannot silently reactivate cookies. Keep
    # official mode if either the local or incoming installation uses it.
    api_path = ("playerok", "api", "api_key_required")
    local_required, _ = _get_by_path(current, api_path)
    local_key, _ = _get_by_path(current, ("playerok", "api", "api_key"))
    incoming_required, _ = _get_by_path(new, api_path)
    incoming_key, _ = _get_by_path(new, ("playerok", "api", "api_key"))
    _set_by_path(new, api_path, bool(local_required or local_key or incoming_required or incoming_key))
    for path in paths:
        value, exists = _get_by_path(current, path)
        if exists:
            _set_by_path(new, path, value)
        elif path == ("playerok", "api", "api_key"):
            _set_by_path(new, path, "")
    return new


def _prepare_json(file: SettingsFile | DataFile, raw: bytes, keep_secrets: bool) -> dict | list:
    try:
        new = json.loads(raw.decode("utf-8-sig"))
    except Exception:
        raise Exception("не читается как JSON")

    if not isinstance(new, type(file.default)):
        expected = "объект" if isinstance(file.default, dict) else "список"
        raise Exception(f"содержимое должно быть {expected}")

    if file.name == GROUPS_CONFIG.name:
        # Import configuration, not permission to spend money. Keep group
        # flags, links and schedules; seller reenables the master switch.
        new = validate_groups(new)
        new["enabled"] = False
        return new

    # файлы данных мержить не с чем — у них нет шаблона, кладём как есть
    if isinstance(new, dict) and not _is_data(file):
        new = restore_config(new, file.default)
        new = _keep_current_values(file, new, keep_secrets)
    return new


def import_file(path: str, keep_secrets: bool = True) -> tuple[list[str], list[tuple[str, str]], str | None]:
    """
    Импортирует конфиги и данные бота из файла или архива.
    Бэкап текущих конфигов создаётся только если есть что применить.

    :param path: Путь к .json файлу или .zip / .rar архиву.
    :type path: `str`

    :param keep_secrets: Оставить текущие секретные данные (Cookie-данные, токены, пароль).
    :type keep_secrets: `bool`

    :return: Названия применённых файлов, пропущенные файлы с причинами и путь к бэкапу.
    :rtype: `tuple` of `list` of `str`, `list` of `tuple` of `str` and `str` or `None`
    """
    applied: list[str] = []
    skipped: list[tuple[str, str]] = []
    backup = None
    backup_tried = False

    def handle(member_name: str, size: int, read: callable):
        nonlocal backup, backup_tried
        json_name = os.path.basename(member_name)

        if not json_name.lower().endswith(".json"):
            skipped.append((json_name, "не .json файл"))
            return

        file = _file_by_member_name(member_name)
        if not file:
            skipped.append((json_name, "не конфиг и не данные бота"))
            return

        if file.name == GROUPS_CONFIG.name:
            json_name = os.path.basename(GROUPS_CONFIG.path)

        if json_name.lower() in [name.lower() for name in applied]:
            skipped.append((json_name, "уже импортирован из этого файла"))
            return

        if size > MAX_MEMBER_SIZE:
            skipped.append((json_name, f"слишком большой (максимум {MAX_MEMBER_SIZE // 1024 // 1024} МБ)"))
            return

        try:
            new = _prepare_json(file, read(), keep_secrets)

            if not backup_tried: # бэкапим один раз и только когда есть что писать
                backup_tried = True
                backup = make_backup()

            if file.name == GROUPS_CONFIG.name and _groups_source() is not None and not backup:
                raise Exception("не удалось создать резервную копию существующих групп")

            try:
                _write_file(file, new)
            except Exception as e:
                # сырой OSError тащит в текст юзеру путь и системную формулировку
                logger.error(f"Не удалось записать {file.path} при импорте: {e}")
                raise Exception("не удалось записать файл")

            applied.append(json_name)
        except Exception as e:
            skipped.append((json_name, str(e)))

    if not path.lower().endswith(SUPPORTED_EXTENSIONS):
        raise Exception("❌ Поддерживаются только файлы .json, .zip и .rar")

    size = os.path.getsize(path)
    if size > MAX_IMPORT_SIZE:
        raise Exception(f"❌ Файл слишком большой (максимум {MAX_IMPORT_SIZE // 1024 // 1024} МБ)")

    if path.lower().endswith(".json"):
        with open(path, "rb") as f:
            raw = f.read()
        handle(os.path.basename(path), size, lambda: raw)
    else:
        with _open_archive(path) as archive:
            members = _archive_members(archive)
            if not members:
                raise Exception("❌ Архив пустой")
            # A full archive can contain both the old module and the current
            # groups configuration; prefer canonical even if legacy is first.
            has_canonical_groups = any(
                (f := _file_by_member_name(name)) is not None and f.name == GROUPS_CONFIG.name
                and os.path.basename(name.replace("\\", "/")).lower() == "autobump_groups.json"
                for name, _ in members
            )
            for name, member_size in members:
                if has_canonical_groups and name.replace("\\", "/").lower().endswith(GROUPS_LEGACY):
                    skipped.append(("autobump_groups.json", "устаревшая копия; используется основной файл"))
                    continue
                handle(name.replace("\\", "/"), member_size, lambda n=name: _read_member(archive, n))

    if not applied and not skipped:
        raise Exception("❌ В файле не нашлось ни одного конфига или файла данных бота")

    return applied, skipped, backup
