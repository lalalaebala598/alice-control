import asyncio
import sys
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import aiohttp
from PIL import Image

from alice_control.glagol import GlagolClient
from alice_control.state import (
    is_allowed_cover_host,
    extract_deezer_cover,
    extract_handler_cover,
    extract_itunes_cover,
    extract_search_cover,
)

SAMPLES = (
    ("Стать Звездой", "4n Way"),
    ("Помыслы и Домыслы", "4n Way"),
    ("Или Нет + Всё Равно", "4n Way"),
    ("В Горах", "OG Buda"),
    ("Billie Jean", "Michael Jackson"),
)


async def verify_cover_image(session, url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not is_allowed_cover_host(parsed.hostname or ""):
        print("  image check: rejected host or non-HTTPS URL")
        return False
    try:
        async with session.get(url, allow_redirects=True) as response:
            response.raise_for_status()
            final_host = (response.url.host or "").lower()
            if not is_allowed_cover_host(final_host):
                print(f"  image check: unexpected redirect host {final_host}")
                return False
            chunks = []
            size = 0
            async for chunk in response.content.iter_chunked(64 * 1024):
                size += len(chunk)
                if size > 8 * 1024 * 1024:
                    print("  image check: oversized image")
                    return False
                chunks.append(chunk)
            body = b"".join(chunks)
            if not body:
                print("  image check: empty image")
                return False
        with Image.open(BytesIO(body)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP", "GIF", "BMP", "AVIF"}:
                print(f"  image check: unsupported format {image.format}")
                return False
            if image.width <= 0 or image.height <= 0 or image.width * image.height > 24_000_000:
                print("  image check: invalid dimensions")
                return False
            image.verify()
        return True
    except Exception as error:
        print(f"  image check: ERROR {type(error).__name__}: {error}")
        return False


async def probe(session, label, url, params, parser, title, artist):
    try:
        async with session.get(url, params=params) as response:
            payload = await response.json(content_type=None)
            cover = parser(payload, title, artist) if response.status == 200 else None
            if cover:
                verified = await verify_cover_image(session, cover)
                print(f"{label}: HTTP {response.status}; cover={'VERIFIED' if verified else 'BROKEN'}")
                if not verified:
                    print(f"  {cover}")
                return verified
            print(f"{label}: HTTP {response.status}; cover=NOT FOUND")
            if isinstance(payload, dict) and payload.get("error"):
                print(f"  provider_error={payload['error']}")
            return False
    except Exception as error:
        print(f"{label}: ERROR {type(error).__name__}: {error}")
        return False


async def main():
    timeout = aiohttp.ClientTimeout(total=12, connect=5)
    headers = {"User-Agent": "AliceControl-artwork-diagnostic/1.0"}
    missing = []
    production_missing = []
    production_resolver = GlagolClient(lambda: None)
    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        for title, artist in SAMPLES:
            print(f"\n=== {artist} — {title} ===")
            # Exercise the exact resolver used by the desktop application, not only
            # isolated provider parsers. Then fetch and decode its returned image.
            production_url = await production_resolver.resolve_track_cover(title, artist, "")
            if production_url:
                production_ok = await verify_cover_image(session, production_url)
                print(f"Alice Control resolver: {'VERIFIED' if production_ok else 'BROKEN'}")
                if not production_ok:
                    production_missing.append(f"{artist} — {title} (broken image)")
            else:
                print("Alice Control resolver: NO COVER")
                production_missing.append(f"{artist} — {title} (resolver miss)")
            found = await probe(
                session, "Deezer", "https://api.deezer.com/search/track",
                {"q": title, "limit": 100}, extract_deezer_cover, title, artist,
            )
            for query in (f"{title} {artist}", title):
                if not found:
                    found = await probe(
                        session, "Yandex API", "https://api.music.yandex.net/search",
                        {"text": query, "type": "track", "page": 0, "nocorrect": "true"},
                        extract_search_cover, title, artist,
                    )
                if not found:
                    found = await probe(
                        session, "Yandex web", "https://music.yandex.ru/handlers/music-search.jsx",
                        {"text": query, "page": 0}, extract_handler_cover, title, artist,
                    )
            for country in ("ru", "us", "gb"):
                if not found:
                    found = await probe(
                        session, f"Apple {country}", "https://itunes.apple.com/search",
                        {"term": f"{title} {artist}", "entity": "song", "limit": 100, "country": country},
                        extract_itunes_cover, title, artist,
                    )
            if not found:
                missing.append(f"{artist} — {title}")
    if missing or production_missing:
        failures = missing + ["production: " + item for item in production_missing]
        raise SystemExit("Artwork validation failed for: " + "; ".join(failures))
    print(f"\nAll {len(SAMPLES)} reported tracks have a verified catalog cover.")


if __name__ == "__main__":
    asyncio.run(main())
