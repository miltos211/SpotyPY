"""spotyt sync: new songs from Spotify, and the same song from two albums."""
import json

import pytest

from spotyt import Download
from tests.integration.test_menu import menu  # noqa: F401 (fixture)
from tests.integration.test_pipeline import music, pipe, spotify  # noqa: F401 (fixtures)
from tests.integration.test_spotyt_command import run  # noqa: F401 (fixture)
from tests.support.data import entry, spotify_item, track
from tests.support.modules import load

errors, sync, versions = load("errors"), load("sync"), load("versions")
pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]


def names(playlist):
    return [song["spotify"]["name"] for song in playlist.songs]


def exported(playlist):
    return [song["name"] for song in json.loads(playlist.export_file.read_text())]


@pytest.mark.parametrize("liked", [True, False])
def test_new_songs(pipe, spotify, music, liked):  # noqa: F811
    first, _ = pipe.run_liked_songs() if liked else pipe.run("jazz")
    old = [json.dumps(song) for song in first.songs]
    before = {file: file.read_bytes() for file in first.songs_folder.iterdir()}
    spotify.items.insert(0, spotify_item(3))
    spotify.items.append(spotify_item(4))
    del spotify.items[1]  # Song 1 is no longer on Spotify, and stays
    music.searches = 0

    result, counts = pipe.sync_liked_songs() if liked else pipe.sync("jazz")
    assert names(result) == exported(result) == ["Song 1", "Song 3", "Song 2", "Song 4"]
    assert counts["success"] == 2 and counts["skipped"] == 2 and result.enriched_file == first.enriched_file
    assert music.searches == 2 * searches_per_song(pipe, music), "only the new ones"
    assert [json.dumps(result.songs[position]) for position in (0, 2)] == old
    assert {file: file.read_bytes() for file in before} == before
    assert [song["spotify"]["name"] for song in json.loads(result.enriched_file.read_text())] == names(result)
    assert (pipe.sync_liked_songs() if liked else pipe.sync("jazz"))[1]["skipped"] == 4


def searches_per_song(pipe, music):  # noqa: F811
    before = music.searches
    pipe._match([track(7)])
    used, music.searches = music.searches - before, before
    return used


def test_without_an_earlier_run(pipe):  # noqa: F811
    assert pipe.sync("jazz")[1]["success"] == 2 and pipe.sync_liked_songs()[1]["success"] == 2


def test_missing_songs_are_downloaded_too(pipe):  # noqa: F811
    result, _ = pipe.run("jazz")
    (result.songs_folder / "Song 2.mp3").unlink()
    assert pipe.sync("jazz")[1]["success"] == 1


def test_only_looking(pipe, spotify, music):  # noqa: F811
    result, _ = pipe.run("jazz")
    spotify.items.append(spotify_item(3))
    before, music.searches = {file: file.read_bytes() for file in pipe.folder.rglob("*") if file.is_file()}, 0
    assert [song["name"] for song in pipe.new_songs(result)] == ["Song 3"] and music.searches == 0
    assert {file: file.read_bytes() for file in pipe.folder.rglob("*") if file.is_file()} == before


def test_nobody_knows_which_songs(pipe):  # noqa: F811
    result, _ = pipe.run("jazz")
    (pipe.folder / "out/.playlists").unlink()
    with pytest.raises(errors.SpotytError, match="It isn't known"):
        pipe.new_songs(result)
    sample, _ = pipe.run_liked_songs(limit=1)
    with pytest.raises(errors.SpotytError, match="It isn't known"):
        pipe.sync(sample.name)
    assert len(pipe.load(sample.name).songs) == 1


def test_stopping_at_the_question_changes_nothing(pipe, spotify, music):  # noqa: F811
    result, _ = pipe.run("jazz")
    before, music.searches = result.enriched_file.read_bytes(), 0
    spotify.items.append(spotify_item(3))
    pipe.download_settings, asked = Download(quality=9), []
    pipe.on_other_options = lambda playlist, changes: asked.append(changes) or "stop"
    with pytest.raises(errors.SpotytError):
        pipe.sync("jazz")
    assert result.enriched_file.read_bytes() == before and music.searches == 0
    pipe.on_other_options = lambda playlist, changes: asked.append(changes) or "same"
    assert pipe.sync("jazz")[1]["success"] == 1 and len(asked) == 2


def test_failed_searches_are_tried_again(pipe, spotify, music, monkeypatch):  # noqa: F811
    pipe.run("jazz")
    spotify.items.append(spotify_item(3))

    def broken(query, **options):
        raise ConnectionError("offline")
    monkeypatch.setattr(music, "search", broken)
    result, counts = pipe.sync("jazz")
    assert counts["unavailable"] == 1 and names(result)[-1] == "Song 3"
    monkeypatch.undo()
    monkeypatch.setattr(load("music"), "connect_youtube_music", lambda: music)
    assert any(song.get("search_failed") for song in json.loads(result.enriched_file.read_text()))


def test_another_id_for_the_same_recording():
    old = [track(1), track(2)]
    moved = track(1, id="new", spotify_url="https://open.spotify.com/track/new")
    assert sync.find_new(old, [moved, track(2)]) == []
    assert sync.find_new(old, [moved, track(1), track(2)]) == [moved], "both are liked"
    assert sync.find_new([track(1, id=None)], [track(1), track(3), track(3)]) == [track(3)]


def test_order():
    old = [track(n) for n in (5, 1, 2, 3)]
    listed = [track(n) for n in (9, 1, 8, 7, 3, 2, 6)]
    new = {track(n)["id"]: track(n) for n in (9, 8, 7, 6)}
    assert [song["track_number"] for song in sync.insert_new(old, new, listed)] == [5, 9, 1, 2, 8, 7, 3, 6]


def test_same_songs():
    songs = [entry(1, name="One", artists=["Band"]), entry(2, name="One - 2011 Remaster", artists=["Band", "Guest"], duration_ms=202_000),
             entry(3, name="One - Live at Home", artists=["Band"]), entry(4, name="One", artists=["Others"]),
             entry(5, name="One", artists=["Band"], duration_ms=240_000), entry(6, name="One", artists=["Band"], explicit=True),
             entry(7, name="one (Remastered)", artists=["BAND"], duration_ms=None), entry(8, name="???", artists=["Band"]), entry(9, name="!!", artists=["Band"])]
    assert versions.same_songs(songs) == [[0, 1]]


@pytest.fixture
def albums(pipe, spotify):  # noqa: F811
    spotify.items[:] = [spotify_item(1, name="One"), spotify_item(2, name="One - 2011 Remaster", artists=[{"name": "Artist 1"}]), spotify_item(3)]
    pipe.download_settings = Download(sleep=(0, 0), pace=None, duplicates="skip")
    return pipe


def test_skipping_duplicates(albums, caplog):
    result, counts = albums.run("jazz")
    assert (counts["success"], counts["skipped"]) == (2, 1)
    assert sorted(file.name for file in result.songs_folder.glob("*.mp3")) == ["One.mp3", "Song 3.mp3"]
    assert albums.run("jazz")[1]["skipped"] == 3
    albums.download_settings = Download(sleep=(0, 0), pace=None, duplicates="keep")
    assert albums.run("jazz")[1]["success"] == 1, "both are wanted now"
    albums.download_settings = Download(sleep=(0, 0), pace=None, duplicates="skip")
    (result.songs_folder / "Song 3.mp3").unlink()
    albums.run("jazz")
    assert len(list(result.songs_folder.glob("*.mp3"))) == 3, "nothing is deleted"
    (result.songs_folder / "One.mp3").unlink()
    assert albums.run("jazz")[1]["success"] == 0, "the remaster is there"


def test_the_one_that_works_is_downloaded(albums, spotify):  # noqa: F811
    result, _ = albums.run("jazz")
    (result.songs_folder / "One.mp3").unlink()
    result.songs[0]["youtube"] = None
    result.enriched_file.write_text(json.dumps(result.songs))
    assert albums.run("jazz")[1]["success"] == 1 and (result.songs_folder / "One - 2011 Remaster.mp3").exists()


def test_command(run, spotify):  # noqa: F811
    assert run("sync", "jazz", "--preview")[0] == 1
    assert run("sync", "jazz")[0] == 0
    spotify.items.append(spotify_item(3))
    code, shown = run("sync", "jazz", "--preview")
    assert code == 0 and "Song 3 by Artist 3" in shown and "New on Spotify: 1" in shown
    code, shown = run("sync", "jazz")
    assert code == 0 and "1 new songs on Spotify, 2 in" in shown and "Downloaded: 1, already there: 2" in shown
    assert "Downloaded: 3" in run("sync", "--liked-songs")[1]
    assert run("sync", "--liked-songs", "--preview")[0] == 0


def test_menu(menu):  # noqa: F811
    assert "Downloaded: 2" in menu("6", "jazz", "")
    assert "already there: 2" in menu("6", "jazz", "") and "Downloaded: 2" in menu("6", "l", "")
