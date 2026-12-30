"""What can be changed about searching and downloading. The defaults are careful, so that YouTube doesn't block us."""
import math
import re
from dataclasses import dataclass

def _check_number(name, value, least=0, most=math.inf):
    is_number = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if not is_number or not least <= value <= most:
        limits = f"{least} or more" if most == math.inf else f"between {least} and {most}"
        raise ValueError(f"{name} must be a number, {limits}")

@dataclass(frozen=True)
class Search:
    """
    length_difference: seconds. A video with another title or artist name has to be this close to the song's length
    candidates: how many of the videos found are compared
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
    """
    quality: int | str = 0
    speed_limit: float | None = 1
    sleep: tuple = (5, 15)
    timeout: float = 300
    lyrics_fallback: bool = True
    lyrics_timeout: float = 30

    def __post_init__(self):
        if not _is_quality(self.quality):
            raise ValueError('quality must be a whole number from 0 (best) to 10, or a bitrate from "32K" to "320K"')
        if self.speed_limit is not None:
            _check_number("speed_limit", self.speed_limit, 0.01, 1000)
        if not isinstance(self.sleep, (tuple, list)) or len(self.sleep) != 2:
            raise ValueError("sleep must be two numbers: the shortest and the longest wait")
        _check_number("The shortest sleep", self.sleep[0])
        _check_number("The longest sleep", self.sleep[1], self.sleep[0])
        _check_number("timeout", self.timeout)
        if self.timeout <= self.sleep[1]:
            raise ValueError("timeout must be longer than the longest sleep, which is a part of it")
        _check_number("lyrics_timeout", self.lyrics_timeout, 1)

def _is_quality(quality):
    if isinstance(quality, str):
        return bool(re.fullmatch(r"[1-9]\d{1,2}K", quality)) and 32 <= int(quality[:-1]) <= 320
    return type(quality) is int and 0 <= quality <= 10
