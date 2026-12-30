"""Which files belong to which playlist. Different playlists can have names that give the same file name."""
import re
from itertools import chain, count
from pathlib import Path

from spotyt.config import OUT_FOLDER
from spotyt.errors import FileError
from spotyt.locks import locked
from spotyt.log import get_logger
from spotyt.models import clean_name
from spotyt.recognize import file_key
from spotyt.store import load_tracks, save_tracks

logger = get_logger("names")

LIKED_SONGS = "liked songs"  # the owner of a complete run of the liked songs

def file_name(text):
    """Like clean_name(), but never looks like a file of the search. Those end with -enriched"""
    name = clean_name(text)
    return f"{name}_" if name.lower().endswith("-enriched") else name

def _is_for_liked_songs(name):
    return re.fullmatch(r"liked_songs_\d\d-\d\d-\d\d(_first_\d+)?", name, re.IGNORECASE)

def _free_name(owners, name, playlist_id):
    if not _is_for_liked_songs(name) and owners.get(file_key(name)) in (None, playlist_id):
        return name
    longer = f"{name}_{playlist_id}"
    names = chain([longer], (f"{longer}_{number}" for number in count(2)))
    return next(name for name in names if owners.get(file_key(name)) in (None, playlist_id))

class PlaylistNames:
    """Remembers in out/.playlists which Spotify playlist a name belongs to, and what was typed to choose it"""

    def __init__(self, folder):
        self.path = Path(folder) / OUT_FOLDER / ".playlists"

    def _read(self):
        if self.path.exists():
            try:
                data = load_tracks(str(self.path))
                return {"owners": {file_key(name): owner for name, owner in data["owners"].items()}, "typed": dict(data["typed"])}
            except (FileError, AttributeError, KeyError, TypeError, ValueError) as e:
                logger.warning(f"Ignoring {self.path}, it is damaged: {e}")
        return {"owners": {}, "typed": {}}

    def owner(self, name):
        """The Spotify ID, or None for files of earlier versions and new names"""
        return self._read()["owners"].get(file_key(name))

    def typed(self, text):
        """The name that was used the last time this was typed, or None"""
        return self._read()["typed"].get(text)

    def free_name(self, name, playlist_id):
        """The name, or a longer one if it belongs to another playlist"""
        return _free_name(self._read()["owners"], name, playlist_id)

    def reserve(self, name, playlist_id):
        """
        Like free_name(), but from now on no other playlist gets it.
        Returns (name, whether it had no owner before, see give_back())
        """
        with locked(self.path, wait=10):
            data = self._read()
            name = _free_name(data["owners"], name, playlist_id)
            is_new = file_key(name) not in data["owners"]
            if is_new:
                data["owners"][file_key(name)] = playlist_id
                save_tracks(data, str(self.path))
        return name, is_new

    def give_back(self, name):
        """If nothing was saved with this name"""
        with locked(self.path, wait=10):
            data = self._read()
            data["owners"].pop(file_key(name), None)
            save_tracks(data, str(self.path))

    def remember(self, name, playlist_id, typed=None):
        """typed: {text: name} for texts that mean a certain name from now on"""
        with locked(self.path, wait=10):
            data = self._read()
            data["owners"][file_key(name)] = playlist_id
            data["typed"].update(typed or {})
            save_tracks(data, str(self.path))
