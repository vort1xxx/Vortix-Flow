"""Full export checks without Telegram or access to live bot credentials."""
import ast
import copy
import asyncio
import __future__
import importlib.util
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace as NS
import sys
import unittest
from unittest.mock import AsyncMock, Mock, patch
import zipfile

from settings import SettingsFile


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("configs_export_offline", ROOT / "core/configs.py")
configs = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {"rarfile": ModuleType("rarfile")}):
    spec.loader.exec_module(configs)


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(dir=Path(__file__).parent)
        self.root = Path(self.temporary.name).resolve()
        assert self.root.is_relative_to(Path(__file__).resolve().parent)
        self.addCleanup(self.temporary.cleanup)
        for name, value in [("PROJECT_DIR", str(self.root)), ("TEMP_DIR", str(self.root / "temp")),
                            ("CONFIGS_TEMP_DIR", str(self.root / "temp/configs"))]:
            replacement = patch.object(configs, name, value)
            replacement.start()
            self.addCleanup(replacement.stop)

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode() if isinstance(data, str) else data)
        return path

    def test_complete_export_preserves_module_code_data_and_settings(self):
        content = {
            "modules/shop/__init__.py": "# shop module\n",
            "modules/shop/module_settings/config.json": '{"shop": true}',
            "modules/shop/module_data/database.db": b"\x00\x01binary database",
            "modules_off/disabled/logic.py": "# disabled module\n",
            "modules_clients/client/logic.py": "# client module\n",
            "bot_settings/config.json": '{"main": true}',
            "bot_settings/custom-settings.txt": "custom settings",
            "bot_settings/backups/previous.zip": b"previous backup",
            "bot_data/reports/daily_reports.json": '{"report": true}',
            "bot_data/custom/nested.bin": b"\xff\x00custom",
        }
        for name, data in content.items():
            self.write(name, data)
        self.write("modules/shop/__pycache__/logic.pyc", b"bytecode")
        self.write("bot_data/.instance.lock", b"running lock")
        self.write("logs/latest.log", "root log")
        self.write(".deploy/config.json", "deployment settings")
        (self.root / "modules/shop/empty").mkdir()
        with zipfile.ZipFile(configs.export_complete(42)) as archive:
            for name, data in content.items():
                self.assertEqual(archive.read(name), data.encode() if isinstance(data, str) else data)
            self.assertIn("modules/shop/empty/", archive.namelist())
            self.assertFalse(any("__pycache__" in name or ".instance.lock" in name for name in archive.namelist()))
            self.assertNotIn("logs/latest.log", archive.namelist())
            self.assertNotIn(".deploy/config.json", archive.namelist())
            self.assertIsNone(archive.testzip())

    def test_complete_export_retains_paused_holdboost_binding_and_schedule(self):
        name = "modules/holdboost_module/module_settings/config.json"
        config = {
            "bump_schedule": {"enabled": True,"window_start":"19:00","window_end":"22:00"},
            "boost_mappings": [
                {"item_id":"paused","amount":7,"boost_months":1,"enabled":False,"guard_bump":True},
                {"item_id":"legacy","amount":14,"boost_months":3,"guard_bump":True},
            ],
        }
        original = json.dumps(config).encode()
        source = self.write(name, original)
        with zipfile.ZipFile(configs.export_complete(42)) as archive:
            self.assertEqual(archive.read(name), original)
            self.assertEqual(json.loads(archive.read(name)),config)
        self.assertEqual(source.read_bytes(),original)

    def test_missing_optional_directories_and_empty_data_directory(self):
        (self.root / "bot_data").mkdir()
        with zipfile.ZipFile(configs.export_complete(42)) as archive:
            self.assertEqual(archive.namelist(), ["bot_data/"])

    def test_no_source_directories_is_reported(self):
        with self.assertRaisesRegex(Exception, "Не найдены папки"):
            configs.export_complete(42)

    def test_links_are_not_followed(self):
        linked_file = self.write("modules/shop/linked.txt", "external file")
        self.write("modules/shop/regular.py", "pass\n")
        linked_directory = self.root / "modules/shop/external"
        self.write("modules/shop/external/secret.txt", "external secret")
        original = os.path.islink
        with patch.object(os.path, "islink", side_effect=lambda path: Path(path) in {linked_file, linked_directory} or original(path)):
            with zipfile.ZipFile(configs.export_complete(42)) as archive:
                self.assertIn("modules/shop/regular.py", archive.namelist())
                self.assertNotIn("modules/shop/linked.txt", archive.namelist())
                self.assertFalse(any("external/" in name for name in archive.namelist()))

    def test_full_archive_import_does_not_replace_main_config_with_module_config(self):
        self.write("modules/shop/module_settings/config.json", '{"module": true}')
        self.write("modules/shop/module_settings/messages.json", '{"module_message": true}')
        self.write("bot_settings/config.json", '{"main": true}')
        self.write("bot_settings/messages.json", '{"main_message": true}')
        archive = configs.export_complete(42)
        registered = [SettingsFile("config", "bot_settings/config.json", True, {}),
                      SettingsFile("messages", "bot_settings/messages.json", True, {})]
        with patch.object(configs, "_all_files", return_value=registered), \
             patch.object(configs, "_prepare_json", side_effect=lambda file, raw, keep: json.loads(raw)), \
             patch.object(configs, "make_backup", return_value="backup.zip"), \
             patch.object(configs, "_write_file") as write:
            self.assertEqual(set(configs.peek_import(archive)), {"config", "messages"})
            applied, skipped, _ = configs.import_file(archive)
        self.assertEqual(applied, ["config.json", "messages.json"])
        self.assertEqual([call.args[1] for call in write.call_args_list], [{"main": True}, {"main_message": True}])
        self.assertEqual(len(skipped), 2)

    def group_config(self, name="Поднятия 1"):
        return {
            "enabled": True,
            "groups": [{"id": "123456abcdef", "name": name, "enabled": True,
                        "check_interval_seconds": 600, "position": 20,
                        "window_start": "19:00", "window_end": "22:00",
                        "weekday_windows": {"3": None, "4": "12:00 - 14:00"},
                        "items": [{"id": "lot-123", "name": "Discord 7 бустов"}]}]
        }

    def test_complete_export_contains_groups_and_history(self):
        raw = json.dumps(self.group_config(), ensure_ascii=False)
        history = '{"items":{"lot-123":{"uncertain":true,"next_at":1000}}}'
        self.write(configs.GROUPS_CONFIG.path, raw)
        self.write("bot_data/autobump_groups/state.json", history)
        with zipfile.ZipFile(configs.export_complete(42)) as archive:
            self.assertEqual(archive.namelist().count(configs.GROUPS_CONFIG.path), 1)
            self.assertEqual(json.loads(archive.read(configs.GROUPS_CONFIG.path)), self.group_config())
            self.assertEqual(archive.read("bot_data/autobump_groups/state.json").decode(), history)
        self.assertIn("autobump_groups", configs.peek_import(configs.export_complete(42)))

    def test_legacy_full_export_adds_canonical_without_migrating_source(self):
        self.write(configs.GROUPS_LEGACY, json.dumps(self.group_config()))
        with zipfile.ZipFile(configs.export_complete(42)) as archive:
            self.assertEqual(json.loads(archive.read(configs.GROUPS_CONFIG.path)), self.group_config())
            self.assertIn(configs.GROUPS_LEGACY, archive.namelist())
        self.assertFalse((self.root / configs.GROUPS_CONFIG.path).exists())

    def test_config_data_export_and_backup_contains_groups(self):
        self.write(configs.GROUPS_LEGACY, json.dumps(self.group_config()))
        self.assertIn(configs.GROUPS_CONFIG, configs._all_files(False))
        with patch.object(configs, "_all_files", return_value=[configs.GROUPS_CONFIG]), \
             patch.object(configs, "BACKUPS_DIR", str(self.root / "backups")):
            for with_data in (False, True):
                with zipfile.ZipFile(configs.export_all(42, with_data)) as archive:
                    self.assertEqual(json.loads(archive.read(configs.GROUPS_CONFIG.path)), self.group_config())
            with zipfile.ZipFile(configs.make_backup()) as archive:
                self.assertEqual(json.loads(archive.read(configs.GROUPS_CONFIG.path)), self.group_config())

    def test_import_canonical_has_priority_and_disables_master(self):
        previous = self.group_config("Старое")
        self.write(configs.GROUPS_CONFIG.path, json.dumps(previous))
        path = self.root / "import.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(configs.GROUPS_LEGACY, json.dumps(self.group_config("Legacy")))
            archive.writestr(configs.GROUPS_CONFIG.path, json.dumps(self.group_config("Новое")))
            archive.writestr("modules/other/module_settings/config.json", '{"other":true}')
        self.assertEqual(configs.peek_import(str(path)), ["autobump_groups"])
        with patch.object(configs, "make_backup", return_value="backup.zip") as backup:
            applied, skipped, _ = configs.import_file(str(path))
        self.assertEqual(applied, ["autobump_groups.json"])
        self.assertEqual(len(skipped), 2)
        backup.assert_called_once()
        expected = self.group_config("Новое")
        expected["enabled"] = False
        self.assertEqual(json.loads((self.root/configs.GROUPS_CONFIG.path).read_text()), expected)

    def test_legacy_import_and_standalone_file_use_canonical(self):
        path = self.root / "legacy.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("backup/" + configs.GROUPS_LEGACY, json.dumps(self.group_config()))
        with patch.object(configs, "make_backup", return_value="backup.zip"):
            applied, _, _ = configs.import_file(str(path))
        self.assertEqual(applied, ["autobump_groups.json"])
        standalone = self.write("import/autobump_groups.json", json.dumps(self.group_config("Новая")))
        self.assertEqual(configs.peek_import(str(standalone)), ["autobump_groups"])
        with patch.object(configs, "make_backup", return_value="backup.zip"):
            applied, _, _ = configs.import_file(str(standalone))
        self.assertEqual(applied, ["autobump_groups.json"])
        self.assertEqual(json.loads((self.root/configs.GROUPS_CONFIG.path).read_text())["groups"][0]["name"], "Новая")

    def test_invalid_or_unbacked_group_import_preserves_existing(self):
        previous=self.write(configs.GROUPS_CONFIG.path, json.dumps(self.group_config()))
        original=previous.read_bytes()
        bad=self.write("import/autobump_groups.json", '{"enabled":"false","groups":[]}')
        with patch.object(configs, "make_backup") as backup:
            applied, skipped, _ = configs.import_file(str(bad))
            backup.assert_not_called()
        self.assertEqual(applied, [])
        self.assertEqual(len(skipped), 1)
        self.assertEqual(previous.read_bytes(), original)
        good=self.write("import/autobump_groups.json", json.dumps(self.group_config("Новая")))
        with patch.object(configs, "make_backup", return_value=None):
            applied, skipped, _ = configs.import_file(str(good))
        self.assertEqual(applied, [])
        self.assertEqual(len(skipped), 1)
        self.assertEqual(previous.read_bytes(), original)

    def test_legacy_config_export_stays_separate(self):
        file = SettingsFile("config", "bot_settings/config.json", True, {})
        with patch.object(configs, "_all_files", return_value=[file]), \
             patch.object(configs, "_read_file", return_value={"legacy": True}):
            with zipfile.ZipFile(configs.export_all(42)) as archive:
                self.assertEqual(archive.namelist(), ["bot_settings/config.json"])
                self.assertEqual(json.loads(archive.read(file.path)), {"legacy": True})


    def test_api_key_redacted_from_single_all_complete_and_backups(self):
        from settings import CONFIG, restore_config
        local = copy.deepcopy(CONFIG.default)
        local["playerok"]["api"].update(api_key="plk_private_example", api_key_required=True, cookies="legacy")
        path = self.write("bot_settings/config.json", json.dumps(local))
        original = path.read_bytes()
        cwd = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, cwd)
        with patch.object(configs, "_all_files", return_value=[CONFIG]), \
             patch.object(configs, "_read_file", return_value=local), \
             patch.object(configs, "BACKUPS_DIR", str(self.root / "bot_settings/backups")):
            single = Path(configs.export_file(42)).read_bytes()
            for body in [single]:
                self.assertNotIn(b"plk_private_example", body)
                self.assertTrue(json.loads(body)["playerok"]["api"]["api_key_required"])
            for exporter in [lambda: configs.export_all(42), lambda: configs.export_complete(42), configs.make_backup]:
                with zipfile.ZipFile(exporter()) as archive:
                    body = archive.read(CONFIG.path)
                    self.assertNotIn(b"plk_private_example", body)
                    self.assertTrue(json.loads(body)["playerok"]["api"]["api_key_required"])
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(local["playerok"]["api"]["api_key"], "plk_private_example")

    def test_import_never_replaces_local_api_key_even_if_take_secrets(self):
        from settings import CONFIG, restore_config
        local = copy.deepcopy(CONFIG.default)
        local["playerok"]["api"].update(api_key="plk_local", api_key_required=True, api_account_id="local-id")
        incoming = copy.deepcopy(CONFIG.default)
        incoming["playerok"]["api"].update(api_key="plk_incoming", api_account_id="incoming-id")
        with patch.object(configs.sett, "get", return_value=local):
            for keep_secrets in (False, True):
                result = configs._prepare_json(CONFIG, json.dumps(incoming).encode(), keep_secrets)
                self.assertEqual(result["playerok"]["api"]["api_key"], "plk_local")
                self.assertEqual(result["playerok"]["api"]["api_account_id"], "local-id")
                self.assertTrue(result["playerok"]["api"]["api_key_required"])
        # Fresh target importing a redacted official-key backup cannot fall
        # through to the old cookie.
        fresh = copy.deepcopy(CONFIG.default)
        incoming["playerok"]["api"].update(api_key="", api_key_required=True, cookies="old-cookie")
        with patch.object(configs.sett, "get", return_value=fresh):
            result = configs._prepare_json(CONFIG, json.dumps(incoming).encode(), False)
        self.assertTrue(result["playerok"]["api"]["api_key_required"])
        self.assertEqual(result["playerok"]["api"]["api_key"], "")


class ExportUiTests(unittest.TestCase):
    def extract(self, path, names, namespace):
        nodes = [node for node in ast.parse((ROOT / path).read_text(encoding="utf-8")).body
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names]
        for node in nodes:
            node.decorator_list = []
        exec(compile(ast.Module(body=nodes, type_ignores=[]), path, "exec",
                     flags=__future__.annotations.compiler_flag), namespace)

    def immediate(self, coroutine):
        try:
            coroutine.send(None)
        except StopIteration:
            return
        finally:
            coroutine.close()
        self.fail("Offline handler unexpectedly awaited external I/O")

    def test_button_and_handler(self):
        namespace = dict(InlineKeyboardButton=NS, InlineKeyboardMarkup=NS,
                         calls=NS(MenuNavigation=lambda **kw: NS(pack=lambda: "menu")))
        self.extract("tgbot/templates/configs.py", {"configs_kb"}, namespace)
        buttons = [button for row in namespace["configs_kb"]().inline_keyboard for button in row]
        self.assertTrue(any(button.callback_data == "export_complete_configs" for button in buttons))
        run = AsyncMock()
        namespace.update(run_export=run, export_complete=configs.export_complete)
        self.extract("tgbot/callback_handlers/actions_configs.py", {"callback_export_complete_configs"}, namespace)
        self.immediate(namespace["callback_export_complete_configs"]("callback", "state"))
        run.assert_awaited_once_with("callback", "state", configs.export_complete)

    def test_export_worker_sends_then_cleans_up(self):
        callback = NS(from_user=NS(id=42))
        state = NS(set_state=AsyncMock())
        worker = AsyncMock(return_value="export.zip")
        send = AsyncMock()
        cleanup = Mock()
        namespace = dict(asyncio=NS(Lock=asyncio.Lock, to_thread=worker), _export_locks={},
                         send_export=send, clear_export_dir=cleanup, notify=AsyncMock())
        self.extract("tgbot/callback_handlers/actions_configs.py", {"run_export"}, namespace)
        self.immediate(namespace["run_export"](callback, state, configs.export_complete))
        worker.assert_awaited_once_with(configs.export_complete, 42)
        send.assert_awaited_once_with(callback, state, "export.zip")
        cleanup.assert_called_once_with(42)


if __name__ == "__main__":
    unittest.main()
