"""Tests for local listening-history persistence, concurrency and deduplication."""

import json
import tempfile
import threading
import unittest
from pathlib import Path

from alice_control.history import add_listening_history, clear_listening_history, get_listening_history


class ListeningHistoryTests(unittest.TestCase):
    def test_records_track_and_reads_it_back(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nested" / "history.json"
            record = add_listening_history({
                "title": "Track", "artist": "Artist", "album": "Album",
                "trackKey": "track|artist|album", "station": "Station", "duration": 215,
            }, path)
            self.assertEqual(get_listening_history(path), [record])
            self.assertEqual(record["title"], "Track")
            self.assertTrue(record["playedAt"])

    def test_missing_artist_and_station_are_kept_with_safe_labels(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.json"
            record = add_listening_history({"title": "Track"}, path)
            self.assertEqual(record["artist"], "Неизвестный исполнитель")
            self.assertEqual(record["station"], "Неизвестное устройство")
            self.assertEqual(get_listening_history(path), [record])

    def test_caps_history_at_500_items(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.json"
            for index in range(505):
                add_listening_history({
                    "title": f"Track {index}", "artist": "Artist",
                    "trackKey": f"track-{index}", "station": "Station",
                }, path)
            items = get_listening_history(path)
            self.assertEqual(len(items), 500)
            self.assertEqual(items[0]["title"], "Track 504")

    def test_concurrent_writes_do_not_lose_records(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.json"
            threads = [
                threading.Thread(target=add_listening_history, args=({
                    "title": f"Track {index}", "artist": "Artist",
                    "trackKey": f"track-{index}", "station": "Station",
                }, path))
                for index in range(30)
            ]
            for thread in threads: thread.start()
            for thread in threads: thread.join()
            self.assertEqual(len(get_listening_history(path)), 30)

    def test_clear_history_writes_empty_list(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.json"
            add_listening_history({"title": "Track"}, path)
            clear_listening_history(path)
            self.assertEqual(get_listening_history(path), [])
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), [])

    def test_invalid_records_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.json"
            with self.assertRaises(ValueError):
                add_listening_history({"title": ""}, path)
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
