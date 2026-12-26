import requests


class BotCheckDetectedException(Exception):
    """
    Ошибка обнаружения проверки на бота при отправке запроса.

    :param response: Объект ответа.
    :type response: `requests.Response`
    """
    
    def __str__(self):
        msg = (
            "Бот-проверка заметила подозрительную активность при отправке запроса на сайт Playerok. "
            "Чтобы продолжить работу, вам нужно поменять параметр ddg5 на актуальный, или поменять cookies на актуальные."
        )
        return msg


class RequestFailedError(Exception):
    """
    Исключение, которое возбуждается, если код ответа не равен 200.

    :param response: Объект ответа.
    :type response: `requests.Response`
    """

    def __init__(self, response: requests.Response, *, redact=False):
        self.response = response
        self.status_code = self.response.status_code
        self.html_text = "Ответ API скрыт" if redact else self.response.text
        if redact:
            # A server response/request can include the Authorization header.
            # Do not retain it in an exception exposed to modules or logging.
            self.response = None
        self.url = "https://public-api.playerok.com/v2/graphql" if redact else response.url
        if redact:
            self.args = (self.status_code,)

    def __str__(self):
        msg = (
            f"Ошибка запроса к {self.url}"
            f"\nКод ошибки: {self.status_code}"
            f"\nОтвет: {self.html_text}"
        )
        return msg


class RequestPlayerokError(Exception):
    """
    Исключение, которое возбуждается, если возникла ошибка запроса на стороне Playerok.

    :param response: Объект ответа.
    :type response: `requests.Response`
    """

    def __init__(self, response: requests.Response, *, redact=False):
        self.response = None if redact else response
        self.url = "https://public-api.playerok.com/v2/graphql" if redact else response.url
        data = response.json()
        errors = data.get("errors", []) if isinstance(data, dict) else []
        error = errors[0] if isinstance(errors, list) and errors and isinstance(errors[0], dict) else {}
        extensions = error.get("extensions") or {}
        code = extensions.get("code") if isinstance(extensions, dict) else None
        if redact:
            # Preserve only common known error codes; avoid echoing key/data.
            allowed = {"FORBIDDEN", "UNAUTHENTICATED", "UNAUTHORIZED", "BAD_USER_INPUT",
                       "GRAPHQL_VALIDATION_FAILED", "INTERNAL_SERVER_ERROR", "TOO_MANY_REQUESTS"}
            self.error_code = code if isinstance(code, str) and code in allowed else "GRAPHQL_ERROR"
            self.error_message = f"Playerok API отклонил запрос ({self.error_code})"
            self.json = {}
            self.args = (self.error_code,)
        else:
            self.json = data
            self.error_code = code or "GRAPHQL_ERROR"
            self.error_message = error.get("message") or "Playerok отклонил GraphQL-запрос"

    def __str__(self):
        msg = (
            f"Ошибка запроса к {self.url}"
            f"\nКод ошибки: {self.error_code}"
            f"\nСообщение: {self.error_message}"
        )
        return self.error_message or msg


class RequestSendingError(Exception):
    """
    Исключение, которое возбуждается, если не удалось отправить запрос за несколько попыток.

    :param url: URL запроса.
    :type url: `str`

    :param error: Текст ошибки.
    :type error: `str`
    """

    def __init__(self, url: str, error: str):
        self.url = url
        self.error = error

    def __str__(self):
        msg = (
            f"Ошибка при попытке отправить запрос к {self.url}"
            f"\nТекст ошибки: {self.error}"
        )
        return msg


class UnauthorizedError(Exception):
    """Исключение, которое возбуждается, если не удалось авторизоваться в аккаунте Playerok."""

    def __init__(self, *, api_key=False):
        self.api_key = api_key

    def __str__(self):
        if self.api_key:
            return "Playerok не принял API-ключ: проверьте срок действия и отзыв ключа."
        return "Не удалось подключиться к аккаунту Playerok. Может вы указали неверный token?"


class NotInitiatedError(Exception):
    """Исключение, которое возбуждается, если аккаунт Playerok не был инициализирован (не был вызван метод `get()`)."""

    def __str__(self):
        return (
            "Аккаунт Playerok не инициализирован для выполнения этого действия. "
            "Прежде чем сделать это, вызовите метод Account(...).get()."
        )
