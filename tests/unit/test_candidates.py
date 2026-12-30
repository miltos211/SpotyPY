"""Choosing the video that is the song."""
import pytest

from tests.support.data import track
from tests.support.modules import load

best_video = load("candidates").best_video


def video(title, artist="Somebody", seconds=None):
    return {"videoId": title, "title": title, "artists": [{"name": artist}], "duration_seconds": seconds}


def best(song, *videos):
    found = best_video(song, list(videos))
    return found and found["title"]


def test_the_song_beats_an_unrelated_first_result():
    assert best(track(1), video("Other", "Nobody"), video("Song 1", "Artist 1")) == "Song 1"


def test_nothing_fits():
    assert best(track(1, name="Electric Feel", artists=["MGMT"]), video("Blinding Lights", "The Weeknd", 262)) is None
    assert best(track(1)) is None


def test_first_one_wins_between_equals():
    assert best(track(1), video("Song 1", "Artist 1"), video("Song 1 (Live)", "Artist 1")) == "Song 1"


def test_length_decides_between_versions():
    assert best(track(1), video("Song 1", "Artist 1", 390), video("Song 1!", "Artist 1", 201)) == "Song 1!"


@pytest.mark.parametrize("song, found", [
    ({"name": "Señorita", "artists": ["Beyoncé"]}, video("SENORITA", "Beyonce")),
    ({"name": "Song (feat. B) [Deluxe]", "artists": ["A"]}, video("Song", "A")),
    ({"name": "Song - 2011 Remaster", "artists": ["A"]}, video("Song", "A")),
    ({"name": "Песня", "artists": ["Кино"]}, video("Pesnya", "Kino", 200)),
    ({"name": "Song", "artists": ["A"]}, video("A - Song (Official Video)", "Label")),
    ({"name": "Song", "artists": []}, {"title": "Song"}),
    ({"name": "Broccoli", "artists": ["DRAM"]}, video("Broccoli", "D.R.A.M.")),
    ({"name": "Hurricane", "artists": ["Electric Callboy"]}, video("Hurrikan", "Electric Callboy")),
    ({"name": "Stronger", "artists": ["Ye"]}, video("Stronger", "Kanye West", 201)),
    ({"name": "Χάθηκα", "artists": ["Anser"]}, video("Xathika", "Anser")),
], ids=["accents", "brackets", "remaster", "alphabet", "artist-in-title", "no-artists", "dots", "typo", "new-name", "title-alphabet"])
def test_other_spellings(song, found):
    assert best(track(1, **song), found) == found["title"]


@pytest.mark.parametrize("title, artist, seconds", [
    ("Trains", "Smith", 333), ("Trains", "Smith", 200), ("Orchard", "Jones", 333), ("Orchard", "Jones", None),
    ("Trains", "Jones", 201), ("Τρένα", "Jones", 333), ("Τρένα", "Smith", 333), ("", "", None)])
def test_one_thing_in_common_is_not_enough(title, artist, seconds):
    assert best(track(1, name="Orchard", artists=["Smith"]), video(title, artist, seconds)) is None
