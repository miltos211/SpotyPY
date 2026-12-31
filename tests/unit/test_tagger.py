"""Writing Spotify metadata into MP3s."""
import pytest
from mutagen.id3 import ID3, TMOO, USLT

from tests.support.data import JPEG, entry, make_mp3
from tests.support.modules import load

tagger = load("tagger")
songfiles = load("songfiles")


@pytest.fixture
def song(tmp_path):
    return make_mp3(tmp_path / "Song (feat. X) [HD].mp3")


def tags_of(path):
    return {key.split("://")[0]: getattr(frame, "url", None) or "|".join(map(str, frame.text)) for key, frame in ID3(path).items()}


def test_all_fields(song):
    data = entry(7, artists=["The Mains", "Guest"], disc_number=2, genres=["rock", "pop"], name="Song 7 (Live) - 2011 Remaster",
                 album_artists=["The Mains"], album_type="album", disc_tracks=10, disc_total=2, added_at="2020-01-02T03:04:05Z")
    assert tagger.tag_from_enriched(data, str(song)) == {"status": 200}
    assert tags_of(song) == {
        "TIT2": "Song 7 (Live)", "TIT3": "2011 Remaster", "TXXX:VERSION": "Live", "TPE1": "The Mains; Guest", "TXXX:ARTISTS": "The Mains|Guest",
        "TSOP": "Mains, The; Guest", "TPE2": "The Mains", "TSO2": "Mains, The", "TALB": "Album 7", "TXXX:MusicBrainz Album Type": "album",
        "TDRC": "2001", "TRCK": "7/10", "TPOS": "2/2", "TCON": "rock", "TLEN": "200000", "TSRC": data["spotify"]["isrc"],
        "TXXX:ITUNESADVISORY": "0", "WOAR:https": data["spotify"]["spotify_url"],
    }


def test_as_earlier_versions(song):
    """With every option turned off, or as it was"""
    data = entry(7, artists=["The Mains", "Guest"], name="Song 7 - 2011 Remaster", genres=["rock"], album_artists=["Various Artists"], disc_tracks=10)
    changes = {option.field: option.before if option.read else False for option in load("options").options_of("tags") if option.before}
    settings = load("settings").Tags(**{**changes, "sort_names": None})
    tagger.tag_from_enriched(data, str(song), settings)
    assert tags_of(song) == {
        "TIT2": "Song 7 - 2011 Remaster", "TPE1": "The Mains", "TPE2": "The Mains, Guest", "TALB": "Album 7", "TDRC": "2001", "TRCK": "7",
        "TPOS": "1", "TCON": "rock", "TLEN": "200000", "TSRC": data["spotify"]["isrc"], "TXXX:ITUNESADVISORY": "0",
        "WOAR:https": data["spotify"]["spotify_url"],
    }


def test_every_player_can_read_them(song):
    """ID3v2.3 has no TDRC. The sort names aren't part of it either, but programs expect them there"""
    tagger.tag_from_enriched(entry(1, artists=["The A", "B"]), str(song))
    load("artwork").embed_cover_art(str(song), JPEG)
    songfiles.note_replacement(str(song), "a", "b")
    tags = ID3(song, translate=False)
    assert tags.version == (2, 3, 0) and tags["TYER"].text == ["2001"] and "TDRC" not in tags
    assert tags["TSOP"].text == ["A, The; B"] and tags["TXXX:ARTISTS"].text == ["The A", "B"]


def test_saving_keeps_unknown_tags(song):
    tags = ID3()
    tags.add(TMOO(encoding=3, text="calm"))
    tags.add(USLT(encoding=3, text="la la"))
    songfiles.save_tags(tags, str(song))
    load("artwork").embed_cover_art(str(song), JPEG)
    assert ID3(song)["TMOO"].text == ["calm"] and ID3(song).getall("USLT")[0].text == "la la"


def test_tagged_song_is_recognised_by_resume(song):
    data = entry(1)
    tagger.tag_from_enriched(data, str(song))
    assert songfiles.check_song_file(str(song), data["spotify"]) == "no cover"
    assert ID3(song).getall("WOAR")[0].url == data["spotify"]["spotify_url"]


def test_audio_is_kept(song):
    audio = song.read_bytes()
    tagger.tag_from_enriched(entry(1), str(song))
    assert song.read_bytes().endswith(audio)


def test_old_tags_are_replaced(song):
    tagger.tag_from_enriched(entry(1, genres=["rock"]), str(song))
    tagger.tag_from_enriched(entry(2), str(song))
    assert tags_of(song)["TIT2"] == "Song 2" and "TCON" not in tags_of(song)


@pytest.mark.parametrize("explicit, expected", [(True, ["1"]), (False, ["0"]), (None, [])])
def test_explicit_flag(song, explicit, expected):
    tagger.tag_from_enriched(entry(1, explicit=explicit), str(song))
    assert [str(frame) for frame in ID3(song).getall("TXXX:ITUNESADVISORY")] == expected


@pytest.mark.parametrize("changes, field, expected", [
    ({"release_date": "1999"}, "TDRC", "1999"),
    ({"release_date": "0000"}, "TDRC", None),
    ({"release_date": "soon"}, "TDRC", None),
    ({"release_date": None}, "TDRC", None),
    ({"track_number": 0}, "TRCK", None),
    ({"track_number": 1000}, "TRCK", None),
    ({"track_number": "x"}, "TRCK", None),
    ({"disc_number": 100}, "TPOS", None),
    ({"disc_number": "x"}, "TPOS", None),
    ({"duration_ms": "x"}, "TLEN", None),
    ({"duration_ms": -5}, "TLEN", None),
    ({"isrc": "SHORT"}, "TSRC", None),
    ({"album": None}, "TALB", "Unknown Album"),
    ({"artists": []}, "TPE1", "Unknown Artist"),
    ({"artists": ["", "Real"]}, "TPE1", "Real"),
    ({"genres": "jazz"}, "TCON", "jazz"),
    ({"name": "Tab\there\x00"}, "TIT2", "Tabhere"),
    ({"name": "x" * 300}, "TIT2", "x" * 200),
])
def test_odd_values(song, changes, field, expected):
    assert tagger.tag_from_enriched(entry(1, **changes), str(song))["status"] == 200
    assert tags_of(song).get(field) == expected


def test_title_falls_back_to_youtube(song):
    data = entry(1, name=None)
    data["youtube"]["snippet"]["title"] = "Real Title (Official Video) [HD]"
    tagger.tag_from_enriched(data, str(song))
    assert tags_of(song)["TIT2"] == "Real Title"


def test_title_falls_back_to_filename(song):
    data = entry(1, name="")
    data["youtube"]["snippet"]["title"] = ""
    tagger.tag_from_enriched(data, str(song))
    assert tags_of(song)["TIT2"] == "Song"


def test_no_title_and_no_match(song):
    assert tagger.tag_from_enriched(entry(1, video_id=None, name=None), str(song))["status"] == 200


@pytest.mark.parametrize("content, error", [(None, "does not exist"), (b"", "empty"), (b"junk" * 500, "Failed to load")])
def test_bad_files(tmp_path, content, error):
    path = tmp_path / "bad.mp3"
    if content is not None:
        path.write_bytes(content)
    result = tagger.tag_from_enriched(entry(1), str(path))
    assert result["status"] == 400 and error in result["error"]


def test_nothing_to_go_by(song):
    odd = song.with_name("[x].mp3")
    song.rename(odd)
    tagger.tag_from_enriched(entry(1, video_id=None, name=None, artists=None), str(odd))
    assert (tags_of(odd)["TIT2"], tags_of(odd)["TPE1"]) == ("Unknown Title", "Unknown Artist")


def test_save_failure_is_reported(song, monkeypatch):
    monkeypatch.setattr(songfiles.ID3, "save", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    assert "disk full" in tagger.tag_from_enriched(entry(1), str(song))["error"]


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
