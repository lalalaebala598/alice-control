import unittest

from alice_control.devices import guess_station_model
from alice_control.state import _cover_url, extract_deezer_cover, extract_handler_cover, extract_itunes_album_cover, extract_itunes_cover, extract_musicbrainz_recording_id, extract_musicbrainz_release_id, extract_search_cover, extract_state, is_allowed_cover_host, normalize_volume


class VolumeNormalizationTests(unittest.TestCase):
    def test_percent_values_are_not_multiplied(self):
        expected = {0: 0, 1: 1, 5: 5, 10: 10, 15: 15, 20: 20, 25: 25, 30: 30, 50: 50, 75: 75, 100: 100}
        for raw, percent in expected.items():
            with self.subTest(raw=raw):
                self.assertEqual(normalize_volume(raw), percent)

    def test_fractional_protocol_values_become_percent(self):
        self.assertEqual(normalize_volume(0.05), 5)
        self.assertEqual(normalize_volume(0.1), 10)
        self.assertEqual(normalize_volume(0.5), 50)
        self.assertEqual(normalize_volume(1.0), 100)

    def test_invalid_values_stay_unknown(self):
        for raw in (None, True, "", -1, 101, "quiet"):
            with self.subTest(raw=raw):
                self.assertIsNone(normalize_volume(raw))


class StateExtractionTests(unittest.TestCase):
    def setUp(self):
        self.device = {"device_id": "device-1", "ip": "192.168.1.50", "model": "Яндекс Станция Миди"}

    def test_nested_state_and_cover_url(self):
        state = extract_state({
            "payload": {"state": {"playing": True, "playerState": {
                "title": "Композиция", "artist": ["Группа", {"name": "Гость"}],
                "extra": {"coverURI": "//avatars.yandex.net/get-music-content/abc/%%"},
                "volume": 0.45, "hasPause": True, "duration": 201, "progress": 32, "hasProgressBar": True,
            }}}
        }, self.device)
        self.assertEqual(state["title"], "Композиция")
        self.assertEqual(state["artist"], "Группа, Гость")
        self.assertEqual(state["cover"], "https://avatars.yandex.net/get-music-content/abc/600x600")
        self.assertEqual(state["volume"], 45)
        self.assertTrue(state["playing"])
        self.assertEqual(state["duration"], 201)
        self.assertEqual(state["position"], 32)
        self.assertTrue(state["seekable"])

    def test_cover_can_be_found_inside_firmware_artwork_arrays(self):
        state = extract_state({"state": {"playerState": {
            "title": "Композиция",
            "metadata": {"artwork": [{"variants": [{"url": "//avatars.yandex.net/get-music-content/id/%%"}]}]},
        }}}, self.device)
        self.assertEqual(state["cover"], "https://avatars.yandex.net/get-music-content/id/600x600")

    def test_cover_urls_accept_yandex_image_subdomains_only(self):
        self.assertEqual(
            _cover_url("//avatars.mds.yandex.net/get-music-content/id/%%"),
            "https://avatars.mds.yandex.net/get-music-content/id/600x600",
        )
        self.assertEqual(_cover_url("http://music.yandex.ru/album/1/cover"), "https://music.yandex.ru/album/1/cover")
        self.assertIsNone(_cover_url("https://example.com/cover.jpg"))

    def test_has_pause_is_not_a_playback_status(self):
        state = extract_state({"state": {"playerState": {"hasPause": True, "title": "Композиция"}}}, self.device)
        self.assertIsNone(state["playing"])

    def test_glagol_progress_is_measured_in_seconds(self):
        state = extract_state({"state": {"playerState": {
            "duration": 240, "progress": 75, "hasProgressBar": True,
        }}}, self.device)
        self.assertEqual(state["position"], 75)
        self.assertTrue(state["seekable"])

    def test_seek_is_only_offered_when_station_confirms_progress_bar(self):
        state = extract_state({"state": {"playerState": {"duration": 240, "progress": 75}}}, self.device)
        self.assertFalse(state["seekable"])
        state = extract_state({"state": {"playerState": {
            "duration": 240, "progress": 75, "hasProgressBar": False,
        }}}, self.device)
        self.assertFalse(state["seekable"])

    def test_known_platforms_have_a_retail_model(self):
        self.assertEqual(guess_station_model("cucumber"), "Яндекс Станция Миди")
        self.assertEqual(guess_station_model("yandexmidi"), "Яндекс Станция 2")
        self.assertEqual(guess_station_model("plum"), "Яндекс Станция Лайт 2")
        self.assertEqual(guess_station_model("bergamot"), "Яндекс Станция Мини 3")
        self.assertEqual(guess_station_model("pickle"), "Яндекс Станция Мини 3 Про")
        self.assertEqual(guess_station_model("orion"), "Яндекс Станция 3")
        self.assertEqual(guess_station_model("chiron"), "Яндекс Станция Дуо Макс")
        self.assertEqual(guess_station_model("mango"), "Яндекс Станция Стрит")
        self.assertEqual(guess_station_model("future_device"), "Яндекс Станция")

    def test_timer_remains_unknown_when_station_does_not_send_it(self):
        state = extract_state({"state": {"aliceState": "IDLE", "playerState": None}}, self.device)
        self.assertIsNone(state["timer_active"])

    def test_unknown_playback_is_not_reported_as_stopped(self):
        state = extract_state({"state": {"volume": 5}}, self.device)
        self.assertIsNone(state["playing"])
        self.assertEqual(state["volume"], 5)


    def test_string_transport_state_is_normalized(self):
        playing = extract_state({"state": {"playerState": {"playerState": "PLAYING", "title": "Композиция"}}}, self.device)
        paused = extract_state({"state": {"playerState": {"playerState": "PAUSED", "title": "Композиция"}}}, self.device)
        self.assertTrue(playing["playing"])
        self.assertFalse(paused["playing"])

    def test_top_level_string_player_state_is_normalized(self):
        playing = extract_state({"state": {"playerState": "PLAYING", "title": "Композиция"}}, self.device)
        self.assertTrue(playing["playing"])

    def test_non_state_payload_is_ignored(self):
        self.assertIsNone(extract_state({"status": "ok"}, self.device))


if __name__ == "__main__":
    unittest.main()


class ArtistMetadataNormalizationTests(unittest.TestCase):
    def test_artist_subtitle_with_bullet_separators_matches_individual_artists(self):
        from alice_control.state import _artist_names
        self.assertEqual(_artist_names("OG Buda • MAYOT"), {"og buda", "mayot"})
        self.assertEqual(_artist_names("OG Buda · MAYOT"), {"og buda", "mayot"})


class SearchArtworkTests(unittest.TestCase):
    def test_exact_track_and_artist_match_returns_album_cover(self):
        payload = {"result": {"tracks": {"results": [
            {"title": "Dreaming of You", "artists": [{"name": "Cigarettes After Sex"}],
             "albums": [{"coverUri": "avatars.yandex.net/get-music-content/abc/%%"}]}
        ]}}}
        self.assertEqual(
            extract_search_cover(payload, "Dreaming of You", "Cigarettes After Sex"),
            "https://avatars.yandex.net/get-music-content/abc/600x600",
        )

    def test_does_not_use_cover_from_wrong_artist(self):
        payload = {"result": {"tracks": {"results": [
            {"title": "Dreaming of You", "artists": [{"name": "Another Artist"}],
             "albums": [{"coverUri": "avatars.yandex.net/get-music-content/wrong/%%"}]}
        ]}}}
        self.assertIsNone(extract_search_cover(payload, "Dreaming of You", "Cigarettes After Sex"))

    def test_accepts_track_level_cover_when_album_is_missing(self):
        payload = {"result": {"tracks": {"results": [
            {"title": "Dreaming of You", "artists": [{"name": "Cigarettes After Sex"}],
             "coverUri": "avatars.mds.yandex.net/get-music-content/abc/%%"}
        ]}}}
        self.assertEqual(
            extract_search_cover(payload, "Dreaming of You", "Cigarettes After Sex"),
            "https://avatars.mds.yandex.net/get-music-content/abc/600x600",
        )


class YandexWebHandlerArtworkTests(unittest.TestCase):
    def test_handler_shape_returns_album_artwork(self):
        payload = {"tracks": {"items": [
            {"type": "music", "title": "Непара",
             "artists": [{"name": "OG Buda"}],
             "albums": [{"coverUri": "avatars.mds.yandex.net/get-music-content/test/%%"}]}
        ]}}
        self.assertEqual(
            extract_handler_cover(payload, "Непара", "OG Buda"),
            "https://avatars.mds.yandex.net/get-music-content/test/600x600",
        )

    def test_handler_rejects_wrong_artist(self):
        payload = {"tracks": {"items": [
            {"type": "music", "title": "Непара",
             "artists": [{"name": "Other Artist"}],
             "albums": [{"coverUri": "avatars.mds.yandex.net/get-music-content/wrong/%%"}]}
        ]}}
        self.assertIsNone(extract_handler_cover(payload, "Непара", "OG Buda"))


class ITunesArtworkTests(unittest.TestCase):
    def test_exact_title_and_artist_returns_artwork(self):
        payload = {"results": [
            {"trackName": "В Горах", "artistName": "OG Buda",
             "artworkUrl100": "https://is1-ssl.mzstatic.com/image/thumb/Music/test/100x100bb.jpg"}
        ]}
        self.assertEqual(
            extract_itunes_cover(payload, "В Горах", "OG Buda"),
            "https://is1-ssl.mzstatic.com/image/thumb/Music/test/600x600bb.jpg",
        )

    def test_rejects_wrong_artist(self):
        payload = {"results": [
            {"trackName": "В Горах", "artistName": "Other Artist",
             "artworkUrl100": "https://is1-ssl.mzstatic.com/image/thumb/Music/test/100x100bb.jpg"}
        ]}
        self.assertIsNone(extract_itunes_cover(payload, "В Горах", "OG Buda"))

    def test_accepts_yo_normalization(self):
        payload = {"results": [
            {"trackName": "Всё равно", "artistName": "4n Way",
             "artworkUrl100": "https://is1-ssl.mzstatic.com/image/thumb/Music/test/100x100bb.jpg"}
        ]}
        self.assertIsNotNone(extract_itunes_cover(payload, "Всё равно", "4n Way"))


class DeezerArtworkTests(unittest.TestCase):
    def test_exact_track_and_artist_returns_album_cover(self):
        payload = {"data": [{
            "title": "В Горах",
            "artist": {"name": "OG Buda"},
            "album": {"cover_xl": "https://cdn-images.dzcdn.net/images/cover/test/1000x1000-000000-00-0-0.jpg"}
        }]}
        self.assertEqual(
            extract_deezer_cover(payload, "В Горах", "OG Buda"),
            "https://cdn-images.dzcdn.net/images/cover/test/1000x1000-000000-00-0-0.jpg",
        )

    def test_rejects_unrelated_artist(self):
        payload = {"data": [{
            "title": "В Горах",
            "artist": {"name": "Other Artist"},
            "album": {"cover_xl": "https://cdn-images.dzcdn.net/images/cover/test.jpg"}
        }]}
        self.assertIsNone(extract_deezer_cover(payload, "В Горах", "OG Buda"))


class MusicBrainzArtworkTests(unittest.TestCase):
    def test_recording_id_requires_matching_title_and_artist(self):
        payload = {"recordings": [
            {"id": "recording-good", "title": "В Горах",
             "artist-credit": [{"name": "OG Buda", "artist": {"name": "OG Buda"}}]},
            {"id": "recording-wrong", "title": "В Горах",
             "artist-credit": [{"name": "Other Artist", "artist": {"name": "Other Artist"}}]},
        ]}
        self.assertEqual(extract_musicbrainz_recording_id(payload, "В Горах", "OG Buda"), "recording-good")

    def test_release_id_prefers_matching_album_and_artist(self):
        payload = {"releases": [
            {"id": "release-wrong", "title": "Other Album",
             "artist-credit": [{"name": "OG Buda", "artist": {"name": "OG Buda"}}]},
            {"id": "release-good", "title": "В Горах",
             "artist-credit": [{"name": "OG Buda", "artist": {"name": "OG Buda"}}]},
        ]}
        self.assertEqual(extract_musicbrainz_release_id(payload, "В Горах", "OG Buda"), "release-good")

    def test_release_id_rejects_unrelated_artist(self):
        payload = {"releases": [
            {"id": "release-wrong", "title": "В Горах",
             "artist-credit": [{"name": "Other Artist", "artist": {"name": "Other Artist"}}]},
        ]}
        self.assertIsNone(extract_musicbrainz_release_id(payload, "В Горах", "OG Buda"))


class ITunesAlbumArtworkTests(unittest.TestCase):
    def test_album_search_returns_matching_collection_cover(self):
        payload = {"results": [
            {"collectionName": "Ночной альбом", "artistName": "OG Buda",
             "artworkUrl100": "https://is1-ssl.mzstatic.com/image/thumb/Music/test/100x100bb.jpg"},
        ]}
        self.assertEqual(
            extract_itunes_album_cover(payload, "Ночной альбом", "OG Buda"),
            "https://is1-ssl.mzstatic.com/image/thumb/Music/test/600x600bb.jpg",
        )



class CoverCdnValidationTests(unittest.TestCase):
    def test_all_supported_catalog_cdns_are_allowed(self):
        for host in (
            "avatars.mds.yandex.net",
            "storage.yandex.net",
            "is1-ssl.mzstatic.com",
            "cdn-images.dzcdn.net",
            "coverartarchive.org",
            "ia800107.us.archive.org",
        ):
            with self.subTest(host=host):
                self.assertTrue(is_allowed_cover_host(host))

    def test_untrusted_and_lookalike_hosts_are_rejected(self):
        for host in (
            "example.com",
            "dzcdn.net.attacker.example",
            "notyandex.net",
            "coverartarchive.org.attacker.example",
            "",
        ):
            with self.subTest(host=host):
                self.assertFalse(is_allowed_cover_host(host))


class ArtworkMatchingRegressionTests(unittest.TestCase):
    def test_yandex_match_ignores_punctuation_and_case(self):
        payload = {"result": {"tracks": {"results": [
            {"title": "Стать звездой!", "artists": [{"name": "4N WAY"}],
             "albums": [{"coverUri": "avatars.mds.yandex.net/get-music-content/star/%%"}]}
        ]}}}
        self.assertEqual(
            extract_search_cover(payload, "Стать Звездой", "4n Way"),
            "https://avatars.mds.yandex.net/get-music-content/star/600x600",
        )

    def test_yandex_match_accepts_featured_artist_string(self):
        payload = {"result": {"tracks": {"results": [
            {"title": "Или Нет + Всё Равно", "artists": [{"name": "4n Way"}],
             "albums": [{"coverUri": "avatars.mds.yandex.net/get-music-content/feat/%%"}]}
        ]}}}
        self.assertIsNotNone(
            extract_search_cover(payload, "Или Нет + Всё Равно", "4n Way, Guest Artist")
        )

    def test_deezer_search_result_can_match_title_with_version_suffix(self):
        payload = {"data": [{
            "title": "В Горах (Album Version)",
            "artist": {"name": "OG Buda"},
            "album": {"cover_xl": "https://cdn-images.dzcdn.net/images/cover/version.jpg"}
        }]}
        self.assertEqual(
            extract_deezer_cover(payload, "В Горах", "OG Buda"),
            "https://cdn-images.dzcdn.net/images/cover/version.jpg",
        )


    def test_billie_jean_deezer_artwork_matches_michael_jackson(self):
        payload = {"data": [{
            "title": "Billie Jean",
            "artist": {"name": "Michael Jackson"},
            "album": {"cover_xl": "https://cdn-images.dzcdn.net/images/cover/billie-jean.jpg"},
        }]}
        self.assertEqual(
            extract_deezer_cover(payload, "Billie Jean", "Michael Jackson"),
            "https://cdn-images.dzcdn.net/images/cover/billie-jean.jpg",
        )


class CoverMatchPrecisionTests(unittest.TestCase):
    def test_yandex_rejects_a_remix_when_original_was_requested(self):
        payload = {"result": {"tracks": {"results": [
            {"title": "В Горах (Remix)", "durationMs": 210000,
             "artists": [{"name": "OG Buda"}],
             "albums": [{"title": "Remix EP", "coverUri": "avatars.mds.yandex.net/remix/%%"}]},
        ]}}}
        self.assertIsNone(extract_search_cover(payload, "В Горах", "OG Buda", "ОПГ Сити"))

    def test_yandex_prefers_the_requested_version_and_album(self):
        payload = {"result": {"tracks": {"results": [
            {"title": "В Горах (Remix)", "durationMs": 210000,
             "artists": [{"name": "OG Buda"}],
             "albums": [{"title": "Remix EP", "coverUri": "avatars.mds.yandex.net/remix/%%"}]},
            {"title": "В Горах", "durationMs": 198000,
             "artists": [{"name": "OG Buda"}],
             "albums": [{"title": "ОПГ Сити", "coverUri": "avatars.mds.yandex.net/original/%%"}]},
        ]}}}
        self.assertEqual(
            extract_search_cover(payload, "В Горах", "OG Buda", "ОПГ Сити", 198),
            "https://avatars.mds.yandex.net/original/600x600",
        )

    def test_yandex_rejects_duration_mismatch(self):
        payload = {"result": {"tracks": {"results": [
            {"title": "В Горах", "durationMs": 260000,
             "artists": [{"name": "OG Buda"}],
             "albums": [{"title": "ОПГ Сити", "coverUri": "avatars.mds.yandex.net/wrong/%%"}]},
        ]}}}
        self.assertIsNone(extract_search_cover(payload, "В Горах", "OG Buda", "ОПГ Сити", 198))


class TrackVersionMetadataTests(unittest.TestCase):
    def test_station_version_metadata_is_exposed(self):
        state = extract_state({"state": {"playerState": {
            "title": "Track", "artist": "Artist", "version": "Remastered 2024",
            "duration": 215, "extra": {"coverUri": "avatars.mds.yandex.net/test/%%"},
        }}}, {"device_id": "device-1", "ip": "192.168.1.50"})
        self.assertEqual(state["version"], "Remastered 2024")
        self.assertEqual(state["duration"], 215)


class DeezerVersionPrecisionTests(unittest.TestCase):
    def test_final_fallback_does_not_replace_original_with_remix(self):
        payload = {"data": [{
            "title": "В Горах (Remix)", "duration": 210,
            "artist": {"name": "OG Buda"},
            "album": {"title": "Remix EP", "cover_xl": "https://cdn-images.dzcdn.net/remix.jpg"},
        }]}
        self.assertIsNone(extract_deezer_cover(payload, "В Горах", "OG Buda", "ОПГ Сити", 198))
