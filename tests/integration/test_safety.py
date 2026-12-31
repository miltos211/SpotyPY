"""Nothing that is already there gets lost: songs, tags and progress. Also with two runs at once."""
import json
import os
import subprocess
import sys

import pytest
from mutagen.id3 import ID3, TXXX

from spotyt import Pipeline
from tests.integration.test_pipeline import files, music, pipe, spotify  # noqa: F401 (fixtures)
from tests.support.data import JPEG, entry, make_mp3, spotify_item
from tests.support.modules import ROOT, load

store, locks, pool, tagger, artwork, ytdlp = (load(name) for name in ("store", "locks", "pool", "tagger", "artwork", "ytdlp"))
FileError = load("errors").FileError
pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]


def test_two_programs_save_at_the_same_time(tmp_path, monkeypatch):
    path = str(tmp_path / "x.json")
    replace, others = os.replace, []

    def slow_replace(source, target):
        if not others:  # another program saves just before this one is finished
            others.append(True)
            store.save_tracks(["other"], path)
        replace(source, target)
    monkeypatch.setattr(store.os, "replace", slow_replace)
    store.save_tracks(["mine"], path)
    assert json.loads((tmp_path / "x.json").read_text()) == ["mine"] and files(tmp_path) == ["x.json"]


HOLD = f"""
import sys
sys.path.insert(0, {str(ROOT)!r})
from spotyt.locks import locked
with locked(sys.argv[1]):
    print("locked", flush=True)
    sys.stdin.read()
"""


@pytest.fixture
def other_program():
    """Locks a path until it is stopped"""
    started = []

    def start(path):
        process = subprocess.Popen([sys.executable, "-c", HOLD, str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        started.append(process)
        assert process.stdout.readline().strip() == b"locked"
        return process
    yield start
    for process in started:
        process.kill()
        process.communicate()


def test_second_run_is_refused(pipe, other_program, ytdlp_command):  # noqa: F811
    playlist = pipe.search(pipe.export("jazz"))
    for path in (playlist.enriched_file, playlist.songs_folder / "download"):
        busy = other_program(path)
        with pytest.raises(FileError, match="Another run is using"):
            pipe.download(playlist)
        busy.kill()  # doesn't get to clean up
        busy.wait()
    assert ytdlp_command.calls() == []
    assert pipe.download(playlist)["success"] == 2
    assert not list(pipe.folder.rglob("*.lock"))


def test_lock_can_be_waited_for(tmp_path, other_program):
    busy = other_program(tmp_path / "x")
    busy.stdin.close()
    with locks.locked(tmp_path / "x", wait=10), locks.locked(tmp_path / "x"):
        pass


def test_changes_of_another_run_are_not_undone(pipe):  # noqa: F811
    old = pipe.search(pipe.export("jazz"))
    Pipeline(pipe.folder).run("jazz")
    with pytest.raises(FileError, match="Another run changed"):
        pipe.download(old)
    assert pipe.download(pipe.load("jazz"))["skipped"] == 2


def test_leftovers_of_a_killed_run_are_removed(pipe):  # noqa: F811
    playlist = pipe.search(pipe.export("jazz"))
    temp, folder = playlist.enriched_file.with_name(f"jazz-enriched.json.{'a' * 32}.tmp"), playlist.songs_folder / ".spotyt-work-old"
    own = temp.with_name("mine.tmp")
    backup = make_mp3(playlist.songs_folder / ".spotyt-backup" / "original.mp3")
    folder.mkdir(parents=True)
    temp.touch(), own.touch(), (folder / "Song 1.part").touch(), (folder / ".temporary").touch()
    pipe.download(playlist)
    assert not temp.exists() and not folder.exists() and own.exists() and backup.exists()


def test_same_title_after_the_playlist_changed(pipe, spotify):  # noqa: F811
    """The new song must not replace the old one, and later runs find both"""
    for number in (1, 2, 1, 2):
        spotify.items[:] = [spotify_item(number, name="Home")]
        playlist, counts = pipe.run("jazz", fresh=True)
    assert files(playlist.songs_folder) == ["Home - Artist 2.mp3", "Home.mp3"] and counts["skipped"] == 1
    assert ID3(playlist.songs_folder / "Home.mp3").getall("WOAR")[0].url.endswith("01")


@pytest.mark.parametrize("change", ["tags", "cover"])
def test_failed_change_keeps_the_file(tmp_path, monkeypatch, change):
    song = make_mp3(tmp_path / "a.mp3")
    tagger.tag_from_enriched(entry(1), str(song))
    before = song.read_bytes()

    def full(*args, **options):
        raise OSError("No space left")
    monkeypatch.setattr(tagger.EasyID3 if change == "tags" else artwork.MP3, "save", full)
    result = tagger.tag_from_enriched(entry(2), str(song)) if change == "tags" else artwork.embed_cover_art(str(song), JPEG)
    assert result["status"] == 400 and song.read_bytes() == before and files(tmp_path) == ["a.mp3"]


def test_only_the_cover_is_added(pipe):  # noqa: F811
    """Without a new download, and without touching tags the user added"""
    playlist, _ = pipe.run("jazz")
    song = playlist.songs_folder / "Song 1.mp3"
    tags = ID3(song)
    tags.delall("APIC")
    tags.add(TXXX(encoding=3, desc="MOOD", text="calm"))
    tags.save()
    assert pipe.download(pipe.load("jazz")) | {"failed": 0} == {"success": 1, "failed": 0, "skipped": 1, "unavailable": 0, "metadata_failed": 0}
    assert ID3(song).getall("APIC") and ID3(song).getall("TXXX:MOOD")


def test_unsaved_progress_is_an_error(pipe, monkeypatch):  # noqa: F811
    playlist = pipe.search(pipe.export("jazz"))

    def full(data, path, *texts):
        raise FileError("disk full")
    monkeypatch.setattr(pool, "save_tracks", full)
    with pytest.raises(FileError, match="disk full"):
        pipe.download(playlist)
    assert [song["download_state"]["status"] for song in playlist.songs] == ["completed"] * 2


@pytest.mark.parametrize("name", ["..-enriched.json", ".-enriched.json", "-enriched.json"])
def test_file_names_that_are_no_folder(pipe, tmp_path, name):  # noqa: F811
    (tmp_path / name).write_text(json.dumps([entry(1)]))
    with pytest.raises(FileError, match="Please rename"):
        pipe.open_file(tmp_path / name)


@pytest.mark.parametrize("name", ["100% Pure Love", "100%", "100%%", "%(title)s", "50%s"])
def test_percent_signs(tmp_path, name):
    from yt_dlp import YoutubeDL
    folder = tmp_path / "5%% off"
    command = ytdlp._build_command("url", str(folder), "mp3", name, load("settings").Download())
    with YoutubeDL({"outtmpl": command[command.index("-o") + 1], "quiet": True}) as real:
        assert real.prepare_filename({"id": "1", "title": "Else", "ext": "mp3"}) == str(folder / f"{name}.mp3")
