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

def _response_text_field_paths(value: Any, *, _path: str = "", _depth: int = 0) -> list[str]:
    """Return names/paths of possible text fields without exposing their contents."""
    if _depth > 8:
        return []
    found: list[str] = []
    text_keys = {
        "text", "tts", "tts_text", "ttstext", "output_speech", "outputspeech",
        "speech", "voice_response", "voiceresponse", "response_text", "responsetext",
        "transcript", "recognized_text", "recognizedtext",
    }
    if isinstance(value, dict):
        for key, child in value.items():
            path = f"{_path}.{key}" if _path else str(key)
            if str(key).replace("-", "_").casefold() in text_keys and isinstance(child, (str, list, dict)):
                found.append(path)
            found.extend(_response_text_field_paths(child, _path=path, _depth=_depth + 1))
    elif isinstance(value, list):
        for index, child in enumerate(value[:30]):
            found.extend(_response_text_field_paths(child, _path=f"{_path}[{index}]", _depth=_depth + 1))
    return list(dict.fromkeys(found))


def _extract_response_text(value: Any, *, _depth: int = 0) -> str | None:
    """Extract spoken text from Glagol envelopes used by different station firmware.

    The response shape is undocumented and differs between firmware versions.
    Traverse known speech containers recursively instead of assuming one envelope.
    """
    if _depth > 12:
        return None
    if isinstance(value, str):
        clean = value.strip()
        return clean or None
    if isinstance(value, list):
        parts = [
            text for item in value
            if (text := _extract_response_text(item, _depth=_depth + 1))
        ]
        return " ".join(dict.fromkeys(parts)) or None
    if not isinstance(value, dict):
        return None

    # Prefer fields that explicitly represent generated speech over generic content.
    preferred = (
        "output_speech", "outputSpeech", "tts", "tts_text", "ttsText",
        "speech", "voice_response", "voiceResponse", "response_text",
        "responseText", "transcript", "recognized_text", "recognizedText",
        "text",
    )
    for key in preferred:
        if key in value:
            found = _extract_response_text(value[key], _depth=_depth + 1)
            if found:
                return found

    # Firmware wraps the speech payload under different envelope names.
    containers = (
        "vinsResponse", "vins_response", "response", "payload",
        "result", "speechResponse", "speech_response", "message", "content",
    )
    for key in containers:
        if key in value:
            found = _extract_response_text(value[key], _depth=_depth + 1)
            if found:
                return found
    return None

# Keep the station token warm between playback clicks to avoid two remote HTTPS requests.
_GLAGOL_TOKEN_CACHE_TTL = 300.0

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
            self._token_cache[key] = (time.monotonic() + _GLAGOL_TOKEN_CACHE_TTL, token)
        return token

    @staticmethod
    def _envelope(token: str, command: dict[str, Any]) -> dict[str, Any]:
        return {"conversationToken": token, "id": str(uuid.uuid4()), "payload": command, "sentTime": int(time.time() * 1000)}

    async def send_text(self, device: dict[str, Any], text: str, wait_for_response: bool = True) -> str:
        # Fire-and-forget transport commands must not inherit the long voice-response timeout.
        timeout = aiohttp.ClientTimeout(total=6 if not wait_for_response else 22, connect=3, sock_connect=3)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            token = await self._token(session, device)
            async with session.ws_connect(f"wss://{device['ip']}:{device['port']}", ssl=False, heartbeat=25) as ws:
                request_id = str(uuid.uuid4())
                await ws.send_json({
                    **self._envelope(token, {"command": "sendText", "text": text}),
                    "id": request_id,
                })
                if not wait_for_response:
                    return "Команда отправлена Алисе."
                deadline = time.monotonic() + 12
                received_success = False
                received_events = 0
                received_frames = 0
                while time.monotonic() < deadline:
                    try:
                        message = await asyncio.wait_for(
                            ws.receive(), timeout=max(0.1, deadline - time.monotonic())
                        )
                    except asyncio.TimeoutError:
                        break

                    if message.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                        logger.info(
                            "GLAGOL_CHAT_DIAG websocket_end type=%s received_frames=%d received_events=%d",
                            message.type.name, received_frames, received_events,
                        )
                        break

                    if message.type not in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                        continue

                    received_frames += 1
                    raw = message.data
                    if isinstance(raw, bytes):
                        try:
                            raw = raw.decode("utf-8")
                        except UnicodeDecodeError:
                            logger.info(
                                "GLAGOL_CHAT_DIAG frame type=binary bytes=%d decode=utf8_failed",
                                len(message.data),
                            )
                            continue
                    try:
                        payload = json.loads(raw)
                    except (TypeError, ValueError):
                        logger.info(
                            "GLAGOL_CHAT_DIAG frame type=%s bytes=%d format=non_json",
                            message.type.name.lower(), len(raw) if isinstance(raw, (str, bytes)) else 0,
                        )
                        continue
                    if not isinstance(payload, dict):
                        logger.info(
                            "GLAGOL_CHAT_DIAG event type=%s json_root=%s",
                            message.type.name.lower(), type(payload).__name__,
                        )
                        continue

                    received_events += 1
                    status = str(payload.get("status") or "").upper()
                    received_success = received_success or status in {"SUCCESS", "OK"}
                    correlation = next(
                        (payload.get(key) for key in ("requestId", "request_id", "requestID") if payload.get(key)),
                        None,
                    )
                    if correlation and str(correlation) != request_id:
                        logger.info(
                            "GLAGOL_CHAT_DIAG event=uncorrelated status=%s keys=%s",
                            status or "none", ",".join(sorted(map(str, payload.keys())))[:400],
                        )
                        continue

                    response_text = _extract_response_text(payload)
                    logger.info(
                        "GLAGOL_CHAT_DIAG event status=%s keys=%s text_found=%s text_fields=%s",
                        status or "none",
                        ",".join(sorted(map(str, payload.keys())))[:400],
                        bool(response_text),
                        ",".join(_response_text_field_paths(payload)) or "none",
                    )
                    if response_text:
                        return response_text

                logger.info(
                    "GLAGOL_CHAT_DIAG finished received_frames=%d received_events=%d success=%s",
                    received_frames, received_events, received_success,
                )
                if received_success:
                    return (
                        "Алиса ответила голосом, но станция не передала текст ответа. "
                        "Для этого ответа Яндекс не предоставил текст приложению."
                    )
                return "Команда отправлена, но станция не передала текстовый ответ."

    async def _resolve_musicbrainz_cover(self, title: str, artist: str, album: str) -> str | None:
        """Use MusicBrainz metadata plus the Cover Art Archive as a final catalog fallback."""
        timeout = aiohttp.ClientTimeout(total=9, connect=4, sock_read=6)
        headers = {
            "User-Agent": "AliceControl/1.0.0 (https://github.com/lalalaebala598/alice-control)",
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

    async def resolve_track_cover(
        self, title: str, artist: str = "", album: str = "",
        duration: float | int | None = None, version: str = "",
    ) -> str | None:
        """Resolve artwork in strict priority: Yandex, Apple Music, MusicBrainz/CAA."""
        title = str(title or "").strip()
        artist = str(artist or "").strip()
        album = str(album or "").strip()
        version = str(version or "").strip()
        if not title and not album:
            return None

        search_title = title
        if version and version.casefold() not in title.casefold():
            search_title = f"{title} {version}".strip()
        key = f"{search_title}|{artist}|{album}|{duration or ''}".casefold()
        now = time.monotonic()
        with self._cache_lock:
            cached = self._cover_cache.get(key)
            if cached and cached[0] > now:
                return cached[1]

        timeout = aiohttp.ClientTimeout(total=9, connect=3, sock_read=6)
        cover = None
        yandex_headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
            "Accept": "application/json, text/javascript, */*",
            "Referer": "https://music.yandex.ru/",
        }

        # 1. Yandex Music is the primary catalog fallback after the Station's own artwork.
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
                        payload = await response.json(content_type=None)
                        cover = extract_search_cover(payload, search_title, artist, album, duration)
                        # Duration metadata from Station firmware is not always identical to
                        # catalog runtimes (radio edits, silence padding, remasters). Retry
                        # without duration, while retaining strict title/artist/version checks.
                        if not cover and duration:
                            cover = extract_search_cover(payload, search_title, artist, album, None)
                logger.info("ARTWORK_DIAG provider=yandex_api outcome=%s query=%r",
                            "match" if cover else "miss", query[:120])
                if cover:
                    break
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
                logger.warning("ARTWORK_DIAG provider=yandex_api outcome=error error=%s detail=%s",
                               type(error).__name__, str(error)[:200])
                if isinstance(error, aiohttp.ClientResponseError) and error.status in {403, 451}:
                    logger.info("ARTWORK_DIAG provider=yandex_api outcome=region_or_access_block")
                    break
            if not cover:
                try:
                    async with aiohttp.ClientSession(timeout=timeout, headers=yandex_headers) as session:
                        async with session.get(
                            "https://music.yandex.ru/handlers/music-search.jsx",
                            params={"text": query, "page": 0},
                        ) as response:
                            response.raise_for_status()
                            payload = await response.json(content_type=None)
                            cover = extract_handler_cover(payload, search_title, artist, album, duration)
                            if not cover and duration:
                                cover = extract_handler_cover(payload, search_title, artist, album, None)
                    logger.info("ARTWORK_DIAG provider=yandex_web outcome=%s query=%r",
                                "match" if cover else "miss", query[:120])
                    if cover:
                        break
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
                    logger.warning("ARTWORK_DIAG provider=yandex_web outcome=error error=%s detail=%s",
                                   type(error).__name__, str(error)[:200])

        # 2. Apple Music/iTunes: exact track match first, then exact album release.
        if not cover and title:
            for country in ("ru", "us", "gb"):
                for term in (f"{search_title} {artist}".strip(), search_title):
                    try:
                        async with aiohttp.ClientSession(timeout=timeout, headers={
                            "User-Agent": "AliceControl/1.3.0",
                            "Accept": "application/json",
                        }) as session:
                            async with session.get(
                                "https://itunes.apple.com/search",
                                params={"term": term, "entity": "song", "limit": 100, "country": country},
                            ) as response:
                                response.raise_for_status()
                                payload = await response.json(content_type=None)
                                cover = extract_itunes_cover(payload, search_title, artist, album, duration)
                                if not cover and duration:
                                    cover = extract_itunes_cover(payload, search_title, artist, album, None)
                        logger.info("ARTWORK_DIAG provider=apple country=%s outcome=%s",
                                    country, "match" if cover else "miss")
                        if cover:
                            break
                    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
                        logger.debug("Apple track artwork lookup failed: %s", type(error).__name__)
                if cover:
                    break

        if not cover and album:
            for country in ("ru", "us", "gb"):
                try:
                    async with aiohttp.ClientSession(timeout=timeout, headers={
                        "User-Agent": "AliceControl/1.3.0",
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
                    logger.debug("Apple album artwork lookup failed: %s", type(error).__name__)

        # 3. MusicBrainz release metadata -> Cover Art Archive image.
        if not cover:
            try:
                cover = await self._resolve_musicbrainz_cover(search_title, artist, album)
                logger.info("ARTWORK_DIAG provider=musicbrainz outcome=%s", "match" if cover else "miss")
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
                logger.warning("ARTWORK_DIAG provider=musicbrainz outcome=error error=%s", type(error).__name__)

        # 4. Extra public catalog fallback. It is intentionally last so the
        # requested Yandex -> Apple -> MusicBrainz -> Cover Art Archive order is preserved.
        if not cover:
            for query in dict.fromkeys((search_title, f"{search_title} {artist}".strip())):
                try:
                    async with aiohttp.ClientSession(timeout=timeout, headers={
                        "User-Agent": "AliceControl/1.3.0",
                        "Accept": "application/json",
                    }) as session:
                        async with session.get(
                            "https://api.deezer.com/search/track",
                            params={"q": query, "limit": 100},
                        ) as response:
                            response.raise_for_status()
                            payload = await response.json(content_type=None)
                            cover = extract_deezer_cover(payload, search_title, artist, album, duration)
                            if not cover and duration:
                                cover = extract_deezer_cover(payload, search_title, artist, album, None)
                    logger.info("ARTWORK_DIAG provider=deezer outcome=%s", "match" if cover else "miss")
                    if cover:
                        break
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
                    logger.debug("Deezer artwork lookup failed: %s", type(error).__name__)

        with self._cache_lock:
            self._cover_cache[key] = (time.monotonic() + (6 * 3600 if cover else 30), cover)
            if len(self._cover_cache) > 512:
                for old_key, _ in sorted(self._cover_cache.items(), key=lambda item: item[1][0])[:128]:
                    self._cover_cache.pop(old_key, None)

        if cover:
            logger.info("ARTWORK_DIAG outcome=cover_found host=%s", urlparse(cover).hostname or "unknown")
        else:
            logger.warning(
                "ARTWORK_DIAG outcome=all_sources_missed title=%r artist=%r album=%r",
                title[:120], artist[:120], album[:120],
            )
        return cover

    async def read_state(self, device: dict[str, Any], timeout_seconds: float = 2.8) -> dict[str, Any] | None:
        wait_seconds = max(0.25, min(2.8, float(timeout_seconds)))
        timeout = aiohttp.ClientTimeout(total=wait_seconds + 2.0, connect=1.0, sock_connect=1.0, sock_read=wait_seconds + 0.5)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            token = await self._token(session, device)
            async with session.ws_connect(f"wss://{device['ip']}:{device['port']}", ssl=False, heartbeat=20) as ws:
                await ws.send_json(self._envelope(token, {"command": "getState"}))
                deadline = time.monotonic() + wait_seconds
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
        """Send a transport command without waiting for slow state confirmation."""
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

        if action in {"play", "pause"}:
            # Use the same Alice text-command path as a spoken request. Native
            # transport verbs are not consistently acted on by every Station model.
            phrase = "Продолжи музыку" if action == "play" else "Поставь музыку на паузу"
            try:
                await self.send_text(device, phrase, wait_for_response=False)
                return None
            except (aiohttp.ClientError, asyncio.TimeoutError, RuntimeError) as error:
                logger.warning("Alice text transport failed for %s; trying native command: %s", action, type(error).__name__)

        timeout = aiohttp.ClientTimeout(total=3.0, connect=1.5, sock_connect=1.5, sock_read=2.0)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            token = await self._token(session, device)
            async with session.ws_connect(f"wss://{device['ip']}:{device['port']}", ssl=False, heartbeat=20) as ws:
                await ws.send_json(self._envelope(token, command))
                # For play/pause, a successful websocket send is the acknowledgement.
                # State is refreshed independently by the UI; do not block the button on polling.
                if action in {"play", "pause"}:
                    return None
                await asyncio.sleep(0.15)
                try:
                    await ws.send_json(self._envelope(token, {"command": "getState"}))
                    message = await asyncio.wait_for(ws.receive(), timeout=1.2)
                    if message.type == aiohttp.WSMsgType.TEXT:
                        return extract_state(json.loads(message.data), device)
                except (asyncio.TimeoutError, aiohttp.ClientError, TypeError, ValueError):
                    logger.debug("Transport state snapshot unavailable after %s", action)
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

