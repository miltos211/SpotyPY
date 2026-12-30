"""Writing Spotify metadata into MP3s."""
import pytest
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3

from tests.support.data import entry, make_mp3
from tests.support.modules import load

tagger = load("tagger")
songfiles = load("songfiles")


@pytest.fixture
def song(tmp_path):
    return make_mp3(tmp_path / "Song (feat. X) [HD].mp3")


def tags_of(path):
    return {key: value[0] for key, value in EasyID3(path).items()}


def test_all_fields(song):
    data = entry(7, artists=["Main", "Guest"], disc_number=2, genres=["rock", "pop"])
    assert tagger.tag_from_enriched(data, str(song)) == {"status": 200}
    assert tags_of(song) == {
        "title": "Song 7", "artist": "Main", "albumartist": "Main, Guest", "album": "Album 7",
        "date": "2001", "tracknumber": "7", "discnumber": "2", "genre": "rock", "length": "200",
        "isrc": data["spotify"]["isrc"], "website": data["spotify"]["spotify_url"],
    }


def test_tagged_song_is_recognised_by_resume(song):
    data = entry(1)
    tagger.tag_from_enriched(data, str(song))
    assert songfiles.check_song_file(str(song), data["spotify"]) == "untagged"  # only artwork is missing
    assert ID3(song).getall("WOAR")[0].url == data["spotify"]["spotify_url"]


def test_audio_is_kept(song):
    audio = song.read_bytes()
    tagger.tag_from_enriched(entry(1), str(song))
    assert song.read_bytes().endswith(audio)


def test_old_tags_are_replaced(song):
    tagger.tag_from_enriched(entry(1, genres=["rock"]), str(song))
    tagger.tag_from_enriched(entry(2), str(song))
    assert tags_of(song)["title"] == "Song 2" and "genre" not in tags_of(song)


@pytest.mark.known_bug("the explicit flag is never written: EasyID3 has no such field and the error is swallowed")
def test_explicit_flag(song):
    tagger.tag_from_enriched(entry(1, explicit=True), str(song))
    assert any("explicit" in key.lower() for key in ID3(song))


@pytest.mark.parametrize("changes, field, expected", [
    ({"release_date": "1999"}, "date", "1999"),
    ({"release_date": "0000"}, "date", None),
    ({"release_date": "soon"}, "date", None),
    ({"release_date": None}, "date", None),
    ({"track_number": 0}, "tracknumber", None),
    ({"track_number": 1000}, "tracknumber", None),
    ({"track_number": "x"}, "tracknumber", None),
    ({"disc_number": 100}, "discnumber", None),
    ({"disc_number": "x"}, "discnumber", None),
    ({"duration_ms": "x"}, "length", None),
    ({"duration_ms": -5}, "length", None),
    ({"isrc": "SHORT"}, "isrc", None),
    ({"album": None}, "album", "Unknown Album"),
    ({"artists": []}, "artist", "Unknown Artist"),
    ({"artists": ["", "Real"]}, "artist", "Real"),
    ({"genres": "jazz"}, "genre", "jazz"),
    ({"name": "Tab\there\x00"}, "title", "Tabhere"),
    ({"name": "x" * 300}, "title", "x" * 200),
])
def test_odd_values(song, changes, field, expected):
    assert tagger.tag_from_enriched(entry(1, **changes), str(song))["status"] == 200
    assert tags_of(song).get(field) == expected


def test_title_falls_back_to_youtube(song):
    data = entry(1, name=None)
    data["youtube"]["snippet"]["title"] = "Real Title (Official Video) [HD]"
    tagger.tag_from_enriched(data, str(song))
    assert tags_of(song)["title"] == "Real Title"


def test_title_falls_back_to_filename(song):
    data = entry(1, name="")
    data["youtube"]["snippet"]["title"] = ""
    tagger.tag_from_enriched(data, str(song))
    assert tags_of(song)["title"] == "Song"


@pytest.mark.known_bug("a song without a title and without a YouTube match crashes the fallback")
def test_no_title_and_no_match(song):
    assert tagger.tag_from_enriched(entry(1, video_id=None, name=None), str(song))["status"] == 200


@pytest.mark.parametrize("content, error", [(None, "does not exist"), (b"", "empty"), (b"junk" * 500, "Failed to load")])
def test_bad_files(tmp_path, content, error):
    path = tmp_path / "bad.mp3"
    if content is not None:
        path.write_bytes(content)
    result = tagger.tag_from_enriched(entry(1), str(path))
    assert result["status"] == 400 and error in result["error"]


def test_tag_mp3_defaults(song):
    assert tagger.tag_mp3(str(song), {"artists": "Solo"})["status"] == 200
    assert (tags_of(song)["title"], tags_of(song)["artist"]) == ("Song", "Solo")
    odd = song.with_name("[x].mp3")
    song.rename(odd)
    tagger.tag_mp3(str(odd), {})
    assert (tags_of(odd)["title"], tags_of(odd)["artist"]) == ("Unknown Title", "Unknown Artist")


def test_save_failure_is_reported(song, monkeypatch):
    monkeypatch.setattr(tagger.EasyID3, "save", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    assert "disk full" in tagger.tag_mp3(str(song), {"title": "x"})["error"]


@pytest.mark.parametrize("raw, limit, expected", [
    (None, None, ""), ("  a  ", None, "a"), (5, None, "5"), ("a\x07b\x9f", None, "ab"), ("abc def", 4, "abc")])
def test_clean_string(raw, limit, expected):
    assert tagger.clean_string(raw, limit) == expected


@pytest.mark.parametrize("raw, expected", [
    ("", ""), ("Song (Official Music Video)", "Song"), ("Song [Lyrics]", "Song"), ("Song (Lyric Video)", "Song"),
    ("Song | Official Music Video", "Song"), ("Song - official music video", "Song"), ("Song (4K) (HD)", "Song"),
    ("Song (Live)", "Song (Live)")])
def test_clean_youtube_title(raw, expected):
    assert tagger.clean_youtube_title(raw) == expected


@pytest.mark.parametrize("name, valid", [("Queen", True), ("U2", False), ("ABC", False), ("", False), (None, False)])
def test_validate_artist_name(name, valid):
    assert tagger.validate_artist_name(name) is valid
