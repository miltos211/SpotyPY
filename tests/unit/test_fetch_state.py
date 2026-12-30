"""Download state, the JSON file, and the decisions made for each song."""
import json
import threading
from pathlib import Path

import pytest

from tests.support.data import FRESH_STATE, entry, make_mp3
from tests.support.modules import load

pool, store, worker = load("pool"), load("store"), load("worker")

FileError = load("errors").FileError
DATE = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d"


def test_fresh_state():
    data = {}
    assert store.get_download_state(data) == FRESH_STATE
    data["download_state"]["status"] = "completed"
    assert store.get_download_state(data)["status"] == "completed", "existing state must be kept"


@pytest.mark.parametrize("status, expected", [
    ("completed", {"status": "completed", "attempt_count": 1, "failure_count": 0}),
    ("failed", {"status": "failed", "attempt_count": 1, "failure_count": 1, "last_error": "why"}),
    ("bot_detected", {"status": "failed", "attempt_count": 1, "failure_count": 1, "last_error": "why"}),
    ("skipped", {"status": "skipped", "failure_count": 0}),
])
def test_state_changes(status, expected):
    state = store.update_download_state({}, status, error="why")
    assert expected.items() <= state.items()
    assert state["last_attempt"]


def test_completed_state_describes_the_file(tmp_path):
    path = make_mp3(tmp_path / "a.mp3")
    state = store.update_download_state({}, "completed", file_path=str(path))
    assert (state["file_path"], state["file_size"]) == (str(path), path.stat().st_size)
    assert state["completed_at"]


def test_delays_are_remembered():
    data = {}
    for delay in (70, 90):
        store.update_download_state(data, "bot_detected", delay_applied=delay)
    assert [d["delay"] for d in data["download_state"]["delays_applied"]] == [70, 90]


@pytest.mark.parametrize("failures, attempts, skip", [
    (0, 0, False), (2, 2, False), (3, 3, True), (4, 5, True), (3, 4, False), (0, 9, False)])
def test_problem_songs(failures, attempts, skip):
    assert store.should_skip_problem_song({"failure_count": failures, "attempt_count": attempts}) is skip


def test_skipping_is_not_an_attempt():
    state = store.update_download_state(entry(1, state={"failure_count": 3, "attempt_count": 3}), "skipped")
    assert state["attempt_count"] == 3


def test_existing_file_is_not_an_attempt(tmp_path):
    path = make_mp3(tmp_path / "a.mp3")
    data = entry(1, state={"completed_at": "earlier"})
    store.mark_existing_file(data, str(path))
    state = data["download_state"]
    assert (state["status"], state["attempt_count"], state["completed_at"]) == ("completed", 0, "earlier")


class TestJson:
    def test_round_trip(self, tmp_path):
        data = [entry(1, name="Ζορμπάς")]
        path = tmp_path / "x.json"
        store.save_tracks(data, str(path))
        assert store.load_tracks(str(path)) == data
        assert "Ζορμπάς" in path.read_text(encoding="utf-8")
        assert list(tmp_path.iterdir()) == [path], "no temporary files left"

    def test_failed_save_keeps_the_old_file(self, tmp_path, monkeypatch):
        path = tmp_path / "x.json"
        path.write_text('["old"]')
        with pytest.raises(FileError, match="Failed to save"):
            store.save_tracks([object()], str(path))
        monkeypatch.setattr(store.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("full")))
        with pytest.raises(FileError, match="full"):
            store.save_tracks(["new"], str(path))
        assert path.read_text() == '["old"]'

    @pytest.mark.parametrize("content", [None, "{"])
    def test_bad_json(self, tmp_path, content):
        if content:
            (tmp_path / "x.json").write_text(content)
        with pytest.raises(FileError, match="Failed to load"):
            store.load_tracks("x.json")

    def test_creates_the_folder(self, tmp_path):
        store.save_tracks([1], str(tmp_path / "new" / "x.json"))
        assert store.load_tracks(str(tmp_path / "new" / "x.json")) == [1]

    def test_saving_while_threads_update(self, tmp_path):
        """A save must never see a half-updated song"""
        data = [entry(n) for n in range(40)]
        stop = threading.Event()

        def work():
            while not stop.is_set():
                for item in data:
                    store.update_download_state(item, "bot_detected", error="x", delay_applied=1)

        threads = [threading.Thread(target=work) for _ in range(3)]
        [t.start() for t in threads]
        try:
            for _ in range(15):
                store.save_tracks(data, str(tmp_path / "x.json"))
                for item in json.loads((tmp_path / "x.json").read_text()):
                    state = item["download_state"]
                    assert state["attempt_count"] == state["failure_count"] == len(state["delays_applied"])
        finally:
            stop.set()
            [t.join() for t in threads]


class TestOneSong:
    """_fetch_audio with a scripted downloader"""
    @pytest.fixture
    def work(self, monkeypatch, tmp_path):
        calls = []

        def run(data, *results, lyrics=None, cancel=False):
            queue = list(results)
            context = pool.create_shared_context([data], 2)

            def download(**kwargs):
                calls.append(kwargs)
                if cancel:
                    context["cancelled"].set()
                result = queue.pop(0)
                if result == "ok":
                    return {"status": 200, "path": str(make_mp3(Path(kwargs["output_dir"], "Song 1.mp3")))}
                return result

            monkeypatch.setattr(worker, "run_yt_dlp", download)
            monkeypatch.setattr(worker, "find_lyrics_video", lambda **kw: lyrics)
            run.context = context
            return worker.download_song((1, data, 1, str(tmp_path), context))

        run.calls = calls
        return run

    ERROR = {"status": 500, "error": "broken"}
    PRIVATE = {"status": 404, "error": "private"}
    BOT = {"status": 500, "error": "DL_BOT_DETECTED", "delay_applied": 90.0}

    def test_success(self, work):
        data = entry(1)
        result = work(data, "ok")
        assert result["status"] == "downloaded" and data["download_state"]["status"] == "completed"
        assert work.calls[0]["video_url"].endswith("video000001") and work.calls[0]["custom_filename"] == "Song 1"
        assert (work.context["batch_attempts"], work.context["batch_failures"]) == (1, 0)

    def test_lyrics_fallback(self, work):
        data = entry(1)
        assert work(data, self.ERROR, "ok", lyrics="lyr")["status"] == "downloaded"
        assert work.calls[1]["video_url"].endswith("=lyr")
        assert data["download_state"]["failure_count"] == 0

    @pytest.mark.parametrize("results, lyrics", [([ERROR], None), ([ERROR, ERROR], "lyr"), ([PRIVATE], "lyr")],
                             ids=["no-lyrics", "lyrics-fail", "private-has-no-fallback"])
    def test_failure(self, work, results, lyrics):
        data = entry(1)
        assert work(data, *results, lyrics=lyrics) == "failed"
        assert len(work.calls) == len(results)
        assert data["download_state"]["last_error"] == results[0]["error"]
        assert (work.context["batch_attempts"], work.context["batch_failures"]) == (1, 1)

    def test_bot_block(self, work):
        data = entry(1)
        assert work(data, self.BOT) == "failed"
        state = data["download_state"]
        assert (state["last_error"], state["delays_applied"][0]["delay"]) == ("YouTube bot detection", 90.0)

    def test_history_reaches_the_delay_calculation(self, work):
        work(entry(1, state={"failure_count": 1, "attempt_count": 2}), "ok")
        call = work.calls[0]
        assert (call["thread_count"], call["song_failure_count"], call["song_attempt_count"]) == (2, 1, 2)

    def test_downloader_lies_about_the_file(self, work, tmp_path):
        data = entry(1)
        assert work(data, {"status": 200, "path": str(tmp_path / "nope.mp3")}) == "failed"
        assert data["download_state"]["last_error"] == "The downloaded file has no sound"

    @pytest.mark.parametrize("data", [entry(1, video_id=None), entry(1, state={"failure_count": 3, "attempt_count": 3})],
                             ids=["no-match", "problem-song"])
    def test_not_attempted(self, work, data):
        assert work(data) == "unavailable" and work.calls == []

    def test_cancelled(self, work):
        data = entry(1)
        assert work(data, self.ERROR, cancel=True) == "cancelled"
        assert data["download_state"]["attempt_count"] == 0, "Ctrl+C is not the song's fault"
        assert worker.download_song((1, data, 1, ".", work.context)) == "cancelled"


class TestTagging:
    @pytest.fixture
    def song(self, tmp_path):
        return make_mp3(tmp_path / "a.mp3")

    def test_success(self, song, web):
        web.cover()
        assert worker.add_tags_and_artwork(str(song), entry(1)) == "success"
        assert load("songfiles").check_song_file(str(song), entry(1)["spotify"]) == "complete"

    def test_unusable_files(self, tmp_path):
        assert worker.add_tags_and_artwork("nope.mp3", entry(1)) == "failed"
        (tmp_path / "empty.mp3").touch()
        assert worker.add_tags_and_artwork("empty.mp3", entry(1)) == "failed"

    @pytest.mark.parametrize("step", ["tag_from_enriched", "embed_art_from_enriched"])
    def test_step_failures(self, monkeypatch, song, web, step):
        web.cover()
        monkeypatch.setattr(worker, step, lambda e, path, *covers: {"status": 400, "error": "x"})
        assert worker.add_tags_and_artwork(str(song), entry(1)) == "failed"
        monkeypatch.setattr(worker, step, lambda e, path, *covers: song.unlink() or {"status": 200})
        assert worker.add_tags_and_artwork(str(song), entry(1)) == "failed"

    @pytest.mark.parametrize("step", ["tag_from_enriched", "embed_art_from_enriched"])
    def test_step_crashes(self, monkeypatch, song, web, step):
        web.cover()
        monkeypatch.setattr(worker, step, lambda e, path, *covers: 1 / 0)
        assert worker.add_tags_and_artwork(str(song), entry(1)) == "failed"


def test_ctrl_c_just_after_yt_dlp_was_stopped(monkeypatch, tmp_path):
    """Both get the signal, in any order. That is not a failed attempt"""
    from threading import Timer
    worker, pool = load("worker"), load("pool")
    song = entry(1)
    context = pool.create_shared_context([song], 2)

    def stopped(*args):
        Timer(0.2, context["cancelled"].set).start()
        return {"status": 500, "error": "killed"}
    monkeypatch.setattr(worker, "_run_download", stopped)
    assert worker.download_song((1, song, 1, str(tmp_path), context)) == "cancelled"
    assert song["download_state"]["failure_count"] == 0
