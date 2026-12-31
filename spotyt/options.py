"""Every option of Export, Search, Download, Tags and CoverFinder: what it does and how it is written. The command and its help are made from this."""
from collections.abc import Callable
from dataclasses import dataclass

# Where Pipeline keeps the settings of each group, and what they are called in Python
GROUPS = {"export": "export_settings", "search": "search_settings", "download": "download_settings", "tags": "tag_settings", "covers": "covers"}
CLASSES = {"export": "Export", "search": "Search", "download": "Download", "tags": "Tags", "covers": "CoverFinder"}

@dataclass(frozen=True)
class Option:
    """
    name: in the command, without the dashes. field: in Python
    values: what can be written, for the help. Empty for on and off
    read: makes the value from a text. Raises ValueError. None for on and off
    lasting: changes how the songs turn out, so a playlist should always use the same. See remembered.py
    before: what versions without this option did, if that isn't the default. As it is written in the command
    """
    name: str
    group: str
    field: str
    text: str
    values: str = ""
    read: Callable | None = None
    lasting: bool = False
    before: str | None = None

    @property
    def flag(self):
        return f"--{self.name}"

    @property
    def python(self):
        return f"{CLASSES[self.group]}({self.field}=...)"

# Reading and showing values

def _number(text):
    return int(text) if text.strip().isdecimal() else float(text)

def _or_none(read):
    return lambda text: None if text.lower() == "none" else read(text)

def _range(text):
    shortest, longest = text.split("-")
    return _number(shortest), _number(longest)

def _list_of(read):
    return lambda text: tuple(read(part.strip()) for part in text.split(",") if part.strip())

def _number_or_word(text):
    """Words as they are, such as "original" or "192K" """
    return int(text) if text.isdecimal() else text

def as_text(option, value):
    """The value as it is written in the command"""
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, (tuple, list)):
        return ("-" if option.read in RANGES else ",").join(as_text(option, part) for part in value)
    return str(int(value) if isinstance(value, float) and value.is_integer() else value)

_range_or_none = _or_none(_range)
RANGES = (_range, _range_or_none)

OPTIONS = (
    Option("export-tries", "export", "tries", "How often Spotify's list is read if it says there are more songs than it sent. 1 only warns",
           "NUMBER", _number),
    Option("details", "export", "details", "Also save genres and how many songs each disc has. Takes about one more request for every 10 songs"),
    Option("details-pause", "export", "pause", "Wait between two of these requests", "SECONDS", _number),

    Option("length-difference", "search", "length_difference", "How much longer or shorter a video with another title or artist name can be than the song",
           "SECONDS", _number, lasting=True),
    Option("max-length-difference", "search", "max_length_difference",
           "Never use a video that is longer or shorter than the song by more than this, even if its name fits. none allows any length",
           "SECONDS", _or_none(_number), lasting=True),
    Option("explicit", "search", "explicit", "If there is a clean and an explicit version. same takes the one Spotify has, prefer the explicit "
           "one if there is one, any doesn't care", "same|prefer|any", str, lasting=True),
    Option("candidates", "search", "candidates", "How many of the songs found are compared. Later ones, and normal videos, have to fit in every way",
           "NUMBER", _number, lasting=True),
    Option("warn-after-empty", "search", "warn_after_empty",
           "Warn if this many searches in a row find no official song at all. Then YouTube Music probably changed something. 0 never warns",
           "NUMBER", _number),
    Option("search-pause", "search", "pause", "Wait between two searches, also with several threads", "SECONDS", _number),

    Option("quality", "download", "quality", 'Of the MP3s, from 0 (best) to 10 (smallest files), or a bitrate such as 192K',
           "QUALITY", _number_or_word, lasting=True),
    Option("lyrics-fallback", "download", "lyrics_fallback", "If the video doesn't work, look for a lyrics video of the song", lasting=True),
    Option("lyrics-timeout", "download", "lyrics_timeout", "For each search for a lyrics video. There are up to four per song", "SECONDS", _number),
    Option("speed-limit", "download", "speed_limit", "MB per second for each song, or none", "MB", _or_none(_number)),
    Option("sleep", "download", "sleep", "Random wait before each download", "SHORTEST-LONGEST", _range),
    Option("timeout", "download", "timeout", "For one download, with its wait", "SECONDS", _number),
    Option("pace", "download", "pace", "Random time between the starts of two songs, for all threads together, or none", "SHORTEST-LONGEST",
           _range_or_none),
    Option("free-songs", "download", "free_songs", "How many songs start faster than that. Ends early if YouTube blocks us", "NUMBER", _number),
    Option("pauses", "download", "pauses", "How long everything waits when YouTube blocks us, longer each time. After the last one the run stops",
           "SECONDS,SECONDS,...", _list_of(_number)),
    Option("retry-every", "download", "retry_every", "Instead of stopping then, try one song this often until it works, or none. "
           "--keep-trying is the same as 3600", "SECONDS", _or_none(_number)),

    Option("artists", "tags", "artists", "Who is written as the artist: all including guests, or only the first",
           "all|first", str, lasting=True, before="first"),
    Option("artist-separator", "tags", "artist_separator", "Between several artists. Commas are part of some names, such as Tyler, The Creator",
           "TEXT", str, lasting=True),
    Option("separate-artists", "tags", "separate_artists", "Also write each artist on their own (ARTISTS), so that programs such as Jellyfin "
           "can find the song under each of them", lasting=True, before="off"),
    Option("album-artist", "tags", "album_artist", "album writes the artist of the album, so its songs stay together. song writes everyone on the song",
           "album|song", str, lasting=True, before="song"),
    Option("clean-titles", "tags", "clean_titles", 'Move "2011 Remaster", "Radio Edit" and the like from the title to the subtitle. '
           "Remixes, live and acoustic versions keep their title", lasting=True, before="off"),
    Option("version-labels", "tags", "version_labels", "Also write Remix, Live, Acoustic, Instrumental or Demo on its own (VERSION), if the title says so",
           lasting=True, before="off"),
    Option("sort-names", "tags", "sort_names", 'Sort artists without these words at the start, so The Killers are under K. none turns it off',
           "WORD,WORD,...", _or_none(_list_of(str)), lasting=True, before="none"),
    Option("earliest-year", "tags", "earliest_year", "If the playlist has the same recording from several albums, use the earliest year for all of them",
           lasting=True, before="off"),
    Option("totals", "tags", "totals", "Write how many songs and discs there are as well, such as 7/10", lasting=True, before="off"),
    Option("compilation", "tags", "compilation", "Mark albums by various artists as compilations", lasting=True, before="off"),
    Option("genres", "tags", "genres", "How many genres are written. 0 writes none", "NUMBER", _number, lasting=True),
    Option("release-type", "tags", "release_type", "Write if it is from an album, a single or a compilation", lasting=True, before="off"),
    Option("date-added", "tags", "date_added", "Write the date you added the song on Spotify (SPOTYT_ADDED)", lasting=True, before="off"),

    Option("cover-sizes", "covers", "sizes", "Widths in pixels, tried in this order. Spotify has original, 640, 300 and 64",
           "SIZE,SIZE,...", _list_of(_number_or_word), lasting=True),
    Option("cover-sources", "covers", "sources", "Tried in this order. spotify has the album cover, youtube the picture of the video",
           "SOURCE,SOURCE,...", _list_of(str), lasting=True),
    Option("youtube-cover-sizes", "covers", "youtube_sizes", "Like cover-sizes, for pictures from YouTube. Usually the same without the original",
           "SIZE,SIZE,...", _list_of(_number_or_word), lasting=True),
    Option("cover-retries", "covers", "retries", "How often a cover is tried if the connection fails", "NUMBER", _number),
    Option("cover-timeout", "covers", "timeout", "Wait for an answer about a cover", "SECONDS", _number),
)

def options_of(*groups, lasting=False):
    """Those of the groups. lasting: only the ones that change how the songs turn out"""
    return [option for option in OPTIONS if option.group in groups and (option.lasting or not lasting)]
