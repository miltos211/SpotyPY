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
    # Library
    "pipeline": "spotyt.pipeline",
    "models": "spotyt.models",
    "settings": "spotyt.settings",
    "options": "spotyt.options",
    "presets": "spotyt.presets",
    "remembered": "spotyt.remembered",
    "earlier": "spotyt.earlier",
    "upkeep": "spotyt.upkeep",
    "sync": "spotyt.sync",
    "undo": "spotyt.undo",
    "spotify_auth": "spotyt.spotify.auth",
    "spotify_api": "spotyt.spotify.api",
    "spotify_playlists": "spotyt.spotify.playlists",
    "spotify_tracks": "spotyt.spotify.tracks",
    "spotify_details": "spotyt.spotify.details",
    "finder": "spotyt.spotify.finder",
    "spotify_utils": "spotyt.spotify.utils",
    "youtube_auth": "spotyt.youtube.auth",
    "youtube_playlists": "spotyt.youtube.playlists",
    "store": "spotyt.store",
    "botguard": "spotyt.download.botguard",
    "pace": "spotyt.download.pace",
    "report": "spotyt.download.report",
    "process": "spotyt.download.process",
    "threads": "spotyt.threads",
    "worker": "spotyt.download.worker",
    "pool": "spotyt.download.pool",
    "music": "spotyt.youtube.music",
    "candidates": "spotyt.youtube.candidates",
    "sounds": "spotyt.youtube.sounds",
    "matching": "spotyt.youtube.matching",
    "ytdlp": "spotyt.download.ytdlp",
    "tags": "spotyt.audio.tags",
    "versions": "spotyt.audio.versions",
    "originals": "spotyt.audio.originals",
    "recover": "spotyt.audio.recover",
    "lrclib": "spotyt.audio.lrclib",
    "lyrics": "spotyt.audio.lyrics",
    "loudness": "spotyt.audio.loudness",
    "volume": "spotyt.audio.volume",
    "sound": "spotyt.audio.sound",
    "sponsorblock": "spotyt.audio.sponsorblock",
    "tagger": "spotyt.audio.tagger",
    "retag": "spotyt.audio.retag",
    "artwork": "spotyt.audio.artwork",
    "covers": "spotyt.audio.covers",
    "check": "spotyt.audio.check",
    "images": "spotyt.audio.images",
    "songfiles": "spotyt.audio.files",
    "filenames": "spotyt.audio.filenames",
    "rename": "spotyt.audio.rename",
    "cli": "spotyt.cli.common",
    "menu": "spotyt.cli.menu",
    "command": "spotyt.cli.main",
    "cli_options": "spotyt.cli.options",
    "cli_update": "spotyt.cli.update",
    "cli_sound": "spotyt.cli.sound",
    "logins": "spotyt.logins",
    "songs": "spotyt.songs",
    "recognize": "spotyt.recognize",
    "locks": "spotyt.locks",
    "names": "spotyt.names",
    "log": "spotyt.log",
    "config": "spotyt.config",
    "errors": "spotyt.errors",
    # Tools
    "json_sync": "tools.json_sync",
    "json_sync_batch": "tools.json_sync_batch",
    "json_cleaner": "tools.json_cleaner",
}

TOOLS = ROOT / "tools"


def add_import_paths():
    for path in IMPORT_PATHS:
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))


def load(role):
    return importlib.import_module(MODULES[role])
