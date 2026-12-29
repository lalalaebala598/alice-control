"""Authenticated Yandex Music library and feedback operations.

The app stores only the existing Yandex x-token in Windows Credential Manager.
A short-lived Music OAuth token is exchanged on demand and never persisted.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .storage import app_data_dir

logger = logging.getLogger(__name__)

_LIBRARY_CACHE_DIR = app_data_dir() / "cache" / "music-library"
_OAUTH_CACHE: dict[str, tuple[str, float]] = {}
_OAUTH_CACHE_LOCK = threading.Lock()

OAUTH_CLIENT_ID = "23cabbbdc6cd418abb4b39c32c41195d"
OAUTH_CLIENT_SECRET = "53bc75238f0c4d08a118e51fe9203300"


class MusicLibraryError(RuntimeError):
    """A safe, user-displayable library error."""


class MusicAuthError(MusicLibraryError):
    """Yandex explicitly rejected the supplied authentication token."""


def _music_oauth_token(x_token: str) -> str:
    cache_key = hashlib.sha256(x_token.encode("utf-8")).hexdigest()
    with _OAUTH_CACHE_LOCK:
        cached = _OAUTH_CACHE.get(cache_key)
        if cached and cached[1] > time.monotonic():
            return cached[0]
    payload = urllib.parse.urlencode({
        "client_secret": OAUTH_CLIENT_SECRET,
        "client_id": OAUTH_CLIENT_ID,
        "grant_type": "x-token",
        "access_token": x_token,
    }).encode("ascii")
    request = urllib.request.Request(
        "https://oauth.mobile.yandex.net/1/token",
        data=payload,
        headers={"User-Agent": "AliceControl/1.1", "Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            data = json.loads(response.read(1024 * 1024).decode("utf-8"))
    except urllib.error.HTTPError as error:
        logger.info("Yandex Music token exchange returned HTTP %s", error.code)
        if error.code in {400, 401, 403}:
            raise MusicAuthError("Яндекс отклонил токен авторизации.") from error
        raise MusicLibraryError("Не удалось подключиться к Яндекс Музыке. Попробуй позже.") from error
    except Exception as error:
        logger.info("Yandex Music token exchange failed: %s", type(error).__name__)
        raise MusicLibraryError("Не удалось подключиться к Яндекс Музыке. Проверь интернет.") from error
    token = data.get("access_token") if isinstance(data, dict) else None
    if not token:
        oauth_error = str(data.get("error", "")).casefold() if isinstance(data, dict) else ""
        if oauth_error in {"invalid_grant", "invalid_token", "unauthorized", "invalid_request"}:
            raise MusicAuthError("Яндекс отклонил токен авторизации.")
        raise MusicLibraryError("Яндекс не выдал временный токен музыкальной библиотеки.")
    expires_in = int(data.get("expires_in", 3600) or 3600)
    with _OAUTH_CACHE_LOCK:
        _OAUTH_CACHE[cache_key] = (str(token), time.monotonic() + max(60, expires_in - 120))
    return str(token)


def _value(obj: Any, *names: str, default: Any = None) -> Any:
    for name in names:
        value = obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)
        if value is not None:
            return value
    return default


def _cover_uri(obj: Any) -> str:
    uri = _value(obj, "cover_uri", "coverUri", "og_image", "ogImage", default="") or ""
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


def _artist_objects(obj: Any) -> list[Any]:
    return list(_value(obj, "artists", default=[]) or [])


def _artists(obj: Any) -> str:
    names = [str(_value(item, "name", default=item) or "").strip() for item in _artist_objects(obj)]
    return ", ".join(name for name in names if name)


def _artist_photo_uris(artist: Any) -> list[str]:
    """Collect distinct portrait and background variants from Yandex artist models."""
    result: list[str] = []
    seen: set[str] = set()
    visited: set[int] = set()

    def add_uri(value: Any) -> None:
        text = str(value or "").strip().replace("%%", "1000x1000")
        if not text:
            return
        if not text.startswith(("http://", "https://")):
            text = "https://" + text.lstrip("/")
        if text.startswith("https://") and text not in seen:
            seen.add(text)
            result.append(text)

    def collect(value: Any, depth: int = 0) -> None:
        if value is None or depth > 6 or len(result) >= 24:
            return
        if isinstance(value, (list, tuple, set)):
            for child in value:
                collect(child, depth + 1)
            return
        if isinstance(value, str):
            add_uri(value)
            return
        marker = id(value)
        if marker in visited:
            return
        visited.add(marker)

        # Prefer an explicit artist gallery, then the nested primary artist,
        # then this model's own portrait URI. This preserves the public
        # _artist_item contract while keeping BriefInfo's main portrait first.
        for field in ("photos", "images", "pictures", "photo", "artist",
                      "brief_info", "briefInfo", "artist_info", "artistInfo"):
            child = _value(value, field, default=None)
            if child is not None and child is not value:
                collect(child, depth + 1)

        # Yandex model versions use different names for the same image field.
        for field in ("uri", "url", "src", "cover_uri", "coverUri",
                      "url_template", "urlTemplate", "background_image_url",
                      "backgroundImageUrl"):
            uri = _value(value, field, default=None)
            if isinstance(uri, str):
                add_uri(uri)

        # BriefInfo.all_covers and image variants follow the primary portrait.
        for field in ("all_covers", "allCovers", "thumbnails", "cover",
                      "avatar", "background", "background_image",
                      "backgroundImage", "cover_uris", "coverUris"):
            child = _value(value, field, default=None)
            if child is not None and child is not value:
                collect(child, depth + 1)

    collect(artist)
    return result[:24]


def _artist_cover_uri(artist: Any) -> str:
    """Return only artwork explicitly attached to the artist, never an album cover."""
    photos = _artist_photo_uris(artist)
    return photos[0] if photos else ""


def _artist_item(artist: Any) -> dict[str, Any]:
    photos = _artist_photo_uris(artist)
    return {"id": str(_value(artist, "id", default="") or ""),
            "name": str(_value(artist, "name", default="Исполнитель") or "Исполнитель"),
            "cover": photos[0] if photos else "", "photos": photos, "kind": "artist"}


def _hydrate_track(client: Any, track: Any) -> Any:
    title = str(_value(track, "title", default="") or "").strip()
    # TrackShort objects can contain a title while omitting artist metadata.
    # Hydrate those records too, otherwise the artist collection is silently empty.
    if title and title != "Без названия" and _artist_objects(track):
        return track
    fetch_track = getattr(track, "fetch_track", None)
    if callable(fetch_track):
        try:
            full = fetch_track()
            if full:
                return full
        except Exception as error:
            logger.debug("TrackShort hydration failed: %s", type(error).__name__)
    track_id = _value(track, "id", default="")
    album_id = _value(track, "album_id", "albumId", default="")
    if track_id:
        candidates = [str(track_id) + (":" + str(album_id) if album_id else "")]
        try:
            full_tracks = client.tracks(candidates)
            if full_tracks:
                return full_tracks[0]
        except Exception as error:
            logger.debug("Track ID hydration failed: %s", type(error).__name__)
    return track


def _track_item(track: Any, feedback: str = "") -> dict[str, Any]:
    track_id = _value(track, "id", "track_id", default="")
    albums = _value(track, "albums", default=[]) or []
    album_id = _value(track, "album_id", "albumId", default=None)
    if album_id is None and albums:
        album_id = _value(albums[0], "id", default=None)
    return {
        "id": str(track_id or ""),
        "albumId": str(album_id or ""),
        "title": str(_value(track, "title", default="Без названия") or "Без названия"),
        "artist": _artists(track),
        "artistIds": [str(_value(item, "id", default="") or "") for item in _artist_objects(track) if _value(item, "id", default="")],
        "album": str(_value((_value(track, "albums", default=[]) or [{}])[0], "title", default="") or ""),
        "cover": _cover_uri(track),
        "feedback": feedback,
        "kind": "track",
    }


def _like_data(like: Any) -> Any:
    # yandex-music returns AlbumLike(album=Album, timestamp=...), while
    # lightweight adapters and older cache fixtures may expose data instead.
    return _value(like, "album", "data", default=like)


def _album_item(album: Any) -> dict[str, Any]:
    return {
        "id": str(_value(album, "id", default="") or ""),
        "title": str(_value(album, "title", default="Без названия") or "Без названия"),
        "artist": _artists(album),
        "artistIds": [str(_value(item, "id", default="") or "") for item in _artist_objects(album) if _value(item, "id", default="")],
        "cover": _cover_uri(album),
        "year": _value(album, "year", default=None),
            "releaseDate": str(_value(album, "release_date", "releaseDate", "date", default="") or ""),
        "trackCount": max(0, int(_value(album, "track_count", "trackCount", default=0) or 0)),
        "kind": "album",
    }


def load_album_cover_url(x_token: str, album_id: str) -> str:
    """Return artwork attached to the exact Yandex album ID, never track search results."""
    if not str(album_id or "").isdigit():
        raise MusicLibraryError("Некорректный идентификатор альбома.")
    client = _client(x_token, timeout=15)
    try:
        response = client.albums_with_tracks(int(album_id))
        if response is None:
            raise MusicLibraryError("Альбом не найден или недоступен.")
        album = _value(response, "album", default=response)
        uri = _cover_uri(album)
        if not uri:
            raise MusicLibraryError("У этого альбома пока нет обложки в каталоге Яндекс Музыки.")
        return uri
    except MusicLibraryError:
        raise
    except Exception as error:
        logger.info("Loading canonical Yandex album artwork failed: %s", type(error).__name__)
        raise MusicLibraryError("Не удалось получить обложку альбома из каталога Яндекс Музыки.") from error


def _load_liked_albums(client: Any) -> list[dict[str, Any]]:
    method = getattr(client, "users_likes_albums", None)
    if not callable(method):
        return []
    try:
        values = method() or []
    except Exception as error:
        logger.info("Yandex liked albums request failed: %s", type(error).__name__)
        return []
    result = []
    seen = set()
    for like in values:
        album = _like_data(like)
        item = _album_item(album)
        if item["id"] and item["id"] not in seen:
            seen.add(item["id"])
            result.append(item)
    return result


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
        "revision": int(_value(playlist, "revision", default=1) or 1),
        "kind": "playlist",
    }


def _track_list(value: Any) -> list[Any]:
    tracks = _value(value, "tracks", default=value)
    return list(tracks or [])


def _client(x_token: str, timeout: int = 12):
    try:
        from yandex_music import Client
    except ImportError as error:
        raise MusicLibraryError("Музыкальный модуль не установлен. Обнови Alice Control.") from error
    token = _music_oauth_token(x_token)
    try:
        client = Client(token, report_unknown_fields=False)
        # Yandex's Python client otherwise allows a slow request to hold the
        # feedback queue indefinitely. Keep the network wait bounded.
        client.request.set_timeout(max(3, min(30, int(timeout))))
        return client.init()
    except Exception as error:
        logger.info("Yandex Music client initialization failed: %s", type(error).__name__)
        if type(error).__name__ in {"UnauthorizedError", "InvalidTokenError", "TokenExpiredError"}:
            raise MusicAuthError("Яндекс Музыка отклонила токен авторизации.") from error
        raise MusicLibraryError("Не удалось проверить сессию Яндекс Музыки. Проверь интернет и попробуй позже.") from error


def validate_x_token(x_token: str) -> bool:
    """Exchange and initialize the authenticated Music client to verify a saved Yandex session."""
    if not isinstance(x_token, str) or not x_token.strip():
        raise MusicLibraryError("Токен Яндекс ID отсутствует.")
    _client(x_token.strip())
    return True


def _library_cache_path(x_token: str) -> Path:
    key = hashlib.sha256(x_token.encode("utf-8")).hexdigest()
    return _LIBRARY_CACHE_DIR / f"{key}.json"


def _read_library_cache(x_token: str) -> dict[str, Any] | None:
    try:
        value = json.loads(_library_cache_path(x_token).read_text(encoding="utf-8"))
        if isinstance(value, dict) and value.get("ok") is True:
            value["cached"] = True
            return value
    except (OSError, ValueError, TypeError):
        return None
    return None


def _write_library_cache(x_token: str, result: dict[str, Any]) -> None:
    try:
        path = _library_cache_path(x_token)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {**result, "cached": False, "syncedAt": int(time.time())}
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        temporary.replace(path)
    except OSError:
        logger.debug("Не удалось сохранить кэш музыкальной библиотеки", exc_info=True)


def _invalidate_library_cache(x_token: str) -> None:
    try:
        _library_cache_path(x_token).unlink(missing_ok=True)
    except OSError:
        logger.debug("Не удалось сбросить кэш музыкальной библиотеки", exc_info=True)


def _fill_artist_covers(client: Any, artists: list[dict[str, Any]]) -> None:
    missing = [item["id"] for item in artists if item.get("id") and not item.get("cover")]
    fetch_artists = getattr(client, "artists", None)
    if not missing or not callable(fetch_artists):
        return
    by_id = {item["id"]: item for item in artists}
    # Artist details are fetched in batches, never one request per liked track.
    for offset in range(0, len(missing), 100):
        batch = missing[offset:offset + 100]
        batch_ids = [int(value) if str(value).isdigit() else value for value in batch]
        try:
            details = fetch_artists(batch_ids) or []
            for detail in details:
                artist_id = str(_value(detail, "id", default="") or "")
                photos = _artist_photo_uris(detail)
                if artist_id in by_id and photos:
                    by_id[artist_id]["cover"] = photos[0]
                    by_id[artist_id]["photos"] = photos
        except Exception as error:
            logger.debug("Artist cover batch failed: %s", type(error).__name__)


def _artist_album_items(value: Any, artist_name: str) -> list[dict[str, Any]]:
    """Normalize ArtistAlbums pages and older list-shaped responses."""
    albums = _value(value, "albums", default=value) or []
    if isinstance(albums, dict):
        albums = _value(albums, "albums", default=[]) or []
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for album in albums if isinstance(albums, (list, tuple)) else []:
        album_id = str(_value(album, "id", default="") or "")
        title = str(_value(album, "title", default="") or "").strip()
        if not album_id or not title or album_id in seen:
            continue
        seen.add(album_id)
        try:
            track_count = max(0, int(_value(album, "track_count", "trackCount", default=0) or 0))
        except (TypeError, ValueError):
            track_count = 0
        result.append({
            "id": album_id,
            "title": title,
            "artist": _artists(album) or artist_name,
            "cover": _cover_uri(album),
            "year": _value(album, "year", default=None),
            "releaseDate": str(_value(album, "release_date", "releaseDate", "date", default="") or ""),
            "genre": str(_value(album, "genre", default="") or ""),
            "trackCount": track_count,
            "type": str(_value(album, "type", "album_type", default="") or ""),
            "kind": "album",
        })
    return result


def _artist_profile_track_items(value: Any, client: Any = None) -> list[dict[str, Any]]:
    """Normalize TrackShort pages, nested volumes, and ID-only responses."""
    tracks = _value(value, "tracks", default=value) or []
    if isinstance(tracks, dict):
        tracks = _value(tracks, "tracks", default=[]) or []
    flattened: list[Any] = []
    for entry in tracks if isinstance(tracks, (list, tuple)) else []:
        values = entry if isinstance(entry, (list, tuple)) else [entry]
        for candidate in values:
            nested = _value(candidate, "track", default=candidate)
            flattened.append(nested if nested is not None else candidate)
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    unresolved_ids: list[str] = []
    for track in flattened:
        if isinstance(track, (str, int)):
            track_id = str(track).strip()
            if track_id and track_id not in seen:
                unresolved_ids.append(track_id)
                seen.add(track_id)
            continue
        hydrated = _hydrate_track(client, track) if client is not None else track
        item = _track_item(hydrated)
        key = item["id"]
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(item)
    if unresolved_ids and client is not None:
        for offset in range(0, len(unresolved_ids), 50):
            batch = unresolved_ids[offset:offset + 50]
            try:
                fetched = client.tracks(batch) or []
                result_ids = {entry["id"] for entry in result}
                for track in fetched:
                    item = _track_item(_hydrate_track(client, track))
                    if item["id"] and item["id"] not in result_ids:
                        result.append(item)
                        result_ids.add(item["id"])
                        seen.add(item["id"])
            except Exception as error:
                logger.debug("Artist track ID hydration failed: %s", type(error).__name__)
    return result


def _artist_pager_total(response: Any) -> int:
    pager = _value(response, "pager", default=None)
    try:
        return max(0, int(_value(pager, "total", default=0) or 0))
    except (TypeError, ValueError):
        return 0


def _artist_release_sort_key(entry: dict[str, Any]) -> tuple[str, str, str]:
    date = str(entry.get("releaseDate") or "").strip()
    year = str(entry.get("year") or "").strip()
    return (date or year, year, str(entry.get("id") or ""))



def _artist_search_results(client: Any, query: str, kind: str, artist_id: str, artist_name: str, limit_pages: int = 10) -> list[Any]:
    """Fallback to public catalogue search when artist-specific endpoints return empty pages."""
    search = getattr(client, "search", None)
    if not callable(search) or not query:
        return []
    wanted_name = _normalize_track_text(artist_name)
    collected: list[Any] = []
    seen: set[str] = set()
    previous_page_ids: tuple[str, ...] | None = None
    for page in range(limit_pages):
        try:
            response = search(query, type_=kind, page=page)
        except TypeError:
            try:
                response = search(query, type_=kind)
            except Exception as error:
                logger.info("Artist %s catalogue search failed: %s", kind, type(error).__name__)
                break
        except Exception as error:
            logger.info("Artist %s catalogue search failed: %s", kind, type(error).__name__)
            break
        section = _value(response, kind + "s", default=None)
        results = _value(section, "results", default=[]) or []
        if not results:
            break
        page_ids = tuple(str(_value(candidate, "id", default="") or "") for candidate in results)
        if page_ids == previous_page_ids:
            break
        previous_page_ids = page_ids
        for candidate in results:
            credits = _artist_objects(candidate)
            ids = {str(_value(entry, "id", default="") or "") for entry in credits}
            names = {_normalize_track_text(_value(entry, "name", default="")) for entry in credits}
            if str(artist_id) not in ids and wanted_name not in names:
                continue
            key = str(_value(candidate, "id", default="") or "")
            if not key or key in seen:
                continue
            seen.add(key)
            collected.append(candidate)
        # A page without matching credits must not terminate pagination:
        # relevant results can appear on a later page of a broad catalogue search.
        if len(results) < 20:
            break
    return collected


def get_artist_profile(x_token: str, artist_id: str = "", artist_name: str = "") -> dict[str, Any]:
    """Build a complete artist page from paginated Yandex artist and release endpoints."""
    client = _client(x_token, timeout=18)
    artist = None
    if artist_id:
        try:
            values = client.artists([int(artist_id) if str(artist_id).isdigit() else artist_id]) or []
            artist = values[0] if values else None
        except Exception as error:
            logger.info("Artist lookup by id failed: %s", type(error).__name__)
    if artist is None and artist_name:
        try:
            result = client.search(str(artist_name), type_="artist")
            candidates = _value(_value(result, "artists", default=None), "results", default=[]) or []
            wanted = _normalize_track_text(artist_name)
            artist = next((candidate for candidate in candidates
                           if _normalize_track_text(_value(candidate, "name", default="")) == wanted), None)
        except Exception as error:
            logger.info("Artist lookup by name failed: %s", type(error).__name__)
    if artist is None:
        return {"ok": False, "error": "Исполнитель не найден в каталоге Яндекс Музыки."}

    item = _artist_item(artist)
    raw_counts = _value(artist, "counts", default=None)

    # Brief artist metadata is a separate catalogue endpoint. It often carries
    # portrait/background fields that are absent from the lightweight Artist
    # object returned by the batch artists endpoint.
    photo_sources: list[Any] = [artist]
    for method_name in ("artists_brief_info",):
        method = getattr(client, method_name, None)
        if not callable(method):
            continue
        try:
            details = method(item["id"])
            if details is None:
                continue
            # The nested artist object owns the primary portrait. Keep it ahead
            # of the supplementary gallery and background image in display order.
            for field in ("artist", "brief_info", "briefInfo", "artist_info", "artistInfo"):
                nested = _value(details, field, default=None)
                if nested is not None:
                    photo_sources.append(nested)
            # BriefInfo carries additional artist portraits in `all_covers`.
            # Its background image is retained as a final atmosphere source.
            for field in ("all_covers", "allCovers", "background_image_url", "backgroundImageUrl"):
                value = _value(details, field, default=None)
                if value is not None:
                    photo_sources.append(value)
            if raw_counts is None:
                raw_counts = _value(details, "counts", default=None)
                if raw_counts is None:
                    raw_counts = _value(_value(details, "artist", default=None), "counts", default=None)
        except Exception as error:
            logger.debug("Artist metadata %s failed: %s", method_name, type(error).__name__)
    photos: list[str] = []
    for source in photo_sources:
        for photo in _artist_photo_uris(source):
            if photo not in photos:
                photos.append(photo)
    if photos:
        item["photos"] = photos[:12]
        item["cover"] = photos[0]

    def safe_count(*names: str) -> int:
        try:
            return max(0, int(_value(raw_counts, *names, default=0) or 0))
        except (TypeError, ValueError):
            return 0

    description = str(_value(artist, "description", "bio", default="") or "").strip()
    genres = [str(value).strip() for value in (_value(artist, "genres", default=[]) or []) if str(value).strip()]
    section_errors: list[str] = []

    # Newer yandex-music models expose artist information through dedicated endpoints.
    for method_name in ("artists_about", "artists_info"):
        if description and genres:
            break
        method = getattr(client, method_name, None)
        if not callable(method):
            continue
        try:
            details = method(item["id"])
            nested_artist = _value(details, "artist", default=None)
            source = nested_artist or details
            description = description or str(_value(source, "description", "bio", "text", "full_description", default="") or "").strip()
            details_genres = _value(source, "genres", default=[]) or []
            if not genres:
                genres = [str(value).strip() for value in details_genres if str(value).strip()]
            if not description:
                about = _value(details, "about", default=None)
                description = str(_value(about, "text", "description", default=about or "") or "").strip()
        except Exception as error:
            section_errors.append(method_name)
            logger.debug("Artist details %s failed: %s", method_name, type(error).__name__)

    item.update({
        "description": description,
        "genres": genres,
        "counts": {
            "tracks": safe_count("tracks"),
            "directAlbums": safe_count("direct_albums", "directAlbums"),
            "alsoAlbums": safe_count("also_albums", "alsoAlbums"),
        },
    })
    artist_key = item["id"]
    if not artist_key:
        return {"ok": True, "artist": item, "albums": [], "alsoAlbums": [], "topTracks": [],
                "allTracks": [], "alsoTracks": [], "freshRelease": None,
                "sectionErrors": ["artist_id_missing"]}

    def collect_album_pages(method_name: str) -> tuple[list[dict[str, Any]], bool]:
        method = getattr(client, method_name, None)
        if not callable(method):
            return [], False
        collected: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        page_size = 20
        endpoint_ok = False
        endpoint_failed = False
        for page in range(40):
            try:
                response = method(artist_key, page=page, page_size=page_size)
            except TypeError:
                try:
                    response = method(artist_key, page, page_size)
                except Exception as error:
                    endpoint_failed = True
                    if page == 0:
                        section_errors.append(method_name)
                    logger.debug("Artist release page failed: %s", type(error).__name__)
                    break
            except Exception as error:
                endpoint_failed = True
                if page == 0:
                    section_errors.append(method_name)
                logger.debug("Artist release page failed: %s", type(error).__name__)
                break
            if response is None:
                break
            endpoint_ok = True
            page_items = _artist_album_items(response, item["name"])
            fresh = [entry for entry in page_items if entry["id"] not in seen_ids]
            if not fresh:
                break
            collected.extend(fresh)
            seen_ids.update(entry["id"] for entry in fresh)
            total = _artist_pager_total(response)
            if total and len(collected) >= total:
                break
            # Without pager metadata, keep requesting pages until the API
            # returns an empty/repeated page. Some client fixtures and older
            # server responses omit pager even when more pages exist.
        return collected, endpoint_ok and not endpoint_failed

    direct_albums, direct_available = collect_album_pages("artists_direct_albums")
    discography_albums, discography_available = collect_album_pages("artists_discography_albums")
    # The safe-direct endpoint is an additional catalogue source on accounts
    # where regular artist album pages are empty or unavailable.
    if not direct_albums and not discography_albums:
        safe_method = getattr(client, "artists_safe_direct_albums", None)
        if callable(safe_method):
            try:
                safe_response = safe_method(artist_key, limit=100)
                safe_albums = _artist_album_items(safe_response, item["name"])
                if safe_albums:
                    direct_albums = safe_albums
                    direct_available = True
            except Exception as error:
                section_errors.append("artists_safe_direct_albums")
                logger.debug("Safe artist albums failed: %s", type(error).__name__)
    # Discography is the canonical complete index; merge direct albums to cover
    # older API versions where one of the endpoints is more complete.
    album_by_id: dict[str, dict[str, Any]] = {}
    for release in direct_albums + discography_albums:
        album_by_id[release["id"]] = {**album_by_id.get(release["id"], {}), **release}
    albums = sorted(album_by_id.values(), key=_artist_release_sort_key, reverse=True)
    also_albums, also_available = collect_album_pages("artists_also_albums")
    # Artist-specific album endpoints can return empty pages for public profiles.
    # Search is a secondary public-catalogue source and every hit is credit-checked.
    if not albums:
        searched_albums = _artist_search_results(client, item["name"], "album", artist_key, item["name"])
        albums = _artist_album_items(searched_albums, item["name"])
    if not also_albums:
        also_albums = []
    also_albums.sort(key=_artist_release_sort_key, reverse=True)

    # Artist tracks is the paginated source of truth for the complete primary catalog.
    all_tracks: list[dict[str, Any]] = []
    seen_track_ids: set[str] = set()
    tracks_method = getattr(client, "artists_tracks", None)
    tracks_available = callable(tracks_method)
    tracks_endpoint_ok = False
    if tracks_available:
        page_size = 20  # Yandex API currently serves 20 tracks per page.
        for page in range(250):
            try:
                response = tracks_method(artist_key, page=page, page_size=page_size)
                if response is None:
                    break
                tracks_endpoint_ok = True
            except Exception as error:
                if page == 0:
                    section_errors.append("artists_tracks")
                logger.info("Artist tracks page %s failed: %s", page, type(error).__name__)
                break
            page_items = _artist_profile_track_items(response, client)
            fresh = [entry for entry in page_items if entry["id"] not in seen_track_ids]
            if not fresh:
                break
            all_tracks.extend(fresh)
            seen_track_ids.update(entry["id"] for entry in fresh)
            total = _artist_pager_total(response)
            if total and len(all_tracks) >= total:
                break
            if not total and len(page_items) < page_size:
                break

    # Reconcile the artist track pages with the independent track-ID index.
    # The /tracks endpoint can return a valid but truncated first page, so using
    # track IDs only when it is completely empty silently loses the rest of the
    # artist's catalogue. Always merge both sources, preserving /tracks order.
    ids_method = getattr(client, "artists_track_ids", None)
    track_ids_endpoint_ok = False
    if callable(ids_method):
        seen_id_pages: set[tuple[str, ...]] = set()
        for page in range(250):
            try:
                ids = ids_method(artist_key, page=page, page_size=20) or []
                track_ids_endpoint_ok = True
            except Exception as error:
                if page == 0:
                    section_errors.append("artists_track_ids")
                logger.info("Artist track ID page %s failed: %s", page, type(error).__name__)
                break
            if not ids:
                break
            page_signature = tuple(str(value) for value in ids)
            if page_signature in seen_id_pages:
                break
            seen_id_pages.add(page_signature)
            page_items = _artist_profile_track_items(ids, client)
            fresh = [entry for entry in page_items if entry["id"] not in seen_track_ids]
            if fresh:
                all_tracks.extend(fresh)
                seen_track_ids.update(entry["id"] for entry in fresh)
            # Do not stop on a short page: Yandex may return a partial page
            # while its index is still paginating. The empty/repeated page is
            # the reliable end marker, and the hard cap protects bad responses.

    def tracks_from_release(release: dict[str, Any], seen: set[str]) -> list[dict[str, Any]]:
        try:
            response = client.albums_with_tracks(int(release["id"]))
            album_model = _value(response, "album", default=response)
            volumes = _value(album_model, "volumes", default=[]) or []
            result: list[dict[str, Any]] = []
            for volume in volumes:
                for candidate in volume if isinstance(volume, (list, tuple)) else [volume]:
                    normalized = _track_item(_hydrate_track(client, candidate))
                    track_id = normalized["id"]
                    credited_ids = set(normalized.get("artistIds") or [])
                    credited_names = _normalize_track_text(normalized.get("artist") or "")
                    expected_name = _normalize_track_text(item["name"])
                    if item["id"] not in credited_ids and expected_name not in credited_names:
                        continue
                    if not track_id or track_id in seen:
                        continue
                    seen.add(track_id)
                    normalized.update({
                        "releaseId": str(release["id"]),
                        "releaseTitle": str(release.get("title") or ""),
                        "releaseType": str(release.get("type") or ""),
                    })
                    result.append(normalized)
            return result
        except Exception as error:
            logger.debug("Release %s tracks failed: %s", release.get("id"), type(error).__name__)
            return []

    # Search fallback keeps the public artist catalogue independent from account likes.
    if not all_tracks:
        searched_tracks = _artist_search_results(client, item["name"], "track", artist_key, item["name"], limit_pages=25)
        all_tracks = _artist_profile_track_items(searched_tracks, client)
        all_tracks = [entry for entry in all_tracks
                      if artist_key in set(entry.get("artistIds") or []) or
                      _normalize_track_text(item["name"]) in _normalize_track_text(entry.get("artist") or "")]
        seen_track_ids.update(entry["id"] for entry in all_tracks)

    # Reconcile the artist-track endpoint with every release track listing.
    # The paginated artist endpoint is useful for ranking/top tracks, but it can
    # omit tracks on long discographies or return only a partial catalogue.
    # Album volumes are therefore merged unconditionally, with IDs deduplicated.
    for release in albums:
        if len(all_tracks) >= 10000:
            break
        all_tracks.extend(tracks_from_release(release, seen_track_ids))

    also_tracks: list[dict[str, Any]] = []
    seen_also_ids: set[str] = set()
    for release in also_albums:
        also_tracks.extend(tracks_from_release(release, seen_also_ids))

    # Match against the complete owned-playlist contents, not only embedded
    # TrackShort objects. Playlist APIs frequently return ID-only entries or a
    # truncated first page; hydrate IDs in batches and use the playlist model's
    # own paginated fetch method when available.
    playlists_with_artist: list[dict[str, Any]] = []
    playlist_scan_errors = False
    try:
        playlists = _load_user_playlists(client)
        target_name = _normalize_track_text(item["name"])
        for playlist in playlists:
            try:
                raw_playlist = client.users_playlists(
                    int(playlist["id"]), user_id=int(playlist["ownerId"])
                )
                raw_entries: list[Any] = []
                fetch_tracks = getattr(raw_playlist, "fetch_tracks", None)
                if callable(fetch_tracks):
                    seen_pages: set[tuple[str, ...]] = set()
                    for page in range(100):
                        try:
                            page_value = fetch_tracks(page=page, page_size=100)
                        except TypeError:
                            page_value = fetch_tracks(page)
                        page_entries = _track_list(page_value)
                        if not page_entries:
                            break
                        page_ids = tuple(
                            str(_value(_value(entry, "track", default=entry), "id", default="") or
                                _value(entry, "id", default=""))
                            for entry in page_entries
                        )
                        if page_ids in seen_pages:
                            break
                        seen_pages.add(page_ids)
                        raw_entries.extend(page_entries)
                        # Some API adapters return short pages before the end.
                        # Continue until an empty or repeated page instead of
                        # assuming that a short page means pagination is complete.
                else:
                    raw_entries = _track_list(_value(raw_playlist, "tracks", default=[]))

                hydrated_tracks: list[Any] = []
                unresolved_ids: list[str] = []
                for entry in raw_entries:
                    track = _value(entry, "track", default=None)
                    if track is not None and not isinstance(track, (str, int)):
                        hydrated_tracks.append(track)
                        continue
                    raw_id = _value(entry, "id", "track_id", "trackId", default=track or "")
                    match = re.fullmatch(r"(\d+)(?::\d+)?", str(raw_id or "").strip())
                    if match:
                        unresolved_ids.append(match.group(1))
                if unresolved_ids:
                    unique_ids = list(dict.fromkeys(unresolved_ids))
                    for offset in range(0, len(unique_ids), 100):
                        hydrated_tracks.extend(client.tracks(unique_ids[offset:offset + 100]) or [])

                matched: list[dict[str, Any]] = []
                matched_ids: set[str] = set()
                for track in hydrated_tracks:
                    normalized = _track_item(_hydrate_track(client, track))
                    credited_ids = set(normalized.get("artistIds") or [])
                    credited_names = {
                        _normalize_track_text(name)
                        for name in _artist_credit_names(normalized.get("artist") or "")
                    }
                    if artist_key not in credited_ids and target_name not in credited_names:
                        continue
                    track_id = normalized.get("id")
                    if track_id and track_id not in matched_ids:
                        matched_ids.add(track_id)
                        matched.append(normalized)
                if matched:
                    playlists_with_artist.append({
                        **playlist, "matchedTracks": matched[:50],
                        "artistTrackCount": len(matched),
                    })
            except Exception as error:
                playlist_scan_errors = True
                logger.debug("Artist playlist scan failed for %s: %s",
                             playlist.get("title", playlist.get("id", "")), type(error).__name__)
    except Exception as error:
        playlist_scan_errors = True
        logger.info("Artist playlist list failed: %s", type(error).__name__)
    if playlist_scan_errors:
        section_errors.append("user_playlists")

    # The artist endpoint returns its own ordered list; preserve that order for Top 10.
    # The full discography below is independently reconciled against every release.
    top_tracks = all_tracks[:10]
    fresh_candidates = albums + also_albums
    fresh_release = max(fresh_candidates, key=_artist_release_sort_key) if fresh_candidates else None
    item["counts"]["tracks"] = max(item["counts"]["tracks"], len(all_tracks) + len(also_tracks))
    item["counts"]["directAlbums"] = max(item["counts"]["directAlbums"], len(albums))
    item["counts"]["alsoAlbums"] = max(item["counts"]["alsoAlbums"], len(also_albums))

    return {
        "ok": True,
        "artist": item,
        "albums": albums,
        "alsoAlbums": also_albums,
        "topTracks": top_tracks,
        "allTracks": all_tracks,
        "alsoTracks": also_tracks,
        "playlistsWithArtist": playlists_with_artist,
        "freshRelease": fresh_release,
        "sectionErrors": section_errors,
        "catalogComplete": bool((tracks_endpoint_ok or track_ids_endpoint_ok) and (direct_available or discography_available) and also_available),
    }

def _load_user_playlists(client: Any) -> list[dict[str, Any]]:
    """Return the authenticated user's own playlists in a compact UI-safe shape."""
    method = getattr(client, "users_playlists_list", None)
    if not callable(method):
        return []
    try:
        playlists = method() or []
    except Exception as error:
        logger.info("Yandex user playlists request failed: %s", type(error).__name__)
        raise MusicLibraryError("Не удалось загрузить твои плейлисты Яндекс Музыки.") from error
    result = []
    for playlist in playlists:
        item = _playlist_item(playlist)
        if item.get("id") and item.get("ownerId"):
            result.append(item)
    return result


def load_playlist_tracks(x_token: str, playlist_id: str, owner_id: str) -> dict[str, Any]:
    """Fetch and normalize the actual tracks belonging to one owned playlist."""
    if not str(playlist_id or "").isdigit() or not str(owner_id or "").isdigit():
        raise MusicLibraryError("Некорректный идентификатор плейлиста.")
    client = _client(x_token, timeout=18)
    account = _value(getattr(client, "me", None), "account", default=None)
    current_uid = str(_value(account, "uid", "user_id", default="") or "")
    if current_uid and current_uid != str(owner_id):
        raise MusicLibraryError("Плейлист принадлежит другому аккаунту.")
    try:
        playlist = client.users_playlists(int(playlist_id), user_id=int(owner_id))
        if playlist is None:
            raise MusicLibraryError("Плейлист не найден или недоступен.")
        shorts = _track_list(_value(playlist, "tracks", default=[]))
        hydrated = []
        unresolved = []
        for short in shorts:
            track = _value(short, "track", default=None)
            if track is not None and not isinstance(track, (str, int)):
                hydrated.append(track)
            else:
                track_id = str(_value(short, "id", "track_id", default=track or "") or "")
                if track_id.isdigit():
                    unresolved.append(track_id)
        if unresolved:
            for offset in range(0, len(unresolved), 100):
                hydrated.extend(client.tracks(unresolved[offset:offset + 100]) or [])
        items = []
        seen = set()
        for track in hydrated:
            item = _track_item(_hydrate_track(client, track))
            if item["id"] and item["id"] not in seen:
                seen.add(item["id"])
                items.append(item)
        return {"ok": True, "playlist": _playlist_item(playlist), "tracks": items}
    except MusicLibraryError:
        raise
    except Exception as error:
        logger.info("Loading Yandex playlist tracks failed: %s", type(error).__name__)
        raise MusicLibraryError("Не удалось загрузить треки этого плейлиста.") from error



def load_album_tracks(x_token: str, album_id: str) -> dict[str, Any]:
    """Fetch an album's own track listing without starting playback."""
    if not str(album_id or "").isdigit():
        raise MusicLibraryError("Некорректный идентификатор альбома.")
    client = _client(x_token, timeout=18)
    try:
        response = client.albums_with_tracks(int(album_id))
        if response is None:
            raise MusicLibraryError("Альбом не найден или недоступен.")
        album = _value(response, "album", default=response)
        volumes = _value(response, "volumes", default=[]) or []
        raw_tracks: list[Any] = []
        for volume in volumes if isinstance(volumes, (list, tuple)) else []:
            raw_tracks.extend(volume if isinstance(volume, (list, tuple)) else [])
        if not raw_tracks:
            raw_tracks = _track_list(_value(album, "tracks", default=[]))
        tracks: list[dict[str, Any]] = []
        seen: set[str] = set()
        for raw in raw_tracks:
            track = _value(raw, "track", default=raw)
            if isinstance(track, (str, int)):
                try:
                    fetched = client.tracks([str(track)])
                    track = fetched[0] if fetched else None
                except Exception:
                    track = None
            if track is None:
                continue
            item = _track_item(_hydrate_track(client, track))
            if item["id"] and item["id"] not in seen:
                seen.add(item["id"])
                tracks.append(item)
        return {"ok": True, "album": _album_item(album), "tracks": tracks}
    except MusicLibraryError:
        raise
    except Exception as error:
        logger.info("Loading Yandex album tracks failed: %s", type(error).__name__)
        raise MusicLibraryError("Не удалось загрузить треки этого альбома.") from error


def add_current_track_to_playlist(x_token: str, playlist_id: str, owner_id: str,
                                  raw_track_id: str, title: str, artist: str, album: str = "") -> dict[str, Any]:
    """Resolve the current station track against the Yandex catalog before inserting it."""
    if not str(title or "").strip():
        raise MusicLibraryError("Станция не передала название текущего трека.")
    client = _client(x_token, timeout=15)
    resolved_id = _resolve_track_id(client, str(raw_track_id or ""), title, artist, album)
    try:
        tracks = client.tracks([resolved_id])
        track = _hydrate_track(client, tracks[0]) if tracks else None
    except Exception as error:
        logger.info("Could not load current track metadata for playlist: %s", type(error).__name__)
        track = None
    album_id = str((_track_item(track).get("albumId") if track else "") or "")
    if not album_id:
        raise MusicLibraryError("Не удалось определить альбом текущего трека в каталоге Яндекс Музыки.")
    result = add_track_to_playlist(x_token, playlist_id, owner_id, resolved_id, album_id)
    result["trackId"] = resolved_id
    return result


def add_track_to_playlist(x_token: str, playlist_id: str, owner_id: str,
                          track_id: str, album_id: str) -> dict[str, Any]:
    """Insert a catalog track into one of the authenticated user's playlists."""
    if not all(str(value or "").strip() for value in (playlist_id, owner_id, track_id, album_id)):
        raise MusicLibraryError("Не хватает идентификаторов плейлиста или трека.")
    if not all(str(value).isdigit() for value in (playlist_id, owner_id, track_id, album_id)):
        raise MusicLibraryError("Некорректный идентификатор плейлиста или трека.")
    client = _client(x_token, timeout=15)
    account = _value(getattr(client, "me", None), "account", default=None)
    current_uid = str(_value(account, "uid", "user_id", default="") or "")
    if current_uid and current_uid != str(owner_id):
        raise MusicLibraryError("Этот плейлист принадлежит другому аккаунту. Обнови список плейлистов.")
    try:
        playlist = client.users_playlists(int(playlist_id), user_id=int(owner_id))
        if playlist is None:
            raise MusicLibraryError("Плейлист не найден или недоступен.")
        existing = _track_list(_value(playlist, "tracks", default=[]))
        if any(str(_value(_value(short, "track", default=short), "id", default="")) == str(track_id) for short in existing):
            return {"ok": True, "alreadyPresent": True, "playlistId": str(playlist_id)}
        updated = client.users_playlists_insert_track(
            int(playlist_id), int(track_id), int(album_id),
            at=len(existing), revision=int(_value(playlist, "revision", default=1) or 1),
            user_id=int(owner_id),
        )
        if updated is None or updated is False:
            raise MusicLibraryError("Яндекс Музыка не подтвердила добавление трека.")

        # The API response can be a generic success object and does not always
        # mean the playlist was changed. Read the playlist back and confirm the
        # exact catalogue track before reporting success to the UI.
        verified = False
        for attempt in range(3):
            refreshed = client.users_playlists(int(playlist_id), user_id=int(owner_id))
            refreshed_tracks = _track_list(_value(refreshed, "tracks", default=[])) if refreshed else []
            if any(
                str(_value(_value(short, "track", default=short), "id", "track_id", default="")) == str(track_id)
                for short in refreshed_tracks
            ):
                verified = True
                break
            if attempt < 2:
                time.sleep(0.35)
        if not verified:
            raise MusicLibraryError("Яндекс Музыка не подтвердила появление трека в плейлисте. Обнови плейлист и проверь его содержимое.")
        _invalidate_library_cache(x_token)
        return {"ok": True, "alreadyPresent": False, "playlistId": str(playlist_id)}
    except MusicLibraryError:
        raise
    except Exception as error:
        logger.info("Adding track to Yandex playlist failed: %s", type(error).__name__)
        raise MusicLibraryError("Не удалось добавить трек в плейлист Яндекс Музыки. Попробуй ещё раз.") from error


def load_library(x_token: str, force_refresh: bool = False) -> dict[str, Any]:
    """Return a local snapshot instantly; refresh from Yandex only on first load or explicit sync."""
    if not force_refresh:
        cached = _read_library_cache(x_token)
        # Old snapshots may contain an empty likedAlbums list created by the
        # previous AlbumLike parser. Refresh once unless this schema marker exists.
        if cached and cached.get("likedAlbumsSyncedAt"):
            return cached
    client = _client(x_token)
    try:
        liked = _track_list(client.users_likes_tracks())
        disliked = _track_list(client.users_dislikes_tracks())
        hydrated_liked = [_hydrate_track(client, track) for track in liked]
        liked_tracks = [_track_item(track, "like") for track in hydrated_liked]
        disliked_tracks = [_track_item(_hydrate_track(client, track), "dislike") for track in disliked]
        artist_map: dict[str, dict[str, Any]] = {}
        for track in hydrated_liked:
            for artist in _artist_objects(track):
                item = _artist_item(artist)
                key = item["id"] or item["name"].casefold()
                if not key:
                    continue
                current = artist_map.setdefault(key, {**item, "trackCount": 0})
                current["trackCount"] += 1
                if not current.get("cover") and item.get("cover"):
                    current["cover"] = item["cover"]
        artists = sorted(artist_map.values(), key=lambda item: item["name"].casefold())
        _fill_artist_covers(client, artists)
        liked_albums = _load_liked_albums(client)
        result = {
            "ok": True,
            "user": str(_value(_value(client.me, "account", default=None), "display_name", "first_name", default="Яндекс Музыка") or "Яндекс Музыка"),
            "likedTracks": liked_tracks, "dislikedTracks": disliked_tracks, "likedAlbums": liked_albums, "artists": artists,
            "playlists": _load_user_playlists(client),
            "counts": {"likedTracks": len(liked_tracks), "dislikedTracks": len(disliked_tracks), "likedAlbums": len(liked_albums), "artists": len(artists)},
            "cached": False, "syncedAt": int(time.time()), "likedAlbumsSyncedAt": int(time.time()),
        }
        _write_library_cache(x_token, result)
        return result
    except MusicLibraryError:
        raise
    except Exception as error:
        logger.info("Yandex Music library request failed: %s", type(error).__name__)
        raise MusicLibraryError("Не удалось загрузить библиотеку Яндекс Музыки. Попробуй обновить её позже.") from error


def _normalize_track_text(value: Any) -> str:
    text = str(value or "").casefold().replace("ё", "е")
    return " ".join(re.sub(r"[^\w]+", " ", text, flags=re.UNICODE).split())


def _artist_credit_names(value: Any) -> set[str]:
    """Normalize individual artist credits without substring false positives."""
    raw = str(value or "")
    parts = re.split(r"\s*(?:,|;|\||&|×|\bx\b|\bfeat(?:uring)?\.?\b|\bft\.?\b|\bwith\b)\s*", raw, flags=re.IGNORECASE)
    return {_normalize_track_text(part) for part in parts if _normalize_track_text(part)}


def _resolve_track_id(client: Any, raw_id: str, title: str, artist: str, album: str = "") -> str:
    """Resolve the exact catalog track instead of trusting firmware's generic player id."""
    wanted_title = _normalize_track_text(title)
    wanted_artist = _normalize_track_text(artist)
    wanted_album = _normalize_track_text(album)
    if not wanted_title:
        raise MusicLibraryError("Яндекс Станция не передала название трека. Отметку не меняли.")
    query = " ".join(part for part in (str(title).strip(), str(artist).strip()) if part)
    try:
        result = client.search(query, type_="track")
        tracks = _value(_value(result, "tracks", default=None), "results", default=[]) or []
        matches = []
        for track in tracks:
            found_title = _normalize_track_text(_value(track, "title", default=""))
            found_artist = _normalize_track_text(_artists(track))
            if found_title != wanted_title or (wanted_artist and found_artist != wanted_artist):
                continue
            albums = _value(track, "albums", default=[]) or []
            found_album = _normalize_track_text(_value(albums[0], "title", default="")) if albums else ""
            found_id = str(_value(track, "id", default="") or "").strip()
            if found_id:
                matches.append((found_id, found_album))
        if not matches:
            raise MusicLibraryError("Не удалось сопоставить трек с точной записью каталога Яндекс Музыки. Отметку не меняли.")
        raw_match = re.fullmatch(r"(\d+)(?::\d+)?", str(raw_id or "").strip())
        raw_track_id = raw_match.group(1) if raw_match else ""
        if raw_track_id:
            exact_id = next((
                track_id for track_id, found_album in matches
                if track_id == raw_track_id and (not wanted_album or found_album == wanted_album)
            ), None)
            if exact_id:
                return exact_id
        if wanted_album:
            album_matches = [track_id for track_id, found_album in matches if found_album == wanted_album]
            if len(album_matches) == 1:
                return album_matches[0]
            if len(album_matches) > 1:
                raise MusicLibraryError("В каталоге найдено несколько версий этого трека. Уточни альбом.")
        if len(matches) == 1 and (not wanted_album or not matches[0][1] or matches[0][1] == wanted_album):
            return matches[0][0]
        raise MusicLibraryError("Найдено несколько версий трека. Не стал ставить отметку не той записи.")
    except MusicLibraryError:
        raise
    except Exception as error:
        logger.info("Could not resolve current track in Yandex Music: %s", type(error).__name__)
        raise MusicLibraryError("Не удалось проверить трек в каталоге Яндекс Музыки. Отметку не меняли.") from error


def _feedback_track_ids(value: Any) -> set[str]:
    result = set()
    for track in _track_list(value):
        raw_id = str(_value(track, "id", "track_id", default="") or "").strip()
        match = re.fullmatch(r"(\d+)(?::\d+)?", raw_id)
        if match:
            result.add(match.group(1))
    return result


def _read_feedback_state(client: Any, user_id: Any) -> tuple[set[str], set[str]]:
    liked = client.users_likes_tracks(user_id=user_id, if_modified_since_revision=0)
    disliked = client.users_dislikes_tracks(user_id=user_id, if_modified_since_revision=0)
    return _feedback_track_ids(liked), _feedback_track_ids(disliked)



def prepare_library_playback(x_token: str, kind: str, item_id: str, title: str, artist: str = "") -> dict[str, Any]:
    """Resolve a saved item before asking the Station to play it by its exact catalog identity."""
    client = _client(x_token)
    if kind == "track":
        candidate = str(item_id or "").strip()
        match = re.fullmatch(r"(\d+)(?::(\d+))?", candidate)
        if not match:
            raise MusicLibraryError("У трека нет корректного идентификатора Яндекс Музыки.")
        track_id = match.group(1) + (":" + match.group(2) if match.group(2) else "")
        try:
            tracks = client.tracks([track_id])
            track = tracks[0] if tracks else None
        except Exception as error:
            logger.info("Could not resolve saved track: %s", type(error).__name__)
            track = None
        if not track:
            raise MusicLibraryError("Не удалось найти этот трек в каталоге Яндекс Музыки.")
        track = _hydrate_track(client, track)
        resolved_title = str(_value(track, "title", default=title) or title).strip()
        resolved_artist = _artists(track) or artist
        if not resolved_title or resolved_title == "Без названия":
            raise MusicLibraryError("Яндекс Музыка не передала название трека. Запуск отменён.")
        command = f"Включи песню {resolved_title}" + (f" исполнителя {resolved_artist}" if resolved_artist else "")
        return {"kind": "track", "command": command, "title": resolved_title, "artist": resolved_artist, "trackId": str(_value(track, "id", default=match.group(1)) or match.group(1))}
    if kind == "album":
        album_id = str(item_id or "").strip()
        if not album_id.isdigit():
            raise MusicLibraryError("У альбома нет корректного идентификатора.")
        try:
            album = client.albums_with_tracks(int(album_id))
        except Exception as error:
            logger.info("Could not resolve saved album: %s", type(error).__name__)
            album = None
        volumes = _value(album, "volumes", default=[]) or []
        tracks = [track for volume in volumes for track in (volume or []) if not isinstance(track, str)]
        if not album or not tracks:
            raise MusicLibraryError("Не удалось получить треклист альбома. Запуск отменён.")
        resolved_title = str(_value(album, "title", default=title) or title).strip()
        resolved_artist = _artists(album) or artist
        if not resolved_title:
            raise MusicLibraryError("У альбома нет названия. Запуск отменён.")
        return {"kind": "album", "command": f"Включи альбом {resolved_title} {resolved_artist}".strip(),
                "title": resolved_title, "artist": resolved_artist,
                "trackTitles": [str(_value(track, "title", default="") or "").strip() for track in tracks],
                "trackIds": [str(_value(track, "id", default="") or "") for track in tracks]}
    raise MusicLibraryError("Этот тип элемента нельзя воспроизвести.")

def set_track_feedback(
    x_token: str, track_id: str, title: str, artist: str, album: str, feedback: str, enabled: bool
) -> dict[str, Any]:
    if feedback not in {"like", "dislike"}:
        raise MusicLibraryError("Неизвестный тип отметки.")
    client = _client(x_token, timeout=10)
    account = _value(getattr(client, "me", None), "account", default=None)
    user_id = _value(account, "uid", default=getattr(client, "account_uid", None))
    if user_id is None:
        raise MusicAuthError("Не удалось определить аккаунт Яндекс Музыки. Подключи аккаунт заново.")
    resolved_id = _resolve_track_id(client, track_id, title, artist, album)
    try:
        if feedback == "like":
            success = (
                client.users_likes_tracks_add(resolved_id, user_id=user_id)
                if enabled else client.users_likes_tracks_remove(resolved_id, user_id=user_id)
            )
        else:
            success = (
                client.users_dislikes_tracks_add(resolved_id, user_id=user_id)
                if enabled else client.users_dislikes_tracks_remove(resolved_id, user_id=user_id)
            )
        if success is not True:
            raise MusicLibraryError("Яндекс Музыка отклонила изменение отметки.")
        # A successful HTTP response is not enough: read the account library back
        # and verify that the server actually stored the requested state.
        expected = feedback if enabled else "none"
        confirmed = False
        for attempt in range(4):
            liked_ids, disliked_ids = _read_feedback_state(client, user_id)
            is_liked, is_disliked = resolved_id in liked_ids, resolved_id in disliked_ids
            if feedback == "like":
                confirmed = is_liked and not is_disliked if enabled else not is_liked
            else:
                confirmed = is_disliked and not is_liked if enabled else not is_disliked
            if confirmed:
                break
            if attempt < 3:
                time.sleep((0.15, 0.3, 0.6)[attempt])
        if not confirmed:
            logger.warning(
                "Yandex Music feedback read-back mismatch: track_id=%s action=%s enabled=%s",
                resolved_id, feedback, enabled,
            )
            raise MusicLibraryError("Яндекс приняла запрос, но изменение пока не появилось в библиотеке. Попробуй ещё раз.")
        _invalidate_library_cache(x_token)
        return {"ok": True, "trackId": resolved_id, "feedback": expected, "confirmed": True}
    except MusicLibraryError:
        raise
    except Exception as error:
        logger.info("Yandex Music feedback request failed: %s", type(error).__name__)
        raise MusicLibraryError("Не удалось подтвердить изменение в Яндекс Музыке. Библиотека не обновлена.") from error
