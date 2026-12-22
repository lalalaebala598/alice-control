import asyncio
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from PIL import Image

from alice_control.artwork import ArtworkEngine, ArtworkError


def image_bytes(color=(120, 80, 190)):
    output = BytesIO()
    Image.new("RGB", (256, 256), color).save(output, "PNG")
    return output.getvalue()


class ArtworkEngineTests(unittest.TestCase):
    def test_identity_is_stable_and_ignores_whitespace_case(self):
        first = ArtworkEngine.identity("Billie Jean", "Michael Jackson", "Thriller", "294", "")
        second = ArtworkEngine.identity("  BILLIE   JEAN ", "MICHAEL JACKSON", "Thriller", "294", "")
        self.assertEqual(first, second)

    def test_image_pipeline_converts_to_small_jpeg(self):
        encoded = ArtworkEngine._encode_image(image_bytes())
        with Image.open(BytesIO(encoded)) as result:
            self.assertEqual(result.format, "JPEG")
            self.assertLessEqual(max(result.size), 720)

    def test_image_pipeline_rejects_non_image_payload(self):
        with self.assertRaises(ArtworkError):
            ArtworkEngine._encode_image(b"not an image")

    def test_track_cache_is_reused_without_another_catalog_lookup(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            async def resolver(*args):
                calls.append(args)
                return "https://images.example.com/cover.jpg"

            engine = ArtworkEngine(Path(directory), resolver)
            async def fake_download(url):
                return ArtworkEngine._encode_image(image_bytes())
            engine._download = fake_download

            first = asyncio.run(engine.resolve_track("Billie Jean", "Michael Jackson"))
            second = asyncio.run(engine.resolve_track("Billie Jean", "Michael Jackson"))
            self.assertTrue(first["ok"])
            self.assertTrue(second["ok"])
            self.assertFalse(first["cache"])
            self.assertTrue(second["cache"])
            self.assertEqual(len(calls), 1)
            self.assertTrue(second["data"].startswith("data:image/jpeg;base64,"))

    def test_station_url_failure_falls_back_to_catalog(self):
        with tempfile.TemporaryDirectory() as directory:
            async def resolver(*args):
                return "https://images.example.com/catalog.jpg"

            engine = ArtworkEngine(Path(directory), resolver)
            requested = []
            async def fake_download(url):
                requested.append(url)
                if "station.invalid" in url:
                    raise ArtworkError("station image unavailable")
                return ArtworkEngine._encode_image(image_bytes())
            engine._download = fake_download

            result = asyncio.run(engine.resolve_track(
                "Billie Jean", "Michael Jackson", preferred_url="https://station.invalid/cover.jpg"
            ))
            self.assertTrue(result["ok"])
            self.assertEqual(requested, [
                "https://station.invalid/cover.jpg",
                "https://images.example.com/catalog.jpg",
            ])
            self.assertEqual(result["source"], "catalog")

    def test_redirect_to_untrusted_host_is_blocked_before_second_request(self):
        class FakeResponse:
            status = 302
            headers = {"Location": "http://127.0.0.1:8080/private"}
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return False

        class FakeSession:
            def __init__(self, *args, **kwargs): self.requested = []
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return False
            def get(self, url, **kwargs):
                self.requested.append((url, kwargs))
                return FakeResponse()

        with tempfile.TemporaryDirectory() as directory:
            engine = ArtworkEngine(Path(directory), lambda *args: None)
            session = FakeSession()
            from unittest.mock import patch
            with patch("alice_control.artwork.aiohttp.ClientSession", return_value=session):
                with self.assertRaises(ArtworkError):
                    asyncio.run(engine._download("https://images.example.com/cover.jpg"))
            self.assertEqual(len(session.requested), 1)
            self.assertFalse(session.requested[0][1]["allow_redirects"])

    def test_redirect_to_allowed_https_host_is_followed_manually(self):
        body = image_bytes()
        class FakeResponse:
            def __init__(self, status, headers=None, payload=b""):
                self.status, self.headers, self.payload = status, headers or {}, payload
                self.content = self
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return False
            def raise_for_status(self): pass
            async def iter_chunked(self, size):
                yield self.payload

        class FakeSession:
            def __init__(self, *args, **kwargs):
                self.requested = []
                self.responses = [
                    FakeResponse(302, {"Location": "https://cdn.music.yandex.net/cover.jpg"}),
                    FakeResponse(200, payload=body),
                ]
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return False
            def get(self, url, **kwargs):
                self.requested.append((url, kwargs))
                return self.responses.pop(0)

        with tempfile.TemporaryDirectory() as directory:
            engine = ArtworkEngine(Path(directory), lambda *args: None)
            session = FakeSession()
            from unittest.mock import patch
            with patch("alice_control.artwork.aiohttp.ClientSession", return_value=session):
                result = asyncio.run(engine._download("https://images.example.com/cover.jpg"))
            self.assertEqual(len(session.requested), 2)
            self.assertTrue(all(not call[1]["allow_redirects"] for call in session.requested))
            self.assertEqual(result, ArtworkEngine._encode_image(body))


if __name__ == "__main__":
    unittest.main()
