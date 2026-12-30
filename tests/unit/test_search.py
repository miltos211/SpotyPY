"""Finding a YouTube Music match for each Spotify track."""
import json
import subprocess
from types import SimpleNamespace

import pytest

from tests.support.data import FRESH_STATE, track
from tests.support.modules import load

search = load("search")
pytestmark = pytest.mark.usefixtures("logs")


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    waits = []
    monkeypatch.setattr(search.time, "sleep", waits.append)
    return waits


def hit(video_id="vid", title="Song", **extra):
    return {"videoId": video_id, "title": title, "artists": [{"name": "Artist", "id": "UC1"}], "thumbnails": [], **extra}


class FakeMusic:
    """songs: results of the song search. anything: results of the general search"""
    def __init__(self, songs=(), anything=(), error=None):
        self.songs, self.anything, self.error, self.queries = songs, anything, error, []

    def search(self, query, filter=None, limit=None):
        self.queries.append((query, filter))
        if self.error:
            raise self.error
        found = self.songs if filter == "songs" else self.anything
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
    assert search.build_search_query({"name": name, "artists": artists}) == query


@pytest.mark.known_bug("only the 2005 remaster suffix is removed, not other years")
def test_query_removes_any_remaster_year():
    assert search.build_search_query({"name": "Song - 2011 Remaster", "artists": ["A"]}) == "A Song"


@pytest.mark.known_bug("' - Remix' is removed, so a remix is matched to the original song")
def test_query_keeps_remix():
    assert "Remix" in search.build_search_query({"name": "Song - Remix", "artists": ["A"]})


def test_metadata_format():
    """The download and playlist steps depend on this exact shape"""
    thumbs = [{"url": f"u{n}", "width": n, "height": n} for n in (1, 2, 3, 4)]
    assert search.create_youtube_metadata(hit(thumbnails=thumbs)) == {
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
    assert search.create_youtube_metadata({"id": "x"})["id"]["videoId"] == "x"
    assert search.create_youtube_metadata({"videoId": None}) is None


@pytest.mark.known_bug("a result with an empty artist list raises IndexError")
def test_metadata_without_artists():
    assert search.create_youtube_metadata(hit(artists=[]))


def test_song_search_comes_first():
    yt = FakeMusic(songs=[hit("song")], anything=[hit("video")])
    assert search.search_youtube_music(yt, "q")[0]["videoId"] == "song"
    assert yt.queries == [("q", "songs")]


def test_general_search_as_fallback():
    yt = FakeMusic(anything=[hit("video")])
    assert search.search_youtube_music(yt, "q")[0]["videoId"] == "video"
    assert yt.queries == [("q", "songs"), ("q", None)]


@pytest.mark.parametrize("message, hint", [
    ("HTTP 429", "rate limited"), ("quota gone", "rate limited"), ("401", "authentication failed"),
    ("Timeout", "timeout"), ("403", "forbidden"), ("weird", "Unknown")])
def test_search_errors_give_no_results_and_a_hint(logs, message, hint):
    assert search.search_youtube_music(FakeMusic(error=RuntimeError(message)), "q" * 101) == []
    assert hint in logs.text()


def test_rate_limit(monkeypatch, no_waiting):
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(search.time, "time", lambda: clock.now)
    monkeypatch.setattr(search, "last_request_time", 0)
    for _ in range(2):
        search.rate_limited_request(lambda q: {}, "q")
    assert no_waiting == [pytest.approx(0.1)]
    clock.now += 1
    search.rate_limited_request(lambda q: None, "q")
    assert len(no_waiting) == 1


def test_enriched_track():
    result = search.enrich_track_with_youtube(FakeMusic([hit("a"), hit("b")]), track(1), 1, 1)
    assert result["spotify"] == track(1)
    assert result["youtube"]["id"]["videoId"] == "a"
    assert result["download_state"] == FRESH_STATE


@pytest.mark.parametrize("yt, song", [
    (FakeMusic(), track(1)), (FakeMusic([hit(None)]), track(1)), (FakeMusic([hit()]), track(1, name=""))],
    ids=["no-results", "no-video-id", "no-title"])
def test_unmatched_track_is_kept(yt, song):
    result = search.enrich_track_with_youtube(yt, song, 1, 1)
    assert (result["spotify"], result["youtube"], result["download_state"]) == (song, None, FRESH_STATE)


ENRICHERS = {
    "sequential": search.enrich_tracks_with_youtube_music_sequential,
    "threaded": lambda tracks, yt: search.enrich_tracks_with_youtube_music_threaded(tracks, yt, 4),
    "default": search.enrich_tracks_with_youtube_music,
}


@pytest.mark.parametrize("enrich", ENRICHERS.values(), ids=ENRICHERS)
def test_order_and_pairing(enrich):
    """Every track must keep its own match, also with threads"""
    yt = FakeMusic(songs=lambda query: [hit(f"id of {query}")])
    result = enrich([track(n) for n in range(30)], yt)
    assert [r["youtube"]["id"]["videoId"] for r in result] == [f"id of Artist {n} Song {n}" for n in range(30)]


def test_one_bad_track_does_not_stop_threads():
    yt = FakeMusic(songs=lambda query: [hit(artists=[] if "Song 1" in query else [{"name": "A"}])])
    result = ENRICHERS["threaded"]([track(1), track(2)], yt)
    assert [bool(r["youtube"]) for r in result] == [False, True]


@pytest.mark.known_bug("without threads, one bad search result stops the whole run and nothing is saved")
def test_one_bad_track_does_not_stop_sequential():
    yt = FakeMusic(songs=lambda query: [hit(artists=[] if "Song 1" in query else [{"name": "A"}])])
    assert len(ENRICHERS["sequential"]([track(1), track(2)], yt)) == 2


def cli(monkeypatch, *argv):
    monkeypatch.setattr("sys.argv", ["search", *map(str, argv)])
    return search.parse_arguments()


class TestCommand:
    @pytest.fixture
    def source(self, tmp_path):
        path = tmp_path / "list.json"
        path.write_text(json.dumps([track(1), track(2, name="Ζ")]))
        return path

    @pytest.fixture(autouse=True)
    def music(self, monkeypatch):
        monkeypatch.setattr(search, "setup_ytmusic", lambda: FakeMusic([hit()]))

    @pytest.mark.parametrize("threads", [0, 3])
    def test_writes_enriched_json(self, monkeypatch, source, tmp_path, capsys, threads):
        target = tmp_path / "new" / "result.json"
        assert search.run_cli_mode(cli(monkeypatch, "-i", source, "-o", target, "-t", threads)) is True
        written = json.loads(target.read_text(encoding="utf-8"))
        assert [set(e) for e in written] == [{"spotify", "youtube", "download_state"}] * 2
        assert "Found YouTube matches: 2" in capsys.readouterr().out

    def test_default_output(self, monkeypatch, source, tmp_path):
        assert search.run_cli_mode(cli(monkeypatch, "-i", source))
        assert (tmp_path / "enriched_output.json").exists()

    @pytest.mark.parametrize("content", [None, "[]", "{broken"])
    def test_bad_input(self, monkeypatch, tmp_path, content):
        path = tmp_path / "bad.json"
        if content is not None:
            path.write_text(content)
        assert search.run_cli_mode(cli(monkeypatch, "-i", path)) is False

    @pytest.mark.parametrize("extra", [["-t", "9"], ["-t", "-1"], ["-o", "/dev/null/x.json"]])
    def test_bad_options(self, monkeypatch, source, extra):
        assert search.run_cli_mode(cli(monkeypatch, "-i", source, *extra)) is False

    def test_output_is_a_folder(self, monkeypatch, source, tmp_path):
        assert search.run_cli_mode(cli(monkeypatch, "-i", source, "-o", tmp_path)) is False

    def test_no_login(self, monkeypatch, source):
        monkeypatch.setattr(search, "setup_ytmusic", lambda: None)
        assert search.run_cli_mode(cli(monkeypatch, "-i", source)) is False

    @pytest.mark.parametrize("choice", [["1", "2"], ["2"]])
    def test_menu(self, source, tmp_path, answers, choice):
        method, *threads = choice
        answers("9", method, "missing.json", method, str(source), *threads, "n")
        search.run_interactive_mode()
        assert len(json.loads((tmp_path / "enriched_output.json").read_text())) == 2

    def test_menu_exit_and_bad_files(self, tmp_path, answers):
        (tmp_path / "bad.json").write_text("{")
        (tmp_path / "empty.json").write_text("[]")
        answers("1", "bad.json", "1", "empty.json", "0")
        search.run_interactive_mode()

    def test_thread_prompt(self, answers):
        answers("0", "9", "x", "4")
        assert search.prompt_thread_count() == 4
        answers("")
        assert search.prompt_thread_count() == 3

    @pytest.mark.parametrize("result, code", [(True, 0), (False, 1), (KeyboardInterrupt, 1), (RuntimeError, 1)])
    def test_exit_code(self, monkeypatch, result, code):
        def run(args):
            if isinstance(result, bool):
                return result
            raise result
        monkeypatch.setattr(search, "run_cli_mode", run)
        monkeypatch.setattr("sys.argv", ["search", "-i", "x", "-q"])
        with pytest.raises(SystemExit) as stop:
            search.main()
        assert stop.value.code == code


class TestLogin:
    """Order: oauth.json, new login, headers_auth.json, no login"""
    @pytest.fixture
    def login(self, monkeypatch):
        state = SimpleNamespace(working=set(), tried=[], code=1, creates=False, error=None)

        def music(source=None):
            state.tried.append(source)
            if source not in state.working:
                raise RuntimeError("denied")
            return FakeMusic()

        def run(cmd, **kwargs):
            state.tried.append("setup")
            if state.error:
                raise state.error
            if state.creates:
                open("oauth.json", "w").close()
                state.working.add("oauth.json")
            return SimpleNamespace(returncode=state.code, stdout="out", stderr="err")

        monkeypatch.setattr(search, "YTMusic", music)
        monkeypatch.setattr(search.subprocess, "run", run)
        return state

    def test_existing_login(self, login, tmp_path):
        (tmp_path / "oauth.json").touch()
        login.working.add("oauth.json")
        assert search.setup_ytmusic() and login.tried == ["oauth.json"]

    def test_new_login(self, login):
        login.code, login.creates = 0, True
        assert search.setup_ytmusic() and login.tried == ["setup", "oauth.json"]

    def test_browser_headers(self, login, tmp_path):
        (tmp_path / "oauth.json").touch()
        (tmp_path / "headers_auth.json").touch()
        login.working.add("headers_auth.json")
        assert search.setup_ytmusic() and login.tried == ["oauth.json", "setup", "headers_auth.json"]

    @pytest.mark.parametrize("error", [None, subprocess.TimeoutExpired("x", 1)])
    def test_without_login(self, login, error):
        login.error = error
        login.working.add(None)
        assert search.setup_ytmusic() and login.tried == ["setup", None]

    @pytest.mark.known_bug("the login error handler calls logger.exception, which the scripts' logger doesn't have")
    def test_without_login_after_a_crash(self, login):
        login.error = OSError("x")
        login.working.add(None)
        assert search.setup_ytmusic()

    def test_nothing_works(self, login, tmp_path):
        login.code = 0
        assert search.setup_ytmusic() is None
        (tmp_path / "oauth.json").touch()
        (tmp_path / "headers_auth.json").touch()
        assert search.setup_ytmusic() is None
