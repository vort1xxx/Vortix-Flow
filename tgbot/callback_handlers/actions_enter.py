from aiogram import F, Router
from aiogram.types import CallbackQuery
from aiogram.fsm.context import FSMContext

from settings import Settings as sett
from core.withdrawal_threshold import DEFAULT_THRESHOLD_RUB
from utils import escape_html, binding_links

from .. import templates as templ
from .. import callback_datas as calls
from .. import states as states
from ..helpful import throw_float_message
from .navigation import *
from .pagination import *


router = Router()


@router.callback_query(calls.EnterFastReplyText.filter())
async def callback_enter_fast_reply_text(callback: CallbackQuery, callback_data: calls.EnterFastReplyText, state: FSMContext):
    await state.set_state(None)
    
    index = callback_data.index
    await state.update_data(fast_reply_index=index)

    data = await state.get_data()
    last_page = data.get("last_page", 0)

    fast_replies = sett.get("fast_replies")
    text = fast_replies[index]
    
    await state.set_state(states.SettingsStates.waiting_for_fast_reply_text)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.fast_replies_float_text(
            f"💬 Новый <b>быстрый ответ</b>:"
            f"\n\n・ <b>Текущий:</b> <blockquote>{text}</blockquote>"
        ),
        reply_markup=templ.back_kb(calls.FastRepliesPagination(page=last_page).pack()),
        callback=callback
    )


@router.callback_query(F.data == "enter_new_fast_reply_text")
async def callback_enter_new_fast_reply_text(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.SettingsStates.waiting_for_new_fast_reply_text)

    data = await state.get_data()
    last_page = data.get("last_page", 0)

    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.new_fast_reply_text(
            f"💬 Введите <b>быстрый ответ</b>:"
        ),
        reply_markup=templ.back_kb(calls.FastRepliesPagination(page=last_page).pack())
    )


@router.callback_query(F.data == "enter_chat_answer_message")
async def callback_enter_chat_answer_message(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.ActionsStates.waiting_for_chat_answer_message)
    await state.update_data(callback=callback)

    data = await state.get_data()
    chat = data.get("chat")

    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.chat_float_text(
            chat,
            f"💬 Введите <b>ответ</b>:"
            f"\n\n🖼️ Можно отправлять <b>изображения</b>"
        ),
        reply_markup=templ.back_kb(calls.ChatPage(id=chat.id).pack())
    )


@router.callback_query(F.data.in_({"enter_api_key", "enter_cookies", "enter_user_agent"}))
async def callback_enter_api_key(callback: CallbackQuery, state: FSMContext):
    await state.set_state(None)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.auth_float_text(
            "🔑 Ключ: https://playerok.com/api-keys. "
            "В SSH: <code>sudo pluniversal api-key</code>. "
            "Скрытый ввод и проверка ключа. "
            "Не отправляйте ключ или Cookie в Telegram."
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="auth").pack())
    )


@router.callback_query(F.data == "enter_pl_proxy")
async def callback_enter_pl_proxy(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.SettingsStates.waiting_for_pl_proxy)
    
    config = sett.get("config")
    proxy = config["playerok"]["api"]["proxy"] or "❌ Не задано"
    
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.conn_float_text(
            f"🌐 <b>Прокси Playerok</b> (user:pass@ip:port или ip:port):"
            f"\n\n・ <b>Текущий:</b> <code>{proxy}</code>"
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="conn").pack())
    )


@router.callback_query(F.data == "enter_tg_proxy")
async def callback_enter_tg_proxy(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.SettingsStates.waiting_for_tg_proxy)
    
    config = sett.get("config")
    proxy = config["telegram"]["api"]["proxy"] or "❌ Не задано"
    
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.conn_float_text(
            f"🌐 <b>Прокси Telegram</b> (user:pass@ip:port или ip:port):"
            f"\n\n・ <b>Текущий:</b> <code>{proxy}</code>"
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="conn").pack())
    )


@router.callback_query(F.data == "enter_tg_custom_api_url")
async def callback_enter_tg_custom_api_url(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.SettingsStates.waiting_for_tg_custom_api_url)

    config = sett.get("config")
    custom_api_url = config["telegram"]["api"]["custom_api_url"] or "❌ Не задано"

    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.conn_float_text(
            f"🔗 Введите <b>URL Telegram API</b>:"
            f"\n\n・ <b>Текущий:</b> <code>{custom_api_url}</code>"
            f"\n\n<blockquote>Вместо api.telegram.org, например https://tg-proxy.ваш-поддомен.workers.dev."
            f"\n\nПерезапустите бота.</blockquote>"
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="conn").pack())
    )


@router.callback_query(F.data == "enter_requests_timeout")
async def callback_enter_requests_timeout(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.SettingsStates.waiting_for_requests_timeout)
    
    config = sett.get("config")
    requests_timeout = config["playerok"]["api"]["requests_timeout"] or "❌ Не задано"
    
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.conn_float_text(
            f"📶 Введите <b>таймаут подключения</b> (сек.):"
            f"\n\n・ <b>Текущее:</b> <code>{requests_timeout}</code> сек."
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="conn").pack())
    )




@router.callback_query(F.data == "enter_new_included_restore_items")
async def callback_enter_new_included_restore_items(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    last_page = data.get("last_page", 0)
    
    await state.set_state(states.RestoreItemsStates.waiting_for_new_included_restore_items)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.new_restore_included_float_text(
            f"🔗 <b>Включить в авто-восстановление</b> по ссылке "
            f"(<code>https://playerok.com/products/...</code>):"
            f"\n\n📄 1 ссылка на строку или <b>.txt</b>."
        ),
        reply_markup=templ.back_kb(calls.IncludedRestoreItemsPagination(page=last_page).pack())
    )


@router.callback_query(F.data == "enter_new_excluded_restore_items")
async def callback_enter_new_excluded_restore_items(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    last_page = data.get("last_page", 0)
    
    await state.set_state(states.RestoreItemsStates.waiting_for_new_excluded_restore_items)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.new_restore_excluded_float_text(
            f"🔗 <b>Исключить из авто-восстановления</b> по ссылке "
            f"(<code>https://playerok.com/products/...</code>):"
            f"\n\n📄 1 ссылка на строку или <b>.txt</b>."
        ),
        reply_markup=templ.back_kb(calls.ExcludedRestoreItemsPagination(page=last_page).pack())
    )


@router.callback_query(F.data == "enter_new_included_complete_deal_items")
async def callback_enter_new_included_complete_deal_items(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    last_page = data.get("last_page", 0)
    
    await state.set_state(states.CompleteDealsStates.waiting_for_new_included_complete_deal_items)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.new_complete_included_float_text(
            f"🔗 <b>Включить в авто-подтверждение</b> по ссылке "
            f"(<code>https://playerok.com/products/...</code>):"
            f"\n\n📄 1 ссылка на строку или <b>.txt</b>."
        ),
        reply_markup=templ.back_kb(calls.IncludedCompleteDealsPagination(page=last_page).pack())
    )


@router.callback_query(F.data == "enter_new_excluded_complete_deal_items")
async def callback_enter_new_excluded_complete_deal_items(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    last_page = data.get("last_page", 0)
    
    await state.set_state(states.CompleteDealsStates.waiting_for_new_excluded_complete_deal_items)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.new_complete_excluded_float_text(
            f"🔗 <b>Исключить из авто-подтверждения</b> по ссылке "
            f"(<code>https://playerok.com/products/...</code>):"
            f"\n\n📄 1 ссылка на строку или <b>.txt</b>."
        ),
        reply_markup=templ.back_kb(calls.ExcludedCompleteDealsPagination(page=last_page).pack())
    )


@router.callback_query(F.data == "enter_auto_bump_items_interval")
async def callback_enter_auto_bump_items_interval(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.BumpItemsStates.waiting_for_bump_items_interval)
    
    config = sett.get("config")
    interval = config["playerok"]["auto_bump_items"]["interval"]
    
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.bump_float_text(
            f"⏰ Введите <b>интервал поднятия</b> (сек.):"
            f"\n\n・ <b>Текущее:</b> <code>{interval}</code> сек."
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="bump").pack())
    )


@router.callback_query(F.data == "enter_auto_bump_items_position")
async def callback_enter_auto_bump_items_position(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.BumpItemsStates.waiting_for_bump_items_position)

    config = sett.get("config")
    position = config["playerok"]["auto_bump_items"]["position"]

    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.bump_float_text(
            f"📊 Введите <b>порог позиции</b> для поднятия:"
            f"\n\n・ <b>Текущее:</b> <code>{position}</code>"
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="bump").pack())
    )


@router.callback_query(F.data == "enter_auto_bump_items_cooldown")
async def callback_enter_auto_bump_items_cooldown(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.BumpItemsStates.waiting_for_bump_items_cooldown)

    config = sett.get("config")
    cooldown = config["playerok"]["auto_bump_items"]["cooldown"]

    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.bump_float_text(
            f"🕒 Введите <b>паузу между поднятиями товара</b> (сек.):"
            f"\n\n・ <b>Текущее:</b> <code>{cooldown}</code> сек."
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="bump").pack())
    )


@router.callback_query(F.data == "enter_auto_bump_items_night_interval")
async def callback_enter_auto_bump_items_night_interval(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.BumpItemsStates.waiting_for_bump_items_night_interval)

    config = sett.get("config")
    interval = config["playerok"]["auto_bump_items"]["night"]["interval"]

    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.bump_float_text(
            f"⏰ Введите <b>ночной интервал поднятия</b> (сек.):"
            f"\n\n・ <b>Текущее:</b> <code>{interval}</code> сек."
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="bump").pack())
    )


@router.callback_query(F.data == "enter_auto_bump_items_night_position")
async def callback_enter_auto_bump_items_night_position(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.BumpItemsStates.waiting_for_bump_items_night_position)

    config = sett.get("config")
    position = config["playerok"]["auto_bump_items"]["night"]["position"]

    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.bump_float_text(
            f"📊 Введите ночной <b>порог позиции</b> для поднятия:"
            f"\n\n・ <b>Текущее:</b> <code>{position}</code>"
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="bump").pack())
    )


@router.callback_query(F.data == "enter_auto_bump_items_night_time_from")
async def callback_enter_auto_bump_items_night_time_from(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.BumpItemsStates.waiting_for_bump_items_night_time_from)

    config = sett.get("config")
    time_from = config["playerok"]["auto_bump_items"]["night"]["time_from"]

    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.bump_float_text(
            f"🕓 <b>Начало ночи</b> (<code>ЧЧ:ММ</code>, напр. <code>23:00</code>):"
            f"\n\n・ <b>Текущее:</b> <code>{time_from}</code>"
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="bump").pack())
    )


@router.callback_query(F.data == "enter_auto_bump_items_night_time_to")
async def callback_enter_auto_bump_items_night_time_to(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.BumpItemsStates.waiting_for_bump_items_night_time_to)

    config = sett.get("config")
    time_to = config["playerok"]["auto_bump_items"]["night"]["time_to"]

    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.bump_float_text(
            f"🕗 <b>Конец ночи</b> (<code>ЧЧ:ММ</code>, напр. <code>08:00</code>):"
            f"\n\n・ <b>Текущее:</b> <code>{time_to}</code>"
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="bump").pack())
    )


@router.callback_query(F.data == "enter_new_included_bump_items")
async def callback_enter_new_included_bump_items(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    last_page = data.get("last_page", 0)
    
    await state.set_state(states.BumpItemsStates.waiting_for_new_included_bump_items)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.new_bump_included_float_text(
            f"🔗 <b>Включить в авто-поднятие</b> по ссылке "
            f"(<code>https://playerok.com/products/...</code>):"
            f"\n\n📄 1 ссылка на строку или <b>.txt</b>."
        ),
        reply_markup=templ.back_kb(calls.IncludedBumpItemsPagination(page=last_page).pack())
    )


@router.callback_query(F.data == "enter_new_excluded_bump_items")
async def callback_enter_new_excluded_bump_items(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    last_page = data.get("last_page", 0)
    
    await state.set_state(states.BumpItemsStates.waiting_for_new_excluded_bump_items)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.new_bump_excluded_float_text(
            f"🔗 <b>Исключить из авто-поднятия</b> по ссылке "
            f"(<code>https://playerok.com/products/...</code>):"
            f"\n\n📄 1 ссылка на строку или <b>.txt</b>."
        ),
        reply_markup=templ.back_kb(calls.ExcludedBumpItemsPagination(page=last_page).pack())
    )


@router.callback_query(F.data == "enter_new_custom_command")
async def callback_enter_new_custom_command(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    last_page = data.get("last_page", 0)
    
    await state.set_state(states.CustomCommandsStates.waiting_for_new_custom_command)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.new_comm_float_text(f"⌨️ <b>Новая команда</b> (напр. <code>!тест</code>):"),
        reply_markup=templ.back_kb(calls.CustomCommandsPagination(page=last_page).pack())
    )


@router.callback_query(F.data == "enter_custom_command_answer")
async def callback_enter_custom_command_answer(callback: CallbackQuery, state: FSMContext):
    try:
        await state.set_state(None)

        data = await state.get_data()
        last_page = data.get("last_page", 0)
        
        command = data.get("custom_command")
        if not command:
            return await callback_custom_commands_pagination(
                callback, calls.CustomCommandsPagination(page=last_page), state
            )
        
        await state.set_state(states.CustomCommandsStates.waiting_for_custom_command_answer)
        custom_commands = sett.get("custom_commands")
        custom_command_answer = "\n".join(custom_commands[command]) or "❌ Не задано"
        
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.comm_page_float_text(
                f"💬 <b>Новый ответ</b> команды <code>{command}</code>:"
                f"\n\n・ <b>Текущее:</b> <blockquote>{custom_command_answer}</blockquote>"
            ),
            reply_markup=templ.back_kb(calls.CustomCommandPage(command=command).pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.comm_page_float_text(e),
            reply_markup=templ.back_kb(calls.CustomCommandsPagination(page=last_page).pack())
        )


@router.callback_query(F.data == "enter_new_auto_delivery_items")
async def callback_enter_new_auto_delivery_items(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    last_page = data.get("last_page", 0)
    
    await state.set_state(states.AutoDeliveriesStates.waiting_for_new_auto_delivery_items)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.new_deliv_float_text(
            f"🔗 <b>Товар для авто-выдачи</b> по ссылке "
            f"(<code>https://playerok.com/products/...</code>):"
            f"\n\n📄 1 ссылка на строку или <b>.txt</b>."
        ),
        reply_markup=templ.back_kb(calls.AutoDeliveriesPagination(page=last_page).pack())
    )


@router.callback_query(F.data == "enter_auto_delivery_items")
async def callback_enter_auto_delivery_items(callback: CallbackQuery, state: FSMContext):
    try:
        data = await state.get_data()
        last_page = data.get("last_page", 0)
        
        index = data.get("auto_delivery_index")
        if index is None:
            return await callback_auto_deliveries_pagination(
                callback, calls.AutoDeliveriesPagination(page=last_page), state
            )
        
        await state.set_state(states.AutoDeliveriesStates.waiting_for_auto_delivery_items)
        auto_deliveries = sett.get("auto_deliveries")
        current = binding_links(auto_deliveries[index])
        
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.deliv_page_float_text(
                f"🔗 Отправьте <b>ссылки на товары для авто-выдачи</b>:"
                f"\n\n📄 1 ссылка на строку или <b>.txt</b>."
                f"\n\n・ <b>Текущее:</b> {current}"
            ),
            reply_markup=templ.back_kb(calls.AutoDeliveryPage(index=index).pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.deliv_page_float_text(e),
            reply_markup=templ.back_kb(calls.AutoDeliveriesPagination(page=last_page).pack())
        )


@router.callback_query(F.data == "enter_auto_delivery_message")
async def callback_enter_auto_delivery_message(callback: CallbackQuery, state: FSMContext):
    try:
        data = await state.get_data()
        last_page = data.get("last_page", 0)
        
        index = data.get("auto_delivery_index")
        if index is None:
            return await callback_auto_deliveries_pagination(
                callback, calls.AutoDeliveriesPagination(page=last_page), state
            )
        
        await state.set_state(states.AutoDeliveriesStates.waiting_for_auto_delivery_message)
        auto_deliveries = sett.get("auto_deliveries")
        auto_delivery_message = "\n".join(auto_deliveries[index]["message"]) or "❌ Не задано"
        
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.deliv_page_float_text(
                f"💬 <b>Новое сообщение</b> после покупки:"
                f"\n\n・ <b>Текущее:</b> <blockquote>{auto_delivery_message}</blockquote>"
            ),
            reply_markup=templ.back_kb(calls.AutoDeliveryPage(index=index).pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.deliv_page_float_text(e),
            reply_markup=templ.back_kb(calls.AutoDeliveriesPagination(page=last_page).pack())
        )


@router.callback_query(F.data == "enter_auto_delivery_goods_add")
async def callback_enter_auto_delivery_goods_add(callback: CallbackQuery, state: FSMContext):
    try:
        data = await state.get_data()
        last_page = data.get("last_page", 0)
        
        index = data.get("auto_delivery_index")
        if index is None:
            return await callback_auto_deliveries_pagination(
                callback, calls.AutoDeliveriesPagination(page=last_page), state
            )
        
        await state.set_state(states.AutoDeliveriesStates.waiting_for_auto_delivery_goods_add)
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.new_deliv_goods_float_text(
                f"📦 Добавьте <b>товары для поштучной выдачи</b> (1 товар на строку):"
                f"\n\n📄 Можно <b>.txt</b>."
            ),
            reply_markup=templ.back_kb(calls.DelivGoodsPagination(page=last_page).pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.new_deliv_goods_float_text(e),
            reply_markup=templ.back_kb(calls.DelivGoodsPagination(page=last_page).pack())
        )


@router.callback_query(F.data == "enter_new_data_replacement_items")
async def callback_enter_new_data_replacement_items(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    last_page = data.get("last_page", 0)

    await state.set_state(states.DataReplacementStates.waiting_for_new_data_replacement_items)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.new_data_replacement_float_text(
            f"🔗 <b>Товар для замены данных</b> по ссылке "
            f"(<code>https://playerok.com/products/...</code>):"
            f"\n\n📄 1 ссылка на строку или <b>.txt</b>."
        ),
        reply_markup=templ.back_kb(calls.DataReplacementsPagination(page=last_page).pack())
    )


@router.callback_query(F.data == "enter_data_replacement_items")
async def callback_enter_data_replacement_items(callback: CallbackQuery, state: FSMContext):
    try:
        data = await state.get_data()
        last_page = data.get("last_page", 0)

        index = data.get("data_replacement_index")
        if index is None:
            return await callback_data_replacements_pagination(
                callback, calls.DataReplacementsPagination(page=last_page), state
            )

        await state.set_state(states.DataReplacementStates.waiting_for_data_replacement_items)
        data_replacement = sett.get("data_replacement")
        current = binding_links(data_replacement[index])

        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.data_replacement_float_text(
                f"🔗 Отправьте <b>ссылки на товары для замены данных</b>:"
                f"\n\n📄 1 ссылка на строку или <b>.txt</b>."
                f"\n\n・ <b>Текущее:</b> {current}"
            ),
            reply_markup=templ.back_kb(calls.DataReplacementPage(index=index).pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.data_replacement_float_text(e),
            reply_markup=templ.back_kb(calls.DataReplacementsPagination(page=last_page).pack())
        )


@router.callback_query(F.data == "enter_data_replacement_separator")
async def callback_enter_data_replacement_separator(callback: CallbackQuery, state: FSMContext):
    try:
        data = await state.get_data()
        last_page = data.get("last_page", 0)

        index = data.get("data_replacement_index")
        if index is None:
            return await callback_data_replacements_pagination(
                callback, calls.DataReplacementsPagination(page=last_page), state
            )

        await state.set_state(states.DataReplacementStates.waiting_for_data_replacement_separator)
        data_replacement = sett.get("data_replacement")
        separator = escape_html(data_replacement[index].get("separator") or ":")

        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.data_replacement_float_text(
                f"🔣 Введите <b>разделитель значений</b>:"
                f"\n\n・ <b>Текущий:</b> <code>{separator}</code>"
            ),
            reply_markup=templ.back_kb(calls.DataReplacementPage(index=index).pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.data_replacement_float_text(e),
            reply_markup=templ.back_kb(calls.DataReplacementsPagination(page=last_page).pack())
        )


@router.callback_query(F.data == "enter_data_replacement_values_add")
async def callback_enter_data_replacement_values_add(callback: CallbackQuery, state: FSMContext):
    try:
        data = await state.get_data()
        last_page = data.get("last_page", 0)
        values_page = data.get("data_replacement_values_page", 0)

        index = data.get("data_replacement_index")
        if index is None:
            return await callback_data_replacements_pagination(
                callback, calls.DataReplacementsPagination(page=last_page), state
            )

        separator = sett.get("data_replacement")[index].get("separator") or ":"
        await state.set_state(states.DataReplacementStates.waiting_for_data_replacement_values_add)
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.new_data_replacement_values_float_text(
                f"💽 Отправьте <b>данные</b> для замены (1 набор на строку, "
                f"разделитель <code>{escape_html(separator)}</code>):"
                f"\n\n📄 Можно <b>.txt</b>."
            ),
            reply_markup=templ.back_kb(calls.DataReplacementValuesPagination(page=values_page).pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.new_data_replacement_values_float_text(e),
            reply_markup=templ.back_kb(calls.DataReplacementsPagination(page=last_page).pack())
        )


@router.callback_query(F.data == "enter_auto_withdrawal_threshold")
async def callback_enter_auto_withdrawal_threshold(callback: CallbackQuery, state: FSMContext):
    config = sett.get("config")
    if (callback.message is None or callback.message.chat.type != "private"
            or callback.from_user.id not in config["telegram"]["bot"]["signed_users"]):
        return await callback.answer("Недоступно", show_alert=True)
    withdrawal = config["playerok"]["auto_withdrawal"]
    if withdrawal["enabled"]:
        return await callback.answer("Сначала выключи автовывод.", show_alert=True)
    threshold = withdrawal.get("threshold_rub", DEFAULT_THRESHOLD_RUB)
    await state.set_state(states.SettingsStates.waiting_for_auto_withdrawal_threshold)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.withdrawal_float_text(
            f"💰 Введи порог в целых рублях (от 500). Текущий: <b>{threshold} ₽</b>.\n"
            "Автовывод — только при доступном остатке строго выше порога."
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="withdrawal").pack()),
        callback=callback,
    )


@router.callback_query(F.data == "enter_auto_withdrawal_interval")
async def callback_enter_auto_withdrawal_interval(callback: CallbackQuery, state: FSMContext):
    await state.set_state(None)

    config = sett.get("config")
    interval = config["playerok"]["auto_withdrawal"]["interval"]

    await state.set_state(states.SettingsStates.waiting_for_auto_withdrawal_interval)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.withdrawal_float_text(
            f"⏰ Введите <b>интервал вывода</b> (сек.):"
            f"\n\n・ <b>Текущее:</b> <code>{interval}</code> сек."
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="withdrawal").pack())
    )


@router.callback_query(F.data == "enter_usdt_address")
async def callback_enter_usdt_address(callback: CallbackQuery, state: FSMContext):
    await state.set_state(None)

    await state.set_state(states.SettingsStates.waiting_for_usdt_address)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.withdrawal_usdt_float_text(
            f"💲 Введите <b>адрес USDT</b> (TRC20):"
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="withdrawal").pack())
    )


@router.callback_query(F.data == "enter_message_text")
async def callback_enter_message_text(callback: CallbackQuery, state: FSMContext):
    try:
        data = await state.get_data()
        last_page = data.get("last_page", 0)
        
        message_id = data.get("message_id")
        if not message_id:
            return await callback_messages_pagination(
                callback, calls.MessagesPagination(page=last_page), state
            )
        
        await state.set_state(states.MessagesStates.waiting_for_message_text)
        messages = sett.get("messages")
        mess_text = "\n".join(messages[message_id]["text"]) or "❌ Не задано"
        
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.mess_float_text(
                f"💬 <b>Новый текст</b> <code>{message_id}</code>:"
                f"\n\n・ <b>Текущее:</b> <blockquote>{escape_html(mess_text)}</blockquote>"
            ),
            reply_markup=templ.back_kb(calls.MessagePage(message_id=message_id).pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.mess_float_text(e),
            reply_markup=templ.back_kb(calls.MessagePage(message_id=message_id).pack())
        )


@router.callback_query(F.data == "enter_notifications_chat_id")
async def callback_enter_notifications_chat_id(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.SettingsStates.waiting_for_notifications_chat_id)
    
    config = sett.get("config")
    chat_id = config["playerok"]["notifications"]["chat_id"] or "Текущий"
    
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.notifications_float_text(
            f"💬 <b>Чат уведомлений</b> (ID или юзернейм):"
            f"\n\n・ <b>Текущий:</b> {chat_id}"
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="notifications").pack())
    )


@router.callback_query(F.data == "enter_logs_max_file_size")
async def callback_enter_logs_max_file_size(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.SettingsStates.waiting_for_logs_max_file_size)
    
    config = sett.get("config")
    max_file_size = config["logs"]["max_file_size"] or "❌ Не указано"
    
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.logs_float_text(
            f"📄 <b>Макс. размер логов</b> (MB):"
            f"\n\n・ <b>Текущее:</b> <b>{max_file_size} MB</b>"
        ),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="logs").pack())
    )


@router.callback_query(F.data == "enter_items_filter_game_name")
async def callback_enter_items_filter_game_name(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.ActionsStates.waiting_for_items_game_name)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.items_float_text("🎮 Введите <b>название игры</b>:"),
        reply_markup=templ.back_kb("items_filter")
    )


@router.callback_query(F.data == "enter_transactions_filter_min_value")
async def callback_enter_transactions_filter_min_value(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.ActionsStates.waiting_for_trans_min_value)
    await state.update_data(callback=callback)

    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.transactions_float_text("💰 Введите <b>минимальную сумму</b> транзакций:"),
        reply_markup=templ.back_kb("transactions_filter")
    )


@router.callback_query(F.data == "enter_transactions_filter_max_value")
async def callback_enter_transactions_filter_max_value(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.ActionsStates.waiting_for_trans_max_value)
    await state.update_data(callback=callback)
    
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.transactions_float_text("💰 Введите <b>максимальную сумму</b> транзакций:"),
        reply_markup=templ.back_kb("transactions_filter")
    )


@router.callback_query(F.data == "enter_transactions_filter_from_date")
async def callback_enter_transactions_filter_from_date(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.ActionsStates.waiting_for_trans_from_date)
    await state.update_data(callback=callback)
    
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.transactions_float_text(
            "📅 <b>Дата с</b> (<code>дд.мм.гггг</code>, напр. <code>01.05.2026</code>):"
        ),
        reply_markup=templ.back_kb("transactions_filter")
    )


@router.callback_query(F.data == "enter_transactions_filter_to_date")
async def callback_enter_transactions_filter_to_date(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.ActionsStates.waiting_for_trans_to_date)
    await state.update_data(callback=callback)
    
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.transactions_float_text(
            "📅 <b>Дата по</b> (<code>дд.мм.гггг</code>, напр. <code>01.05.2026</code>):"
        ),
        reply_markup=templ.back_kb("transactions_filter")
    )


@router.callback_query(F.data == "enter_reviews_filter_game_name")
async def callback_enter_reviews_filter_game_name(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.ActionsStates.waiting_for_reviews_game_name)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.reviews_float_text("🎮 Введите <b>название игры</b>:"),
        reply_markup=templ.back_kb("reviews_filter")
    )


@router.callback_query(F.data == "enter_reviews_filter_min_item_price")
async def callback_enter_reviews_filter_min_value(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.ActionsStates.waiting_for_reviews_min_item_price)
    await state.update_data(callback=callback)

    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.reviews_float_text("💰 Введите <b>минимальную цену</b> товаров:"),
        reply_markup=templ.back_kb("reviews_filter")
    )


@router.callback_query(F.data == "enter_reviews_filter_max_item_price")
async def callback_enter_reviews_filter_max_value(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.ActionsStates.waiting_for_reviews_max_item_price)
    await state.update_data(callback=callback)
    
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.reviews_float_text("💰 Введите <b>максимальную цену</b> товаров:"),
        reply_markup=templ.back_kb("reviews_filter")
    )


@router.callback_query(F.data == "enter_current_password")
async def callback_enter_current_password(callback: CallbackQuery, state: FSMContext):
    await state.set_state(states.SystemStates.waiting_for_current_password)

    data = await state.get_data()
    last_page = data.get("last_page", 0)
    
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.signed_users_float_text("🔒 Введите <b>текущий ключ-пароль</b>:"),
        reply_markup=templ.back_kb(calls.SignedUsersPagination(page=last_page).pack())
    )