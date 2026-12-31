"""Normal videos, if none of the official songs is certainly the right one."""
import pytest

from spotyt import Search
from tests.support.data import track
from tests.support.modules import load
from tests.unit.test_search import FakeMusic, hit, no_waiting  # noqa: F401 (fixture)

matching, errors = load("matching"), load("errors")
ARTIST = [{"name": "Artist 1"}]


def song(video_id, title="Song 1", seconds=200):
    return hit(video_id, title, artists=ARTIST, duration_seconds=seconds)


def found(yt, isrc=None):
    video = matching.match_track(yt, track(1, isrc=isrc), 1, 1)["youtube"]
    return video and video["id"]["videoId"], [kind for _, kind in yt.queries]


UNRELATED = [hit(f"no{n}", "Unrelated", artists=[]) for n in range(5)]
LONGER, WRONG = song("longer", seconds=225), song("wrong", "Song 1 (Live)", 225)
TOO_LONG = song("loop", seconds=3600)


@pytest.mark.parametrize("songs, videos, video, searches", [
    ([song("song")], [song("video")], "song", ["songs"]),
    (UNRELATED + [song("sixth")], [song("video")], "sixth", ["songs"]),
    (UNRELATED, [song("live", "Song 1 (Live)"), song("video")], "video", ["songs", "videos"]),
    (UNRELATED, [LONGER], None, ["songs", "videos"]),
    ([LONGER], [song("video")], "video", ["songs", "videos"]),
    ([LONGER], [], "longer", ["songs", "videos"]),
    ([WRONG], [], None, ["songs", "videos"]),
    ([TOO_LONG], [song("video")], "video", ["songs", "videos"]),
    ([TOO_LONG], [TOO_LONG], None, ["songs", "videos"]),
    ([TOO_LONG, LONGER], [], "longer", ["songs", "videos"]),
], ids=["good-song", "later-song", "video", "nothing-certain", "doubtful-song", "one-doubt", "two-doubts", "loop", "only-loops", "loop-first"])
def test_which_video(songs, videos, video, searches):
    assert found(FakeMusic(songs, videos=videos)) == (video, searches)


def test_failed_video_search_is_tried_again_later():
    class Refusing(FakeMusic):
        def search(self, query, filter=None, limit=None):
            if filter == "videos":
                raise TimeoutError("offline")
            return super().search(query, filter, limit)

    with pytest.raises(errors.YouTubeError, match="offline"):
        matching.match_track(Refusing(UNRELATED), track(1), 1, 1)


def test_warning_counts_every_video(caplog):
    found(FakeMusic(UNRELATED, videos=[LONGER]))
    assert "None of the 6 videos found is this song" in caplog.text


def by_isrc(isrc, exact, songs):
    return lambda query: list(exact if query == isrc else songs)


UNKNOWN_ISRC = [hit("random", "We Belong Together", artists=[{"name": "Mariah Carey"}], duration_seconds=200)]


@pytest.mark.parametrize("exact, songs, video, searches", [
    ([song("exact", "Song 1 (Single Edit)")], [LONGER], "exact", ["songs", "songs"]),
    ([song("exact")], UNRELATED, "exact", ["songs", "songs"]),
    (UNKNOWN_ISRC, [LONGER], "video", ["songs", "songs", "videos"]),
    (UNKNOWN_ISRC + [song("second")], UNRELATED, "video", ["songs", "songs", "videos"]),
    ([], UNRELATED, "video", ["songs", "songs", "videos"]),
    ([song("exact")], [song("song")], "song", ["songs"]),
], ids=["doubtful", "missing", "unknown", "only-the-first", "no-results", "not-needed"])
def test_isrc(exact, songs, video, searches):
    yt = FakeMusic(by_isrc("QZ1234567890", exact, songs), videos=[song("video")])
    assert found(yt, isrc="QZ1234567890") == (video, searches)


@pytest.mark.parametrize("songs, videos, isrc, details", [
    ([song("a")], [], None, {"found_by": "song", "duration_seconds": 200, "explicit": None, "doubts": []}),
    ([LONGER], [], None, {"found_by": "song", "duration_seconds": 225, "explicit": None, "doubts": ["length"]}),
    (UNRELATED, [song("a", seconds=203)], None, {"found_by": "video", "duration_seconds": 203, "explicit": None, "doubts": []}),
    (by_isrc("QZ1", [song("a", "Song 1 (Edit)")], [LONGER]), [], "QZ1", {"found_by": "isrc", "duration_seconds": 200, "explicit": None, "doubts": []}),
    ([song("a", seconds=None)], [], None, {"found_by": "song", "duration_seconds": None, "explicit": None, "doubts": []}),
], ids=["song", "doubtful", "video", "isrc", "unknown-length"])
def test_match_is_saved(songs, videos, isrc, details):
    assert matching.match_track(FakeMusic(songs, videos=videos), track(1, isrc=isrc), 1, 1)["youtube"]["match"] == details


@pytest.mark.parametrize("most, video", [(None, "loop"), (5000, "loop"), (3399, None)])
def test_other_maximum(most, video):
    result = matching.match_track(FakeMusic([TOO_LONG]), track(1, isrc=None), 1, 1, Search(max_length_difference=most))["youtube"]
    assert (result and result["id"]["videoId"]) == video


CLEAN, EXPLICIT = {**song("clean"), "isExplicit": False}, {**song("explicit"), "isExplicit": True}


@pytest.mark.parametrize("wanted, on_spotify, songs, video", [
    ("same", True, [CLEAN, EXPLICIT], "explicit"), ("same", False, [EXPLICIT, CLEAN], "clean"),
    ("prefer", False, [CLEAN, EXPLICIT], "explicit"), ("any", True, [CLEAN, EXPLICIT], "clean"),
    ("same", True, [CLEAN], "clean"), ("prefer", True, [CLEAN], "clean"),
    ("same", True, [CLEAN, {**EXPLICIT, "duration_seconds": 225}], "clean"),
    ("same", True, [song("titled", "Song 1 (Clean)"), song("unknown")], "unknown"),
], ids=["explicit", "clean", "prefer", "any", "only-clean", "prefer-only-clean", "length-first", "in-the-title"])
def test_explicit_version(wanted, on_spotify, songs, video):
    result = matching.match_track(FakeMusic(songs), track(1, isrc=None, explicit=on_spotify), 1, 1, Search(explicit=wanted))
    assert result["youtube"]["id"]["videoId"] == video


@pytest.mark.parametrize("wanted, on_spotify, exact, video, searches", [
    ("same", True, [EXPLICIT], "explicit", 2), ("same", True, [CLEAN], "clean", 2), ("same", True, UNKNOWN_ISRC, "clean", 2),
    ("prefer", True, [EXPLICIT], "explicit", 2), ("prefer", False, [EXPLICIT], "clean", 1), ("any", True, [EXPLICIT], "clean", 1),
    ("same", False, [EXPLICIT], "clean", 1), ("same", True, TimeoutError("offline"), "clean", 2)])
def test_explicit_version_by_isrc(wanted, on_spotify, exact, video, searches):
    """Only searched if the version is the wrong one. If that fails, the song that was found stays"""
    def answer(query):
        if query == "QZ1" and isinstance(exact, Exception):
            raise exact
        return list(exact if query == "QZ1" else [CLEAN])
    yt = FakeMusic(answer)
    result = matching.match_track(yt, track(1, isrc="QZ1", explicit=on_spotify), 1, 1, Search(explicit=wanted))
    assert result["youtube"]["id"]["videoId"] == video and len(yt.queries) == searches
    assert result["youtube"]["match"]["explicit"] is (video == "explicit")


def test_certain_videos_prefer_the_right_version():
    assert load("candidates").certain_video(track(1, explicit=True), [CLEAN, EXPLICIT]) is EXPLICIT


@pytest.mark.parametrize("limit, empty, warnings", [(3, 2, 0), (3, 3, 1), (3, 7, 1), (0, 20, 0)])
def test_many_searches_without_a_song(caplog, monkeypatch, limit, empty, warnings):
    music = load("music")
    monkeypatch.setattr(music, "empty_in_a_row", 0)
    for _ in range(empty):
        music.search_music(FakeMusic(anything=[LONGER]), "Song", warn_after_empty=limit)
    assert caplog.text.count("probably changed") == warnings
    music.search_music(FakeMusic([LONGER]), "Song", warn_after_empty=limit)
    assert music.empty_in_a_row == 0
