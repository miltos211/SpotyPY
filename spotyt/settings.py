"""What can be changed about searching and downloading. The defaults are careful, so that YouTube doesn't block us."""
import math
import re
from dataclasses import dataclass
from string import Formatter

EXPLICIT = ("same", "prefer", "any")
NAME_FIELDS = ("title", "artist", "artists", "albumartist", "album", "year", "track", "genre")

def _check_number(name, value, least=0, most=math.inf):
    is_number = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if not is_number or not least <= value <= most:
        limits = f"{least} or more" if most == math.inf else f"between {least} and {most}"
        raise ValueError(f"{name} must be a number, {limits}")

def _check_count(name, value, least=0):
    if type(value) is not int or value < least:
        raise ValueError(f"{name} must be a whole number, {least} or more")

def _check_word(name, value, words):
    if value not in words:
        raise ValueError(f"{name} must be one of: {', '.join(words)}")

def _check_range(name, value):
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        raise ValueError(f"{name} must be two numbers: the shortest and the longest wait")
    _check_number(f"The shortest {name}", value[0])
    _check_number(f"The longest {name}", value[1], value[0])

@dataclass(frozen=True)
class Export:
    """options.py says what each one does. The values are checked here"""
    tries: int = 2
    details: bool = True
    pause: float = 0.2

    def __post_init__(self):
        _check_count("tries", self.tries, 1)
        _check_number("pause", self.pause)

@dataclass(frozen=True)
class Search:
    """options.py says what each one does. The values are checked here"""
    length_difference: float = 5
    max_length_difference: float | None = 30
    explicit: str = "same"
    candidates: int = 5  # YouTube sorts them, so later ones are rarely better
    warn_after_empty: int = 10
    pause: float = 0.1

    def __post_init__(self):
        _check_number("length_difference", self.length_difference)
        _check_number("pause", self.pause)
        if self.max_length_difference is not None:
            _check_number("max_length_difference", self.max_length_difference)
        _check_word("explicit", self.explicit, EXPLICIT)
        _check_count("candidates", self.candidates, 1)
        _check_count("warn_after_empty", self.warn_after_empty)

@dataclass(frozen=True)
class Download:
    """options.py says what each one does. The values are checked here"""
    quality: int | str = 0
    speed_limit: float | None = 1
    sleep: tuple = (5, 15)
    timeout: float = 300
    lyrics_fallback: bool = True
    lyrics_timeout: float = 30
    duplicates: str = "skip"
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
        _check_word("duplicates", self.duplicates, ("keep", "skip"))
        if self.pace is not None:
            _check_range("pace", self.pace)
        _check_count("free_songs", self.free_songs)
        if not isinstance(self.pauses, (tuple, list)):
            raise ValueError("pauses must be a list of seconds")
        for pause in self.pauses:
            _check_number("pauses", pause)
        if self.retry_every is not None:
            _check_number("retry_every", self.retry_every, 60)

@dataclass(frozen=True)
class Tags:
    """options.py says what each one does. The values are checked here"""
    artists: str = "all"
    artist_separator: str = "; "  # a comma is part of some names, such as Tyler, The Creator
    separate_artists: bool = True
    album_artist: str = "album"
    clean_titles: bool = True
    version_labels: bool = True
    sort_names: tuple | None = ("the", "a", "an")
    earliest_year: bool = True
    original_album: bool = True
    totals: bool = True
    compilation: bool = True
    genres: int = 1
    release_type: bool = True
    date_added: bool = False

    def __post_init__(self):
        _check_word("artists", self.artists, ("all", "first"))
        _check_word("album_artist", self.album_artist, ("album", "song"))
        if not isinstance(self.artist_separator, str) or not self.artist_separator.strip():
            raise ValueError("artist_separator must be a text, such as ; or /")
        if self.sort_names is not None and (not isinstance(self.sort_names, (tuple, list)) or not all(isinstance(word, str) for word in self.sort_names)):
            raise ValueError("sort_names must be a list of words, or None")
        _check_count("genres", self.genres)

@dataclass(frozen=True)
class Lyrics:
    """options.py says what each one does. The values are checked here"""
    lyrics: str = "best"
    place: str = "mp3"
    length_difference: float | None = 5
    pause: float = 2  # 0.3 was refused after a few songs
    tries: int = 3
    timeout: float = 20

    def __post_init__(self):
        _check_word("lyrics", self.lyrics, ("best", "timed", "plain", "off"))
        _check_word("place", self.place, ("mp3", "file", "both"))
        if self.length_difference is not None:
            _check_number("length_difference", self.length_difference)
        _check_number("pause", self.pause)
        _check_count("tries", self.tries, 1)
        _check_number("timeout", self.timeout, 1)

@dataclass(frozen=True)
class Sound:
    """options.py says what each one does. The values are checked here"""
    volume: str = "tags"
    loudness: float = -14
    max_peak: float = -1  # MP3s get a bit higher than what they were made from
    trim_silence: bool = False
    silence_over: float = 3
    silence_kept: float = 1
    silence_level: float = -60
    sponsorblock: bool = False
    keep_unedited: bool = True

    def __post_init__(self):
        _check_word("volume", self.volume, ("tags", "file", "off"))
        _check_number("loudness", self.loudness, -40, 0)
        _check_number("max_peak", self.max_peak, -20, 0)
        _check_number("silence_over", self.silence_over)
        _check_number("silence_kept", self.silence_kept, 0, self.silence_over)
        _check_number("silence_level", self.silence_level, -100, -20)

    @property
    def edits(self):
        """If the sound itself is changed, not only the tags"""
        return self.edits_all or self.sponsorblock

    @property
    def edits_all(self):
        """Not only songs from normal videos"""
        return self.volume == "file" or self.trim_silence

def fields_of(pattern):
    """["track", "title"] for "{track} {title}". Raises ValueError"""
    parts = list(Formatter().parse(pattern))
    if any(name is not None and (name not in NAME_FIELDS or form or kind) for _, name, form, kind in parts):
        raise ValueError(f"names can use {', '.join(f'{{{name}}}' for name in NAME_FIELDS)}")
    return [name for _, name, _, _ in parts if name]

@dataclass(frozen=True)
class Files:
    """options.py says what each one does. The values are checked here"""
    names: str = "{title}"

    def __post_init__(self):
        if not isinstance(self.names, str) or "title" not in fields_of(self.names.split("/")[-1]):
            raise ValueError("names must have {title} in the name of the file, such as {artist}/{title}")
        if re.search(r'[<>:"\\|?*\x00-\x1f]', self.names) or any(not part.strip(". ") for part in self.names.split("/")):
            raise ValueError('names must be folders and a file without <>:"\\|?*, such as {artist}/{title}')

def _is_quality(quality):
    if isinstance(quality, str):
        return bool(re.fullmatch(r"[1-9]\d{1,2}K", quality)) and 32 <= int(quality[:-1]) <= 320
    return type(quality) is int and 0 <= quality <= 10
