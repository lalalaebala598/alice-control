"""Artwork pipeline for Alice Control.

The UI never receives remote URLs. This module resolves a track, downloads and
decodes artwork, validates every redirect, and returns a small local data URL.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import uuid
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin, urlparse

import aiohttp
from PIL import Image, ImageOps

from .state import is_allowed_cover_host

logger = logging.getLogger(__name__)
_MAX_DOWNLOAD = 8 * 1024 * 1024
_MAX_PIXELS = 24_000_000
_ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "GIF", "BMP", "AVIF"}


class ArtworkError(RuntimeError):
    """Raised when an artwork source cannot produce a safe, renderable image."""


class ArtworkEngine:
    """Single entry point for station artwork, catalog fallback and local cache."""

    def __init__(self, cache_dir: Path, catalog_resolver):
        self.cache_dir = Path(cache_dir)
        self.catalog_resolver = catalog_resolver

    @staticmethod
    def identity(title: str, artist: str, album: str, duration: str = "", version: str = "") -> str:
        import re
        import unicodedata

        def clean(value):
            value = unicodedata.normalize("NFKC", str(value or "")).casefold()
            value = re.sub(r"\s+", " ", value).strip()
            return value

        duration_bucket = ""
        try:
            seconds = float(duration)
            if seconds > 0:
                duration_bucket = str(round(seconds / 5) * 5)
        except (TypeError, ValueError):
            pass
        raw = "\0".join(clean(x) for x in (title, artist, album, version, duration_bucket))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @staticmethod
    def _validate_url(url: str) -> str:
        parsed = urlparse(str(url or "").strip())
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not host or not is_allowed_cover_host(host):
            raise ArtworkError("Источник изображения не входит в список разрешённых.")
        return parsed.geturl()

    @staticmethod
    def _encode_image(body: bytes) -> bytes:
        try:
            with Image.open(BytesIO(body)) as image:
                if image.format not in _ALLOWED_FORMATS:
                    raise ArtworkError("Неподдерживаемый формат изображения.")
                if image.width < 32 or image.height < 32 or image.width * image.height > _MAX_PIXELS:
                    raise ArtworkError("Некорректные размеры изображения.")
                image.seek(0)
                image.load()
                image = ImageOps.exif_transpose(image)
                image.thumbnail((720, 720), Image.Resampling.LANCZOS)
                output = BytesIO()
                image.convert("RGB").save(output, "JPEG", quality=88, optimize=True)
                result = output.getvalue()
                if not result:
                    raise ArtworkError("Пустое изображение после обработки.")
                return result
        except ArtworkError:
            raise
        except Exception as error:
            raise ArtworkError(f"Не удалось декодировать изображение: {type(error).__name__}") from error

    async def _download(self, url: str) -> bytes:
        url = self._validate_url(url)
        timeout = aiohttp.ClientTimeout(total=12, connect=4, sock_read=8)
        headers = {
            "User-Agent": "AliceControl/1.4",
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
            "Referer": "https://music.yandex.ru/",
        }
        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
            current_url = url
            for redirect_count in range(6):
                # Validate each redirect target before making a request to it.
                # Checking only response.url after automatic redirects is too late:
                # an allowed image host could otherwise redirect to a local service.
                async with session.get(current_url, allow_redirects=False) as response:
                    if response.status in {301, 302, 303, 307, 308}:
                        location = response.headers.get("Location")
                        if not location or redirect_count >= 5:
                            raise ArtworkError("Слишком много перенаправлений источника изображения.")
                        current_url = self._validate_url(urljoin(current_url, location))
                        continue
                    response.raise_for_status()
                    chunks, total = [], 0
                    async for chunk in response.content.iter_chunked(64 * 1024):
                        total += len(chunk)
                        if total > _MAX_DOWNLOAD:
                            raise ArtworkError("Файл обложки превышает допустимый размер.")
                        chunks.append(chunk)
                    return self._encode_image(b"".join(chunks))
        raise ArtworkError("Не удалось загрузить изображение после перенаправлений.")

    def _read_cache(self, path: Path) -> bytes | None:
        try:
            body = path.read_bytes()
            return self._encode_image(body)
        except (OSError, ArtworkError):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            return None

    def _write_cache(self, path: Path, body: bytes) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
        try:
            temporary.write_bytes(body)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

    @staticmethod
    def _data_url(body: bytes) -> str:
        return "data:image/jpeg;base64," + base64.b64encode(body).decode("ascii")

    async def load_url(self, url: str) -> str:
        """Load a single known URL, with URL-addressed disk caching."""
        url = self._validate_url(url)
        key = hashlib.sha256(url.encode("utf-8")).hexdigest()
        path = self.cache_dir / ("url-" + key + ".jpg")
        cached = self._read_cache(path)
        if cached:
            return self._data_url(cached)
        body = await self._download(url)
        try:
            self._write_cache(path, body)
        except OSError:
            logger.warning("Artwork URL cache write failed", exc_info=True)
        return self._data_url(body)

    async def resolve_track(
        self, title: str, artist: str = "", album: str = "",
        duration: str = "", version: str = "", preferred_url: str = "",
    ) -> dict:
        """Resolve, verify and cache one track artwork as a single transaction."""
        key = self.identity(title, artist, album, duration, version)
        path = self.cache_dir / ("track-" + key + ".jpg")
        cached = self._read_cache(path)
        if cached:
            return {"ok": True, "data": self._data_url(cached), "source_url": "", "cache": True}

        candidates = []
        if preferred_url:
            candidates.append(("station", preferred_url))
        if title or album:
            try:
                catalog_url = await self.catalog_resolver(
                    title, artist, album, duration or None, version
                )
                if catalog_url:
                    candidates.append(("catalog", catalog_url))
            except Exception as error:
                logger.warning("Artwork catalog lookup failed: %s", type(error).__name__)

        errors = []
        for source, url in candidates:
            try:
                body = await self._download(url)
                try:
                    self._write_cache(path, body)
                except OSError:
                    logger.warning("Artwork track cache write failed", exc_info=True)
                return {
                    "ok": True, "data": self._data_url(body),
                    "source_url": str(url), "source": source, "cache": False,
                }
            except Exception as error:
                errors.append(f"{source}:{type(error).__name__}")
                logger.info("Artwork candidate rejected source=%s error=%s", source, type(error).__name__)

        logger.info("Artwork resolution miss title=%r artist=%r errors=%s", title[:100], artist[:100], ",".join(errors) or "none")
        return {"ok": False, "data": "", "source_url": "", "error": ",".join(errors) or "not_found"}
