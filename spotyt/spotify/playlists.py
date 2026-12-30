"""The user's playlists."""
from spotyt.errors import SpotifyError
from spotyt.log import get_logger
from spotyt.spotify.api import get_field, read_items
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
    if item is None:  # Spotify sometimes leaves a gap
        return None
    return {
        "name": item.get("name"),
        "id": item.get("id"),
        "tracks": (get_field(item, "items", "tracks") or {}).get("total", 0),
        "public": item.get("public"),
        "url": item["external_urls"]["spotify"],
        "owner": (item.get("owner") or {}).get("display_name"),
        "snapshot_id": item.get("snapshot_id")
    }

def find_playlist(text, playlists):
    """
    Find a playlist by index, URL, ID or name. A part of the name is enough if it fits only one.
    Returns its ID, or None. Raises SpotifyError if several fit
    """
    text = text.strip()

    if text.isdigit() and 1 <= int(text) <= len(playlists):
        return playlists[int(text) - 1]["id"]

    playlist_id = extract_playlist_id(text)
    if playlist_id:
        return playlist_id
    return _find_by_name(text, playlists)

def _find_by_name(text, playlists):
    """Exactly this name, then in any case, then a part of it"""
    for fits in (lambda name: name == text, lambda name: name.lower() == text.lower(), lambda name: text.lower() in name.lower()):
        found = [(number, playlist) for number, playlist in enumerate(playlists, 1) if fits(playlist["name"] or "")]
        if len(found) == 1:
            return found[0][1]["id"]
        if found:
            choices = ", ".join(f"{number}. {playlist['name']}" for number, playlist in found)
            raise SpotifyError(f"Several playlists fit '{text}'. Use the number or URL: {choices}")
    return None
