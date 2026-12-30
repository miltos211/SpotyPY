"""The download step end to end, with a fake yt-dlp command and fake artwork."""
import json
import os
import signal
import subprocess
import sys
import time

import pytest

from tests.support.data import entry, make_mp3
from tests.support.modules import ROOT, load

fetch = load("fetch")
songfiles = load("songfiles")

pytestmark = [pytest.mark.usefixtures("logs", "web"), pytest.mark.slow]


@pytest.fixture(autouse=True)
def setup(monkeypatch, web):
    web.cover()
    monkeypatch.setattr(load("ytdlp").time, "sleep", lambda seconds: None)


@pytest.fixture(params=[0, 3], ids=["sequential", "threaded"])
def threads(request):
    return request.param


class Run:
    def __init__(self, folder, threads, ytdlp):
        self.json, self.songs, self.threads, self.ytdlp = folder / "list.json", folder / "songs", threads, ytdlp

    def write(self, *entries):
        self.json.write_text(json.dumps(entries), encoding="utf-8")
        return self

    def __call__(self):
        """Runs the real command and returns {"success": n, ...}"""
        data = fetch.load_enriched_json(str(self.json))
        if self.threads:
            return fetch.process_songs_threaded(data, str(self.songs), self.threads, json_path=str(self.json))
        return fetch.process_songs_sequential(data, str(self.songs), json_path=str(self.json))

    @property
    def data(self):
        return json.loads(self.json.read_text(encoding="utf-8"))

    def states(self):
        return [e["download_state"]["status"] for e in self.data]

    def files(self):
        return sorted(p.name for p in self.songs.iterdir())

    def check(self):
        names = songfiles.assign_filenames(self.data)
        return [songfiles.check_song_file(str(self.songs / f"{n}.mp3"), e["spotify"]) for n, e in zip(names, self.data)]


@pytest.fixture
def run(tmp_path, threads, ytdlp_command):
    (tmp_path / "songs").mkdir()
    return Run(tmp_path, threads, ytdlp_command)


def test_first_run_then_second_run(run):
    run.write(*(entry(n) for n in range(1, 7)))
    assert run() == {"success": 6, "failed": 0, "skipped": 0, "metadata_failed": 0}
    assert run.check() == ["complete"] * 6 and run.states() == ["completed"] * 6

    run.ytdlp.forget_calls()
    assert run() == {"success": 0, "failed": 0, "skipped": 6, "metadata_failed": 0}
    assert run.ytdlp.calls() == [], "a finished run must not download again"


def test_each_file_gets_its_own_tags_even_if_downloads_finish_out_of_order(run):
    run.ytdlp.plan({"video000001": {"delay": 0.4}, "video000002": {"delay": 0.2}})
    run.write(*(entry(n) for n in range(1, 5)))
    run()
    assert run.check() == ["complete"] * 4


def test_only_the_missing_song_is_downloaded(run):
    run.write(*(entry(n) for n in range(1, 4)))
    run()
    (run.songs / "Song 2.mp3").unlink()
    run.ytdlp.forget_calls()
    assert run()["success"] == 1
    assert run.ytdlp.calls() == ["video000002"]


def test_files_count_even_if_the_json_is_new(run):
    """--fresh exports and searches again, but keeps the songs"""
    run.write(entry(1), entry(2))
    run()
    run.write(entry(1), entry(2))
    run.ytdlp.forget_calls()
    assert run()["skipped"] == 2 and run.ytdlp.calls() == [] and run.states() == ["completed"] * 2


def test_interrupted_before_tagging(run):
    """Downloaded, but the run stopped before tags were written"""
    run.write(entry(1, state={"status": "completed"}))
    make_mp3(run.songs / "Song 1.mp3")
    assert run()["success"] == 1
    assert run.ytdlp.calls() == [] and run.check() == ["complete"]


def test_untagged_file_of_unknown_origin_is_replaced(run):
    run.write(entry(1))
    make_mp3(run.songs / "Song 1.mp3", frames=3)
    run()
    assert run.ytdlp.calls() == ["video000001"] and run.check() == ["complete"]


def test_same_title_and_duplicates(run):
    run.write(entry(1, name="Hello"), entry(2, name="Hello"), entry(1, name="Hello", album="Best Of"))
    assert run() == {"success": 2, "failed": 0, "skipped": 1, "metadata_failed": 0}
    assert run.files() == ["Hello - Artist 2.mp3", "Hello.mp3"]
    assert sorted(run.ytdlp.calls()) == ["video000001", "video000002"]
    assert run.states() == ["completed"] * 3


def test_failures_do_not_stop_the_rest(run):
    run.ytdlp.plan({"video000002": {"error": "ERROR: Video unavailable"},
                    "video000003": {"error": "Sign in to confirm you're not a bot"}})
    run.write(*(entry(n) for n in range(1, 5)), entry(5, video_id=None))
    assert run() == {"success": 2, "failed": 2, "skipped": 1, "metadata_failed": 0}
    assert run.states() == ["completed", "failed", "failed", "completed", "pending"]

    run.ytdlp.plan({})
    assert run()["success"] == 2
    assert run.states()[:4] == ["completed"] * 4


def test_lyrics_video_replaces_a_broken_one(run):
    run.ytdlp.plan({"video000001": {"error": "ERROR: broken"}, "search": "Song 1 (Lyrics)\nlyrics00001\n3:20"})
    run.write(entry(1))
    assert run()["success"] == 1
    assert run.ytdlp.calls() == ["video000001", "lyrics00001"]


def test_missing_artwork_is_fetched_next_time(run, web):
    web.pages.clear()
    run.write(entry(1))
    result = run()
    assert result["success"] == 0 and result["failed"] + result["metadata_failed"] == 1
    web.cover()
    assert run()["success"] == 1
    assert run.ytdlp.calls() == ["video000001"], "the audio is already there"


def test_progress_is_saved_after_every_song(run, monkeypatch):
    saved = []
    original = fetch.save_enriched_json
    monkeypatch.setattr(fetch, "save_enriched_json", lambda data, path: saved.append(
        sum(e["download_state"]["status"] == "completed" for e in data)) or original(data, path))
    run.write(*(entry(n) for n in range(1, 5)))
    run()
    assert len(saved) >= 4 and saved == sorted(saved)


def test_without_a_json_path(tmp_path, ytdlp_command, threads):
    process = fetch.process_songs_threaded if threads else fetch.process_songs_sequential
    assert process([entry(1)], str(tmp_path))["success"] == 1


@pytest.mark.known_bug("one unexpected error in a download thread stops the whole run (exc_info again)")
def test_a_crashing_song_does_not_stop_threads(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "download_song_worker", lambda song: 1 / 0)
    assert fetch.process_songs_threaded([entry(1), entry(2)], str(tmp_path), 2)["failed"] == 2


class TestCommand:
    def main(self, monkeypatch, *argv):
        monkeypatch.setattr("sys.argv", ["fetch", *map(str, argv)])
        with pytest.raises(SystemExit) as stop:
            fetch.main()
        return stop.value.code

    @pytest.fixture
    def source(self, tmp_path):
        path = tmp_path / "list.json"
        path.write_text(json.dumps([entry(1), entry(2)]))
        return path

    @pytest.mark.parametrize("count", [0, 2])
    def test_run(self, monkeypatch, source, ytdlp_command, capsys, count):
        assert self.main(monkeypatch, "-i", source, "-o", "mp3", "-t", count, "-q", "--artwork-dir", "art") == 0
        assert "Success: 2" in capsys.readouterr().out
        assert self.main(monkeypatch, "-i", source, "-o", "mp3", "-t", count) == 0, "all skipped is a success"

    def test_nothing_worked(self, monkeypatch, source, ytdlp_command):
        ytdlp_command.plan({f"video00000{n}": {"error": "ERROR: x"} for n in (1, 2)})
        assert self.main(monkeypatch, "-i", source, "-o", "mp3") == 1

    @pytest.mark.parametrize("argv", [
        ["-i", "missing.json", "-o", "x"], ["-i", "list.json", "-o", "/dev/null/x"], ["-i", "list.json"], ["-o", "x"],
        ["-i", "list.json", "-o", "x", "-t", "9"], ["-i", "list.json", "-o", "x", "--artwork-dir", "/dev/null/x"],
        ["-i", "empty.json", "-o", "x"]])
    def test_bad_options(self, monkeypatch, source, tmp_path, argv):
        (tmp_path / "empty.json").write_text("[]")
        assert self.main(monkeypatch, *argv) == 1

    def test_menu(self, source, ytdlp_command, answers, tmp_path):
        (tmp_path / "bad.json").write_text("{")
        answers("9", "1", "", "nope", "bad.json", "mp3", "mp3", "1", str(source), "mp3", "mp3", "x", "0", "2",
                "2", str(source), "mp3", "mp3", "0")
        fetch.run_interactive_mode()
        assert len(list((tmp_path / "mp3").glob("*.mp3"))) == 2

    @pytest.mark.parametrize("error", [KeyboardInterrupt, RuntimeError])
    def test_menu_errors(self, monkeypatch, error):
        def fail():
            raise error
        monkeypatch.setattr(fetch, "run_interactive_mode", fail)
        assert self.main(monkeypatch) == 1


# Runs the real command in its own process, with artwork served locally
DRIVER = f"""
import sys
sys.path.insert(0, {str(ROOT)!r})
from tests.support import modules
modules.add_import_paths()
from tests.support.data import JPEG
art = modules.load("artwork")
art.embed_art_from_enriched = None
fetch = modules.load("fetch")
fetch.embed_art_from_enriched = lambda entry, path: art.embed_cover_art(path, JPEG)
fetch.main()
"""


@pytest.mark.parametrize("how", [signal.SIGINT, signal.SIGKILL], ids=["ctrl-c", "kill"])
def test_stopped_in_the_middle(run, tmp_path, how):
    count = 12
    run.ytdlp.plan({f"video{n:06d}": {"delay": 0.15} for n in range(1, count + 1)})
    run.write(*(entry(n) for n in range(1, count + 1)))
    command = [sys.executable, "-c", DRIVER, "-i", str(run.json), "-o", str(run.songs), "-t", str(run.threads)]

    process = subprocess.Popen(command, cwd=tmp_path, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               start_new_session=True)
    try:
        deadline = time.time() + 30
        while sum(s == "completed" for s in run.states()) < 3:
            assert time.time() < deadline and process.poll() is None
            time.sleep(0.02)
        os.killpg(process.pid, how)
        process.wait(timeout=20)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()

    done = {i for i, state in enumerate(run.states(), 1) if state == "completed"}
    assert 3 <= len(done) < count
    assert all(e["download_state"]["failure_count"] == 0 for e in run.data), "stopping is not a failure"

    run.ytdlp.plan({})
    run.ytdlp.forget_calls()
    assert subprocess.run(command, cwd=tmp_path, stdout=subprocess.DEVNULL).returncode == 0
    assert run.check() == ["complete"] * count
    assert not done & {int(v[5:]) for v in run.ytdlp.calls()}, "finished songs must not be downloaded again"
