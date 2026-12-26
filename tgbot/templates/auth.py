import textwrap
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from settings import Settings as sett

from .. import callback_datas as calls


def auth_text():
    config = sett.get("config")
    
    api = config["playerok"]["api"]
    auth_mode = "✅ API-ключ" if api.get("api_key") else ("❌ Требуется API-ключ" if api.get("api_key_required") else ("⚠️ Устаревшие Cookie" if api.get("cookies") else "❌ Не задано"))
    return textwrap.dedent(f"""
        <b>🔒 Авторизация</b>

        <b>Playerok:</b> {auth_mode}
        API-ключ можно установить или заменить только в SSH-терминале.
        <code>sudo pluniversal api-key</code>
    """)


def auth_kb():
    rows = [
        [InlineKeyboardButton(text="🔑 Как подключить API-ключ", callback_data="enter_api_key")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=calls.MenuNavigation(to="default").pack())]
    ]
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    return kb


def auth_float_text(placeholder: str):
    txt = textwrap.dedent(f"""
        <b>🔒 Авторизация</b>
        \n{placeholder}
    """)
    return txt