"""Every option: what it does and how it is written. The command and its help are made from this."""
from collections.abc import Callable
from dataclasses import dataclass

# Where Pipeline keeps the settings of each group, and what they are called in Python
GROUPS = {"export": "export_settings", "search": "search_settings", "download": "download_settings", "tags": "tag_settings", "covers": "covers",
          "lyrics": "lyrics_settings", "sound": "sound_settings", "files": "file_settings"}
CLASSES = {"export": "Export", "search": "Search", "download": "Download", "tags": "Tags", "covers": "CoverFinder",
           "lyrics": "Lyrics", "sound": "Sound", "files": "Files"}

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

    def from_text(self, text):
        """The value of what is written in the command, "on" and "off" for those without one. Raises ValueError"""
        return self.read(text) if self.read else text == "on"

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
    Option("duplicates", "download", "duplicates", "If the playlist has a song from several albums, such as the original and a best-of: skip downloads "
           "only one, the original if it can, keep downloads all. Exactly the same recording is always downloaded once. Never deletes any",
           "skip|keep", str, lasting=True, before="keep"),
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
    Option("original-album", "tags", "original_album", "If the playlist has a song from several albums, but only one MP3 of it: write the original "
           "album with its year and cover, not a best-of", lasting=True, before="off"),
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
    Option("cover-jpg", "covers", "jpg", "Turn covers that simple players can't show into normal JPGs: other formats, colors for printing (CMYK), "
           "grayscale and progressive ones", lasting=True, before="off"),
    Option("cover-max-width", "covers", "max_width", "Make wider covers smaller, or none", "PIXELS", _or_none(_number), lasting=True),
    Option("cover-max-kb", "covers", "max_kb", "Compress covers that are bigger than this, or none. Some players don't show big ones", "KB",
           _or_none(_number), lasting=True),
    Option("cover-quality", "covers", "quality", "Of covers that are converted, from 1 (best) to 31. Too big ones get less if they need to",
           "NUMBER", _number, lasting=True),
    Option("cover-retries", "covers", "retries", "How often a cover is tried if the connection fails", "NUMBER", _number),
    Option("cover-timeout", "covers", "timeout", "Wait for an answer about a cover", "SECONDS", _number),

    Option("lyrics", "lyrics", "lyrics", "From lrclib.net. best takes timed ones, which players can show line by line, or plain ones if there are "
           "none. timed and plain take only those. off adds none", "best|timed|plain|off", str, lasting=True, before="off"),
    Option("lyrics-place", "lyrics", "place", "Write them into the mp3, into a file next to it (.lrc if they are timed, otherwise .txt), or both",
           "mp3|file|both", str, lasting=True),
    Option("lyrics-length-difference", "lyrics", "length_difference", "If the MP3 is longer or shorter than the song by more than this, the times "
           "would be wrong, so it gets no timed lyrics. none doesn't care", "SECONDS", _or_none(_number), lasting=True),
    Option("lyrics-pause", "lyrics", "pause", "Wait between two questions to lrclib.net. It refuses who asks too fast. Then the pauses get longer",
           "SECONDS", _number),
    Option("lyrics-tries", "lyrics", "tries", "How often it is asked for a song if it doesn't answer", "NUMBER", _number),
    Option("lyrics-answer-timeout", "lyrics", "timeout", "Wait for an answer from lrclib.net", "SECONDS", _number),

    Option("volume", "sound", "volume", "So that all songs are equally loud. tags only writes how loud a song is, for players that can use it "
           "(ReplayGain, Sound Check). file changes the volume in the MP3, which works everywhere. The quiet and loud parts of a song keep their "
           "difference. off does nothing", "tags|file|off", str, lasting=True, before="off"),
    Option("loudness", "sound", "loudness", "How loud songs should be. Lower is quieter. Spotify uses -14 as well", "LUFS", _number, lasting=True),
    Option("max-peak", "sound", "max_peak", "Songs are made louder only until their loudest moment reaches this, so that nothing is distorted",
           "DB", _number, lasting=True),
    Option("trim-silence", "sound", "trim_silence", "Remove long silence at the end of songs. Changes the MP3", lasting=True),
    Option("silence-over", "sound", "silence_over", "How long it has to be for that", "SECONDS", _number, lasting=True),
    Option("silence-kept", "sound", "silence_kept", "How much of it stays", "SECONDS", _number, lasting=True),
    Option("silence-level", "sound", "silence_level", "What is quieter than this counts as silence", "DB", _number, lasting=True),
    Option("sponsorblock", "sound", "sponsorblock", "Remove parts without music, such as talking at the start. Only from normal videos and lyrics "
           "videos, never from official songs. The users of SponsorBlock (sponsor.ajay.app) mark them, so not every video has them. Changes the MP3",
           lasting=True),
    Option("keep-unedited", "sound", "keep_unedited", "If the sound of a song is changed, also keep the MP3 without the changes, in the folder "
           "unedited/. Without it, this can't be taken back"),

    Option("file-names", "files", "names", "What the MP3s are called, in quotes. A / makes folders. Possible: {title}, {artist} (the first one), {artists}, "
           "{albumartist}, {album}, {year}, {track} and {genre}. For one folder per album: {albumartist}/{album} ({year})/{track} {title}",
           "PATTERN", str, lasting=True),
)

def options_of(*groups, lasting=False):
    """Those of the groups. lasting: only the ones that change how the songs turn out"""
    return [option for option in OPTIONS if option.group in groups and (option.lasting or not lasting)]
