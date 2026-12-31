"""What can be changed about searching and downloading. The defaults are careful, so that YouTube doesn't block us."""
import math
import re
from dataclasses import dataclass

def _check_number(name, value, least=0, most=math.inf):
    is_number = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if not is_number or not least <= value <= most:
        limits = f"{least} or more" if most == math.inf else f"between {least} and {most}"
        raise ValueError(f"{name} must be a number, {limits}")

def _check_range(name, value):
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        raise ValueError(f"{name} must be two numbers: the shortest and the longest wait")
    _check_number(f"The shortest {name}", value[0])
    _check_number(f"The longest {name}", value[1], value[0])

@dataclass(frozen=True)
class Search:
    """
    length_difference: seconds. A video with another title or artist name has to be this close to the song's length
    candidates: how many of the songs found are compared. Later ones, and normal videos, have to fit in every way
    pause: seconds between two searches, also with several threads
    """
    length_difference: float = 5
    candidates: int = 5  # YouTube sorts them, so later ones are rarely better
    pause: float = 0.1

    def __post_init__(self):
        _check_number("length_difference", self.length_difference)
        _check_number("pause", self.pause)
        if type(self.candidates) is not int or self.candidates < 1:
            raise ValueError("candidates must be a whole number, 1 or more")

@dataclass(frozen=True)
class Download:
    """
    quality: of the MP3s, from 0 (best) to 10 (smallest files), or a bitrate such as "192K"
    speed_limit: MB per second for each song, or None for no limit
    sleep: (shortest, longest) wait before each download, in seconds
    timeout: seconds for one download, with its wait
    lyrics_fallback: if the video doesn't work, look for a lyrics video of the song
    lyrics_timeout: seconds for each search for a lyrics video. There are up to four per song
    pace: (shortest, longest) time between the starts of two songs, in seconds, for all threads together. None for no limit
    free_songs: how many songs start faster than that, a few seconds apart. Ends early if YouTube blocks us
    pauses: seconds everything waits after a block. If it happens again soon, the next one is used. After the last one the run stops
    retry_every: seconds. Instead of stopping, wait this long after the last pause and try one song, until YouTube lets us in again.
        None to stop
    """
    quality: int | str = 0
    speed_limit: float | None = 1
    sleep: tuple = (5, 15)
    timeout: float = 300
    lyrics_fallback: bool = True
    lyrics_timeout: float = 30
    pace: tuple | None = (10, 20)  # a song takes 4 requests, and YouTube allows about 1000 an hour
    free_songs: int = 50
    pauses: tuple = (120, 300, 900)
    retry_every: float | None = None

    def __post_init__(self):
        if not _is_quality(self.quality):
            raise ValueError('quality must be a whole number from 0 (best) to 10, or a bitrate from "32K" to "320K"')
        if self.speed_limit is not None:
            _check_number("speed_limit", self.speed_limit, 0.01, 1000)
        _check_range("sleep", self.sleep)
        _check_number("timeout", self.timeout)
        if self.timeout <= self.sleep[1]:
            raise ValueError("timeout must be longer than the longest sleep, which is a part of it")
        _check_number("lyrics_timeout", self.lyrics_timeout, 1)
        if self.pace is not None:
            _check_range("pace", self.pace)
        if type(self.free_songs) is not int or self.free_songs < 0:
            raise ValueError("free_songs must be a whole number, 0 or more")
        if not isinstance(self.pauses, (tuple, list)):
            raise ValueError("pauses must be a list of seconds")
        for pause in self.pauses:
            _check_number("pauses", pause)
        if self.retry_every is not None:
            _check_number("retry_every", self.retry_every, 60)

def _is_quality(quality):
    if isinstance(quality, str):
        return bool(re.fullmatch(r"[1-9]\d{1,2}K", quality)) and 32 <= int(quality[:-1]) <= 320
    return type(quality) is int and 0 <= quality <= 10
