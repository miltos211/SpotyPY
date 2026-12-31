"""The whole pipeline: every step, and which files it uses. Raises SpotytError."""
import os
from contextlib import contextmanager
from dataclasses import replace
from functools import cached_property
from pathlib import Path

from spotyt.audio.artwork import replace_covers
from spotyt.audio.check import check_songs
from spotyt.audio.covers import CoverFinder
from spotyt.config import DEFAULT_THREADS, MAX_THREADS
from spotyt.download.pool import download_sequential, download_threaded
from spotyt.earlier import find_files, latest_liked_songs, open_playlist, read_enriched, read_export
from spotyt.errors import DamagedFile, FileError, SpotytError, YouTubeError
from spotyt.locks import locked
from spotyt.log import get_logger
from spotyt.models import Playlist
from spotyt.names import LIKED_SONGS
from spotyt.remembered import lasting_options
from spotyt.settings import Download, Export, Search
from spotyt.spotify.finder import PlaylistFinder
from spotyt.spotify.playlists import get_playlists
from spotyt.spotify.tracks import get_liked_songs, get_playlist_tracks, liked_songs_path
from spotyt.store import file_version, remove_temp_files, save_tracks
from spotyt.youtube.matching import (keep_earlier, match_sequential, match_threaded, search_again, update_videos,
                                     without_video)
from spotyt.youtube.playlists import add_videos, create_playlist, get_video_ids

logger = get_logger("pipeline")

class Pipeline:
    """
    Logs in when a step first needs it. A playlist is chosen by its name (or a part of it), URL, ID,
    or number in playlists(). The files are named after what was asked for, so ask the same way to continue.

    output_dir: gets the folders out/ and songs/
    threads: songs handled at the same time, 0 means one by one
    search: other settings for the search, such as Search(length_difference=10)
    export: other settings for reading Spotify's lists, such as Export(tries=1)
    download: other settings for the downloads, such as Download(quality="192K")
    covers: a CoverFinder with other sizes or sources, such as CoverFinder(sizes=(300,))
    login_folder: where the Spotify and YouTube logins are saved. Default: ~/.spotyt
    on_other_options(playlist, changes): called if the playlist has songs made with other options, see remembered.py. Returns
        "new" (only new songs get the new ones), "same" (use the earlier ones) or "stop". Without it: "new", with a warning
    """
    def __init__(self, output_dir=".", threads=DEFAULT_THREADS, covers=None, search=None, download=None, login_folder=None,
                 on_other_options=None, export=None):
        if not 0 <= threads <= MAX_THREADS:
            raise ValueError(f"threads must be between 0 and {MAX_THREADS}")
        self.folder = Path(output_dir).expanduser().resolve()
        self.threads = threads
        self.covers = covers or CoverFinder()
        self.export_settings, self.search_settings, self.download_settings = export or Export(), search or Search(), download or Download()
        self.login_folder = Path(login_folder).expanduser().resolve() if login_folder else None
        self.on_other_options = on_other_options
        self._finder = PlaylistFinder(self.folder, lambda: get_playlists(self._spotify))

    # Loaded when they are needed: the libraries of Spotify and Google take longer to start than everything else together

    @cached_property
    def _spotify(self):
        from spotyt.spotify.auth import connect_spotify
        return connect_spotify(self._login_file("spotify.json"))

    @cached_property
    def _youtube_music(self):
        from spotyt.youtube.music import connect_youtube_music
        return connect_youtube_music()

    @cached_property
    def _youtube(self):
        from spotyt.youtube.auth import connect_youtube
        return connect_youtube(self._login_file("youtube.json"))

    def _login_file(self, name):
        """None for the usual place"""
        return self.login_folder and self.login_folder / name

    # Everything at once

    def run(self, playlist, fresh=False):
        """
        Export, search and download. Continues an earlier run if there is one, without songs added to Spotify
        since then. fresh: export and search again. Songs already downloaded are always kept.
        Returns the Playlist and the counts of download()
        """
        if fresh:  # asks before the search, not after it
            with lasting_options(self, Playlist(self.name_of(playlist), self.folder), "download", "covers"):
                return self._run(None, lambda: self.export(playlist))
        return self._run(self.earlier_run(playlist), lambda: self.export(playlist))

    def run_liked_songs(self, limit=None, fresh=False):
        """Like run(). Continues the latest run from any day, unless there is a limit"""
        earlier = None if fresh or limit else self.earlier_liked_songs()
        return self._run(earlier, lambda: self.export_liked_songs(limit))

    def _run(self, earlier, export):
        if earlier:
            logger.info(f"Continuing {earlier.enriched_file} ({len(earlier.songs)} songs)")
        playlist = earlier or self.search(export())
        return playlist, self.download(playlist)

    # The steps

    def playlists(self):
        """The user's playlists, each with name, id, tracks (how many), url, ..."""
        return self._finder.load_playlists()

    def name_of(self, playlist):
        """The name its files have. Needs Spotify for a number, or if the name could belong to another playlist"""
        return self._finder.name_of(playlist)

    def export(self, playlist):
        """Step 1: save the songs of a Spotify playlist. Returns a Playlist"""
        with self._finder.new_export(playlist) as (name, playlist_id):
            return self._save_export(Playlist(name, self.folder), get_playlist_tracks(self._spotify, playlist_id, self.export_settings.tries))

    def export_liked_songs(self, limit=None):
        """Step 1 for the liked songs, newest first. limit: only the first ones, in files of their own"""
        name = os.path.basename(liked_songs_path()[0]) + (f"_first_{limit}" if limit else "")
        if self._finder.names.owner(name) not in (None, LIKED_SONGS):
            raise SpotytError(f"The files called {name} belong to a playlist with that name. Move or rename them first")
        result = self._save_export(Playlist(name, self.folder), get_liked_songs(self._spotify, limit, self.export_settings.tries))
        if not limit:
            self._finder.names.remember(name, LIKED_SONGS)
        return result

    def search(self, playlist):
        """
        Step 2: find the YouTube video of each song. Starts with a new download state.
        If some searches fail, those songs keep what an earlier search found, and download() tries them again.
        Raises YouTubeError if every search fails. The earlier files stay as they were
        """
        if not playlist.songs:
            raise SpotytError(f"No songs in {playlist.name}")
        tracks = [song.get("spotify", song) for song in playlist.songs]
        with self._working_on(playlist), lasting_options(self, playlist, "search", ask=False):
            songs = self._match(tracks)
            if all(song.get("search_failed") for song in songs):
                raise YouTubeError("YouTube Music answered none of the searches. Nothing was changed, try again later")
            keep_earlier(songs, self._earlier_songs(playlist))
            save_tracks(songs, str(playlist.enriched_file))
        playlist.songs = songs
        logger.info(f"✓ Found videos for {len(get_video_ids(songs))} of {len(songs)} songs, saved to {playlist.enriched_file}")
        return playlist

    def search_missing(self, playlist):
        """
        Search only the songs without a video again. The others and all download states stay as they are.
        Returns the songs that have a video now. Raises YouTubeError if YouTube Music can't be reached
        """
        self._check_searched(playlist)
        missing = without_video(playlist.songs)
        with lasting_options(self, playlist, *["search"] * bool(missing)), self._working_on(playlist):
            if missing:
                update_videos(missing, self._match)
                save_tracks(playlist.songs, str(playlist.enriched_file))
        found = len(missing) - len(without_video(missing))
        logger.info(f"✓ Found videos for {found} of {len(missing)} missing songs, saved to {playlist.enriched_file}")
        return [song for song in missing if song["youtube"]]

    def download(self, playlist, on_progress=None):
        """
        Step 3: download the songs that are missing. One failed song doesn't stop the others.
        on_progress(done, total, song, result) is called when a song is finished, with its tags and artwork.
        result: one of the words below. Returns how many: {"success", "failed", "skipped", "unavailable", "metadata_failed"}. skipped: already there.
        unavailable: no video was found, or it failed too often. Raises ToolMissing without yt-dlp, ffmpeg or Node.js
        """
        self._check_searched(playlist)
        try:
            playlist.songs_folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise FileError(f"Failed to create the songs folder: {e}") from e
        groups = ["download", "covers"] + ["search"] * any(song.get("search_failed") for song in playlist.songs)
        with lasting_options(self, playlist, *groups), self._working_on(playlist), locked(playlist.songs_folder / "download"):
            target = {"output_dir": str(playlist.songs_folder), "json_path": str(playlist.enriched_file),
                      "on_progress": on_progress, "covers": self.covers, "settings": self.download_settings}
            search_again(playlist.songs, self._match)
            if self.threads:
                return download_threaded(playlist.songs, max_workers=self.threads, **target)
            return download_sequential(playlist.songs, **target)

    def update_covers(self, playlist, on_progress=None):
        """
        Gives songs that are already downloaded a bigger cover, if there is one. The music stays as it is.
        on_progress(done, total, song, result) and the counts: {"updated", "kept", "failed", "missing"}, see audio/artwork.py
        """
        with lasting_options(self, playlist, "covers", ask=False), locked(playlist.songs_folder / "download"):
            return replace_covers(playlist.songs, str(playlist.songs_folder), self.covers, on_progress)

    def check(self, playlist, on_progress=None):
        """
        Looks for broken songs, and for those with another length than on Spotify (max_length_difference of the search).
        Only looks, changes nothing. See check_songs() in audio/check.py for on_progress and the result
        """
        most = self.search_settings.max_length_difference
        return check_songs(playlist.songs, str(playlist.songs_folder), self.threads, most, on_progress)

    def push(self, playlist, privacy="private", title=None):
        """
        Step 4: create a playlist on YouTube. privacy: private, unlisted or public.
        Returns {"url", "added", "failed", "left", "unmatched"}. left: videos that didn't fit in today's quota.
        unmatched: songs without a video. Together that is every song
        """
        self._check_searched(playlist)
        video_ids = get_video_ids(playlist.songs)
        if not video_ids:
            raise SpotytError(f"No videos were found for {playlist.name}")
        playlist_id = create_playlist(self._youtube, title or playlist.name, privacy)
        url = f"https://www.youtube.com/playlist?list={playlist_id}"
        logger.info(f"✓ Playlist created: {url}")
        added, left = add_videos(self._youtube, playlist_id, video_ids)
        return {"url": url, "added": added, "failed": len(video_ids) - added - left, "left": left,
                "unmatched": len(playlist.songs) - len(video_ids)}

    # Earlier runs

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

    # Helpers

    @contextmanager
    def _working_on(self, playlist):
        """Keeps other runs away from the enriched file. Raises FileError if one is busy with it, or changed it"""
        with locked(playlist.enriched_file):
            remove_temp_files(playlist.enriched_file)
            current = file_version(playlist.enriched_file)
            if playlist.version is not None and playlist.version != current:
                raise FileError(f"Another run changed {playlist.enriched_file}. Load it again to continue")
            try:
                yield
            finally:
                playlist.version = file_version(playlist.enriched_file)

    def _earlier_songs(self, playlist):
        """What the enriched file has now"""
        try:
            earlier = read_enriched(replace(playlist, songs=[]))
        except DamagedFile as e:
            logger.warning(str(e))
            return []
        return earlier.songs if earlier else []

    def _match(self, tracks):
        if self.threads:
            return match_threaded(tracks, self._youtube_music, self.threads, self.search_settings)
        return match_sequential(tracks, self._youtube_music, self.search_settings)

    def _save_export(self, playlist, tracks):
        with locked(playlist.enriched_file):
            save_tracks(tracks, str(playlist.export_file))
            playlist.version = file_version(playlist.enriched_file)
        playlist.songs = tracks
        logger.info(f"✓ Exported {len(tracks)} songs to {playlist.export_file}")
        return playlist

    def _check_searched(self, playlist):
        if not playlist.is_searched:
            raise SpotytError(f"No videos in {playlist.name} yet: run the search first")
