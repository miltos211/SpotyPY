"""Gets the songs that were added on Spotify since an earlier run."""
from dataclasses import replace

from spotyt.earlier import read_export
from spotyt.errors import SpotytError
from spotyt.log import get_logger
from spotyt.names import is_for_liked_songs
from spotyt.recognize import recording_id
from spotyt.remembered import lasting_options
from spotyt.spotify.details import add_details
from spotyt.store import save_tracks

logger = get_logger("pipeline")

def _key(track):
    return track.get("id") or recording_id(track)

def find_new(tracks, listed):
    """
    The songs of listed that aren't in tracks. Spotify sometimes gives a song another ID: it isn't new if the same
    recording has lost its old one
    """
    known, still_there = {_key(track) for track in tracks}, {_key(track) for track in listed}
    renamed = {recording_id(track) for track in tracks if _key(track) not in still_there}
    new = {_key(track): track for track in listed if _key(track) not in known and recording_id(track) not in renamed}
    return list(new.values())

def insert_new(songs, new, listed):
    """
    The songs with the new ones where Spotify has them: each one before the song that follows it there. What was there keeps its order.
    new: {key: song}, listed: the tracks as they are on Spotify
    """
    places, waiting = {}, []
    known = {_key(song.get("spotify", song)) for song in songs}
    for key in dict.fromkeys(map(_key, listed)):
        if key in new:
            waiting.append(new[key])
        elif key in known:
            places[key], waiting = waiting, []
    result = []
    for song in songs:
        result += [*places.pop(_key(song.get("spotify", song)), []), song]
    return result + waiting

class Sync:
    """A part of Pipeline, which has the steps and the settings"""

    def sync(self, playlist):
        """
        Adds the songs that are new on Spotify to an earlier run, and downloads what is missing. Everything that is there
        stays, also songs that are no longer on Spotify. Without an earlier run it is the same as run(), and so is the result
        """
        earlier = self.earlier_run(playlist)
        return self._sync(earlier) if earlier else self.run(playlist)

    def sync_liked_songs(self):
        """Like sync(), for the latest run of the liked songs"""
        earlier = self.earlier_liked_songs()
        return self._sync(earlier) if earlier else self.run_liked_songs()

    def new_songs(self, playlist):
        """What sync() would add to this Playlist of an earlier run: a list with Spotify's data of each song. Changes nothing"""
        return self._read_new(playlist)[0]

    def _read_new(self, playlist):
        """Returns (the new songs, all songs as they are on Spotify)"""
        self._check_searched(playlist)
        read = self._listed(playlist)
        if not read or (is_for_liked_songs(playlist.name) and "_first_" in playlist.name.lower()):
            raise SpotytError(f"It isn't known which songs on Spotify belong to {playlist.name}. To get new ones: spotyt run --fresh")
        listed = read()
        return find_new([song["spotify"] for song in playlist.songs], listed), listed

    def _sync(self, playlist):
        new, listed = self._read_new(playlist)
        logger.info(f"{len(new)} new songs on Spotify, {len(playlist.songs)} in {playlist.enriched_file}")
        with lasting_options(self, playlist, "search", "download", "tags", "covers", "lyrics", "sound", "files"):  # asks before the search, not after it
            if new:
                self._add_songs(playlist, new, listed)
            return playlist, self.download(playlist)

    def _add_songs(self, playlist, new, listed):
        if self.export_settings.details:
            add_details(self._spotify, new, pause=self.export_settings.pause)
        with self._working_on(playlist):
            found = {_key(song["spotify"]): song for song in self._match(new)}
            songs = insert_new(playlist.songs, found, listed)
            save_tracks(songs, str(playlist.enriched_file))
            playlist.songs = songs
        if playlist.custom_enriched_file is None and playlist.export_file.exists():  # a new search starts with it
            exported = read_export(replace(playlist, songs=[])).songs
            missing = {_key(track): track for track in find_new(exported, new)}
            save_tracks(insert_new(exported, missing, listed), str(playlist.export_file))
