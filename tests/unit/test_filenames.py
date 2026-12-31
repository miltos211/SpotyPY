"""Names from a pattern. The usual names are tested in test_songfiles.py."""
import pytest

from spotyt import Files
from tests.support.data import entry
from tests.support.modules import load

filenames, originals = load("filenames"), load("originals")
JELLYFIN = "{albumartist}/{album} ({year})/{track} {title}"


def name(pattern, **changes):
    return filenames.assign_filenames([entry(3, **changes)], patterns=(pattern,))[0]


@pytest.mark.parametrize("pattern, changes, expected", [
    (JELLYFIN, {}, "Artist 3/Album 3 (2001)/03 Song 3"),
    (JELLYFIN, {"album_artists": ["A", "B"], "disc_total": 2}, "A, B/Album 3 (2001)/1-03 Song 3"),
    (JELLYFIN, {"disc_number": 2, "track_number": 11}, "Artist 3/Album 3 (2001)/2-11 Song 3"),
    (JELLYFIN, {"release_date": None, "track_number": None, "album": None}, "Artist 3/Unknown/Song 3"),
    ("{artists} - {title}", {"artists": ["A/C", "D?"]}, "AC, D - Song 3"),
    ("{artist}/{title}", {"artists": ["...", "B"]}, "Unknown/Song 3"),
    ("{artist}/{title}", {"artists": ["..Dots..."]}, "Dots/Song 3"),
    ("{genre}/{title} - {year}", {"genres": ["", "ska"], "release_date": "x"}, "ska/Song 3"),
    ("{genre}/{title}", {}, "Unknown/Song 3"),
    ("Music/{title}", {"name": "{album}"}, "Music/{album}")])
def test_pattern(pattern, changes, expected):
    assert name(pattern, **changes) == expected


def test_same_names():
    def names(pattern):
        songs = [entry(n, name="Home", artists=["A" if n < 3 else "B"], album="X", track_number=1) for n in range(1, 4)]
        return filenames.assign_filenames(songs, patterns=(pattern,))
    assert names("{title}") == ["Home", "Home - A", "Home - B"]
    assert names("{artist}/{title}") == ["A/Home", "A/Home - A", "B/Home"]
    assert names("{artist} - {title}") == ["A - Home", "A - Home (2)", "B - Home"]


@pytest.mark.parametrize("names", ["", "{artist}", "{title}/{artist}", "/{title}", "a//{title}", "../{title}", "{title", "{title!r}", "{title:9}", "{name}",
                                   "a:b/{title}", "a\\{title}", "{0}{title}", None, 5])
def test_wrong_pattern(names):
    with pytest.raises(ValueError):
        Files(names=names)


def test_folder_of_the_album_in_the_tags():
    """The best-of version is the only one with a video, and gets the original album"""
    more = {"name": "Home", "artists": ["A"], "track_number": 1}
    songs = [entry(1, album="Best Of A", release_date="2010", **more), entry(2, None, album="Home", release_date="1990", **more)]
    pattern = ("{album} {year}/{title}",)
    result = originals.names_by_album(songs, None, pattern, True, lambda song: bool(song["youtube"]))
    assert result[0] == "Home 1990/Home"
    assert originals.names_by_album(songs, None, pattern, False)[0] == "Best Of A 2010/Home"


def test_moved_library(tmp_path):
    song = entry(1, state={"file_path": "/Volumes/Old/songs/jazz/A/B/x.mp3"})
    assert filenames._saved_names(song, str(tmp_path)) == ["Old/songs/jazz/A/B/x"[4:], "jazz/A/B/x", "A/B/x", "B/x", "x"]
    song["download_state"]["file_path"] = str(tmp_path / "A/x.mp3")
    assert filenames._saved_names(song, str(tmp_path)) == ["A/x"]
