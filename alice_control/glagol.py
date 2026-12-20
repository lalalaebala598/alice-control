"""Small Glagol WebSocket client. The protocol is community documented and may vary by firmware."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
import uuid
from typing import Any, Callable

import aiohttp

logger = logging.getLogger(__name__)

from urllib.parse import urlparse

from .state import (
    extract_deezer_cover,
    extract_handler_cover,
    extract_itunes_album_cover,
    extract_itunes_cover,
    extract_musicbrainz_recording_id,
    extract_musicbrainz_release_id,
    extract_search_cover,
    extract_state,
    is_allowed_cover_host,
)


_musicbrainz_rate_lock = threading.Lock()
_musicbrainz_last_request = 0.0


def _wait_for_musicbrainz_slot() -> None:
    """Respect MusicBrainz' public one-request-per-second limit."""
    global _musicbrainz_last_request
    with _musicbrainz_rate_lock:
        delay = 1.05 - (time.monotonic() - _musicbrainz_last_request)
        if delay > 0:
            time.sleep(delay)
        _musicbrainz_last_request = time.monotonic()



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

    async def _resolve_musicbrainz_cover(self, title: str, artist: str, album: str) -> str | None:
        """Use MusicBrainz metadata plus the Cover Art Archive as a final catalog fallback."""
        timeout = aiohttp.ClientTimeout(total=9, connect=4, sock_read=6)
        headers = {
            "User-Agent": "AliceControl/0.9.0 (https://github.com/lalalaebala598/alice-control)",
            "Accept": "application/json",
        }

        def quoted(value: str) -> str:
            clean = " ".join(str(value or "").replace("\\", " ").replace('"', " ").split())
            return '"' + clean + '"' if clean else ""

        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
            release_id = None
            if album:
                query = f"release:{quoted(album)}"
                if artist:
                    query += f" AND artist:{quoted(artist)}"
                try:
                    _wait_for_musicbrainz_slot()
                    async with session.get(
                        "https://musicbrainz.org/ws/2/release/",
                        params={"query": query, "fmt": "json", "limit": 20},
                    ) as response:
                        response.raise_for_status()
                        release_id = extract_musicbrainz_release_id(
                            await response.json(content_type=None), album, artist
                        )
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
                    logger.debug("MusicBrainz release search failed (%s)", type(error).__name__)

            if not release_id and title:
                query = f"recording:{quoted(title)}"
                if artist:
                    query += f" AND artist:{quoted(artist)}"
                try:
                    _wait_for_musicbrainz_slot()
                    async with session.get(
                        "https://musicbrainz.org/ws/2/recording/",
                        params={"query": query, "fmt": "json", "limit": 20},
                    ) as response:
                        response.raise_for_status()
                        recording_id = extract_musicbrainz_recording_id(
                            await response.json(content_type=None), title, artist
                        )
                    if recording_id:
                        _wait_for_musicbrainz_slot()
                        async with session.get(
                            f"https://musicbrainz.org/ws/2/recording/{recording_id}",
                            params={"inc": "releases", "fmt": "json"},
                        ) as response:
                            response.raise_for_status()
                            release_id = extract_musicbrainz_release_id(
                                await response.json(content_type=None), album, artist
                            )
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
                    logger.debug("MusicBrainz recording lookup failed (%s)", type(error).__name__)

            if not release_id:
                return None
            try:
                async with session.get(
                    f"https://coverartarchive.org/release/{release_id}/front-500",
                    allow_redirects=True,
                    max_redirects=5,
                ) as response:
                    response.raise_for_status()
                    final_url = str(response.url)
                    final_host = (response.url.host or "").lower()
                    mime = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
                    if not is_allowed_cover_host(final_host):
                        return None
                    if mime and not mime.startswith("image/"):
                        return None
                    return final_url
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
                logger.debug("Cover Art Archive artwork request failed (%s)", type(error).__name__)
                return None

    async def resolve_track_cover(self, title: str, artist: str = "", album: str = "") -> str | None:
        """Resolve artwork using Yandex Music, Deezer, Apple Music and MusicBrainz."""
        title = str(title or "").strip()
        artist = str(artist or "").strip()
        album = str(album or "").strip()
        if not title and not album:
            return None
        search_title = title or album
        key = f"{search_title}|{artist}|{album}".casefold()
        now = time.monotonic()
        with self._cache_lock:
            cached = self._cover_cache.get(key)
            if cached and cached[0] > now:
                return cached[1]

        timeout = aiohttp.ClientTimeout(total=8, connect=3, sock_read=5)
        cover = None
        yandex_headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
            "Accept": "application/json, text/javascript, */*",
            "Referer": "https://music.yandex.ru/",
        }

        # Deezer is first: the live catalog check verifies its result and image.
        # Query the title alone first, matching the successful public API request.
        deezer_queries = list(dict.fromkeys(q for q in (
            search_title,
            f"{search_title} {artist}".strip(),
        ) if q))
        for query in deezer_queries:
            try:
                async with aiohttp.ClientSession(timeout=timeout, headers={
                    "User-Agent": "AliceControl/0.9.0",
                    "Accept": "application/json",
                }) as session:
                    async with session.get(
                        "https://api.deezer.com/search/track",
                        params={"q": query, "limit": 100},
                    ) as response:
                        response.raise_for_status()
                        cover = extract_deezer_cover(
                            await response.json(content_type=None), search_title, artist, album
                        )
                logger.info("ARTWORK_DIAG provider=deezer outcome=%s query=%r",
                            "match" if cover else "miss", query[:120])
                if cover:
                    break
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
                logger.warning("ARTWORK_DIAG provider=deezer outcome=error error=%s detail=%s",
                               type(error).__name__, str(error)[:240])

        # Yandex remains next for broad Russian-catalog coverage.
        if not cover:
            yandex_queries = list(dict.fromkeys(q for q in (
                f"{search_title} {artist}".strip(),
                f"{artist} {search_title}".strip(),
                search_title,
            ) if q))
            for query in yandex_queries:
                try:
                    async with aiohttp.ClientSession(timeout=timeout, headers=yandex_headers) as session:
                        async with session.get(
                            "https://api.music.yandex.net/search",
                            params={"text": query, "type": "track", "page": 0, "nocorrect": "true"},
                        ) as response:
                            response.raise_for_status()
                            cover = extract_search_cover(
                                await response.json(content_type=None), search_title, artist, album
                            )
                    logger.info("ARTWORK_DIAG provider=yandex_api outcome=%s query=%r",
                                "match" if cover else "miss", query[:120])
                    if cover:
                        break
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
                    logger.warning("ARTWORK_DIAG provider=yandex_api outcome=error error=%s detail=%s",
                                   type(error).__name__, str(error)[:240])
                if cover:
                    break
                try:
                    async with aiohttp.ClientSession(timeout=timeout, headers=yandex_headers) as session:
                        async with session.get(
                            "https://music.yandex.ru/handlers/music-search.jsx",
                            params={"text": query, "page": 0},
                        ) as response:
                            response.raise_for_status()
                            cover = extract_handler_cover(
                                await response.json(content_type=None), search_title, artist, album
                            )
                    logger.info("ARTWORK_DIAG provider=yandex_web outcome=%s query=%r",
                                "match" if cover else "miss", query[:120])
                    if cover:
                        break
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
                    logger.warning("ARTWORK_DIAG provider=yandex_web outcome=error error=%s detail=%s",
                                   type(error).__name__, str(error)[:240])

        # Apple Music fallback, with separate song and album searches.
        if not cover and title:
            for country in ("ru", "us", "gb"):
                for term in (f"{title} {artist}".strip(), title):
                    try:
                        async with aiohttp.ClientSession(timeout=timeout, headers={
                            "User-Agent": "AliceControl/0.9.0",
                            "Accept": "application/json",
                        }) as session:
                            async with session.get(
                                "https://itunes.apple.com/search",
                                params={"term": term, "entity": "song", "limit": 100, "country": country},
                            ) as response:
                                response.raise_for_status()
                                cover = extract_itunes_cover(
                                    await response.json(content_type=None), title, artist, album
                                )
                        if cover:
                            break
                    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
                        logger.warning("ARTWORK_DIAG provider=apple_song outcome=error error=%s detail=%s", type(error).__name__, str(error)[:240])
                if cover:
                    break

        if not cover and album:
            for country in ("ru", "us", "gb"):
                try:
                    async with aiohttp.ClientSession(timeout=timeout, headers={
                        "User-Agent": "AliceControl/0.9.0",
                        "Accept": "application/json",
                    }) as session:
                        async with session.get(
                            "https://itunes.apple.com/search",
                            params={"term": f"{album} {artist}".strip(), "entity": "album", "limit": 100, "country": country},
                        ) as response:
                            response.raise_for_status()
                            cover = extract_itunes_album_cover(
                                await response.json(content_type=None), album, artist
                            )
                    if cover:
                        break
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
                    logger.warning("ARTWORK_DIAG provider=apple_album outcome=error error=%s detail=%s", type(error).__name__, str(error)[:240])

        if not cover:
            try:
                cover = await self._resolve_musicbrainz_cover(search_title, artist, album)
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
                logger.warning("ARTWORK_DIAG provider=musicbrainz outcome=error error=%s detail=%s", type(error).__name__, str(error)[:240])

        with self._cache_lock:
            # Cache misses briefly only: a later retry can succeed after a catalog outage.
            self._cover_cache[key] = (time.monotonic() + (3600 if cover else 20), cover)
            if len(self._cover_cache) > 256:
                for old_key, _ in sorted(self._cover_cache.items(), key=lambda item: item[1][0])[:64]:
                    self._cover_cache.pop(old_key, None)
        if not cover:
            logger.warning(
                "ARTWORK_DIAG outcome=all_sources_missed title=%r artist=%r album=%r",
                title[:120], artist[:120], album[:120],
            )
        else:
            logger.info("ARTWORK_DIAG outcome=cover_found host=%s", urlparse(cover).hostname or "unknown")
        if not cover:
            logger.info("Artwork not found for track metadata: %s / %s / %s", title[:120], artist[:120], album[:120])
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
        """Send transport commands and verify play/pause against a fresh station state."""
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

        expected_playing = True if action == "play" else False if action == "pause" else None
        timeout = aiohttp.ClientTimeout(total=9)
        command_sent = False
        async with aiohttp.ClientSession(timeout=timeout) as session:
            token = await self._token(session, device)
            try:
                async with session.ws_connect(f"wss://{device['ip']}:{device['port']}", ssl=False, heartbeat=20) as ws:
                    await ws.send_json(self._envelope(token, command))
                    command_sent = True
                    await asyncio.sleep(0.35)
                    try:
                        await ws.send_json(self._envelope(token, {"command": "getState"}))
                    except (aiohttp.ClientError, RuntimeError):
                        pass
                    deadline = time.monotonic() + 2.2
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
                            # A play/pause command must not be considered successful
                            # merely because the socket returned its pre-command snapshot.
                            if state and expected_playing is None:
                                return state
                            if state and state.get("playing") is expected_playing:
                                return state
                        elif message.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                            break
            except (aiohttp.ClientError, asyncio.TimeoutError):
                if not command_sent:
                    raise

            if not command_sent:
                return None

            try:
                # Poll several times: Station firmware can publish its state after
                # the command acknowledgement rather than in the same websocket frame.
                state = None
                if expected_playing is not None:
                    for _ in range(3):
                        state = await self.read_state(device)
                        if state and state.get("playing") is expected_playing:
                            return state
                        await asyncio.sleep(0.45)
                    phrase = "Продолжи воспроизведение" if expected_playing else "Поставь музыку на паузу"
                    await self.send_text(device, phrase)
                    for _ in range(4):
                        await asyncio.sleep(0.55)
                        state = await self.read_state(device)
                        if state and state.get("playing") is expected_playing:
                            return state
                    logger.warning("Playback %s was not confirmed by station %s", action, device.get("ip"))
                    return state

                return await self.read_state(device)
            except (aiohttp.ClientError, asyncio.TimeoutError, RuntimeError):
                logger.exception("Playback command %s failed for station %s", action, device.get("ip"))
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

