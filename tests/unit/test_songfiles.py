"""Filenames and the "is this song already here?" check that resume relies on."""
import os
import unicodedata

import pytest
from hypothesis import given, strategies as st
from mutagen.id3 import APIC, ID3, TIT2, TSRC, WOAR

from tests.support.data import JPEG, entry, make_mp3, track
from tests.support.modules import load

songfiles, filenames = load("songfiles"), load("filenames")


@pytest.mark.parametrize("raw, expected", [
    ("Plain", "Plain"),
    ('a<b>c:d"e/f\\g|h?i*j', "abcdefghij"),
    ("  spaced  ", "spaced"),
    ("", "Unknown"), (None, "Unknown"), ("???", "Unknown"),
    ("x" * 150, "x" * 100),
    ("Ελληνικά 日本語", "Ελληνικά 日本語"),
])
def test_sanitize(raw, expected):
    assert filenames.sanitize_filename(raw) == expected


def names(*tracks):
    return filenames.assign_filenames([{"spotify": t} for t in tracks])


def test_unique_titles_stay_plain():
    assert names(track(1), track(2)) == ["Song 1", "Song 2"]


def test_same_title_gets_artist_then_number():
    assert names(
        track(1, name="Hello", artists=["Adele"]),
        track(2, name="Hello", artists=["Lionel"]),
        track(3, name="Hello", artists=["Lionel"]),
    ) == ["Hello", "Hello - Lionel", "Hello - Lionel (2)"]


def test_titles_differing_only_in_case_do_not_clash():
    assert names(track(1, name="Hello"), track(2, name="HELLO")) == ["Hello", "HELLO - Artist 2"]


def test_same_recording_shares_a_file():
    assert names(track(1), track(1, id="other id", album="Best Of")) == ["Song 1", "Song 1"]


def test_id_identifies_a_recording_without_isrc():
    assert names(track(1, isrc=None), track(1, isrc=None)) == ["Song 1", "Song 1"]
    assert names(track(1, isrc=None, name="A"), track(2, isrc=None, name="A")) == ["A", "A - Artist 2"]


def test_entries_with_missing_data():
    assert filenames.assign_filenames([{}, {"spotify": None}, {"spotify": {}}]) == [
        "Unknown", "Unknown - Unknown", "Unknown - Unknown (2)"]


def test_unicode_forms_do_not_clash():
    composed, decomposed = names(track(1, name="Caf\u00e9"), track(2, name="Cafe\u0301"))
    assert unicodedata.normalize("NFC", composed) != unicodedata.normalize("NFC", decomposed)


def test_filename_fits_in_255_bytes():
    same = [track(n, name="日" * 100, artists=["本" * 50]) for n in range(1, 4)]
    result = names(*same)
    assert len(set(result)) == 3 and all(len(f"{name}.mp3".encode()) <= 220 for name in result)


titles = st.text(max_size=130)
songs = st.lists(st.tuples(titles, titles, st.integers(1, 8)), max_size=25)


@given(songs)
def test_property_filenames(rows):
    """Any titles: names are safe, and two songs share a file only if they are one recording"""
    entries = [entry(n, name=title, artists=[artist]) for title, artist, n in rows]
    result = filenames.assign_filenames(entries)

    assert result == filenames.assign_filenames(entries), "must be stable, or resume can't find files"
    owner = {}
    for name, (_, _, recording) in zip(result, rows):
        assert name and name == name.strip() and len(name) <= 110
        assert not set(name) & set('<>:"/\\|?*') and len(name.encode()) <= 220
        assert owner.setdefault(unicodedata.normalize("NFC", name.casefold()), recording) == recording


@pytest.fixture
def song(tmp_path):
    return make_mp3(tmp_path / "song.mp3")


def tag(path, *frames):
    tags = ID3()
    for frame in frames:
        tags.add(frame)
    tags.save(path)


TITLE = TIT2(encoding=3, text="Song 1")
URL = WOAR(url=track(1)["spotify_url"])
ISRC = TSRC(encoding=3, text=track(1)["isrc"])
COVER = APIC(encoding=3, mime="image/jpeg", type=3, desc="", data=JPEG)


@pytest.mark.parametrize("frames, expected", [
    ([TITLE, URL, COVER], "complete"),
    ([TITLE, ISRC, COVER], "complete"),
    ([TITLE, URL], "no cover"),
    ([TITLE, COVER], "other"),
    ([TITLE, WOAR(url="https://open.spotify.com/track/else"), COVER], "other"),
    ([COVER, URL], "untagged"),
], ids=["url", "isrc", "no-cover", "no-identity", "another-song", "no-title"])
def test_check_by_tags(song, frames, expected):
    tag(song, *frames)
    assert songfiles.check_song_file(str(song), track(1)) == expected


def test_check_without_tags(song):
    assert songfiles.check_song_file(str(song), track(1)) == "untagged"


@pytest.mark.parametrize("content, expected", [(None, "missing"), (b"", "missing"), (b"x" * 1023, "damaged"), (b"not audio " * 500, "damaged")],
                         ids=["absent", "empty", "tiny", "junk"])
def test_check_unusable_files(tmp_path, content, expected):
    path = tmp_path / "bad.mp3"
    if content is not None:
        path.write_bytes(content)
    assert songfiles.check_song_file(str(path), track(1)) == expected


def test_cut_off_file_is_not_a_song(tmp_path):
    """Valid MP3 data, but under 1 KB"""
    assert songfiles.check_song_file(str(make_mp3(tmp_path / "a.mp3", frames=2)), track(1)) == "damaged"


def test_missing_ids_never_match(song):
    tag(song, TITLE, COVER)
    assert songfiles.check_song_file(str(song), {"spotify_url": None, "isrc": None}) == "other"


def test_a_file_is_only_read_again_if_it_changed(tmp_path, monkeypatch):
    path = make_mp3(tmp_path / "x.mp3")
    reads, original = [], songfiles.MP3
    monkeypatch.setattr(songfiles, "MP3", lambda *args, **options: reads.append(1) or original(*args, **options))
    assert [songfiles.check_song_file(str(path), track(1)) for _ in range(3)] == [songfiles.UNTAGGED] * 3
    assert len(reads) == 1
    before = path.stat()
    tags = ID3()
    tags.add(TIT2(encoding=3, text="Song"))
    tags.add(TSRC(encoding=3, text=track(1)["isrc"]))
    tags.save(path)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert songfiles.check_song_file(str(path), track(1)) == songfiles.NO_COVER


def test_very_old_tags(tmp_path):
    """ID3v2.2 has other names for them"""
    path, isrc = make_mp3(tmp_path / "x.mp3"), track(1)["isrc"].encode()
    frames = b"".join(name + len(data).to_bytes(3) + data for name, data in (
        (b"TT2", b"\0Song"), (b"TRC", b"\0" + isrc), (b"PIC", b"\0JPG\x03\0" + JPEG)))
    size = bytes(len(frames) >> shift & 127 for shift in (21, 14, 7, 0))
    path.write_bytes(b"ID3\x02\0\0" + size + frames + path.read_bytes())
    assert songfiles.check_song_file(str(path), track(1)) == songfiles.COMPLETE
