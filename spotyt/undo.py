"""Notes what an update changes, before it happens, so that it can be taken back."""
import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from threading import Lock

from spotyt.errors import FileError
from spotyt.recognize import file_key, recording_id

KEPT = 10  # updates of each playlist that can be taken back

def _undo_key(song, path):
    """Its file can get another name later"""
    return recording_id(song.get("spotify") or {}) or os.path.basename(path)

def _folder(playlist):
    return playlist.enriched_file.parent / ".undo" / file_key(playlist.enriched_file.stem)

class UndoLog:
    """
    One file for each update, with a line for each song. options: what was remembered for the playlist before.
    There is no file until something changes. At the end it forgets the oldest updates
    """
    def __init__(self, playlist, options):
        self.folder, self.options = _folder(playlist), options
        self.file, self.lock = None, Lock()

    def __enter__(self):
        return self

    def __exit__(self, *error):
        if self.file:
            self.file.close()
            for old in sorted(self.folder.glob("*.jsonl"))[:-KEPT]:
                forget_update(old)

    def note(self, song, path, changes, cover=None):
        """
        changes: {tag: (values before, values after)}. cover: the old one as bytes, if it changes. Written before this returns.
        Raises FileError
        """
        with self.lock:
            try:
                if self.file is None:
                    self.folder.mkdir(parents=True, exist_ok=True)
                    self.file = open(self.folder / f"{time.time_ns():020d}.jsonl", "x", encoding="utf-8")
                    self._write({"options": self.options})
                if cover is not None:
                    _covers(self.file.name).mkdir(exist_ok=True)
                    _cover_file(self.file.name, _undo_key(song, path)).write_bytes(cover)
                self._write({"song": _undo_key(song, path), "file": os.path.basename(path), "changes": changes})
            except OSError as e:
                raise FileError(f"The old tags can't be saved, so nothing more is changed: {e}") from e

    def _write(self, data):
        self.file.write(json.dumps(data, ensure_ascii=False) + "\n")
        self.file.flush()

def _covers(file):
    return Path(file).with_suffix(".covers")

def _cover_file(file, key):
    return _covers(file) / f"{hashlib.sha256(key.encode()).hexdigest()[:32]}.old"

def old_cover(file, song, path):
    """What note() got for this song in the update with this file. None if its cover didn't change"""
    cover = _cover_file(file, _undo_key(song, path))
    cover = cover if cover.exists() else _covers(file) / f"{os.path.basename(path)}.old"  # of earlier versions
    return cover.read_bytes() if cover.exists() else None

def forget_update(file):
    file.unlink(missing_ok=True)
    shutil.rmtree(_covers(file), ignore_errors=True)

def changes_of(changes, song, path):
    """changes: from last_update(). None if it didn't change this song. Earlier versions only noted the name of its file"""
    return changes.get(_undo_key(song, path)) or changes.get(os.path.basename(path))

def last_update(playlist):
    """Returns (its file, the options before it, the changes, see changes_of()), or None. Raises FileError"""
    file = max(_folder(playlist).glob("*.jsonl"), default=None)
    if not file:
        return None
    try:
        first, *lines, _ = file.read_text(encoding="utf-8").split("\n")  # the last one is empty, or was cut off
        songs = [json.loads(line) for line in lines]
        return file, dict(json.loads(first)["options"]), {song.get("song") or song["file"]: dict(song["changes"]) for song in songs}
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise FileError(f"The last update can't be taken back, {file} is damaged: {e}") from e
