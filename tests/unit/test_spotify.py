"""Reading playlists and tracks from Spotify."""
import json
import re

import pytest
import spotipy

from tests.support.data import spotify_item, track
from tests.support.modules import load

tracks = load("spotify_tracks")
playlists = load("spotify_playlists")
auth = load("spotify_auth")
ID = "37i9dQZF1DXcBWIGoYBM5M"


def error(status):
    return spotipy.SpotifyException(status, -1, "url", reason="nope", headers={"retry-after": "5"})


class FakeSpotify:
    """Serves items page by page. fail_at: page number that raises `failure`"""
    def __init__(self, items=(), failure=None, fail_at=0):
        self.items, self.failure, self.fail_at, self.calls = list(items), failure, fail_at, []

    def _page(self, limit, offset):
        if self.failure and len(self.calls) == self.fail_at:
            raise self.failure
        self.calls.append((limit, offset))
        return {"items": self.items[offset:offset + limit], "next": "more" if offset + limit < len(self.items) else None}

    def playlist_items(self, playlist_id, limit, offset):
        self.playlist_id = playlist_id
        return self._page(limit, offset)

    def current_user_saved_tracks(self, limit, offset):
        return self._page(limit, offset)

    def current_user_playlists(self, limit, offset=0):
        return self._page(limit, offset)

    def current_user(self):
        if self.failure:
            raise self.failure
        return {"id": "me", "display_name": "Me", "product": "premium", "email": "e", "country": "GR"}

    current_user_top_tracks = current_user_recently_played = current_user_followed_artists = \
        lambda self, limit: self._page(limit, 0)


def playlist(n):
    return {"name": f"List {n}", "id": f"id{n}", "tracks": {"total": n}, "public": True,
            "external_urls": {"spotify": f"url{n}"}, "owner": {"display_name": "Me"}, "snapshot_id": "s"}


@pytest.mark.parametrize("text, expected", [
    (ID, ID), (f"https://open.spotify.com/playlist/{ID}?si=abc", ID), (f"spotify:playlist:{ID}", ID),
    (f" {ID} ", ID), (f"https://open.spotify.com/user/me/playlist/{ID}/", ID), (f"{ID}?si=abc", ID),
    (ID + "x", None), (f"{ID} mix", None), ("My Playlist", None), ("", None)])
def test_playlist_id(text, expected):
    assert tracks.extract_playlist_id(text) == expected
    assert load("spotify_utils").extract_playlist_id(text) == expected


GETTERS = {
    "playlist": (lambda sp, **kw: tracks.get_tracks_from_playlist(sp, ID, **kw), 100, spotify_item),
    "liked": (lambda sp, **kw: tracks.get_liked_songs(sp, **kw), 50, spotify_item),
    "playlists": (lambda sp, **kw: playlists.get_user_playlists(sp, **kw), 50, playlist),
}


@pytest.fixture(params=GETTERS)
def getter(request):
    return GETTERS[request.param]


def content(result):
    return result.get("tracks", result.get("playlists"))


def test_reads_every_page(getter):
    get, page, make = getter
    sp = FakeSpotify([make(n) for n in range(page * 2 + 5)])
    result = get(sp)
    assert result["status"] == 200 and len(content(result)) == page * 2 + 5
    assert sp.calls == [(page, 0), (page, page), (page, page * 2)]


def test_empty_library(getter):
    assert content(getter[0](FakeSpotify())) == []


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500])
def test_api_errors(getter, status):
    result = getter[0](FakeSpotify(failure=error(status)))
    assert result == {"status": status, "error": "Spotify API: nope"}


def test_error_on_a_later_page_returns_no_partial_list(getter):
    get, page, make = getter
    result = get(FakeSpotify([make(n) for n in range(page * 2)], failure=error(500), fail_at=1))
    assert result["status"] == 500 and content(result) is None


def test_unexpected_errors(getter):
    assert getter[0](FakeSpotify(failure=OSError("offline")))["status"] == 500
    assert getter[0](FakeSpotify([42]))["status"] == 400


def test_writes_json(getter, tmp_path):
    get, _, make = getter
    target = tmp_path / "new" / "export.json"
    result = get(FakeSpotify([make(1)]), export_path=str(target))
    assert json.loads(target.read_text(encoding="utf-8")) == content(result)


def test_unwritable_export(getter, tmp_path):
    assert "Failed to export" in getter[0](FakeSpotify(), export_path=str(tmp_path))["error"]


@pytest.mark.parametrize("source", ["playlist", "liked"])
def test_track_format(source):
    """Every later step depends on these exact fields"""
    result = GETTERS[source][0](FakeSpotify([spotify_item(3, artists=[{"name": "A"}, {"name": "B"}])]))
    assert result["tracks"] == [track(3, artists=["A", "B"])]


@pytest.mark.parametrize("source", ["playlist", "liked"])
def test_removed_songs_are_dropped(source):
    assert len(GETTERS[source][0](FakeSpotify([{"track": None}, spotify_item(1), {}]))["tracks"]) == 1


def test_unicode_is_readable_in_the_file(tmp_path):
    tracks.get_tracks_from_playlist(FakeSpotify([spotify_item(1, name="Ζορμπάς")]), ID, export_path=str(tmp_path / "x.json"))
    assert "Ζορμπάς" in (tmp_path / "x.json").read_text(encoding="utf-8")


def test_invalid_playlist():
    assert tracks.get_tracks_from_playlist(FakeSpotify(), "nope") == {"status": 400, "error": "Invalid playlist input"}


def test_playlist_format():
    assert playlists.get_user_playlists(FakeSpotify([playlist(2)])) == {"status": 200, "count": 1, "playlists": [{
        "name": "List 2", "id": "id2", "tracks": 2, "public": True, "url": "url2", "owner": "Me", "snapshot_id": "s"}]}


@pytest.mark.parametrize("limit, pages", [(3, 1), (50, 1), (51, 2), (500, 3)])
def test_liked_songs_test_limit(limit, pages):
    sp = FakeSpotify([spotify_item(n) for n in range(120)])
    assert len(tracks.get_liked_songs(sp, test_limit=limit)["tracks"]) == min(limit, 120)
    assert len(sp.calls) == pages


def test_liked_songs_path():
    folder, path = tracks.generate_liked_songs_path("base")
    assert re.fullmatch(r"base/liked_songs_(\d\d-\d\d-\d\d)/liked_songs_\1\.json", path) and path.startswith(folder)


class TestAuth:
    def test_client_uses_all_scopes(self, monkeypatch):
        seen = {}
        monkeypatch.setattr(auth, "SpotifyOAuth", lambda scope: seen.update(scope=scope) or "manager")
        monkeypatch.setattr(auth.spotipy, "Spotify", lambda auth_manager: ("client", auth_manager))
        assert auth.get_authenticated_client() == ("client", "manager")
        assert {"playlist-read-private", "user-library-read"} <= set(seen["scope"].split())

    def test_client_failure_is_raised(self, monkeypatch):
        monkeypatch.setattr(auth, "SpotifyOAuth", lambda scope: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            auth.get_authenticated_client()

    @pytest.mark.parametrize("failure, status", [(None, 200), (error(401), 401), (OSError("x"), 400)])
    def test_health_check(self, monkeypatch, failure, status):
        monkeypatch.setattr(auth, "get_authenticated_client", lambda: FakeSpotify(failure=failure))
        assert auth.authenticate_and_test()["status"] == status

    @pytest.mark.parametrize("failure, expected", [(None, True), (error(403), False)])
    def test_features(self, failure, expected):
        found = load("spotify_features").get_available_features(FakeSpotify(failure=failure))
        assert found == dict.fromkeys(["profile", "playlists", "top_tracks", "recently_played", "followed_artists"], expected)
