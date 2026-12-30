"""Finds the playlist that the user means, and the name of its files."""
import re

from spotyt.errors import SpotifyError, SpotytError
from spotyt.models import Playlist
from spotyt.names import PlaylistNames, file_name
from spotyt.spotify.playlists import find_playlist
from spotyt.spotify.utils import extract_playlist_id

class PlaylistFinder:
    """
    The user can choose with a name (or a part of it), URL, ID, or number in the list of playlists.
    get_playlists: loads that list. Only called when it is needed
    """
    def __init__(self, folder, get_playlists):
        self.folder, self.get_playlists = folder, get_playlists
        self.names = PlaylistNames(folder)
        self.known = None

    def load_playlists(self):
        self.known = self.get_playlists()
        return self.known

    def _get_known(self):
        """The list that was loaded last, so that a number keeps its meaning"""
        return self.load_playlists() if self.known is None else self.known

    def by_number(self, text):
        """Returns None if it isn't the number of a playlist"""
        if not text.isdecimal():
            return None
        playlists = self._get_known()
        return playlists[int(text) - 1] if 1 <= int(text) <= len(playlists) else None

    def id_of(self, playlist):
        """The Spotify ID. Raises SpotifyError if there is no such playlist"""
        text = str(playlist).strip()
        playlist_id = extract_playlist_id(text)
        if text and not playlist_id:
            playlist_id = find_playlist(text, self._get_known()) or self.names.owner(text)
        if not playlist_id:
            raise SpotifyError(f"Playlist not found: {text}")
        return playlist_id

    def name_of(self, playlist):
        """The name of its files. Needs Spotify for a number, or if the name could belong to another playlist"""
        text = str(playlist).strip()
        if text.startswith("http"):
            # The playlist ID, so the same URL always gets the same files
            address = re.split(r"[?#]", text)[0].removesuffix("/")
            return f"playlist_{file_name(address.split('/')[-1])}"
        by_number = self.by_number(text)
        if by_number:
            return self._name_of_known(by_number)
        name = file_name(text) or f"playlist_{self.id_of(text)}"
        if self.names.typed(text) or name == text or not self.names.owner(name):
            return self.names.typed(text) or name
        return self.names.free_name(name, self.id_of(text))

    def _name_of_known(self, playlist):
        """For an entry of the list"""
        name = file_name(playlist["name"] or "") or f"playlist_{playlist['id']}"
        files = Playlist(name, self.folder)
        if not self.names.owner(name) and (files.export_file.exists() or files.enriched_file.exists()):
            same = [p for p in self._get_known() if file_name(p["name"] or "").lower() == name.lower()]
            if len(same) > 1:
                raise SpotytError(f"{name} was made by an earlier version, and {len(same)} of your playlists could be meant. "
                                  f"Use the URL to start again ({playlist['url']}), or choose the file in the menu to continue")
        return self.names.free_name(name, playlist["id"])

    def new_export(self, playlist):
        """Returns (name, Spotify ID) for an export. The same words can mean another playlist than last time"""
        playlist_id = self.id_of(playlist)
        return self.names.free_name(self.name_of(playlist), playlist_id), playlist_id

    def remember(self, name, playlist_id, playlist):
        text = str(playlist).strip()
        self.names.remember(name, playlist_id, typed=None if self.by_number(text) else text)
