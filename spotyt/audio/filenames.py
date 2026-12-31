"""What the file of each song is called, and in which folder it is. Finds the ones that are there."""
import os
import re
from itertools import chain, count, islice
from pathlib import Path

from spotyt.audio.files import COMPLETE, MISSING, NO_COVER, WORK_FOLDER, check_entry_file, is_free
from spotyt.audio.versions import release_year
from spotyt.recognize import file_key, recording_id
from spotyt.settings import Files, fields_of

# Filesystems allow 255 bytes. Leave room for a number and for yt-dlp's temporary endings
MAX_NAME_BYTES = 200

USUAL = Files().names
UNKNOWN = "Unknown"

def limit_bytes(name):
    """Shorten a name that is too long for the filesystem, without cutting a character in half"""
    data = name.encode('utf-8', 'ignore')
    return name if len(data) <= MAX_NAME_BYTES else data[:MAX_NAME_BYTES].decode('utf-8', 'ignore').strip()

def sanitize_filename(name):
    """Create a safe filename from song/artist name"""
    safe_name = re.sub(r'[<>:"/\\|?*]', '', name or '')
    return limit_bytes(safe_name.strip()[:100]) or UNKNOWN

# Names from a pattern, such as "{albumartist}/{album} ({year})/{track} {title}"

def _track_number(track):
    """ "07", or "2-07" if the album has several discs. Empty if it isn't known"""
    number, disc = track.get("track_number"), track.get("disc_number")
    if not isinstance(number, int) or number < 1:
        return ""
    several = isinstance(disc, int) and (disc > 1 or (track.get("disc_total") or 1) > 1)
    return f"{disc}-{number:02}" if several else f"{number:02}"

def _field_values(track):
    """What stands for each field. Empty if it can be left out"""
    artists = [artist for artist in track.get("artists") or [] if artist]
    texts = {"title": track.get("name"), "artist": next(iter(artists), None), "artists": ", ".join(artists), "album": track.get("album"),
             "albumartist": ", ".join(filter(None, track.get("album_artists") or [])) or next(iter(artists), None)}
    genre = next(filter(None, track.get("genres") or []), None)
    return {**{name: sanitize_filename(text) for name, text in texts.items()}, "year": release_year(track) or "",
            "track": _track_number(track), "genre": sanitize_filename(genre) if genre else ""}

def _fill_in(part, values, is_folder):
    """part: what is between two slashes"""
    name = part.format_map(values)
    if not all(values[field] for field in fields_of(part)):  # without what stands around the missing one
        name = re.sub(r"\s{2,}", " ", re.sub(r"\(\s*\)|\[\s*\]", "", name)).strip().removeprefix("- ").removesuffix(" -")
    # Folders that start with a dot are hidden, and Windows can't have one at the end
    return limit_bytes(name.strip(". ") if is_folder else name.strip()) or UNKNOWN

def _names_from(pattern, track):
    """Yields every name the song can have, the best one first. With slashes between folders, and without .mp3"""
    values, (*folders, last) = _field_values(track), pattern.split("/")
    folder = "".join(f"{_fill_in(part, values, True)}/" for part in folders)
    name = _fill_in(last, values, False)
    yield folder + name
    if not {"artist", "artists"} & set(fields_of(last)):
        name = limit_bytes(f"{name[:60].strip()} - {values['artists'][:35].strip()}")
        yield folder + name
    yield from (f"{folder}{name} ({number})" for number in count(2))

# Which one each song gets

def assign_filenames(entries, folder=None, patterns=(USUAL,)):
    """
    Return one filename (without extension) per entry, in order. In a subfolder, it starts with the subfolder's name.

    The first song with a name keeps it. Different songs with the
    same name get the artist added. Duplicates of one recording share a file.
    With a folder, songs keep the files they have there, and files of other songs are never used.
    patterns: the first one is for new songs, the others only help to find those that are there
    """
    taken, recordings = set(), []
    by_recording = {}
    numbers = _numbered_files(folder)
    for index, entry in enumerate(entries):
        recording = recording_id(entry.get('spotify') or {}) or f"#{index}"
        recordings.append(recording)
        if recording not in by_recording:
            by_recording[recording] = _choose_name(entry, taken, folder, numbers, patterns)
            taken.add(file_key(by_recording[recording]))
    return [by_recording[recording] for recording in recordings]

def _numbered_files(folder):
    """{"title - artist": [2, 3]} for "Title - Artist (2).mp3" and "Title - Artist (3).mp3" """
    numbers = {}
    for place, folders, files in os.walk(folder) if folder else []:
        folders[:] = [name for name in folders if not name.startswith(WORK_FOLDER)]
        inside = "" if Path(place) == Path(folder) else f"{Path(place).relative_to(folder).as_posix()}/"
        for file in files:
            numbered = re.fullmatch(r"(.+) \((\d+)\)\.mp3", file)
            if numbered:
                numbers.setdefault(file_key(inside + numbered[1]), []).append(int(numbered[2]))
    return numbers

def _choose_name(entry, taken, folder, numbers, patterns):
    track = entry.get('spotify') or {}
    names = (name for name in _names_from(patterns[0], track) if file_key(name) not in taken)
    if folder is None:
        return next(names)
    likely = list(islice(names, 2))
    known = [*likely, *_names_from_all(patterns[1:], track)]
    existing = _find_song(entry, folder, [*_saved_names(entry, folder), *known, *_with_numbers(known, numbers)], taken)
    return existing or next(name for name in chain(likely, names) if is_free(os.path.join(folder, f"{name}.mp3"), entry))

def _names_from_all(patterns, track):
    return [name for pattern in patterns for name in islice(_names_from(pattern, track), 2)]

def _with_numbers(names, numbers):
    """Those that exist. numbers: see _numbered_files()"""
    return [f"{name} ({number})" for name in names for number in sorted(numbers.get(file_key(name), []))]

def _saved_names(entry, folder):
    """Where it was the last time. If the folder was moved since then, only the end of the path is still right"""
    saved = (entry.get('download_state') or {}).get('file_path')
    if not saved:
        return []
    path = Path(saved.removesuffix('.mp3'))
    if path.is_relative_to(folder):
        return [path.relative_to(folder).as_posix()]
    parts = [part for part in path.parts if part != path.anchor]
    return ["/".join(parts[start:]) for start in range(max(len(parts) - 5, 0), len(parts))]

def _find_song(entry, folder, names, taken):
    """The first of the names with a file that is this song, or None"""
    return next((name for name in dict.fromkeys(names) if name and file_key(name) not in taken
                 and check_entry_file(os.path.join(folder, f"{name}.mp3"), entry) in (COMPLETE, NO_COVER)), None)

# Other names for songs that are there

def new_filenames(songs, names, folder, pattern):
    """
    What the MP3s would be called with this pattern. songs: as they are tagged, names: the ones they have now.
    Returns {name now: new name}, without the songs that aren't there. Those that already fit keep theirs, also with a number
    """
    there = _songs_there(songs, names, folder)
    result = {name: name for name, song in there.items() if _has_fitting_name(name, pattern, song["spotify"])}
    taken = {file_key(name) for name in result}
    for name, song in reversed(there.items()):
        if name not in result:
            result[name] = next(new for new in _names_from(pattern, song["spotify"]) if file_key(new) not in taken and _can_have(folder, name, new))
            taken.add(file_key(result[name]))
    return result

def _songs_there(songs, names, folder):
    """{name: the first song that uses this file}, the last one first"""
    files = {name: song for name, song in reversed(list(zip(names, songs)))}
    return {name: song for name, song in files.items() if check_entry_file(_mp3(folder, name), song) in (COMPLETE, NO_COVER)}

def _mp3(folder, name):
    return os.path.join(folder, f"{name}.mp3")

def _has_fitting_name(name, pattern, track):
    first, second, *_ = islice(_names_from(pattern, track), 3)
    return name in (first, second) or any(re.fullmatch(re.escape(possible) + r" \(\d+\)", name) for possible in (first, second.removesuffix(" (2)")))

def _can_have(folder, name, new):
    """If there is no other file. A name that only differs in upper and lower case can be the same file"""
    path = _mp3(folder, new)
    return not os.path.lexists(path) or (check_entry_file(path, {}) != MISSING and os.path.samefile(path, _mp3(folder, name)))
