"""Which album a song is really from, if the playlist has it from several."""
import pytest

from tests.support.data import entry, make_mp3
from tests.support.modules import load

originals = load("originals")
OPTIONS = {"folder": None, "is_usable": lambda song: song["youtube"] is not None}


def albums(*releases):
    """(album, date, its type) of the same song"""
    return [entry(n, name="One", artists=["Band"], album=album, release_date=date, **({"album_type": kind[0]} if kind else {}))
            for n, (album, date, *kind) in enumerate(releases, 1)]


@pytest.mark.parametrize("releases", [
    [("Greatest Hits", "1990"), ("Album", "1995")],
    [("Hits of Today", "1990-01-01", "compilation"), ("Album", "1995", "album")],
    [("One", "1990", "single"), ("Album", "1991", "album")],
    [("Greatest Hits", "1980"), ("One", "1990", "single")],
    [("The Film (Original Motion Picture Soundtrack)", "1990"), ("Album", "1995")],
    [("Archives Vol. I", "2009"), ("Album (50th Anniversary Edition)", "1972")],
    [("Album (Deluxe Edition)", "1977"), ("Album", "1977-02-04")],
    [("Album (20th Anniversary Deluxe Edition)", "2004"), ("Album", "2005-02-08")],
    [("Album (2021 Remaster)", "2021"), ("Album", "2001")],
    [("Live Later", None), ("Album", "2001")],
    [("Live Later", "2001-05-01"), ("Album", "2001-02-01")],
    [(None, "2005"), ("Album", "2001")]])
def test_the_second_is_the_original(releases):
    songs = albums(*releases)
    assert originals.original_of(songs, [0, 1]) == 1 and originals.original_of(songs[::-1], [0, 1]) == 0


def test_various_artists_are_a_collection():
    songs = albums(("Party", "1990"), ("Album", "1995"))
    songs[0]["spotify"]["album_artists"] = ["Various Artists"]
    assert originals.original_of(songs, [0, 1]) == 1


def test_equal_ones_keep_the_first():
    assert originals.original_of(albums(("Album", "1995"), ("Album", "1995")), [0, 1]) == 0


NAMES = ["One", "One - Band"]


def test_the_original_is_downloaded():
    songs = albums(("Greatest Hits", "1990"), ("Album", "1995"))
    assert originals.find_duplicates(songs, NAMES, **OPTIONS) == {0: "One - Band"}
    best_of, original = originals.with_original_albums(songs, NAMES, **OPTIONS)
    assert (best_of["spotify"]["album"], original["spotify"]["album"]) == ("Greatest Hits", "Album"), "both would be right in their own MP3"


def test_without_a_video_the_other_one_gets_its_album():
    songs = albums(("Greatest Hits", "1990"), ("Album", "1995"))
    songs[1]["youtube"] = None
    songs[0]["spotify"]["genres"], songs[0]["spotify"]["disc_tracks"] = ["rock"], 40
    before = str(songs)
    assert originals.find_duplicates(songs, NAMES, **OPTIONS) == {1: "One"}
    tagged = originals.with_original_albums(songs, NAMES, **OPTIONS)[0]["spotify"]
    assert (tagged["album"], tagged["release_date"], tagged["track_number"]) == ("Album", "1995", 2)
    assert "disc_tracks" not in tagged, "that is about the other album"
    assert tagged["genres"] == ["rock"] and tagged["isrc"] == songs[0]["spotify"]["isrc"] and tagged["spotify_url"] == songs[0]["spotify"]["spotify_url"]
    assert str(songs) == before
    assert originals.with_original_albums(songs, NAMES, use=False, **OPTIONS)[0]["spotify"] == songs[0]["spotify"]
    songs[0]["youtube"] = None
    assert originals.find_duplicates(songs, NAMES, **OPTIONS) == {}


def test_the_same_recording_has_one_file():
    songs = albums(("Greatest Hits", "1990"), ("Album", "1995"))
    tagged = originals.with_original_albums(songs, ["One", "One"], **OPTIONS)
    assert [song["spotify"]["album"] for song in tagged] == ["Album", "Album"]


def test_own_files_keep_their_album():
    """It is a part of what they are recognized by"""
    songs = albums(("Greatest Hits", "1990"), ("Album", "1995"))
    songs[0]["spotify"].update(spotify_url=None, isrc=None, id=None)
    songs[1]["youtube"] = None
    assert originals.with_original_albums(songs, NAMES, **OPTIONS)[0] is songs[0]


def test_several_mp3s(tmp_path):
    """Only one gets the original album, and none if the original has its own"""
    tagger, artwork = load("tagger"), load("artwork")
    from tests.support.data import JPEG
    songs = albums(("Greatest Hits", "1990"), ("The Best of", "1991"), ("Album", "1995"))
    names = ["A", "B", "C"]

    def save(number):
        path = str(make_mp3(tmp_path / f"{names[number]}.mp3"))
        tagger.tag_from_enriched(songs[number], path)
        artwork.embed_cover_art(path, JPEG)

    def tagged():
        return [song["spotify"]["album"] for song in originals.with_original_albums(songs, names, str(tmp_path))]
    save(0)
    save(1)
    assert tagged() == ["Album", "The Best of", "Album"]
    assert originals.find_duplicates(songs, names, str(tmp_path), lambda song: True) == {2: "A"}
    save(2)
    assert tagged() == ["Greatest Hits", "The Best of", "Album"]
    assert originals.find_duplicates(songs, names, str(tmp_path), lambda song: True) == {}
