"""When videos may be requested: the pace, and the pauses when YouTube blocks us."""
import threading
from pathlib import Path

import pytest

from tests.support.data import entry, make_mp3
from tests.support.modules import load

errors, pace, pool, settings, worker = load("errors"), load("pace"), load("pool"), load("settings"), load("worker")
OK, BROKEN = {"status": 200}, {"status": 500, "error": "x"}
BOT = {"status": 429, "error": "blocked", "refused": "bot check"}
FORBIDDEN = {"status": 500, "error": "403", "refused": "403"}


@pytest.fixture
def new(clock, monkeypatch):
    """Without the random part: always the middle"""
    monkeypatch.setattr(pace.random, "uniform", lambda low, high: (low + high) / 2)

    def create(**options):
        return pace.Pace(settings.Download(**options), threading.Event())
    return create


def request(waiting, clock, result=OK, video="a"):
    """One request that takes no time. Returns (seconds waited for it, try again?)"""
    began = clock.now
    turn = waiting.wait_for_turn()
    return round(clock.now - began, 1), waiting.finish(turn, video, result)


def waits(waiting, clock, count):
    return [request(waiting, clock)[0] for _ in range(count)]


@pytest.mark.parametrize("options, expected", [
    ({"free_songs": 2}, [0, 2.5, 15, 15]), ({"free_songs": 0}, [0, 15, 15, 15]),
    ({"pace": (4, 8), "free_songs": 0}, [0, 6, 6, 6]), ({"pace": None}, [0, 0, 0, 0])])
def test_pace(new, clock, options, expected):
    assert waits(new(**options), clock, 4) == expected


def test_pace_is_random(clock):
    waiting = pace.Pace(settings.Download(free_songs=0), threading.Event())
    gaps = waits(waiting, clock, 60)[1:]
    assert 10 <= min(gaps) < 13 and 17 < max(gaps) <= 20


def test_a_slow_download_is_already_enough_time(new, clock):
    waiting = new(free_songs=0)
    turn = waiting.wait_for_turn()
    clock.now += 60
    waiting.finish(turn, "a", OK)
    assert request(waiting, clock)[0] == 0


def test_pauses_get_longer_until_the_run_stops(new, clock):
    waiting = new()
    assert request(waiting, clock, BOT) == (0, True)
    assert [request(waiting, clock, BOT) for _ in range(2)] == [(120, True), (300, True)]
    turn = waiting.wait_for_turn()
    with pytest.raises(errors.YouTubeBlocked, match="bot check.*after the longest pause"):
        waiting.finish(turn, "a", BOT)
    assert waiting.paused_seconds() == 120 + 300 + 900


def test_keeps_trying(new, clock):
    """Waits an hour after each block, and goes on at the normal pace when a song works"""
    waiting = new(retry_every=3600)
    waited = [request(waiting, clock, BOT) for _ in range(6)]
    assert waited == [(0, True), (120, True), (300, True), (900, True), (3600, True), (3600, True)]
    assert waits(waiting, clock, 3) == [3600, 15, 15]
    request(waiting, clock, BOT)
    assert request(waiting, clock)[0] == 3600, "short pauses only after a calm time"
    waits(waiting, clock, 9)
    request(waiting, clock, BOT)
    assert request(waiting, clock)[0] == 120


def test_keeps_trying_until_stopped(new, clock):
    waiting = new(pauses=(), retry_every=3600)
    request(waiting, clock, BOT)
    waiting._stop.set()
    assert waiting.wait_for_turn() is None


def test_no_pauses(new):
    waiting = new(pauses=())
    with pytest.raises(errors.YouTubeBlocked) as stop:
        waiting.finish(waiting.wait_for_turn(), "a", BOT)
    assert "pause" not in str(stop.value)


@pytest.mark.parametrize("calm, next_pause", [(9, 300), (10, 120)])
def test_short_pauses_again_after_a_calm_time(new, clock, calm, next_pause):
    waiting = new()
    request(waiting, clock, BOT)
    assert waits(waiting, clock, calm) == [120] + [15] * (calm - 1), "no free songs after a block"
    request(waiting, clock, BOT)
    assert request(waiting, clock)[0] == next_pause


def test_only_one_video_is_tried_after_a_pause(new, clock):
    waiting, started = new(), []
    request(waiting, clock, BOT)
    test_run = waiting.wait_for_turn()
    threads = [threading.Thread(target=lambda: started.append(waiting.wait_for_turn())) for _ in range(2)]
    [thread.start() for thread in threads]
    threads[0].join(0.2)
    assert started == [] and clock.now > 1120 + 15, "much time passed, but the result isn't there yet"
    waiting.finish(test_run, "a", OK)
    [thread.join(5) for thread in threads]
    assert len(started) == 2


@pytest.mark.parametrize("result", [BROKEN, None], ids=["broken-video", "crash"])
def test_an_unclear_try_is_followed_by_another(new, clock, result):
    waiting = new()
    request(waiting, clock, BOT)
    assert request(waiting, clock, result) == (120, False)
    assert request(waiting, clock) == (15, False)


def test_downloads_from_before_the_pause(new, clock):
    """All threads run into the same block. That is one block, not three, and an old success doesn't end the pause"""
    waiting = new()
    turns = [waiting.wait_for_turn() for _ in range(4)]
    results = [waiting.finish(turn, video, result) for turn, video, result in zip(turns, "abcd", (BOT, BOT, FORBIDDEN, OK))]
    assert results == [True, True, True, False]
    assert request(waiting, clock)[0] == 120


def test_forbidden_videos_in_a_row_are_a_block(new, clock):
    waiting = new()
    assert [request(waiting, clock, FORBIDDEN, video)[1] for video in "aa"] == [True, False], "could be this video"
    assert request(waiting, clock, FORBIDDEN, "b") == (2.5, True)
    assert request(waiting, clock)[0] == 120


def test_forbidden_videos_between_others_are_not(new, clock):
    """A video isn't tried again and again, just because others work"""
    waiting = new()
    again = [request(waiting, clock, result, video)[1] for video, result in
             [("a", FORBIDDEN), ("x", OK), ("a", FORBIDDEN), ("x", OK), ("b", FORBIDDEN), ("x", OK), ("b", FORBIDDEN)]]
    assert again == [True, False, False, False, True, False, False]
    assert waiting.paused_seconds() == 0


def test_stopped(new):
    waiting = new()
    waiting._stop.set()
    assert waiting.wait_for_turn() is None


class TestWholeRun:
    """All songs of a playlist, and YouTube that starts to block"""
    @pytest.fixture(params=[0, 3], ids=["sequential", "threaded"])
    def run(self, request, monkeypatch, tmp_path, web):
        web.cover()

        def download(songs, answer, **changes):
            lock, calls = threading.Lock(), []

            def run_yt_dlp(video_url, output_dir, custom_filename, **options):
                with lock:
                    calls.append(video_url[-11:])
                    result = answer(len(calls))
                return result or {"status": 200, "path": str(make_mp3(Path(output_dir, f"{custom_filename}.mp3")))}
            monkeypatch.setattr(worker, "run_yt_dlp", run_yt_dlp)
            monkeypatch.setattr(worker, "find_lyrics_video", lambda **options: pytest.fail("a block needs no other video"))
            self.calls = calls
            options = {"json_path": str(tmp_path / "list.json"), "settings": settings.Download(**changes)}
            if request.param:
                return pool.download_threaded(songs, str(tmp_path / "songs"), request.param, **options)
            return pool.download_sequential(songs, str(tmp_path / "songs"), **options)
        return download

    def test_recovers(self, run):
        songs = [entry(n) for n in range(1, 9)]
        assert run(songs, lambda call: BOT if 4 <= call <= 6 else None)["success"] == 8
        assert [song["download_state"]["failure_count"] for song in songs] == [0] * 8

    def test_keeps_trying_until_it_works(self, run, clock):
        songs = [entry(n) for n in range(1, 9)]
        began = clock.now
        assert run(songs, lambda call: BOT if 4 <= call <= 14 else None, retry_every=3600)["success"] == 8
        assert clock.now - began > 5 * 3600 * 0.8
        assert [song["download_state"]["failure_count"] for song in songs] == [0] * 8

    def test_stays_blocked(self, run, tmp_path):
        """Stops soon, saves everything, blames no song, and can continue"""
        songs = [entry(n) for n in range(1, 41)]
        with pytest.raises(errors.YouTubeBlocked):
            run(songs, lambda call: BOT if call > 5 else None)
        assert len(self.calls) <= 5 + 3 + 3, "each thread once, then one after each pause"
        saved = load("store").load_tracks(str(tmp_path / "list.json"))
        assert sum(song["download_state"]["status"] == "completed" for song in saved) == 5
        assert all(song["download_state"]["failure_count"] == 0 for song in saved)
        assert run(saved, lambda call: None) == {"success": 35, "failed": 0, "skipped": 5, "unavailable": 0, "metadata_failed": 0}
