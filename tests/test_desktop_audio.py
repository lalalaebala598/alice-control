import unittest
from unittest.mock import patch

from alice_control import desktop_audio


class FakeDownloadInfo:
    bitrate_in_kbps = 192
    codec = "mp3"
    preview = False
    def get_direct_link(self):
        return "https://stream.example.test/audio.mp3"


class FakeTrack:
    title = "Night Drive"
    artists = [{"name": "Jazeverse"}]
    albums = [{"title": "After Hours"}]
    def get_download_info(self, codec, bitrate_in_kbps):
        self.codec = codec
        self.bitrate = bitrate_in_kbps
        return [FakeDownloadInfo()]


class FakeClient:
    def tracks(self, ids):
        self.ids = ids
        return [FakeTrack()]
    def tracks_download_info(self, track_id, get_direct_links=False):
        self.download_track_id = track_id
        return [FakeDownloadInfo()]


class DesktopAudioTests(unittest.TestCase):
    def test_position_advances_while_stream_is_resolved(self):
        self.assertEqual(desktop_audio.advance_playback_position(35, 10.0, True, now=13.8), 38)

    def test_paused_position_does_not_advance(self):
        self.assertEqual(desktop_audio.advance_playback_position(35, 10.0, False, now=13.8), 35)

    def test_seek_target_is_clamped_inside_media_duration(self):
        self.assertEqual(desktop_audio.clamp_seek_position(35000, 36000), 35000)
        self.assertEqual(desktop_audio.clamp_seek_position(40000, 36000), 35750)
        self.assertEqual(desktop_audio.clamp_seek_position(-100, 36000), 0)

    def test_resolves_exact_track_and_returns_https_stream(self):
        client = FakeClient()
        with patch.object(desktop_audio, "_client", return_value=client), \
             patch.object(desktop_audio, "_resolve_track_id", return_value="321"):
            result = desktop_audio.resolve_track_stream("token", "321", "Night Drive", "Jazeverse")
        self.assertEqual(result["url"], "https://stream.example.test/audio.mp3")
        self.assertEqual(result["trackId"], "321")
        self.assertEqual(result["title"], "Night Drive")
        self.assertEqual(result["artist"], "Jazeverse")
        self.assertEqual(client.ids, ["321"])
        self.assertEqual(client.download_track_id, "321")

    def test_rejects_missing_authentication(self):
        with self.assertRaises(desktop_audio.MusicLibraryError):
            desktop_audio.resolve_track_stream("", "321", "Night Drive", "Jazeverse")

    def test_preserves_album_id_in_composite_track_id(self):
        client = FakeClient()
        with patch.object(desktop_audio, "_client", return_value=client):
            result = desktop_audio.resolve_track_stream("token", "321:654", "Night Drive", "Jazeverse")
        self.assertEqual(result["trackId"], "321:654")
        self.assertEqual(client.download_track_id, "321:654")

    def test_rejects_non_https_stream_url(self):
        class UnsafeInfo(FakeDownloadInfo):
            def get_direct_link(self):
                return "http://insecure.example.test/audio.mp3"
        class UnsafeTrack(FakeTrack):
            def get_download_info(self, codec, bitrate_in_kbps):
                return [UnsafeInfo()]
        class UnsafeClient(FakeClient):
            def tracks(self, ids):
                return [UnsafeTrack()]
            def tracks_download_info(self, track_id, get_direct_links=False):
                return [UnsafeInfo()]
        with patch.object(desktop_audio, "_client", return_value=UnsafeClient()), \
             patch.object(desktop_audio, "_resolve_track_id", return_value="321"):
            with self.assertRaises(desktop_audio.MusicLibraryError):
                desktop_audio.resolve_track_stream("token", "321", "Night Drive", "Jazeverse")


if __name__ == "__main__":
    unittest.main()
