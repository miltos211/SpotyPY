"""The user's playlists."""
from spotyt.log import get_logger
from spotyt.spotify.api import read_items
from spotyt.spotify.utils import extract_playlist_id

logger = get_logger("spotify_playlists")

def get_playlists(sp):
    """All playlists of the user. Raises SpotifyError"""
    logger.debug("Fetching user playlists from Spotify")
    playlists = list(read_items(
        sp.current_user_playlists, limit=50, what="playlists", convert=_to_playlist,
        hints={401: "Spotify authentication failed - token may be expired"}))
    logger.info(f"Successfully fetched {len(playlists)} playlists from Spotify")
    return playlists

def _to_playlist(item):
    return {
        "name": item.get("name"),
        "id": item.get("id"),
        "tracks": item["tracks"]["total"],
        "public": item.get("public"),
        "url": item["external_urls"]["spotify"],
        "owner": item.get("owner", {}).get("display_name"),
        "snapshot_id": item.get("snapshot_id")
    }

def find_playlist(text, playlists):
    """Find a playlist by index, URL, ID or part of its name. Returns its ID, or None"""
    text = text.strip()

    if text.isdigit() and 1 <= int(text) <= len(playlists):
        return playlists[int(text) - 1]["id"]

    playlist_id = extract_playlist_id(text)
    if playlist_id:
        return playlist_id

    for playlist in playlists:
        if text.lower() in playlist["name"].lower():
            return playlist["id"]
    return None
