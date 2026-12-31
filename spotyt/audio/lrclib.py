"""Asks lrclib.net for the lyrics of a song. It is free and needs no login, but refuses who asks too fast."""
import re
import time
from dataclasses import dataclass

from spotyt.audio.versions import split_title
from spotyt.log import get_logger
from spotyt.recognize import artist_share, title_share
from spotyt.settings import Lyrics

logger = get_logger("lrclib")

ADDRESS = "https://lrclib.net/api/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; music-tagger)"}
SAME_LENGTH = 3  # seconds between the song and one that the search finds
MAX_LETTERS = 50_000
REFUSED_WAIT = 30  # seconds after the first refusal, longer each time
MAX_WAIT = 300
MAX_PAUSE = 15
GIVE_UP = 5  # songs in a row without any answer

TIME = re.compile(r"\[(\d+):(\d\d(?:[.:]\d+)?)\]")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
NOT_TEXT = re.compile(r"<\s*(html|body|script|div)\b", re.IGNORECASE)

class NoAnswer(Exception):
    """It isn't known if there are lyrics"""

@dataclass(frozen=True)
class Found:
    """What LRCLIB has for a song. Texts are empty if there are none"""
    timed: str = ""
    plain: str = ""
    instrumental: bool = False

def is_timed(text):
    return len(TIME.findall(text)) > 1

def without_times(text):
    return "\n".join(TIME.sub("", line).strip() for line in text.split("\n")).strip()

def _clean(text):
    text = CONTROL.sub("", (text or "").replace("\r\n", "\n").replace("\r", "\n")).strip() if isinstance(text, str) else ""
    return "" if len(text) > MAX_LETTERS or NOT_TEXT.search(text) else text

def _fits(timed, seconds):
    """If the last line comes before the end of the song"""
    minutes, rest = TIME.findall(timed)[-1]
    return not seconds or int(minutes) * 60 + float(rest.replace(":", ".")) <= seconds + SAME_LENGTH

def _to_found(answer, seconds):
    timed, plain = _clean(answer.get("syncedLyrics")), _clean(answer.get("plainLyrics"))
    if not is_timed(timed) or not _fits(timed, seconds):
        timed = ""
    return Found(timed, plain or without_times(timed), bool(answer.get("instrumental")))

class LyricsFinder:
    """
    Not for several threads at once, because there has to be a pause between two requests anyway.
    settings: a Lyrics. patient: waits if LRCLIB refuses, and gives up if it doesn't answer for several songs in a row.
    Otherwise it never waits long and never gives up: songs have no answer for a while, and then it asks again
    """
    def __init__(self, settings=Lyrics(), patient=True):
        self.settings, self.patient = settings, patient
        self._pause, self._next, self._refusals, self._unanswered = settings.pause, 0, 0, 0
        self._session = None

    @property
    def gave_up(self):
        return self._unanswered >= GIVE_UP

    def find(self, track):
        """track: Spotify's data. Returns a Found. Raises NoAnswer"""
        if self.gave_up:
            raise NoAnswer("LRCLIB didn't answer for several songs in a row")
        try:
            found = self._find(track)
        except NoAnswer:
            if self.patient:
                self._unanswered += 1
            else:
                self._next = max(self._next, time.monotonic() + REFUSED_WAIT)
            raise
        self._unanswered = 0
        return found

    def _find(self, track):
        name, artist, seconds = track.get("name"), next(iter(track.get("artists") or []), None), (track.get("duration_ms") or 0) / 1000
        if not name or not artist:
            return Found()
        if track.get("album") and seconds:
            query = {"track_name": name, "artist_name": artist, "album_name": track["album"], "duration": round(seconds)}
            answer = self._ask("get", query)
            if isinstance(answer, dict):
                return _to_found(answer, seconds)
        return self._search(split_title(name)[0], artist, seconds)

    def _search(self, title, artist, seconds):
        songs = self._ask("search", {"track_name": title, "artist_name": artist})
        fitting = [_to_found(song, seconds) for song in songs or [] if self._is_same(song, title, artist, seconds)]
        return max(fitting, key=lambda found: (bool(found.timed), bool(found.plain)), default=Found())

    def _is_same(self, song, title, artist, seconds):
        length = song.get("duration")
        return bool(seconds and length and abs(length - seconds) <= SAME_LENGTH and title_share(title, song.get("trackName") or "") >= 0.8
                    and title_share(song.get("trackName") or "", title) >= 0.8 and artist_share([artist], song.get("artistName") or "") >= 0.5)

    def _ask(self, what, query):
        """Returns the answer, or None if it doesn't know the song. Raises NoAnswer"""
        for _ in range(self.settings.tries):
            self._wait()
            try:
                response = self._get(ADDRESS + what, query)
                if response.status_code in (400, 404):
                    return None
                if response.status_code == 429:
                    self._slow_down(response.headers.get("Retry-After"))
                    continue
                response.raise_for_status()
                self._refusals = 0
                return response.json()
            except Exception as e:
                logger.debug(f"No answer from LRCLIB: {type(e).__name__}: {e}")
        raise NoAnswer("LRCLIB doesn't answer")

    def _get(self, address, query):
        import requests  # loaded late, see Pipeline
        self._session = self._session or requests.Session()
        try:
            return self._session.get(address, params=query, headers=HEADERS, timeout=self.settings.timeout)
        finally:
            self._next = time.monotonic() + self._pause

    def _wait(self):
        wait = self._next - time.monotonic()
        if wait > MAX_PAUSE and not self.patient:
            raise NoAnswer("LRCLIB wants us to wait")
        if wait > 0:
            time.sleep(wait)

    def _slow_down(self, wanted):
        """After a refusal. wanted: how many seconds LRCLIB asks for, if it says so"""
        wait = int(wanted) if (wanted or "").isdecimal() else REFUSED_WAIT * 2 ** self._refusals
        wait = min(max(wait, self._pause), MAX_WAIT)
        self._refusals += 1
        self._pause = min(max(self._pause, 1) * 1.5, MAX_PAUSE)
        self._next = time.monotonic() + wait
        logger.warning(f"LRCLIB says we ask too fast. The next request is in {wait:.0f} seconds, then one every {self._pause:.0f}")
