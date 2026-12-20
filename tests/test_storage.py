import json
import tempfile
import unittest
from pathlib import Path

from alice_control.storage import DEFAULT_PREFERENCES, load_preferences, normalize_preferences, save_preferences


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
