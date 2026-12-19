"""Small Glagol WebSocket client. The protocol is community documented and may vary by firmware."""

from __future__ import annotations

import asyncio
import json
import threading
import time
import uuid
from typing import Any, Callable

import aiohttp

from .state import extract_deezer_cover, extract_handler_cover, extract_itunes_cover, extract_search_cover, extract_state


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
        """Resolve artwork using Yandex Music first, then Apple catalog as fallback."""
        title = str(title or "").strip()
        artist = str(artist or "").strip()
        if not title:
            return None
        key = f"{title}|{artist}".casefold()
        now = time.monotonic()
        with self._cache_lock:
            cached = self._cover_cache.get(key)
            if cached and cached[0] > now:
                return cached[1]

        timeout = aiohttp.ClientTimeout(total=7)
        cover = None
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
            "Accept": "application/json, text/javascript, */*",
            "Referer": "https://music.yandex.ru/",
        }
        # Search with title + artist first, then title alone. Some catalog APIs
        # tokenize Cyrillic titles and artist names inconsistently.
        for query in (f"{title} {artist}".strip(), title):
            try:
                async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
                    async with session.get(
                        "https://api.music.yandex.net/search",
                        params={"text": query, "type": "track", "page": 0, "nocorrect": "true"},
                    ) as response:
                        response.raise_for_status()
                        cover = extract_search_cover(await response.json(content_type=None), title, artist)
                if cover:
                    break
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
                pass
            try:
                async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
                    async with session.get(
                        "https://music.yandex.ru/handlers/music-search.jsx",
                        params={"text": query, "page": 0},
                    ) as response:
                        response.raise_for_status()
                        cover = extract_handler_cover(await response.json(content_type=None), title, artist)
                if cover:
                    break
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
                pass

        # Deezer is an additional catalog source with broad international
        # and Russian-language coverage. Match both title and artist to avoid
        # assigning an unrelated track's artwork.
        if not cover:
            # Deezer's public endpoint frequently returns an empty result for
            # its documented advanced syntax (artist:"..." track:"...").
            # Use plain free-text search and verify title + artist locally.
            for query in (f"{artist} {title}".strip(), title):
                try:
                    async with aiohttp.ClientSession(timeout=timeout, headers={
                        "User-Agent": "AliceControl/0.9",
                        "Accept": "application/json",
                    }) as session:
                        async with session.get(
                            "https://api.deezer.com/search/track",
                            params={"q": query, "limit": 100},
                        ) as response:
                            response.raise_for_status()
                            payload = await response.json(content_type=None)
                            cover = extract_deezer_cover(payload, title, artist)
                    if cover:
                        break
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
                    cover = None

        # Apple catalog is a secondary source for tracks missing in Yandex's
        # public search. The parser requires exact title and artist matches.
        if not cover:
            try:
                async with aiohttp.ClientSession(timeout=timeout, headers={
                    "User-Agent": "AliceControl/0.9",
                    "Accept": "application/json",
                }) as session:
                    async with session.get(
                        "https://itunes.apple.com/search",
                        params={"term": f"{title} {artist}".strip(), "entity": "song", "limit": 50, "country": "ru"},
                    ) as response:
                        response.raise_for_status()
                        cover = extract_itunes_cover(await response.json(content_type=None), title, artist)
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
                cover = None

        with self._cache_lock:
            self._cover_cache[key] = (time.monotonic() + (3600 if cover else 120), cover)
            if len(self._cover_cache) > 256:
                for old_key, _ in sorted(self._cover_cache.items(), key=lambda item: item[1][0])[:64]:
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

