"""Ctrl+C, timeouts and missing programs: nothing keeps running, and no song is blamed."""
import threading
import time

import pytest

from tests.conftest import write_executable
from tests.integration.test_pipeline import music, pipe, spotify  # noqa: F401 (fixtures)
from tests.support.data import entry, track
from tests.support.modules import load

pool, worker, ytdlp, process, matching = (load(name) for name in ("pool", "worker", "ytdlp", "process", "matching"))
ToolMissing = load("errors").ToolMissing
pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]

FAILED = {"status": 500, "error": "x"}


@pytest.fixture
def song():
    """One more failure and it would be skipped from then on"""
    return entry(1, state={"attempt_count": 2, "failure_count": 2, "status": "failed"})


@pytest.mark.parametrize("moment", ["lyrics search", "lyrics download"])
def test_stopped_during_the_fallback(tmp_path, monkeypatch, song, moment):
    context = pool.create_shared_context([song])

    def download(video_url, **options):
        if "lyrics" in video_url:
            context["cancelled"].set()
        return FAILED

    def search(**options):
        if moment == "lyrics search":
            context["cancelled"].set()
        return "lyrics00001"
    monkeypatch.setattr(worker, "run_yt_dlp", download)
    monkeypatch.setattr(worker, "find_lyrics_video", search)
    assert worker.download_song((1, song, 1, str(tmp_path), context)) == "cancelled"
    assert song["download_state"]["failure_count"] == 2


def test_stopped_while_waiting_for_the_same_file(tmp_path, monkeypatch, song):
    monkeypatch.setattr(worker, "run_yt_dlp", lambda **options: pytest.fail("must not start"))
    context = pool.create_shared_context([song])
    results = []
    with context["file_locks"]["Song 1"]:
        thread = threading.Thread(target=lambda: results.append(worker.download_song((1, song, 1, str(tmp_path), context))))
        thread.start()
        time.sleep(0.2)
        context["cancelled"].set()
    thread.join()
    assert results == ["cancelled"]


@pytest.mark.parametrize("reason", ["timeout", "stop"])
def test_everything_a_command_started_is_ended(tmp_path, reason):
    """Like the ffmpeg of yt-dlp"""
    command = write_executable(tmp_path / "parent", f"[ \"$1\" = warm-up ] && exit; (sleep 3; touch '{tmp_path}/late') & touch '{tmp_path}/started'; sleep 9")
    process.subprocess.run([command, "warm-up"], check=True)  # macOS checks new programs first, which can take seconds
    stop = threading.Event()
    if reason == "stop":
        threading.Timer(1.5, stop.set).start()
    began = time.monotonic()
    with pytest.raises(process.Stopped if reason == "stop" else process.subprocess.TimeoutExpired):
        process.run_command([str(command)], 1.5 if reason == "timeout" else 60, stop)
    assert time.monotonic() - began < 2.8 and (tmp_path / "started").exists()
    time.sleep(2)
    assert not (tmp_path / "late").exists()


def test_a_pause_can_be_stopped(monkeypatch):
    pace, stop = load("pace"), threading.Event()
    monkeypatch.undo()  # the real clock
    waiting = pace.Pace(load("settings").Download(), stop)
    waiting.finish(waiting.wait_for_turn(), "video", {"status": 429, "refused": "bot check"})
    threading.Timer(0.2, stop.set).start()
    began = time.monotonic()
    assert waiting.wait_for_turn() is None
    assert time.monotonic() - began < 3 and waiting.paused_seconds() < 3, "only what was really waited"


def test_search_can_be_stopped(monkeypatch):
    searched = []
    monkeypatch.setattr(matching, "match_track", lambda yt, song, index, total, settings: time.sleep(0.05) or searched.append(index))

    def interrupted(futures):
        raise KeyboardInterrupt
    monkeypatch.setattr(matching, "as_finished", interrupted)
    with pytest.raises(KeyboardInterrupt):
        matching.match_threaded([track(n) for n in range(50)], None, 2)
    assert len(searched) <= 4


def test_missing_programs(pipe, monkeypatch, ytdlp_command):  # noqa: F811
    """The run stops, and works again once they are installed"""
    playlist = pipe.search(pipe.export("jazz"))
    with monkeypatch.context() as without:
        without.setenv("PATH", "")
        for _ in range(3):
            with pytest.raises(ToolMissing, match="yt-dlp.*ffmpeg.*node"):
                pipe.download(playlist)
    assert [song["download_state"]["attempt_count"] for song in playlist.songs] == [0, 0]
    assert pipe.download(pipe.load("jazz"))["success"] == 2
    monkeypatch.setenv("PATH", "")
    assert pipe.download(pipe.load("jazz"))["skipped"] == 2, "not needed if everything is there"


@pytest.mark.parametrize("error", ["Unexpected error: [Errno 2] No such file or directory: 'yt-dlp'", "Unexpected error: [WinError 2] not found"])
def test_songs_blamed_by_earlier_versions(pipe, error):  # noqa: F811
    playlist = pipe.search(pipe.export("jazz"))
    for item in playlist.songs:
        item["download_state"].update(attempt_count=3, failure_count=3, status="failed", last_error=error)
    assert pipe.download(playlist)["success"] == 2


@pytest.mark.parametrize("problem", ["tags", "nothing"])
def test_same_result_with_and_without_threads(tmp_path, monkeypatch, ytdlp_command, web, problem):
    web.cover()
    if problem == "tags":
        monkeypatch.setattr(pool, "add_tags_and_artwork", lambda path, song, covers, tagging: "failed")
    ytdlp_command.plan({"video000002": {"error": "ERROR: Private video"}})
    results, steps = [], []
    for threads in (0, 3):
        songs = [entry(n) for n in range(1, 4)]
        options = {"on_progress": lambda done, total, song, result: steps.append((done, result in ("success", "failed", "metadata_failed")))}
        folder = str(tmp_path / str(threads))
        results.append(pool.download_threaded(songs, folder, threads, **options) if threads else pool.download_sequential(songs, folder, **options))
    assert results[0] == results[1] and results[0]["metadata_failed" if problem == "tags" else "success"] == 2 and results[0]["failed"] == 1
    assert steps == [(1, True), (2, True), (3, True)] * 2
