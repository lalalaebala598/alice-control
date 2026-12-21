"""LRCLIB lyrics lookup and LRC timestamp parsing for Karaoke Mode.

Lyrics are fetched on demand and cached in memory. No account token is needed.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

logger = logging.getLogger(__name__)

_API = "https://lrclib.net/api"
_USER_AGENT = "AliceControl/2.0.5 (desktop lyrics client)"
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_TTL = 60 * 60 * 12
_MAX_RESPONSE = 1024 * 1024
_MAX_LYRICS_CHARS = 120_000
_TIMESTAMP = re.compile(r"\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\]")


class LyricsError(RuntimeError):
    """A safe, user-displayable lyrics lookup error."""


def _norm(value: Any) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", str(value or "").casefold().replace("ё", "е"), flags=re.UNICODE).split())


def _request_json(path: str, params: dict[str, str]) -> Any:
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(
        f"{_API}/{path}?{query}",
        headers={"User-Agent": _USER_AGENT, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            raw = response.read(_MAX_RESPONSE + 1)
        if len(raw) > _MAX_RESPONSE:
            raise LyricsError("Источник текста вернул слишком большой ответ.")
        return json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        if error.code in {429, 500, 502, 503, 504}:
            raise LyricsError("Источник текстов временно недоступен. Попробуй чуть позже.") from error
        logger.info("Lyrics provider returned HTTP %s", error.code)
        raise LyricsError("Не удалось получить текст песни.") from error
    except LyricsError:
        raise
    except Exception as error:
        logger.info("Lyrics provider request failed: %s", type(error).__name__)
        raise LyricsError("Не удалось подключиться к источнику текстов. Проверь интернет.") from error


def parse_lrc(value: str) -> list[dict[str, Any]]:
    """Expand LRC timestamps into sorted, seekable lyric lines."""
    parsed: list[dict[str, Any]] = []
    for raw_line in str(value or "").replace("\r", "").split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        stamps = list(_TIMESTAMP.finditer(line))
        if not stamps:
            continue
        text = line[stamps[-1].end():].strip()
        if not text:
            continue
        for stamp in stamps:
            minutes = int(stamp.group(1))
            seconds = int(stamp.group(2))
            fraction = stamp.group(3) or "0"
            fraction_seconds = int(fraction) / (10 ** len(fraction))
            parsed.append({"time": minutes * 60 + seconds + fraction_seconds, "text": text})
    parsed.sort(key=lambda item: item["time"])
    return parsed[:4000]


def _candidate_score(candidate: dict[str, Any], title: str, artist: str, album: str, duration: float | None) -> int | None:
    candidate_title = _norm(candidate.get("trackName"))
    candidate_artist = _norm(candidate.get("artistName"))
    wanted_title, wanted_artist = _norm(title), _norm(artist)
    if not candidate_title or candidate_title != wanted_title:
        return None
    if wanted_artist and candidate_artist != wanted_artist:
        return None
    score = 100
    candidate_album = _norm(candidate.get("albumName"))
    wanted_album = _norm(album)
    if wanted_album and candidate_album:
        score += 20 if wanted_album == candidate_album else -8
    try:
        candidate_duration = float(candidate.get("duration") or 0)
    except (TypeError, ValueError):
        candidate_duration = 0
    if duration and candidate_duration:
        delta = abs(duration - candidate_duration)
        if delta > max(12, duration * 0.08):
            return None
        score += 15 if delta <= 2 else 8
    return score


def _serialize_result(item: dict[str, Any]) -> dict[str, Any]:
    synced = str(item.get("syncedLyrics") or "")[:_MAX_LYRICS_CHARS]
    plain = str(item.get("plainLyrics") or "")[:_MAX_LYRICS_CHARS]
    lines = parse_lrc(synced) if synced else []
    if lines:
        return {
            "ok": True, "synced": True, "lines": lines,
            "provider": "LRCLIB", "instrumental": False,
        }
    text = plain or synced
    if text.strip():
        plain_lines = [line.strip() for line in text.splitlines() if line.strip()]
        return {
            "ok": True, "synced": False,
            "lines": [{"time": 0, "text": line} for line in plain_lines[:1500]],
            "provider": "LRCLIB", "instrumental": False,
        }
    if item.get("instrumental") is True:
        return {"ok": True, "synced": False, "lines": [], "provider": "LRCLIB", "instrumental": True}
    return {"ok": False, "error": "Для этой песни пока не найден текст."}


def fetch_yandex_lyrics(
    x_token: str, track_id: str, title: str, artist: str, album: str = "", duration: Any = None
) -> dict[str, Any] | None:
    """Prefer the authenticated Yandex Music lyrics endpoint and return timed LRC when available."""
    if not x_token:
        return None
    try:
        from .music_library import _client, _resolve_track_id

        client = _client(x_token, timeout=10)
        resolved_id = _resolve_track_id(client, track_id, title, artist, album)
        item = client.tracks_lyrics(resolved_id, format_="LRC")
        if not item:
            return None
        raw = item.fetch_lyrics()
        result = _serialize_result({"syncedLyrics": str(raw or "")})
        if result.get("ok"):
            result["provider"] = "Яндекс Музыка"
            return result
    except Exception as error:
        # Some catalog entries do not expose lyrics or the authenticated endpoint
        # may not have rights for them. The public LRCLIB lookup remains a fallback.
        logger.info("Yandex Music lyrics unavailable (%s)", type(error).__name__)
    return None


def fetch_lyrics(title: str, artist: str, album: str = "", duration: Any = None) -> dict[str, Any]:
    """Fetch exact or best matching lyrics from LRCLIB, preferring synced LRC."""
    title, artist, album = str(title or "").strip(), str(artist or "").strip(), str(album or "").strip()
    if not title or not artist:
        raise LyricsError("Не хватает названия песни или исполнителя.")
    try:
        seconds = float(duration) if duration not in (None, "") else None
        if seconds is not None and seconds > 10000:
            seconds /= 1000
        if seconds is not None and seconds <= 0:
            seconds = None
    except (TypeError, ValueError):
        seconds = None
    cache_key = "|".join((_norm(title), _norm(artist), _norm(album), str(round(seconds or 0))))
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _CACHE.get(cache_key)
        if cached and cached[0] > now:
            return dict(cached[1])
    params = {"track_name": title, "artist_name": artist}
    if album:
        params["album_name"] = album
    if seconds:
        params["duration"] = str(round(seconds))
    item = _request_json("get", params)
    if not isinstance(item, dict) or not (item.get("syncedLyrics") or item.get("plainLyrics") or item.get("instrumental")):
        results = _request_json("search", {"track_name": title, "artist_name": artist})
        candidates = [candidate for candidate in (results if isinstance(results, list) else []) if isinstance(candidate, dict)]
        ranked = [
            (_candidate_score(candidate, title, artist, album, seconds), candidate)
            for candidate in candidates
        ]
        ranked = [(score, candidate) for score, candidate in ranked if score is not None]
        item = max(ranked, key=lambda pair: pair[0])[1] if ranked else None
    if not isinstance(item, dict):
        result = {"ok": False, "error": "Для этой песни пока не найден текст."}
    else:
        result = _serialize_result(item)
    with _CACHE_LOCK:
        if len(_CACHE) > 256:
            for key, (expiry, _) in list(_CACHE.items()):
                if expiry <= now:
                    _CACHE.pop(key, None)
            while len(_CACHE) > 220:
                _CACHE.pop(next(iter(_CACHE)))
        _CACHE[cache_key] = (now + _CACHE_TTL, dict(result))
    return result
