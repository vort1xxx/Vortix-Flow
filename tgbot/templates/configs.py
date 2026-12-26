import textwrap
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from core.configs import BACKUPS_DIR, MAX_BACKUPS

from .. import callback_datas as calls


def configs_text():
    txt = textwrap.dedent(f"""
        <b>🗂 Конфиги</b>

        <b>Основной конфиг</b> — config.json.
        <b>Все конфиги</b> — bot_settings.
        <b>Конфиги + дата</b> — настройки и bot_data.
        <b>Полный экспорт</b> — настройки, данные, модули (в т.ч. отключённые), группы, отчёты и бэкапы. Для переноса распакуйте в папку остановленного бота.
        <b>Бэкап</b> — {BACKUPS_DIR}. Бэкап перед импортом; хранится до {MAX_BACKUPS} копий.

        ❗ <b>Не делитесь конфигами</b>: содержат Cookie, токен Telegram и пароль. Ключ Playerok не экспортируется; задайте его через SSH: <code>sudo pluniversal api-key</code>.
    """)
    return txt


def configs_kb():
    rows = [
        [InlineKeyboardButton(text="📄 Основной конфиг", callback_data="export_main_config")],
        [InlineKeyboardButton(text="📦 Все конфиги", callback_data="export_all_configs")],
        [InlineKeyboardButton(text="🗃 Конфиги + дата", callback_data="export_full_configs")],
        [InlineKeyboardButton(text="🗄 Полный экспорт", callback_data="export_complete_configs")],
        [InlineKeyboardButton(text="📥 Импортировать", callback_data="send_config_file")],
        [InlineKeyboardButton(text="💾 Создать бэкап", callback_data="make_config_backup")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=calls.MenuNavigation(to="default").pack())]
    ]
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    return kb


def configs_secrets_kb():
    rows = [
        [InlineKeyboardButton(text="🔑 Перенести креды из файла", callback_data="import_config_take_secrets")],
        [InlineKeyboardButton(text="🛡 Оставить текущие", callback_data="import_config_keep_secrets")],
        [InlineKeyboardButton(text="❌ Отменить", callback_data="import_config_cancel")]
    ]
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    return kb


def configs_float_text(placeholder: str):
    txt = textwrap.dedent(f"""
        <b>🗂 Конфиги</b>
        \n{placeholder}
    """)
    return txt
