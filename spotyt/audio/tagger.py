"""Writes the tags of a song into its MP3."""
import os
import re

from mutagen.id3 import ID3
from mutagen.mp3 import MP3

from spotyt.audio.files import edit_copy, save_tags
from spotyt.audio.tags import clean_string, song_frames
from spotyt.log import get_logger
from spotyt.settings import Tags

logger = get_logger("tagger")

# At the end of a video's title
VIDEO_NOTES = re.compile(r"\s*(?:[(\[](?:official\s+(?:music\s+)?video|lyrics?|lyric\s+video|hd|4k)[)\]]|[|-]\s*official\s+music\s+video)", re.IGNORECASE)

def extract_title_from_filename(filename):
    """Extract a reasonable title from filename as fallback"""
    name = os.path.splitext(filename)[0]
    name = re.sub(r"\s*\(feat\..*?\)|\s*\[.*?\]", "", name)
    return re.sub(r"\s*-\s*Official.*", "", name, flags=re.IGNORECASE).strip()

def clean_youtube_title(title):
    """Clean up YouTube title for better metadata"""
    return VIDEO_NOTES.sub("", title or "").strip()

def _title(song, file_path):
    """Spotify's. Otherwise the one of the video, or of the file"""
    snippet = (song.get("youtube") or {}).get("snippet") or {}
    return (clean_string(song["spotify"].get("name")) or clean_youtube_title(snippet.get("title"))
            or extract_title_from_filename(os.path.basename(file_path)) or "Unknown Title")

def tag_from_enriched(song, file_path, settings=Tags(), years=None):
    """
    Writes the tags of a new download. All others are removed, such as those of yt-dlp. years: see earliest_years()
    Returns {"status": 200} or {"status": 400, "error"}
    """
    try:
        frames = song_frames(song["spotify"], _title(song, file_path), settings, years)
        return edit_copy(file_path, lambda copy: _write_new(copy, frames))
    except Exception as e:
        logger.debug("Exception details:", exc_info=True)
        return _failed(f"Tagging failed: {e}")

def _failed(reason):
    logger.error(reason)
    return {"status": 400, "error": reason}

def _write_new(file_path, frames):
    if not os.path.exists(file_path):
        return _failed(f"File does not exist: {file_path}")
    if os.path.getsize(file_path) == 0:
        return _failed(f"File is empty: {file_path}")
    try:
        MP3(file_path, ID3=ID3).delete()
    except Exception as e:
        return _failed(f"Failed to load MP3: {e}")
    tags = ID3()
    for frame in frames.values():
        tags.add(frame)
    save_tags(tags, file_path)
    logger.debug(f"Tags saved to {file_path}: {', '.join(frames)}")
    return {"status": 200}
