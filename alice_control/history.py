"""Private, bounded listening history stored in the user's app data directory."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .storage import app_data_dir

HISTORY_FILE = app_data_dir() / "listening_history.json"
MAX_HISTORY_ITEMS = 500


def _clean(value: Any, limit: int = 240) -> str:
    return re.sub(r"\\s+", " ", str(value or "")).strip()[:limit]


def _safe_duration(value: Any) -> int:
    try:
        return max(0, min(86400, int(float(value or 0))))
    except (TypeError, ValueError, OverflowError):
        return 0


def get_listening_history(path: Path = HISTORY_FILE) -> list[dict[str, Any]]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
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
        title, artist = _clean(item.get("title")), _clean(item.get("artist"))
        if not title or not artist:
            continue
        result.append({
            "title": title, "artist": artist, "album": _clean(item.get("album")),
            "trackKey": _clean(item.get("trackKey"), 500), "station": _clean(item.get("station"), 120),
            "playedAt": _clean(item.get("playedAt"), 40), "duration": _safe_duration(item.get("duration")),
        })
    return result


def add_listening_history(item: dict[str, Any], path: Path = HISTORY_FILE) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise ValueError("Invalid history item")
    title, artist = _clean(item.get("title")), _clean(item.get("artist"))
    if not title or not artist:
        raise ValueError("Track title and artist are required")
    track_key = _clean(item.get("trackKey"), 500) or f"{title}|{artist}"
    station = _clean(item.get("station"), 120)
    try:
        duration = max(0, min(86400, int(float(item.get("duration") or 0))))
    except (TypeError, ValueError, OverflowError):
        duration = 0
    record = {"title": title, "artist": artist, "album": _clean(item.get("album")),
              "trackKey": track_key, "station": station,
              "playedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"), "duration": duration}
    entries = get_listening_history(path)
    if entries and entries[0]["trackKey"] == track_key and entries[0]["station"] == station:
        return entries[0]
    entries.insert(0, record)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(entries[:MAX_HISTORY_ITEMS], ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)
    return record


def clear_listening_history(path: Path = HISTORY_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text("[]", encoding="utf-8")
    temp.replace(path)
