"""Looking after songs that are already there: checking, bigger covers, lyrics, the volume, more details, other tags and names."""
import os
from contextlib import nullcontext
from dataclasses import replace
from functools import partial

from spotyt.audio.artwork import replace_covers
from spotyt.audio.check import check_songs
from spotyt.audio.covers import SPOTIFY
from spotyt.audio.filenames import USUAL, assign_filenames, new_filenames
from spotyt.audio.lrclib import LyricsFinder
from spotyt.audio.lyrics import LyricsWriter, add_lyrics
from spotyt.audio.originals import with_original_albums
from spotyt.audio.rename import preview_names, rename_songs
from spotyt.audio.retag import retag_songs, undo_songs
from spotyt.audio.sound import SoundEditor, adjust_sound
from spotyt.audio.versions import earliest_years
from spotyt.earlier import read_export
from spotyt.errors import SpotytError
from spotyt.locks import locked
from spotyt.log import get_logger
from spotyt.names import LIKED_SONGS, is_for_liked_songs
from spotyt.remembered import earlier_settings, lasting_options, options_for_update, remembered_options, restore_options
from spotyt.settings import Files
from spotyt.spotify.details import add_details, copy_details, lacking_details
from spotyt.spotify.tracks import get_liked_songs, get_playlist_tracks
from spotyt.store import save_tracks
from spotyt.undo import UndoLog, changes_of, forget_update, last_update, old_cover

logger = get_logger("pipeline")

class Upkeep:
    """A part of Pipeline, which has the settings and the logins"""

    def check(self, playlist, on_progress=None):
        """
        Looks for broken songs, and for those with another length than on Spotify (max_length_difference of the search).
        Only looks, changes nothing. See check_songs() in audio/check.py for on_progress and the result
        """
        self._check_searched(playlist)
        most = self.search_settings.max_length_difference
        return check_songs(playlist.songs, self._paths(playlist), self.threads, most, on_progress)

    def update(self, playlist, preview=False, on_progress=None):
        """
        Gives songs that are already downloaded the tags that new ones get. The music and all other tags stay.
        A cover only changes if the song gets the original album, see original_album of Tags.
        preview: only look, change nothing. undo_update() takes it back.
        on_progress(done, total, song, result, changes) and the counts: {"changed", "same", "failed", "missing"}, see
        retag_songs() in audio/retag.py. changes: {tag: (values before, values after)}. on_other_options is asked first
        """
        self._check_searched(playlist)
        earlier, remembered = earlier_settings(playlist, "tags", self.tag_settings), remembered_options(playlist)
        with options_for_update(self, playlist, "tags", preview):
            years = earliest_years(playlist.songs) if self.tag_settings.earliest_year else None
            how = {"settings": self.tag_settings, "years": years, "earlier": earlier, "threads": self.threads, "on_progress": on_progress,
                   "covers": self.covers.changed(sources=(SPOTIFY,)) if SPOTIFY in self.covers.sources else None}
            with nullcontext() if preview else self._changing_songs(playlist), UndoLog(playlist, remembered) as log:
                return retag_songs(self._with_albums(playlist), self._paths(playlist), before_change=None if preview else log.note, **how)

    def undo_update(self, playlist, on_progress=None):
        """
        Takes back the last update(), also one that was stopped halfway. Again: the one before. Tags that were changed
        since then stay as they are. on_progress and the counts are those of update(). Raises SpotytError if there is none, or
        if no MP3 is in its place
        """
        self._check_searched(playlist)
        with self._changing_songs(playlist):
            last = last_update(playlist)
            if not last:
                raise SpotytError(f"There is no update of {playlist.name} to take back")
            file, options, changes = last
            counts = undo_songs(playlist.songs, self._paths(playlist), partial(changes_of, changes), partial(old_cover, file), self.threads, on_progress)
            if counts["missing"] and not (counts["changed"] or counts["same"] or counts["failed"]):
                raise SpotytError(f"No MP3 of {playlist.name} is in {playlist.songs_folder}, so nothing was taken back. It can be tried again")
            if not counts["failed"]:  # otherwise it can be tried again
                restore_options(playlist, options, "tags")
                forget_update(file)
        return counts

    def update_covers(self, playlist, on_progress=None):
        """
        Gives songs that are already downloaded a bigger cover, if there is one, and converts those that don't fit the settings
        of the CoverFinder. The music stays as it is.
        on_progress(done, total, song, result) and the counts: {"updated", "kept", "failed", "missing"}, see audio/artwork.py
        """
        self._check_searched(playlist)
        with lasting_options(self, playlist, "covers", ask=False), self._changing_songs(playlist):
            return replace_covers(self._with_albums(playlist), self._paths(playlist), self.covers, on_progress)

    def add_lyrics(self, playlist, again=False, on_progress=None):
        """
        Gives songs that are already downloaded lyrics, see Lyrics in settings.py. Lyrics that are there stay, unless they are from an
        earlier add_lyrics() and other ones are wanted now. With Lyrics(lyrics="off") it removes those. The music stays as it is.
        again: also asks for songs that had none last time. on_progress and the counts: see add_lyrics() in audio/lyrics.py
        """
        self._check_searched(playlist)
        songs, paths = playlist.songs, self._paths(playlist)
        with self._working_on(playlist), lasting_options(self, playlist, "lyrics", ask=False), self._changing_songs(playlist):
            writer = LyricsWriter(LyricsFinder(self.lyrics_settings), again)
            return add_lyrics(songs, paths, writer, on_progress, partial(save_tracks, songs, str(playlist.enriched_file)))

    def adjust_sound(self, playlist, preview=False, on_progress=None):
        """
        Gives songs that are already downloaded the volume and the end that new ones get, see Sound in settings.py. Songs that were changed
        before are made again from the unedited file. With Sound(volume="off") they are as they were.
        preview: only measure, change nothing. on_progress and the counts: see adjust_sound() in audio/sound.py. on_other_options is asked first,
        also about the quality if MP3s are converted
        """
        self._check_searched(playlist)
        also = ["quality"] * self.sound_settings.edits
        with options_for_update(self, playlist, "sound", preview, also), nullcontext() if preview else self._changing_songs(playlist):
            return adjust_sound(playlist.songs, self._paths(playlist), self._sound_editor(playlist), self.threads, preview, on_progress)

    def _sound_editor(self, playlist):
        return SoundEditor(self.sound_settings, self.download_settings.quality, playlist.songs_folder, playlist.unedited_folder)

    def rename(self, playlist, preview=False, on_progress=None):
        """
        Gives songs that are already downloaded the names and folders that new ones get, see Files in settings.py. Lyrics next to them and
        the unedited MP3s move as well. Never replaces a file. With Files() they are all in one folder again.
        preview: only look, change nothing. on_progress and the counts: see rename_songs() in audio/rename.py. on_other_options is asked first
        """
        self._check_searched(playlist)
        with options_for_update(self, playlist, "files", preview), nullcontext() if preview else self._working_on(playlist), \
                nullcontext() if preview else self._changing_songs(playlist):
            folder, songs, names = str(playlist.songs_folder), playlist.songs, self._names(playlist)
            new = new_filenames(self._with_albums(playlist, self._used_original_albums(playlist)), names, folder, self.file_settings.names)
            if preview:
                return preview_names(songs, names, new, on_progress)
            return rename_songs(songs, names, new, folder, playlist.unedited_folder, partial(save_tracks, songs, str(playlist.enriched_file)), on_progress)

    def _patterns(self, playlist):
        """The names songs can have: as they are wanted now, as they were the last time, and as they usually are"""
        known = remembered_options(playlist).get("file-names")
        try:
            known = Files(known or USUAL).names
        except ValueError:  # changed by hand
            known = USUAL
        return tuple(dict.fromkeys((self.file_settings.names, known, USUAL)))

    def _names(self, playlist):
        return assign_filenames(playlist.songs, str(playlist.songs_folder), self._patterns(playlist))

    def _paths(self, playlist):
        """The MP3 of each song"""
        return [os.path.join(playlist.songs_folder, f"{name}.mp3") for name in self._names(playlist)]

    def add_details(self, playlist):
        """
        Adds what the export saves today to a playlist of an earlier version: album artists, genres, totals, the date a song
        was added and so on, see spotify/details.py. Only what is missing. The music stays as it is.
        Returns how many songs still lack something, because Spotify doesn't answer or no longer has them
        """
        self._check_searched(playlist)
        tracks = [song["spotify"] for song in playlist.songs]
        with self._working_on(playlist):
            missing = add_details(self._spotify, tracks, self._listed(playlist), self.export_settings.pause)
            save_tracks(playlist.songs, str(playlist.enriched_file))
        if playlist.custom_enriched_file is None and playlist.export_file.exists():  # a new search starts with it
            exported = read_export(replace(playlist, songs=[])).songs
            copy_details(tracks, exported)
            save_tracks(exported, str(playlist.export_file))
        logger.info(f"✓ Saved the details of {len(tracks) - missing} of {len(tracks)} songs to {playlist.enriched_file}")
        return missing

    def without_details(self, playlist):
        """How many songs add_details() could add something to. Doesn't ask Spotify"""
        return lacking_details([song.get("spotify", song) for song in playlist.songs])

    def _with_albums(self, playlist, original=None):
        """original: instead of original_album of the tag settings"""
        use = self.tag_settings.original_album if original is None else original
        return with_original_albums(playlist.songs, self._names(playlist), str(playlist.songs_folder), use)

    def _used_original_albums(self, playlist):
        """If the tags have them, because names with an album have to fit the tags. None if it isn't known"""
        known = remembered_options(playlist).get("original-album")
        return known and known == "on"

    def _changing_songs(self, playlist):
        """Keeps other runs away from the MP3s"""
        return locked(playlist.songs_folder / "download")

    def _listed(self, playlist):
        """A function that reads the user's list again. None if it isn't known which one it was"""
        owner, tries = self._finder.names.owner(playlist.name), self.export_settings.tries
        if owner == LIKED_SONGS or is_for_liked_songs(playlist.name):
            return lambda: get_liked_songs(self._spotify, tries=tries)
        return (lambda: get_playlist_tracks(self._spotify, owner, tries)) if owner else None
