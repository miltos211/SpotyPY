"""YouTube login, only needed to create playlists."""
import os

from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from spotyt.config import YOUTUBE_LOGIN, load_env
from spotyt.errors import LoginError, YouTubeError
from spotyt.log import get_logger
from spotyt.logins import save_login

logger = get_logger("youtube_auth")

SCOPES = ["https://www.googleapis.com/auth/youtube"]

def is_usable(creds):
    return bool(creds and creds.valid)

def connect_youtube(login_file=None):
    """Returns a YouTube API client. Uses the saved login if there is one, otherwise opens the browser.
    login_file: where the login is saved. Default: in ~/.spotyt. Raises LoginError or YouTubeError"""
    logger.debug("Initializing YouTube Data API client")
    login_file = login_file or YOUTUBE_LOGIN
    creds = _load_token(login_file)
    if not is_usable(creds):
        _refresh(creds)
        if not is_usable(creds):
            creds = _login()
        _save_token(creds, login_file)

    logger.debug("Building YouTube Data API v3 client")
    try:
        client = build("youtube", "v3", credentials=creds)
        logger.info("YouTube Data API client created successfully")
        return client
    except Exception as e:
        raise YouTubeError(f"Failed to create YouTube API client: {type(e).__name__}: {e}") from e

def _load_token(login_file):
    """Returns None if there is no saved login"""
    if not login_file.exists():
        logger.debug("No existing YouTube token found - will need OAuth authentication")
        return None

    logger.debug(f"Loading existing YouTube token from: {login_file}")
    try:
        creds = Credentials.from_authorized_user_file(str(login_file), SCOPES)
        logger.debug("YouTube token loaded successfully")
        return creds
    except Exception as e:
        logger.error(f"Failed to load YouTube token: {type(e).__name__}: {e}")
        logger.warning("Will attempt fresh OAuth authentication")
        return None

def _refresh(creds):
    """Renews an expired login, if possible"""
    if not (creds and creds.expired and creds.refresh_token):
        return
    logger.info("Refreshing expired YouTube credentials")
    try:
        creds.refresh(Request())
        logger.info("YouTube credential refresh successful")
    except Exception as e:
        logger.error(f"YouTube credential refresh failed: {type(e).__name__}: {e}")
        logger.warning("Will attempt fresh OAuth authentication")

def _login():
    """Asks the user to log in, in the browser"""
    logger.info("Starting fresh YouTube OAuth authentication flow")
    config = _get_client_config()
    try:
        flow = InstalledAppFlow.from_client_config(config, SCOPES)
        logger.info("Starting local OAuth server for YouTube authentication...")
        creds = flow.run_local_server(port=0, authorization_prompt_message=None)  # which it would print
        logger.info("YouTube OAuth authentication completed successfully")
        return creds
    except Exception as e:
        raise LoginError(f"YouTube login failed: {type(e).__name__}: {e}") from e

def _get_client_config():
    load_env()
    settings = {name: os.getenv(name) for name in ["YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REDIRECT_URI"]}
    missing = ", ".join(name for name, value in settings.items() if not value)
    if missing:
        raise LoginError(f"Missing YouTube settings in .env: {missing}")

    logger.debug("Creating YouTube OAuth flow configuration")
    return {
        "installed": {
            "client_id": settings["YT_CLIENT_ID"],
            "client_secret": settings["YT_CLIENT_SECRET"],
            "redirect_uris": [settings["YT_REDIRECT_URI"]],
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token"
        }
    }

def _save_token(creds, login_file):
    logger.debug(f"Saving YouTube token to: {login_file}")
    try:
        save_login(login_file, creds.to_json())
        logger.info("YouTube token saved successfully")
    except Exception as e:
        logger.error(f"Failed to save YouTube token: {type(e).__name__}: {e}")
        logger.warning("Authentication will be required on next run")
