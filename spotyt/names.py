"""Which files belong to which playlist. Different playlists can have names that give the same file name."""
import unicodedata
from pathlib import Path

from spotyt.config import OUT_FOLDER
from spotyt.errors import FileError
from spotyt.locks import locked
from spotyt.log import get_logger
from spotyt.models import clean_name
from spotyt.store import load_tracks, save_tracks

logger = get_logger("names")

LIKED_SONGS = "liked songs"  # the owner of a complete run of the liked songs

def file_name(text):
    """Like clean_name(), but never looks like a file of the search. Those end with -enriched"""
    name = clean_name(text)
    return f"{name}_" if name.lower().endswith("-enriched") else name

def _key(name):
    """Equal for names that are the same file on macOS or Windows"""
    return unicodedata.normalize("NFC", name.lower())

class PlaylistNames:
    """Remembers in out/.playlists which Spotify playlist a name belongs to, and what was typed to choose it"""

    def __init__(self, folder):
        self.path = Path(folder) / OUT_FOLDER / ".playlists"

    def _read(self):
        if self.path.exists():
            try:
                data = load_tracks(str(self.path))
                return {"owners": dict(data["owners"]), "typed": dict(data["typed"])}
            except (FileError, KeyError, TypeError, ValueError) as e:
                logger.warning(f"Ignoring {self.path}, it is damaged: {e}")
        return {"owners": {}, "typed": {}}

    def owner(self, name):
        """The Spotify ID, or None for files of earlier versions and new names"""
        return self._read()["owners"].get(_key(name))

    def typed(self, text):
        """The name that was used the last time this was typed, or None"""
        return self._read()["typed"].get(text)

    def free_name(self, name, playlist_id):
        """The name, or a longer one if it belongs to another playlist"""
        return name if self.owner(name) in (None, playlist_id) else f"{name}_{playlist_id}"

    def remember(self, name, playlist_id, typed=None):
        with locked(self.path, wait=10):
            data = self._read()
            data["owners"][_key(name)] = playlist_id
            if typed:
                data["typed"][typed] = name
            save_tracks(data, str(self.path))
