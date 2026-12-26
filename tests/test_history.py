"""Tests for the backend-owned listening history pipeline."""
import json
import tempfile
import threading
import unittest
from unittest.mock import patch
from pathlib import Path

from alice_control.listening_history import ListeningHistoryStore


class ListeningHistoryTests(unittest.TestCase):
    def test_records_new_station_track_and_reads_it_back(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ListeningHistoryStore(Path(directory) / "nested" / "history.json")
            record = store.record_station_state("device-1", "Station", {
                "title": "Track", "artist": "Artist", "album": "Album",
                "track_id": "track-1", "duration": 215,
            })
            self.assertIsNotNone(record)
            self.assertEqual(store.list(), [record])
            self.assertTrue(record["playedAt"])

    def test_same_track_snapshots_are_deduplicated_per_station(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ListeningHistoryStore(Path(directory) / "history.json")
            state = {"title": "Track", "artist": "Artist", "track_id": "42"}
            first = store.record_station_state("device-1", "Station", state)
            second = store.record_station_state("device-1", "Station", state)
            self.assertIsNotNone(first)
            self.assertIsNone(second)
            self.assertEqual(len(store.list()), 1)

    def test_same_track_on_two_stations_is_recorded_twice(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ListeningHistoryStore(Path(directory) / "history.json")
            state = {"title": "Track", "artist": "Artist", "track_id": "42"}
            store.record_station_state("device-1", "Station 1", state)
            store.record_station_state("device-2", "Station 2", state)
            self.assertEqual(len(store.list()), 2)

    def test_track_transition_and_switching_back_are_recorded(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ListeningHistoryStore(Path(directory) / "history.json")
            first = {"title": "First", "artist": "Artist"}
            second = {"title": "Second", "artist": "Artist"}
            store.record_station_state("device-1", "Station", first)
            store.record_station_state("device-1", "Station", second)
            store.record_station_state("device-1", "Station", first)
            self.assertEqual([x["title"] for x in store.list()], ["First", "Second", "First"])

    def test_caps_history_at_500_items(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.json"
            seed = [
                {
                    "title": f"Track {index}", "artist": "Artist", "album": "",
                    "trackKey": f"track-{index}", "deviceKey": "device-1",
                    "station": "Station", "playedAt": "2026-01-01T00:00:00+00:00",
                    "duration": 0,
                }
                for index in range(500)
            ]
            path.write_text(json.dumps(seed), encoding="utf-8")
            store = ListeningHistoryStore(path)
            store.record_station_state("device-1", "Station", {"title": "Newest"})
            self.assertEqual(len(store.list()), 500)
            self.assertEqual(store.list()[0]["title"], "Newest")

    def test_concurrent_writes_do_not_lose_records(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ListeningHistoryStore(Path(directory) / "history.json")
            threads = [
                threading.Thread(target=store.record_station_state, args=(
                    "device-1", "Station", {"title": f"Track {index}", "artist": "Artist"}
                ))
                for index in range(30)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(len(store.list()), 30)

    def test_clear_history_writes_empty_array(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.json"
            store = ListeningHistoryStore(path)
            store.record_station_state("device-1", "Station", {"title": "Track"})
            store.clear()
            self.assertEqual(store.list(), [])
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), [])

    def test_empty_or_invalid_track_state_is_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ListeningHistoryStore(Path(directory) / "history.json")
            self.assertIsNone(store.record_station_state("device-1", "Station", {}))
            self.assertIsNone(store.record_station_state("device-1", "Station", {"title": "  "}))
            self.assertFalse(store.path.exists())


if __name__ == "__main__":
    unittest.main()


    def test_preserves_legacy_history_during_default_store_migration(self):
        from alice_control import listening_history
        with tempfile.TemporaryDirectory() as directory:
            legacy = Path(directory) / "listening_history.json"
            current = Path(directory) / "listening_history_v2.json"
            legacy.write_text(json.dumps([{
                "title": "Old Track", "artist": "Old Artist", "album": "Old Album",
                "trackKey": "old-key", "deviceKey": "station", "station": "Station",
                "playedAt": "2026-01-01T00:00:00+00:00", "duration": 180
            }]), encoding="utf-8")
            with patch.object(listening_history, "HISTORY_FILE", current), patch.object(listening_history, "LEGACY_HISTORY_FILE", legacy):
                store = ListeningHistoryStore()
            self.assertEqual(store.list()[0]["title"], "Old Track")
            self.assertTrue(legacy.exists(), "migration must keep the original as a recovery copy")

    def test_persists_catalog_track_id_for_artwork_lookup(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ListeningHistoryStore(Path(directory) / "history.json")
            record = store.record_station_state("device-1", "Station", {
                "title": "Track", "artist": "Artist", "track_id": "123:456"
            })
            self.assertEqual(record["trackId"], "123:456")
            self.assertEqual(store.list()[0]["trackId"], "123:456")
