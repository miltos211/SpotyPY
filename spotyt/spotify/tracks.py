"""The songs of a playlist, and the user's liked songs."""
import json
import os
from datetime import datetime
from itertools import islice

from spotyt.log import get_logger
from spotyt.spotify.api import SpotifyError, read_pages
from spotyt.spotify.utils import extract_playlist_id

logger = get_logger("spotify_tracks")

def get_playlist_tracks(sp, playlist_input, export_path=None):
    """
    Retrieves all tracks from the given playlist (URL or ID).
    Optionally exports the results to a JSON file if export_path is provided.
    Returns { status: 200, tracks: [...] } or { status: 400, error: ... }
    """
    try:
        playlist_id = extract_playlist_id(playlist_input)
        if not playlist_id:
            return {"status": 400, "error": "Invalid playlist input"}

        logger.debug(f"Fetching tracks from playlist: playlist_id={playlist_id}")
        pages = read_pages(sp.playlist_items, playlist_id, limit=100, what="items", hints={
            404: f"Playlist not found: {playlist_id}",
            403: f"Access denied to playlist: {playlist_id} (may be private)"})
        tracks = list(_read_tracks(pages))
        logger.info(f"Successfully fetched {len(tracks)} tracks from Spotify playlist")

        if export_path:
            _write_json(tracks, export_path, "tracks")
        return {"status": 200, "tracks": tracks}
    except SpotifyError as e:
        return {"status": e.status, "error": str(e)}
    except Exception as e:
        logger.exception(f"Unexpected error in get_playlist_tracks: {e}")
        return {"status": 400, "error": str(e)}

def get_liked_songs(sp, export_path=None, test_limit=None):
    """
    Retrieves liked songs from the user's Spotify library, all or only the first test_limit.
    Optionally exports the results to a JSON file if export_path is provided.
    Returns { status: 200, tracks: [...] } or { status: 400, error: ... }
    """
    try:
        logger.debug("Fetching liked songs from Spotify library")
        pages = read_pages(sp.current_user_saved_tracks, limit=50, what="liked songs",  # 50 is Spotify's maximum
                           hints={403: "Access denied to liked songs - check 'user-library-read' scope"})
        tracks = list(islice(_read_tracks(pages), max(test_limit, 0) if test_limit else None))
        logger.info(f"Successfully fetched {len(tracks)} liked songs from Spotify")

        if export_path:
            _write_json(tracks, export_path, "liked songs")
        return {"status": 200, "tracks": tracks}
    except SpotifyError as e:
        return {"status": e.status, "error": str(e)}
    except Exception as e:
        logger.exception(f"Unexpected error in get_liked_songs: {e}")
        return {"status": 400, "error": str(e)}

def _read_tracks(pages):
    for items in pages:
        for item in items:
            track = item.get("track")
            if track:  # Empty for removed songs
                yield _to_track(track)

def _to_track(track):
    """The fields every later step depends on"""
    album = track.get("album", {})
    return {
        "name": track.get("name"),
        "artists": [artist["name"] for artist in track.get("artists", [])],
        "album": album.get("name"),
        "release_date": album.get("release_date"),
        "explicit": track.get("explicit"),
        "track_number": track.get("track_number"),
        "disc_number": track.get("disc_number"),
        "duration_ms": track.get("duration_ms"),
        "spotify_url": track.get("external_urls", {}).get("spotify"),
        "id": track.get("id"),
        "isrc": track.get("external_ids", {}).get("isrc")
    }

def _write_json(tracks, path, what):
    logger.debug(f"Exporting {what} to: {path}")
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(tracks, f, indent=2, ensure_ascii=False)
        logger.info(f"{what.capitalize()} exported successfully to {path}")
    except Exception as e:
        logger.error(f"Export failed: {type(e).__name__}: {e}")
        raise SpotifyError(400, f"Failed to export: {e}") from e

def liked_songs_path(base_dir="out"):
    """Returns (folder, file) for today's export: liked_songs_DD-MM-YY/liked_songs_DD-MM-YY.json"""
    name = f"liked_songs_{datetime.now().strftime('%d-%m-%y')}"
    folder = os.path.join(base_dir, name)
    return folder, os.path.join(folder, f"{name}.json")
