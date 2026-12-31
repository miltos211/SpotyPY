"""Settings of the pipeline. Those for searching and downloading are in settings.py."""
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

PROJECT = Path(__file__).resolve().parents[1]

# Folders, inside the folder where the pipeline works
OUT_FOLDER = "out"
UNEDITED_FOLDER = "unedited"
SONGS_FOLDER = "songs"

# Logins, see logins.py
ENV_FILE = PROJECT / ".env"
SPOTIFY_LOGIN = Path.home() / ".spotyt" / "spotify.json"
YOUTUBE_LOGIN = Path.home() / ".spotyt" / "youtube.json"
PRESETS_FILE = Path.home() / ".spotyt" / "presets.json"  # the user's own, see presets.py
OLD_SPOTIFY_LOGIN = PROJECT / ".cache"  # of earlier versions
HEADERS_FILE = "headers_auth.json"  # YouTube Music, optional. Made with: ytmusicapi browser --file headers_auth.json

# Songs handled at the same time. 0 means one by one
DEFAULT_THREADS = 3
MAX_THREADS = 8

def load_env():
    """Reads the app settings from .env: in the current folder or above it, then in the project. Existing values win"""
    load_dotenv(find_dotenv(usecwd=True))
    load_dotenv(ENV_FILE)
