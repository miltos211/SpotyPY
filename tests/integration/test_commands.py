"""The tools start from any folder, and all parts understand each other's files."""
import json
import subprocess
import sys
import threading

import pytest

from tests.support.data import entry, make_mp3, spotify_item
from tests.support.modules import TOOLS, load
from tests.unit.test_push import FakeYouTube
from tests.unit.test_search import FakeMusic, hit
from tests.unit.test_spotify import ID, FakeSpotify

pytestmark = pytest.mark.slow


def test_tools_from_another_folder(tmp_path):
    (tmp_path / "x.json").write_text(json.dumps([entry(1)]))
    (tmp_path / "songs").mkdir()

    def run(tool, *args, stdin=""):
        result = subprocess.run([sys.executable, TOOLS / tool, *args], input=stdin, capture_output=True, text=True)
        assert result.stderr == ""
        return result

    assert "Extracted 1 links" in run("json_cleaner.py", stdin="x.json\nlinks.txt\n").stdout
    assert "Files missing:             1" in run("json_sync.py", stdin="x.json\nsongs\ny\n").stdout
    assert run("json_sync_batch.py", "x.json", "songs", "--dry-run").returncode == 1


def test_whole_pipeline(tmp_path, monkeypatch, web, ytdlp_command):
    """Spotify -> JSON -> matches -> MP3s -> YouTube playlist, only the outside world is fake"""
    web.cover()
    pipeline, youtube = load("pipeline"), FakeYouTube()
    songs = [spotify_item(n, name=name) for n, name in enumerate(["Hello", "Hello", "Ζορμπάς/2"], 1)]
    monkeypatch.setattr(load("music").time, "sleep", lambda s: None)
    monkeypatch.setattr(load("spotify_auth"), "connect_spotify", lambda login_file: FakeSpotify(songs))
    monkeypatch.setattr(load("music"), "connect_youtube_music", lambda: FakeMusic(songs=lambda query: [hit(f"vid{query.split()[1]}", " ".join(query.split()[2:]), artists=[{"name": f"Artist {query.split()[1]}"}])]))
    monkeypatch.setattr(load("youtube_auth"), "connect_youtube", lambda login_file: youtube)

    pipe = pipeline.Pipeline()
    playlist, _ = pipe.run(ID)
    pipe.push(playlist)

    entries = json.loads((tmp_path / "out" / f"{ID}-enriched.json").read_text(encoding="utf-8"))
    files, filenames = load("songfiles"), load("filenames")
    assert filenames.assign_filenames(entries) == ["Hello", "Hello - Artist 2", "Ζορμπάς2"]
    for name, item in zip(filenames.assign_filenames(entries), entries):
        assert files.check_song_file(f"songs/{ID}/{name}.mp3", item["spotify"]) == "complete"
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
        done = {"status": "completed", "file_path": "songs/Song 2.mp3", "file_size": 40 * 417}
        data = [entry(1), entry(2, state=done), entry(3), entry(4, state=done), entry(5), {"spotify": entry(6)["spotify"]}]
        (tmp_path / "x.json").write_text(json.dumps(data))
        return tmp_path

    def states(self, folder):
        return [e["download_state"]["status"] for e in json.loads((folder / "x.json").read_text())]

    def test_updates_json_and_keeps_a_backup(self, folder):
        before = (folder / "x.json").read_text()
        stats = load("json_sync").sync_json_with_mp3s("x.json", "songs")
        assert stats == {"found": 2, "missing": 4, "corrupted": 0, "updated": 2, "already_pending": 3}
        assert self.states(folder) == ["completed", "completed", "pending", "pending", "pending", "pending"]
        (backup,) = folder.glob("x.json.backup.*")
        assert backup.read_text() == before

    def test_dry_run_changes_nothing(self, folder):
        before = (folder / "x.json").read_text()
        load("json_sync").sync_json_with_mp3s("x.json", "songs", dry_run=True)
        assert (folder / "x.json").read_text() == before and not list(folder.glob("*.backup*"))

    def test_failed_save_keeps_the_file(self, folder, monkeypatch):
        before = (folder / "x.json").read_text()
        monkeypatch.setattr(load("store").os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
        with pytest.raises(load("errors").FileError, match="disk full"):
            load("json_sync").sync_json_with_mp3s("x.json", "songs")
        assert (folder / "x.json").read_text() == before

    def test_not_during_a_download(self, folder):
        seen = []

        def sync():
            try:
                load("json_sync").sync_json_with_mp3s("x.json", "songs")
            except load("errors").FileError as e:
                seen.append(str(e))
        for busy in ("x.json", "songs/download"):
            with load("locks").locked(folder / busy):
                thread = threading.Thread(target=sync)
                thread.start(), thread.join()
        assert len(seen) == 2 and all("Another run is using" in text for text in seen)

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
        assert stop.value.code == 2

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
