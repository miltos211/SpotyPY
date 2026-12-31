"""Other names and folders: for new songs, and for those that are there."""
import json

import pytest
from mutagen.id3 import ID3

from spotyt import Files, Lyrics, Pipeline, Tags
from tests.integration.test_pipeline import files, music, pipe, spotify  # noqa: F401 (fixtures)
from tests.integration.test_spotyt_command import run  # noqa: F401 (fixture)
from tests.support.data import spotify_item
from tests.support.modules import load

pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]
BY_ALBUM = Files(names="{artist}/{album}/{title}")
FLAT, MOVED = ["Song 1.mp3", "Song 2.mp3"], ["Artist 1/Album 1/Song 1.mp3", "Artist 2/Album 2/Song 2.mp3"]


@pytest.fixture(autouse=True)
def quiet(pipe):  # noqa: F811
    pipe.lyrics_settings = Lyrics(lyrics="off")


def there(playlist):
    return files(playlist.songs_folder)


def rename(pipe, playlist, settings, preview=False):  # noqa: F811
    pipe.file_settings = settings
    return {result: count for result, count in pipe.rename(playlist, preview).items() if count}


def saved(playlist):
    return [song["download_state"]["file_path"] for song in json.loads(playlist.enriched_file.read_text())]


def test_new_songs(pipe, spotify):  # noqa: F811
    pipe.file_settings = BY_ALBUM
    playlist, counts = pipe.run("jazz")
    assert counts["success"] == 2 and there(playlist) == MOVED and saved(playlist) == [str(playlist.songs_folder / name) for name in MOVED]
    assert pipe.run("jazz")[1]["skipped"] == 2 and pipe.run("jazz", fresh=True)[1]["skipped"] == 2
    spotify.items.append(spotify_item(3))
    assert pipe.sync("jazz")[1] == {"success": 1, "failed": 0, "skipped": 2, "unavailable": 0, "metadata_failed": 0}


def test_songs_are_found_with_other_names(pipe):  # noqa: F811
    """Also if the search starts again, or if the run's file is gone"""
    pipe.file_settings = BY_ALBUM
    playlist, _ = pipe.run("jazz")
    pipe.file_settings = Files()
    assert pipe.run("jazz", fresh=True)[1]["skipped"] == 2 and there(playlist) == MOVED
    assert [len(songs) for songs in pipe.check(pipe.load("jazz")).values()][-1] == 0
    playlist.enriched_file.unlink()
    pipe.file_settings = BY_ALBUM
    assert pipe.run("jazz")[1]["skipped"] == 2


def test_rename_and_back(pipe):  # noqa: F811
    playlist, _ = pipe.run("jazz")
    (playlist.songs_folder / "Song 1.lrc").write_text("words")
    playlist.unedited_folder.mkdir(parents=True)
    (playlist.unedited_folder / "Song 1.mp3").write_text("unedited")
    before = saved(playlist)
    assert rename(pipe, playlist, BY_ALBUM, preview=True) == {"changed": 2} and saved(playlist) == before and "Song 1.mp3" in there(playlist)
    assert rename(pipe, playlist, BY_ALBUM) == {"changed": 2} and rename(pipe, playlist, BY_ALBUM) == {"same": 2}
    assert there(playlist) == sorted([*MOVED, "Artist 1/Album 1/Song 1.lrc"]) and files(playlist.unedited_folder) == [MOVED[0]]
    playlist, counts = pipe.run("jazz")
    assert counts["skipped"] == 2
    assert rename(pipe, playlist, Files()) == {"changed": 2} and saved(playlist) == before
    assert sorted(path.name for path in playlist.songs_folder.iterdir()) == ["Song 1.lrc", *FLAT], "no empty folders"
    assert files(playlist.unedited_folder) == ["Song 1.mp3"]


def test_nothing_is_replaced(pipe):  # noqa: F811
    playlist, _ = pipe.run("jazz")
    mine = playlist.songs_folder / MOVED[0]
    mine.parent.mkdir(parents=True)
    mine.write_text("mine")
    assert rename(pipe, playlist, BY_ALBUM) == {"changed": 2} and mine.read_text() == "mine"
    assert "Artist 1/Album 1/Song 1 - Artist 1.mp3" in there(playlist)
    assert rename(pipe, playlist, BY_ALBUM) == {"same": 2}
    assert rename(pipe, playlist, Files()) == {"changed": 2} and there(playlist) == sorted([MOVED[0], *FLAT])


def test_names_that_fit_stay(pipe):  # noqa: F811
    """Such as "Home - Artist", if the first "Home" is gone"""
    playlist, _ = pipe.run("jazz")
    (playlist.songs_folder / "Song 1.mp3").rename(playlist.songs_folder / "Song 1 - Artist 1.mp3")
    assert rename(pipe, playlist, Files()) == {"same": 2}


def test_failure_and_interruption(pipe, monkeypatch):  # noqa: F811
    playlist, _ = pipe.run("jazz")
    module = load("rename")
    move = module._move

    def broken(old, new):
        if old.name == "Song 1.mp3":
            raise OSError("no")
        return move(old, new)
    monkeypatch.setattr(module, "_move", broken)
    assert rename(pipe, playlist, BY_ALBUM) == {"failed": 1, "changed": 1} and there(playlist) == [MOVED[1], FLAT[0]]
    assert saved(playlist) == [str(playlist.songs_folder / name) for name in (FLAT[0], MOVED[1])]

    def stopped(*names):
        raise KeyboardInterrupt
    monkeypatch.setattr(module, "_move", stopped)
    with pytest.raises(KeyboardInterrupt):
        rename(pipe, playlist, BY_ALBUM)
    assert saved(playlist)[0].endswith(FLAT[0])
    monkeypatch.setattr(module, "_move", move)
    assert rename(pipe, playlist, BY_ALBUM) == {"changed": 1, "same": 1}


def test_undo_an_update_after_renaming(pipe):  # noqa: F811
    playlist, _ = pipe.run("jazz")
    pipe.tag_settings = Tags(sort_names=None)
    assert pipe.update(playlist)["changed"] == 2
    rename(pipe, playlist, Files(names="{artist}/{title}"))
    assert "TSOP" not in ID3(playlist.songs_folder / "Artist 1/Song 1.mp3")
    assert pipe.undo_update(playlist)["changed"] == 2 and "TSOP" in ID3(playlist.songs_folder / "Artist 1/Song 1.mp3")


def test_command(run, tmp_path):  # noqa: F811
    run("run", "jazz")
    code, out = run("rename", "jazz", "--file-names", "{artist}/{title}", "--preview", "--yes")
    assert code == 0 and "Song 1.mp3 -> Artist 1/Song 1.mp3" in out and "Would be renamed: 2" in out and "only a preview" in out
    assert run("rename", "jazz", "--file-names", "{artist}/{title}")[0] == 1  # nobody can be asked
    assert run("rename", "jazz", "--file-names", "{artist}/{title}", "--yes")[0] == 0
    playlist = Pipeline(tmp_path).load("jazz")
    assert there(playlist) == ["Artist 1/Song 1.mp3", "Artist 2/Song 2.mp3"]
    code, out = run("rename", "jazz", "--file-names", "{artist}")
    assert code == 2 and "must have {title}" in out
