import os
import pickle
from pathlib import Path
from dotenv import load_dotenv
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

# Import proper logging system
from spotyt.log import get_logger

# Initialize logger for this module
logger = get_logger("youtube_auth")

load_dotenv()

SCOPES = ["https://www.googleapis.com/auth/youtube"]

# The saved login, in the project folder
TOKEN_PATH = Path(__file__).resolve().parents[2] / "token.pickle"

def is_usable(creds):
    return bool(creds and creds.valid)

def connect_youtube():
    """Returns a YouTube API client. Uses the saved login if there is one, otherwise opens the browser"""
    logger.debug("Initializing YouTube Data API client")
    creds = _load_token()
    if not is_usable(creds):
        _refresh(creds)
        if not is_usable(creds):
            creds = _login()
        _save_token(creds)

    logger.debug("Building YouTube Data API v3 client")
    try:
        client = build("youtube", "v3", credentials=creds)
        logger.info("YouTube Data API client created successfully")
        return client
    except Exception as e:
        logger.error(f"Failed to create YouTube API client: {type(e).__name__}: {e}")
        raise

def _load_token():
    """Returns None if there is no saved login"""
    if not TOKEN_PATH.exists():
        logger.debug("No existing YouTube token found - will need OAuth authentication")
        return None

    logger.debug(f"Loading existing YouTube token from: {TOKEN_PATH}")
    try:
        with open(TOKEN_PATH, "rb") as token:
            creds = pickle.load(token)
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
        creds = flow.run_local_server(port=0)
        logger.info("YouTube OAuth authentication completed successfully")
        return creds
    except Exception as e:
        logger.error(f"YouTube OAuth flow failed: {type(e).__name__}: {e}")
        raise

def _get_client_config():
    settings = {name: os.getenv(name) for name in ["YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REDIRECT_URI"]}
    missing = ", ".join(name for name, value in settings.items() if not value)
    if missing:
        logger.error(f"Missing YouTube OAuth environment variables: {missing}")
        raise ValueError(f"Missing required YouTube OAuth config: {missing}")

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

def _save_token(creds):
    logger.debug(f"Saving YouTube token to: {TOKEN_PATH}")
    try:
        with open(TOKEN_PATH, "wb") as token:
            pickle.dump(creds, token)
        logger.info("YouTube token saved successfully")
    except Exception as e:
        logger.error(f"Failed to save YouTube token: {type(e).__name__}: {e}")
        logger.warning("Authentication will be required on next run")
