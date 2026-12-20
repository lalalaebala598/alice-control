"""Authenticated Yandex Music library and feedback operations.

The app stores only the existing Yandex x-token in Windows Credential Manager.
A short-lived Music OAuth token is exchanged on demand and never persisted.
"""
from __future__ import annotations

import json
import logging
import re
import urllib.parse
import urllib.request
from typing import Any

logger = logging.getLogger(__name__)

OAUTH_CLIENT_ID = "23cabbbdc6cd418abb4b39c32c41195d"
OAUTH_CLIENT_SECRET = "53bc75238f0c4d08a118e51fe9203300"


class MusicLibraryError(RuntimeError):
    """A safe, user-displayable library error."""


def _music_oauth_token(x_token: str) -> str:
    payload = urllib.parse.urlencode({
        "client_secret": OAUTH_CLIENT_SECRET,
        "client_id": OAUTH_CLIENT_ID,
        "grant_type": "x-token",
        "access_token": x_token,
    }).encode("ascii")
    request = urllib.request.Request(
        "https://oauth.mobile.yandex.net/1/token",
        data=payload,
        headers={"User-Agent": "AliceControl/1.0", "Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            data = json.loads(response.read(1024 * 1024).decode("utf-8"))
    except Exception as error:
        logger.info("Yandex Music token exchange failed: %s", type(error).__name__)
        raise MusicLibraryError("Не удалось подключиться к Яндекс Музыке. Проверь авторизацию.") from error
    token = data.get("access_token") if isinstance(data, dict) else None
    if not token:
        raise MusicLibraryError("Яндекс не выдал временный токен музыкальной библиотеки.")
    return str(token)


def _value(obj: Any, *names: str, default: Any = None) -> Any:
    for name in names:
        value = obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)
        if value is not None:
            return value
    return default


def _cover_uri(obj: Any) -> str:
    uri = _value(obj, "cover_uri", "coverUri", default="") or ""
    if not uri:
        albums = _value(obj, "albums", default=[]) or []
        if albums:
            uri = _value(albums[0], "cover_uri", "coverUri", default="") or ""
    if not uri:
        cover = _value(obj, "cover", default=None)
        uri = _value(cover, "uri", default="") or ""
    if not uri:
        return ""
    uri = str(uri).replace("%%", "400x400")
    if uri.startswith("http"):
        return uri
    return "https://" + uri.lstrip("/")


def _artists(obj: Any) -> str:
    artists = _value(obj, "artists", default=[]) or []
    names = [str(_value(item, "name", default=item) or "").strip() for item in artists]
    return ", ".join(name for name in names if name)


def _track_item(track: Any, feedback: str = "") -> dict[str, Any]:
    track_id = _value(track, "id", "track_id", default="")
    album_id = _value(track, "album_id", "albumId", default=None)
    return {
        "id": str(track_id or ""),
        "albumId": str(album_id or ""),
        "title": str(_value(track, "title", default="Без названия") or "Без названия"),
        "artist": _artists(track),
        "album": str(_value((_value(track, "albums", default=[]) or [{}])[0], "title", default="") or ""),
        "cover": _cover_uri(track),
        "feedback": feedback,
        "kind": "track",
    }


def _like_data(like: Any) -> Any:
    return _value(like, "data", default=like)


def _album_item(album: Any) -> dict[str, Any]:
    return {
        "id": str(_value(album, "id", default="") or ""),
        "title": str(_value(album, "title", default="Без названия") or "Без названия"),
        "artist": _artists(album),
        "cover": _cover_uri(album),
        "kind": "album",
    }


def _playlist_item(playlist: Any) -> dict[str, Any]:
    owner = _value(playlist, "owner", default=None)
    owner_id = _value(owner, "uid", "user_id", default=_value(playlist, "uid", "user_id", default=""))
    kind = _value(playlist, "kind", "playlist_id", default="")
    return {
        "id": str(kind or ""),
        "ownerId": str(owner_id or ""),
        "title": str(_value(playlist, "title", default="Без названия") or "Без названия"),
        "artist": str(_value(playlist, "description", default="") or ""),
        "cover": _cover_uri(playlist),
        "trackCount": int(_value(playlist, "track_count", "trackCount", default=0) or 0),
        "kind": "playlist",
    }


def _track_list(value: Any) -> list[Any]:
    tracks = _value(value, "tracks", default=value)
    return list(tracks or [])


def _client(x_token: str):
    try:
        from yandex_music import Client
    except ImportError as error:
        raise MusicLibraryError("Музыкальный модуль не установлен. Обнови Alice Control.") from error
    token = _music_oauth_token(x_token)
    try:
        return Client(token, report_unknown_fields=False).init()
    except Exception as error:
        logger.info("Yandex Music client initialization failed: %s", type(error).__name__)
        raise MusicLibraryError("Яндекс Музыка не приняла авторизацию. Переподключи аккаунт Яндекса.") from error


def load_library(x_token: str) -> dict[str, Any]:
    client = _client(x_token)
    try:
        liked = _track_list(client.users_likes_tracks())
        disliked = _track_list(client.users_dislikes_tracks())
        albums = [_album_item(_like_data(item)) for item in (client.users_likes_albums() or [])]
        liked_playlists = [_playlist_item(_like_data(item)) for item in (client.users_likes_playlists() or [])]
        own_playlists = [_playlist_item(item) for item in (client.users_playlists_list() or [])]
        artists = []
        for item in (client.users_likes_artists() or []):
            artist = _like_data(item)
            artists.append({
                "id": str(_value(artist, "id", default="") or ""),
                "title": str(_value(artist, "name", "title", default="Без названия") or "Без названия"),
                "cover": _cover_uri(artist),
                "kind": "artist",
            })
        liked_tracks = [_track_item(track, "like") for track in liked]
        disliked_tracks = [_track_item(track, "dislike") for track in disliked]
        return {
            "ok": True,
            "user": str(_value(_value(client.me, "account", default=None), "display_name", "first_name", default="Яндекс Музыка") or "Яндекс Музыка"),
            "likedTracks": liked_tracks,
            "dislikedTracks": disliked_tracks,
            "albums": albums,
            "likedPlaylists": liked_playlists,
            "playlists": own_playlists,
            "artists": artists,
            "counts": {
                "likedTracks": len(liked_tracks), "dislikedTracks": len(disliked_tracks),
                "albums": len(albums), "likedPlaylists": len(liked_playlists),
                "playlists": len(own_playlists), "artists": len(artists),
            },
        }
    except MusicLibraryError:
        raise
    except Exception as error:
        logger.info("Yandex Music library request failed: %s", type(error).__name__)
        raise MusicLibraryError("Не удалось загрузить библиотеку Яндекс Музыки. Попробуй обновить её позже.") from error


def _resolve_track_id(client: Any, raw_id: str, title: str, artist: str) -> str:
    candidate = str(raw_id or "").strip()
    match = re.fullmatch(r"(\d+)(?::\d+)?", candidate)
    if match:
        return match.group(1)
    query = " ".join(part for part in (title.strip(), artist.strip()) if part)
    if not query:
        raise MusicLibraryError("Станция не передала идентификатор или название трека.")
    try:
        result = client.search(query, type_="track")
        tracks = _value(_value(result, "tracks", default=None), "results", default=[]) or []
        wanted_title = " ".join(title.casefold().split())
        wanted_artist = " ".join(artist.casefold().split())
        for track in tracks:
            found_title = " ".join(str(_value(track, "title", default="") or "").casefold().split())
            found_artist = " ".join(_artists(track).casefold().split())
            if found_title == wanted_title and (not wanted_artist or found_artist == wanted_artist):
                found_id = _value(track, "id", default="")
                if found_id:
                    return str(found_id)
    except Exception as error:
        logger.info("Could not resolve current track in Yandex Music: %s", type(error).__name__)
    raise MusicLibraryError("Не удалось точно определить трек в Яндекс Музыке. Отметку не меняли.")


def set_track_feedback(x_token: str, track_id: str, title: str, artist: str, feedback: str, enabled: bool) -> dict[str, Any]:
    if feedback not in {"like", "dislike"}:
        raise MusicLibraryError("Неизвестный тип отметки.")
    client = _client(x_token)
    resolved_id = _resolve_track_id(client, track_id, title, artist)
    try:
        if feedback == "like":
            success = client.users_likes_tracks_add(resolved_id) if enabled else client.users_likes_tracks_remove(resolved_id)
        else:
            if enabled:
                # A dislike should replace a previous like, not leave conflicting marks.
                removed = client.users_likes_tracks_remove(resolved_id)
                if removed is not True:
                    raise MusicLibraryError("Не удалось снять предыдущий лайк. Дизлайк не отправляли.")
                success = client.users_dislikes_tracks_add(resolved_id)
            else:
                success = client.users_dislikes_tracks_remove(resolved_id)
        if success is not True:
            raise MusicLibraryError("Яндекс Музыка не подтвердила изменение. Библиотека не обновлена.")
        return {"ok": True, "trackId": resolved_id, "feedback": feedback if enabled else "none"}
    except MusicLibraryError:
        raise
    except Exception as error:
        logger.info("Yandex Music feedback request failed: %s", type(error).__name__)
        raise MusicLibraryError("Не удалось изменить отметку в Яндекс Музыке.") from error
