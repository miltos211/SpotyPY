"""The user's playlists."""
from spotyt.log import get_logger
from spotyt.spotify.api import SpotifyError, read_pages
from spotyt.spotify.utils import extract_playlist_id

logger = get_logger("spotify_playlists")

def get_playlists(sp):
    """
    Retrieves all playlists for the current user.
    Returns { status: 200, count: X, playlists: [...] } or { status: 400, error: ... }
    """
    try:
        logger.debug("Fetching user playlists from Spotify")
        pages = read_pages(sp.current_user_playlists, limit=50, what="playlists",
                           hints={401: "Spotify authentication failed - token may be expired"})
        playlists = [_to_playlist(item) for items in pages for item in items]
        logger.info(f"Successfully fetched {len(playlists)} playlists from Spotify")
        return {"status": 200, "count": len(playlists), "playlists": playlists}
    except SpotifyError as e:
        return {"status": e.status, "error": str(e)}
    except Exception as e:
        logger.exception(f"Unexpected error in get_playlists: {e}")
        return {"status": 400, "error": str(e)}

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
