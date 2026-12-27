"""Exercise the real Telegram callback/state handlers without a running bot."""
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from aiogram.types import CallbackQuery, Chat, Message, User

from core import github_modules as g, modules
from core.tests.test_github_modules import plugin
from tgbot import states
from tgbot.callback_handlers import actions_other
from tgbot.handlers import states_settings


class GitHubHandlerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "modules"
        self.settings = {"telegram": {"bot": {"signed_users": [42]}}}
        self.user = User(id=42, is_bot=False, first_name="Test")
        self.bot_user = User(id=100, is_bot=True, first_name="Bot")
        self.chat = Chat(id=42, type="private")
        self.state = SimpleNamespace(get_data=AsyncMock(return_value={"last_page": 2}), set_state=AsyncMock())
        self.menu = AsyncMock()
        self.float = AsyncMock()
        for patcher in (patch.object(states_settings.sett, "get", return_value=self.settings),
                        patch.object(states_settings, "throw_float_message", self.float),
                        patch.object(actions_other, "throw_float_message", self.menu),
                        patch.object(modules, "MODULES_DIR", str(self.path))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def message(self, text=None, user=None, chat=None, document=None):
        return Message(message_id=7, date=1, chat=chat or self.chat, from_user=user or self.user,
                       text=text, document=document)

    async def test_real_menu_and_text_route_install_two_modules(self):
        callback = CallbackQuery(id="1", from_user=self.user, chat_instance="fake",
                                 message=self.message(user=self.bot_user, text="Модули"), data="send_module_file")
        await actions_other.router.propagate_event(update_type="callback_query", event=callback,
                                                    state=self.state)
        self.state.set_state.assert_awaited_with(states.SettingsStates.waiting_for_module_file)
        menu = self.menu.call_args.kwargs["text"]
        self.assertIn("ссылок", menu)
        self.assertIn("доверенные", menu)
        def download(url, target):
            name = url.split("/")[4]
            target.write_bytes(plugin(name))
            return True
        with patch.object(g, "_download", side_effect=download):
            await states_settings.router.propagate_event(
                update_type="message", event=self.message("https://github.com/test/alpha\nhttps://github.com/test/beta.git"),
                state=self.state, raw_state=states.SettingsStates.waiting_for_module_file.state)
        self.assertTrue((self.path / "alpha/__init__.py").is_file())
        self.assertTrue((self.path / "beta/__init__.py").is_file())
        self.state.set_state.assert_awaited_with(None)
        text = self.float.call_args.kwargs["text"]
        self.assertIn("✅ test/alpha: alpha", text)
        self.assertIn("✅ test/beta: beta", text)
        self.assertIn("/restart", text)

    async def test_unauthorized_state_does_not_download(self):
        self.user = User(id=77, is_bot=False, first_name="Other")
        with patch.object(g, "install_links") as install:
            await states_settings.router.propagate_event(update_type="message", event=self.message("https://github.com/test/alpha"),
                state=self.state, raw_state=states.SettingsStates.waiting_for_module_file.state)
            install.assert_not_called()
        self.state.set_state.assert_awaited_with(None)
        self.float.assert_not_awaited()

    async def test_group_state_does_not_download(self):
        with patch.object(g, "install_links") as install:
            await states_settings.router.propagate_event(update_type="message", event=self.message("https://github.com/test/alpha", chat=Chat(id=-10, type="group")),
                state=self.state, raw_state=states.SettingsStates.waiting_for_module_file.state)
            install.assert_not_called()

    async def test_mixed_results_and_invalid_limits(self):
        with patch.object(g, "install_links", return_value=[g.InstallResult("test/alpha", ("alpha",)),
                                                             g.InstallResult("test/beta", error="Нет модуля")]):
            await states_settings.handler_waiting_for_module_links(self.message("links"), self.state)
        self.assertIn("❌ test/beta: Нет модуля", self.float.call_args.kwargs["text"])
        self.assertIn("/restart", self.float.call_args.kwargs["text"])
        await states_settings.handler_waiting_for_module_links(self.message(" ".join(["https://github.com/a/b"]*11)), self.state)
        self.assertIn("Не больше 10", self.float.call_args.kwargs["text"])
        self.assertNotIn("/restart", self.float.call_args.kwargs["text"])

    async def test_zip_import_route_retained(self):
        from aiogram.types import Document
        message = self.message(document=Document(file_id="test", file_unique_id="test", file_name="test.zip", file_size=10))
        bot = SimpleNamespace(download=AsyncMock())
        with patch.object(states_settings, "prepare_module_import_dir", return_value=str(self.root)), \
             patch.object(states_settings, "clear_module_import_dir"), patch.object(states_settings, "clear_temp_dir"), \
             patch.object(states_settings, "import_modules_from_archive", return_value=["example"]) as importer:
            await states_settings.router.propagate_event(update_type="message", event=message, bot=bot, state=self.state,
                raw_state=states.SettingsStates.waiting_for_module_file.state)
        bot.download.assert_awaited_once()
        importer.assert_called_once()
        self.assertIn("Модуль импортирован", self.float.call_args.kwargs["text"])
