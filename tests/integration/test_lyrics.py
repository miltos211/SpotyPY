"""Lyrics for new songs and for songs that are already there. A fake LRCLIB."""
import json

import pytest
from mutagen.id3 import ID3, SYLT, USLT

from spotyt import Download, Lyrics, Tags
from tests.conftest import Response
from tests.integration.test_pipeline import music, pipe, spotify  # noqa: F401 (fixtures)
from tests.integration.test_spotyt_command import run  # noqa: F401 (fixture)
from tests.integration.test_update import everything, sound
from tests.support.modules import load

lrclib = load("lrclib")
pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]
GET, SEARCH = lrclib.ADDRESS + "get", lrclib.ADDRESS + "search"
TIMED, PLAIN = "[00:01.00] la\n[00:05.50] li", "la\nli"
ANY_LENGTH = {"length_difference": None}  # the fake downloads last a second


def answers(web, timed=TIMED, plain=PLAIN, **more):
    web.pages[GET] = Response(payload={"syncedLyrics": timed, "plainLyrics": plain, **more})


@pytest.fixture
def jazz(pipe):  # noqa: F811
    """Two songs without lyrics"""
    pipe.lyrics_settings = Lyrics(lyrics="off")
    return pipe.run("jazz")[0]


def path(playlist, ending=".mp3"):
    return playlist.songs_folder / f"Song 1{ending}"


def text(playlist):
    return [frame.text for frame in ID3(path(playlist)).getall("USLT")]


def add(pipe, playlist, again=False, **settings):  # noqa: F811
    """Returns only the counts that aren't 0"""
    pipe.lyrics_settings = Lyrics(**{**ANY_LENGTH, **settings})
    return {result: count for result, count in pipe.add_lyrics(playlist, again).items() if count}


@pytest.mark.parametrize("wanted, expected", [("best", [TIMED]), ("timed", [TIMED]), ("plain", [PLAIN]), ("off", [])])
def test_new_songs(pipe, web, wanted, expected):  # noqa: F811
    answers(web)
    pipe.lyrics_settings = Lyrics(lyrics=wanted, **ANY_LENGTH)
    result, counts = pipe.run("jazz")
    assert counts["success"] == 2 and text(result) == expected and (GET in web.requested) == bool(expected)
    assert ID3(path(result)).getall("APIC") and "lyrics" not in result.songs[0]


def test_songs_that_are_there(pipe, jazz, web):  # noqa: F811
    answers(web)
    heard, before = sound(jazz), ID3(path(jazz))
    assert text(jazz) == [] and add(pipe, jazz) == {"timed": 2} and text(jazz) == [TIMED]
    after = ID3(path(jazz))
    assert sound(jazz) == heard and all(after[name] == before[name] for name in before)
    web.requested.clear()
    assert add(pipe, jazz) == {"kept": 2} and web.requested == []
    pipe.tag_settings = Tags(artists="first", clean_titles=False)
    pipe.update(jazz)
    assert text(jazz) == [TIMED], "an update of the tags keeps them"


def test_only_plain_ones(pipe, jazz, web):  # noqa: F811
    answers(web, timed=None)
    assert add(pipe, jazz, lyrics="timed") == {"none": 2} and text(jazz) == []
    assert [song["lyrics"] for song in json.loads(jazz.enriched_file.read_text())] == ["plain", "plain"]
    web.requested.clear()
    assert add(pipe, jazz, lyrics="timed") == {"none": 2} and web.requested == []
    assert add(pipe, jazz) == {"plain": 2} and text(jazz) == [PLAIN]


def test_other_length(pipe, jazz, web):  # noqa: F811
    """The times would be wrong"""
    answers(web)
    assert add(pipe, jazz, length_difference=5) == {"plain": 2} and text(jazz) == [PLAIN]
    assert add(pipe, jazz, length_difference=5, lyrics="timed") == {"kept": 2}, "nothing better was found"


def test_none_is_remembered(pipe, jazz, web):  # noqa: F811
    assert add(pipe, jazz) == {"none": 2} and GET in web.requested
    web.requested.clear()
    assert add(pipe, jazz) == {"none": 2} and web.requested == []
    answers(web, timed=None, plain=None, instrumental=True)
    assert add(pipe, jazz, again=True) == {"none": 2} and jazz.songs[0]["lyrics"] == "instrumental"
    answers(web)
    assert add(pipe, jazz, again=True) == {"timed": 2} and "lyrics" not in json.loads(jazz.enriched_file.read_text())[0]


@pytest.mark.parametrize("mine", [USLT(encoding=3, lang="eng", desc="", text="mine"), SYLT(encoding=3, lang="eng", format=2, type=1, text=[("mine", 5)]), ".lrc", ".txt"])
def test_lyrics_of_the_user_stay(pipe, jazz, web, mine):  # noqa: F811
    answers(web)
    if isinstance(mine, str):
        path(jazz, mine).write_text("mine")
    else:
        tags = ID3(path(jazz))
        tags.add(mine)
        tags.save(path(jazz))
    before = {file: content for file, content in everything(jazz.songs_folder).items() if "Song 1" in file.name}
    for settings in ({}, {"lyrics": "plain"}, {"place": "both"}, {"lyrics": "off"}):
        add(pipe, jazz, **settings)
        assert {file: content for file, content in everything(jazz.songs_folder).items() if "Song 1" in file.name} == before


def test_changed_by_the_user(pipe, jazz, web):  # noqa: F811
    answers(web)
    add(pipe, jazz, place="both")
    path(jazz, ".lrc").write_text("mine")
    assert add(pipe, jazz, lyrics="off") == {"kept": 1, "removed": 1} and path(jazz, ".lrc").read_text() == "mine" and text(jazz) == [TIMED]


def test_other_kinds_later(pipe, jazz, web):  # noqa: F811
    answers(web)
    add(pipe, jazz)
    web.requested.clear()
    assert add(pipe, jazz, lyrics="plain") == {"plain": 2} and text(jazz) == [PLAIN] and web.requested == []
    assert add(pipe, jazz, lyrics="timed") == {"timed": 2} and text(jazz) == [TIMED]
    assert add(pipe, jazz, lyrics="off") == {"removed": 2} and text(jazz) == [] and "TXXX:SPOTYT_LYRICS" not in ID3(path(jazz))


def test_places(pipe, jazz, web):  # noqa: F811
    answers(web)
    assert add(pipe, jazz, place="file") == {"timed": 2} and text(jazz) == [] and path(jazz, ".lrc").read_text() == TIMED + "\n"
    web.requested.clear()
    assert add(pipe, jazz, place="both") == {"timed": 2} and text(jazz) == [TIMED] and web.requested == []
    assert add(pipe, jazz, place="both") == {"kept": 2}
    assert add(pipe, jazz, place="both", lyrics="plain") == {"plain": 2}
    assert not path(jazz, ".lrc").exists() and path(jazz, ".txt").read_text() == PLAIN + "\n" and text(jazz) == [PLAIN]
    assert add(pipe, jazz, lyrics="off") == {"removed": 2} and not path(jazz, ".txt").exists()


def test_no_answer(pipe, web, spotify, caplog):  # noqa: F811
    """The download worked anyway, and it isn't noted as having no lyrics"""
    web.pages[GET] = Response(status=429)
    result, counts = pipe.run("jazz")
    assert counts["success"] == 2 and "lyrics" not in result.songs[0] and "didn't answer for 2 songs" in caplog.text
    assert add(pipe, result) == {"failed": 2}
    path(result).unlink()
    answers(web)
    assert add(pipe, result) == {"timed": 1, "missing": 1}


def test_stops_if_the_site_is_gone(pipe, jazz, web, monkeypatch, caplog):  # noqa: F811
    monkeypatch.setattr(lrclib, "GIVE_UP", 1)
    web.pages[GET] = Response(status=500)
    assert add(pipe, jazz) == {"failed": 1} and "doesn't answer anymore" in caplog.text


def test_cannot_be_saved(pipe, jazz, web, monkeypatch):  # noqa: F811
    answers(web)
    monkeypatch.setattr(load("lyrics"), "edit_copy", lambda path, change: 1 / 0)
    before = everything(jazz.songs_folder)
    assert add(pipe, jazz) == {"failed": 2} and everything(jazz.songs_folder) == before


def test_command(run, web):  # noqa: F811
    answers(web)
    assert run("run", "jazz", "--lyrics", "off", "--pace", "none")[0] == 0
    code, shown = run("lyrics", "jazz", "--lyrics-length-difference", "none")
    assert code == 0 and "Song 1: timed" in shown and "Timed lyrics: 2, plain: 0" in shown
    assert "there already: 2" in run("lyrics", "jazz")[1] and "Removed: 2" in run("lyrics", "jazz", "--lyrics", "off")[1]
    assert "use: spotyt lyrics" in run("run", "jazz")[1]
    web.pages[GET] = Response(status=500)
    code, shown = run("lyrics", "jazz")
    assert code == 1 and "No answer: 2" in shown
    assert run("lyrics", "--liked-songs")[0] == 1
