"""The songs of a playlist, and the user's liked songs."""
import os
from datetime import datetime
from itertools import islice

from spotyt.config import OUT_FOLDER
from spotyt.errors import SpotifyError
from spotyt.log import get_logger
from spotyt.settings import Export
from spotyt.spotify.api import get_field, read_complete_list, read_items
from spotyt.spotify.utils import extract_playlist_id

logger = get_logger("spotify_tracks")

def get_playlist_tracks(sp, playlist_input, tries=Export.tries):
    """All songs of a playlist (URL or ID). tries: see read_complete_list(). Raises SpotifyError"""
    playlist_id = extract_playlist_id(playlist_input)
    if not playlist_id:
        raise SpotifyError("Invalid playlist input")

    logger.debug(f"Fetching tracks from playlist: playlist_id={playlist_id}")
    tracks = read_complete_list(sp.playlist_items, playlist_id, limit=100, what="songs", tries=tries, convert=_read_track, hints={
        404: f"Playlist not found: {playlist_id}",
        403: f"Access denied to playlist: {playlist_id} (may be private)"})
    logger.info(f"Successfully fetched {len(tracks)} tracks from Spotify playlist")
    return tracks

def get_liked_songs(sp, limit=None, tries=Export.tries):
    """The user's liked songs, newest first: all, or only the first ones. Raises SpotifyError"""
    logger.debug("Fetching liked songs from Spotify library")
    options = {"limit": 50, "what": "liked songs", "convert": _read_track,  # 50 is Spotify's maximum
               "hints": {403: "Access denied to liked songs - check 'user-library-read' scope"}}
    if limit:
        tracks = list(islice(read_items(sp.current_user_saved_tracks, **options), max(limit, 0)))
    else:
        tracks = read_complete_list(sp.current_user_saved_tracks, tries=tries, **options)
    logger.info(f"Successfully fetched {len(tracks)} liked songs from Spotify")
    return tracks

def _read_track(item):
    """Returns None for removed songs"""
    track = get_field(item, "item", "track") if item is not None else None
    return {**to_track(track), "added_at": item.get("added_at")} if track else None

def to_track(track):
    """The fields every later step depends on"""
    artists = _named(track.get("artists"))
    return {
        "name": track.get("name"),
        "artists": [artist["name"] for artist in artists],
        **_album_of(track.get("album") or {}),
        "explicit": track.get("explicit"),
        "track_number": track.get("track_number"),
        "disc_number": track.get("disc_number"),
        "duration_ms": track.get("duration_ms"),
        "spotify_url": (track.get("external_urls") or {}).get("spotify"),
        "id": track.get("id"),
        "isrc": (track.get("external_ids") or {}).get("isrc"),
        "artist_ids": [artist.get("id") for artist in artists]
    }

def _named(artists):
    return [artist for artist in artists or [] if artist.get("name")]

def _album_of(album):
    return {
        "album": album.get("name"),
        "release_date": album.get("release_date"),
        "cover_url": next((image["url"] for image in album.get("images") or [] if image.get("url")), None),  # the biggest is first
        "album_id": album.get("id"),
        "album_artists": [artist["name"] for artist in _named(album.get("artists"))],
        "album_type": album.get("album_type"),  # album, single or compilation
        "album_tracks": album.get("total_tracks")  # on all discs together
    }

def liked_songs_path(base_dir=OUT_FOLDER):
    """Returns (folder, file) for today's export: liked_songs_DD-MM-YY/liked_songs_DD-MM-YY.json"""
    name = f"liked_songs_{datetime.now().strftime('%d-%m-%y')}"
    folder = os.path.join(base_dir, name)
    return folder, os.path.join(folder, f"{name}.json")
