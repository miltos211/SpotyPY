"""Spotify login."""
import spotipy
from spotipy.oauth2 import SpotifyOAuth, SpotifyOauthError

from spotyt.config import SPOTIFY_LOGIN, load_env
from spotyt.errors import LoginError
from spotyt.log import get_logger

logger = get_logger("spotify_auth")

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
    Returns a Spotify client. Opens the browser if there is no saved login, or if Spotify no longer accepts it.
    Raises LoginError
    """
    logger.debug("Initializing Spotify authentication")
    load_env()
    try:
        login = SpotifyOAuth(scope=SCOPE, cache_path=str(SPOTIFY_LOGIN))
        _check_saved_login(login)
        sp = spotipy.Spotify(auth_manager=login)
        logger.info("Spotify authentication successful")
        return sp
    except Exception as e:
        raise LoginError(f"Spotify authentication failed: {type(e).__name__}: {e}") from e

def _check_saved_login(login):
    try:
        login.validate_token(login.cache_handler.get_cached_token())  # Renews it if it is too old
    except SpotifyOauthError as e:
        if e.error != "invalid_grant":
            raise
        logger.warning("Spotify no longer accepts the saved login. Please log in again in the browser")
        login.get_access_token(as_dict=False, check_cache=False)
