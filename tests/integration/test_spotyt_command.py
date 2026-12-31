"""The spotyt command. The steps themselves are tested in test_pipeline.py."""
import json
import os
import subprocess
import sys

import pytest

from tests.integration.test_pipeline import NAMES, files, music, pushed, spotify  # noqa: F401 (fixtures)
from tests.support.data import cover_url, jpeg
from tests.support.modules import MODULES, ROOT, load

command, errors = load("command"), load("errors")
pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]


@pytest.fixture
def run(monkeypatch, capsys, spotify, music, ytdlp_command, web):  # noqa: F811
    """Returns (exit code, what the user sees)"""
    web.cover()
    monkeypatch.setenv("PATH", os.environ["PATH"])  # main() adds to it

    def call(*argv):
        monkeypatch.setattr("sys.argv", ["spotyt", *argv])
        with pytest.raises(SystemExit) as stop:
            command.main()
        shown = capsys.readouterr()
        return stop.value.code, shown.out + shown.err
    return call


def test_list(run):
    code, shown = run("list")
    assert code == 0
    for number, name in enumerate(NAMES, 1):
        assert f"[INFO] {number}. {name} ({number} tracks)\n" in shown


def test_run(run, tmp_path):
    code, shown = run("run", "jazz")
    assert code == 0 and "Downloaded: 2, already there: 0, failed: 0" in shown
    assert files(tmp_path / "songs") == ["jazz/Song 1.mp3", "jazz/Song 2.mp3"]
    assert (tmp_path / "logs/spotyt.log").exists()

    code, shown = run("run", "jazz", "-t", "0")
    assert code == 0 and "Continuing" in shown and "Downloaded: 0, already there: 2" in shown
    assert "Continuing" not in run("run", "jazz", "--fresh")[1]


def test_one_step_at_a_time(run, tmp_path, pushed):  # noqa: F811
    code, shown = run("export", "2", "-o", "music")
    assert code == 0 and "Next: spotyt search 2\n" in shown
    assert run("download", "2", "-o", "music")[0] == 1
    assert run("search", "2", "-o", "music")[0] == 0
    assert run("download", "2", "-o", "music")[0] == 0
    assert files(tmp_path / "music") == ["out/3-enriched.json", "out/3.json", "songs/3/Song 1.mp3", "songs/3/Song 2.mp3"]

    code, shown = run("push", "2", "-o", "music", "-p", "unlisted", "--title", "Mine")
    assert code == 1 and "left out by the quota: 1" in shown and "list=PL1" in shown
    assert pushed[0] == ("Mine", "unlisted")


def test_push_everything(run, pushed, monkeypatch):  # noqa: F811
    run("run", "jazz")
    monkeypatch.setattr(load("pipeline"), "add_videos", lambda yt, target, ids: (len(ids), 0))
    assert run("push", "jazz")[0] == 0 and pushed == [("jazz", "private")]


def test_liked_songs(run, tmp_path):
    code, shown = run("export", "--liked-songs", "--limit", "1")
    name = next((tmp_path / "out").glob("liked*")).stem
    assert code == 0 and f"Next: spotyt search {name}\n" in shown
    assert run("search", name)[0] == 0
    code, shown = run("run", "--liked-songs")
    assert code == 0 and "Downloaded: 2," in shown
    assert "already there: 2" in run("run", "--liked-songs", "--fresh")[1]


def test_search_missing(run, monkeypatch, music):  # noqa: F811
    code, shown = run("search", "--liked-songs", "--missing")
    assert code == 1 and "No earlier run" in shown
    normal = music.search
    monkeypatch.setattr(music, "search", lambda query, **options: [] if "Song 2" in query else normal(query, **options))
    assert "Downloaded: 1," in run("run", "--liked-songs")[1]
    monkeypatch.setattr(music, "search", normal)
    code, shown = run("search", "--liked-songs", "--missing")
    assert code == 0 and "Found videos for 1 of 1 missing songs" in shown
    assert "Downloaded: 1, already there: 1" in run("run", "--liked-songs")[1]


def test_status(run, tmp_path):
    assert run("status", "a/b") == (0, "[INFO] Name: a_b\n[INFO] Earlier run: none\n")
    assert run("status", "1")[1].endswith("[INFO] Name: Rock_Classics\n[INFO] Earlier run: none\n")
    assert run("status", "--liked-songs") == (0, "[INFO] Earlier run: none\n")
    run("run", "jazz")
    assert run("status", "jazz") == (0, "[INFO] Name: jazz\n[INFO] Earlier run: 2 songs\n")
    run("run", "--liked-songs", "--limit", "1")
    assert "none" in run("status", "--liked-songs")[1]
    run("run", "--liked-songs")
    assert "Name: liked_songs_" in run("status", "--liked-songs")[1]


@pytest.mark.parametrize("argv, message", [
    (["--debug"], "required"), (["run"], "either"), (["run", "jazz", "--liked-songs"], "either"), (["export"], "either"),
    (["run", "jazz", "--limit", "2"], "--limit only"), (["run", "--liked-songs", "--limit", "0"], "1 or more"),
    (["run", "jazz", "-t", "9"], "--threads"), (["search"], "either"), (["search", "--liked-songs"], "--missing"), (["push", "jazz", "-p", "secret"], "privacy"), (["nothing"], "invalid")])
def test_wrong_arguments(run, tmp_path, argv, message):
    code, shown = run(*argv)
    assert code == 2 and message in shown
    assert files(tmp_path) == []


def test_failures(run, monkeypatch, ytdlp_command):
    code, shown = run("run", "nothing")
    assert code == 1 and shown.endswith("[ERROR] Playlist not found: nothing\n")
    ytdlp_command.plan({"id-1": {"error": "x"}, "id-2": {"error": "x"}})
    assert run("run", "jazz")[0] == 1

    def crash(error):
        def fail(*args):
            raise error
        monkeypatch.setattr(command.Pipeline, "playlists", fail)
        return run("list")
    assert crash(errors.LoginError("Log in")) == (1, "[ERROR] Log in\n")
    assert crash(RuntimeError("boom")) == (1, "[ERROR] Unexpected error: boom\n")
    code, shown = crash(KeyboardInterrupt())
    assert code == 1 and "Downloaded songs are kept" in shown


def test_songs_without_tags(run, monkeypatch):
    monkeypatch.setattr(load("pool"), "add_tags_and_artwork", lambda path, entry, covers, tagging: "failed")
    assert "[WARNING] Downloaded without tags: 2" in run("run", "jazz")[1]


def test_covers(run, web):
    run("run", "jazz")
    code, shown = run("covers", "jazz")
    assert code == 0 and "[INFO] [2/2] Song 2: kept\n" in shown and "Better covers: 0, kept: 2, not downloaded: 0" in shown
    web.pages[cover_url("original")] = web.Response(jpeg(800))
    assert "Better covers: 2, kept: 0" in run("covers", "jazz")[1]


def test_quiet_and_debug(run):
    assert run("run", "jazz", "-q") == (0, "")
    assert "[DEBUG] Arguments" in run("run", "jazz", "--debug")[1]


def test_help_from_another_folder(tmp_path):
    result = subprocess.run([sys.executable, "-m", MODULES["command"], "run", "--help"], capture_output=True, text=True,
                            env={**os.environ, "PYTHONPATH": str(ROOT)})
    assert result.returncode == 0 and "--fresh" in result.stdout and files(tmp_path) == []


def test_files_of_earlier_versions(run, tmp_path, ytdlp_command):
    """So that runs of start.sh continue"""
    run("run", "Rock / Classics?")
    assert files(tmp_path / "out") == ["Rock_Classics-enriched.json", "Rock_Classics.json"]
    states = [s["download_state"]["status"] for s in json.loads((tmp_path / "out/Rock_Classics-enriched.json").read_text())]
    assert states == ["completed", "completed"]


@pytest.mark.parametrize("options, retry_every", [([], None), (["--keep-trying"], 3600)])
@pytest.mark.parametrize("name", ["run", "download"])
def test_keep_trying(run, monkeypatch, name, options, retry_every):
    run("run", "jazz")
    used = []
    download = command.Pipeline.download
    monkeypatch.setattr(command.Pipeline, "download",
                        lambda self, *args, **more: used.append(self.download_settings) or download(self, *args, **more))
    assert run(name, "jazz", *options)[0] == 0
    assert [settings.retry_every for settings in used] == [retry_every]
