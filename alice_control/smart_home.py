"""Yandex Smart Home user API integration.

OAuth authorization uses the authorization-code flow with PKCE and a loopback
callback. The app client ID is public; no client secret is embedded in the
desktop application. Access tokens are stored by the caller in Windows
Credential Manager, never in the UI or plain-text preferences.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

logger = logging.getLogger("alice_control.smart_home")

CLIENT_ID = os.environ.get("ALICE_CONTROL_YANDEX_SMART_HOME_CLIENT_ID", "239d687d32324331a60989249c500d91").strip()
REDIRECT_URI = "http://127.0.0.1:8765/callback"
OAUTH_AUTHORIZE = "https://oauth.yandex.ru/authorize"
OAUTH_TOKEN = "https://oauth.yandex.ru/token"
API_ROOT = "https://api.iot.yandex.net/v1.0"
SCOPES = "iot:view iot:control"
REQUEST_TIMEOUT = 15


class SmartHomeError(RuntimeError):
    """A safe, user-displayable Smart Home error."""


class SmartHomeAuthError(SmartHomeError):
    """The saved OAuth access token is no longer accepted."""


def _json_request(url: str, *, token: str | None = None,
                  method: str = "GET", payload: dict[str, Any] | None = None) -> dict[str, Any]:
    headers = {"Accept": "application/json", "User-Agent": "AliceControl/3.0"}
    body = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            raw = response.read(4 * 1024 * 1024)
        value = json.loads(raw.decode("utf-8"))
        if not isinstance(value, dict):
            raise SmartHomeError("Яндекс вернул неожиданный ответ.")
        return value
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise SmartHomeAuthError("Срок действия доступа к умному дому истёк.") from error
        if error.code == 429:
            raise SmartHomeError("Слишком много запросов. Попробуй немного позже.") from error
        logger.info("Smart Home API returned HTTP %s", error.code)
        raise SmartHomeError("Не удалось выполнить запрос к умному дому Яндекса.") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        logger.info("Smart Home API request failed: %s", type(error).__name__)
        raise SmartHomeError("Не удалось подключиться к Яндексу. Проверь интернет.") from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise SmartHomeError("Яндекс вернул некорректный ответ.") from error


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


def authorize(client_id: str | None = None, timeout: int = 180) -> dict[str, Any]:
    """Open Yandex consent and return the complete OAuth token response."""
    client_id = (client_id or CLIENT_ID).strip()
    if not client_id:
        raise SmartHomeError("Подключение умного дома ещё настраивается. Попробуй позже.")
    if len(client_id) > 200 or any(ch.isspace() for ch in client_id):
        raise SmartHomeError("Не удалось запустить безопасное подключение. Обратись в поддержку.")

    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(32)
    received = threading.Event()
    result: dict[str, str] = {}

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            query = urllib.parse.parse_qs(parsed.query)
            if parsed.path != "/callback":
                self.send_error(404)
                return
            returned_state = (query.get("state") or [""])[0]
            code = (query.get("code") or [""])[0]
            oauth_error = (query.get("error_description") or query.get("error") or [""])[0]
            if not secrets.compare_digest(returned_state, state):
                result["error"] = "Не удалось подтвердить безопасное подключение. Повтори попытку."
            elif oauth_error:
                result["error"] = "Подключение отменено или отклонено в Яндексе."
            elif code:
                result["code"] = code
            else:
                result["error"] = "Яндекс не вернул код подтверждения."
            body = ("<!doctype html><meta charset=utf-8><title>Alice Control</title>"
                    "<body style='font:16px Segoe UI,Arial;background:#100d18;color:#f5f0fa;"
                    "display:grid;place-items:center;min-height:90vh'><main><h2>Alice Control</h2>"
                    "<p>Подключение завершено. Можно вернуться в приложение.</p></main></body>").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            received.set()

        def log_message(self, format, *args):
            return

    try:
        server = HTTPServer(("127.0.0.1", 8765), CallbackHandler)
    except OSError as error:
        raise SmartHomeError("Не удалось открыть окно подключения. Закрой предыдущую попытку и повтори.") from error
    server.timeout = 0.5
    redirect = REDIRECT_URI
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect,
        "scope": SCOPES,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "force_confirm": "yes",
    }
    url = OAUTH_AUTHORIZE + "?" + urllib.parse.urlencode(params)
    try:
        if not webbrowser.open(url):
            raise SmartHomeError("Не удалось открыть браузер для входа в Яндекс.")
        deadline = time.monotonic() + max(30, min(int(timeout), 300))
        while not received.is_set() and time.monotonic() < deadline:
            server.handle_request()
        if not received.is_set():
            raise SmartHomeError("Время подключения истекло. Нажми кнопку ещё раз.")
    finally:
        server.server_close()

    if result.get("error"):
        raise SmartHomeError(result["error"])
    code = result.get("code", "")
    if not code:
        raise SmartHomeError("Не удалось получить подтверждение от Яндекса.")
    payload = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "code": code,
        "client_id": client_id,
        "redirect_uri": redirect,
        "code_verifier": verifier,
    }).encode("ascii")
    request = urllib.request.Request(
        OAUTH_TOKEN, data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            data = json.loads(response.read(1024 * 1024).decode("utf-8"))
    except Exception as error:
        logger.info("Smart Home OAuth token exchange failed: %s", type(error).__name__)
        raise SmartHomeError("Яндекс не смог завершить авторизацию. Попробуй ещё раз.") from error
    token = data.get("access_token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        raise SmartHomeError("Яндекс не выдал разрешение на управление умным домом.")
    return data


def refresh_access_token(refresh_token: str, client_id: str | None = None) -> dict[str, Any]:
    """Exchange a saved Yandex refresh token for an updated token pair."""
    client_id = (client_id or CLIENT_ID).strip()
    if not refresh_token or not client_id:
        raise SmartHomeAuthError("Нужно повторно подключить умный дом.")
    payload = urllib.parse.urlencode({
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": client_id,
    }).encode("ascii")
    request = urllib.request.Request(
        OAUTH_TOKEN, data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            data = json.loads(response.read(1024 * 1024).decode("utf-8"))
    except urllib.error.HTTPError as error:
        logger.info("Smart Home OAuth refresh returned HTTP %s", error.code)
        raise SmartHomeAuthError("Не удалось продлить вход в Яндекс. Возможно, нужно подключить умный дом заново.") from error
    except (urllib.error.URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        logger.info("Smart Home OAuth refresh failed: %s", type(error).__name__)
        raise SmartHomeError("Не удалось продлить вход в умный дом. Проверь интернет и повтори попытку.") from error
    if not isinstance(data, dict) or not isinstance(data.get("access_token"), str):
        raise SmartHomeAuthError("Яндекс больше не принимает сохранённый вход. Подключи умный дом заново.")
    return data


def get_home(token: str) -> dict[str, Any]:
    data = _json_request(f"{API_ROOT}/user/info", token=token)
    if data.get("status") not in (None, "ok"):
        raise SmartHomeError("Яндекс не смог загрузить данные умного дома.")
    for key in ("rooms", "groups", "devices", "scenarios", "households"):
        if not isinstance(data.get(key), list):
            data[key] = []
    return data


def refresh_device(token: str, device_id: str) -> dict[str, Any]:
    safe_id = urllib.parse.quote(str(device_id), safe="")
    return _json_request(f"{API_ROOT}/devices/{safe_id}", token=token)


def control_device(token: str, device_id: str, capability_type: str,
                   state: dict[str, Any], home: dict[str, Any]) -> dict[str, Any]:
    device = next((item for item in home.get("devices", [])
                   if str(item.get("id")) == str(device_id)), None)
    if not device:
        raise SmartHomeError("Устройство больше не найдено. Обнови список.")
    capability = next((item for item in device.get("capabilities", [])
                        if item.get("type") == capability_type), None)
    if not capability or not isinstance(state, dict) or not state:
        raise SmartHomeError("Эта функция управления недоступна для устройства.")
    if capability.get("retrievable") is False and not capability.get("reportable", False):
        # Non-retrievable actions may still be valid, so only reject malformed capability data.
        pass
    if len(state) > 4 or any(not isinstance(key, str) for key in state):
        raise SmartHomeError("Некорректная команда управления.")
    payload = {"devices": [{
        "id": str(device_id),
        "actions": [{"type": capability_type, "state": state}],
    }]}
    return _json_request(f"{API_ROOT}/devices/actions", token=token, method="POST", payload=payload)


def run_scenario(token: str, scenario_id: str, home: dict[str, Any]) -> dict[str, Any]:
    if not any(str(item.get("id")) == str(scenario_id) for item in home.get("scenarios", [])):
        raise SmartHomeError("Сценарий не найден. Обнови список.")
    safe_id = urllib.parse.quote(str(scenario_id), safe="")
    return _json_request(f"{API_ROOT}/scenarios/{safe_id}/actions", token=token, method="POST", payload={})
