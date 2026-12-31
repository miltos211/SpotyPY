"""Finding a YouTube Music match for each Spotify track."""
from types import SimpleNamespace

import pytest

from tests.support.data import FRESH_STATE, track
from tests.support.modules import load

matching, music, errors = load("matching"), load("music"), load("errors")


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    waits = []
    monkeypatch.setattr(music.time, "sleep", waits.append)
    return waits


def hit(video_id="vid", title="Song", **extra):
    return {"videoId": video_id, "title": title, "artists": [{"name": "Artist", "id": "UC1"}], "thumbnails": [], **extra}


class FakeMusic:
    """songs: results of the song search. videos: of the video search. anything: of the general search"""
    def __init__(self, songs=(), anything=(), error=None, videos=()):
        self.songs, self.anything, self.error, self.queries, self.videos = songs, anything, error, [], videos

    def search(self, query, filter=None, limit=None):
        self.queries.append((query, filter))
        if self.error:
            raise self.error
        found = {"songs": self.songs, "videos": self.videos}.get(filter, self.anything)
        return found(query) if callable(found) else list(found)

    def get_home(self):
        return []


@pytest.mark.parametrize("name, artists, query", [
    ("Song", ["A", "B"], "A Song"),
    ("Song", [], "Song"),
    ("Song - Remaster", ["A"], "A Song"),
    ("Song - 2005 Remaster", ["A"], "A Song"),
    ("Song - Radio Version", ["A"], "A Song"),
    ("Song (Live)", ["A"], "A Song (Live)"),
    ("", ["A"], ""),
])
def test_query(name, artists, query):
    assert matching.build_search_query({"name": name, "artists": artists}) == query


@pytest.mark.parametrize("suffix", ["2011 Remaster", "Remastered", "Remastered 2009", "2015 Remastered Version"])
def test_query_removes_any_remaster_year(suffix):
    assert matching.build_search_query({"name": f"Song - {suffix}", "artists": ["A"]}) == "A Song"


def test_query_keeps_remix():
    assert "Remix" in matching.build_search_query({"name": "Song - Remix", "artists": ["A"]})


def test_metadata_format():
    """The download and playlist steps depend on this exact shape"""
    thumbs = [{"url": f"u{n}", "width": n, "height": n} for n in (1, 2, 3, 4)]
    assert matching.to_youtube_format(hit(thumbnails=thumbs)) == {
        "kind": "youtube#searchResult",
        "etag": "ytmusic_vid",
        "id": {"kind": "youtube#video", "videoId": "vid"},
        "snippet": {
            "publishedAt": "2024-01-01T00:00:00Z", "channelId": "UC1", "title": "Song",
            "description": "Provided by YouTube Music API - Song",
            "thumbnails": {name: thumbs[i] for i, name in enumerate(("default", "medium", "high"))},
            "channelTitle": "Artist - Topic", "liveBroadcastContent": "none",
            "publishTime": "2024-01-01T00:00:00Z",
        },
    }


def test_metadata_from_other_id_field():
    assert matching.to_youtube_format({"id": "x"})["id"]["videoId"] == "x"
    assert matching.to_youtube_format({"videoId": None}) is None


def test_metadata_without_artists():
    assert matching.to_youtube_format(hit(artists=[]))


def test_song_search_comes_first():
    yt = FakeMusic(songs=[hit("song")], anything=[hit("video")])
    assert music.search_music(yt, "q")[0]["videoId"] == "song"
    assert yt.queries == [("q", "songs")]


def test_general_search_as_fallback():
    yt = FakeMusic(anything=[hit("video")])
    assert music.search_music(yt, "q")[0]["videoId"] == "video"
    assert yt.queries == [("q", "songs"), ("q", None)]


@pytest.mark.parametrize("message, hint", [
    ("HTTP 429", "rate limited"), ("quota gone", "rate limited"), ("401", "authentication failed"),
    ("Timeout", "timeout"), ("403", "forbidden"), ("weird", "Unknown")])
def test_search_errors_explain_the_problem(caplog, message, hint):
    with pytest.raises(errors.YouTubeError, match=message):
        music.search_music(FakeMusic(error=RuntimeError(message)), "q" * 101)
    assert hint in caplog.text


def test_rate_limit(monkeypatch, no_waiting):
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(music.time, "time", lambda: clock.now)
    monkeypatch.setattr(music, "last_request_time", 0)
    for _ in range(2):
        music._request(lambda q: {}, "q")
    assert no_waiting == [pytest.approx(0.1)]
    clock.now += 1
    music._request(lambda q: None, "q")
    assert len(no_waiting) == 1


def test_enriched_track():
    result = matching.match_track(FakeMusic([hit("a"), hit("b")]), track(1), 1, 1)
    assert result["spotify"] == track(1)
    assert result["youtube"]["id"]["videoId"] == "a"
    assert result["download_state"] == FRESH_STATE


@pytest.mark.parametrize("yt, song", [
    (FakeMusic(), track(1)), (FakeMusic([hit(None)]), track(1)), (FakeMusic([hit()]), track(1, name=""))],
    ids=["no-results", "no-video-id", "no-title"])
def test_unmatched_track_is_kept(yt, song):
    result = matching.match_track(yt, song, 1, 1)
    assert (result["spotify"], result["youtube"], result["download_state"]) == (song, None, FRESH_STATE)


ENRICHERS = {
    "sequential": matching.match_sequential,
    "threaded": lambda tracks, yt: matching.match_threaded(tracks, yt, 4),
}


@pytest.mark.parametrize("enrich", ENRICHERS.values(), ids=ENRICHERS)
def test_order_and_pairing(enrich):
    """Every track must keep its own match, also with threads"""
    yt = FakeMusic(songs=lambda query: [hit(f"id of {query}")])
    result = enrich([track(n) for n in range(30)], yt)
    assert [r["youtube"]["id"]["videoId"] for r in result] == [f"id of Artist {n} Song {n}" for n in range(30)]


def test_unusable_thumbnail_is_left_out():
    images = [{}, None, {"url": "x"}]
    assert list(matching.to_youtube_format(hit(thumbnails=images))["snippet"]["thumbnails"]) == ["high"]


def test_one_bad_track_does_not_stop_threads():
    yt = FakeMusic(songs=lambda query: [hit(thumbnails=5 if "Song 1" in query else [])])
    result = ENRICHERS["threaded"]([track(1), track(2)], yt)
    assert [bool(r["youtube"]) for r in result] == [False, True]


def test_one_bad_track_does_not_stop_sequential():
    yt = FakeMusic(songs=lambda query: [hit(thumbnails=5 if "Song 1" in query else [])])
    result = ENRICHERS["sequential"]([track(1), track(2)], yt)
    assert [bool(r["youtube"]) for r in result] == [False, True]
    assert result[0]["download_state"] == FRESH_STATE and result[0]["search_failed"] and "search_failed" not in result[1]


class TestConnection:
    @pytest.fixture
    def login(self, monkeypatch):
        state = SimpleNamespace(working=set(), tried=[])

        def connect(source=None):
            state.tried.append(source)
            if source not in state.working:
                raise RuntimeError("denied")
            return FakeMusic()

        monkeypatch.setattr("ytmusicapi.YTMusic", connect)
        return state

    def test_no_login_needed(self, login, tmp_path):
        """An old oauth.json is ignored: ytmusicapi can't use it without the app's own credentials"""
        (tmp_path / "oauth.json").touch()
        login.working.add(None)
        assert music.connect_youtube_music() and login.tried == [None]

    def test_browser_headers(self, login, tmp_path):
        (tmp_path / "headers_auth.json").touch()
        login.working |= {None, "headers_auth.json"}
        assert music.connect_youtube_music() and login.tried == ["headers_auth.json"]

    def test_old_browser_headers(self, login, tmp_path):
        (tmp_path / "headers_auth.json").touch()
        login.working.add(None)
        assert music.connect_youtube_music() and login.tried == ["headers_auth.json", None]

    def test_unreachable(self, login):
        with pytest.raises(errors.YouTubeError, match="denied"):
            music.connect_youtube_music()
