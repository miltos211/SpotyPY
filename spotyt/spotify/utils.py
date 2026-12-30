# spotyt/spotify/utils.py

import re

def extract_playlist_id(playlist_input):
    """
    Extracts the playlist ID from a Spotify URL or URI, or returns it directly if it's already an ID.
    Long words in a playlist name are not IDs.
    """
    match = re.search(r"(?:playlist[/:]|^\s*)([a-zA-Z0-9]{22})(?=\s*$|[/?#&])", playlist_input)
    return match.group(1) if match else None
