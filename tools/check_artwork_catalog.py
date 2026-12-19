import asyncio
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import aiohttp

from alice_control.state import extract_deezer_cover, extract_handler_cover, extract_itunes_cover, extract_search_cover


SAMPLES = (
    ("Стать Звездой", "4n Way"),
    ("Помыслы и Домыслы", "4n Way"),
    ("Или Нет + Всё Равно", "4n Way"),
    ("В Горах", "OG Buda"),
)


async def probe(session, label, url, params, parser, title, artist):
    try:
        async with session.get(url, params=params) as response:
            status = response.status
            payload = await response.json(content_type=None)
            cover = parser(payload, title, artist) if status == 200 else None
            print(f"{label}: HTTP {status}; cover={'FOUND' if cover else 'NOT FOUND'}")
            if cover:
                print(f"  {cover}")
            elif isinstance(payload, dict) and payload.get("error"):
                print(f"  provider_error={payload['error']}")
    except Exception as error:
        print(f"{label}: ERROR {type(error).__name__}: {error}")


async def main():
    timeout = aiohttp.ClientTimeout(total=12, connect=5)
    headers = {"User-Agent": "AliceControl-artwork-diagnostic/1.0"}
    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        for title, artist in SAMPLES:
            print(f"\n=== {artist} — {title} ===")
            for query in (f"{title} {artist}", title):
                await probe(
                    session, "Yandex API", "https://api.music.yandex.net/search",
                    {"text": query, "type": "track", "page": 0, "nocorrect": "true"},
                    extract_search_cover, title, artist,
                )
                await probe(
                    session, "Yandex web", "https://music.yandex.ru/handlers/music-search.jsx",
                    {"text": query, "page": 0}, extract_handler_cover, title, artist,
                )
            await probe(
                session, "Deezer", "https://api.deezer.com/search/track",
                {"q": title, "limit": 100}, extract_deezer_cover, title, artist,
            )
            for country in ("ru", "us"):
                await probe(
                    session, f"Apple {country}", "https://itunes.apple.com/search",
                    {"term": f"{title} {artist}", "entity": "song", "limit": 100, "country": country},
                    extract_itunes_cover, title, artist,
                )


if __name__ == "__main__":
    asyncio.run(main())
