"""Resolve a playable Yandex Music stream for local desktop output."""
from __future__ import annotations

import logging
import re
import time
from typing import Any

from .music_library import MusicLibraryError, _client, _hydrate_track, _resolve_track_id, _value, _artists

logger = logging.getLogger(__name__)


def advance_playback_position(position: int | float, captured_at: float, playing: bool, now: float | None = None) -> int:
    """Advance a captured track position by the time spent preparing its stream."""
    base = max(0.0, float(position or 0))
    if not playing:
        return int(base)
    current = time.monotonic() if now is None else float(now)
    elapsed = max(0.0, current - float(captured_at))
    return int(base + elapsed)


def clamp_seek_position(position_ms: int, duration_ms: int) -> int:
    """Keep a seek target inside the playable media range."""
    target = max(0, int(position_ms))
    duration = max(0, int(duration_ms))
    return min(target, max(0, duration - 250)) if duration else target


def resolve_track_stream(x_token: str, track_id: str, title: str, artist: str = "") -> dict[str, Any]:
    """Resolve a full, non-preview Yandex Music stream for desktop playback."""
    if not x_token:
        raise MusicLibraryError("Подключи аккаунт Яндекса в настройках.")

    client = _client(x_token)
    candidate = str(track_id or "").strip()
    match = re.fullmatch(r"(\d+)(?::(\d+))?", candidate)
    # Keep the album component: Yandex Music identifies a playable recording
    # by the pair track_id:album_id when that context is available.
    resolved_id = candidate if match else _resolve_track_id(client, candidate, title, artist)

    try:
        tracks = client.tracks([resolved_id])
        track = _hydrate_track(client, tracks[0]) if tracks else None
        if not track:
            raise MusicLibraryError("Не удалось найти текущий трек в Яндекс Музыке.")

        # Use the documented Client endpoint. Track.get_download_info accepts
        # get_direct_links as its first argument; codec/bitrate are not filters.
        infos = client.tracks_download_info(resolved_id, get_direct_links=False) or []
        playable = [
            item for item in infos
            if str(_value(item, "codec", default="")).lower() in {"mp3", "aac"}
            and not bool(_value(item, "preview", default=False))
        ]
        if not playable:
            raise MusicLibraryError(
                "Яндекс Музыка не предоставила полный аудиопоток для этого трека. "
                "Проверь доступность трека и подписку."
            )

        info = max(
            playable,
            key=lambda item: int(_value(item, "bitrate_in_kbps", "bitrateInKbps", default=0) or 0),
        )
        url = _value(info, "direct_link", "directLink", default="") or ""
        if not isinstance(url, str) or not url.startswith("https://"):
            url = info.get_direct_link()
        if not isinstance(url, str) or not url.startswith("https://"):
            raise MusicLibraryError("Яндекс Музыка не вернула безопасную ссылку на аудио.")

        albums = _value(track, "albums", default=[]) or []
        return {
            "url": url,
            "trackId": resolved_id,
            "title": str(_value(track, "title", default=title) or title),
            "artist": _artists(track) or artist,
            "album": str(_value(albums[0], "title", default="") or "") if albums else "",
        }
    except MusicLibraryError:
        raise
    except Exception as error:
        # Keep the technical cause in the local log, without exposing tokens or
        # signed stream URLs to the UI.
        logger.exception("Desktop stream resolution failed (%s)", type(error).__name__)
        raise MusicLibraryError(
            "Не удалось получить аудиопоток Яндекс Музыки. "
            "Проверь доступ к треку и подключение аккаунта."
        ) from error
