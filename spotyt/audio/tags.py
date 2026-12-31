"""What is written into the MP3 of a song. Reads and writes no files."""
import re

from mutagen.id3 import TALB, TCMP, TCON, TDRC, TIT2, TIT3, TLEN, TPE1, TPE2, TPOS, TRCK, TSO2, TSOP, TSRC, TXXX, WOAR

from spotyt.audio.versions import release_year, split_title, version_labels
from spotyt.recognize import own_id, recording_id
from spotyt.settings import Tags

VARIOUS_ARTISTS = "Various Artists"  # how Spotify calls the artist of a compilation

# Names of the TXXX fields. Other programs use the first ones too
EXPLICIT, ARTISTS, ALBUM_TYPE, VERSION = "ITUNESADVISORY", "ARTISTS", "MusicBrainz Album Type", "VERSION"
OWN_ID, ADDED = "SPOTYT_ID", "SPOTYT_ADDED"

# Every tag that song_frames() can write, as mutagen names them. WOAR is followed by the address
OUR_TAGS = ("TIT2", "TIT3", "TPE1", "TPE2", "TSOP", "TSO2", "TALB", "TCMP", "TDRC", "TRCK", "TPOS", "TCON", "TSRC", "TLEN", "WOAR",
            *(f"TXXX:{name}" for name in (EXPLICIT, ARTISTS, ALBUM_TYPE, VERSION, OWN_ID, ADDED)))

def clean_string(text, max_length=None):
    """Without control characters, and not too long"""
    text = re.sub(r"[\x00-\x1f\x7f-\x9f]", "", str(text).strip()) if text else ""
    return text[:max_length].strip() if max_length else text

def _names(values):
    values = [values] if isinstance(values, str) else values or []
    return [name for name in (clean_string(value, 100) for value in values) if name]

def _limited(value, most):
    """None if it isn't a usable number"""
    try:
        return int(value) if 1 <= int(value) <= most else None
    except (ValueError, TypeError):
        return None

def _numbered(number, total, most):
    """ "7", or "7/10" if the total is known"""
    number, total = _limited(number, most), _limited(total, most)
    if not number:
        return ""
    return f"{number}/{total}" if total and total >= number else str(number)

def sort_name(name, articles):
    """ "Killers, The" for "The Killers" """
    first, _, rest = name.partition(" ")
    return f"{rest.strip()}, {first}" if rest.strip() and first.casefold() in {word.casefold() for word in articles} else name

def _title_frames(title, settings):
    title = clean_string(title, 200)
    main, extras = split_title(title) if settings.clean_titles else (title, "")
    labels = version_labels(title) if settings.version_labels else []
    return [TIT2(text=main), TIT3(text=extras), TXXX(desc=VERSION, text="; ".join(labels))]

def _album_artist(track, artists, settings):
    if settings.album_artist == "song":  # what earlier versions did
        return ", ".join(artists) if len(artists) > 1 else ""
    return settings.artist_separator.join(_names(track.get("album_artists"))) or artists[0]

def _artist_frames(track, settings):
    artists = _names(track.get("artists")) or ["Unknown Artist"]
    shown = artists if settings.artists == "all" else artists[:1]
    album_artist = _album_artist(track, artists, settings)
    frames = [TPE1(text=settings.artist_separator.join(shown)), TPE2(text=album_artist)]
    if settings.separate_artists:
        frames.append(TXXX(desc=ARTISTS, text=artists))
    if settings.sort_names:
        sorted_names = settings.artist_separator.join(sort_name(name, settings.sort_names) for name in shown)
        frames += [TSOP(text=sorted_names), TSO2(text=sort_name(album_artist, settings.sort_names))]
    return frames

def _album_frames(track, year, settings):
    frames = [TALB(text=clean_string(track.get("album"), 200) or "Unknown Album"), TDRC(text=year or "")]
    if settings.compilation and _names(track.get("album_artists")) == [VARIOUS_ARTISTS]:
        frames.append(TCMP(text="1"))
    if settings.release_type:
        frames.append(TXXX(desc=ALBUM_TYPE, text=clean_string(track.get("album_type"), 50)))
    songs, discs = (track.get("disc_tracks"), track.get("disc_total")) if settings.totals else (None, None)
    return [*frames, TRCK(text=_numbered(track.get("track_number"), songs, 999)), TPOS(text=_numbered(track.get("disc_number"), discs, 99))]

def _other_frames(track, settings):
    isrc, address = clean_string(track.get("isrc")), clean_string(track.get("spotify_url"), 200)
    frames = [
        TCON(text="; ".join(_names(track.get("genres"))[:settings.genres])),
        TSRC(text=isrc if len(isrc) == 12 else ""),
        TLEN(text=str(_limited(track.get("duration_ms"), 10 ** 9) or "")),
        TXXX(desc=EXPLICIT, text="" if track.get("explicit") is None else str(int(bool(track["explicit"])))),
        WOAR(url=address) if address else TXXX(desc=OWN_ID, text=own_id(track) or ""),  # to find the song again
    ]
    if settings.date_added:
        frames.append(TXXX(desc=ADDED, text=clean_string(track.get("added_at"), 10)))
    return frames

def song_frames(track, title, settings=Tags(), years=None):
    """
    Returns {name: mutagen frame}, without the empty ones. track: the Spotify data of a song
    title: the one from Spotify, or another if it has none. years: see earliest_years()
    """
    year = release_year(track)
    if settings.earliest_year and year:
        year = min(year, (years or {}).get(recording_id(track), year))
    frames = [*_title_frames(title, settings), *_artist_frames(track, settings), *_album_frames(track, year, settings),
              *_other_frames(track, settings)]
    for frame in frames:
        frame.encoding = 3  # UTF-8. Saved as UTF-16, see save_tags()
    return {frame.HashKey: frame for frame in frames if getattr(frame, "url", "") or any(map(str, getattr(frame, "text", [])))}
