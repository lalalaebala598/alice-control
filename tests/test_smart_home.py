import unittest
from unittest.mock import patch

from alice_control import smart_home


class SmartHomeHelpersTests(unittest.TestCase):
    def test_pkce_challenge_is_url_safe_sha256(self):
        verifier, challenge = smart_home._pkce_pair()
        self.assertGreaterEqual(len(verifier), 43)
        self.assertNotIn("=", challenge)
        self.assertNotIn("+", challenge)
        self.assertNotIn("/", challenge)

    def test_refresh_access_token_sends_refresh_grant(self):
        class FakeResponse:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, size): return b'{"access_token":"new-access","refresh_token":"new-refresh","expires_in":7200}'
        with patch.object(smart_home.urllib.request, "urlopen", return_value=FakeResponse()) as urlopen:
            result = smart_home.refresh_access_token("old-refresh", "client-id")
        self.assertEqual(result["access_token"], "new-access")
        self.assertEqual(result["refresh_token"], "new-refresh")
        request = urlopen.call_args.args[0]
        self.assertIn(b"grant_type=refresh_token", request.data)
        self.assertIn(b"refresh_token=old-refresh", request.data)

    def test_get_home_normalizes_missing_collections(self):
        with patch.object(smart_home, "_json_request", return_value={"status": "ok"}):
            result = smart_home.get_home("token")
        self.assertEqual(result["rooms"], [])
        self.assertEqual(result["devices"], [])
        self.assertEqual(result["scenarios"], [])

    def test_control_rejects_unknown_device(self):
        with self.assertRaises(smart_home.SmartHomeError):
            smart_home.control_device("token", "missing", "devices.capabilities.on_off",
                                      {"on": True}, {"devices": []})

    def test_control_rejects_unknown_capability(self):
        home = {"devices": [{"id": "lamp", "capabilities": []}]}
        with self.assertRaises(smart_home.SmartHomeError):
            smart_home.control_device("token", "lamp", "devices.capabilities.on_off",
                                      {"on": True}, home)

    def test_scenario_must_exist_in_loaded_home(self):
        with self.assertRaises(smart_home.SmartHomeError):
            smart_home.run_scenario("token", "missing", {"scenarios": []})


if __name__ == "__main__":
    unittest.main()
