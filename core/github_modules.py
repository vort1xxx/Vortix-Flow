"""Install public GitHub modules without running Git or importing downloaded code."""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
import tempfile
import time
from urllib.parse import urljoin, urlsplit
import zipfile
import zlib

import requests

from core import modules
from core.module_updates import is_protected, validate_manifest


MAX_LINKS = 10
MAX_ARCHIVE = modules.MAX_MODULE_SIZE
MAX_EXPANDED = 100 * 1024 * 1024
MAX_FILES = 1000
MAX_REDIRECTS = 5
MAX_SECONDS = 60
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}\Z", re.ASCII)
SAFE_MODULE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,79}\Z")
HOSTS = {"github.com", "codeload.github.com", "release-assets.githubusercontent.com",
         "objects.githubusercontent.com"}
BUILTIN = {"playerok_profit_report_module", "playerok_deals_report_module", "autobump_groups", "modules_menu"}


class GitHubInstallError(ValueError):
    """Short, non-sensitive message for the administrator."""


@dataclass(frozen=True)
class InstallResult:
    repository: str
    installed: tuple[str, ...] = ()
    error: str = ""


def repo_from_url(value: str) -> str:
    try:
        if any(ord(char) < 33 for char in value):
            raise ValueError
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or parsed.netloc.lower() != "github.com"
                or parsed.query or parsed.fragment or not value.startswith("https://")):
            raise ValueError
        path = parsed.path.rstrip("/")
        if path.endswith(".git"):
            path = path[:-4]
        repo = path[1:]
        if not path.startswith("/") or not REPO.fullmatch(repo):
            raise ValueError
        if repo.split("/", 1)[1] in (".", ".."):
            raise ValueError
        return repo
    except (ValueError, TypeError, AttributeError):
        raise GitHubInstallError("Нужна HTTPS-ссылка на репозиторий GitHub.") from None


def parse_links(text: str) -> list[str]:
    links = [item for item in re.split(r"[\s,;]+", text.strip()) if item]
    if not links:
        raise GitHubInstallError("Отправьте ссылку на GitHub.")
    if len(links) > MAX_LINKS:
        raise GitHubInstallError(f"Не больше {MAX_LINKS} ссылок за раз.")
    return links


def _allowed_download(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        return (parsed.scheme == "https" and parsed.netloc in HOSTS
                and parsed.username is None and parsed.password is None
                and not parsed.fragment)
    except ValueError:
        return False


def _download(url: str, target: Path) -> bool:
    """Bound the HTTP response and follow only explicit GitHub HTTPS redirects.

    Return False for not found (allowing a source archive fallback); other
    failures are not silently replaced by a different version.
    """
    deadline = time.monotonic() + MAX_SECONDS
    with requests.Session() as session:
        session.trust_env = False  # never inherit netrc credentials or proxy settings
        for _ in range(MAX_REDIRECTS + 1):
            if not _allowed_download(url):
                raise GitHubInstallError("GitHub перенаправил на недопустимый адрес.")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise GitHubInstallError("Истекло время скачивания.")
            session.cookies.clear()
            try:
                with session.get(url, stream=True, allow_redirects=False,
                                 timeout=(min(10, remaining), min(10, remaining))) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        location = response.headers.get("Location")
                        if not location:
                            raise GitHubInstallError("Некорректное перенаправление GitHub.")
                        url = urljoin(url, location)
                        continue
                    if response.status_code == 404:
                        return False
                    if response.status_code != 200:
                        raise GitHubInstallError(f"GitHub: HTTP {response.status_code}.")
                    declared = response.headers.get("Content-Length")
                    if declared is not None:
                        try:
                            size = int(declared)
                        except ValueError:
                            raise GitHubInstallError("Некорректный размер архива.") from None
                        if not 0 < size <= MAX_ARCHIVE:
                            raise GitHubInstallError("Архив слишком большой или пуст.")
                    size = 0
                    with target.open("wb") as out:
                        for chunk in response.iter_content(chunk_size=64 * 1024):
                            if time.monotonic() > deadline:
                                raise GitHubInstallError("Истекло время скачивания.")
                            size += len(chunk)
                            if size > MAX_ARCHIVE:
                                raise GitHubInstallError("Архив слишком большой.")
                            out.write(chunk)
                    if not size:
                        raise GitHubInstallError("Пустой архив GitHub.")
                    return True
            except requests.RequestException:
                raise GitHubInstallError("Не удалось скачать архив с GitHub.") from None
    raise GitHubInstallError("Слишком много перенаправлений GitHub.")


def _zip_members(archive: zipfile.ZipFile):
    infos = archive.infolist()
    if not infos or len(infos) > MAX_FILES:
        raise GitHubInstallError("Слишком много файлов или пустой архив.")
    expanded = 0
    seen = set()
    for info in infos:
        raw = info.orig_filename
        path = PurePosixPath(raw)
        kind = stat.S_IFMT(info.external_attr >> 16)
        allowed_types = (0, stat.S_IFDIR) if info.is_dir() else (0, stat.S_IFREG)
        if (not path.parts or path.is_absolute() or ".." in path.parts
                or "\\" in raw or ":" in raw or any(ord(char) < 32 for char in raw)
                or any(part.endswith((".", " ")) or PureWindowsPath(part).is_reserved()
                       or any(char in part for char in '<>"|?*') for part in path.parts)
                or path.as_posix() != raw.rstrip("/") or kind not in allowed_types
                or info.flag_bits & 1):
            raise GitHubInstallError("Небезопасный путь или файл в архиве.")
        key = path.as_posix().casefold()
        if key in seen:
            raise GitHubInstallError("Повторяющийся путь в архиве.")
        seen.add(key)
        expanded += info.file_size
        if expanded > MAX_EXPANDED:
            raise GitHubInstallError("Распакованный архив слишком большой.")
        yield info, path


def _extract_archive(archive_path: Path, dest: Path):
    """Extract to a clean staging directory, not into the live module tree."""
    try:
        with zipfile.ZipFile(archive_path) as z:
            members = list(_zip_members(z))
            total = 0
            for info, path in members:
                if info.is_dir():
                    continue
                target = dest.joinpath(*path.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, target.open("xb") as out:
                    while chunk := src.read(64 * 1024):
                        total += len(chunk)
                        if total > MAX_EXPANDED:
                            raise GitHubInstallError("Распакованный архив слишком большой.")
                        out.write(chunk)
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, zlib.error, EOFError):
        raise GitHubInstallError("Не удалось распаковать ZIP-архив.") from None


def _extract_source(archive_path: Path, stage: Path) -> Path:
    """Use a repository's packaged module.zip when present, check its manifest."""
    source = stage / "source"
    source.mkdir()
    _extract_archive(archive_path, source)
    children = list(source.iterdir())
    repo_root = children[0] if len(children) == 1 and children[0].is_dir() else source
    package = repo_root / "module.zip"
    if not package.is_file():
        return repo_root
    if not 0 < package.stat().st_size <= MAX_ARCHIVE:
        raise GitHubInstallError("Архив модуля слишком большой или пуст.")
    manifest_path = repo_root / "manifest.json"
    name = None
    if manifest_path.exists():
        if not manifest_path.is_file() or manifest_path.stat().st_size > 16384:
            raise GitHubInstallError("Некорректный manifest.json.")
        import json
        try:
            raw = manifest_path.read_bytes()
            data = json.loads(raw)
            name = data.get("module")
            if not isinstance(name, str) or not SAFE_MODULE.fullmatch(name):
                raise ValueError
            manifest = validate_manifest(raw, name)
            with package.open("rb") as file:
                if hashlib.file_digest(file, "sha256").hexdigest() != manifest["sha256"]:
                    raise ValueError
        except (ValueError, AttributeError):
            raise GitHubInstallError("Манифест или контрольная сумма не совпадают.") from None
    payload = stage / "payload"
    payload.mkdir()
    _extract_archive(package, payload)
    if name and modules._find_module_roots(str(payload)) != [str(payload / name)]:
        raise GitHubInstallError("Архив не соответствует манифесту модуля.")
    return payload


def _install_staged(root: Path, repo: str) -> tuple[str, ...]:
    roots = modules._find_module_roots(str(root))
    if not roots or len(roots) > MAX_LINKS:
        raise GitHubInstallError("В архиве не найдены модули (нужен __init__.py).")
    plan = []
    seen = set()
    for raw in roots:
        path = Path(raw)
        name = modules._safe_module_name(repo.split("/", 1)[1] if path == root else raw)
        if not SAFE_MODULE.fullmatch(name) or name.casefold() in BUILTIN or name.casefold() in seen:
            raise GitHubInstallError("Недопустимое или повторяющееся имя модуля.")
        seen.add(name.casefold())
        for item in path.rglob("*"):
            if is_protected(item.relative_to(path).as_posix()):
                raise GitHubInstallError("Архив содержит настройки, данные или секреты.")
        plan.append((path, name))

    dest_root = Path(modules.MODULES_DIR).absolute()
    with modules._import_lock:
        if dest_root.is_symlink():
            raise GitHubInstallError("Небезопасная папка модулей.")
        dest_root.mkdir(exist_ok=True)
        existing = {p.name.casefold() for p in dest_root.iterdir()}
        for _, name in plan:
            if name.casefold() in existing or os.path.lexists(dest_root / name):
                raise GitHubInstallError(f"{name} уже установлен. Существующий модуль не изменён.")
        moved = []
        try:
            for path, name in plan:
                target = dest_root / name
                path.rename(target)
                moved.append((path, target))
        except OSError:
            for path, target in reversed(moved):
                target.rename(path)
            raise GitHubInstallError("Не удалось сохранить модуль; установка отменена.") from None
    return tuple(name for _, name in plan)


def install_repository(repo: str) -> tuple[str, ...]:
    if repo_from_url("https://github.com/" + repo) != repo:
        raise GitHubInstallError("Некорректное имя репозитория.")
    # Use the same filesystem as the live module directory for atomic renames,
    # outside the bot's shared temporary folders. Download without executing Git.
    dest_root = Path(modules.MODULES_DIR).absolute()
    with tempfile.TemporaryDirectory(prefix=".module-git-", dir=dest_root.parent) as temp:
        stage = Path(temp)
        archive = stage / "download.zip"
        if _download(f"https://github.com/{repo}/releases/latest/download/module.zip", archive):
            payload = stage / "payload"
            payload.mkdir()
            _extract_archive(archive, payload)
        else:
            if not _download(f"https://codeload.github.com/{repo}/zip/HEAD", archive):
                raise GitHubInstallError("Репозиторий не найден или он закрыт.")
            payload = _extract_source(archive, stage)
        return _install_staged(payload, repo)


def install_links(text: str) -> list[InstallResult]:
    results = []
    seen = set()
    for index, value in enumerate(parse_links(text), 1):
        label = f"Ссылка {index}"
        try:
            label = repo_from_url(value)
            key = label.casefold()
            if key in seen:
                raise GitHubInstallError("Повторная ссылка — пропущено.")
            seen.add(key)
            results.append(InstallResult(label, installed=install_repository(label)))
        except GitHubInstallError as exc:
            results.append(InstallResult(label, error=str(exc)))
        except OSError:
            results.append(InstallResult(label, error="Ошибка доступа к файлам модуля."))
    return results
