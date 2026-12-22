"""Local app-data paths and safe device profile storage."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any


def app_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if base:
        return Path(base) / "Alice Control"
    return Path.home() / ".alice-control"


PROFILE_FILE = app_data_dir() / "device_profiles.json"
PREFERENCES_FILE = app_data_dir() / "app_preferences.json"
CACHE_DIR = app_data_dir() / "cache"
COVER_DIR = CACHE_DIR / "covers"


def directory_size(path: Path) -> int:
    """Return the size of regular files below a directory without following symlinks."""
    total = 0
    if path.is_symlink() or not path.exists() or not path.is_dir():
        return total
    for root, directories, files in os.walk(path, followlinks=False):
        directories[:] = [name for name in directories if not (Path(root) / name).is_symlink()]
        for name in files:
            item = Path(root) / name
            try:
                if not item.is_symlink() and item.is_file():
                    total += item.stat().st_size
            except OSError:
                continue
    return total


def clear_cache(path: Path = CACHE_DIR) -> None:
    """Remove cache contents only; preserve preferences, profiles and credentials."""
    if not path.exists():
        return
    if path.is_symlink() or not path.is_dir():
        raise OSError("Cache path is not a directory")
    for item in path.iterdir():
        if item.is_symlink() or item.is_file():
            item.unlink()
        elif item.is_dir():
            shutil.rmtree(item)

DEFAULT_PREFERENCES = {"animations": True, "graphics": "balanced", "notifications": True, "show3DStage": True, "theme": "main"}


def normalize_preferences(value: Any) -> dict[str, Any]:
    value = value if isinstance(value, dict) else {}
    graphics = value.get("graphics")
    if not isinstance(graphics, str) or graphics not in {"economy", "balanced", "high"}:
        graphics = DEFAULT_PREFERENCES["graphics"]
    theme = value.get("theme")
    if not isinstance(theme, str) or theme not in {"main", "dark", "light"}:
        theme = DEFAULT_PREFERENCES["theme"]
    return {
        "animations": value.get("animations") if isinstance(value.get("animations"), bool) else DEFAULT_PREFERENCES["animations"],
        "graphics": graphics,
        "notifications": value.get("notifications") if isinstance(value.get("notifications"), bool) else DEFAULT_PREFERENCES["notifications"],
        "show3DStage": value.get("show3DStage") if isinstance(value.get("show3DStage"), bool) else DEFAULT_PREFERENCES["show3DStage"],
        "theme": theme,
    }


def load_preferences(path: Path = PREFERENCES_FILE) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return dict(DEFAULT_PREFERENCES)
    return normalize_preferences(value)


def save_preferences(preferences: dict[str, Any], path: Path = PREFERENCES_FILE) -> dict[str, Any]:
    normalized = normalize_preferences(preferences)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)
    return normalized


def load_profiles(path: Path = PROFILE_FILE) -> dict[str, dict[str, Any]]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items() if isinstance(item, dict)}


def save_profiles(profiles: dict[str, dict[str, Any]], path: Path = PROFILE_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(profiles, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)

