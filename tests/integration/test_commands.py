"""Every script starts on its own, from any folder, and the steps understand each other's files."""
import json
import subprocess
import sys

import pytest

from tests.support.data import entry, make_mp3, spotify_item
from tests.support.modules import OLD_TOOLS, SCRIPTS, TOOLS, load
from tests.unit.test_push import FakeYouTube
from tests.unit.test_search import FakeMusic, hit
from tests.unit.test_spotify import ID, FakeSpotify

pytestmark = pytest.mark.slow


@pytest.mark.parametrize("script", SCRIPTS.values(), ids=SCRIPTS)
def test_help_from_another_folder(script):
    result = subprocess.run([sys.executable, script, "--help"], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "--debug" in result.stdout and script.name in result.stdout


@pytest.mark.parametrize("folder", [TOOLS, OLD_TOOLS], ids=["tools", "old place"])
def test_tools_from_another_folder(tmp_path, folder):
    (tmp_path / "x.json").write_text(json.dumps([entry(1)]))
    (tmp_path / "songs").mkdir()

    def run(tool, *args, stdin=""):
        result = subprocess.run([sys.executable, folder / tool, *args], input=stdin, capture_output=True, text=True)
        assert result.stderr == ""
        return result

    assert "Extracted 1 links" in run("json_cleaner.py", stdin="x.json\nlinks.txt\n").stdout
    assert "Files missing:             1" in run("json_sync.py", stdin="x.json\nsongs\ny\n").stdout
    assert run("json_sync_batch.py", "x.json", "songs", "--dry-run").returncode == 1


def test_whole_pipeline(tmp_path, monkeypatch, logs, web, ytdlp_command):
    """Spotify -> JSON -> matches -> MP3s -> YouTube playlist, only the outside world is fake"""
    web.cover()
    monkeypatch.setattr(load("search").time, "sleep", lambda s: None)
    monkeypatch.setattr(load("exporter"), "get_authenticated_client",
                        lambda: FakeSpotify([spotify_item(n, name=name) for n, name in enumerate(["Hello", "Hello", "Ζορμπάς/2"], 1)]))
    monkeypatch.setattr(load("exporter"), "get_user_playlists", lambda sp: {"status": 200, "count": 0, "playlists": []})
    monkeypatch.setattr(load("search"), "setup_ytmusic",
                        lambda: FakeMusic(songs=lambda query: [hit(f"vid{query.split()[1]}")]))
    youtube = FakeYouTube()
    monkeypatch.setattr(load("push"), "get_youtube_client", lambda: youtube)

    def run(step, *argv):
        monkeypatch.setattr("sys.argv", [step, *argv])
        with pytest.raises(SystemExit) as stop:
            load(step).main()
        assert stop.value.code == 0

    run("exporter", "--playlist-id", ID, "-o", "out/a.json")
    run("search", "-i", "out/a.json", "-o", "out/b.json", "-t", "3")
    run("fetch", "-i", "out/b.json", "-o", "songs", "-t", "3")
    run("push", "-i", "out/b.json", "-t", "Mine")

    entries = json.loads((tmp_path / "out" / "b.json").read_text(encoding="utf-8"))
    files = load("songfiles")
    assert files.assign_filenames(entries) == ["Hello", "Hello - Artist 2", "Ζορμπάς2"]
    for name, item in zip(files.assign_filenames(entries), entries):
        assert files.check_song_file(f"songs/{name}.mp3", item["spotify"]) == "complete"
    assert youtube.added == ["vid1", "vid2", "vid3"]


class TestSync:
    """json_sync must judge files exactly like the downloader"""
    @pytest.fixture
    def folder(self, tmp_path):
        songs = tmp_path / "songs"
        good = make_mp3(songs / "Song 1.mp3")
        load("tagger").tag_from_enriched(entry(1), str(good))
        load("artwork").embed_cover_art(str(good), b"\xff\xd8\xff" + b"x" * 200)
        make_mp3(songs / "Song 2.mp3")
        make_mp3(songs / "Song 3.mp3")
        done = {"status": "completed"}
        data = [entry(1), entry(2, state=done), entry(3), entry(4, state=done), entry(5), {"spotify": entry(6)["spotify"]}]
        (tmp_path / "x.json").write_text(json.dumps(data))
        return tmp_path

    def states(self, folder):
        return [e["download_state"]["status"] for e in json.loads((folder / "x.json").read_text())]

    def test_updates_json_and_keeps_a_backup(self, folder):
        before = (folder / "x.json").read_text()
        stats = load("json_sync").sync_json_with_mp3s("x.json", "songs")
        assert stats == {"found": 2, "missing": 3, "corrupted": 1, "updated": 3, "already_pending": 2}
        assert self.states(folder) == ["completed", "completed", "pending", "pending", "pending", "pending"]
        (backup,) = folder.glob("x.json.backup.*")
        assert backup.read_text() == before

    def test_dry_run_changes_nothing(self, folder):
        before = (folder / "x.json").read_text()
        load("json_sync").sync_json_with_mp3s("x.json", "songs", dry_run=True)
        assert (folder / "x.json").read_text() == before and not list(folder.glob("*.backup*"))

    def test_batch_exit_codes(self, folder, monkeypatch):
        def code(*argv):
            monkeypatch.setattr("sys.argv", ["sync", *argv])
            with pytest.raises(SystemExit) as stop:
                load("json_sync_batch").main()
            return stop.value.code
        assert code("x.json", "songs", "--dry-run") == 1
        (folder / "done.json").write_text(json.dumps([entry(1)]))
        assert code("done.json", "songs") == 0
        assert code() == code("nope", "songs") == code("x.json", "nope") == 1
        monkeypatch.setattr(load("json_sync_batch"), "sync_json_with_mp3s", lambda *a: 1 / 0)
        assert code("x.json", "songs") == 2

    def test_batch_with_broken_json(self, folder, monkeypatch):
        (folder / "x.json").write_text("{")
        monkeypatch.setattr("sys.argv", ["sync", "x.json", "songs"])
        with pytest.raises(SystemExit) as stop:
            load("json_sync_batch").main()
        assert stop.value.code == 2, "resume_download.sh stops on 2"

    def test_menu(self, folder, answers, capsys):
        for replies in [("",), ("nope",), ("x.json", "", "n", "n"), ("x.json", "", "y"), ("x.json", "songs", "n", "y")]:
            answers(*replies)
            load("json_sync").main()
        assert self.states(folder)[0] == "completed" and "Ready for resume" in capsys.readouterr().out


def test_link_export(tmp_path, answers):
    (tmp_path / "x.json").write_text(json.dumps([entry(1), entry(2, video_id=None)]))
    answers("x.json", "links.txt")
    load("json_cleaner").main()
    assert (tmp_path / "links.txt").read_text() == "https://www.youtube.com/watch?v=video000001"
    answers("nope", "links.txt")
    load("json_cleaner").main()
