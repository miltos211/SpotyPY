"""Which tags a song gets, for each option."""
import pytest

from tests.support.data import entry, track
from tests.support.modules import load

tags, versions, Tags = load("tags"), load("versions"), load("settings").Tags


def text_of(tag, settings=None, years=None, **changes):
    """None if the song doesn't get this tag"""
    data = track(3, **changes)
    frame = tags.song_frames(data, data["name"], Tags(**settings or {}), years).get(tag)
    return frame and "|".join(map(str, frame.text))


@pytest.mark.parametrize("title, main, extras", [
    ("Song - 2011 Remaster", "Song", "2011 Remaster"), ("Song - Remastered 2009", "Song", "Remastered 2009"), ("Song (Remastered)", "Song", "Remastered"),
    ("Song [2015 Digital Remaster]", "Song", "2015 Digital Remaster"), ("Song - Radio Edit", "Song", "Radio Edit"),
    ("Song (Radio Edit) - 2011 Remaster", "Song", "Radio Edit; 2011 Remaster"), ("Song - Mono Version / Remastered 2002", "Song", "Mono Version / Remastered 2002"),
    ("Song (feat. X) - Single Version", "Song (feat. X)", "Single Version"), ("Song - Live - 2011 Remaster", "Song - Live", "2011 Remaster"),
    ("Song - Original Mix", "Song", "Original Mix"), ("Song - New Voyager Radio Edit", "Song - New Voyager Radio Edit", ""), ("Song - X Remix", "Song - X Remix", ""),
    ("Song - Acoustic", "Song - Acoustic", ""), ("Song (Live)", "Song (Live)", ""), ("MONO XASIS", "MONO XASIS", ""), ("Remastered", "Remastered", ""),
    ("(Remastered)", "(Remastered)", ""), ("Remaster of Puppets", "Remaster of Puppets", ""), ("Edit", "Edit", ""), ("Mono-Edit", "Mono-Edit", ""), ("", "", "")])
def test_clean_titles(title, main, extras):
    assert versions.split_title(title) == (main, extras)
    assert text_of("TIT2", {"clean_titles": False}, name=title) == (title or None)
    if title:
        assert (text_of("TIT2", name=title), text_of("TIT3", name=title)) == (main, extras or None)


@pytest.mark.parametrize("title, labels", [
    ("Song - Live", ["Live"]), ("Song (Live at Wembley)", ["Live"]), ("Song - Acoustic; Live", ["Live", "Acoustic"]), ("Song - Acoustic Live", ["Live", "Acoustic"]),
    ("Song - XFM Live Version", ["Live"]), ("Song (Dying To Live)", []), ("Live Forever", []), ("Song (Live Forever)", []), ("Song - X Remix", ["Remix"]),
    ("Song (X Remix) - Radio Edit", ["Remix"]), ("Song - Demo", ["Demo"]), ("Remix", []), ("Song - Instrumental", ["Instrumental"])])
def test_version_labels(title, labels):
    assert versions.version_labels(title) == labels
    assert text_of("TXXX:VERSION", name=title) == ("; ".join(labels) or None)
    assert text_of("TXXX:VERSION", {"version_labels": False}, name=title) is None


GUESTS = {"artists": ["Tyler, The Creator", "The Guests"], "album_artists": ["The Hosts"]}


@pytest.mark.parametrize("name, settings, expected", [
    ("TPE1", {}, "Tyler, The Creator; The Guests"), ("TPE1", {"artists": "first"}, "Tyler, The Creator"), ("TPE1", {"artist_separator": " / "}, "Tyler, The Creator / The Guests"),
    ("TXXX:ARTISTS", {}, "Tyler, The Creator|The Guests"), ("TXXX:ARTISTS", {"separate_artists": False}, None),
    ("TPE2", {}, "The Hosts"), ("TPE2", {"album_artist": "song"}, "Tyler, The Creator, The Guests"),
    ("TSOP", {}, "Tyler, The Creator; Guests, The"), ("TSO2", {}, "Hosts, The"), ("TSOP", {"sort_names": None}, None), ("TSO2", {"sort_names": ("los",)}, "The Hosts")])
def test_artists(name, settings, expected):
    assert text_of(name, settings, **GUESTS) == expected


def test_unknown_album_artist():
    """In files of earlier versions, until spotyt details was used"""
    assert text_of("TPE2", artists=["A", "B"]) == "A"


@pytest.mark.parametrize("name, sorted_name", [
    ("The Killers", "Killers, The"), ("A Tribe Called Quest", "Tribe Called Quest, A"), ("The", "The"), ("Theory", "Theory"), ("THE XX", "XX, THE"), ("Οι Άλλοι", "Οι Άλλοι")])
def test_sort_names(name, sorted_name):
    assert tags.sort_name(name, ("the", "a")) == sorted_name


@pytest.mark.parametrize("name, settings, changes, expected", [
    ("TRCK", {}, {"disc_tracks": 10}, "3/10"), ("TRCK", {"totals": False}, {"disc_tracks": 10}, "3"), ("TRCK", {}, {"disc_tracks": 2}, "3"), ("TRCK", {}, {"disc_tracks": None}, "3"),
    ("TPOS", {}, {"disc_total": 2}, "1/2"), ("TCMP", {}, {"album_artists": ["Various Artists"]}, "1"), ("TCMP", {}, {"album_artists": ["Queen"], "album_type": "compilation"}, None),
    ("TCMP", {"compilation": False}, {"album_artists": ["Various Artists"]}, None), ("TCON", {}, {"genres": ["rock", "folk"]}, "rock"),
    ("TCON", {"genres": 5}, {"genres": ["rock", "folk"]}, "rock; folk"), ("TCON", {"genres": 0}, {"genres": ["rock"]}, None), ("TCON", {}, {"genres": []}, None),
    ("TXXX:MusicBrainz Album Type", {}, {"album_type": "single"}, "single"), ("TXXX:MusicBrainz Album Type", {"release_type": False}, {"album_type": "single"}, None),
    ("TXXX:SPOTYT_ADDED", {}, {"added_at": "2020-01-02T03:04:05Z"}, None), ("TXXX:SPOTYT_ADDED", {"date_added": True}, {"added_at": "2020-01-02T03:04:05Z"}, "2020-01-02"),
    ("TXXX:SPOTYT_ADDED", {"date_added": True}, {}, None)])
def test_other_options(name, settings, changes, expected):
    assert text_of(name, settings, **changes) == expected


def test_every_tag_is_known_as_ours():
    full = track(1, name="Song (Live) - 2011 Remaster", album_artists=["Various Artists"], album_type="album", genres=["rock"], added_at="2020-01-02", disc_total=1)
    written = {*tags.song_frames(full, full["name"], Tags(date_added=True)), *tags.song_frames({**full, "spotify_url": None}, "x")}
    assert {name.split(":http")[0] for name in written} == set(tags.OUR_TAGS)


def test_earliest_year():
    songs = [entry(1, name="Old - 1999 Remaster", artists=["X"], release_date="2015-01-01"), entry(2, name="Old", artists=["X", "Y"], release_date="1970"),
             entry(3, name="Old - Live", artists=["X"], release_date="1960"), entry(4, name="Old", artists=["X"], release_date="1950", duration_ms=300_000),
             entry(5, name="Old", artists=["Other"], release_date="1940"), entry(6, name="Old", artists=["X"], release_date="0000"), entry(7, name="Old", artists=["X"], duration_ms=None)]
    years = versions.earliest_years(songs)
    assert [text_of_song(song, years) for song in songs] == ["1970", "1970", "1960", "1950", "1940", None, "2001"]
    assert text_of_song(songs[0], years, earliest_year=False) == "2015"


def text_of_song(song, years, **settings):
    frame = tags.song_frames(song["spotify"], "x", Tags(**settings), years).get("TDRC")
    return frame and str(frame.text[0])


@pytest.mark.parametrize("wrong", [{"artists": "some"}, {"album_artist": ""}, {"artist_separator": " "}, {"artist_separator": 5}, {"sort_names": "the"}, {"genres": -1}, {"genres": 1.5}])
def test_unusable_settings(wrong):
    with pytest.raises(ValueError):
        Tags(**wrong)
