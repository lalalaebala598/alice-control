"""Backend-owned listening history with atomic persistence and per-station deduplication."""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .storage import app_data_dir

DATA_DIRECTORY = app_data_dir()
HISTORY_FILE = DATA_DIRECTORY / "listening_history_v2.json"
LEGACY_HISTORY_FILE = DATA_DIRECTORY / "listening_history.json"
MAX_HISTORY_ITEMS = 500


def _clean(value: Any, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _normalise(value: Any) -> str:
    cleaned = _clean(value, 500).casefold().replace("ё", "е")
    return " ".join(re.sub(r"[^\w]+", " ", cleaned).split())


def _duration(value: Any) -> int:
    try:
        number = int(float(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0
    return max(0, min(86400, number))


class ListeningHistoryStore:
    """Single-writer store. The backend records station state; the UI is read-only."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else HISTORY_FILE
        self._lock = threading.RLock()
        # Migrate legacy listening history instead of deleting it. Keep the
        # original file as a recovery copy; the new store is written atomically.
        if path is None and not self.path.exists():
            try:
                legacy = json.loads(LEGACY_HISTORY_FILE.read_text(encoding="utf-8"))
                if isinstance(legacy, list):
                    self._write([item for item in legacy if isinstance(item, dict)][:MAX_HISTORY_ITEMS])
            except (OSError, ValueError, TypeError):
                pass

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return []
            except (OSError, ValueError, TypeError):
                return []
            if not isinstance(raw, list):
                return []
            result = []
            for item in raw[:MAX_HISTORY_ITEMS]:
                if not isinstance(item, dict):
                    continue
                title = _clean(item.get("title"))
                if not title:
                    continue
                result.append({
                    "title": title,
                    "artist": _clean(item.get("artist")) or "Неизвестный исполнитель",
                    "album": _clean(item.get("album")),
                    "trackKey": _clean(item.get("trackKey"), 700),
                    "trackId": _clean(item.get("trackId"), 160),
                    "cover": _clean(item.get("cover"), 2048),
                    "deviceKey": _clean(item.get("deviceKey"), 160),
                    "station": _clean(item.get("station"), 120) or "Неизвестное устройство",
                    "playedAt": _clean(item.get("playedAt"), 40),
                    "duration": _duration(item.get("duration")),
                })
            return result

    def record_station_state(self, device_key: Any, station: Any, state: dict[str, Any]) -> dict[str, Any] | None:
        if not isinstance(state, dict):
            return None
        title = _clean(state.get("title"))
        if not title:
            return None
        artist = _clean(state.get("artist")) or "Неизвестный исполнитель"
        album = _clean(state.get("album"))
        device_id = _clean(device_key, 160) or "unknown-device"
        station_name = _clean(station, 120) or "Неизвестное устройство"
        source_id = _clean(state.get("track_id") or state.get("trackId"), 160)
        # Keep the source ID and human metadata together: some firmware reuses IDs
        # for radio streams or reports no ID at all.
        identity = "|".join(filter(None, (source_id, _normalise(title), _normalise(artist), _normalise(album))))
        record = {
            "title": title,
            "artist": artist,
            "album": album,
            "trackKey": identity,
            "trackId": source_id,
            "cover": _clean(state.get("cover") or state.get("cover_url") or state.get("coverUrl"), 2048),
            "deviceKey": device_id,
            "station": station_name,
            "playedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "duration": _duration(state.get("duration")),
        }
        with self._lock:
            entries = self.list()
            if entries and entries[0].get("deviceKey") == device_id and entries[0].get("trackKey") == identity:
                return None
            entries.insert(0, record)
            self._write(entries[:MAX_HISTORY_ITEMS])
        return record

    def clear(self) -> None:
        with self._lock:
            self._write([])

    def _write(self, entries: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + f".{threading.get_ident()}.tmp")
        try:
            with temporary.open("w", encoding="utf-8", newline="\n") as stream:
                json.dump(entries, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self.path)
        finally:
            temporary.unlink(missing_ok=True)
