"""Searching only the songs without a video again."""
import copy

import pytest

from tests.integration.test_pipeline import music, pipe, spotify  # noqa: F401 (fixtures)
from tests.integration.test_search_again import refuse, videos  # noqa: F401 (fixture)
from tests.support.data import entry
from tests.support.modules import load

errors, store = load("errors"), load("store")
pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]


@pytest.fixture
def earlier(pipe):  # noqa: F811
    """Song 1 is downloaded, 2 and 9 have no video"""
    done = entry(1)
    done["download_state"].update(status="completed", attempt_count=1)
    path = pipe.folder / "out" / "jazz-enriched.json"
    path.parent.mkdir(parents=True)
    store.save_tracks([done, entry(2, video_id=None), entry(9, video_id=None)], str(path))
    return pipe.load("jazz")


def test_only_songs_without_a_video(pipe, earlier, music):  # noqa: F811
    before = copy.deepcopy(earlier.songs)
    assert pipe.search_missing(earlier) == [earlier.songs[1]]
    assert videos(earlier) == ["video000001", "id-2", None]
    assert earlier.songs[0] == before[0]
    assert [song["download_state"] for song in earlier.songs] == [song["download_state"] for song in before]
    assert pipe.load("jazz").songs == earlier.songs
    assert music.searches == 5, "one for song 2, four for song 9: songs, anything, ISRC, videos"


def test_nothing_missing(pipe, music):  # noqa: F811
    result = pipe.search(pipe.export("jazz"))
    before, music.searches = result.enriched_file.read_bytes(), 0
    assert (pipe.search_missing(result), music.searches) == ([], 0)
    assert result.enriched_file.read_bytes() == before


def test_offline(pipe, earlier, monkeypatch):  # noqa: F811
    def offline():
        raise errors.YouTubeError("Can't reach YouTube Music")

    monkeypatch.setattr(load("music"), "connect_youtube_music", offline)
    before = earlier.enriched_file.read_bytes()
    with pytest.raises(errors.YouTubeError):
        pipe.search_missing(earlier)
    assert earlier.enriched_file.read_bytes() == before


def test_refused_searches_are_tried_by_the_next_download(pipe, earlier, refuse):  # noqa: F811
    refuse("Song 2")
    assert pipe.search_missing(earlier) == []
    assert pipe.load("jazz").songs[1]["search_failed"] is True


def test_not_searched_yet(pipe):  # noqa: F811
    with pytest.raises(errors.SpotytError, match="run the search first"):
        pipe.search_missing(pipe.export("jazz"))
