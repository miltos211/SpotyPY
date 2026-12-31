"""Gives songs that are there other names and folders, with everything that belongs to them. Never replaces a file."""
import os
from pathlib import Path

from spotyt.log import get_logger
from spotyt.store import get_download_state

logger = get_logger("rename")

BESIDE = (".lrc", ".txt")  # lyrics, see lyrics.py

def _move(old, new):
    if os.path.lexists(new) and not os.path.samefile(old, new):  # the same if only upper and lower case change
        raise FileExistsError(f"{new} exists already")
    os.makedirs(os.path.dirname(new), exist_ok=True)
    os.rename(old, new)

def _remove_empty_folders(folder, root):
    """The folder and those around it, but not the root. Stops at the first one that still has something in it"""
    while folder != root and root in folder.parents:
        try:
            folder.rmdir()
        except OSError:
            return
        folder = folder.parent

def _move_song(old, new, folder, unedited):
    """old and new: names without .mp3. Raises OSError if the MP3 can't be moved. Then everything is where it was"""
    _move(folder / f"{old}.mp3", folder / f"{new}.mp3")
    others = [(root, f"{old}{ending}", f"{new}{ending}") for root, endings in ((folder, BESIDE), (unedited, (".mp3",))) for ending in endings]
    for root, before, after in others:
        if (root / before).exists():
            try:
                _move(root / before, root / after)
            except OSError as e:
                logger.warning(f"{root / before} is still there: {e}")
    for root in (folder, unedited):
        _remove_empty_folders((root / f"{old}.mp3").parent, root)

class _Places:
    """
    Where the songs are, in their download states. The new places are saved first: if this is interrupted in the middle, those
    that weren't moved are found by their old name. At the end, those that couldn't be moved get their old place back
    """
    def __init__(self, songs, moves, folder, save):
        self.songs, self.folder, self.save, self.waiting = songs, folder, save, dict(moves)

    def __enter__(self):
        if self.waiting:
            self._save(self.waiting.items())
        return self

    def __exit__(self, *error):
        if self.waiting:
            self._save((name, name) for name in self.waiting)

    def _save(self, names):
        for name, now in names:
            for song in self.songs[name]:
                get_download_state(song)["file_path"] = str(self.folder / f"{now}.mp3")
        self.save()

def _by_name(songs, names):
    """{name: the songs that use this file}"""
    result = {}
    for song, name in zip(songs, names):
        result.setdefault(name, []).append(song)
    return result

def rename_songs(songs, names, new_names, folder, unedited, save, on_progress=None):
    """
    names: the one each song has now, without .mp3. new_names: see new_filenames(), unedited: the folder with the unedited MP3s.
    save(): saves the songs, because they have the paths.
    on_progress(done, total, song, result, (name, new name)) is called after each MP3 with another name.
    Returns {"changed", "same", "failed", "missing"}
    """
    folder, unedited, files = Path(folder), Path(unedited), _by_name(songs, names)
    with _Places(files, _different(new_names), folder, save) as places:
        def move(old, new):
            result = _rename(old, new, folder, unedited)
            if result == "changed":
                del places.waiting[old]
            return result
        return _go_through(files, new_names, move, on_progress)

def preview_names(songs, names, new_names, on_progress=None):
    """Like rename_songs(), but changes nothing"""
    return _go_through(_by_name(songs, names), new_names, lambda old, new: "changed", on_progress)

def _different(new_names):
    return {old: new for old, new in new_names.items() if old != new}

def _go_through(files, new_names, move, on_progress):
    moves = _different(new_names)
    counts = {"changed": 0, "same": len(new_names) - len(moves), "failed": 0, "missing": len(files) - len(new_names)}
    for done, (old, new) in enumerate(moves.items(), 1):
        result = move(old, new)
        counts[result] += 1
        if on_progress:
            on_progress(done, len(moves), files[old][0], result, (old, new))
    return counts

def _rename(old, new, folder, unedited):
    try:
        _move_song(old, new, folder, unedited)
        return "changed"
    except OSError as e:
        logger.error(f"{old}.mp3 keeps its name: {e}")
        return "failed"
