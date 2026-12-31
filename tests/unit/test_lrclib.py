"""Asking LRCLIB for lyrics: which answers are used, and what happens when it refuses."""
from types import SimpleNamespace

import pytest
import requests

from spotyt import Lyrics
from tests.conftest import Response
from tests.support.data import track
from tests.support.modules import load

lrclib = load("lrclib")
TIMED = "[00:01.00] la\n[00:05.50] li"
GET, SEARCH = lrclib.ADDRESS + "get", lrclib.ADDRESS + "search"


class Site:
    def __init__(self):
        self.now, self.asked, self.waits, self.answers = 1000.0, [], [], {}

    def get(self, session, url, params, headers, timeout):
        self.asked.append((url, params))
        assert headers == {"User-Agent": "Mozilla/5.0 (compatible; music-tagger)"}
        answer = self.answers.get(url, Response(status=404))
        answer = answer.pop(0) if isinstance(answer, list) else answer
        if isinstance(answer, Exception):
            raise answer
        return answer

    def sleep(self, seconds):
        self.waits.append(round(seconds, 3))
        self.now += seconds


@pytest.fixture
def site(monkeypatch):
    fake = Site()
    monkeypatch.setattr(requests.Session, "get", lambda session, url, **options: fake.get(session, url, **options))
    monkeypatch.setattr(lrclib, "time", SimpleNamespace(sleep=fake.sleep, monotonic=lambda: fake.now))
    return fake


def found(**answer):
    return Response(payload={"trackName": "Song 1", "artistName": "Artist 1", "duration": 200, **answer})


def test_get(site):
    site.answers[GET] = found(syncedLyrics=TIMED, plainLyrics="la\r\nli\x07")
    assert lrclib.LyricsFinder().find(track(1)) == lrclib.Found(TIMED, "la\nli")
    assert site.asked == [(GET, {"track_name": "Song 1", "artist_name": "Artist 1", "album_name": "Album 1", "duration": 200})] and site.waits == []


def test_plain_is_made_from_timed(site):
    site.answers[GET] = found(syncedLyrics=TIMED)
    assert lrclib.LyricsFinder().find(track(1)).plain == "la\nli"


@pytest.mark.parametrize("text", ["no times at all", "[00:01.00] only one", "[00:01.00] la\n[09:00.00] after the end", None, 5, "[00:01.00]<html>[00:02.00]",
                                  TIMED + "x" * 50_000])
def test_unusable_timed_lyrics(site, text):
    site.answers[GET] = found(syncedLyrics=text, plainLyrics="la")
    assert lrclib.LyricsFinder().find(track(1)) == lrclib.Found("", "la")


def test_instrumental(site):
    site.answers[GET] = found(instrumental=True, syncedLyrics=None, plainLyrics=None)
    assert lrclib.LyricsFinder().find(track(1)) == lrclib.Found(instrumental=True)


def test_search(site):
    """If it doesn't know the song with this album"""
    song = {"trackName": "Song 1", "artistName": "artist 1", "duration": 201.4}
    site.answers[SEARCH] = Response(payload=[
        {**song, "duration": 220, "plainLyrics": "too long"}, {**song, "trackName": "Other", "plainLyrics": "wrong"},
        {**song, "trackName": "Song 1 and some more words", "plainLyrics": "wrong"}, {**song, "artistName": "Someone", "plainLyrics": "wrong"},
        {**song, "duration": None, "plainLyrics": "unknown"}, {**song, "plainLyrics": "plain"}, {**song, "syncedLyrics": TIMED}])
    finder = lrclib.LyricsFinder(Lyrics(pause=2))
    assert finder.find(track(1, name="Song 1 - 2011 Remaster")).timed == TIMED
    assert site.asked[1] == (SEARCH, {"track_name": "Song 1", "artist_name": "Artist 1"}) and site.waits == [2]
    assert lrclib.LyricsFinder().find(track(1, album=None)).timed == TIMED, "needs no album"


def test_nothing(site):
    assert lrclib.LyricsFinder().find(track(1)) == lrclib.Found()
    assert lrclib.LyricsFinder().find(track(1, name=None)) == lrclib.Found() and len(site.asked) == 2


def test_refused(site):
    """It waits longer each time, and asks more slowly from then on"""
    site.answers[GET] = [Response(status=429), Response(status=429, headers={"Retry-After": "7"}), found(plainLyrics="la"), found(plainLyrics="li")]
    finder = lrclib.LyricsFinder(Lyrics(pause=2))
    assert finder.find(track(1)).plain == "la" and site.waits == [30, 7]
    assert finder.find(track(1)).plain == "li" and site.waits == [30, 7, 4.5]


def test_giving_up(site):
    site.answers[GET] = requests.ConnectionError("offline")
    finder = lrclib.LyricsFinder(Lyrics(tries=2))
    for _ in range(lrclib.GIVE_UP + 2):
        with pytest.raises(lrclib.NoAnswer):
            finder.find(track(1))
    assert finder.gave_up and len(site.asked) == 2 * lrclib.GIVE_UP


def test_a_server_error_is_no_answer(site):
    site.answers[GET] = [Response(status=503), found(plainLyrics="la")]
    assert lrclib.LyricsFinder().find(track(1)).plain == "la"


def test_downloads_never_wait_long(site):
    site.answers[GET] = [Response(status=429), found(plainLyrics="la")]
    finder = lrclib.LyricsFinder(patient=False)
    for _ in range(9):
        with pytest.raises(lrclib.NoAnswer):
            finder.find(track(1))
    assert site.waits == [] and len(site.asked) == 1 and not finder.gave_up
    site.now += 31
    assert finder.find(track(1)).plain == "la"
