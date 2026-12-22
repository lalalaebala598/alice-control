"""GitHub release lookup and verified installer downloads."""

from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from functools import cmp_to_key
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

from alice_control.storage import app_data_dir

APP_VERSION = "3.0.0"
CONFIG_PATH = Path(__file__).resolve().parent.parent / "update_config.json"
MAX_INSTALLER_SIZE = 512 * 1024 * 1024
VERSION_RE = re.compile(
    r"^v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$"
)


class UpdateError(RuntimeError):
    pass


def _read_config() -> dict[str, str]:
    try:
        value = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise UpdateError("Не удалось прочитать настройки обновлений.") from error
    owner = str(value.get("owner", "")).strip()
    repository = str(value.get("repository", "")).strip()
    asset = str(value.get("installer_asset", "AliceControlSetup.exe")).strip()
    if not re.fullmatch(r"[A-Za-z0-9-]+", owner) or not re.fullmatch(r"[A-Za-z0-9_.-]+", repository):
        raise UpdateError("Репозиторий обновлений ещё не настроен.")
    if not asset or Path(asset).name != asset:
        raise UpdateError("В настройках указан некорректный установщик.")
    return {"owner": owner, "repository": repository, "asset": asset}


def _version_parts(value: str) -> tuple[tuple[int, int, int], tuple[str, ...] | None]:
    match = VERSION_RE.fullmatch(value.strip())
    if not match:
        raise ValueError("Invalid semantic version")
    core = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    prerelease = tuple(match.group(4).split(".")) if match.group(4) else None
    return core, prerelease


def compare_versions(left: str, right: str) -> int:
    left_core, left_pre = _version_parts(left)
    right_core, right_pre = _version_parts(right)
    if left_core != right_core:
        return (left_core > right_core) - (left_core < right_core)
    if left_pre is None or right_pre is None:
        return (left_pre is None) - (right_pre is None)
    for left_part, right_part in zip(left_pre, right_pre):
        if left_part == right_part:
            continue
        left_numeric = left_part.isdigit()
        right_numeric = right_part.isdigit()
        if left_numeric and right_numeric:
            return (int(left_part) > int(right_part)) - (int(left_part) < int(right_part))
        if left_numeric != right_numeric:
            return -1 if left_numeric else 1
        return (left_part > right_part) - (left_part < right_part)
    return (len(left_pre) > len(right_pre)) - (len(left_pre) < len(right_pre))


def _github_json(url: str) -> object:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "Alice-Control-Updater"},
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            if response.status != 200:
                raise UpdateError("GitHub временно не отвечает.")
            return json.loads(response.read(4 * 1024 * 1024).decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise UpdateError("Релизы пока не опубликованы.") from error
        if error.code == 403:
            raise UpdateError("GitHub временно ограничил запросы. Попробуй позже.") from error
        raise UpdateError("Не удалось проверить релизы GitHub.") from error
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
        raise UpdateError("Нет связи с GitHub. Проверь подключение к интернету.") from error


def _validate_asset_url(url: str, owner: str, repository: str, tag: str, asset: str) -> bool:
    parsed = urlparse(url)
    expected_prefix = f"/{owner}/{repository}/releases/download/{tag}/"
    return (
        parsed.scheme == "https"
        and parsed.hostname == "github.com"
        and parsed.path == expected_prefix + asset
        and not parsed.query
        and not parsed.fragment
    )



def _github_text(url: str, limit: int = 2 * 1024 * 1024) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "Alice-Control-Updater", "Accept": "application/atom+xml,text/html,text/plain,*/*"})
    with urllib.request.urlopen(request, timeout=12) as response:
        body = response.read(limit + 1)
    if len(body) > limit:
        raise UpdateError("Ответ сервера обновлений слишком большой.")
    return body.decode("utf-8", errors="replace")

def _check_via_atom(config: dict[str, str], current_version: str) -> dict[str, object]:
    """Rate-limit fallback: GitHub's public Atom feed plus a SHA-256 sidecar asset."""
    feed_url = f"https://github.com/{config['owner']}/{config['repository']}/releases.atom"
    try:
        root = ET.fromstring(_github_text(feed_url))
    except (OSError, ValueError, ET.ParseError) as error:
        raise UpdateError("GitHub ограничил API, а резервная лента релизов недоступна.") from error
    ns = {"a": "http://www.w3.org/2005/Atom"}
    candidates = []
    for entry in root.findall("a:entry", ns):
        tag = (entry.findtext("a:content", default="", namespaces=ns) or "").strip()
        link = entry.find("a:link", ns)
        href = link.get("href", "") if link is not None else ""
        match = re.search(r"/releases/tag/([^/?#]+)", href)
        if match:
            tag = match.group(1)
        if not tag:
            title = entry.findtext("a:title", default="", namespaces=ns)
            tag = title.strip()
        try:
            if "-" in tag or compare_versions(tag, current_version) <= 0:
                continue
            candidates.append((tag, entry))
        except ValueError:
            continue
    if not candidates:
        return {"available": False, "currentVersion": current_version}
    candidates.sort(key=cmp_to_key(lambda a, b: compare_versions(a[0], b[0])))
    tag, entry = candidates[-1]
    release_page = f"https://github.com/{config['owner']}/{config['repository']}/releases/expanded_assets/{tag}"
    try:
        html = _github_text(release_page)
    except OSError as error:
        raise UpdateError("Не удалось прочитать страницу нового релиза.") from error
    prefix = f"https://github.com/{config['owner']}/{config['repository']}/releases/download/{tag}/"
    paths = re.findall(r'href="([^" ]+/releases/download/[^" ]+)"', html)
    asset_urls = []
    for path in paths:
        from html import unescape
        path = unescape(path).replace("&amp;", "&")
        if path.startswith("/"):
            path = "https://github.com" + path
        if path.startswith(prefix):
            asset_urls.append(path.split("?", 1)[0])
    installer_url = next((u for u in asset_urls if u.endswith("/" + config["asset"])), None)
    checksum_url = next((u for u in asset_urls if u.endswith("/" + config["asset"] + ".sha256") or u.endswith("/" + config["asset"] + ".sha256.txt") or u.endswith("/SHA256SUMS.txt")), None)
    if not installer_url or not checksum_url:
        raise UpdateError("Релиз найден, но в нём нет установщика и SHA-256-файла. Добавь рядом с установщиком файл AliceControlSetup.exe.sha256 или AliceControlSetup.exe.sha256.txt.")
    try:
        checksum_text = _github_text(checksum_url, 4096)
    except OSError as error:
        raise UpdateError("Не удалось получить SHA-256 установщика.") from error
    digest_value = None
    if checksum_url.endswith("/SHA256SUMS.txt"):
        # Parse one manifest line at a time; whitespace must never cross lines.
        for line in checksum_text.splitlines():
            fields = line.strip().split()
            if len(fields) != 2:
                continue
            filename = fields[1].lstrip("*")
            if filename == config["asset"] and re.fullmatch(r"[0-9a-fA-F]{64}", fields[0]):
                digest_value = fields[0].lower()
                break
    else:
        sidecar_match = re.fullmatch(r"\\s*([0-9a-fA-F]{64})(?:\\s+\\*?.*)?\\s*", checksum_text)
        if sidecar_match:
            digest_value = sidecar_match.group(1).lower()
    if not digest_value:
        raise UpdateError("Файл SHA-256 релиза не содержит проверочную сумму установщика.")

    notes = entry.findtext("a:content", default="", namespaces=ns) or ""
    return {"available": True, "currentVersion": current_version, "version": tag.lstrip("v"),
            "downloadUrl": installer_url, "digest": "sha256:" + digest_value,
            "assetName": config["asset"], "notes": re.sub(r"<[^>]+>", " ", notes)[:1000], "publishedAt": ""}


def check_for_update(current_version: str = APP_VERSION) -> dict[str, object]:
    config = _read_config()
    url = f"https://api.github.com/repos/{config['owner']}/{config['repository']}/releases?per_page=20"
    try:
        releases = _github_json(url)
    except UpdateError as error:
        if "ограничил запросы" in str(error):
            return _check_via_atom(config, current_version)
        raise
    if not isinstance(releases, list):
        raise UpdateError("GitHub прислал неожиданный ответ.")

    candidates: list[tuple[str, dict[str, object]]] = []
    for release in releases:
        if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
            continue
        tag = str(release.get("tag_name", ""))
        try:
            if compare_versions(tag, current_version) <= 0:
                continue
        except ValueError:
            continue
        assets = release.get("assets")
        if not isinstance(assets, list):
            continue
        asset = next((item for item in assets if isinstance(item, dict) and item.get("name") == config["asset"]), None)
        if not asset:
            continue
        asset_url = str(asset.get("browser_download_url", ""))
        digest = str(asset.get("digest", ""))
        if not _validate_asset_url(asset_url, config["owner"], config["repository"], tag, config["asset"]):
            continue
        if not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
            continue
        candidates.append((tag, {
            "version": tag.lstrip("v"),
            "downloadUrl": asset_url,
            "digest": digest.lower(),
            "assetName": config["asset"],
            "notes": str(release.get("body", "")).strip()[:1000],
            "publishedAt": str(release.get("published_at", "")),
        }))

    if not candidates:
        # GitHub's REST API may omit the digest for manually uploaded release assets.
        # Fall back to the public release feed and a separately published SHA-256 file.
        return _check_via_atom(config, current_version)
    candidates.sort(key=cmp_to_key(lambda a, b: compare_versions(a[0], b[0])))
    return {"available": True, "currentVersion": current_version, **candidates[-1][1]}


def download_verified_update(
    url: str,
    expected_digest: str,
    asset_name: str,
    progress: Callable[[int], None] | None = None,
) -> Path:
    config = _read_config()
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname != "github.com"
        or parsed.query
        or parsed.fragment
        or not re.fullmatch(
            rf"/{re.escape(config['owner'])}/{re.escape(config['repository'])}/releases/download/[^/]+/{re.escape(config['asset'])}",
            parsed.path,
        )
    ):
        raise UpdateError("Адрес обновления не принадлежит GitHub-релизу Alice Control.")
    if not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", expected_digest):
        raise UpdateError("Для этого релиза нет проверочной суммы.")
    if asset_name != config["asset"]:
        raise UpdateError("Название файла обновления не совпадает с настройками.")

    directory = app_data_dir() / "updates"
    directory.mkdir(parents=True, exist_ok=True)
    partial_path = directory / (asset_name + ".part")
    final_path = directory / asset_name
    request = urllib.request.Request(url, headers={"User-Agent": "Alice-Control-Updater"})
    digest = hashlib.sha256()
    total = 0
    last_progress = -1
    try:
        with urllib.request.urlopen(request, timeout=30) as response, partial_path.open("wb") as output:
            final_url = urlparse(response.geturl())
            if final_url.scheme != "https" or final_url.hostname not in {
                "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"
            }:
                raise UpdateError("GitHub перенаправил загрузку на неожиданный адрес.")
            content_length = int(response.headers.get("Content-Length", "0") or 0)
            if content_length > MAX_INSTALLER_SIZE:
                raise UpdateError("Файл обновления слишком большой.")
            while True:
                block = response.read(1024 * 256)
                if not block:
                    break
                total += len(block)
                if total > MAX_INSTALLER_SIZE:
                    raise UpdateError("Файл обновления слишком большой.")
                output.write(block)
                digest.update(block)
                if progress and content_length:
                    percent = min(100, int(total * 100 / content_length))
                    if percent != last_progress:
                        last_progress = percent
                        progress(percent)
        if not total or digest.hexdigest() != expected_digest.split(":", 1)[1].lower():
            raise UpdateError("Проверка безопасности обновления не прошла. Файл удалён.")
        partial_path.replace(final_path)
        return final_path
    except UpdateError:
        partial_path.unlink(missing_ok=True)
        raise
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
        partial_path.unlink(missing_ok=True)
        raise UpdateError("Не удалось скачать обновление. Проверь подключение и повтори попытку.") from error
