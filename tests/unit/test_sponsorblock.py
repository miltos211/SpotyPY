"""Which parts of a video are cut out. A fake SponsorBlock."""
import hashlib

import pytest

from tests.conftest import Response
from tests.support.data import entry
from tests.support.modules import load

sponsorblock, songs = load("sponsorblock"), load("songs")
Part = sponsorblock.Part


def address(video_id):
    return sponsorblock.ADDRESS + hashlib.sha256(video_id.encode()).hexdigest()[:4]


def marked(video_id, *parts, **more):
    """An answer of SponsorBlock. parts: (start, end)"""
    segments = [{"category": "music_offtopic", "actionType": "skip", "segment": list(part), "videoDuration": 0, "votes": 1, **more} for part in parts]
    return Response(payload=[{"videoID": "another", "segments": [{**segment, "segment": [1, 2]} for segment in segments]},
                             {"videoID": video_id, "segments": segments}])


def test_only_this_video(web):
    web.pages[address("abc")] = marked("abc", (0, 10.5), (200, 210), videoDuration=211)
    assert sponsorblock.find_parts("abc") == [Part(0, 10.5, 211), Part(200, 210, 211)]
    assert not any("abc" in page for page in web.requested)
    web.pages[address("abc")] = marked("other", (0, 10))
    assert sponsorblock.find_parts("abc") == []
    web.pages[address("abc")] = marked("abc", (0, 10), votes=-1)
    assert sponsorblock.find_parts("abc") == [] == sponsorblock.find_parts("unknown")


@pytest.mark.parametrize("answer", [Response(status=500), Response(payload={"error": "x"}), Response(payload=[{"videoID": "abc", "segments": [{}]}])])
def test_no_answer(web, answer):
    web.pages[address("abc")] = answer
    with pytest.raises(sponsorblock.NoAnswer):
        sponsorblock.find_parts("abc")
    assert len(web.requested) == sponsorblock.TRIES


@pytest.mark.parametrize("parts, expected, result", [
    ([], 200, ()),
    ([Part(0.4, 20)], 200, ((0, 20),)),
    ([Part(190, 219.5), Part(0, 5)], 185, ((0, 5), (190, 220))),
    ([Part(0, 5), Part(4, 8), Part(6, 7)], None, ((0, 8),)),
    ([Part(0, 20, 221)], 200, ((0, 20),)), ([Part(0, 20, 260)], 200, ()),  # another version of the video
    ([Part(0, 30)], 200, ()), ([Part(0, 30)], None, ((0, 30),)),  # shorter than the song
    ([Part(0, 220)], None, ()), ([Part(5, 5), Part(9, 7)], 200, ())])
def test_what_is_cut(parts, expected, result):
    assert sponsorblock.usable_parts(parts, 220, expected) == result


def test_normal_videos():
    official, video, found, lyrics = (entry(n) for n in range(1, 5))
    official["youtube"]["snippet"]["thumbnails"] = {"high": {"url": "https://yt3.googleusercontent.com/x"}}
    video["youtube"]["snippet"]["thumbnails"] = {"high": {"url": "https://i.ytimg.com/vi/x"}}
    found["youtube"]["match"] = {"found_by": "video"}
    lyrics["download_state"]["replacement_video_id"] = "lyrics"
    assert [songs.normal_video(song) for song in (official, video, found, lyrics, entry(5, None))] == [None, "video000002", "video000003", "lyrics", None]
