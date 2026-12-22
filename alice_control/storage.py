"""Local app-data paths and safe device profile storage."""

from __future__ import annotations

import json
import os
import shutil
import stat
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


def directory_size(path: Path, exclude: tuple[Path, ...] = ()) -> int:
    """Count regular-file bytes without following symlinks or Windows reparse points."""
    path = Path(path)
    excluded = {os.path.normcase(os.path.abspath(item)) for item in exclude}
    root_path = os.path.normcase(os.path.abspath(path))
    if root_path in excluded or path.is_symlink() or not path.is_dir():
        return 0

    total = 0
    pending = [path]
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    while pending:
        current = pending.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        info = entry.stat(follow_symlinks=False)
                        attributes = getattr(info, "st_file_attributes", 0)
                        if entry.is_symlink() or attributes & reparse_flag:
                            continue
                        item_path = os.path.normcase(os.path.abspath(entry.path))
                        if item_path in excluded:
                            continue
                        if stat.S_ISDIR(info.st_mode):
                            pending.append(Path(entry.path))
                        elif stat.S_ISREG(info.st_mode):
                            total += info.st_size
                    except OSError:
                        continue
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
