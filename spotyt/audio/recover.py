"""The cover of an MP3 when its album changes: the new one, and the old one to take it back."""
import hashlib
from io import BytesIO

from mutagen.id3 import APIC, ID3, TXXX

COVER = "APIC"
NEW_COVER = "SPOTYT_NEW_COVER"  # in the saved old covers: what they were replaced with

def _pictures(path):
    return ID3(path).getall(COVER)

def _checksum(pictures):
    return hashlib.sha256(b"".join(picture.data for picture in pictures)).hexdigest()

def add_cover_change(song, changes):
    """If the song got another of its albums, the cover changes with it. It is shown as the names of the albums"""
    if song.get("albums") and "TALB" in changes:
        changes[COVER] = changes["TALB"]

def new_pictures(song, covers):
    """Asks only Spotify, which has the covers of albums. An empty list if it doesn't answer"""
    cover = covers.find(song)
    return [APIC(encoding=3, mime=cover.mime_type, type=3, desc="Album Cover", data=cover.data)] if cover else []

def save_old(path, new):
    """The pictures of the MP3 as bytes, for load_old()"""
    saved, file = ID3(), BytesIO()
    for picture in _pictures(path):
        saved.add(picture)
    saved.add(TXXX(encoding=3, desc=NEW_COVER, text=_checksum(new)))
    saved.save(file)
    return file.getvalue()

def load_old(path, saved):
    """The pictures it had. None if there is nothing to take back, or if the cover was changed again since then"""
    if saved is None:
        return None
    old = ID3(BytesIO(saved))
    same = str(old[f"TXXX:{NEW_COVER}"]) == _checksum(_pictures(path))
    return old.getall(COVER) if same else None
