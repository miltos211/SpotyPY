"""The Spotify export command."""
import json

import pytest

from tests.support.data import spotify_item
from tests.support.modules import load
from tests.unit.test_spotify import ID, FakeSpotify, playlist

exporter = load("exporter")
pytestmark = pytest.mark.usefixtures("logs")

LISTS = [{"name": "Rock Classics", "id": "a" * 22}, {"name": "Jazz", "id": "b" * 22}]


@pytest.fixture
def spotify(monkeypatch):
    class Library(FakeSpotify):
        def current_user_playlists(self, limit, offset=0):
            return {"items": [dict(playlist(3), name="Rock Classics", id="a" * 22)], "next": None}

    sp = Library([spotify_item(1), spotify_item(2)])
    monkeypatch.setattr(exporter, "get_authenticated_client", lambda: sp)
    return sp


def run(monkeypatch, *argv):
    monkeypatch.setattr("sys.argv", ["export", *map(str, argv)])
    return exporter.run_cli_mode(exporter.parse_arguments())


@pytest.mark.parametrize("text, expected", [
    ("1", "a" * 22), ("2", "b" * 22), ("3", None), ("0", None), ("jazz", "b" * 22), (" ROCK ", "a" * 22),
    ("nothing", None), ("c" * 22, "c" * 22)])
def test_find_playlist(text, expected):
    assert exporter.find_playlist(text, LISTS) == expected


@pytest.mark.known_bug("--playlist lowercases URLs and IDs, but Spotify IDs are case-sensitive")
def test_find_playlist_by_url():
    assert exporter.find_playlist(f"https://open.spotify.com/playlist/{ID}", LISTS) == ID


@pytest.mark.known_bug("a playlist whose name has a word of 22+ letters is mistaken for an ID")
def test_find_playlist_with_a_long_word():
    lists = [{"name": "supercalifragilisticexpialidocious", "id": "x"}]
    assert exporter.find_playlist("supercalifragilisticexpialidocious", lists) == "x"


@pytest.mark.parametrize("selector", [["-p", "rock"], ["-p", "1"], ["--playlist-id", ID],
                                      ["--playlist-url", f"https://open.spotify.com/playlist/{ID}"]])
def test_export(monkeypatch, spotify, tmp_path, selector):
    target = tmp_path / "out" / "x.json"
    assert run(monkeypatch, *selector, "-o", target) is True
    assert [t["name"] for t in json.loads(target.read_text())] == ["Song 1", "Song 2"]
    assert spotify.playlist_id == (ID if ID in selector[1] else "a" * 22)


@pytest.mark.parametrize("argv", [
    ["-p", "rock"], ["-o", "x.json"], ["-p", "nothing", "-o", "x.json"], ["--playlist-url", "bad", "-o", "x.json"],
    ["--playlist-id", "bad", "-o", "x.json"], ["-p", "rock", "-o", "/dev/null/x.json"],
    ["--liked-songs", "-o", "/dev/null/x.json"]])
def test_bad_options(monkeypatch, spotify, argv):
    assert run(monkeypatch, *argv) is False


def test_list(monkeypatch, spotify, logs):
    assert run(monkeypatch, "--list") is True
    assert "1. Rock Classics (3 tracks)" in logs.text()


def test_liked_songs(monkeypatch, spotify, tmp_path):
    assert run(monkeypatch, "--liked-songs", "--test-limit", "1") is True
    (written,) = (tmp_path / "out").glob("liked_songs_*/liked_songs_*.json")
    assert len(json.loads(written.read_text())) == 1
    assert run(monkeypatch, "--liked-songs", "-o", "mine.json") is True
    assert len(json.loads((tmp_path / "mine.json").read_text())) == 2


def test_spotify_failures(monkeypatch, spotify):
    monkeypatch.setattr(exporter, "get_liked_songs", lambda *a, **k: {"status": 500, "error": "x"})
    assert run(monkeypatch, "--liked-songs") is False
    monkeypatch.setattr(exporter, "get_user_playlists", lambda sp: {"status": 500, "error": "x"})
    assert run(monkeypatch, "-l") is False
    monkeypatch.setattr(exporter, "get_authenticated_client", lambda: 1 / 0)
    assert run(monkeypatch, "-l") is False
    exporter.run_interactive_mode()


def test_menu(spotify, tmp_path, answers, logs):
    answers("9", "2", "1", "2", "nothing", "2", "1", "/dev/null/x.json", "2", "1", "mine.json", "3", "1", "3", "", "0")
    exporter.run_interactive_mode()
    assert (tmp_path / "mine.json").exists()
    assert "run option 1 first" in logs.text()


@pytest.mark.known_bug("the menu crashes while reporting a failed export")
@pytest.mark.parametrize("step", ["playlist", "liked"])
def test_menu_survives_a_failed_export(monkeypatch, spotify, answers, step):
    failed = lambda *a, **k: {"status": 500, "error": "x"}
    monkeypatch.setattr(exporter, "get_liked_songs", failed)
    monkeypatch.setattr(exporter, "get_tracks_from_playlist", failed)
    answers(*(["1", "2", "1", "x.json", "0"] if step == "playlist" else ["3", "", "0"]))
    exporter.run_interactive_mode()


def test_menu_survives_a_failed_list(monkeypatch, spotify, answers):
    monkeypatch.setattr(exporter, "get_user_playlists", lambda sp: {"status": 500, "error": "x"})
    answers("1", "0")
    exporter.run_interactive_mode()


def test_main(monkeypatch, spotify, answers):
    def code(*argv):
        monkeypatch.setattr("sys.argv", ["export", *argv])
        with pytest.raises(SystemExit) as stop:
            exporter.main()
        return stop.value.code
    assert code("-l", "-q") == 0
    assert code("-p", "nothing", "-o", "x.json") == 1
    for error in (KeyboardInterrupt, RuntimeError):
        def fail():
            raise error
        monkeypatch.setattr(exporter, "run_interactive_mode", fail)
        assert code() == 1
