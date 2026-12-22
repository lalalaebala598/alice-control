import json
import tempfile
import unittest
from pathlib import Path

from alice_control.storage import DEFAULT_PREFERENCES, clear_cache, directory_size, load_preferences, normalize_preferences, save_preferences


class PreferencesTests(unittest.TestCase):
    def test_defaults_are_safe_and_normalized(self):
        self.assertEqual(normalize_preferences({"graphics": "ultra", "animations": "yes", "token": "ignored"}), DEFAULT_PREFERENCES)
        self.assertEqual(normalize_preferences({"graphics": ["high"]}), DEFAULT_PREFERENCES)

    def test_preferences_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings" / "app_preferences.json"
            selected = {"animations": False, "graphics": "high", "notifications": False, "show3DStage": False, "theme": "light"}
            self.assertEqual(save_preferences(selected, path), selected)
            self.assertEqual(load_preferences(path), selected)
            self.assertNotIn("token", json.loads(path.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()


class ListeningHistoryTests(unittest.TestCase):
    def test_history_is_persisted_newest_first_and_deduplicates_consecutive_polling(self):
        from alice_control.history import add_listening_history, get_listening_history
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"history.json"
            first={"title":"Song A","artist":"Artist","trackKey":"a","station":"Mini"}
            add_listening_history(first,path);add_listening_history(first,path)
            add_listening_history({**first,"title":"Song B","trackKey":"b"},path)
            self.assertEqual([item["title"] for item in get_listening_history(path)],["Song B","Song A"])
    def test_history_rejects_empty_metadata(self):
        from alice_control.history import add_listening_history
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):add_listening_history({"title":"","artist":"x"},Path(directory)/"history.json")



class CacheManagementTests(unittest.TestCase):
    def test_size_counts_all_nested_cache_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "cache"
            (root / "covers").mkdir(parents=True)
            (root / "music-library").mkdir()
            (root / "covers" / "cover.b64").write_bytes(b"12345")
            (root / "music-library" / "library.json").write_bytes(b"1234567")
            self.assertEqual(directory_size(root), 12)

    def test_clear_cache_removes_nested_caches_but_preserves_user_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "Alice Control"
            cache = root / "cache"
            (cache / "covers").mkdir(parents=True)
            (cache / "music-library").mkdir()
            (cache / "covers" / "cover.b64").write_bytes(b"cover")
            (cache / "music-library" / "library.json").write_text("{}", encoding="utf-8")
            preferences = root / "app_preferences.json"
            profiles = root / "device_profiles.json"
            preferences.write_text('{"theme":"dark"}', encoding="utf-8")
            profiles.write_text('{"station":{"color":"black"}}', encoding="utf-8")

            clear_cache(cache)

            self.assertEqual(list(cache.iterdir()), [])
            self.assertEqual(preferences.read_text(encoding="utf-8"), '{"theme":"dark"}')
            self.assertEqual(profiles.read_text(encoding="utf-8"), '{"station":{"color":"black"}}')

    def test_missing_cache_is_a_safe_noop(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "missing-cache"
            clear_cache(cache)
            self.assertEqual(directory_size(cache), 0)



class StorageAccountingTests(unittest.TestCase):
    def test_directory_size_can_exclude_cache_without_double_counting(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "Alice Control"
            cache = root / "cache"
            cache.mkdir(parents=True)
            (root / "app_preferences.json").write_bytes(b"prefs")
            (root / "device_profiles.json").write_bytes(b"profiles")
            (cache / "cover.bin").write_bytes(b"1234567")
            self.assertEqual(directory_size(root), 19)
            self.assertEqual(directory_size(root, exclude=(cache,)), 12)
            self.assertEqual(directory_size(cache), 7)

    def test_directory_size_skips_directory_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "app"
            outside = Path(directory) / "outside"
            root.mkdir()
            outside.mkdir()
            (outside / "large.bin").write_bytes(b"x" * 100)
            (root / "normal.bin").write_bytes(b"abc")
            try:
                (root / "linked").symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("Directory symlinks are unavailable on this system")
            self.assertEqual(directory_size(root), 3)
