"""Spotify login."""
import spotipy
from spotipy.oauth2 import SpotifyOAuth, SpotifyOauthError

from spotyt.config import OLD_SPOTIFY_LOGIN, SPOTIFY_LOGIN, load_env
from spotyt.errors import LoginError
from spotyt.log import get_logger
from spotyt.logins import private_folder, take_over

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

class BrowserLogin(SpotifyOAuth):
    """Only logs in with the browser. Spotipy would also ask in the terminal, where maybe nobody is"""
    def _get_auth_response_interactive(self, open_browser=False):
        raise LoginError("SPOTIPY_REDIRECT_URI has to be an address on this computer with a port, "
                         "for example http://127.0.0.1:8888/callback. It is now " + str(self.redirect_uri))

def connect_spotify(login_file=None):
    """
    login_file: where the login is saved. Default: in ~/.spotyt
    Returns a Spotify client. Opens the browser if there is no saved login, or if Spotify no longer accepts it.
    Raises LoginError
    """
    logger.debug("Initializing Spotify authentication")
    load_env()
    login_file = login_file or SPOTIFY_LOGIN
    try:
        if login_file == SPOTIFY_LOGIN:  # other places are for other programs, maybe with another account
            take_over(OLD_SPOTIFY_LOGIN, SPOTIFY_LOGIN)
        private_folder(login_file)
        login = BrowserLogin(scope=SCOPE, cache_path=str(login_file))
        _check_saved_login(login)
        sp = spotipy.Spotify(auth_manager=login)
        logger.info("Spotify authentication successful")
        return sp
    except LoginError:
        raise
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
