import textwrap
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from settings import Settings as sett

from .. import callback_datas as calls


PUBLISH_STATUSES = {
    "free": "🔵 Бесплатный",
    "premium": "🟣 Премиум",
    "last": "🟢 Прежний"
}


def restore_text():
    config = sett.get("config")

    sold = "✅" if config["playerok"]["auto_restore_items"]["sold"] else "❌"
    expired = "✅" if config["playerok"]["auto_restore_items"]["expired"] else "❌"
    all = "Все товары" if config["playerok"]["auto_restore_items"]["all"] else "Указанные товары"
    free = "✅" if config["playerok"]["auto_restore_items"]["free"] else "❌"
    premium = "✅" if config["playerok"]["auto_restore_items"]["premium"] else "❌"
    publish_status = PUBLISH_STATUSES.get(
        config["playerok"]["auto_restore_items"]["publish_status"], "Прежний"
    )
    recreate = "✅" if config["playerok"]["auto_restore_items"]["recreate"] else "❌"

    auto_restore_items = sett.get("auto_restore_items")
    included = len(auto_restore_items["included"])
    excluded = len(auto_restore_items["excluded"])

    data_replacement = len(sett.get("data_replacement"))

    txt = textwrap.dedent(f"""
        <b>♻️ Авто-восстановление</b>
        
        <b>🛒 Проданные:</b> {sold}
        <b>⏰ Истёкшие:</b> {expired}

        <b>🆓 Бесплатные:</b> {free}
        <b>🚀 Премиум:</b> {premium}

        <b>🏷️ Статус публикации:</b> {publish_status}
        <blockquote>«Прежний» — сохранить статус. Премиум восстанавливается платно даже при выборе бесплатного статуса.</blockquote>

        <b>🆕 Пересоздание:</b> {recreate}
        <blockquote>⚠️ Пересоздание создаёт новый товар и удаляет старый, если повторная публикация недоступна. Эти действия через ботов запрещены правилами Playerok.</blockquote>

        <b>🔄 Замена данных:</b> {data_replacement}
        <blockquote>Подменяет проданные данные перед публикацией.</blockquote>

        <b>📦 Восстанавливать:</b> {all}
        <blockquote>Все — кроме исключённых. Указанные — только включённые.</blockquote>

        <b>➕ Включенные:</b> {included}
        <b>➖ Исключенные:</b> {excluded}
    """)
    return txt


def restore_kb():
    config = sett.get("config")
    
    sold = "✅" if config["playerok"]["auto_restore_items"]["sold"] else "❌"
    expired = "✅" if config["playerok"]["auto_restore_items"]["expired"] else "❌"
    all = "Все товары" if config["playerok"]["auto_restore_items"]["all"] else "Указанные товары"
    free = "✅" if config["playerok"]["auto_restore_items"]["free"] else "❌"
    premium = "✅" if config["playerok"]["auto_restore_items"]["premium"] else "❌"
    publish_status = PUBLISH_STATUSES.get(
        config["playerok"]["auto_restore_items"]["publish_status"], "Прежний"
    )
    recreate = "✅" if config["playerok"]["auto_restore_items"]["recreate"] else "❌"

    auto_restore_items = sett.get("auto_restore_items")
    included = len(auto_restore_items["included"])
    excluded = len(auto_restore_items["excluded"])

    data_replacement = len(sett.get("data_replacement"))

    rows = [
        [
        InlineKeyboardButton(text=f"🛒 Проданные: {sold}", callback_data="switch_auto_restore_items_sold"),
        InlineKeyboardButton(text=f"⏰ Истёкшие: {expired}", callback_data="switch_auto_restore_items_expired")
        ],
        [
        InlineKeyboardButton(text=f"🆓 Бесплатные: {free}", callback_data="switch_auto_restore_items_free"),
        InlineKeyboardButton(text=f"💎 Премиум: {premium}", callback_data="switch_auto_restore_items_premium")
        ],
        [InlineKeyboardButton(text=f"🏷️ Статус публикации: {publish_status}", callback_data="switch_auto_restore_items_publish_status")],
        [InlineKeyboardButton(text=f"🆕 Пересоздание: {recreate}", callback_data="switch_auto_restore_items_recreate")],
        [InlineKeyboardButton(text=f"🔄 Замена данных: {data_replacement}", callback_data=calls.DataReplacementsPagination(page=0).pack())],
        [InlineKeyboardButton(text=f"📦 Восстанавливать: {all}", callback_data="switch_auto_restore_items_all")],
        [
        InlineKeyboardButton(text=f"➕ Включенные: {included}", callback_data=calls.IncludedRestoreItemsPagination(page=0).pack()),
        InlineKeyboardButton(text=f"➖ Исключенные: {excluded}", callback_data=calls.ExcludedRestoreItemsPagination(page=0).pack())
        ],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=calls.MenuNavigation(to="default").pack())]
    ]
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    return kb
