"""Presets: several options under one name, for a certain player. Ready-made ones, and the user's own."""
import re

from spotyt.config import PRESETS_FILE
from spotyt.errors import DamagedFile, SpotytError
from spotyt.locks import locked
from spotyt.options import OPTIONS, as_text
from spotyt.store import load_tracks, save_tracks

# {option: its value as it is written in the command}. Only what isn't the default anyway
READY_MADE = {
    "jellyfin": {"file-names": "{albumartist}/{album} ({year})/{track} {title}", "lyrics-place": "both"},
    "mp3-player": {"volume": "file", "cover-max-width": "640"},
    "apple": {"lyrics": "plain"},
}
ABOUT = {
    "jellyfin": "For Jellyfin and similar servers: a folder for each album, and lyrics also in files next to the songs",
    "mp3-player": "For small players: all songs in one folder, smaller covers, and the volume is changed in the MP3s, because many can't use "
                  "volume tags. The MP3s without that change are kept in unedited/",
    "apple": "For Apple Music, which sorts by tags: all songs in one folder, and plain lyrics, because it would show the times as text",
}

def own_presets():
    """{name: {option: text}}. Raises FileError"""
    presets = load_tracks(str(PRESETS_FILE)) if PRESETS_FILE.exists() else {}
    if not isinstance(presets, dict) or not all(isinstance(texts, dict) and all(isinstance(text, str) for text in texts.values())
                                                for texts in presets.values()):
        raise DamagedFile(f"{PRESETS_FILE} is damaged. Repair or delete it")
    return presets

def preset_texts(name):
    """{option: text} of a preset. Raises ValueError if there is none with this name"""
    presets = own_presets() | READY_MADE
    if name not in presets:
        raise ValueError(f"There is no preset called {name}. There are: {', '.join(sorted(presets))}")
    return presets[name]

def preset_values(name):
    """{Option: value} of a preset, None for no preset. Raises ValueError if one of its options doesn't work"""
    texts, options = preset_texts(name) if name else {}, {option.name: option for option in OPTIONS}
    unknown = [option for option in texts if option not in options]
    if unknown:
        raise ValueError(f"The preset {name} has an option that doesn't exist: {unknown[0]}")
    try:
        return {options[option]: options[option].from_text(text) for option, text in texts.items()}
    except ValueError as e:
        raise ValueError(f"The preset {name} has a value that doesn't work: {e}") from e

def check_new_name(name):
    """Raises ValueError"""
    if name in READY_MADE:
        raise ValueError(f"{name} is a ready-made preset. Choose another name")
    if not re.fullmatch(r"\w[\w -]*", name):
        raise ValueError("The name of a preset can have letters, numbers, spaces, - and _")

def save_preset(name, values):
    """values: {Option: value}. Raises SpotytError if there is another one with this name, so that none is replaced by accident"""
    check_new_name(name)
    if not values:
        raise SpotytError("A preset needs at least one option")
    texts = {option.name: as_text(option, value) for option, value in values.items()}
    with locked(PRESETS_FILE, wait=10):
        presets = own_presets()
        if presets.get(name, texts) != texts:
            raise SpotytError(f"There is already another preset called {name}. Delete it first, or choose another name")
        save_tracks({**presets, name: texts}, str(PRESETS_FILE))

def delete_preset(name):
    """Only own ones. Playlists made with it stay as they are. Raises SpotytError if there is none with this name"""
    with locked(PRESETS_FILE, wait=10):
        presets = own_presets()
        if name not in presets:
            raise SpotytError(f"{name} is ready-made and can't be deleted" if name in READY_MADE else f"You have no preset called {name}")
        del presets[name]
        save_tracks(presets, str(PRESETS_FILE))
