"""The files of earlier runs: finding and reading them. Raises FileError."""
import re
from pathlib import Path

from spotyt.config import OUT_FOLDER
from spotyt.errors import DamagedFile, FileError
from spotyt.log import get_logger
from spotyt.models import Playlist
from spotyt.names import LIKED_SONGS
from spotyt.songs import load_songs
from spotyt.store import file_version

logger = get_logger("pipeline")

def find_files(folder, searched=True):
    """The JSON files in out/, newest first. searched: with videos, otherwise as exported"""
    out = folder / OUT_FOLDER
    files = [file for pattern in ("*.json", "liked_songs_*/liked_songs_*.json") for file in out.glob(pattern)
             if file.stem.endswith("-enriched") == searched]
    return sorted(files, key=lambda file: file.stat().st_mtime, reverse=True)

def latest_liked_songs(folder, names):
    """The name of the latest run of all liked songs, from any day. None if there is none. names: PlaylistNames"""
    files = [file for file in (folder / OUT_FOLDER).glob("liked_songs_*-enriched.json")
             if re.fullmatch(r"liked_songs_\d\d-\d\d-\d\d-enriched\.json", file.name)
             and names.owner(file.name.removesuffix("-enriched.json")) in (None, LIKED_SONGS)]
    return max(files, key=lambda file: file.stat().st_mtime).name.removesuffix("-enriched.json") if files else None

def open_playlist(path, folder, songs_folder=None):
    """See Pipeline.open_file()"""
    path = Path(path).expanduser().resolve()
    version = file_version(path)
    songs = load_songs(str(path))
    if not songs:
        raise FileError(f"No songs in {path}")
    result = Playlist(path.stem.removesuffix("-enriched"), folder, songs)
    if result.name in ("", ".", ".."):
        raise FileError(f"Please rename {path}: its songs can't get a folder with that name")
    if result.is_searched:
        result.custom_enriched_file, result.version = path, version
    elif path != result.export_file:
        result.custom_enriched_file = path.with_name(f"{result.name}-enriched.json")
    if not result.is_searched:
        result.version = file_version(result.enriched_file)
    if songs_folder:
        result.custom_songs_folder = Path(songs_folder).expanduser().resolve()
    return result

def read_export(playlist):
    """Fills in its songs as they were exported"""
    if not playlist.export_file.exists():
        raise FileError(f"{playlist.name} was not exported yet: there is no {playlist.export_file}")
    playlist.version = file_version(playlist.enriched_file)
    playlist.songs = load_songs(str(playlist.export_file))
    return playlist

def read_enriched(playlist):
    """
    Fills in its songs with their videos. Returns None if there is no usable earlier run.
    Raises DamagedFile if only some of its songs are unusable
    """
    if not playlist.enriched_file.exists():
        return None
    try:
        playlist.version = file_version(playlist.enriched_file)
        playlist.songs = load_songs(str(playlist.enriched_file))
    except DamagedFile as e:
        raise DamagedFile(f"{e}, or start again with --fresh") from e
    except FileError as e:
        if isinstance(e.__cause__, OSError):  # maybe it is fine, but can't be read now
            raise
        logger.warning(str(e))
    return playlist if playlist.is_searched else None

class EarlierRuns:
    """A part of Pipeline, which has the folder and the PlaylistFinder"""

    def load(self, playlist):
        """A playlist from an earlier run, to continue with search(), download() or push()"""
        name = self.name_of(playlist)
        return self._load_enriched(name) or self._load_export(name)

    def earlier_run(self, playlist):
        """What run() would continue. Returns None if there is no usable earlier run"""
        return self._load_enriched(self.name_of(playlist))

    def earlier_liked_songs(self):
        """What run_liked_songs() would continue: the latest run without a limit. Returns None if there is none"""
        name = latest_liked_songs(self.folder, self._finder.names)
        result = self._load_enriched(name) if name else None
        if result and self._finder.names.owner(result.name) != LIKED_SONGS:
            logger.warning(f"{result.name} was made by an earlier version. If its {len(result.songs)} songs are only a part "
                           "of your liked songs (--limit), start again with --fresh")
        return result

    def load_export(self, playlist):
        """Like load(), but without the videos, even if they were already searched"""
        return self._load_export(self.name_of(playlist))

    def _load_export(self, name):
        return read_export(Playlist(name, self.folder))

    def earlier_files(self, searched=True):
        """The JSON files in out/ for open_file(), newest first. searched: with videos, otherwise as exported"""
        return find_files(self.folder, searched)

    def open_file(self, path, songs_folder=None):
        """
        A playlist from any JSON file of the export or the search. The search saves its result next to it.
        songs_folder: where its MP3s are or should go. Default: the usual place
        """
        return open_playlist(path, self.folder, songs_folder)

    def _load_enriched(self, name):
        return read_enriched(Playlist(name, self.folder))
