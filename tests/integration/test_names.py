"""Playlists never get each other's files, whatever they are called."""
from pathlib import Path

import pytest

from spotyt import Pipeline
from tests.integration.test_pipeline import music, pipe, spotify  # noqa: F401 (fixtures)
from tests.support.data import spotify_item
from tests.support.modules import load
from tests.unit.test_spotify import playlist as listed

names, playlists, errors = load("names"), load("spotify_playlists"), load("errors")
pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]


@pytest.fixture
def library(pipe, spotify, monkeypatch):  # noqa: F811
    """library("A", "B"): the user has these playlists. Song n is in playlist n"""
    def have(*titles):
        items = [dict(listed(n), name=title, id=str(n) * 22) for n, title in enumerate(titles, 1)]
        monkeypatch.setattr(spotify, "current_user_playlists", lambda limit, offset=0: {"items": items, "next": None})
        monkeypatch.setattr(spotify, "playlist_items", lambda playlist_id, limit, offset: {"items": [spotify_item(int(playlist_id[0]))]})
        pipe._finder.known = None
        return pipe
    return have


def song(result):
    return result[0].songs[0]["spotify"]["name"]


def test_names_that_give_the_same_file(library):
    pipe = library("Road / Trip", "Road Trip")
    first, second = pipe.run(1), pipe.run(2)
    assert (song(first), song(second)) == ("Song 1", "Song 2")
    assert (first[0].name, second[0].name) == ("Road_Trip", "Road_Trip_" + "2" * 22)
    for asked, expected in [("Road / Trip", first), ("Road Trip", second), (1, first), (2, second), (second[0].name, second)]:
        again = Pipeline(pipe.folder, pipe.threads)
        assert again.load(asked).songs == expected[0].songs, asked
        assert song(again.run(asked)) == song(expected)
    assert song(pipe.run(second[0].name, fresh=True)) == "Song 2"


def test_name_that_looks_like_a_search_result(library):
    pipe = library("Mix", "Mix-enriched")
    mix = pipe.run("Mix")
    assert song(pipe.run("Mix-enriched")) == "Song 2" and song(pipe.run("Mix")) == "Song 1"
    assert {file.name for file in pipe.earlier_files()} == {"Mix-enriched.json", "Mix-enriched_-enriched.json"}
    assert mix[0].enriched_file.name == "Mix-enriched.json"


def test_same_words_for_another_playlist(library):
    """Jazz meant Jazz Live, until there was a playlist with exactly that name"""
    pipe = library("Jazz Live")
    assert song(pipe.run("Jazz")) == "Song 1"
    library("Jazz Live", "Jazz")
    assert song(pipe.run("Jazz")) == "Song 1", "continues the earlier run"
    assert song(pipe.run("Jazz", fresh=True)) == song(pipe.run("Jazz")) == "Song 2"
    assert (pipe.folder / "out/Jazz-enriched.json").exists() and len(pipe.earlier_files()) == 2


def test_files_of_earlier_versions(library):
    """They don't say which playlist they belong to"""
    pipe = library("Road / Trip", "Road Trip", "Rock")
    for asked in ("Road Trip", "Rock"):
        pipe.run(asked)
    (pipe.folder / "out/.playlists").unlink()
    assert song(pipe.run(3)) == "Song 3" and song(pipe.run("Road Trip")) == "Song 2"
    for number in (1, 2):
        with pytest.raises(errors.SpotytError, match="2 of your playlists could be meant"):
            pipe.run(number)


@pytest.mark.parametrize("content", ["{", "[]", '{"owners": 5}'])
def test_damaged_list_of_names(library, content):
    pipe = library("Rock")
    pipe.run("Rock")
    (pipe.folder / "out/.playlists").write_text(content)
    assert pipe.run("Rock")[1]["skipped"] == 1


LISTS = [{"name": name, "id": str(n)} for n, name in enumerate(["Jazz Live", "Jazz", "JAZZ", None, "Rock", "Rock", "Pop hits"])]


@pytest.mark.parametrize("text, expected", [("Jazz", "1"), ("JAZZ", "2"), ("pop HITS", "6"), ("hits", "6"), ("live", "0"), ("x", None)])
def test_exact_name_comes_first(text, expected):
    assert playlists.find_playlist(text, LISTS) == expected


@pytest.mark.parametrize("text, choices", [("jazz", "2. Jazz, 3. JAZZ"), ("Rock", "5. Rock, 6. Rock"), ("z", "1. Jazz Live, 2. Jazz, 3. JAZZ")])
def test_unclear_name(text, choices):
    with pytest.raises(errors.SpotifyError, match=f"Several playlists fit '{text}'.*{choices}"):
        playlists.find_playlist(text, LISTS)


def test_two_exports_at_the_same_time(library, monkeypatch):
    pipe = library("A B", "A/B")
    other, get_tracks = Pipeline(pipe.folder), load("pipeline").get_playlist_tracks

    def meanwhile(sp, playlist_id):
        if playlist_id.startswith("1"):
            other.search(other.export(2))
        return get_tracks(sp, playlist_id)
    monkeypatch.setattr(load("pipeline"), "get_playlist_tracks", meanwhile)
    pipe.search(pipe.export(1))
    assert len(pipe.earlier_files()) == 2 and [song([pipe.load(n)]) for n in (1, 2)] == ["Song 1", "Song 2"]


def test_failed_export_gives_the_name_back(library, monkeypatch):
    pipe = library("A B", "A/B")
    with monkeypatch.context() as broken:
        broken.setattr(load("pipeline"), "get_playlist_tracks", lambda *a: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            pipe.export(1)
    assert pipe.export(2).name == "A_B"


def test_title_that_looks_like_another_file(library):
    """Otherwise the wrong playlist is pushed"""
    pipe = library("Road Trip", "Road_Trip")
    pipe.run(1)
    with pytest.raises(errors.FileError, match="not exported yet"):
        pipe.load("Road_Trip")
    pipe.run(2)
    assert [song([Pipeline(pipe.folder).load(asked)]) for asked in ("Road Trip", "Road_Trip")] == ["Song 1", "Song 2"]


def test_playlist_called_like_the_liked_songs(library):
    today = Path(load("spotify_tracks").liked_songs_path()[0]).name
    pipe = library(today, f"{today}_first_1")
    mine = pipe.run(1)[0], pipe.run(2)[0]
    assert pipe.earlier_liked_songs() is None
    assert len(pipe.run_liked_songs()[0].songs) == 2 and len(pipe.run_liked_songs(limit=1)[0].songs) == 1
    assert [song([pipe.load(n)]) for n in (1, 2)] == ["Song 1", "Song 2"] and len({p.name for p in mine}) == 2


def test_liked_songs_never_replace_a_playlist(library):
    """Files of earlier versions could have such a name"""
    pipe = library("Rock")
    today = Path(load("spotify_tracks").liked_songs_path()[0]).name
    names.PlaylistNames(pipe.folder).remember(today, "1" * 22)
    with pytest.raises(errors.SpotytError, match="belong to a playlist"):
        pipe.export_liked_songs()


def test_greek_letters(library):
    pipe = library("ΟΔΟΣ", "οδοσ")
    assert (song(pipe.run(1)), song(pipe.run(2))) == ("Song 1", "Song 2") and len(pipe.earlier_files()) == 2
