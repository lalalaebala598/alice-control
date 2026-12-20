"""Resolve a playable Yandex Music stream for local desktop output."""
from __future__ import annotations

import logging
from typing import Any

from .music_library import MusicLibraryError, _client, _hydrate_track, _resolve_track_id, _value, _artists

logger = logging.getLogger(__name__)


def resolve_track_stream(x_token: str, track_id: str, title: str, artist: str = "") -> dict[str, Any]:
    """Return a short-lived direct stream URL for one exact catalog track."""
    if not x_token:
        raise MusicLibraryError("Подключи аккаунт Яндекса в настройках.")
    client = _client(x_token)
    resolved_id = _resolve_track_id(client, track_id, title, artist)
    try:
        tracks = client.tracks([resolved_id])
        track = _hydrate_track(client, tracks[0]) if tracks else None
        if not track:
            raise MusicLibraryError("Не удалось найти текущий трек в Яндекс Музыке.")
        infos = track.get_download_info(codec="mp3", bitrate_in_kbps=192)
        if not infos:
            infos = track.get_download_info(codec="mp3", bitrate_in_kbps=128)
        if not infos:
            raise MusicLibraryError("Для этого трека Яндекс Музыка не предоставила поток.")
        info = max(infos, key=lambda item: int(_value(item, "bitrate_in_kbps", "bitrateInKbps", default=0) or 0))
        url = info.get_direct_link()
        if not isinstance(url, str) or not url.startswith("https://"):
            raise MusicLibraryError("Не удалось получить безопасную ссылку на аудио.")
        return {
            "url": url,
            "trackId": resolved_id,
            "title": str(_value(track, "title", default=title) or title),
            "artist": _artists(track) or artist,
            "album": str(_value((_value(track, "albums", default=[]) or [{}])[0], "title", default="") or ""),
        }
    except MusicLibraryError:
        raise
    except Exception as error:
        logger.info("Desktop stream resolution failed: %s", type(error).__name__)
        raise MusicLibraryError("Не удалось подготовить воспроизведение на компьютере. Проверь подписку и попробуй ещё раз.") from error
