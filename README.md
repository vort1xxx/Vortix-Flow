# plun — Playerok Universal

Telegram-бот для управления магазином на Playerok. Помогает отвечать покупателям, выдавать товары и автоматизировать рутинные действия.

### Что умеет

- Автовыдача, сообщения на события и собственные команды.
- Поднятие товаров по расписанию, восстановление и подтверждение сделок.
- Управление товарами, заказами и уведомлениями из Telegram.
- Автовывод средств с настраиваемым порогом.
- Модули HoldBoost и 2FA.

## Установка на Linux

На VPS с Ubuntu 24.04 и systemd:

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/vort1xxx/plun/main/bootstrap.sh)
```

Следуйте подсказкам установщика. На Windows скачайте [релиз](https://github.com/vort1xxx/plun/releases/latest), установите Python 3.12 и запустите `install.bat`, затем `start.bat`.

## Управление

```bash
sudo pluniversal start
sudo pluniversal stop
sudo pluniversal restart
sudo pluniversal status
sudo pluniversal log
sudo pluniversal update
```

В Telegram отправьте `/start`. Если нижние кнопки скрылись, отправьте `/keyboard`.

### Подключение VLESS

```bash
sudo pluniversal vless
sudo pluniversal vless status
sudo pluniversal vless off
```

Поддерживается VLESS Reality. Ссылка вводится скрыто; подключение действует только для бота, не меняет системные маршруты. Если команда отсутствует после обновления старой установки, повторите `sudo pluniversal update`.

### Модули

- [HoldBoost](https://github.com/vort1xxx/plun-holdboost)
- [2FA](https://github.com/vort1xxx/plun-twofa)

Скачайте ZIP нужного модуля и импортируйте его через раздел «Модули». Модули обновляются отдельно от основного бота. Не импортируйте поверх настроенного модуля без резервной копии.

## Перенос настроек

В меню «Конфиги» можно выгрузить настройки, данные и модули. Группы автоподнятия, товары, пороги и расписания также входят в архив и резервные копии.

Полный архив для ручного переноса распакуйте в папку остановленного бота. При импорте групп через Telegram общий переключатель остаётся выключенным, пока вы не проверите настройки и не включите его вручную. История попыток поднятия сохраняется при полном экспорте.

Не передавайте архивы с cookies, токенами или другими секретами посторонним.

Подробные команды и настройка приватного репозитория: [DEPLOYMENT.txt](DEPLOYMENT.txt). Дополнительная справка: [REFERENCE.md](REFERENCE.md).
