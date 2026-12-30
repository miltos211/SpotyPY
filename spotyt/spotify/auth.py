import os
from dotenv import load_dotenv
import spotipy
from spotipy.oauth2 import SpotifyOAuth

# Import proper logging system
from spotyt.errors import LoginError
from spotyt.log import get_logger

# Initialize logger for this module
logger = get_logger("spotify_auth")

# Load environment variables from .env
load_dotenv()

# Define all scopes you might need — easy to edit later
SCOPE = (
    "user-read-private "
    "user-read-email "
    "user-top-read "
    "user-read-recently-played "
    "playlist-read-private "
    "user-follow-read "
    "user-library-read"
)

def connect_spotify():
    """
    Returns an authenticated Spotify client using Spotipy.
    Will prompt the user the first time via browser.
    """
    logger.debug("Initializing Spotify authentication")
    try:
        sp = spotipy.Spotify(auth_manager=SpotifyOAuth(scope=SCOPE))
        logger.info("Spotify authentication successful")
        return sp
    except Exception as e:
        raise LoginError(f"Spotify authentication failed: {type(e).__name__}: {e}") from e
