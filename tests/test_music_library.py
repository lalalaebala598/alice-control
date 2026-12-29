import unittest
import urllib.error
import tempfile
from pathlib import Path
from unittest.mock import patch

from alice_control import music_library


class FakeClient:
    def __init__(self):
        self.calls = []
        self.account_uid = 42
        self.me = {"account": {"uid": 42}}
        self.liked_ids = set()
        self.disliked_ids = set()

    def search(self, query, type_):
        return {"tracks": {"results": [
            {"id": 123, "title": "Track", "artists": [{"name": "Artist"}],
             "albums": [{"title": "Album"}]}
        ]}}

    def users_likes_tracks(self, user_id=None, if_modified_since_revision=0):
        return [{"id": item, "title": "Track", "artists": [{"name": "Artist"}]} for item in self.liked_ids]

    def users_dislikes_tracks(self, user_id=None, if_modified_since_revision=0):
        return [{"id": item, "title": "Track", "artists": [{"name": "Artist"}]} for item in self.disliked_ids]

    def users_likes_tracks_add(self, track_id, user_id=None):
        self.calls.append(("like_add", track_id, user_id))
        self.liked_ids.add(str(track_id)); self.disliked_ids.discard(str(track_id)); return True

    def users_likes_tracks_remove(self, track_id, user_id=None):
        self.calls.append(("like_remove", track_id, user_id))
        self.liked_ids.discard(str(track_id)); return True

    def users_dislikes_tracks_add(self, track_id, user_id=None):
        self.calls.append(("dislike_add", track_id, user_id))
        self.disliked_ids.add(str(track_id)); self.liked_ids.discard(str(track_id)); return True

    def users_dislikes_tracks_remove(self, track_id, user_id=None):
        self.calls.append(("dislike_remove", track_id, user_id))
        self.disliked_ids.discard(str(track_id)); return True


class MusicLibraryAuthTests(unittest.TestCase):
    def test_expired_token_is_classified_as_auth_error(self):
        error = urllib.error.HTTPError("https://oauth.mobile.yandex.net/1/token", 401, "Unauthorized", {}, None)
        with patch.object(music_library.urllib.request, "urlopen", side_effect=error):
            with self.assertRaises(music_library.MusicAuthError):
                music_library._music_oauth_token("expired-token")

    def test_temporary_http_error_is_not_classified_as_auth_error(self):
        error = urllib.error.HTTPError("https://oauth.mobile.yandex.net/1/token", 503, "Unavailable", {}, None)
        with patch.object(music_library.urllib.request, "urlopen", side_effect=error):
            with self.assertRaises(music_library.MusicLibraryError) as caught:
                music_library._music_oauth_token("saved-token")
            self.assertNotIsInstance(caught.exception, music_library.MusicAuthError)

    def test_validate_x_token_uses_real_client_initialization(self):
        with patch.object(music_library, "_client", return_value=object()) as client:
            self.assertTrue(music_library.validate_x_token("valid-x-token"))
            client.assert_called_once_with("valid-x-token")

    def test_validate_x_token_rejects_empty_token(self):
        with self.assertRaises(music_library.MusicLibraryError):
            music_library.validate_x_token("")


class MusicLibrarySerializationTests(unittest.TestCase):
    def test_album_cover_url_comes_from_exact_album_record_not_track_artwork(self):
        class AlbumClient:
            def albums_with_tracks(self, album_id):
                self.album_id = album_id
                return {"album": {"id": album_id, "title": "dogs > people", "cover_uri": "albums/canonical"},
                        "volumes": [[{"id": 1, "cover_uri": "tracks/first-track-wrong"}]]}
        client = AlbumClient()
        with patch.object(music_library, "_client", return_value=client):
            url = music_library.load_album_cover_url("token", "77")
        self.assertEqual(client.album_id, 77)
        self.assertEqual(url, "https://albums/canonical")

    def test_track_serialization_keeps_identity_and_artwork(self):
        track = {
            "id": 123, "title": "Track", "artists": [{"name": "Artist"}],
            "albums": [{"id": 456, "title": "Album", "cover_uri": "cover/test"}],
        }
        result = music_library._track_item(track, "like")
        self.assertEqual(result["id"], "123")
        self.assertEqual(result["artist"], "Artist")
        self.assertEqual(result["album"], "Album")
        self.assertEqual(result["cover"], "https://cover/test")
        self.assertEqual(result["feedback"], "like")

    def test_artist_serialization_never_uses_first_album_cover_as_portrait(self):
        artist = {"id": 5, "name": "Artist", "albums": [{"cover_uri": "albums/wrong"}]}
        result = music_library._artist_item(artist)
        self.assertEqual(result["cover"], "")

    def test_artist_serialization_preserves_all_official_artist_photos(self):
        artist = {"id": 7, "name": "Gallery Artist", "photos": [
            {"uri": "avatars/photo-one"}, {"uri": "https://avatars/photo-two"},
            {"uri": "avatars/photo-one"}, {"uri": "http://insecure/photo"},
        ], "cover_uri": "avatars/main"}
        result = music_library._artist_item(artist)
        self.assertEqual(result["cover"], "https://avatars/photo-one")
        self.assertEqual(result["photos"], [
            "https://avatars/photo-one", "https://avatars/photo-two", "https://avatars/main"
        ])

    def test_artist_serialization_uses_explicit_artist_portrait(self):
        artist = {"id": 6, "name": "Artist", "cover_uri": "artists/portrait"}
        result = music_library._artist_item(artist)
        self.assertEqual(result["cover"], "https://artists/portrait")

    def test_artist_serialization_collects_nested_cover_thumbnail_variants(self):
        artist = {
            "id": 9,
            "name": "Gallery Artist",
            "cover": {
                "uri": "artists/main",
                "thumbnails": [
                    {"uri": "artists/alternate-one"},
                    {"uri": "artists/alternate-two"},
                ],
            },
        }
        result = music_library._artist_item(artist)
        self.assertEqual(result["photos"], [
            "https://artists/main",
            "https://artists/alternate-one",
            "https://artists/alternate-two",
        ])

    def test_artist_cover_hydration_never_uses_an_album_cover(self):
        artist = {"id": "8", "name": "Artist", "cover": ""}
        client = type("Client", (), {"artists": lambda self, ids: [
            {"id": 8, "name": "Artist", "albums": [{"cover_uri": "albums/not-a-portrait"}]}
        ]})()
        music_library._fill_artist_covers(client, [artist])
        self.assertEqual(artist["cover"], "")


    def test_playlist_serialization_preserves_owner_and_kind(self):
        playlist = {"kind": 77, "title": "Mix", "owner": {"uid": 42}, "track_count": 9}
        result = music_library._playlist_item(playlist)
        self.assertEqual(result["id"], "77")
        self.assertEqual(result["ownerId"], "42")
        self.assertEqual(result["trackCount"], 9)

    def test_dislike_add_atomically_replaces_like_with_one_api_call(self):
        client = FakeClient()
        with patch.object(music_library, "_client", return_value=client):
            result = music_library.set_track_feedback("x", "123", "Track", "Artist", "Album", "dislike", True)
        self.assertTrue(result["ok"])
        self.assertEqual(client.calls, [("dislike_add", "123", 42)])

    def test_like_add_atomically_replaces_dislike_with_one_api_call(self):
        client = FakeClient()
        with patch.object(music_library, "_client", return_value=client):
            result = music_library.set_track_feedback("x", "123", "Track", "Artist", "Album", "like", True)
        self.assertTrue(result["ok"])
        self.assertEqual(client.calls, [("like_add", "123", 42)])

    def test_dislike_works_even_when_track_was_not_liked(self):
        client = FakeClient()
        with patch.object(music_library, "_client", return_value=client):
            result = music_library.set_track_feedback("x", "123", "Track", "Artist", "Album", "dislike", True)
        self.assertTrue(result["ok"])
        self.assertEqual(client.calls, [("dislike_add", "123", 42)])

    def test_remove_dislike_calls_only_dislike_remove(self):
        client = FakeClient()
        with patch.object(music_library, "_client", return_value=client):
            result = music_library.set_track_feedback("x", "123", "Track", "Artist", "Album", "dislike", False)
        self.assertEqual(result["feedback"], "none")
        self.assertEqual(client.calls, [("dislike_remove", "123", 42)])

    def test_unlike_removes_only_like(self):
        client = FakeClient()
        with patch.object(music_library, "_client", return_value=client):
            result = music_library.set_track_feedback("x", "123:456", "Track", "Artist", "Album", "like", False)
        self.assertEqual(result["feedback"], "none")
        self.assertEqual(client.calls, [("like_remove", "123", 42)])

    def test_unknown_station_track_id_is_resolved_by_search(self):
        class SearchClient(FakeClient):
            def search(self, query, type_):
                return type("Search", (), {"tracks": type("Tracks", (), {"results": [{"id": 987, "title": "Track", "artists": [{"name": "Artist"}]}]})()})()
        client = SearchClient()
        with patch.object(music_library, "_client", return_value=client):
            result = music_library.set_track_feedback("x", "opaque-request-id", "Track", "Artist", "Album", "like", True)
        self.assertEqual(result["trackId"], "987")
        self.assertEqual(client.calls, [("like_add", "987", 42)])


    def test_numeric_station_id_is_not_trusted_when_it_does_not_match_track_metadata(self):
        class WrongFirmwareIdClient(FakeClient):
            def search(self, query, type_):
                return {"tracks": {"results": [
                    {"id": 987, "title": "Track", "artists": [{"name": "Artist"}],
                     "albums": [{"title": "Album"}]}
                ]}}
        client = WrongFirmwareIdClient()
        with patch.object(music_library, "_client", return_value=client):
            result = music_library.set_track_feedback("x", "555", "Track", "Artist", "Album", "like", True)
        self.assertEqual(result["trackId"], "987")
        self.assertEqual(client.calls, [("like_add", "987", 42)])

    def test_album_metadata_wins_over_a_different_same_title_track_id(self):
        class DuplicateTitleClient(FakeClient):
            def search(self, query, type_):
                return {"tracks": {"results": [
                    {"id": 123, "title": "Track", "artists": [{"name": "Artist"}],
                     "albums": [{"title": "Other Album"}]},
                    {"id": 987, "title": "Track", "artists": [{"name": "Artist"}],
                     "albums": [{"title": "Album"}]},
                ]}}
        client = DuplicateTitleClient()
        with patch.object(music_library, "_client", return_value=client):
            result = music_library.set_track_feedback("x", "123", "Track", "Artist", "Album", "like", True)
        self.assertEqual(result["trackId"], "987")
        self.assertEqual(client.calls, [("like_add", "987", 42)])

    def test_feedback_requires_server_readback_confirmation(self):
        class UnconfirmedClient(FakeClient):
            def users_likes_tracks_add(self, track_id, user_id=None):
                self.calls.append(("like_add", track_id, user_id)); return True
            def users_likes_tracks(self, user_id=None, if_modified_since_revision=0):
                return []
        with patch.object(music_library, "_client", return_value=UnconfirmedClient()):
            with self.assertRaisesRegex(music_library.MusicLibraryError, "не появилось"):
                music_library.set_track_feedback("x", "123", "Track", "Artist", "Album", "like", True)

    def test_failed_api_mutation_is_not_reported_as_success(self):
        class FailedClient(FakeClient):
            def users_likes_tracks_add(self, track_id, user_id=None): return False
        with patch.object(music_library, "_client", return_value=FailedClient()):
            with self.assertRaises(music_library.MusicLibraryError):
                music_library.set_track_feedback("x", "123", "Track", "Artist", "Album", "like", True)


    def test_library_track_playback_resolves_catalog_title_and_artist(self):
        class CatalogClient(FakeClient):
            def tracks(self, ids):
                self.requested = ids
                return [{"id": 123, "title": "Track", "artists": [{"name": "Artist"}]}]
        client = CatalogClient()
        with patch.object(music_library, "_client", return_value=client):
            result = music_library.prepare_library_playback("x", "track", "123:456", "No title", "")
        self.assertEqual(result["title"], "Track")
        self.assertEqual(result["artist"], "Artist")
        self.assertEqual(result["trackId"], "123")
        self.assertIn("Включи песню Track исполнителя Artist", result["command"])
        self.assertEqual(client.requested, ["123:456"])

    def test_library_album_playback_requires_resolved_tracklist(self):
        class CatalogClient(FakeClient):
            def albums_with_tracks(self, album_id):
                self.requested = album_id
                return {"id": album_id, "title": "Album", "artists": [{"name": "Artist"}],
                        "volumes": [[{"id": 123, "title": "Track"}]]}
        client = CatalogClient()
        with patch.object(music_library, "_client", return_value=client):
            result = music_library.prepare_library_playback("x", "album", "456", "Album", "")
        self.assertEqual(result["title"], "Album")
        self.assertEqual(result["trackTitles"], ["Track"])
        self.assertEqual(client.requested, 456)

    def test_library_album_without_tracks_is_not_playable(self):
        class CatalogClient(FakeClient):
            def albums_with_tracks(self, album_id):
                return {"id": album_id, "title": "Empty album", "volumes": []}
        with patch.object(music_library, "_client", return_value=CatalogClient()):
            with self.assertRaises(music_library.MusicLibraryError):
                music_library.prepare_library_playback("x", "album", "456", "Empty album", "")


if __name__ == "__main__":
    unittest.main()

class MusicLibraryFastSyncTests(unittest.TestCase):
    def test_load_library_includes_liked_albums_and_artist_collection(self):
        class LibraryClient(FakeClient):
            me = {"account": {"display_name": "Nikita"}}
            def users_likes_tracks(self):
                return [{"id": 11, "title": "Track A", "artists": [{"id": 7, "name": "Artist A", "cover": {"uri": "artist/cover"}}]},
                        {"id": 12, "title": "Track B", "artists": [{"id": 7, "name": "Artist A"}]}]
            def users_dislikes_tracks(self): return []
            def users_likes_albums(self):
                return [{"album": {"id": 101, "title": "Album A", "artists": [{"name": "Artist A"}], "cover_uri": "albums/cover"}}]
        with patch.object(music_library, "_client", return_value=LibraryClient()):
            result = music_library.load_library("x-token", force_refresh=True)
        self.assertEqual(len(result["likedTracks"]), 2)
        self.assertEqual(result["artists"][0]["id"], "7")
        self.assertEqual(result["artists"][0]["trackCount"], 2)
        self.assertEqual(result["artists"][0]["cover"], "https://artist/cover")
        self.assertEqual(result["likedAlbums"][0]["id"], "101")
        self.assertTrue(result["likedAlbumsSyncedAt"])


class MusicLibraryArtistHydrationTests(unittest.TestCase):
    def test_short_liked_tracks_are_hydrated_before_artist_collection_is_built(self):
        class ShortTrack:
            id = 51
            title = "Track without embedded artists"
            def fetch_track(self):
                return {"id": 51, "title": self.title,
                        "artists": [{"id": 9, "name": "Hydrated Artist",
                                     "cover_uri": "artists/hydrated"}]}

        class LibraryClient(FakeClient):
            def users_likes_tracks(self): return [ShortTrack()]
            def users_dislikes_tracks(self): return []

        with patch.object(music_library, "_client", return_value=LibraryClient()):
            result = music_library.load_library("artist-hydration-token", force_refresh=True)
        self.assertEqual(len(result["artists"]), 1)
        self.assertEqual(result["artists"][0]["id"], "9")
        self.assertEqual(result["artists"][0]["name"], "Hydrated Artist")
        self.assertEqual(result["likedTracks"][0]["artistIds"], ["9"])
        self.assertEqual(result["artists"][0]["cover"], "https://artists/hydrated")


class MusicLibraryCacheTests(unittest.TestCase):
    def test_second_load_returns_local_cache_without_network_or_client_init(self):
        class LibraryClient(FakeClient):
            me = {"account": {"display_name": "Cached User"}}
            def users_likes_tracks(self):
                return [{"id": 31, "title": "Cached Track", "artists": [{"id": 8, "name": "Cached Artist"}]}]
            def users_dislikes_tracks(self):
                return []
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(music_library, "_LIBRARY_CACHE_DIR", Path(directory)):
                with patch.object(music_library, "_client", return_value=LibraryClient()):
                    first = music_library.load_library("cache-token")
                self.assertFalse(first.get("cached", False))
                with patch.object(music_library, "_client", side_effect=AssertionError("cache should avoid network")):
                    second = music_library.load_library("cache-token")
                self.assertTrue(second["cached"])
                self.assertEqual(second["likedTracks"][0]["title"], "Cached Track")

    def test_force_refresh_bypasses_local_cache(self):
        class LibraryClient(FakeClient):
            me = {"account": {"display_name": "Fresh User"}}
            def users_likes_tracks(self):
                return [{"id": 32, "title": "Fresh Track", "artists": []}]
            def users_dislikes_tracks(self):
                return []
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(music_library, "_LIBRARY_CACHE_DIR", Path(directory)):
                with patch.object(music_library, "_client", return_value=LibraryClient()):
                    music_library.load_library("cache-token")
                with patch.object(music_library, "_client", return_value=LibraryClient()) as client:
                    refreshed = music_library.load_library("cache-token", force_refresh=True)
                client.assert_called_once()
                self.assertFalse(refreshed.get("cached", False))



class MusicLibraryArtistProfileTests(unittest.TestCase):
    def test_artist_profile_falls_back_to_tracks_from_release_when_popular_endpoint_is_empty(self):
        class ReleaseFallbackClient:
            def artists(self, artist_ids):
                return [{"id": 88, "name": "Release Artist", "cover_uri": "artists/release"}]
            def artists_direct_albums(self, artist_id, **kwargs):
                return {"albums": [
                    {"id": 701, "title": "Older", "year": 2022},
                    {"id": 702, "title": "Newest", "year": 2025},
                ]}
            def artists_also_albums(self, artist_id, **kwargs):
                return {"albums": []}
            def artists_tracks(self, artist_id, **kwargs):
                return {"tracks": []}
            def artists_track_ids(self, artist_id, **kwargs):
                return []
            def albums_with_tracks(self, album_id):
                return {"album": {"id": album_id, "volumes": [[
                    {"id": 990 + album_id, "title": "Track " + str(album_id),
                     "artists": [{"id": 88, "name": "Release Artist"}],
                     "albums": [{"id": album_id, "title": "Release"}]}
                ]]}}
        with patch.object(music_library, "_client", return_value=ReleaseFallbackClient()):
            result = music_library.get_artist_profile("profile-token", "88", "")
        self.assertEqual(result["albums"][0]["id"], "702")
        self.assertEqual(result["topTracks"][0]["id"], "1692")

    def test_artist_album_endpoint_uses_supported_signature_and_collects_pages(self):
        class PagedClient:
            def artists(self, artist_ids):
                return [{"id": 91, "name": "Paged Artist", "cover_uri": "artists/paged"}]
            def artists_direct_albums(self, artist_id, page=0, page_size=20):
                pages = {
                    0: [{"id": 801, "title": "First", "year": 2024}],
                    1: [{"id": 802, "title": "Second", "year": 2025}],
                }
                return {"albums": pages.get(page, [])}
            def artists_also_albums(self, artist_id, page=0, page_size=20):
                return {"albums": []}
            def artists_tracks(self, artist_id, page=0, page_size=20):
                return {"tracks": []}
            def artists_track_ids(self, artist_id, page=0, page_size=20):
                return []
            def albums_with_tracks(self, album_id):
                return {"album": {"id": album_id, "volumes": []}}
        with patch.object(music_library, "_client", return_value=PagedClient()):
            result = music_library.get_artist_profile("profile-token", "91", "")
        self.assertEqual({entry["id"] for entry in result["albums"]}, {"801", "802"})
        self.assertEqual(result["albums"][0]["id"], "802")

    def test_artist_profile_returns_catalog_bio_genres_and_playable_tracks(self):
        class ProfileClient:
            def artists(self, artist_ids):
                return [{"id": 77, "name": "Profile Artist", "cover_uri": "artists/profile",
                         "description": "Artist biography", "genres": ["hip-hop", "rap"],
                         "counts": {"tracks": 120, "direct_albums": 8, "also_albums": 3}}]
            def artists_direct_albums(self, artist_id, **kwargs):
                return {"albums": [{"id": 501, "title": "First Album", "year": 2024,
                                    "cover_uri": "albums/first", "track_count": 12, "type": "Альбом"}]}
            def artists_also_albums(self, artist_id, **kwargs):
                return {"albums": [{"id": 502, "title": "Guest Release", "year": 2023,
                                    "cover_uri": "albums/guest", "type": "Сингл"}]}
            def artists_tracks(self, artist_id, **kwargs):
                return {"tracks": [{"id": 900, "album_id": 501, "title": "Popular Track",
                                    "artists": [{"id": 77, "name": "Profile Artist"}],
                                    "albums": [{"id": 501, "title": "First Album", "cover_uri": "albums/first"}]}]}
        with patch.object(music_library, "_client", return_value=ProfileClient()):
            result = music_library.get_artist_profile("profile-token", "77", "")
        self.assertTrue(result["ok"])
        self.assertEqual(result["artist"]["description"], "Artist biography")
        self.assertEqual(result["artist"]["genres"], ["hip-hop", "rap"])
        self.assertEqual(result["artist"]["counts"]["tracks"], 120)
        self.assertEqual(result["albums"][0]["id"], "501")
        self.assertEqual(result["albums"][0]["cover"], "https://albums/first")
        self.assertEqual(result["alsoAlbums"][0]["id"], "502")
        self.assertEqual(result["topTracks"][0]["id"], "900")
        self.assertEqual(result["topTracks"][0]["albumId"], "501")

    def test_artist_profile_survives_optional_catalog_endpoint_failures(self):
        class PartialClient:
            def artists(self, artist_ids):
                return [{"id": 78, "name": "Partial Artist", "cover_uri": "artists/partial"}]
            def artists_direct_albums(self, artist_id, **kwargs):
                raise RuntimeError("discography temporarily unavailable")
            def artists_also_albums(self, artist_id, **kwargs):
                return None
            def artists_tracks(self, artist_id, **kwargs):
                return {"tracks": []}
        with patch.object(music_library, "_client", return_value=PartialClient()):
            result = music_library.get_artist_profile("profile-token", "78", "")
        self.assertTrue(result["ok"])
        self.assertEqual(result["artist"]["name"], "Partial Artist")
        self.assertEqual(result["albums"], [])
        self.assertEqual(result["alsoAlbums"], [])
        self.assertEqual(result["topTracks"], [])


class MusicLibraryArtistProfileFallbackTests(unittest.TestCase):
    def test_artist_profile_falls_back_to_discography_and_track_ids(self):
        class FallbackClient:
            def artists(self, artist_ids):
                return [{"id": 79, "name": "Fallback Artist", "cover_uri": "artists/fallback"}]
            def artists_direct_albums(self, artist_id, **kwargs):
                return {"albums": []}
            def artists_discography_albums(self, artist_id, **kwargs):
                return {"albums": [{"id": 601, "title": "Discography Album", "year": 2025,
                                    "cover_uri": "albums/discography"}]}
            def artists_also_albums(self, artist_id, **kwargs):
                return {"albums": []}
            def artists_tracks(self, artist_id, **kwargs):
                return {"tracks": []}
            def artists_track_ids(self, artist_id, **kwargs):
                return ["901"]
            def tracks(self, track_ids):
                return [{"id": 901, "title": "Fallback Track",
                         "artists": [{"id": 79, "name": "Fallback Artist"}],
                         "albums": [{"id": 601, "title": "Discography Album"}]}]
        with patch.object(music_library, "_client", return_value=FallbackClient()):
            result = music_library.get_artist_profile("profile-token", "79", "")
        self.assertTrue(result["ok"])
        self.assertEqual(result["albums"][0]["id"], "601")
        self.assertEqual(result["topTracks"][0]["id"], "901")
        self.assertEqual(result["topTracks"][0]["title"], "Fallback Track")


class PlaylistLibraryTests(unittest.TestCase):
    def test_playlist_item_keeps_owner_kind_and_revision(self):
        item = music_library._playlist_item({
            "kind": 17, "title": "Road mix", "track_count": 8, "revision": 4,
            "owner": {"uid": 42}, "cover_uri": "https://example.test/cover",
        })
        self.assertEqual(item["id"], "17")
        self.assertEqual(item["ownerId"], "42")
        self.assertEqual(item["trackCount"], 8)
        self.assertEqual(item["revision"], 4)

    def test_load_user_playlists_returns_only_owned_playlists(self):
        class Client:
            def users_playlists_list(self):
                return [
                    {"kind": 1, "title": "One", "owner": {"uid": 42}, "track_count": 2},
                    {"kind": 2, "title": "No owner", "track_count": 1},
                ]
        result = music_library._load_user_playlists(Client())
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["title"], "One")
        self.assertEqual(result[0]["ownerId"], "42")

    def test_add_track_uses_account_owner_and_playlist_revision(self):
        class Playlist:
            revision = 9
            tracks = []
        class PlaylistWithTracks:
            revision = 9
            def __init__(self, tracks):
                self.tracks = list(tracks)
        class Client:
            me = {"account": {"uid": 42}}
            inserted_tracks = []
            def users_playlists(self, kind, user_id=None):
                self.assertions = (kind, user_id)
                return PlaylistWithTracks(self.inserted_tracks)
            def users_playlists_insert_track(self, kind, track_id, album_id, at=0, revision=1, user_id=None):
                self.inserted = (kind, track_id, album_id, at, revision, user_id)
                self.inserted_tracks.append({"id": track_id})
                return {"kind": kind}

        client = Client()
        with patch.object(music_library, "_client", return_value=client), \
             patch.object(music_library, "_invalidate_library_cache") as invalidate, \
             patch.object(music_library.time, "sleep"):
            result = music_library.add_track_to_playlist("token", "17", "42", "123", "456")
        self.assertTrue(result["ok"])
        self.assertEqual(client.assertions, (17, 42))
        self.assertEqual(client.inserted, (17, 123, 456, 0, 9, 42))
        invalidate.assert_called_once_with("token")

    def test_add_track_does_not_duplicate_existing_track(self):
        class Playlist:
            revision = 3
            tracks = [{"id": 123}]
        class Client:
            me = {"account": {"uid": 42}}
            def users_playlists(self, kind, user_id=None):
                return Playlist()
            def users_playlists_insert_track(self, *args, **kwargs):
                raise AssertionError("duplicate must not be inserted")
        with patch.object(music_library, "_client", return_value=Client()), \
             patch.object(music_library, "_invalidate_library_cache"):
            result = music_library.add_track_to_playlist("token", "17", "42", "123", "456")
        self.assertTrue(result["alreadyPresent"])

    def test_add_track_rejects_playlist_from_another_account(self):
        class Client:
            me = {"account": {"uid": 99}}
        with patch.object(music_library, "_client", return_value=Client()):
            with self.assertRaises(music_library.MusicLibraryError):
                music_library.add_track_to_playlist("token", "17", "42", "123", "456")


class PlaylistTrackLoadingTests(unittest.TestCase):
    def test_load_playlist_tracks_normalizes_full_track_metadata(self):
        class Client:
            me = {"account": {"uid": 42}}
            def users_playlists(self, kind, user_id=None):
                return {
                    "kind": kind, "title": "Road mix", "owner": {"uid": user_id},
                    "track_count": 1, "revision": 4,
                    "tracks": [{"track": {"id": 123, "title": "Track",
                        "artists": [{"name": "Artist"}],
                        "albums": [{"id": 456, "title": "Album"}]}}],
                }
        with patch.object(music_library, "_client", return_value=Client()), \
             patch.object(music_library, "_hydrate_track", side_effect=lambda client, track: track):
            result = music_library.load_playlist_tracks("token", "17", "42")
        self.assertTrue(result["ok"])
        self.assertEqual(result["playlist"]["title"], "Road mix")
        self.assertEqual(result["tracks"][0]["id"], "123")
        self.assertEqual(result["tracks"][0]["albumId"], "456")



class CurrentTrackPlaylistTests(unittest.TestCase):
    def test_current_station_track_is_resolved_and_added_with_catalog_album_id(self):
        class Client:
            def tracks(self, ids):
                self.requested = ids
                return [{"id": 555, "album_id": 777, "title": "Current Track"}]
        client = Client()
        with patch.object(music_library, "_client", return_value=client), \
             patch.object(music_library, "_resolve_track_id", return_value="555") as resolve, \
             patch.object(music_library, "_hydrate_track", side_effect=lambda _client, track: track), \
             patch.object(music_library, "add_track_to_playlist", return_value={"ok": True, "playlistId": "17"}) as add:
            result = music_library.add_current_track_to_playlist(
                "token", "17", "42", "opaque-session-id", "Current Track", "Artist", "Album"
            )
        self.assertTrue(result["ok"])
        self.assertEqual(client.requested, ["555"])
        resolve.assert_called_once_with(client, "opaque-session-id", "Current Track", "Artist", "Album")
        add.assert_called_once_with("token", "17", "42", "555", "777")


class LikedAlbumCollectionTests(unittest.TestCase):
    def test_album_like_model_unwraps_album_attribute(self):
        class AlbumLike:
            def __init__(self, album):
                self.album = album
        album = {"id": 303, "title": "Model Album", "artists": [{"name": "Model Artist"}]}
        self.assertIs(music_library._like_data(AlbumLike(album)), album)

    def test_normalizes_and_deduplicates_liked_albums(self):
        class AlbumClient:
            def users_likes_albums(self):
                return [
                    {"album": {"id": 101, "title": "First Album", "artists": [{"name": "Artist"}], "year": 2024}},
                    {"album": {"id": 101, "title": "First Album", "artists": [{"name": "Artist"}], "year": 2024}},
                    {"album": {"id": 202, "title": "Second Album", "artists": [{"name": "Other"}]}},
                ]
        result = music_library._load_liked_albums(AlbumClient())
        self.assertEqual([item["id"] for item in result], ["101", "202"])
        self.assertEqual(result[0]["title"], "First Album")
        self.assertEqual(result[0]["artist"], "Artist")
        self.assertEqual(result[0]["year"], 2024)

    def test_liked_albums_are_optional_for_older_client_versions(self):
        self.assertEqual(music_library._load_liked_albums(object()), [])


class MusicLibraryArtistCatalogRebuildTests(unittest.TestCase):
    def test_artist_catalog_paginates_all_tracks_and_discography_and_selects_freshest_release(self):
        class Pager:
            def __init__(self, total): self.total = total
        class CatalogClient:
            def artists(self, artist_ids):
                return [{"id": 501, "name": "Catalog Artist", "description": "Bio",
                         "genres": ["rap"], "counts": {"tracks": 45}}]
            def artists_direct_albums(self, artist_id, page=0, page_size=50):
                albums = [[{"id": 11, "title": "Old Album", "year": 2020, "track_count": 1}],
                          [{"id": 12, "title": "New Single", "year": 2026, "track_count": 1}]]
                return {"albums": albums[page] if page < len(albums) else [], "pager": Pager(2)}
            def artists_discography_albums(self, artist_id, page=0, page_size=50):
                return {"albums": [], "pager": Pager(0)}
            def artists_also_albums(self, artist_id, page=0, page_size=50):
                return {"albums": [{"id": 13, "title": "Guest EP", "year": 2025, "track_count": 1}] if page == 0 else [], "pager": Pager(1)}
            def artists_tracks(self, artist_id, page=0, page_size=20):
                tracks = [[{"id": i, "title": "Track " + str(i), "artists": [{"id": 501, "name": "Catalog Artist"}],
                            "albums": [{"id": 11, "title": "Old Album", "cover_uri": "albums/old"}]} for i in range(1, 21)],
                          [{"id": i, "title": "Track " + str(i), "artists": [{"id": 501, "name": "Catalog Artist"}],
                            "albums": [{"id": 12, "title": "New Single", "cover_uri": "albums/new"}]} for i in range(21, 26)]]
                return {"tracks": tracks[page] if page < len(tracks) else [], "pager": Pager(25)}
            def albums_with_tracks(self, album_id):
                return {"id": album_id, "volumes": [[
                    {"id": 900 + album_id, "title": "Guest Track", "artists": [{"id": 501, "name": "Catalog Artist"}],
                     "albums": [{"id": album_id, "title": "Guest EP"}]},
                    {"id": 990 + album_id, "title": "Unrelated Album Track", "artists": [{"id": 999, "name": "Other Artist"}],
                     "albums": [{"id": album_id, "title": "Guest EP"}]}
                ]]}
        with patch.object(music_library, "_client", return_value=CatalogClient()):
            result = music_library.get_artist_profile("catalog-token", "501", "")
        self.assertEqual(len(result["allTracks"]), 27)
        self.assertEqual(len(result["topTracks"]), 10)
        self.assertEqual(len(result["alsoTracks"]), 1)
        self.assertEqual(len(result["albums"]), 2)
        self.assertEqual(result["freshRelease"]["id"], "12")
        self.assertEqual(result["artist"]["description"], "Bio")
        self.assertTrue(result["catalogComplete"])

    def test_artist_catalog_merges_track_ids_when_artist_tracks_page_is_partial(self):
        class PartialIndexClient:
            def artists(self, artist_ids):
                return [{"id": 503, "name": "Partial Index Artist", "counts": {"tracks": 3}}]
            def artists_direct_albums(self, artist_id, page=0, page_size=20):
                return {"albums": [], "pager": {"total": 0}}
            def artists_discography_albums(self, artist_id, page=0, page_size=20):
                return {"albums": [], "pager": {"total": 0}}
            def artists_also_albums(self, artist_id, page=0, page_size=20):
                return {"albums": [], "pager": {"total": 0}}
            def artists_tracks(self, artist_id, page=0, page_size=20):
                # The endpoint responds successfully but exposes only a partial
                # catalogue. This must not suppress the independent ID index.
                if page == 0:
                    return {"tracks": [{"id": 1, "title": "First Page Track",
                                        "artists": [{"id": 503, "name": "Partial Index Artist"}]}],
                            "pager": {"total": 1}}
                return {"tracks": [], "pager": {"total": 1}}
            def artists_track_ids(self, artist_id, page=0, page_size=20):
                pages = {0: ["1", "2"], 1: ["3"], 2: []}
                return pages.get(page, [])
            def tracks(self, track_ids):
                catalogue = {
                    "1": {"id": 1, "title": "First Page Track",
                          "artists": [{"id": 503, "name": "Partial Index Artist"}]},
                    "2": {"id": 2, "title": "Recovered Track Two",
                          "artists": [{"id": 503, "name": "Partial Index Artist"}]},
                    "3": {"id": 3, "title": "Recovered Track Three",
                          "artists": [{"id": 503, "name": "Partial Index Artist"}]},
                }
                return [catalogue[str(track_id)] for track_id in track_ids if str(track_id) in catalogue]
            def users_playlists_list(self):
                return []

        with patch.object(music_library, "_client", return_value=PartialIndexClient()):
            result = music_library.get_artist_profile("catalog-token", "503", "")

        self.assertEqual([track["id"] for track in result["allTracks"]], ["1", "2", "3"])
        self.assertEqual([track["title"] for track in result["allTracks"]],
                         ["First Page Track", "Recovered Track Two", "Recovered Track Three"])
        self.assertEqual([track["id"] for track in result["topTracks"]], ["1", "2", "3"])

    def test_artist_catalog_accepts_list_shaped_album_endpoint_and_nested_track_records(self):
        class ListClient:
            def artists(self, artist_ids): return [{"id": 502, "name": "List Artist"}]
            def artists_direct_albums(self, artist_id, page=0, page_size=50):
                return [{"id": 21, "title": "List Album", "year": 2024}] if page == 0 else []
            def artists_discography_albums(self, artist_id, page=0, page_size=50): return []
            def artists_also_albums(self, artist_id, page=0, page_size=50): return []
            def artists_tracks(self, artist_id, page=0, page_size=20):
                return {"tracks": [[{"track": {"id": 77, "title": "Nested", "artists": [{"id": 502, "name": "List Artist"}],
                                                  "albums": [{"id": 21, "title": "List Album"}]}}]], "pager": {"total": 1}}
        with patch.object(music_library, "_client", return_value=ListClient()):
            result = music_library.get_artist_profile("catalog-token", "502", "")
        self.assertEqual(result["albums"][0]["id"], "21")
        self.assertEqual(result["allTracks"][0]["id"], "77")



class ArtistPublicSearchFallbackTests(unittest.TestCase):
    def test_artist_profile_uses_public_track_search_when_artist_endpoints_are_empty(self):
        class SearchClient:
            def artists(self, artist_ids):
                return [{"id": 333, "name": "Search Artist"}]
            def artists_direct_albums(self, artist_id, **kwargs): return {"albums": []}
            def artists_discography_albums(self, artist_id, **kwargs): return {"albums": []}
            def artists_also_albums(self, artist_id, **kwargs): return {"albums": []}
            def artists_tracks(self, artist_id, **kwargs): return {"tracks": []}
            def artists_track_ids(self, artist_id, **kwargs): return []
            def search(self, query, type_, page=0):
                if type_ == "track":
                    return {"tracks": {"results": [
                        {"id": 901, "title": "Public Track", "artists": [{"id": 333, "name": "Search Artist"}]}
                    ]}}
                return {"albums": {"results": []}}
        with patch.object(music_library, "_client", return_value=SearchClient()):
            result = music_library.get_artist_profile("token", "333", "")
        self.assertEqual([track["id"] for track in result["allTracks"]], ["901"])
        self.assertEqual(result["topTracks"][0]["title"], "Public Track")

    def test_artist_public_search_rejects_tracks_from_other_artists(self):
        client = type("Client", (), {"search": lambda self, query, type_, page=0: {
            "tracks": {"results": [
                {"id": 1, "title": "Wrong", "artists": [{"id": 999, "name": "Other"}]},
                {"id": 2, "title": "Right", "artists": [{"id": 333, "name": "Search Artist"}]},
            ]}
        }})()
        found = music_library._artist_search_results(client, "Search Artist", "track", "333", "Search Artist")
        self.assertEqual([entry["id"] for entry in found], [2])


class ArtistBriefMetadataFallbackTests(unittest.TestCase):
    def test_artist_profile_merges_portraits_from_brief_info(self):
        class BriefClient:
            def artists(self, artist_ids):
                return [{"id": 778, "name": "Portrait Artist"}]
            def artists_brief_info(self, artist_id):
                return {
                    "artist": {"id": 778, "name": "Portrait Artist",
                               "cover_uri": "avatars/portrait%%"},
                    "all_covers": [
                        {"uri": "avatars/gallery-one%%"},
                        {"uri": "avatars/gallery-two%%"},
                        {"uri": "avatars/gallery-three%%"},
                    ],
                    "background_image_url": "avatars/artist-background%%",
                } 
            def artists_direct_albums(self, artist_id, **kwargs): return {"albums": []}
            def artists_discography_albums(self, artist_id, **kwargs): return {"albums": []}
            def artists_also_albums(self, artist_id, **kwargs): return {"albums": []}
            def artists_tracks(self, artist_id, **kwargs): return {"tracks": []}
            def artists_track_ids(self, artist_id, **kwargs): return []
            def search(self, query, type_, page=0):
                return {"tracks": {"results": []}, "albums": {"results": []}}
        with patch.object(music_library, "_client", return_value=BriefClient()):
            result = music_library.get_artist_profile("token", "778", "")
        self.assertEqual(result["artist"]["cover"], "https://avatars/portrait1000x1000")
        self.assertIn("https://avatars/portrait1000x1000", result["artist"]["photos"])
        self.assertIn("https://avatars/gallery-one1000x1000", result["artist"]["photos"])
        self.assertIn("https://avatars/gallery-two1000x1000", result["artist"]["photos"])
        self.assertIn("https://avatars/gallery-three1000x1000", result["artist"]["photos"])
        self.assertIn("https://avatars/artist-background1000x1000", result["artist"]["photos"])
        self.assertEqual(len(result["artist"]["photos"]), 5)

    def test_artist_brief_info_supports_nested_model_objects_and_url_templates(self):
        class Cover:
            def __init__(self, uri):
                self.uri = uri

        class ArtistBrief:
            def __init__(self):
                self.artist = type("ArtistDetails", (), {
                    "id": 780, "name": "Nested Artist",
                    "cover_uri": "avatars/primary%%",
                })()
                self.all_covers = [
                    Cover("avatars/gallery-a%%"),
                    type("CoverVariant", (), {"url_template": "avatars/gallery-b%%"})(),
                ]
                self.background_image_url = "avatars/background%%"

        class BriefClient:
            def artists(self, artist_ids):
                return [{"id": 780, "name": "Nested Artist"}]
            def artists_brief_info(self, artist_id):
                return ArtistBrief()
            def artists_direct_albums(self, artist_id, **kwargs): return {"albums": []}
            def artists_discography_albums(self, artist_id, **kwargs): return {"albums": []}
            def artists_also_albums(self, artist_id, **kwargs): return {"albums": []}
            def artists_tracks(self, artist_id, **kwargs): return {"tracks": []}
            def artists_track_ids(self, artist_id, **kwargs): return []
            def search(self, query, type_, page=0):
                return {"tracks": {"results": []}, "albums": {"results": []}}

        with patch.object(music_library, "_client", return_value=BriefClient()):
            result = music_library.get_artist_profile("token", "780", "")

        photos = result["artist"]["photos"]
        self.assertEqual(result["artist"]["cover"], "https://avatars/primary1000x1000")
        self.assertEqual(len(photos), 4)
        self.assertEqual(len(set(photos)), 4)
        self.assertIn("https://avatars/gallery-a1000x1000", photos)
        self.assertIn("https://avatars/gallery-b1000x1000", photos)
        self.assertIn("https://avatars/background1000x1000", photos)

    def test_artist_profile_uses_safe_direct_albums_as_last_catalogue_fallback(self):
        class SafeClient:
            def artists(self, artist_ids):
                return [{"id": 779, "name": "Safe Artist"}]
            def artists_direct_albums(self, artist_id, **kwargs): return {"albums": []}
            def artists_discography_albums(self, artist_id, **kwargs): return {"albums": []}
            def artists_safe_direct_albums(self, artist_id, limit=20):
                return {"albums": [{"id": 880, "title": "Safe Album", "year": 2026}]}
            def artists_also_albums(self, artist_id, **kwargs): return {"albums": []}
            def artists_tracks(self, artist_id, **kwargs): return {"tracks": []}
            def artists_track_ids(self, artist_id, **kwargs): return []
            def search(self, query, type_, page=0):
                return {"tracks": {"results": []}, "albums": {"results": []}}
        with patch.object(music_library, "_client", return_value=SafeClient()):
            result = music_library.get_artist_profile("token", "779", "")
        self.assertEqual([album["id"] for album in result["albums"]], ["880"])


class ArtistPlaylistMatchingRegressionTests(unittest.TestCase):
    def test_artist_profile_hydrates_id_only_playlist_tracks_and_matches_artist_id(self):
        class PlaylistModel:
            def __init__(self, owner_id):
                self.owner = {"uid": owner_id}
                self.tracks = [{"id": 7001}, {"id": 7002}]

        class Client:
            def artists(self, artist_ids):
                return [{"id": 77, "name": "Playlist Artist"}]
            def artists_direct_albums(self, artist_id, **kwargs):
                return {"albums": []}
            def artists_discography_albums(self, artist_id, **kwargs):
                return {"albums": []}
            def artists_also_albums(self, artist_id, **kwargs):
                return {"albums": []}
            def artists_tracks(self, artist_id, **kwargs):
                return {"tracks": []}
            def users_playlists_list(self):
                return [{"kind": 5, "title": "My Mix", "owner": {"uid": 42}, "track_count": 2}]
            def users_playlists(self, kind, user_id=None):
                return PlaylistModel(user_id)
            def tracks(self, ids):
                return [
                    {"id": 7001, "title": "Artist song", "artists": [{"id": 77, "name": "Playlist Artist"}]},
                    {"id": 7002, "title": "Other song", "artists": [{"id": 88, "name": "Other Artist"}]},
                ]

        with patch.object(music_library, "_client", return_value=Client()):
            result = music_library.get_artist_profile("playlist-token", "77", "")
        self.assertEqual(len(result["playlistsWithArtist"]), 1)
        playlist = result["playlistsWithArtist"][0]
        self.assertEqual(playlist["title"], "My Mix")
        self.assertEqual(playlist["artistTrackCount"], 1)
        self.assertEqual([track["id"] for track in playlist["matchedTracks"]], ["7001"])

    def test_artist_profile_reads_all_playlist_track_pages_when_model_supports_it(self):
        class PlaylistModel:
            owner = {"uid": 42}
            def fetch_tracks(self, page=0, page_size=100):
                pages = {
                    0: [{"track": {"id": 8001, "title": "First", "artists": [{"id": 77, "name": "Playlist Artist"}]}}],
                    1: [{"track": {"id": 8002, "title": "Second", "artists": [{"id": 77, "name": "Playlist Artist"}]}}],
                }
                return pages.get(page, [])

        class Client:
            def artists(self, artist_ids):
                return [{"id": 77, "name": "Playlist Artist"}]
            def artists_direct_albums(self, artist_id, **kwargs): return {"albums": []}
            def artists_discography_albums(self, artist_id, **kwargs): return {"albums": []}
            def artists_also_albums(self, artist_id, **kwargs): return {"albums": []}
            def artists_tracks(self, artist_id, **kwargs): return {"tracks": []}
            def users_playlists_list(self):
                return [{"kind": 6, "title": "Long Mix", "owner": {"uid": 42}, "track_count": 2}]
            def users_playlists(self, kind, user_id=None): return PlaylistModel()

        with patch.object(music_library, "_client", return_value=Client()), \
             patch.object(music_library, "_hydrate_track", side_effect=lambda client, track: track):
            result = music_library.get_artist_profile("playlist-token", "77", "")
        self.assertEqual(result["playlistsWithArtist"][0]["artistTrackCount"], 2)
        self.assertEqual(
            [track["id"] for track in result["playlistsWithArtist"][0]["matchedTracks"]],
            ["8001", "8002"],
        )
