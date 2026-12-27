import asyncio
import os
import traceback
from html import escape
from logging import getLogger
from aiogram import types, Router, Bot, F
from aiogram.fsm.context import FSMContext

from settings import Settings as sett
from core.withdrawal_threshold import parse_threshold_rub
from core.configs import (
    MAX_IMPORT_SIZE,
    SUPPORTED_EXTENSIONS,
    safe_file_name,
    prepare_import_dir,
    clear_import_dir,
    clear_temp_dir,
    peek_import
)
from core.modules import (
    MODULE_EXTENSIONS,
    MAX_MODULE_SIZE,
    ModuleImportError,
    prepare_module_import_dir,
    clear_module_import_dir,
    import_modules_from_archive
)

from .. import templates as templ
from .. import states
from .. import callback_datas as calls
from ..helpful import throw_float_message

from utils import (
    is_proxy_valid,
    is_proxy_working,
    is_url_valid,
    is_custom_api_url_working,
    normalize_custom_api_url
)


logger = getLogger("universal.telegram")

router = Router()


# Retain handlers for old FSM states after a running installation is upgraded.
@router.message(states.SettingsStates.waiting_for_cookies, F.text)
@router.message(states.SettingsStates.waiting_for_user_agent, F.text)
async def handler_retired_login(message: types.Message, state: FSMContext):
    await state.set_state(None)
    try:
        await message.delete()
    except Exception:
        pass
    await message.answer(
        "SSH: sudo pluniversal api-key. "
        "Не отправляйте секреты в Telegram. Отзовите отправленный ключ в Playerok."
    )


@router.message(states.SettingsStates.waiting_for_pl_proxy, F.text)
async def handler_waiting_for_pl_proxy(message: types.Message, state: FSMContext):
    try:
        await state.set_state(None)
        
        proxy = message.text
        
        if len(proxy) <= 3:
            raise Exception("❌ Слишком короткое значение")
        if not is_proxy_valid(proxy):
            raise Exception("❌ Формат прокси: user:pass@ip:port или ip:port")
        if not await asyncio.to_thread(is_proxy_working, proxy):
            raise Exception("❌ Прокси не подключается к Playerok")

        config = sett.get("config")
        config["playerok"]["api"]["proxy"] = proxy
        sett.set("config", config)
        
        await throw_float_message(
            state=state,
            message=message,
            text=templ.auth_float_text(f"✅ <b>Прокси для Playerok</b>: <b>{proxy}</b>"),
            reply_markup=templ.back_kb(calls.MenuNavigation(to="conn").pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=message,
            text=templ.auth_float_text(e), 
            reply_markup=templ.back_kb(calls.MenuNavigation(to="conn").pack())
        )


@router.message(states.SettingsStates.waiting_for_tg_proxy, F.text)
async def handler_waiting_for_tg_proxy(message: types.Message, state: FSMContext):
    try:
        await state.set_state(None)
        
        proxy = message.text
        
        if len(proxy) <= 3:
            raise Exception("❌ Слишком короткое значение")
        if not is_proxy_valid(proxy):
            raise Exception("❌ Формат прокси: user:pass@ip:port или ip:port")
        if not await asyncio.to_thread(is_proxy_working, proxy, "https://api.telegram.org/"):
            raise Exception("❌ Прокси не подключается к api.telegram.org")

        config = sett.get("config")
        config["telegram"]["api"]["proxy"] = proxy
        sett.set("config", config)
        
        await throw_float_message(
            state=state,
            message=message,
            text=templ.auth_float_text(f"✅ <b>Прокси для Telegram</b>: <b>{proxy}</b>"),
            reply_markup=templ.back_kb(calls.MenuNavigation(to="conn").pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=message,
            text=templ.auth_float_text(e), 
            reply_markup=templ.back_kb(calls.MenuNavigation(to="conn").pack())
        )


@router.message(states.SettingsStates.waiting_for_tg_custom_api_url, F.text)
async def handler_waiting_for_tg_custom_api_url(message: types.Message, state: FSMContext):
    try:
        await state.set_state(None)

        cust_api_url = normalize_custom_api_url(message.text.strip())

        if not is_url_valid(cust_api_url):
            raise Exception("❌ Формат URL: https://tg-proxy.ваш-поддомен.workers.dev")
        if not await asyncio.to_thread(is_custom_api_url_working, cust_api_url):
            raise Exception("❌ Telegram API не отвечает: проверьте прокси")

        config = sett.get("config")
        config["telegram"]["api"]["custom_api_url"] = cust_api_url
        sett.set("config", config)

        await throw_float_message(
            state=state,
            message=message,
            text=templ.conn_float_text(
                f"✅ <b>Кастомный URL Telegram API</b>: <b>{cust_api_url}</b>"
                f"\n\n❗ Требуется перезапуск бота"
            ),
            reply_markup=templ.back_kb(calls.MenuNavigation(to="conn").pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=message,
            text=templ.conn_float_text(e),
            reply_markup=templ.back_kb(calls.MenuNavigation(to="conn").pack())
        )


@router.message(states.SettingsStates.waiting_for_requests_timeout, F.text)
async def handler_waiting_for_requests_timeout(message: types.Message, state: FSMContext):
    try:
        await state.set_state(None)
        
        timeout = message.text
        
        if not timeout.isdigit():
            raise Exception("❌ Введите число")
        if int(timeout) < 0:
            raise Exception("❌ Слишком низкое значение")

        config = sett.get("config")
        config["playerok"]["api"]["requests_timeout"] = int(timeout)
        sett.set("config", config)

        await throw_float_message(
            state=state,
            message=message,
            text=templ.conn_float_text(f"✅ <b>Таймаут запросов</b>: <b>{timeout}</b> сек."),
            reply_markup=templ.back_kb(calls.MenuNavigation(to="conn").pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=message,
            text=templ.conn_float_text(e), 
            reply_markup=templ.back_kb(calls.MenuNavigation(to="conn").pack())
        )


@router.message(states.SettingsStates.waiting_for_listener_requests_delay, F.text)
async def handler_waiting_for_listener_requests_delay(message: types.Message, state: FSMContext):
    try:
        await state.set_state(None)
        
        delay = message.text
        
        if not delay.isdigit():
            raise Exception("❌ Введите число")
        if int(delay) < 0:
            raise Exception("❌ Слишком низкое значение")

        config = sett.get("config")
        config["playerok"]["api"]["listener_requests_delay"] = int(delay)
        sett.set("config", config)

        await throw_float_message(
            state=state,
            message=message,
            text=templ.conn_float_text(f"✅ <b>Периодичность запросов</b>: <b>{delay}</b>"),
            reply_markup=templ.back_kb(calls.MenuNavigation(to="conn").pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=message,
            text=templ.conn_float_text(e), 
            reply_markup=templ.back_kb(calls.MenuNavigation(to="conn").pack())
        )


@router.message(states.SettingsStates.waiting_for_notifications_chat_id, F.text)
async def handler_waiting_for_notifications_chat_id(message: types.Message, state: FSMContext):
    try:
        await state.set_state(None)
        
        chat_input = message.text
        
        if len(chat_input) < 0:
            raise Exception("❌ Слишком низкое значение")
        
        if chat_input.isdigit(): 
            chat_id = "-100" + str(chat_input).replace("-100", "")
        else: 
            chat_id = "@" + str(chat_input).replace("@", "")
        
        config = sett.get("config")
        config["playerok"]["notifications"]["chat_id"] = chat_id
        sett.set("config", config)

        await throw_float_message(
            state=state,
            message=message,
            text=templ.notifications_float_text(f"✅ <b>Чат для уведомлений</b>: <b>{chat_id}</b>"),
            reply_markup=templ.back_kb(calls.MenuNavigation(to="notifications").pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=message,
            text=templ.notifications_float_text(e), 
            reply_markup=templ.back_kb(calls.MenuNavigation(to="notifications").pack())
        )


@router.message(states.SettingsStates.waiting_for_auto_withdrawal_threshold, F.text)
async def handler_waiting_for_auto_withdrawal_threshold(message: types.Message, state: FSMContext):
    config = sett.get("config")
    if (message.chat.type != "private" or message.from_user is None
            or message.from_user.id not in config["telegram"]["bot"]["signed_users"]):
        await state.set_state(None)
        return
    withdrawal = config["playerok"]["auto_withdrawal"]
    if withdrawal["enabled"]:
        await state.set_state(None)
        result = "Сначала выключи автовывод."
    else:
        try:
            threshold = parse_threshold_rub(message.text)
        except ValueError as exc:
            result = str(exc)
        else:
            withdrawal["threshold_rub"] = threshold
            sett.set("config", config)
            await state.set_state(None)
            result = f"✅ Новый порог: <b>{threshold} ₽</b>. Автовывод не включён."
    await throw_float_message(
        state=state,
        message=message,
        text=templ.withdrawal_float_text(result),
        reply_markup=templ.back_kb(calls.MenuNavigation(to="withdrawal").pack()),
    )


@router.message(states.SettingsStates.waiting_for_auto_withdrawal_interval, F.text)
async def handler_waiting_for_auto_withdrawal_interval(message: types.Message, state: FSMContext):
    try:
        await state.set_state(None)
        
        interval = message.text
        
        if not interval.isdigit():
            raise Exception("❌ Введите число")
        if int(interval) <= 1:
            raise Exception("❌ Слишком низкое значение")
        
        interval_int = int(interval)

        config = sett.get("config")
        config["playerok"]["auto_withdrawal"]["interval"] = interval_int
        sett.set("config", config)

        await throw_float_message(
            state=state,
            message=message,
            text=templ.withdrawal_float_text(f"✅ <b>Интервал вывода</b>: <b>{interval_int}</b>"),
            reply_markup=templ.back_kb(calls.MenuNavigation(to="withdrawal").pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=message,
            text=templ.withdrawal_float_text(e), 
            reply_markup=templ.back_kb(calls.MenuNavigation(to="withdrawal").pack())
        )


@router.message(states.SettingsStates.waiting_for_sbp_bank_phone_number, F.text)
async def handler_waiting_for_sbp_bank_phone_number(message: types.Message, state: FSMContext):
    try:
        await state.set_state(None)
        
        data = await state.get_data()
        sbp_bank_id = data.get("sbp_bank_id")
        
        phone_number = message.text
        
        if not phone_number.isdigit():
            raise Exception("❌ Неверный номер телефона")
        if len(phone_number) < 4:
            raise Exception("❌ Слишком короткое значение")
        
        if phone_number.startswith("8"):
            phone_number = phone_number.replace("8", "+7", 1)

        config = sett.get("config")
        config["playerok"]["auto_withdrawal"]["credentials_type"] = "sbp"
        config["playerok"]["auto_withdrawal"]["sbp_bank_id"] = sbp_bank_id
        config["playerok"]["auto_withdrawal"]["sbp_phone_number"] = phone_number.strip()
        sett.set("config", config)

        await throw_float_message(
            state=state,
            message=message,
            text=templ.withdrawal_sbp_float_text(f"✅ <b>Данные вывода</b> были успешно изменены на <b>{phone_number} (СБП)</b>"),
            reply_markup=templ.back_kb(calls.MenuNavigation(to="withdrawal").pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=message,
            text=templ.withdrawal_sbp_float_text(e), 
            reply_markup=templ.back_kb(calls.MenuNavigation(to="withdrawal").pack())
        )


@router.message(states.SettingsStates.waiting_for_usdt_address, F.text)
async def handler_waiting_for_usdt_address(message: types.Message, state: FSMContext):
    try:
        await state.set_state(None)
        
        address = message.text
        
        if len(address) <= 10:
            raise Exception("❌ Слишком короткое значение")

        config = sett.get("config")
        config["playerok"]["auto_withdrawal"]["credentials_type"] = "usdt"
        config["playerok"]["auto_withdrawal"]["usdt_address"] = address
        sett.set("config", config)

        await throw_float_message(
            state=state,
            message=message,
            text=templ.withdrawal_float_text(f"✅ <b>Данные вывода</b> были успешно изменены на <b>{address} (USDT TRC20)</b>"),
            reply_markup=templ.back_kb(calls.MenuNavigation(to="withdrawal").pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=message,
            text=templ.withdrawal_float_text(e), 
            reply_markup=templ.back_kb(calls.MenuNavigation(to="withdrawal").pack())
        )
            

            

@router.message(states.SettingsStates.waiting_for_logs_max_file_size, F.text)
async def handler_waiting_for_logs_max_file_size(message: types.Message, state: FSMContext):
    try:
        await state.set_state(None)
        
        max_size = message.text
        
        if not max_size.isdigit():
            raise Exception("❌ Введите число")
        if int(max_size) <= 0:
            raise Exception("❌ Слишком низкое значение")
        
        max_size_int = int(max_size)

        config = sett.get("config")
        config["logs"]["max_file_size"] = max_size_int
        sett.set("config", config)
        
        await throw_float_message(
            state=state,
            message=message,
            text=templ.logs_float_text(f"✅ <b>Максимальный размер файла логов</b>: <b>{max_size_int} MB</b>"),
            reply_markup=templ.back_kb(calls.MenuNavigation(to="logs").pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=message,
            text=templ.logs_float_text(e), 
            reply_markup=templ.back_kb(calls.MenuNavigation(to="logs").pack())
        )
            

@router.message(states.SettingsStates.waiting_for_new_fast_reply_text, F.text)
async def handler_waiting_for_new_fast_reply_text(message: types.Message, state: FSMContext):
    try:
        await state.set_state(None)
        text = message.text

        data = await state.get_data()
        last_page = data.get("last_page", 0)

        fast_replies = sett.get("fast_replies")
        fast_replies.append(text)
        sett.set("fast_replies", fast_replies)
        
        await throw_float_message(
            state=state,
            message=message,
            text=templ.new_fast_reply_text(f"✅ <b>Быстрый ответ</b> добавлен: <blockquote>{text}</blockquote>"),
            reply_markup=templ.back_kb(calls.FastRepliesPagination(page=last_page).pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=message,
            text=templ.new_fast_reply_text(e), 
            reply_markup=templ.back_kb(calls.FastRepliesPagination(page=last_page).pack())
        )
            

@router.message(states.SettingsStates.waiting_for_fast_reply_text, F.text)
async def handler_waiting_for_fast_reply_text(message: types.Message, state: FSMContext):
    try:
        await state.set_state(None)
        text = message.text

        data = await state.get_data()
        index = data.get("fast_reply_index")
        last_page = data.get("last_page", 0)

        fast_replies = sett.get("fast_replies")
        fast_replies[index] = text
        sett.set("fast_replies", fast_replies)
        
        await throw_float_message(
            state=state,
            message=message,
            text=templ.new_fast_reply_text(f"✅ <b>Текст авто-ответ</b>: <blockquote>{text}</blockquote>"),
            reply_markup=templ.back_kb(calls.FastRepliesPagination(page=last_page).pack())
        )
    except Exception as e:
        await throw_float_message(
            state=state,
            message=message,
            text=templ.new_fast_reply_text(e), 
            reply_markup=templ.back_kb(calls.FastRepliesPagination(page=last_page).pack())
        )


def _module_import_authorized(message):
    config = sett.get("config") or {}
    users = config.get("telegram", {}).get("bot", {}).get("signed_users", [])
    return (message.chat.type == "private" and message.from_user is not None
            and str(message.from_user.id) in {str(user) for user in users})


@router.message(states.SettingsStates.waiting_for_module_file, F.text)
async def handler_waiting_for_module_links(message: types.Message, state: FSMContext):
    from core.github_modules import install_links, GitHubInstallError
    if not _module_import_authorized(message):
        await state.set_state(None)
        return
    data = await state.get_data()
    last_page = data.get("last_page", 0)
    await state.set_state(None)
    try:
        results = await asyncio.to_thread(install_links, message.text)
        lines = []
        for result in results:
            label = escape(result.repository)
            if result.installed:
                names = ", ".join(escape(name) for name in result.installed)
                # Keep the Telegram output bounded even for multi-module archives.
                lines.append(f"✅ {label}: {names[:180]}")
            else:
                lines.append(f"❌ {label}: {escape(result.error)}")
        text = "\n".join(lines)
        if any(result.installed for result in results):
            text += "\n\n❗ Для подключения: /restart"
    except GitHubInstallError as exc:
        text = f"❌ {escape(str(exc))}"
    except Exception:
        logger.exception("Ошибка установки модулей по ссылке GitHub")
        text = "❌ Не удалось завершить установку. Проверьте раздел модулей и журнал."
    await throw_float_message(
        state=state, message=message, text=templ.modules_float_text(text),
        reply_markup=templ.back_kb(calls.ModulesPagination(page=last_page).pack())
    )


@router.message(states.SettingsStates.waiting_for_module_file, F.document)
async def handler_waiting_for_module_file(message: types.Message, state: FSMContext, bot: Bot):
    if not _module_import_authorized(message):
        await state.set_state(None)
        return
    user_id = message.from_user.id
    data = await state.get_data()
    last_page = data.get("last_page", 0)

    try:
        await state.set_state(None)

        file_name = safe_file_name(message.document.file_name)
        if not file_name.lower().endswith(MODULE_EXTENSIONS):
            raise ModuleImportError("❌ Нужен архив в формате <b>.zip</b> или <b>.rar</b>")
        if (message.document.file_size or 0) > MAX_MODULE_SIZE:
            raise ModuleImportError(f"❌ Файл слишком большой (максимум {MAX_MODULE_SIZE // 1024 // 1024} МБ)")

        archive_path = os.path.join(prepare_module_import_dir(user_id), file_name)
        await bot.download(message.document, destination=archive_path)

        installed = await asyncio.to_thread(import_modules_from_archive, archive_path)

        if len(installed) == 1:
            result = f"✅ Модуль импортирован: <code>{file_name}</code>"
        else:
            str_installed = "\n".join(f"・ <b>{name}</b>" for name in installed)
            result = (
                f"✅ Импортировано <b>{len(installed)} модулей</b> из <code>{file_name}</code>:"
                f"\n\n<blockquote>{str_installed}</blockquote>"
            )

        await throw_float_message(
            state=state,
            message=message,
            text=templ.modules_float_text(
                f"{result}"
                f"\n\n❗ Для подключения: /restart"
            ),
            reply_markup=templ.back_kb(calls.ModulesPagination(page=last_page).pack())
        )
    except Exception as e:
        if not isinstance(e, ModuleImportError):
            logger.error(f"Не удалось импортировать модуль: {traceback.format_exc()}")
        text = str(e) if isinstance(e, ModuleImportError) else (
            f"❌ Не удалось импортировать модуль: <blockquote>{escape(str(e))}</blockquote>"
        )

        await throw_float_message(
            state=state,
            message=message,
            text=templ.modules_float_text(text),
            reply_markup=templ.back_kb(calls.ModulesPagination(page=last_page).pack())
        )
    finally:
        clear_module_import_dir(user_id)
        clear_temp_dir()


@router.message(states.SettingsStates.waiting_for_module_file)
async def handler_waiting_for_module_file_wrong(message: types.Message, state: FSMContext):
    if not _module_import_authorized(message):
        await state.set_state(None)
        return
    data = await state.get_data()
    last_page = data.get("last_page", 0)

    await throw_float_message(
        state=state,
        message=message,
        text=templ.modules_float_text("❌ Отправьте ZIP/RAR или ссылки на репозитории GitHub."),
        reply_markup=templ.back_kb(calls.ModulesPagination(page=last_page).pack())
    )


@router.message(states.SettingsStates.waiting_for_config_file, F.document)
async def handler_waiting_for_config_file(message: types.Message, state: FSMContext, bot: Bot):
    from ..callback_handlers.actions_configs import apply_import

    user_id = message.from_user.id
    try:
        await state.set_state(None)

        file_name = safe_file_name(message.document.file_name)
        if not file_name.lower().endswith(SUPPORTED_EXTENSIONS):
            raise Exception("❌ Нужен файл в формате <b>.json</b> или архив <b>.zip</b> / <b>.rar</b>")
        if (message.document.file_size or 0) > MAX_IMPORT_SIZE:
            raise Exception(f"❌ Файл слишком большой (максимум {MAX_IMPORT_SIZE // 1024 // 1024} МБ)")

        import_path = os.path.join(prepare_import_dir(user_id), file_name)
        await bot.download(message.document, destination=import_path)
        await state.update_data(import_config_path=import_path)

        if "config" in peek_import(import_path):
            return await throw_float_message(
                state=state,
                message=message,
                text=templ.configs_float_text(
                    "📥 Что делать с <b>Cookie, токеном Telegram и ключ-паролем</b>?"
                    "\n\nAPI-ключ Playerok и список авторизованных "
                    "пользователей останутся локальными."
                ),
                reply_markup=templ.configs_secrets_kb()
            )

        return await apply_import(state, message, user_id, keep_secrets=True)
    except Exception as e:
        clear_import_dir(user_id)
        await state.update_data(import_config_path=None)
        await throw_float_message(
            state=state,
            message=message,
            text=templ.configs_float_text(e),
            reply_markup=templ.back_kb(calls.MenuNavigation(to="configs").pack())
        )
