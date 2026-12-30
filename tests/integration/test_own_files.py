"""Files that are already there are only replaced if they are certainly ours, and finished songs are found again."""
import json
import os
import stat

import pytest
from mutagen.id3 import ID3, TXXX

from spotyt import Pipeline
from spotyt.models import Playlist
from tests.integration.test_pipeline import files, music, pipe, pushed, spotify  # noqa: F401 (fixtures)
from tests.support.data import entry, make_mp3, spotify_item
from tests.support.modules import load
from tests.support.processes import needs_permissions

songfiles, worker, store, errors = load("songfiles"), load("worker"), load("store"), load("errors")
pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]
LYRICS = {"video000001": {"error": "Video unavailable"}, "search": "Artist 1 - Song 1 (Lyrics)\nother000001\n3:20"}


@pytest.fixture
def jazz(pipe):  # noqa: F811
    """jazz(entry(1), ...): a playlist with these songs"""
    return lambda *songs: Playlist("jazz", pipe.folder, list(songs))


def test_same_file_on_macos(pipe, jazz):  # noqa: F811
    playlist = jazz(entry(1, name="Σ"), entry(2, name="ς"))
    assert pipe.download(playlist)["success"] == 2 and len(files(playlist.songs_folder)) == 2
    assert pipe.download(playlist)["skipped"] == 2


@pytest.mark.parametrize("problem", [pytest.param("no permission", marks=needs_permissions), "not an MP3"])
def test_unreadable_file_is_kept(pipe, jazz, problem):  # noqa: F811
    playlist = jazz(entry(1))
    own = make_mp3(playlist.songs_folder / "Song 1.mp3")
    if problem == "not an MP3":
        own.write_bytes(b"my notes " * 500)
    before = own.read_bytes()
    own.chmod(0 if problem == "no permission" else 0o644)
    assert pipe.download(playlist)["success"] == 1
    own.chmod(0o644)
    assert own.read_bytes() == before and files(playlist.songs_folder) == ["Song 1 - Artist 1.mp3", "Song 1.mp3"]
    assert pipe.download(playlist)["skipped"] == 1


def test_own_file_that_broke_is_replaced(pipe, jazz):  # noqa: F811
    playlist = jazz(entry(1))
    pipe.download(playlist)
    (playlist.songs_folder / "Song 1.mp3").write_bytes(b"broken disk " * 500)
    assert pipe.download(playlist)["success"] == 1 and files(playlist.songs_folder) == ["Song 1.mp3"]


def test_untagged_file_needs_the_same_size(pipe, jazz):  # noqa: F811
    playlist = jazz(entry(1, state={"status": "completed", "file_path": "elsewhere/Song 1.mp3"}))
    own = make_mp3(playlist.songs_folder / "Song 1.mp3")
    tags = ID3()
    tags.add(TXXX(encoding=3, desc="NOTE", text="mine"))
    tags.save(own)
    pipe.download(playlist)
    assert ID3(own).getall("TXXX:NOTE") and len(files(playlist.songs_folder)) == 2


@pytest.mark.parametrize("links", [True, False], ids=["links", "no-links"])
def test_publish_never_replaces_another_file(tmp_path, monkeypatch, links):
    if not links:
        monkeypatch.setattr(songfiles.os, "link", lambda *a: (_ for _ in ()).throw(OSError("not supported")))
    new, target = make_mp3(tmp_path / "new.mp3", 50), tmp_path / "Song 1.mp3"
    assert songfiles.publish(new, target, entry(1)) and target.exists()
    assert not songfiles.publish(make_mp3(tmp_path / "x.mp3", 60), target, entry(1))
    assert target.stat().st_size == 50 * 417


def test_file_that_appears_during_the_download(pipe, jazz, monkeypatch):  # noqa: F811
    playlist, download = jazz(entry(1)), worker.run_yt_dlp

    def meanwhile(**options):
        make_mp3(playlist.songs_folder / "Song 1.mp3", 77)
        return download(**options)
    with monkeypatch.context() as busy:
        busy.setattr(worker, "run_yt_dlp", meanwhile)
        assert pipe.download(playlist)["failed"] == 1
    assert playlist.songs[0]["download_state"]["failure_count"] == 0
    assert pipe.download(playlist)["success"] == 1 and (playlist.songs_folder / "Song 1.mp3").stat().st_size == 77 * 417


def test_download_without_sound(pipe, jazz, monkeypatch):  # noqa: F811
    def empty(output_dir, **options):
        path = os.path.join(output_dir, "x.mp3")
        open(path, "w").close()
        return {"status": 200, "path": path}
    monkeypatch.setattr(worker, "run_yt_dlp", empty)
    playlist = jazz(entry(1))
    assert pipe.download(playlist)["failed"] == 1
    assert playlist.songs[0]["download_state"]["status"] == "failed" and files(playlist.songs_folder) == []


def test_offline_runs_blame_no_song(pipe, jazz, ytdlp_command):  # noqa: F811
    playlist = jazz(entry(1, state={"attempt_count": 2, "failure_count": 2}))
    ytdlp_command.plan({"video000001": {"error": "Temporary failure in name resolution"}})
    for _ in range(3):
        assert pipe.download(playlist)["failed"] == 1
    ytdlp_command.plan({})
    assert pipe.download(playlist)["success"] == 1


def test_interrupted_before_the_replacement_was_saved(pipe, jazz, ytdlp_command, pushed, monkeypatch):  # noqa: F811
    ytdlp_command.plan(LYRICS)
    playlist, pipe.threads = jazz(entry(1)), 0

    def interrupt(*args):
        raise KeyboardInterrupt
    with monkeypatch.context() as stopped:
        stopped.setattr(worker, "_record_result", interrupt)
        with pytest.raises(KeyboardInterrupt):
            pipe.download(playlist)
    playlist = pipe.load("jazz")
    pipe.download(playlist)
    pipe.push(playlist)
    assert ytdlp_command.calls() == ["video000001", "other000001"] and pushed[-1][1] == ["other000001"]
    playlist.songs = [entry(1, video_id="better00001")]
    pipe.download(playlist)
    pipe.push(playlist)
    assert pushed[-1][1] == ["better00001"], "a later search found another video"


def test_numbered_files_are_found_again(pipe, jazz):  # noqa: F811
    songs = [entry(n, name="Home", artists=["A"]) for n in (1, 2, 3)]
    playlist = jazz(*songs)
    assert pipe.download(playlist)["success"] == 3
    playlist.songs = [entry(3, name="Home", artists=["A"])]
    (playlist.songs_folder / "Home - A.mp3").unlink()
    assert pipe.download(playlist)["skipped"] == 1 and len(files(playlist.songs_folder)) == 2


@needs_permissions
def test_private_json_stays_private(pipe, tmp_path):  # noqa: F811
    path = tmp_path / "mine.json"
    path.write_text(json.dumps([entry(1)]))
    for mode in (0o600, 0o640):
        path.chmod(mode)
        pipe.download(pipe.open_file(path))
        assert stat.S_IMODE(path.stat().st_mode) == mode


@pytest.mark.parametrize("kind", ["same name", "opened file"])
def test_old_export_does_not_undo_a_newer_search(pipe, spotify, kind):  # noqa: F811
    old = pipe.export("jazz")
    if kind == "opened file":
        old = pipe.open_file(old.export_file)
    spotify.items.append(spotify_item(3))
    other = Pipeline(pipe.folder)
    other.search(other.export("jazz"))
    with pytest.raises(errors.FileError, match="Another run changed"):
        pipe.search(old)
    assert len(pipe.load("jazz").songs) == 3
    pipe.search(pipe.load_export("jazz"))


def test_song_twice_in_a_playlist():
    """Each has its own count"""
    songs = [{**entry(1, video_id=None), "search_failed": True} for _ in range(2)]
    load("matching").keep_earlier(songs, [entry(1, state={"attempt_count": 1, "failure_count": 1})])
    for song in songs:
        store.update_download_state(song, "failed", error="x")
    assert [song["download_state"]["failure_count"] for song in songs] == [2, 2]


def test_own_song_without_ids_keeps_its_video():
    song = dict(isrc=None, id=None, spotify_url=None)
    after = {**entry(1, video_id=None, **song), "search_failed": True}
    load("matching").keep_earlier([after], [entry(1, **song)])
    assert after["youtube"]["id"]["videoId"] == "video000001"
