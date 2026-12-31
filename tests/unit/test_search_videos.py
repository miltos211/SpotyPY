"""Normal videos, if none of the official songs is certainly the right one."""
import pytest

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
LONGER, WRONG = song("longer", seconds=300), song("wrong", "Song 1 (Live)", 300)


@pytest.mark.parametrize("songs, videos, video, searches", [
    ([song("song")], [song("video")], "song", ["songs"]),
    (UNRELATED + [song("sixth")], [song("video")], "sixth", ["songs"]),
    (UNRELATED, [song("live", "Song 1 (Live)"), song("video")], "video", ["songs", "videos"]),
    (UNRELATED, [LONGER], None, ["songs", "videos"]),
    ([LONGER], [song("video")], "video", ["songs", "videos"]),
    ([LONGER], [], "longer", ["songs", "videos"]),
    ([WRONG], [], None, ["songs", "videos"]),
], ids=["good-song", "later-song", "video", "nothing-certain", "doubtful-song", "one-doubt", "two-doubts"])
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
    ([song("a")], [], None, {"found_by": "song", "duration_seconds": 200, "doubts": []}),
    ([LONGER], [], None, {"found_by": "song", "duration_seconds": 300, "doubts": ["length"]}),
    (UNRELATED, [song("a", seconds=203)], None, {"found_by": "video", "duration_seconds": 203, "doubts": []}),
    (by_isrc("QZ1", [song("a", "Song 1 (Edit)")], [LONGER]), [], "QZ1", {"found_by": "isrc", "duration_seconds": 200, "doubts": []}),
    ([song("a", seconds=None)], [], None, {"found_by": "song", "duration_seconds": None, "doubts": []}),
], ids=["song", "doubtful", "video", "isrc", "unknown-length"])
def test_match_is_saved(songs, videos, isrc, details):
    assert matching.match_track(FakeMusic(songs, videos=videos), track(1, isrc=isrc), 1, 1)["youtube"]["match"] == details
