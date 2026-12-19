"""Small Glagol WebSocket client. The protocol is community documented and may vary by firmware."""

from __future__ import annotations

import asyncio
import json
import threading
import time
import uuid
from typing import Any, Callable

import aiohttp

from .state import extract_handler_cover, extract_search_cover, extract_state


class GlagolClient:
    def __init__(self, token_provider: Callable[[], str | None]):
        self._token_provider = token_provider
        self._token_cache: dict[str, tuple[float, str]] = {}
        self._cache_lock = threading.Lock()
        self._cover_cache: dict[str, tuple[float, str | None]] = {}

    async def _token(self, session: aiohttp.ClientSession, device: dict[str, Any]) -> str:
        key = str(device.get("device_id") or device["ip"])
        now = time.monotonic()
        with self._cache_lock:
            cached = self._token_cache.get(key)
            if cached and cached[0] > now:
                return cached[1]
        x_token = self._token_provider()
        if not x_token:
            raise RuntimeError("Подключи аккаунт Яндекса в настройках.")
        async with session.post("https://oauth.mobile.yandex.net/1/token", data={
            "client_secret": "53bc75238f0c4d08a118e51fe9203300",
            "client_id": "23cabbbdc6cd418abb4b39c32c41195d",
            "grant_type": "x-token",
            "access_token": x_token,
        }) as response:
            response.raise_for_status()
            token_data = await response.json()
        music_token = token_data.get("access_token")
        if not music_token:
            raise RuntimeError("Яндекс не обновил временный токен Glagol.")
        async with session.get(
            "https://quasar.yandex.net/glagol/token",
            params={"device_id": device["device_id"], "platform": device["platform"]},
            headers={"Authorization": f"OAuth {music_token}"},
        ) as response:
            response.raise_for_status()
            data = await response.json(content_type=None)
        token = data.get("token") if data.get("status") == "ok" else None
        if not token:
            raise RuntimeError("Яндекс не выдал временный токен станции.")
        with self._cache_lock:
            self._token_cache[key] = (time.monotonic() + 20, token)
        return token

    @staticmethod
    def _envelope(token: str, command: dict[str, Any]) -> dict[str, Any]:
        return {"conversationToken": token, "id": str(uuid.uuid4()), "payload": command, "sentTime": int(time.time() * 1000)}

    async def send_text(self, device: dict[str, Any], text: str) -> str:
        timeout = aiohttp.ClientTimeout(total=14)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            token = await self._token(session, device)
            async with session.ws_connect(f"wss://{device['ip']}:{device['port']}", ssl=False, heartbeat=25) as ws:
                await ws.send_json(self._envelope(token, {"command": "sendText", "text": text}))
                deadline = time.monotonic() + 6
                while time.monotonic() < deadline:
                    try:
                        message = await asyncio.wait_for(ws.receive(), timeout=max(0.1, deadline - time.monotonic()))
                    except asyncio.TimeoutError:
                        break
                    if message.type == aiohttp.WSMsgType.TEXT:
                        try:
                            payload = json.loads(message.data)
                        except (TypeError, ValueError):
                            continue
                        vins = payload.get("vinsResponse")
                        if not isinstance(vins, dict):
                            continue
                        nested = vins.get("payload")
                        nested_response = nested.get("response") if isinstance(nested, dict) else None
                        response = vins.get("text") or (nested_response.get("text") if isinstance(nested_response, dict) else None)
                        if response:
                            return str(response)
                    elif message.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                        break
                return "Команда отправлена; станция не прислала текстовый ответ."

    async def resolve_track_cover(self, title: str, artist: str = "") -> str | None:
        """Fallback to public Yandex Music search when station firmware omits artwork."""
        query = f"{title} {artist}".strip()
        if not title.strip():
            return None
        key = query.casefold()
        now = time.monotonic()
        with self._cache_lock:
            cached = self._cover_cache.get(key)
            if cached and cached[0] > now:
                return cached[1]
        timeout = aiohttp.ClientTimeout(total=5)
        cover = None
        try:
            async with aiohttp.ClientSession(timeout=timeout, headers={
                "User-Agent": "AliceControl/0.9",
                "Accept": "application/json",
                "Referer": "https://music.yandex.ru/",
            }) as session:
                async with session.get(
                    "https://api.music.yandex.net/search",
                    params={"text": query, "type": "track", "page": 0, "nocorrect": "true"},
                ) as response:
                    response.raise_for_status()
                    payload = await response.json(content_type=None)
                    cover = extract_search_cover(payload, title, artist)
            if not cover:
                # The public API and the music web client expose different JSON shapes.
                async with aiohttp.ClientSession(timeout=timeout, headers={
                    "User-Agent": "Mozilla/5.0 AliceControl/0.9",
                    "Accept": "application/json, text/javascript, */*",
                    "Referer": "https://music.yandex.ru/",
                }) as session:
                    async with session.get(
                        "https://music.yandex.ru/handlers/music-search.jsx",
                        params={"text": query, "page": 0},
                    ) as response:
                        response.raise_for_status()
                        payload = await response.json(content_type=None)
                        cover = extract_handler_cover(payload, title, artist)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            cover = None
        with self._cache_lock:
            self._cover_cache[key] = (time.monotonic() + (600 if cover else 60), cover)
            if len(self._cover_cache) > 128:
                oldest = sorted(self._cover_cache.items(), key=lambda item: item[1][0])[:32]
                for old_key, _ in oldest:
                    self._cover_cache.pop(old_key, None)
        return cover

    async def read_state(self, device: dict[str, Any]) -> dict[str, Any] | None:
        timeout = aiohttp.ClientTimeout(total=8)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            token = await self._token(session, device)
            async with session.ws_connect(f"wss://{device['ip']}:{device['port']}", ssl=False, heartbeat=20) as ws:
                await ws.send_json(self._envelope(token, {"command": "getState"}))
                deadline = time.monotonic() + 2.8
                while time.monotonic() < deadline:
                    try:
                        message = await asyncio.wait_for(ws.receive(), timeout=max(0.1, deadline - time.monotonic()))
                    except asyncio.TimeoutError:
                        break
                    if message.type == aiohttp.WSMsgType.TEXT:
                        try:
                            state = extract_state(json.loads(message.data), device)
                        except (TypeError, ValueError):
                            state = None
                        if state:
                            return state
                    elif message.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                        break
                return None

    async def control(self, device: dict[str, Any], action: str, position: int | None = None) -> dict[str, Any] | None:
        """Use native Glagol transport commands and return the station's follow-up state."""
        commands = {
            "play": {"command": "play"},
            "pause": {"command": "pause"},
            "next": {"command": "next"},
            "previous": {"command": "prev"},
        }
        if action == "seek":
            if position is None or position < 0:
                raise ValueError("Укажи позицию трека в секундах.")
            command = {"command": "rewind", "position": int(position)}
        else:
            command = commands.get(action)
            if command is None:
                raise ValueError("Неизвестная команда плеера.")

        timeout = aiohttp.ClientTimeout(total=7)
        command_sent = False
        async with aiohttp.ClientSession(timeout=timeout) as session:
            token = await self._token(session, device)
            try:
                async with session.ws_connect(f"wss://{device['ip']}:{device['port']}", ssl=False, heartbeat=20) as ws:
                    await ws.send_json(self._envelope(token, command))
                    command_sent = True
                    await asyncio.sleep(0.25)
                    try:
                        await ws.send_json(self._envelope(token, {"command": "getState"}))
                    except (aiohttp.ClientError, RuntimeError):
                        pass
                    deadline = time.monotonic() + 2.4
                    while time.monotonic() < deadline:
                        try:
                            message = await asyncio.wait_for(ws.receive(), timeout=max(0.1, deadline - time.monotonic()))
                        except asyncio.TimeoutError:
                            break
                        if message.type == aiohttp.WSMsgType.TEXT:
                            try:
                                state = extract_state(json.loads(message.data), device)
                            except (TypeError, ValueError):
                                state = None
                            if state:
                                return state
                        elif message.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                            break
            except (aiohttp.ClientError, asyncio.TimeoutError):
                if not command_sent:
                    raise
            if command_sent:
                try:
                    return await self.read_state(device)
                except (aiohttp.ClientError, asyncio.TimeoutError, RuntimeError):
                    return None
        return None

    async def set_volume(self, device: dict[str, Any], percent: int) -> dict[str, Any] | None:
        """Set native station volume as a fraction and wait for device state."""
        timeout = aiohttp.ClientTimeout(total=8)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            token = await self._token(session, device)
            async with session.ws_connect(f"wss://{device['ip']}:{device['port']}", ssl=False, heartbeat=20) as ws:
                await ws.send_json(self._envelope(token, {"command": "setVolume", "volume": round(percent / 100, 2)}))
                await ws.send_json(self._envelope(token, {"command": "getState"}))
                deadline = time.monotonic() + 2.5
                latest = None
                while time.monotonic() < deadline:
                    try:
                        message = await asyncio.wait_for(ws.receive(), timeout=max(0.1, deadline - time.monotonic()))
                    except asyncio.TimeoutError:
                        break
                    if message.type == aiohttp.WSMsgType.TEXT:
                        try:
                            state = extract_state(json.loads(message.data), device)
                        except (TypeError, ValueError):
                            state = None
                        if state:
                            latest = state
                            actual = state.get("volume")
                            if actual is not None and abs(actual - percent) <= 1:
                                break
                    elif message.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                        break
                return latest

