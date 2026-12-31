"""Choosing the video that is the song."""
import pytest

from tests.support.data import track
from tests.support.modules import load

best_video, doubts = load("candidates").best_video, load("candidates").doubts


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


SARA = {"name": "Sara", "artists": ["Bob Dylan"]}


def certain(song, *videos):
    found = load("candidates").certain_video(song, list(videos))
    return found and found["title"]


@pytest.mark.parametrize("title, artist, seconds", [
    ("Sara (Official Audio)", "Bob Dylan", 203), ("Bob Dylan - Sara (Lyrics)", "Somebody", 200)])
def test_certain_video(title, artist, seconds):
    assert certain(track(1, **SARA), video(title, artist, seconds)) == title


@pytest.mark.parametrize("title, artist, seconds", [
    ("Sara", "Bob Dylan", 206), ("Sara", "Bob Dylan", None), ("Sara", "Somebody", 200), ("Sarah Jane", "Bob Dylan", 200),
    ("Sara (Live)", "Bob Dylan", 200), ("Bob Dylan - Sara [SPED UP]", "Somebody", 200), ("Sara (By Bob Dylan)", "ZZang KARAOKE", 200)],
    ids=["length", "unknown-length", "artist", "title", "live", "sped-up", "karaoke-channel"])
def test_not_certain(title, artist, seconds):
    assert certain(track(1, **SARA), video(title, artist, seconds)) is None


def test_apostrophes_do_not_matter():
    assert certain(track(1, name="My Womans Head", artists=["Bob Dylan"]), video("My Woman's Head", "Bob Dylan", 200))


def test_a_live_song_can_be_live():
    assert certain(track(1, name="Sara - Live", artists=["Bob Dylan"]), video("Sara (Live)", "Bob Dylan", 200))


def test_the_artists_own_channel_comes_first():
    assert certain(track(1, **SARA), video("Bob Dylan - Sara", "Somebody", 200), video("Sara", "Bob Dylan", 202)) == "Sara"


def test_an_unknown_alphabet_needs_the_artists_channel_and_the_length():
    song = track(1, name="The Word II", artists=["Shigeo Sekito"])
    assert certain(song, video("ザ・ワード", "Shigeo Sekito", 201))
    assert certain(song, video("ザ・ワード", "Shigeo Sekito", 204)) is None
    assert certain(song, video("Shigeo Sekito ザ・ワード", "Somebody", 200)) is None


@pytest.mark.parametrize("title, artist, fits", [
    ("Μιχάλης Σταυρουλάκης - Συμπεθέρα", "Somebody", True), ("Συμπεθέρα", "Μιχάλης Σταυρουλάκης", True),
    ("Ξημερώνει", "Μιχάλης Σταυρουλάκης", False), ("Συμπεθέρα", "Άλλος", False)])
def test_greek_is_compared_by_sound(title, artist, fits):
    song = track(1, name="Simpethera", artists=["Michalis Stavroulakis"])
    assert bool(certain(song, video(title, artist, 200))) is fits


@pytest.mark.parametrize("title, artist", [
    ("Sara (Originally Performed By Bob Dylan)", "Hits"), ("Sara (Made Famous by Bob Dylan)", "Hits"),
    ("Sara", "Done Again (In The Style of Bob Dylan)"), ("Bob Dylan Sara Zumba", "Somebody"), ("Bob Dylan - Sara (doomer wave)", "Somebody")])
def test_fakes(title, artist):
    fake = video(title, artist, 200)
    assert certain(track(1, **SARA), fake) is None
    assert "version" in doubts(track(1, **SARA), fake)
    assert best(track(1, **SARA), fake, video("Sara", "Bob Dylan", 200)) == "Sara"


def test_a_cover_note_in_the_songs_own_name():
    song = track(1, name="Sara (Made Famous by Bob Dylan)", artists=["Hits"])
    assert doubts(song, video("Sara (Made Famous by Bob Dylan)", "Hits", 200)) == []


@pytest.mark.parametrize("title, seconds, against", [
    ("Roses (Imanbek Remix)", 200, []), ("Roses (Imanbek RMX)", 200, []), ("Roses", 204, ["version"]), ("Roses", 201, [])])
def test_a_remix_has_to_be_the_remix(title, seconds, against):
    assert doubts(track(1, name="Roses - Imanbek Remix", artists=["SAINt JHN"]), video(title, "SAINt JHN", seconds)) == against


def test_title_without_words():
    song = track(1, name="@!#?@!", artists=["Motion City Soundtrack"])
    other = video("Alcohol Eyes", "Motion City Soundtrack", 200)
    assert best(song, other, video("@!#?@!", "Motion City Soundtrack", 200)) == "@!#?@!"
    assert (best(song, other), certain(song, other)) == (None, None)


@pytest.mark.parametrize("found, against", [
    (video("Sara", "Bob Dylan"), []),
    (video("Sara", "Bob Dylan", 300), ["length"]),
    (video("Sara", "Trapt", 200), ["artist"]),
    ({"title": "Sara", "artists": []}, []),
    (video("Sarah Jane (Live)", "Bob Dylan", 41), ["length", "title", "version"]),
])
def test_doubts(found, against):
    assert doubts(track(1, **SARA), found) == against


@pytest.mark.parametrize("title, artist, seconds, fits", [
    ("Sara", "Bob Dylan", 203, True), ("Sara (Radio Edit)", "Bob Dylan", 200, True), ("Sara", "Robert Zimmerman", 200, True),
    ("Lily", "Bob Dylan", 200, True), ("We Belong Together", "Mariah Carey", 200, False), ("Sara", "Bob Dylan", 210, False),
    ("Sara", "Bob Dylan", None, False)])
def test_first_result_for_an_isrc(title, artist, seconds, fits):
    assert load("candidates").is_recording(track(1, **SARA), video(title, artist, seconds)) is fits
