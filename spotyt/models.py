"""A playlist on its way from Spotify to YouTube, and where its files are."""
import re
from dataclasses import dataclass, field
from pathlib import Path

from spotyt.config import OUT_FOLDER, SONGS_FOLDER, UNEDITED_FOLDER

def clean_name(text):
    """The text as a file name. Returns "" if nothing usable is left"""
    name = re.sub(r'[<>:"/\\|?* _]+', "_", text)
    name = name.removeprefix("_").removesuffix("_")
    return "" if name in (".", "..") else name

@dataclass
class Playlist:
    """
    name: used for the files, see clean_name()
    folder: contains out/ and songs/
    songs: one dictionary per song. After the search, each one has "spotify", "youtube" and "download_state"
    custom_enriched_file, custom_songs_folder: used instead of the usual places, see Pipeline.open_file()
    version: of the enriched file when it was last looked at, to notice changes by another run. None: don't check
    """
    name: str
    folder: Path
    songs: list = field(default_factory=list, repr=False)
    custom_enriched_file: Path | None = None
    custom_songs_folder: Path | None = None
    version: tuple | None = field(default=None, repr=False, compare=False)

    @property
    def export_file(self):
        """The songs as they are on Spotify"""
        is_liked_songs = re.fullmatch(r"liked_songs_\d\d-\d\d-\d\d", self.name)
        return self.folder / OUT_FOLDER / (self.name if is_liked_songs else "") / f"{self.name}.json"

    @property
    def enriched_file(self):
        """The songs with their videos and download state"""
        return self.custom_enriched_file or self.folder / OUT_FOLDER / f"{self.name}-enriched.json"

    @property
    def songs_folder(self):
        return self.custom_songs_folder or self.folder / SONGS_FOLDER / self.name

    @property
    def unedited_folder(self):
        """The MP3s as they were before their sound was changed, see audio/sound.py"""
        place = self.custom_songs_folder.parent if self.custom_songs_folder else self.folder
        return place / UNEDITED_FOLDER / self.songs_folder.name

    @property
    def is_searched(self):
        return bool(self.songs) and all("spotify" in song for song in self.songs)
