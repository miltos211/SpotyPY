"""Download state, the JSON file, and the decisions made for each song."""
import json
import threading

import pytest

from tests.support.data import FRESH_STATE, entry, make_mp3
from tests.support.modules import load

fetch = load("fetch")
pytestmark = pytest.mark.usefixtures("logs")

DATE = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d"


def test_fresh_state():
    data = {}
    assert fetch.initialize_download_state(data) == FRESH_STATE
    data["download_state"]["status"] = "completed"
    assert fetch.initialize_download_state(data)["status"] == "completed", "existing state must be kept"


@pytest.mark.parametrize("status, expected", [
    ("completed", {"status": "completed", "attempt_count": 1, "failure_count": 0}),
    ("failed", {"status": "failed", "attempt_count": 1, "failure_count": 1, "last_error": "why"}),
    ("bot_detected", {"status": "failed", "attempt_count": 1, "failure_count": 1, "last_error": "why"}),
    ("skipped", {"status": "skipped", "failure_count": 0}),
])
def test_state_changes(status, expected):
    state = fetch.update_download_state({}, status, error="why")
    assert expected.items() <= state.items()
    assert state["last_attempt"]


def test_completed_state_describes_the_file(tmp_path):
    path = make_mp3(tmp_path / "a.mp3")
    state = fetch.update_download_state({}, "completed", file_path=str(path))
    assert (state["file_path"], state["file_size"]) == (str(path), path.stat().st_size)
    assert state["completed_at"]


def test_delays_are_remembered():
    data = {}
    for delay in (70, 90):
        fetch.update_download_state(data, "bot_detected", delay_applied=delay)
    assert [d["delay"] for d in data["download_state"]["delays_applied"]] == [70, 90]


@pytest.mark.parametrize("failures, attempts, skip", [
    (0, 0, False), (2, 2, False), (3, 3, True), (4, 5, True), (3, 4, False), (0, 9, False)])
def test_problem_songs(failures, attempts, skip):
    assert fetch.should_skip_problem_song({"failure_count": failures, "attempt_count": attempts}) is skip


@pytest.mark.known_bug("skipping counts as an attempt, so a song that always fails is retried on every second run")
def test_skipping_is_not_an_attempt():
    state = fetch.update_download_state(entry(1, state={"failure_count": 3, "attempt_count": 3}), "skipped")
    assert state["attempt_count"] == 3


def test_existing_file_is_not_an_attempt(tmp_path):
    path = make_mp3(tmp_path / "a.mp3")
    data = entry(1, state={"completed_at": "earlier"})
    fetch.mark_existing_file(data, str(path))
    state = data["download_state"]
    assert (state["status"], state["attempt_count"], state["completed_at"]) == ("completed", 0, "earlier")


class TestJson:
    def test_round_trip(self, tmp_path):
        data = [entry(1, name="Ζορμπάς")]
        path = tmp_path / "x.json"
        assert fetch.save_enriched_json(data, str(path)) is True
        assert fetch.load_enriched_json(str(path)) == data
        assert "Ζορμπάς" in path.read_text(encoding="utf-8")
        assert list(tmp_path.iterdir()) == [path], "no temporary files left"

    def test_failed_save_keeps_the_old_file(self, tmp_path, monkeypatch):
        path = tmp_path / "x.json"
        path.write_text('["old"]')
        assert fetch.save_enriched_json([object()], str(path)) is False
        monkeypatch.setattr(fetch.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("full")))
        assert fetch.save_enriched_json(["new"], str(path)) is False
        assert path.read_text() == '["old"]'

    @pytest.mark.parametrize("content", [None, "{"])
    def test_bad_json(self, tmp_path, content):
        if content:
            (tmp_path / "x.json").write_text(content)
        assert fetch.load_enriched_json("x.json") is None

    def test_saving_while_threads_update(self, tmp_path):
        """A save must never see a half-updated song"""
        data = [entry(n) for n in range(40)]
        stop = threading.Event()

        def work():
            while not stop.is_set():
                for item in data:
                    fetch.update_download_state(item, "bot_detected", error="x", delay_applied=1)

        threads = [threading.Thread(target=work) for _ in range(3)]
        [t.start() for t in threads]
        try:
            for _ in range(15):
                assert fetch.save_enriched_json(data, str(tmp_path / "x.json"))
                for item in json.loads((tmp_path / "x.json").read_text()):
                    state = item["download_state"]
                    assert state["attempt_count"] == state["failure_count"] == len(state["delays_applied"])
        finally:
            stop.set()
            [t.join() for t in threads]


class TestOneSong:
    """_download_song with a scripted downloader"""
    @pytest.fixture
    def work(self, monkeypatch, tmp_path):
        calls = []

        def run(data, *results, lyrics=None, cancel=False):
            queue = list(results)
            context = fetch.create_shared_context([data], 2)

            def download(**kwargs):
                calls.append(kwargs)
                if cancel:
                    context["cancelled"].set()
                result = queue.pop(0)
                if result == "ok":
                    return {"status": 200, "path": str(make_mp3(tmp_path / "Song 1.mp3"))}
                return result

            monkeypatch.setattr(fetch, "run_yt_dlp_with_context", download)
            monkeypatch.setattr(fetch, "find_lyrics_video", lambda **kw: lyrics)
            run.context = context
            return fetch.download_song_worker((1, data, 1, str(tmp_path), context))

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
        assert data["download_state"]["last_error"] == "Downloaded file not found"

    @pytest.mark.parametrize("data", [entry(1, video_id=None), entry(1, state={"failure_count": 3, "attempt_count": 3})],
                             ids=["no-match", "problem-song"])
    def test_not_attempted(self, work, data):
        assert work(data) == "skipped" and work.calls == []

    def test_cancelled(self, work):
        data = entry(1)
        assert work(data, self.ERROR, cancel=True) == "cancelled"
        assert data["download_state"]["attempt_count"] == 0, "Ctrl+C is not the song's fault"
        assert fetch.download_song_worker((1, data, 1, ".", work.context)) == "cancelled"


class TestTagging:
    @pytest.fixture
    def song(self, tmp_path):
        return make_mp3(tmp_path / "a.mp3")

    def test_success(self, song, web):
        web.cover()
        assert fetch.process_metadata_worker(str(song), entry(1), "t") == "success"
        assert load("songfiles").check_song_file(str(song), entry(1)["spotify"]) == "complete"

    def test_unusable_files(self, tmp_path):
        assert fetch.process_metadata_worker("nope.mp3", entry(1), "t") == "failed"
        (tmp_path / "empty.mp3").touch()
        assert fetch.process_metadata_worker("empty.mp3", entry(1), "t") == "failed"

    @pytest.mark.parametrize("step", ["tag_from_enriched", "embed_art_from_enriched"])
    def test_step_failures(self, monkeypatch, song, web, step):
        web.cover()
        monkeypatch.setattr(fetch, step, lambda e, path: {"status": 400, "error": "x"})
        assert fetch.process_metadata_worker(str(song), entry(1), "t") == "failed"
        monkeypatch.setattr(fetch, step, lambda e, path: song.unlink() or {"status": 200})
        assert fetch.process_metadata_worker(str(song), entry(1), "t") == "failed"

    @pytest.mark.known_bug("the error handler crashes itself (exc_info), so one bad song can stop the run")
    @pytest.mark.parametrize("step", ["tag_from_enriched", "embed_art_from_enriched"])
    def test_step_crashes(self, monkeypatch, song, web, step):
        web.cover()
        monkeypatch.setattr(fetch, step, lambda e, path: 1 / 0)
        assert fetch.process_metadata_worker(str(song), entry(1), "t") == "failed"


def test_single_song_helper(monkeypatch):
    """process_single_song_complete is not used by the pipeline; covered until it is removed"""
    replies = {"download_song_worker": {"status": "downloaded", "file_path": "a", "entry": {}}, "process_metadata_worker": "success"}
    for name in replies:
        monkeypatch.setattr(fetch, name, lambda *a, name=name: replies[name])
    song = (1, {}, 1, ".", {})
    assert fetch.process_single_song_complete(song)["status"] == "success"
    replies["process_metadata_worker"] = "failed"
    assert fetch.process_single_song_complete(song)["status"] == "metadata_failed"
    replies["download_song_worker"] = "skipped"
    assert fetch.process_single_song_complete(song)["status"] == "skipped"
    monkeypatch.setattr(fetch, "download_song_worker", lambda *a: 1 / 0)
    assert fetch.process_single_song_complete(song)["status"] == "exception"
