"""Offline checks for explicit Playerok official-key activation and secret-safe exports."""
import ast
import copy
import getpass
import re
import sys
import unittest
import warnings
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from settings import CONFIG, restore_config

ROOT = Path(__file__).resolve().parents[2]


def extract(names, namespace, relative="utils.py"):
    nodes = [node for node in ast.parse((ROOT / relative).read_text(encoding="utf-8")).body
             if isinstance(node, ast.FunctionDef) and node.name in names]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), relative, "exec"), namespace)


class UnauthorizedError(Exception):
    pass


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.config = copy.deepcopy(CONFIG.default)
        self.api = self.config["playerok"]["api"]
        self.api["cookies"] = "token=old"
        self.api["user_agent"] = "original user agent"
        self.api["proxy"] = "127.0.0.1:5000"
        self.config["playerok"]["auto_withdrawal"]["enabled"] = False
        self.save = Mock()
        self.candidate_account = SimpleNamespace(id="acct-1", username="Demo", is_blocked=False, profile=None)
        self.account = Mock()
        self.account.return_value.get.return_value = self.candidate_account
        self.confirm = Mock(return_value="y")
        self.hidden = Mock(return_value="plk_dummy_key")
        self.output = Mock()
        def valid_key(key):
            if not re.fullmatch(r"plk_[A-Za-z0-9_-]+", key):
                raise ValueError()
            return key
        self.ns = dict(copy=copy, getpass=SimpleNamespace(getpass=self.hidden, GetPassWarning=getpass.GetPassWarning),
                       warnings=warnings, sys=SimpleNamespace(stdin=SimpleNamespace(isatty=lambda: True)),
                       print=self.output, input=self.confirm, set_json=self.save, clean_api_key=valid_key,
                       effective_proxy=lambda config, source: config[source]["api"]["proxy"],
                       Account=self.account, UnauthorizedError=UnauthorizedError,
                       RequestFailedError=type("RequestFailedError", (Exception,), {}),
                       RequestPlayerokError=type("RequestPlayerokError", (Exception,), {}),
                       RequestSendingError=type("RequestSendingError", (Exception,), {}),
                       BotCheckDetectedException=type("BotCheckDetectedException", (Exception,), {}),
                       logger=Mock())
        extract({"playerok_account_kwargs", "check_pl_account", "prompt_playerok_api_key"}, self.ns)

    def test_existing_cookie_only_keeps_legacy_until_activated(self):
        kwargs = self.ns["playerok_account_kwargs"](self.config)
        self.assertEqual(kwargs["cookies"], "token=old")
        self.assertNotIn("api_key", kwargs)

    def test_new_key_is_read_only_validated_and_confirmed_before_save(self):
        previous = copy.deepcopy(self.config)
        self.assertTrue(self.ns["prompt_playerok_api_key"](self.config))
        self.account.assert_called_once_with(api_key="plk_dummy_key", proxy="127.0.0.1:5000", requests_timeout=30)
        self.confirm.assert_called_once()
        expected = copy.deepcopy(previous)
        expected["playerok"]["api"].update(api_key="plk_dummy_key", api_account_id="acct-1", api_key_required=True)
        self.assertEqual(self.config, expected)
        self.save.assert_called_once_with("bot_settings/config.json", expected)
        self.assertNotIn("plk_dummy_key", repr(self.output.call_args_list))
        self.assertNotIn("cookies", self.ns["playerok_account_kwargs"](self.config))

    def test_rejected_key_preserves_all_existing_settings(self):
        self.api.update(api_key="plk_previous", api_account_id="acct-1", api_key_required=True)
        before = copy.deepcopy(self.config)
        self.account.return_value.get.side_effect = UnauthorizedError("plk_dummy_key")
        self.assertFalse(self.ns["prompt_playerok_api_key"](self.config))
        self.assertEqual(before, self.config)
        self.save.assert_not_called()
        self.assertNotIn("plk_dummy_key", repr(self.output.call_args_list))

    def test_wrong_account_is_rejected(self):
        self.api.update(api_key="plk_previous", api_account_id="different-account", api_key_required=True)
        self.assertFalse(self.ns["prompt_playerok_api_key"](self.config))
        self.save.assert_not_called()

    def test_key_only_mode_does_not_fall_back_to_old_cookie(self):
        self.api["api_key_required"] = True
        with self.assertRaises(UnauthorizedError):
            self.ns["playerok_account_kwargs"](self.config)

    def test_cancel_or_invalid_format_never_touches_network_or_settings(self):
        for value in ("", "token=old"):
            self.hidden.return_value = value
            self.assertFalse(self.ns["prompt_playerok_api_key"](self.config))
        self.account.assert_not_called()
        self.save.assert_not_called()


    def cli(self, prompt, previous, health_error=None):
        service = Mock()
        healthy = Mock(side_effect=[health_error, None]) if health_error else Mock()
        deploy = SimpleNamespace(ROOT=Path("/fake"), SERVICE="playerokuniversal", deployment_lock=lambda _: nullcontext(),
                                 active=lambda: True, healthy=healthy, run=service)
        self.ns.update(sett=SimpleNamespace(get=Mock(side_effect=[copy.deepcopy(self.config), copy.deepcopy(previous)])),
                       prompt_playerok_api_key=prompt, start_runtime=Mock(), stop_runtime=Mock(), nullcontext=nullcontext)
        extract({"configure_api_key"}, self.ns)
        return deploy, service, healthy

    def test_cli_rejected_key_never_stops_active_service(self):
        deploy, service, _ = self.cli(Mock(return_value=False), self.config)
        with patch.dict(sys.modules, {"deploy": deploy}):
            with self.assertRaises(SystemExit):
                self.ns["configure_api_key"](systemd=True)
        service.assert_not_called()
        self.save.assert_not_called()

    def test_cli_preserves_updates_while_validation_occurs(self):
        candidate = copy.deepcopy(self.config)
        candidate["playerok"]["api"].update(api_key="plk_new", api_key_required=True, api_account_id="acct-1")
        previous = copy.deepcopy(self.config)
        previous["playerok"]["auto_withdrawal"]["threshold_rub"] = 5678
        deploy, service, healthy = self.cli(Mock(return_value=candidate), previous)
        with patch.dict(sys.modules, {"deploy": deploy}):
            self.ns["configure_api_key"](systemd=True)
        expected = copy.deepcopy(previous)
        expected["playerok"]["api"].update(api_key="plk_new", api_key_required=True, api_account_id="acct-1")
        self.save.assert_called_once_with("bot_settings/config.json", expected)
        self.assertEqual([x.args for x in service.call_args_list], [("systemctl", "stop", "playerokuniversal"), ("systemctl", "start", "playerokuniversal")])
        healthy.assert_called_once()

    def test_cli_failed_restart_rolls_back_old_key_and_restarts_old_service(self):
        candidate = copy.deepcopy(self.config)
        candidate["playerok"]["api"].update(api_key="plk_new", api_key_required=True, api_account_id="acct-1")
        deploy, service, healthy = self.cli(Mock(return_value=candidate), self.config, health_error=RuntimeError("test"))
        with patch.dict(sys.modules, {"deploy": deploy}):
            with self.assertRaisesRegex(RuntimeError, "прежняя авторизация сохранена"):
                self.ns["configure_api_key"](systemd=True)
        self.assertEqual(self.save.call_count, 2)
        self.assertEqual(self.save.call_args.args[1], self.config)
        self.assertEqual([x.args[1] for x in service.call_args_list], ["stop", "start", "stop", "start"])
        self.assertEqual(healthy.call_count, 2)


if __name__ == "__main__":
    unittest.main()
