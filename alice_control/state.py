"""Pure helpers for interpreting the undocumented Glagol state payload."""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlparse


def _first(*values: Any) -> Any:
    return next((value for value in values if value is not None and value != ""), None)


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _seconds(value: Any, *, milliseconds: bool = False) -> int | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number < 0:
        return None
    if milliseconds or number > 100_000:
        number /= 1000
    return int(round(number))


def normalize_volume(value: Any) -> int | None:
    """Return a 0..100 percent value without expanding integer 1..10 values.

    Glagol state streams commonly expose a fractional decimal (0.0..1.0).
    Some firmware and wrappers expose a percentage instead. JSON integers are
    kept as percentage values, so 1 is 1% and 5 or 10 never get multiplied.
    """
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not 0 <= number <= 100:
        return None
    # JSON integers are read as percentages; protocol fractions are decimal floats.
    # In particular, 5 and 10 must stay 5% and 10% rather than becoming 50% or 100%.
    if isinstance(value, float) and number <= 1:
        number *= 100
    return max(0, min(100, int(round(number))))


def _cover_url(value: Any) -> str | None:
    if isinstance(value, dict):
        value = _first(value.get("url"), value.get("uri"), value.get("coverUri"))
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip().replace("%%", "400x400")
    value = value.replace("{w}", "600").replace("{h}", "600")
    if value.startswith("//"):
        value = "https:" + value
    elif value.startswith("http://"):
        value = "https://" + value[7:]
    elif not value.startswith("https://"):
        value = "https://" + value
    try:
        parsed = urlparse(value)
    except ValueError:
        return None
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not is_allowed_cover_host(host):
        return None
    return value


def extract_state(data: Any, device: dict[str, Any]) -> dict[str, Any] | None:
    """Normalize common Glagol state shapes; absent values remain unknown."""
    if not isinstance(data, dict):
        return None
    payload = _mapping(data.get("payload"))
    state = _mapping(_first(data.get("state"), payload.get("state"), payload.get("deviceState"), payload.get("device_state")))
    # Some firmware sends the status object directly inside `payload` instead
    # of wrapping it in `state`; keep the same metadata path in both formats.
    if not state and any(key in payload for key in ("playerState", "player_state", "volume", "playbackStatus")):
        state = payload
    if not state and any(key in data for key in ("playerState", "player_state", "volume", "playbackStatus")):
        state = data
    if not state:
        return None

    player = _mapping(_first(state.get("playerState"), state.get("player_state"), state.get("player"), payload.get("playerState")))
    track = _mapping(_first(player.get("extra"), player.get("track"), player.get("nowPlaying"), player.get("now_playing")))
    title = _first(player.get("title"), player.get("trackTitle"), player.get("track_title"), track.get("title"), track.get("name"))
    artist = _first(player.get("subtitle"), player.get("artist"), player.get("trackArtist"), track.get("artists"), track.get("artist"))
    if isinstance(artist, list):
        artist = ", ".join(str(item.get("name", item)) if isinstance(item, dict) else str(item) for item in artist)
    album = _first(player.get("album"), player.get("albumTitle"), track.get("album"))
    if isinstance(album, dict):
        album = _first(album.get("title"), album.get("name"))
    track_id = _first(player.get("id"), track.get("trackId"), track.get("track_id"), track.get("id"), track.get("requestID"))

    def find_cover(value: Any, depth: int = 0) -> str | None:
        """Find artwork across firmware variants, including arrays and nested image objects."""
        if depth > 8:
            return None
        if isinstance(value, str):
            # Some firmware sends a bare URL in an artwork/image field.
            return _cover_url(value)
        if isinstance(value, list):
            for nested in value[:32]:
                candidate = find_cover(nested, depth + 1)
                if candidate:
                    return candidate
            return None
        if not isinstance(value, dict):
            return None
        preferred = (
            "cover", "coverUri", "cover_uri", "coverURI", "coverUrl", "cover_url",
            "artwork", "image", "imageUrl", "image_url", "albumCover", "coverArt",
            "small", "medium", "large", "uri", "url",
        )
        for key in preferred:
            if key in value:
                candidate = _cover_url(value.get(key))
                if candidate:
                    return candidate
        for nested in value.values():
            if isinstance(nested, (dict, list)):
                candidate = find_cover(nested, depth + 1)
                if candidate:
                    return candidate
        return None

    cover = find_cover(player) or find_cover(track) or find_cover(state) or find_cover(payload)

    playing = _first(
        player.get("playing"), player.get("isPlaying"), player.get("is_playing"), player.get("isPlayingNow"),
        state.get("playing"), payload.get("playing"), data.get("playing"),
    )
    playback_state = _first(
        player.get("playbackState"), player.get("playback_state"), player.get("playerStatus"),
        player.get("status"), player.get("state"), player.get("playerState"), state.get("playbackStatus"),
        state.get("playback_state"), state.get("playerStatus"),
    )
    # Some Glagol firmware reports the transport state as a string in
    # playerState rather than a boolean `playing` field.
    if playback_state is None and isinstance(state.get("playerState"), str):
        playback_state = state.get("playerState")
    if playing is None and playback_state is not None:
        status = str(playback_state).lower()
        if status in {"playing", "play", "started", "started_playing", "playing_state"}:
            playing = True
        elif status in {"paused", "pause", "stopped", "idle", "none", "stopped_state", "paused_state"}:
            playing = False
    if isinstance(playing, str):
        normalized = playing.lower()
        playing = True if normalized in {"true", "1", "playing"} else False if normalized in {"false", "0", "paused", "stopped"} else None
    elif isinstance(playing, (int, float)) and not isinstance(playing, bool):
        playing = bool(playing)
    elif playing not in (True, False, None):
        playing = None
    if playing is None and playback_state is not None:
        normalized_status = str(playback_state).strip().lower()
        if normalized_status in {"playing", "play", "started", "started_playing"}:
            playing = True
        elif normalized_status in {"paused", "pause", "stopped", "idle", "none"}:
            playing = False

    raw_volume = _first(state.get("volume"), player.get("volume"), state.get("volumeLevel"), player.get("volumeLevel"), state.get("speakerVolume"), player.get("speakerVolume"))
    duration = _seconds(_first(player.get("durationSec"), player.get("duration_s"), player.get("trackDurationSec")))
    if duration is None:
        duration = _seconds(_first(player.get("durationMs"), player.get("duration_ms"), track.get("durationMs"), track.get("duration_ms")), milliseconds=True)
    if duration is None:
        duration = _seconds(_first(player.get("duration"), player.get("trackDuration"), track.get("duration")))
    position = _seconds(_first(
        player.get("positionSec"), player.get("position_s"), player.get("position"), player.get("positionSeconds"), player.get("progress"),
    ))
    if position is None:
        position = _seconds(_first(player.get("positionMs"), player.get("position_ms"), player.get("progressMs"), player.get("progress_ms")), milliseconds=True)
    if duration is not None and position is not None:
        position = min(position, duration)

    has_progress_bar = player.get("hasProgressBar")
    timer = _first(
        state.get("timer"), state.get("activeTimer"), state.get("timerState"), state.get("timerInfo"),
        data.get("timer"), data.get("activeTimer"),
    )
    timer_active = None
    timer_remaining = None
    if isinstance(timer, bool):
        timer_active = timer
    elif isinstance(timer, dict):
        active = _first(timer.get("active"), timer.get("running"), timer.get("isActive"), timer.get("is_active"))
        if isinstance(active, bool):
            timer_active = active
        timer_remaining = _seconds(_first(timer.get("remainingSeconds"), timer.get("remaining_seconds"), timer.get("remaining"), timer.get("seconds")))
        if timer_active is None and timer_remaining is not None:
            timer_active = timer_remaining > 0
    elif isinstance(timer, (int, float)) and not isinstance(timer, bool):
        timer_remaining = _seconds(timer)
        timer_active = timer_remaining is not None and timer_remaining > 0

    alice_state = _first(state.get("aliceState"), state.get("alice_state"), data.get("aliceState"))
    return {
        "device_key": device.get("device_id") or device.get("ip"),
        "device": device.get("model", "Яндекс Станция"),
        "ip": device.get("ip"),
        "playing": playing,
        "title": str(title) if title is not None else None,
        "track_id": str(track_id) if track_id is not None else None,
        "artist": str(artist) if artist is not None else None,
        "album": str(album) if album is not None else None,
        "cover": cover,
        "volume": normalize_volume(raw_volume),
        "position": position,
        "duration": duration,
        "has_progress_bar": has_progress_bar if isinstance(has_progress_bar, bool) else None,
        "seekable": duration is not None and position is not None and has_progress_bar is True,
        "alice_state": str(alice_state).upper() if alice_state is not None else None,
        "timer_active": timer_active,
        "timer_remaining": timer_remaining,
        "raw_status": str(playback_state).lower() if playback_state is not None else "",
        "updated": int(time.time()),
    }



def _music_norm(value: Any) -> str:
    value = str(value or "").casefold().replace("ё", "е")
    return " ".join("".join(ch if ch.isalnum() else " " for ch in value).split())


def _artist_names(value: Any) -> set[str]:
    import re
    # Glagol subtitles sometimes combine several artists with a bullet or middle dot.
    parts = re.split(
        r"\s+(?:feat(?:uring)?|ft)\.?\s+|[,;&+]|\s+x\s+|\s*[•·]\s+",
        str(value or ""),
        flags=re.IGNORECASE,
    )
    return {_music_norm(part) for part in parts if _music_norm(part)}


def _artist_match(wanted: str, candidate: str) -> bool:
    if not wanted or not candidate:
        return not wanted
    if wanted == candidate or wanted in candidate or candidate in wanted:
        return True
    wanted_tokens = set(wanted.split())
    candidate_tokens = set(candidate.split())
    return bool(wanted_tokens and candidate_tokens and len(wanted_tokens & candidate_tokens) / len(wanted_tokens) >= 0.75)


def _title_match(wanted: str, candidate: str) -> bool:
    if not wanted or not candidate:
        return False
    if wanted == candidate:
        return True
    return min(len(wanted), len(candidate)) >= 6 and (wanted in candidate or candidate in wanted)


def _version_markers(value: Any) -> set[str]:
    text = _music_norm(value)
    markers = set()
    groups = {
        "remix": ("remix", "rmx"),
        "live": ("live", "concert", "запись с концерта"),
        "acoustic": ("acoustic", "акустическая"),
        "sped": ("sped up", "speed up", "ускоренная"),
        "slowed": ("slowed", "slow version", "замедленная"),
        "instrumental": ("instrumental", "инструментал"),
        "karaoke": ("karaoke", "караоке"),
        "radio": ("radio edit", "radio version"),
        "extended": ("extended", "extended mix"),
        "remaster": ("remaster", "remastered", "ремастер"),
        "demo": ("demo", "демо"),
        "cover": ("cover version", "кавер"),
    }
    for marker, variants in groups.items():
        if any(_music_norm(variant) in text for variant in variants):
            markers.add(marker)
    return markers


def _duration_seconds(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number <= 0:
        return None
    return number / 1000 if number > 10000 else number


def _candidate_score(
    title: str, artist: str, album: str, duration: Any,
    candidate_title: str, candidate_artist: str, candidate_album: str,
    candidate_duration: Any,
) -> int | None:
    wanted_title = _music_norm(title)
    found_title = _music_norm(candidate_title)
    if not _title_match(wanted_title, found_title):
        return None
    wanted_artists = _artist_names(artist)
    found_artists = _artist_names(candidate_artist)
    if wanted_artists and not any(_artist_match(w, c) for w in wanted_artists for c in found_artists):
        return None

    wanted_versions = _version_markers(f"{title} {album}")
    found_versions = _version_markers(f"{candidate_title} {candidate_album}")
    if wanted_versions != found_versions:
        # A regular studio release must not be silently replaced by a remix/live edit.
        if wanted_versions or found_versions:
            return None

    score = 100 if wanted_title == found_title else 72
    if wanted_artists:
        score += 30
    wanted_album = _music_norm(album)
    found_album = _music_norm(candidate_album)
    if wanted_album and found_album:
        if wanted_album == found_album:
            score += 24
        elif _title_match(wanted_album, found_album):
            score += 10
        else:
            score -= 12

    wanted_seconds = _duration_seconds(duration)
    found_seconds = _duration_seconds(candidate_duration)
    if wanted_seconds and found_seconds:
        difference = abs(wanted_seconds - found_seconds)
        tolerance = max(8.0, wanted_seconds * 0.06)
        if difference > tolerance:
            return None
        score += 18 if difference <= 2 else 10 if difference <= 5 else 3
    return score


def extract_search_cover(data: Any, title: str, artist: str, album: str = "", duration: Any = None) -> str | None:
    """Select the best Yandex Music result using title, artist, release, version and duration."""
    if not isinstance(data, dict):
        return None
    result = _mapping(data.get("result"))
    tracks = _mapping(result.get("tracks"))
    candidates = tracks.get("results")
    if not isinstance(candidates, list):
        return None
    ranked: list[tuple[int, str]] = []
    for item in candidates[:100]:
        track = _mapping(item)
        artists = track.get("artists") if isinstance(track.get("artists"), list) else []
        candidate_artist = ", ".join(str(a.get("name", "")) for a in artists if isinstance(a, dict))
        albums = track.get("albums") if isinstance(track.get("albums"), list) else []
        for album_item in albums[:5]:
            if not isinstance(album_item, dict):
                continue
            candidate_album = str(album_item.get("title") or album_item.get("name") or "")
            score = _candidate_score(
                title, artist, album, duration,
                str(track.get("title") or ""), candidate_artist, candidate_album,
                track.get("durationMs") or track.get("duration_ms") or track.get("duration"),
            )
            cover = _cover_url(album_item.get("coverUri") or album_item.get("cover_uri") or album_item.get("ogImage"))
            if score is not None and cover:
                ranked.append((score + 5, cover))
        score = _candidate_score(
            title, artist, album, duration,
            str(track.get("title") or ""), candidate_artist, "",
            track.get("durationMs") or track.get("duration_ms") or track.get("duration"),
        )
        cover = _cover_url(track.get("coverUri") or track.get("cover_uri") or track.get("ogImage"))
        if score is not None and cover:
            ranked.append((score, cover))
    return max(ranked, default=(0, None))[1]

def extract_handler_cover(data: Any, title: str, artist: str, album: str = "") -> str | None:
    """Select artwork from Yandex web-search handler response."""
    if not isinstance(data, dict):
        return None
    tracks = _mapping(data.get("tracks"))
    candidates = tracks.get("items")
    if not isinstance(candidates, list):
        return None
    wanted_title = _music_norm(title)
    wanted_artists = _artist_names(artist)
    wanted_album = _music_norm(album)
    ranked: list[tuple[int, str]] = []
    for item in candidates[:100]:
        track = _mapping(item)
        if track.get("type") not in (None, "music"):
            continue
        candidate_title = _music_norm(track.get("title"))
        if not _title_match(wanted_title, candidate_title):
            continue
        artist_items = track.get("artists") if isinstance(track.get("artists"), list) else []
        names = {_music_norm(a.get("name")) for a in artist_items if isinstance(a, dict)}
        if wanted_artists and not any(_artist_match(w, c) for w in wanted_artists for c in names):
            continue
        albums = track.get("albums") if isinstance(track.get("albums"), list) else []
        for album in albums[:5]:
            if isinstance(album, dict):
                cover = _cover_url(album.get("coverUri") or album.get("cover_uri") or album.get("ogImage"))
                if cover:
                    candidate_album = _music_norm(album.get("title") or album.get("name"))
                    score = int(candidate_title == wanted_title) * 4
                    if wanted_album and candidate_album:
                        score += 6 if candidate_album == wanted_album else 2 if _title_match(wanted_album, candidate_album) else 0
                    ranked.append((score, cover))
        cover = _cover_url(track.get("coverUri") or track.get("cover_uri") or track.get("ogImage"))
        if cover:
            ranked.append((int(candidate_title == wanted_title) * 4, cover))
    return max(ranked, default=(0, None))[1]


def extract_itunes_cover(data: Any, title: str, artist: str, album: str = "") -> str | None:
    """Find a close title/artist match in Apple's catalog."""
    if not isinstance(data, dict):
        return None
    wanted_title = _music_norm(title)
    wanted_artists = _artist_names(artist)
    wanted_album = _music_norm(album)
    results = data.get("results")
    if not isinstance(results, list) or not wanted_title:
        return None
    ranked: list[tuple[int, str]] = []
    for item in results[:100]:
        if not isinstance(item, dict):
            continue
        candidate_title = _music_norm(item.get("trackName"))
        candidate_artist = _music_norm(item.get("artistName"))
        if not _title_match(wanted_title, candidate_title):
            continue
        if wanted_artists and not any(_artist_match(w, candidate_artist) for w in wanted_artists):
            continue
        image = item.get("artworkUrl600") or item.get("artworkUrl100") or item.get("artworkUrl60")
        if isinstance(image, str) and image.startswith("https://"):
            image = image.replace("100x100bb", "600x600bb").replace("60x60bb", "600x600bb")
            candidate_album = _music_norm(item.get("collectionName"))
            score = int(candidate_title == wanted_title) * 4 + int(bool(wanted_artists)) * 2 + int(bool(item.get("collectionId")))
            if wanted_album and candidate_album:
                score += 6 if candidate_album == wanted_album else 2 if _title_match(wanted_album, candidate_album) else 0
            ranked.append((score, image))
    return max(ranked, default=(0, None))[1]


def extract_deezer_cover(data: Any, title: str, artist: str, album: str = "") -> str | None:
    """Find a close title/artist match in Deezer's public catalog."""
    if not isinstance(data, dict):
        return None
    wanted_title = _music_norm(title)
    wanted_artists = _artist_names(artist)
    wanted_album = _music_norm(album)
    results = data.get("data")
    if not isinstance(results, list) or not wanted_title:
        return None
    ranked: list[tuple[int, str]] = []
    for item in results[:100]:
        if not isinstance(item, dict):
            continue
        candidate_title = _music_norm(item.get("title"))
        artist_data = item.get("artist")
        candidate_artist = _music_norm(artist_data.get("name") if isinstance(artist_data, dict) else artist_data)
        if not _title_match(wanted_title, candidate_title):
            continue
        if wanted_artists and not any(_artist_match(w, candidate_artist) for w in wanted_artists):
            continue
        album = item.get("album")
        image = album.get("cover_xl") or album.get("cover_big") or album.get("cover_medium") if isinstance(album, dict) else None
        if isinstance(image, str) and image.startswith("https://"):
            album_title = _music_norm(album.get("title")) if isinstance(album, dict) else ""
            score = int(candidate_title == wanted_title) * 4 + int(bool(wanted_artists and candidate_artist in wanted_artists))
            if wanted_album and album_title:
                score += 6 if album_title == wanted_album else 2 if _title_match(wanted_album, album_title) else 0
            ranked.append((score, image))
    return max(ranked, default=(0, None))[1]



def _musicbrainz_artist_credit(value: Any) -> str:
    if isinstance(value, str):
        return value
    if not isinstance(value, list):
        return ""
    parts: list[str] = []
    for item in value:
        if isinstance(item, str):
            parts.append(item)
        elif isinstance(item, dict):
            artist = _mapping(item.get("artist"))
            name = _first(item.get("name"), artist.get("name"))
            if name:
                parts.append(str(name))
            parts.append(str(item.get("joinphrase") or ""))
    return "".join(parts).strip()


def extract_musicbrainz_recording_id(data: Any, title: str, artist: str) -> str | None:
    """Return a MusicBrainz recording MBID only after title and artist validation."""
    if not isinstance(data, dict):
        return None
    candidates = data.get("recordings") or data.get("recording-list")
    if not isinstance(candidates, list):
        return None
    wanted_title = _music_norm(title)
    wanted_artists = _artist_names(artist)
    ranked: list[tuple[int, str]] = []
    for item in candidates[:50]:
        if not isinstance(item, dict):
            continue
        candidate_title = _music_norm(item.get("title"))
        if not _title_match(wanted_title, candidate_title):
            continue
        credited = _musicbrainz_artist_credit(item.get("artist-credit") or item.get("artist_credit"))
        if not credited:
            credited = str(item.get("artist-credit-phrase") or item.get("artist_credit_phrase") or "")
        candidate_artists = _artist_names(credited)
        if wanted_artists and not any(_artist_match(w, candidate) for w in wanted_artists for candidate in candidate_artists):
            continue
        mbid = str(item.get("id") or "").strip()
        if mbid:
            ranked.append((int(candidate_title == wanted_title) * 4 + int(bool(wanted_artists)) * 2, mbid))
    return max(ranked, default=(0, None))[1]


def extract_musicbrainz_release_id(data: Any, album: str = "", artist: str = "") -> str | None:
    """Choose a MusicBrainz release MBID by album title and credited artist."""
    if not isinstance(data, dict):
        return None
    recording = _mapping(data.get("recording")) or data
    candidates = recording.get("releases") or recording.get("release-list") or data.get("releases")
    if not isinstance(candidates, list):
        return None
    wanted_album = _music_norm(album)
    wanted_artists = _artist_names(artist)
    ranked: list[tuple[int, str]] = []
    for item in candidates[:100]:
        if not isinstance(item, dict):
            continue
        candidate_album = _music_norm(item.get("title") or item.get("name"))
        if wanted_album and not _title_match(wanted_album, candidate_album):
            continue
        credited = _musicbrainz_artist_credit(item.get("artist-credit") or item.get("artist_credit"))
        if not credited:
            credited = str(item.get("artist-credit-phrase") or item.get("artist_credit_phrase") or "")
        candidate_artists = _artist_names(credited)
        if wanted_artists and candidate_artists and not any(
            _artist_match(w, candidate) for w in wanted_artists for candidate in candidate_artists
        ):
            continue
        mbid = str(item.get("id") or "").strip()
        if mbid:
            score = int(bool(wanted_album and candidate_album == wanted_album)) * 6
            score += int(bool(wanted_artists and candidate_artists)) * 2
            ranked.append((score, mbid))
    return max(ranked, default=(0, None))[1]


def extract_itunes_album_cover(data: Any, album: str, artist: str) -> str | None:
    """Find an Apple Music album cover when no individual track result is available."""
    if not isinstance(data, dict):
        return None
    wanted_album = _music_norm(album)
    wanted_artists = _artist_names(artist)
    results = data.get("results")
    if not isinstance(results, list) or not wanted_album:
        return None
    ranked: list[tuple[int, str]] = []
    for item in results[:100]:
        if not isinstance(item, dict):
            continue
        candidate_album = _music_norm(item.get("collectionName"))
        candidate_artist = _music_norm(item.get("artistName"))
        if not _title_match(wanted_album, candidate_album):
            continue
        if wanted_artists and not any(_artist_match(w, candidate_artist) for w in wanted_artists):
            continue
        image = item.get("artworkUrl600") or item.get("artworkUrl100") or item.get("artworkUrl60")
        if isinstance(image, str) and image.startswith("https://"):
            image = image.replace("100x100bb", "600x600bb").replace("60x60bb", "600x600bb")
            ranked.append((int(candidate_album == wanted_album) * 4 + int(bool(wanted_artists)), image))
    return max(ranked, default=(0, None))[1]


def is_allowed_cover_host(host: str) -> bool:
    """Allow only known HTTPS image CDNs used by supported music catalogs."""
    host = str(host or "").lower().rstrip(".")
    return any(host == domain or host.endswith("." + domain) for domain in (
        "yandex.net", "yandex.ru", "mzstatic.com", "dzcdn.net", "coverartarchive.org", "archive.org",
    ))
