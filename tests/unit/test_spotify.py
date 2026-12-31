"""Reading playlists and tracks from Spotify."""
import json
import re
from types import SimpleNamespace

import pytest
import requests
import spotipy

from tests.support.data import spotify_item, track
from tests.support.modules import load

tracks = load("spotify_tracks")
playlists = load("spotify_playlists")
auth = load("spotify_auth")
SpotifyError, LoginError = load("errors").SpotifyError, load("errors").LoginError
ID = "37i9dQZF1DXcBWIGoYBM5M"
# What an answer without these fields gives
NOTHING_MORE = {"artist_ids": [None], "album_id": None, "album_artists": [], "album_type": None, "album_tracks": None, "added_at": None}


def error(status):
    return spotipy.SpotifyException(status, -1, "url", reason="nope", headers={"retry-after": "5"})


class FakeSpotify:
    """Serves items page by page. fail_at: page number that raises `failure`"""
    def __init__(self, items=(), failure=None, fail_at=0):
        self.items, self.failure, self.fail_at, self.calls, self.asked = list(items), failure, fail_at, [], []

    def _page(self, limit, offset):
        if self.failure and len(self.calls) == self.fail_at:
            raise self.failure
        self.calls.append((limit, offset))
        return {"items": self.items[offset:offset + limit], "next": "more" if offset + limit < len(self.items) else None}

    def tracks(self, ids):
        self.asked.append(("tracks", len(ids)))
        known = {item["track"]["id"]: item["track"] for item in self.items}
        return {"tracks": [known.get(key) for key in ids]}

    def artists(self, ids):
        return {"artists": [None] * len(ids)}

    def albums(self, ids):
        return {"albums": [None] * len(ids)}

    def playlist_items(self, playlist_id, limit, offset):
        self.playlist_id = playlist_id
        return self._page(limit, offset)

    def current_user_saved_tracks(self, limit, offset):
        return self._page(limit, offset)

    def current_user_playlists(self, limit, offset=0):
        return self._page(limit, offset)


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


LISTS = [{"name": "Rock Classics", "id": "a" * 22}, {"name": "Jazz", "id": "b" * 22}, {"name": "supercalifragilisticexpialidocious", "id": "x"}]


@pytest.mark.parametrize("text, expected", [
    ("1", "a" * 22), ("2", "b" * 22), ("4", None), ("0", None), ("jazz", "b" * 22), (" ROCK ", "a" * 22), ("nothing", None),
    ("c" * 22, "c" * 22), (f"https://open.spotify.com/playlist/{ID}", ID), ("supercalifragilisticexpialidocious", "x")])
def test_find_playlist(text, expected):
    assert playlists.find_playlist(text, LISTS) == expected


GETTERS = {
    "playlist": (lambda sp, **kw: tracks.get_playlist_tracks(sp, ID, **kw), 100, spotify_item),
    "liked": (lambda sp, **kw: tracks.get_liked_songs(sp, **kw), 50, spotify_item),
    "playlists": (lambda sp, **kw: playlists.get_playlists(sp, **kw), 50, playlist),
}


@pytest.fixture(params=GETTERS)
def getter(request):
    return GETTERS[request.param]


def test_reads_every_page(getter):
    get, page, make = getter
    sp = FakeSpotify([make(n) for n in range(page * 2 + 5)])
    result = get(sp)
    assert len(result) == page * 2 + 5
    assert sp.calls == [(page, 0), (page, page), (page, page * 2)]


def test_empty_library(getter):
    assert getter[0](FakeSpotify()) == []


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500])
def test_api_errors(getter, status):
    with pytest.raises(SpotifyError, match="Spotify API: nope") as failure:
        getter[0](FakeSpotify(failure=error(status)))
    assert failure.value.status == status


def test_error_on_a_later_page_gives_no_partial_list(getter):
    get, page, make = getter
    with pytest.raises(SpotifyError):
        get(FakeSpotify([make(n) for n in range(page * 2)], failure=error(500), fail_at=1))


def test_unexpected_errors(getter):
    for sp in [FakeSpotify(failure=OSError("offline")), FakeSpotify([42])]:
        with pytest.raises(SpotifyError) as failure:
            getter[0](sp)
        assert failure.value.status is None


@pytest.mark.parametrize("source", ["playlist", "liked"])
def test_track_format(source):
    """Every later step depends on these exact fields"""
    result = GETTERS[source][0](FakeSpotify([spotify_item(3, artists=[{"name": "A"}, {"name": "B"}])]))
    assert result == [track(3, artists=["A", "B"], **{**NOTHING_MORE, "artist_ids": [None, None]})]


def test_biggest_cover_is_saved():
    album = {"images": [{"url": "640", "width": 640}, {"url": "300", "width": 300}]}
    songs = tracks.get_playlist_tracks(FakeSpotify([spotify_item(1, album=album), spotify_item(2, album={"images": []})]), ID)
    assert [song["cover_url"] for song in songs] == ["640", None]


@pytest.mark.parametrize("source", ["playlist", "liked"])
def test_removed_songs_are_dropped(source):
    assert len(GETTERS[source][0](FakeSpotify([{"track": None}, spotify_item(1), None]))) == 1


@pytest.mark.parametrize("source", ["playlist", "liked"])
def test_current_field_names(source):
    """Spotify renamed "track" to "item" and, for playlists, "tracks" to "items". Both work"""
    song = spotify_item(1)["track"]
    for item in ({"item": song}, {"item": song, "track": None}, {"item": None, "track": song}):
        assert GETTERS[source][0](FakeSpotify([item])) == [track(1, **NOTHING_MORE)]
    new = playlist(2)
    new["items"] = new.pop("tracks")
    assert playlists.get_playlists(FakeSpotify([new, None])) == playlists.get_playlists(FakeSpotify([playlist(2)]))


def test_unknown_format_is_an_error(getter):
    """Not an empty list, which would replace an earlier export"""
    item = {key: value for key, value in getter[2](1).items() if key not in ("track", "tracks")}
    with pytest.raises(SpotifyError, match="unknown format"):
        getter[0](FakeSpotify([item]))
    sp = FakeSpotify()
    sp._page = lambda limit, offset: {"next": None}
    with pytest.raises(SpotifyError, match="unknown format"):
        getter[0](sp)


def test_incomplete_song():
    item = {"track": {"name": "Demo", "artists": [{"name": None}, {"name": "A"}], "album": None, "external_urls": None, "external_ids": None}}
    song = tracks.get_liked_songs(FakeSpotify([item]))[0]
    assert (song["name"], song["artists"], song["album"], song["isrc"], song["spotify_url"]) == ("Demo", ["A"], None, None, None)


def test_invalid_playlist():
    with pytest.raises(SpotifyError, match="Invalid playlist"):
        tracks.get_playlist_tracks(FakeSpotify(), "nope")


def test_playlist_format():
    assert playlists.get_playlists(FakeSpotify([playlist(2)])) == [{
        "name": "List 2", "id": "id2", "tracks": 2, "public": True, "url": "url2", "owner": "Me", "snapshot_id": "s"}]


@pytest.mark.parametrize("limit, pages", [(3, 1), (50, 1), (51, 2), (500, 3)])
def test_liked_songs_limit(limit, pages):
    sp = FakeSpotify([spotify_item(n) for n in range(120)])
    assert len(tracks.get_liked_songs(sp, limit=limit)) == min(limit, 120)
    assert len(sp.calls) == pages


def test_liked_songs_path():
    folder, path = tracks.liked_songs_path("base")
    assert re.fullmatch(r"base/liked_songs_(\d\d-\d\d-\d\d)/liked_songs_\1\.json", path) and path.startswith(folder)


class TestAuth:
    @pytest.fixture
    def login(self, monkeypatch, tmp_path):
        """A saved login that is too old. login.reply: Spotify's answer when it is renewed"""
        state = SimpleNamespace(reply={"access_token": "new", "expires_in": 3600}, code=200, requests=[], cache=auth.SPOTIFY_LOGIN)
        state.cache.parent.mkdir()
        state.cache.write_text(json.dumps({"access_token": "old", "refresh_token": "r", "expires_at": 1, "scope": auth.SCOPE}))

        def post(session, url, data, **kwargs):
            state.requests.append(data["grant_type"])
            response = requests.Response()
            first = data["grant_type"] == "refresh_token"
            response.status_code = state.code if first else 200
            response._content = json.dumps(state.reply if first else {
                "access_token": "browser", "refresh_token": "r2", "expires_in": 3600}).encode()
            return response

        monkeypatch.setattr(requests.Session, "post", post)
        monkeypatch.setattr(auth.SpotifyOAuth, "get_auth_response", lambda self: "code")
        state.saved = lambda: json.loads(state.cache.read_text())["access_token"]
        return state

    def test_asks_for_all_scopes(self):
        assert auth.connect_spotify().auth_manager.scope == auth.SCOPE
        assert {"playlist-read-private", "user-library-read"} <= set(auth.SCOPE.split())

    def test_old_login_is_renewed_without_the_browser(self, login):
        auth.connect_spotify()
        assert (login.requests, login.saved()) == (["refresh_token"], "new")

    def test_revoked_login_opens_the_browser(self, login, caplog):
        login.reply, login.code = {"error": "invalid_grant", "error_description": "Refresh token revoked"}, 400
        auth.connect_spotify()
        assert (login.requests, login.saved()) == (["refresh_token", "authorization_code"], "browser")
        assert "log in again" in caplog.text

    def test_other_problems_keep_the_login(self, login):
        login.reply, login.code = {"error": "invalid_client"}, 400
        with pytest.raises(LoginError, match="invalid_client"):
            auth.connect_spotify()
        assert (login.requests, login.saved()) == (["refresh_token"], "old")

    def test_missing_settings(self, monkeypatch):
        monkeypatch.delenv("SPOTIPY_CLIENT_ID")
        with pytest.raises(LoginError, match="client_id"):
            auth.connect_spotify()

    def test_login_of_an_earlier_version_is_taken_over(self, login):
        auth.OLD_SPOTIFY_LOGIN.parent.mkdir()
        login.cache.rename(auth.OLD_SPOTIFY_LOGIN)
        auth.connect_spotify()
        assert (login.requests, login.saved()) == (["refresh_token"], "new")
        assert auth.OLD_SPOTIFY_LOGIN.exists()

    def test_login_in_another_place(self, login, tmp_path):
        """The login of an earlier version isn't used there: it could be another account"""
        auth.OLD_SPOTIFY_LOGIN.parent.mkdir()
        auth.OLD_SPOTIFY_LOGIN.write_text(login.cache.read_text())
        other = tmp_path / "other" / "spotify.json"
        auth.connect_spotify(other)
        assert not other.exists() and login.requests == []
        other.write_text(login.cache.read_text())
        auth.connect_spotify(other)
        assert json.loads(other.read_text())["access_token"] == "new" and login.saved() == "old"

    @pytest.mark.parametrize("address", ["https://example.com/callback", "http://127.0.0.1/callback"])
    def test_never_asks_in_the_terminal(self, login, monkeypatch, address):
        monkeypatch.undo()
        monkeypatch.setenv("SPOTIPY_REDIRECT_URI", address)
        monkeypatch.setattr("webbrowser.open", lambda *a, **k: True)
        monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("asked for input"))
        browser = auth.BrowserLogin(client_id="a", client_secret="b", scope=auth.SCOPE)
        with pytest.raises(LoginError, match="SPOTIPY_REDIRECT_URI"):
            browser.get_auth_response()

    def test_login_error_during_a_request_stays_one(self):
        with pytest.raises(LoginError):
            playlists.get_playlists(FakeSpotify(failure=LoginError("no login")))


class Forgetful(FakeSpotify):
    """Says there are more songs than it sends, for the first lists"""
    def __init__(self, items, incomplete):
        super().__init__(items)
        self.lists, self.incomplete = 0, incomplete

    def _page(self, limit, offset):
        self.lists += offset == 0
        every = self.items
        self.items = every[:-1] if self.lists <= self.incomplete else every
        page = {**super()._page(limit, offset), "total": len(every)}
        self.items = every
        return page


@pytest.mark.parametrize("incomplete, tries, lists, songs, warnings", [(0, 2, 1, 120, 0), (1, 2, 2, 120, 1), (5, 2, 2, 119, 2), (5, 1, 1, 119, 1)])
def test_incomplete_list_is_read_again(caplog, incomplete, tries, lists, songs, warnings):
    sp = Forgetful([spotify_item(n) for n in range(120)], incomplete)
    assert len(tracks.get_liked_songs(sp, tries=tries)) == songs
    assert sp.lists == lists and caplog.text.count("119 of 120 liked songs") == warnings
    sp.lists = 0
    assert len(tracks.get_playlist_tracks(sp, ID, tries)) == songs


def test_removed_songs_are_not_missing(caplog):
    sp = Forgetful([spotify_item(1), {"track": None}, None], 0)
    assert len(tracks.get_liked_songs(sp)) == 1 and sp.lists == 1 and "Spotify sent" not in caplog.text
