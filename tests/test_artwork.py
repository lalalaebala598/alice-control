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


if __name__ == "__main__":
    unittest.main()
