"""Authenticated transport for the documented Playerok Bot API.

Only this exact API origin receives the key. Keep the existing browser-cookie
transport separate during migration. The official client uses a dedicated
requests.Session because the global curl_cffi retry patch may resend POST
mutations after uncertain network/HTTP failures.
"""
from __future__ import annotations

import json
import re
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import certifi
import requests

from .exceptions import (
    RequestFailedError, RequestPlayerokError, RequestSendingError,
    UnauthorizedError,
)
from .misc import QUERIES as LEGACY_FULL_QUERIES
from .official_queries import QUERIES as MISSING_QUERIES

API_HOST = "public-api.playerok.com"
API_GRAPHQL_URL = f"https://{API_HOST}/v2/graphql"
API_WS_URL = f"wss://{API_HOST}/v2/graphql"
FULL_QUERIES = {**MISSING_QUERIES, **LEGACY_FULL_QUERIES}
LEGACY_HOSTS = {API_HOST, "playerok.com"}


def clean_api_key(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str) or any(c in value for c in "\r\n"):
        raise ValueError("Неверный формат API-ключа Playerok")
    key = value.strip()
    if key.lower().startswith("bearer "):
        key = key[7:].strip()
    if not re.fullmatch(r"plk_[A-Za-z0-9._~+/-]+=*", key):
        raise ValueError("Неверный формат API-ключа Playerok (plk_...)")
    return key


def api_url(url: str) -> str:
    """Map old library URLs to the exact official host. No arbitrary targets."""
    p = urlsplit(url)
    if p.scheme != "https" or p.hostname not in LEGACY_HOSTS or p.username or p.password or p.port not in (None, 443) or p.query or p.fragment:
        raise ValueError("API-ключ можно отправлять только на официальный API Playerok")
    if p.path in ("/graphql", "/v2/graphql"):
        return API_GRAPHQL_URL
    if p.path.startswith("/rest-api/") or p.path.startswith("/v2/rest-api/"):
        path = p.path.removeprefix("/v2")
        if any(part in (".", "..") for part in path.split("/")) or "%" in path or "\\" in path:
            raise ValueError("Неверный путь Playerok API")
        return f"https://{API_HOST}/v2{path}"
    raise ValueError("Неподдерживаемый путь Playerok API")


def full_query(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Нужен объект запроса Playerok GraphQL")
    name = payload.get("operationName")
    if not isinstance(name, str) or name not in FULL_QUERIES:
        raise ValueError("Неизвестная операция Playerok GraphQL; операция не отправлена")
    variables = payload.get("variables")
    if isinstance(variables, str):
        variables = json.loads(variables)
    if variables is not None and not isinstance(variables, dict):
        raise ValueError("Некорректные переменные GraphQL")
    # Use one known named operation with a single root field, replacing legacy
    # persisted-query hashes. A caller-supplied different document is rejected.
    query = FULL_QUERIES[name]
    if query.lstrip().startswith("subscription"):
        raise ValueError("Подписка требует WebSocket Playerok")
    if payload.get("query") and payload["query"] != query:
        raise ValueError("Неподдерживаемая версия операции Playerok GraphQL")
    return {"operationName": name, "query": query, "variables": variables or {}}


def _delay(response) -> float:
    raw = response.headers.get("Retry-After")
    try:
        delay = float(raw)
    except (ValueError, TypeError):
        try:
            delay = parsedate_to_datetime(raw).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            delay = 15
    # Respect realistic retry-after and never resume an immediate busy loop.
    return max(5, min(3600, delay))


class OfficialTransport:
    def __init__(self, api_key, proxy, timeout):
        self.api_key = clean_api_key(api_key)
        if not self.api_key:
            raise ValueError("Требуется API-ключ Playerok")
        self.timeout = timeout
        self.session = requests.Session()
        # Explicit bot-specific proxy only. Ambient HTTP_PROXY or .netrc cannot
        # silently redirect authenticated requests.
        self.session.trust_env = False
        self.session.verify = certifi.where()
        self.session.proxies = {"http": proxy, "https": proxy} if proxy else {}
        self.retry_after = 0.0
        self.key_rejected = False

    def close(self):
        self.session.close()

    def request(self, method, url, headers, payload=None, files=None):
        target = api_url(url)
        if self.key_rejected:
            raise UnauthorizedError(api_key=True)
        if time.monotonic() < self.retry_after:
            raise RequestSendingError(target, "Playerok ограничил частоту запросов; повторите позже")
        # Strip caller-provided credentials, browser fingerprint headers,
        # Origin, arbitrary referer, and multipart Content-Type boundary.
        safe_headers = {"Accept": "application/json", "Authorization": "Bearer " + self.api_key}
        req = {"headers": safe_headers, "timeout": self.timeout, "allow_redirects": False}
        operation = None
        if target == API_GRAPHQL_URL:
            method = "POST"
            if isinstance(payload, dict) and "operations" in payload:
                operations = full_query(json.loads(payload["operations"]))
                if files:
                    req.update(data={"operations": json.dumps(operations), "map": payload["map"]}, files=files)
                else:
                    req["json"] = operations
                operation = operations
            else:
                if files:
                    raise ValueError("Для загрузки файлов требуется multipart GraphQL")
                operation = req["json"] = full_query(payload)
        elif method.lower() == "get":
            req["params"] = payload
        elif files:
            req.update(data=payload, files=files)
        else:
            req["json"] = payload

        # No automatic retries of API calls. In particular, do not replay a
        # monetary mutation or a message when delivery status is uncertain.
        try:
            self.session.cookies.clear()
            response = self.session.request(method.upper(), target, **req)
        except requests.RequestException as exc:
            raise RequestSendingError(target, "Ошибка сети Playerok (" + type(exc).__name__ + "); результат запроса не подтверждён") from None
        finally:
            self.session.cookies.clear()
        if response.status_code == 401:
            self.key_rejected = True
            raise UnauthorizedError(api_key=True)
        if response.status_code == 429:
            self.retry_after = time.monotonic() + _delay(response)
        if response.status_code != 200:
            raise RequestFailedError(response, redact=True)
        try:
            value = response.json()
        except ValueError:
            raise RequestFailedError(response, redact=True) from None
        if not isinstance(value, dict):
            raise RequestFailedError(response, redact=True)
        if value.get("errors"):
            # Known auth errors also arrive as HTTP 200 GraphQL errors.
            errors = value["errors"]
            first = errors[0] if isinstance(errors, list) and errors and isinstance(errors[0], dict) else {}
            code = (first.get("extensions") or {}).get("code") if isinstance(first.get("extensions"), dict) else None
            if code in ("UNAUTHENTICATED", "UNAUTHORIZED", "Unauthorized"):
                self.key_rejected = True
                raise UnauthorizedError(api_key=True)
            raise RequestPlayerokError(response, redact=True)
        if operation:
            data = value.get("data")
            # All catalogue queries have exactly one named root. Ensure
            # mutations returned a confirmed value (not a missing/null result).
            shape = re.match(r"\s*(query|mutation)\s+(\w+)\b[^\{]*\{\s*(\w+)", operation["query"])
            if not shape or shape.group(2) != operation["operationName"]:
                raise RequestFailedError(response, redact=True)
            kind, _, root = shape.groups()
            if not isinstance(data, dict) or root not in data:
                raise RequestFailedError(response, redact=True)
            if kind == "mutation" and (data[root] is None or data[root] is False):
                raise RequestFailedError(response, redact=True)
        return response
