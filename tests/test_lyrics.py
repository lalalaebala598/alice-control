import unittest
from unittest.mock import patch

from alice_control import lyrics


class LyricsParsingTests(unittest.TestCase):
    def test_parse_lrc_expands_multiple_timestamps_and_sorts_lines(self):
        result = lyrics.parse_lrc(
            "[ar:Artist]\n[00:04.25]Later line\n[00:01.2][00:02.30]Repeated line\n[00:03.000]Third line"
        )
        self.assertEqual(
            result,
            [
                {"time": 1.2, "text": "Repeated line"},
                {"time": 2.3, "text": "Repeated line"},
                {"time": 3.0, "text": "Third line"},
                {"time": 4.25, "text": "Later line"},
            ],
        )

    def test_plain_lyrics_are_returned_without_fake_timestamps(self):
        result = lyrics._serialize_result({
            "plainLyrics": "First line\n\nSecond line",
            "syncedLyrics": None,
        })
        self.assertTrue(result["ok"])
        self.assertFalse(result["synced"])
        self.assertEqual([line["text"] for line in result["lines"]], ["First line", "Second line"])
        self.assertEqual([line["time"] for line in result["lines"]], [0, 0])

    def test_synced_lyrics_are_preferred_over_plain_lyrics(self):
        result = lyrics._serialize_result({
            "plainLyrics": "Plain version",
            "syncedLyrics": "[00:01.00]Timed version",
        })
        self.assertTrue(result["synced"])
        self.assertEqual(result["lines"], [{"time": 1.0, "text": "Timed version"}])

    def test_instrumental_track_is_reported_without_empty_lyrics(self):
        result = lyrics._serialize_result({"instrumental": True})
        self.assertTrue(result["ok"])
        self.assertTrue(result["instrumental"])
        self.assertEqual(result["lines"], [])

    def test_authenticated_yandex_lyrics_are_preferred_and_parsed(self):
        class FakeTrackLyrics:
            def fetch_lyrics(self):
                return "[00:01.00]From Yandex"
        class FakeClient:
            def tracks_lyrics(self, track_id, format_="TEXT"):
                self.request = (track_id, format_)
                return FakeTrackLyrics()
        client = FakeClient()
        with patch("alice_control.music_library._client", return_value=client), \
             patch("alice_control.music_library._resolve_track_id", return_value="321"):
            result = lyrics.fetch_yandex_lyrics("x-token", "opaque-id", "Yandex Song", "Yandex Artist", "Album", 190)
        self.assertTrue(result["synced"])
        self.assertEqual(result["provider"], "Яндекс Музыка")
        self.assertEqual(result["lines"], [{"time": 1.0, "text": "From Yandex"}])
        self.assertEqual(client.request, ("321", "LRC"))

    def test_yandex_lyrics_fall_back_when_catalog_has_no_lyrics(self):
        class FakeClient:
            def tracks_lyrics(self, track_id, format_="TEXT"):
                return None
        with patch("alice_control.music_library._client", return_value=FakeClient()), \
             patch("alice_control.music_library._resolve_track_id", return_value="322"):
            self.assertIsNone(lyrics.fetch_yandex_lyrics("x-token", "322", "No Lyrics", "Artist", "Album", 190))

    def test_fetch_lyrics_uses_exact_track_lookup(self):
        item = {
            "trackName": "Unique Song 205",
            "artistName": "Test Artist",
            "syncedLyrics": "[00:02.50]Hello",
            "plainLyrics": "Hello",
        }
        with patch.object(lyrics, "_request_json", return_value=item) as request:
            result = lyrics.fetch_lyrics("Unique Song 205", "Test Artist", "Album", 180)
        self.assertTrue(result["synced"])
        self.assertEqual(result["lines"][0]["time"], 2.5)
        request.assert_called_once()
        self.assertEqual(request.call_args.args[0], "get")

    def test_search_fallback_selects_exact_metadata_and_duration(self):
        item = {
            "trackName": "Another Unique Song 205",
            "artistName": "Exact Artist",
            "albumName": "Exact Album",
            "duration": 181,
            "syncedLyrics": "[00:00.00]Start",
        }
        with patch.object(lyrics, "_request_json", side_effect=[None, [item]]) as request:
            result = lyrics.fetch_lyrics("Another Unique Song 205", "Exact Artist", "Exact Album", 180)
        self.assertTrue(result["ok"])
        self.assertEqual(request.call_count, 2)
        self.assertEqual(result["lines"][0]["text"], "Start")


if __name__ == "__main__":
    unittest.main()
