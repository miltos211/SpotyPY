"""
Which file belongs to which song. Shared by spotyt/download/ and tools/json_sync.py
so that both always agree on filenames and on what counts as finished.
"""
import hashlib
import os
import re
import shutil
import tempfile
import unicodedata
from itertools import chain, count, islice
from pathlib import Path

from mutagen.id3 import ID3
from mutagen.mp3 import MP3

# Results of check_song_file()
MISSING = "missing"    # no usable MP3
COMPLETE = "complete"  # this song, with tags and artwork
NO_COVER = "no cover"  # this song, only the artwork is missing
UNTAGGED = "untagged"  # audio of an unknown song
OTHER = "other"        # tagged as a different song

# Filesystems allow 255 bytes. Leave room for a number and for yt-dlp's temporary endings
MAX_NAME_BYTES = 200

WORK_FOLDER = ".spotyt-"  # how the names of temporary folders start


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


def assign_filenames(entries, folder=None):
    """
    Return one filename (without extension) per entry, in order.

    The first song with a title keeps the plain title. Different songs with the
    same title get the artist added. Duplicates of one recording share a file.
    With a folder, songs keep the files they have there, and files of other songs are never used.
    """
    taken = set()
    by_recording = {}
    for index, entry in enumerate(entries):
        recording = _recording(entry, index)
        if recording not in by_recording:
            by_recording[recording] = _choose_name(entry, taken, folder)
            taken.add(filename_key(by_recording[recording]))
    return [by_recording[_recording(entry, index)] for index, entry in enumerate(entries)]


def _recording(entry, index):
    spotify = entry.get('spotify') or {}
    return spotify.get('isrc') or spotify.get('id') or own_id(spotify) or f"#{index}"


def own_id(spotify):
    """
    Written into files of songs without a Spotify URL, such as the user's own files on Spotify, to find them again.
    None for a song without a name
    """
    if not spotify.get('name'):
        return None
    parts = [spotify['name'], *(spotify.get('artists') or []), spotify.get('album'), spotify.get('duration_ms')]
    return hashlib.sha256(repr(parts).encode('utf-8', 'replace')).hexdigest()[:32]


def _possible_names(spotify):
    title = sanitize_filename(spotify.get('name'))
    artist = sanitize_filename(', '.join(spotify.get('artists') or []))
    with_artist = limit_bytes(f"{title[:60].strip()} - {artist[:35].strip()}")
    yield title
    yield with_artist
    yield from (f"{with_artist} ({number})" for number in count(2))


def _choose_name(entry, taken, folder):
    names = (name for name in _possible_names(entry.get('spotify') or {}) if filename_key(name) not in taken)
    if folder is None:
        return next(names)

    def status(name):
        return check_entry_file(os.path.join(folder, f"{name}.mp3"), entry)

    likely = list(islice(names, 2))
    for name in likely:
        if status(name) in (COMPLETE, NO_COVER):
            return name
    return next(name for name in chain(likely, names) if status(name) == MISSING or is_own_download(entry, folder, name))


def is_own_download(entry, folder, name):
    """An untagged file that was downloaded for this song, if the run stopped before its tags were written"""
    path = os.path.join(folder, f"{name}.mp3")
    state = entry.get('download_state') or {}
    return (check_entry_file(path, entry) == UNTAGGED and state.get('status') == 'completed'
            and os.path.basename(state.get('file_path') or '') == os.path.basename(path)
            and state.get('file_size') in (None, os.path.getsize(path)))


def check_entry_file(path, entry):
    return check_song_file(path, entry.get('spotify') or {})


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
    if not _is_same_song(tags, spotify):
        return OTHER
    return COMPLETE if any(detect_image_format(cover.data) for cover in tags.getall('APIC')) else NO_COVER


def detect_image_format(data):
    """Returns None if it isn't an image that players can show"""
    if data.startswith(b'RIFF'):
        return 'image/webp' if data[8:12] == b'WEBP' else None
    starts = {b'\xff\xd8\xff': 'image/jpeg', b'\x89PNG\r\n\x1a\n': 'image/png', b'GIF8': 'image/gif'}
    return next((mime for start, mime in starts.items() if data.startswith(start)), None)


def _is_same_song(tags, spotify):
    urls = [frame.url for frame in tags.getall('WOAR')]
    isrcs = [str(text) for frame in tags.getall('TSRC') for text in frame.text]
    own_ids = [str(text) for frame in tags.getall('TXXX:SPOTYT_ID') for text in frame.text]
    return bool((spotify.get('spotify_url') and spotify['spotify_url'] in urls)
                or (spotify.get('isrc') and spotify['isrc'] in isrcs)
                or own_id(spotify) in own_ids)


def work_folder(folder):
    """A temporary folder on the same drive, so that moving a finished file out of it can't stop halfway"""
    return tempfile.TemporaryDirectory(prefix=WORK_FOLDER, dir=folder, ignore_cleanup_errors=True)


def remove_leftovers(folder):
    """Temporary folders of a run that was killed"""
    for leftover in Path(folder).glob(f"{WORK_FOLDER}*"):
        shutil.rmtree(leftover, ignore_errors=True)


def edit_copy(path, change):
    """
    Changes an MP3 all at once: change(copy) returns {"status": 200} or an error, and only
    a changed copy that is still a readable MP3 replaces the original.
    """
    if not os.path.isfile(path):
        return change(path)  # which explains what is wrong
    with work_folder(os.path.dirname(os.path.abspath(path))) as folder:
        copy = shutil.copy2(path, folder)
        result = change(copy)
        if result["status"] == 200:
            MP3(copy)
            os.replace(copy, path)
        return result
