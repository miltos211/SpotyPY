"""
Where each part of the project lives. Tests ask for parts by role, so when files
move during the restructure only this file changes.
"""
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

IMPORT_PATHS = [ROOT]

MODULES = {
    # Pipeline steps
    "exporter": "spotyt.cli.export",
    "search": "spotyt.cli.search",
    "fetch": "spotyt.cli.download",
    "push": "spotyt.cli.push",
    # Library
    "pipeline": "spotyt.pipeline",
    "models": "spotyt.models",
    "spotify_auth": "spotyt.spotify.auth",
    "spotify_api": "spotyt.spotify.api",
    "spotify_playlists": "spotyt.spotify.playlists",
    "spotify_tracks": "spotyt.spotify.tracks",
    "spotify_utils": "spotyt.spotify.utils",
    "youtube_auth": "spotyt.youtube.auth",
    "youtube_playlists": "spotyt.youtube.playlists",
    "store": "spotyt.store",
    "botguard": "spotyt.download.botguard",
    "worker": "spotyt.download.worker",
    "pool": "spotyt.download.pool",
    "music": "spotyt.youtube.music",
    "matching": "spotyt.youtube.matching",
    "ytdlp": "spotyt.download.ytdlp",
    "tagger": "spotyt.audio.tagger",
    "artwork": "spotyt.audio.artwork",
    "songfiles": "spotyt.audio.files",
    "paths": "spotyt.cli.paths",
    "cli": "spotyt.cli.common",
    "command": "spotyt.cli.main",
    "log": "spotyt.log",
    "config": "spotyt.config",
    "errors": "spotyt.errors",
    # Tools
    "json_sync": "tools.json_sync",
    "json_sync_batch": "tools.json_sync_batch",
    "json_cleaner": "tools.json_cleaner",
}

# Commands users run
SCRIPTS = {
    "exporter": ROOT / "spoty_exporter_MK1.py",
    "search": ROOT / "yt_searchtMK1.py",
    "fetch": ROOT / "yt_FetchMK1.py",
    "push": ROOT / "yt_PushMK1.py",
}
START_SH = ROOT / "start.sh"
TOOLS = ROOT / "tools"
OLD_TOOLS = ROOT / ".debug"  # only forwards to TOOLS


def add_import_paths():
    for path in IMPORT_PATHS:
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))


def load(role):
    return importlib.import_module(MODULES[role])
