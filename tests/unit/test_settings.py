"""The options of Search and Download: what they change, and which values are refused."""
from types import SimpleNamespace

import pytest

from spotyt import Download, Export, Pipeline, Search
from tests.support.data import entry, track
from tests.support.modules import load
from tests.unit.test_search import FakeMusic, hit

matching, music, pool, worker, ytdlp = load("matching"), load("music"), load("pool"), load("worker"), load("ytdlp")


@pytest.mark.parametrize("options", [
    {"length_difference": -1}, {"length_difference": "5"}, {"length_difference": float("nan")}, {"pause": -0.1},
    {"pause": None}, {"candidates": 0}, {"candidates": 2.5}, {"candidates": True},
    {"max_length_difference": -1}, {"max_length_difference": "x"}, {"explicit": "yes"}, {"explicit": None}, {"warn_after_empty": -1}])
def test_unusable_search_settings(options):
    with pytest.raises(ValueError, match=next(iter(options))):
        Search(**options)


@pytest.mark.parametrize("options", [
    {"quality": -1}, {"quality": 11}, {"quality": 1.5}, {"quality": True}, {"quality": "0"}, {"quality": "best"},
    {"quality": "31K"}, {"quality": "321K"}, {"quality": "192K --exec x"}, {"speed_limit": 0}, {"speed_limit": "1M"},
    {"sleep": 5}, {"sleep": (5,)}, {"sleep": (15, 5)}, {"sleep": (-1, 5)}, {"sleep": ("5", "15")},
    {"timeout": 15}, {"timeout": None}, {"lyrics_timeout": 0}, {"pace": 10}, {"pace": (20, 10)}, {"pace": (-1, 5)},
    {"free_songs": -1}, {"free_songs": 1.5}, {"free_songs": True}, {"pauses": 60}, {"pauses": (60, -1)}, {"pauses": "60"}, {"pauses": None},
    {"retry_every": 5}, {"retry_every": "1h"}, {"retry_every": True}])
def test_unusable_download_settings(options):
    with pytest.raises(ValueError, match=next(iter(options))):
        Download(**options)


@pytest.mark.parametrize("tries", [0, 1.5, True, None])
def test_unusable_export_settings(tries):
    with pytest.raises(ValueError, match="tries"):
        Export(tries=tries)


def test_usual_settings():
    """Changing one of these changes what everybody gets"""
    assert Search() == Search(length_difference=5, max_length_difference=30, explicit="same", candidates=5, warn_after_empty=10, pause=0.1)
    assert Export() == Export(tries=2)
    assert Download() == Download(quality=0, speed_limit=1, sleep=(5, 15), timeout=300, lyrics_fallback=True, lyrics_timeout=30,
                                  pace=(10, 20), free_songs=50, pauses=(120, 300, 900), retry_every=None)
    pipeline = Pipeline()
    assert (pipeline.search_settings, pipeline.download_settings) == (Search(), Download())


def test_login_folder(monkeypatch, tmp_path):
    used = []
    monkeypatch.setattr(load("spotify_auth"), "connect_spotify", used.append)
    monkeypatch.setattr(load("youtube_auth"), "connect_youtube", used.append)
    monkeypatch.setenv("HOME", str(tmp_path))
    for pipeline in (Pipeline(), Pipeline(login_folder="~/mine")):
        assert (pipeline._spotify, pipeline._youtube) == (None, None)
    assert used == [None, None, (tmp_path / "mine/spotify.json").resolve(), (tmp_path / "mine/youtube.json").resolve()]


def command_options(settings):
    command = ytdlp._build_command("url", "folder", "mp3", "Song", settings)
    return dict(zip(command, command[1:]))


def test_usual_command():
    """Exactly what version 1.0.0 ran, but without its user agent"""
    assert ytdlp._build_command("url", "folder", "mp3", "Song", Download()) == [
        "yt-dlp", "-x", "--audio-format", "mp3", "--audio-quality", "0", "--no-playlist", "--ignore-errors", "--force-overwrites",
        "--sleep-interval", "5", "--max-sleep-interval", "15", "--limit-rate", "1M", "--concurrent-fragments", "2", "--js-runtimes", "node", "-o", "folder/Song.%(ext)s", "url"]


def test_other_command():
    options = command_options(Download(quality="192K", speed_limit=0.5, sleep=(0, 2.5)))
    assert options["--audio-quality"] == "192K" and options["--limit-rate"] == "0.5M"
    assert (options["--sleep-interval"], options["--max-sleep-interval"]) == ("0", "2.5")
    assert "--limit-rate" not in command_options(Download(speed_limit=None))


@pytest.mark.parametrize("command", [Download(), Download(quality="320K", speed_limit=0.01, sleep=(0, 0)), Download(quality=10, speed_limit=None)])
def test_yt_dlp_understands_them(command):
    from yt_dlp import parse_options
    options = parse_options(ytdlp._build_command("url", "folder", "mp3", "Song", command)[1:]).ydl_opts
    assert options["ratelimit"] == (command.speed_limit and round(command.speed_limit * 1024 ** 2))
    assert (options["sleep_interval"], options["max_sleep_interval"]) == command.sleep
    assert options["postprocessors"][0]["preferredquality"] == str(command.quality).removesuffix("K")


def test_length_difference():
    song = track(1, name="Electric Feel", artists=["MGMT"], duration_ms=200_000)
    yt = FakeMusic([hit(title="Electric Feel", artists=[{"name": "Somebody"}], duration_seconds=208)])
    assert matching.match_track(yt, song, 1, 1)["youtube"] is None
    assert matching.match_track(yt, song, 1, 1, Search(length_difference=8))["youtube"]
    assert matching.match_track(yt, song, 1, 1, Search(length_difference=7))["youtube"] is None


def test_candidates():
    """The sixth video is the song"""
    yt = FakeMusic([hit(f"id{n}", "Unrelated", artists=[]) for n in range(5)] + [hit("song", "Song 1", artists=[{"name": "Artist 1"}])])
    assert matching.match_track(yt, track(1), 1, 1)["youtube"] is None
    assert matching.match_track(yt, track(1), 1, 1, Search(candidates=6))["youtube"]["id"]["videoId"] == "song"


@pytest.mark.parametrize("threads", [0, 2])
def test_pause(monkeypatch, threads):
    clock, waits = SimpleNamespace(now=100.0), []
    monkeypatch.setattr(music.time, "time", lambda: clock.now)
    monkeypatch.setattr(music.time, "sleep", waits.append)
    monkeypatch.setattr(music, "last_request_time", 0)
    yt, tracks = FakeMusic([hit()]), [track(1), track(2)]
    if threads:
        matching.match_threaded(tracks, yt, threads, Search(pause=2))
    else:
        matching.match_sequential(tracks, yt, Search(pause=2))
    assert waits and all(wait == pytest.approx(2) for wait in waits)


@pytest.mark.parametrize("threads", [0, 2])
def test_download_settings_reach_yt_dlp(monkeypatch, tmp_path, threads):
    """Also the timeouts, and the search for a lyrics video"""
    runs = []

    def run_command(command, timeout, stop=None):
        runs.append(("search" if "--get-id" in command else command[command.index("--audio-quality") + 1], timeout))
        return SimpleNamespace(returncode=1, stdout="", stderr="ERROR: Video unavailable")

    monkeypatch.setattr(ytdlp, "run_command", run_command)
    monkeypatch.setattr(ytdlp.shutil, "which", lambda name: name)

    def download(settings):
        runs.clear()
        if threads:
            return pool.download_threaded([entry(1)], str(tmp_path), threads, settings=settings)
        return pool.download_sequential([entry(1)], str(tmp_path), settings=settings)

    assert download(Download(quality=5, timeout=60, lyrics_timeout=7))["failed"] == 1
    assert runs == [("5", 60)] + [("search", 7)] * 4
    assert download(Download(lyrics_fallback=False))["failed"] == 1
    assert runs == [("0", 300)]


def test_timeout_is_explained(monkeypatch, tmp_path):
    monkeypatch.setattr(ytdlp.shutil, "which", lambda name: name)

    def too_slow(command, timeout, stop):
        raise ytdlp.subprocess.TimeoutExpired(command, timeout)

    monkeypatch.setattr(ytdlp, "run_command", too_slow)
    assert "90 seconds" in ytdlp.run_yt_dlp("url", str(tmp_path), settings=Download(timeout=90))["error"]
