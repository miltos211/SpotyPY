"""Puts covers into MP3s."""
import os

from mutagen.id3 import APIC, ID3
from mutagen.mp3 import MP3

from spotyt.audio.covers import CoverFinder, make_cover
from spotyt.audio.files import COMPLETE, NO_COVER, assign_filenames, check_entry_file, detect_image_format, edit_copy, save_tags
from spotyt.audio.images import image_width
from spotyt.audio.originals import with_album_of
from spotyt.log import get_logger

logger = get_logger("artwork")

def _as_tagged(song, path):
    """The song with the album that is in its MP3, whose cover belongs to it"""
    return with_album_of(song, str(ID3(path).get("TALB", ""))) if song.get("albums") else song

def embed_art_from_enriched(enriched_entry, file_path, covers=None):
    """
    Finds the cover of a song and adds it to its MP3. covers: a CoverFinder with other sizes or sources.
    Returns { status: 200 } or { status: 400, error: str }
    """
    cover = (covers or CoverFinder()).find(_as_tagged(enriched_entry, file_path))
    if not cover:
        return { "status": 400, "error": "No cover found" }
    return embed_cover_art(file_path, cover.data, cover.mime_type)

def embed_cover_art(file_path, image_bytes, mime_type='image/jpeg'):
    """
    Embeds image_bytes into the given MP3 file as album artwork.
    Returns { status: 200 } or { status: 400, error: str }
    """
    try:
        # Validate inputs
        if not os.path.exists(file_path):
            return { "status": 400, "error": "MP3 file does not exist" }
        
        if not image_bytes or len(image_bytes) < 100 or not detect_image_format(image_bytes):
            return { "status": 400, "error": "Invalid image data" }
        
        return edit_copy(file_path, lambda copy: _add_cover(copy, image_bytes, mime_type))

    except Exception as e:
        return { "status": 400, "error": f"Failed to embed artwork: {str(e)}" }

def _add_cover(file_path, image_bytes, mime_type):
    """Replaces the cover and keeps all other tags"""
    audio = MP3(file_path, ID3=ID3)
    if audio.tags is None:
        audio.add_tags()
    audio.tags.delall('APIC')
    audio.tags.add(APIC(encoding=3, mime=mime_type, type=3, desc='Album Cover', data=image_bytes))  # 3: UTF-8, and front cover
    save_tags(audio.tags, file_path)
    return { "status": 200, "size": len(image_bytes), "mime_type": mime_type }

def replace_covers(songs, folder, covers=None, on_progress=None):
    """
    Replaces the covers of songs that are already there, if there is a bigger one, or if they have to be converted.
    on_progress(done, total, song, result) is called after each song. result: one of the words below.
    Returns how many: {"updated", "kept", "failed", "missing"}. kept: fine, or nothing better was found.
    failed: it still has no cover, or it couldn't be saved. missing: not downloaded
    """
    covers = covers or CoverFinder()
    counts = {"updated": 0, "kept": 0, "failed": 0, "missing": 0}
    for done, (song, name) in enumerate(zip(songs, assign_filenames(songs, folder)), 1):
        result = _update_cover(song, os.path.join(folder, f"{name}.mp3"), covers)
        counts[result] += 1
        if on_progress:
            on_progress(done, len(songs), song, result)
    return counts

def _better_cover(song, current, covers):
    """A bigger one, or the current one converted. None if there is nothing to do. current: the image, or b"" """
    width = image_width(current)
    if width < covers.enough:
        cover = covers.find(song)
        if cover and (not current or cover.width > width):
            return cover
    converted = covers.rules.apply(current) if current else current
    return make_cover(converted) if converted != current else None

def _update_cover(song, path, covers):
    status = check_entry_file(path, song)
    if status not in (COMPLETE, NO_COVER):
        return "missing"
    current = max((picture.data for picture in ID3(path).getall('APIC')), key=image_width, default=b"") if status == COMPLETE else b""
    cover = _better_cover(_as_tagged(song, path), current, covers)
    if not cover:
        return "kept" if status == COMPLETE else "failed"
    result = embed_cover_art(path, cover.data, cover.mime_type)
    if result["status"] != 200:
        logger.error(f"{os.path.basename(path)}: {result['error']}")
        return "failed"
    return "updated"
