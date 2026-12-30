"""
Which file belongs to which song. Shared by spotyt/cli/download.py and tools/json_sync.py
so that both always agree on filenames and on what counts as finished.
"""
import os
import re
import unicodedata

from mutagen.id3 import ID3
from mutagen.mp3 import MP3

# Results of check_song_file()
MISSING = "missing"    # no usable MP3
COMPLETE = "complete"  # this song, with tags and artwork
UNTAGGED = "untagged"  # audio without tags or artwork; could also be a partial file
OTHER = "other"        # tagged as a different song


# Filesystems allow 255 bytes. Leave room for a number and for yt-dlp's temporary endings
MAX_NAME_BYTES = 200


def limit_bytes(name):
    """Shorten a name that is too long for the filesystem, without cutting a character in half"""
    data = name.encode('utf-8', 'ignore')
    return name if len(data) <= MAX_NAME_BYTES else data[:MAX_NAME_BYTES].decode('utf-8', 'ignore').strip()


def filename_key(name):
    """Equal for names that are the same file on macOS or Windows (case, and how accents are stored)"""
    return unicodedata.normalize('NFC', name.lower())


def sanitize_filename(name):
    """Create a safe filename from song/artist name"""
    safe_name = re.sub(r'[<>:"/\\|?*]', '', name or '')
    return limit_bytes(safe_name.strip()[:100]) or 'Unknown'


def assign_filenames(entries):
    """
    Return one filename (without extension) per entry, in order.

    The first song with a title keeps the plain title. Different songs with the
    same title get the artist added. Duplicates of one recording share a file.
    """
    owners = {}  # filename_key -> recording
    by_recording = {}
    names = []
    for index, entry in enumerate(entries):
        spotify = entry.get('spotify') or {}
        title = sanitize_filename(spotify.get('name'))
        recording = spotify.get('isrc') or spotify.get('id') or f"#{index}"

        name = by_recording.get(recording)
        if name is None:
            artist = sanitize_filename(', '.join(spotify.get('artists') or []))
            with_artist = limit_bytes(f"{title[:60].strip()} - {artist[:35].strip()}")
            name, number = title, 1
            while filename_key(name) in owners:
                name = with_artist if number == 1 else f"{with_artist} ({number})"
                number += 1
            owners[filename_key(name)] = recording
            by_recording[recording] = name
        names.append(name)
    return names


def check_song_file(path, spotify):
    """Compare an MP3 on disk with a Spotify track. Returns one of the constants above."""
    try:
        if os.path.getsize(path) < 1024:
            return MISSING
        tags = MP3(path, ID3=ID3).tags
    except Exception:  # absent, unreadable or not an MP3
        return MISSING

    if not tags or not tags.getall('TIT2'):
        return UNTAGGED

    urls = [frame.url for frame in tags.getall('WOAR')]
    isrcs = [str(text) for frame in tags.getall('TSRC') for text in frame.text]
    same_song = ((spotify.get('spotify_url') and spotify['spotify_url'] in urls)
                 or (spotify.get('isrc') and spotify['isrc'] in isrcs))
    if not same_song:
        return OTHER
    return COMPLETE if tags.getall('APIC') else UNTAGGED
