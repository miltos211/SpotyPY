"""
Which file belongs to which song. Shared by spotyt/download/ and tools/json_sync.py
so that both always agree on filenames and on what counts as finished.
"""
import os
import re
import shutil
import tempfile
from contextlib import contextmanager
from functools import lru_cache
from itertools import chain, count, islice
from pathlib import Path
from typing import NamedTuple

from mutagen.id3 import APIC, ID3, PIC, TIT2, TRC, TSRC, TT2, TXX, TXXX, WAR, WOAR
from mutagen.mp3 import MP3

from spotyt.recognize import file_key, own_id, recording_id

# Results of check_song_file()
MISSING = "missing"    # no file, or an empty one
DAMAGED = "damaged"    # there is something, but it can't be read as an MP3
COMPLETE = "complete"  # this song, with tags and artwork
NO_COVER = "no cover"  # this song, only the artwork is missing
UNTAGGED = "untagged"  # audio of an unknown song
OTHER = "other"        # tagged as a different song

# Filesystems allow 255 bytes. Leave room for a number and for yt-dlp's temporary endings
MAX_NAME_BYTES = 200

WORK_FOLDER = ".spotyt-work-"  # how the names of temporary folders start
WORK_MARK = ".temporary"  # a file in each of them
REPLACEMENT_TAG = "SPOTYT_REPLACEMENT"

# The tags that tell which song it is. The others don't have to be read. The short names are from very old files
NEEDED_TAGS = {tag.__name__: tag for tag in (TIT2, WOAR, TSRC, TXXX, APIC, TT2, WAR, TRC, TXX, PIC)}


class SongTags(NamedTuple):
    """What an MP3 says about its song"""
    has_title: bool
    has_cover: bool
    urls: tuple
    isrcs: tuple
    own_ids: tuple
    replacements: tuple


def read_song_tags(path):
    """Raises an exception if it isn't a readable MP3. Reads it again only if the file changed"""
    info = os.stat(path)
    return _read_song_tags(path, (info.st_mtime_ns, info.st_ctime_ns, info.st_size, info.st_ino))


@lru_cache(maxsize=20_000)
def _read_song_tags(path, version):
    """version: only there to notice changes"""
    tags = MP3(path, ID3=ID3, known_frames=NEEDED_TAGS).tags or ID3()
    return SongTags(
        has_title=bool(tags.getall('TIT2')),
        has_cover=any(detect_image_format(cover.data) for cover in tags.getall('APIC')),
        urls=tuple(frame.url for frame in tags.getall('WOAR')),
        isrcs=_texts(tags, 'TSRC'),
        own_ids=_texts(tags, 'TXXX:SPOTYT_ID'),
        replacements=tuple(str(frame) for frame in tags.getall(f'TXXX:{REPLACEMENT_TAG}')))


def _texts(tags, name):
    return tuple(str(text) for frame in tags.getall(name) for text in frame.text)


def limit_bytes(name):
    """Shorten a name that is too long for the filesystem, without cutting a character in half"""
    data = name.encode('utf-8', 'ignore')
    return name if len(data) <= MAX_NAME_BYTES else data[:MAX_NAME_BYTES].decode('utf-8', 'ignore').strip()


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
    taken, recordings = set(), []
    by_recording = {}
    numbers = _numbered_files(folder)
    for index, entry in enumerate(entries):
        recording = recording_id(entry.get('spotify') or {}) or f"#{index}"
        recordings.append(recording)
        if recording not in by_recording:
            by_recording[recording] = _choose_name(entry, taken, folder, numbers)
            taken.add(file_key(by_recording[recording]))
    return [by_recording[recording] for recording in recordings]


def _possible_names(spotify):
    title = sanitize_filename(spotify.get('name'))
    artist = sanitize_filename(', '.join(spotify.get('artists') or []))
    with_artist = limit_bytes(f"{title[:60].strip()} - {artist[:35].strip()}")
    yield title
    yield with_artist
    yield from (f"{with_artist} ({number})" for number in count(2))


def _numbered_files(folder):
    """{"title - artist": [2, 3]} for "Title - Artist (2).mp3" and "Title - Artist (3).mp3" """
    numbers = {}
    for file in os.listdir(folder) if folder and os.path.isdir(folder) else []:
        numbered = re.fullmatch(r"(.+) \((\d+)\)\.mp3", file)
        if numbered:
            numbers.setdefault(file_key(numbered[1]), []).append(int(numbered[2]))
    return numbers


def _choose_name(entry, taken, folder, numbers):
    names = (name for name in _possible_names(entry.get('spotify') or {}) if file_key(name) not in taken)
    if folder is None:
        return next(names)
    likely = list(islice(names, 2))
    numbered = [f"{name} ({number})" for name in likely for number in sorted(numbers.get(file_key(name), []))]
    existing = _find_song(entry, folder, [_saved_name(entry), *likely, *numbered], taken)
    return existing or next(name for name in chain(likely, names) if _is_free(os.path.join(folder, f"{name}.mp3"), entry))


def _saved_name(entry):
    state = entry.get('download_state') or {}
    return os.path.basename(state.get('file_path') or '').removesuffix('.mp3')


def _find_song(entry, folder, names, taken):
    """The first of the names with a file that is this song, or None"""
    return next((name for name in names if name and file_key(name) not in taken
                 and check_entry_file(os.path.join(folder, f"{name}.mp3"), entry) in (COMPLETE, NO_COVER)), None)


def _is_free(path, entry):
    """If a download of this song may be saved there. Everything else that exists is kept"""
    status = check_entry_file(path, entry)
    return status == MISSING or is_own_download(path, entry) or (status == DAMAGED and _was_saved_as(path, entry))


def _was_saved_as(path, entry):
    """A file that this program wrote for the song, and that no longer works"""
    state = entry.get('download_state') or {}
    saved = state.get('file_path')
    return bool(saved) and os.access(path, os.R_OK) and os.path.abspath(saved) == os.path.abspath(path)


def is_own_download(path, entry):
    """An untagged file that was downloaded for this song, if the run stopped before its tags were written"""
    state = entry.get('download_state') or {}
    return (check_entry_file(path, entry) == UNTAGGED and state.get('status') == 'completed'
            and os.path.basename(state.get('file_path') or '') == os.path.basename(path)
            and state.get('file_size') == os.path.getsize(path))


def publish(source, path, entry):
    """Moves a finished download to the songs. Returns False if there is another file by now, which is kept"""
    if os.path.lexists(path):
        if not _is_free(path, entry):
            return False
    else:
        try:
            os.link(source, path)  # unlike replace(), never overwrites
            return True
        except FileExistsError:
            return False
        except OSError:  # a drive without links
            pass
    os.replace(source, path)
    return True


def check_entry_file(path, entry):
    return check_song_file(path, entry.get('spotify') or {})


def _size(path):
    """None if there is no file, -1 if it can't be read"""
    try:
        return os.path.getsize(path)
    except FileNotFoundError:
        return None
    except OSError:
        return -1


def check_song_file(path, spotify):
    """Compare an MP3 on disk with a Spotify track. Returns one of the constants above."""
    size = _size(path)
    if not size:
        return MISSING
    if size < 1024:
        return DAMAGED
    try:
        tags = read_song_tags(path)
    except Exception:  # unreadable or not an MP3
        return DAMAGED

    if not tags.has_title:
        return UNTAGGED
    if not _is_same_song(tags, spotify):
        return OTHER
    return COMPLETE if tags.has_cover else NO_COVER


def detect_image_format(data):
    """Returns None if it isn't an image that players can show"""
    if data.startswith(b'RIFF'):
        return 'image/webp' if data[8:12] == b'WEBP' else None
    starts = {b'\xff\xd8\xff': 'image/jpeg', b'\x89PNG\r\n\x1a\n': 'image/png', b'GIF8': 'image/gif'}
    return next((mime for start, mime in starts.items() if data.startswith(start)), None)


def _is_same_song(tags, spotify):
    return bool((spotify.get('spotify_url') and spotify['spotify_url'] in tags.urls)
                or (spotify.get('isrc') and spotify['isrc'] in tags.isrcs)
                or (tags.own_ids and own_id(spotify) in tags.own_ids))


def is_playable(path):
    """If there is any sound in the MP3"""
    try:
        return MP3(path).info.length > 0
    except Exception:
        return False


# Tags of ID3v2.4 without a successor in 2.3. Many programs also read them there, so they stay
KEPT_TAGS = ("ASPI", "EQU2", "RVA2", "SEEK", "SIGN", "TDEN", "TDRL", "TDTG", "TMOO", "TPRO", "TSOA", "TSOP", "TSOT", "TSST")

def save_tags(tags, path):
    """As ID3v2.3, which every player can read. Several values stay separate"""
    kept = [frame for name in KEPT_TAGS for frame in tags.getall(name)]
    tags.update_to_v23()  # such as the year, which has another name there
    for frame in kept:
        tags.add(frame)
    tags.save(path, v2_version=3, v23_sep=None)


# Written into the file, because a run can stop before the JSON is saved

def note_replacement(path, video_id, replacement_id):
    """replacement_id: the video that was downloaded, because the one found by the search doesn't work"""
    tags = MP3(path, ID3=ID3).tags
    if tags is None:
        tags = ID3()
    tags.add(TXXX(encoding=3, desc=REPLACEMENT_TAG, text=f"{video_id} {replacement_id}"))
    save_tags(tags, path)


def noted_replacement(path, video_id):
    """The video that was downloaded instead of video_id, or None"""
    for text in read_song_tags(path).replacements:
        replaced, _, replacement_id = text.partition(" ")
        if replaced == video_id and replacement_id:
            return replacement_id
    return None


@contextmanager
def work_folder(folder):
    """A temporary folder on the same drive, so that moving a finished file out of it can't stop halfway"""
    with tempfile.TemporaryDirectory(prefix=WORK_FOLDER, dir=folder, ignore_cleanup_errors=True) as path:
        Path(path, WORK_MARK).touch()
        yield path


def remove_leftovers(folder):
    """Temporary folders of a run that was killed. Only those with our mark, others could be the user's"""
    for mark in Path(folder).glob(f"{WORK_FOLDER}*/{WORK_MARK}"):
        if not mark.parent.is_symlink():
            shutil.rmtree(mark.parent, ignore_errors=True)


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
