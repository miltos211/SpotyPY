import math
import os
import re
import shutil
import subprocess
import time

from spotyt.download.botguard import bot_delay, is_bot_blocked
from spotyt.download.process import Stopped, run_command
from spotyt.errors import ToolMissing
from spotyt.log import get_logger
from spotyt.recognize import artist_share, is_similar, title_share
from spotyt.settings import Download

# Initialize logger for this module
logger = get_logger("download")

TOOLS = {"yt-dlp": 'pip install -U "yt-dlp[default]"', "ffmpeg": "https://ffmpeg.org", "node": "https://nodejs.org"}

TRY_LATER = 503  # the status if it failed, but not because of the song
NOT_THE_SONG = re.compile(
    r"name resolution|nodename nor servname|getaddrinfo|failed to resolve|no route to host|network is (unreachable|down)"
    r"|connection (refused|reset|aborted)|timed out|remote end closed|http error (429|5\d\d)|no space left", re.IGNORECASE)

def check_tools():
    """Raises ToolMissing. Without these every song would fail, and be skipped later"""
    missing = [f"{name} ({source})" for name, source in TOOLS.items() if not shutil.which(name)]
    if missing:
        raise ToolMissing(f"Not installed, but needed for downloads: {', '.join(missing)}")

def ensure_output_dir(path):
    """Create directory if it doesn't exist"""
    if not os.path.exists(path):
        os.makedirs(path, exist_ok=True)
        logger.info(f"Created directory: {path}")
    return path

def run_yt_dlp(video_url, output_dir, audio_format="mp3", custom_filename=None, 
                           thread_count=1, batch_failure_count=0, batch_attempt_count=0, 
                           song_failure_count=0, song_attempt_count=0, stop=None, settings=Download()):
    """Download audio from YouTube using yt-dlp
    
    Args:
        video_url: YouTube video URL
        output_dir: Directory to save the file
        audio_format: Audio format (default: mp3)
        custom_filename: Custom filename without extension (avoids race conditions in threaded downloads)
        The counts decide how long to wait after a bot check
        stop: Event that ends the download early
        settings: quality, speed and waits

    Returns {"status": 200, "path": ...} or {"status": 404, 500 or TRY_LATER, "error": ...}. Raises ToolMissing
    """
    check_tools()
    try:
        ensure_output_dir(output_dir)
        cmd = _build_command(video_url, output_dir, audio_format, custom_filename, settings)
        result = run_command(cmd, settings.timeout, stop)
        _log_output(result)

        if result.returncode == 0:
            return _find_download(output_dir, audio_format, custom_filename)

        logger.error(f"yt-dlp failed with return code {result.returncode}")
        logger.error(f"yt-dlp command: {' '.join(cmd)}")
        if is_bot_blocked(result.stderr):
            return _wait_after_bot_check(result.stderr, bot_delay(
                thread_count=thread_count,
                recent_failure_count=batch_failure_count,
                recent_attempt_count=batch_attempt_count,
                song_failures=song_failure_count,
                song_attempts=song_attempt_count
            ), stop)
        return _explain_failure(result.stderr)

    except Stopped:
        return {"status": 500, "error": "Stopped"}
    except subprocess.TimeoutExpired:
        logger.error(f"yt-dlp timeout after {settings.timeout:g} seconds for URL: {video_url}")
        return {"status": 500, "error": f"Download timeout ({settings.timeout:g} seconds)"}
    except Exception as e:
        logger.exception(f"Unexpected error in yt-dlp download: {str(e)}")
        logger.debug(f"Failed URL: {video_url}")
        logger.debug(f"Output directory: {output_dir}")
        return {"status": 500, "error": f"Unexpected error: {str(e)}"}

def _build_command(video_url, output_dir, audio_format, custom_filename, settings):
    # "%" has a meaning in yt-dlp's file names, "%%" is a normal one
    folder = output_dir.replace("%", "%%")
    name = custom_filename.replace("%", "%%") if custom_filename else "%(title)s"
    speed_limit = ["--limit-rate", f"{settings.speed_limit}M"] if settings.speed_limit is not None else []
    # A fixed filename prevents race conditions between threads. Without one, the YouTube title is used
    return [
        "yt-dlp",
        "-x",  # Extract audio only
        "--audio-format", audio_format,
        "--audio-quality", str(settings.quality),
        "--no-playlist",  # Only download single video
        "--ignore-errors",  # Continue on errors
        "--force-overwrites",  # Overwrite existing files to ensure metadata is updated
        "--sleep-interval", str(settings.sleep[0]),  # A random wait before the download (anti-bot)
        "--max-sleep-interval", str(settings.sleep[1]),
        *speed_limit,  # Appears more human
        "--concurrent-fragments", "2",  # Limit fragments per video (less aggressive)
        "--js-runtimes", "node",  # Use Node.js for JavaScript execution
        # No youtube extractor-args: yt-dlp's default clients work best. Forcing ios/android yields no
        # audio formats, and player_skip=configs crashes yt-dlp 2026.12.06.
        "--user-agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36",  # Current Chrome user agent
        "-o", os.path.join(folder, f"{name}.%(ext)s"),
        video_url
    ]

def _log_output(result):
    """Everything yt-dlp said goes to the debug log, known YouTube problems are always shown"""
    if result.stdout.strip():
        logger.debug(f"yt-dlp stdout: {result.stdout.strip()}")
    if result.stderr.strip():
        logger.debug(f"yt-dlp stderr: {result.stderr.strip()}")

    stderr = result.stderr.lower()
    if "some tv client https formats have been skipped as they are drm protected" in stderr:
        logger.info("YouTube DRM warning detected (TV client formats skipped)")
    if "some web client https formats have been skipped" in stderr:
        logger.info("YouTube web client format issues detected - may affect quality")
    if "youtube is forcing sabr streaming" in stderr:
        logger.info("YouTube SABR streaming detected - some formats may be unavailable")

def _find_download(output_dir, audio_format, custom_filename):
    if custom_filename:
        # Don't guess by similar names: that could be another song
        filename = f"{custom_filename}.{audio_format}"
        if not os.path.exists(os.path.join(output_dir, filename)):
            return {"status": 404, "error": f"Expected file {filename} not found after download"}
    else:
        # The newest file. Not safe with several threads
        audio_files = [f for f in os.listdir(output_dir) if f.endswith(f'.{audio_format}')]
        if not audio_files:
            return {"status": 404, "error": "No audio files found after download"}
        filename = max(audio_files, key=lambda f: os.path.getctime(os.path.join(output_dir, f)))

    return {"status": 200, "path": os.path.join(output_dir, filename), "message": "Download successful"}

def _wait_after_bot_check(stderr, delay, stop=None):
    logger.warning("YouTube bot detection triggered - applying smart delay")
    logger.info(f"Bot detection delay: {delay:.1f} seconds")
    for _ in range(math.ceil(delay)):  # in steps, so that it can be stopped
        if stop and stop.is_set():
            break
        time.sleep(1)
    return {
        "status": 500,
        "error": "DL_BOT_DETECTED",
        "delay_applied": delay,
        "retry_recommended": True,
        "stderr": stderr
    }

def _explain_failure(stderr):
    message = stderr.lower()
    if NOT_THE_SONG.search(message):
        logger.warning("No connection to YouTube, or no space left. The next run tries this song again")
        return {"status": TRY_LATER, "error": f"Connection or disk problem: {stderr}"}
    if "video unavailable" in message:
        logger.warning("Video unavailable detected")
        return {"status": 500, "error": f"Video unavailable: {stderr}"}
    if "the downloaded file is empty" in message:
        logger.warning("Empty file download - likely DRM or format extraction issue")
        return {"status": 500, "error": f"Empty file downloaded (DRM/format issue): {stderr}"}
    if "private video" in message or "this video is private" in message:
        logger.info("Video is private - expected failure")
        return {"status": 404, "error": f"Video is private: {stderr}"}
    logger.error(f"Unknown yt-dlp failure: {stderr}")
    return {"status": 500, "error": f"yt-dlp failed: {stderr}"}

def find_lyrics_video(song_name, artist_name, expected_duration=None, stop=None, timeout=Download.lyrics_timeout):
    """
    Search for a lyrics video on YouTube for the given song
    timeout: seconds for each search. Returns video ID if found, None otherwise
    """
    try:
        # Clean up search terms
        clean_song = re.sub(r'[^\w\s]', '', song_name)
        clean_artist = re.sub(r'[^\w\s]', '', artist_name)
        
        # Try different search variations
        search_queries = [
            f"{clean_artist} {clean_song} lyrics",
            f"{clean_artist} {clean_song} lyric video",
            f"{clean_song} {clean_artist} lyrics",
            f"{clean_song} lyrics {clean_artist}"
        ]
        
        for query in search_queries:
            if stop and stop.is_set():
                return None
            video_id = search_youtube_for_lyrics(query, song_name, artist_name, expected_duration, stop, timeout)
            if video_id:
                return video_id
                
        return None
        
    except Exception as e:
        logger.warning(f"Error finding lyrics video for '{song_name}' by '{artist_name}': {e}")
        return None

def search_youtube_for_lyrics(query, song_name, artist_name, expected_duration=None, stop=None, timeout=Download.lyrics_timeout):
    """Returns the ID of the first lyrics video of this song with about the expected length in seconds, or None"""
    search_cmd = [
        "yt-dlp",
        "--get-id",
        "--get-title",
        "--get-duration",
        f"ytsearch5:{query}",  # Search for top 5 results
        "--no-warnings"
    ]
    try:
        result = run_command(search_cmd, timeout, stop)
    except Exception as e:
        logger.warning(f"Error searching YouTube for query '{query}': {e}")
        return None

    if result.stderr.strip():
        logger.debug(f"yt-dlp search stderr: {result.stderr.strip()}")
    if result.returncode != 0:
        return None
    lines = result.stdout.strip().split('\n')  # title, ID, duration, title, ID, duration, ...
    for title, video_id, duration in zip(lines[0::3], lines[1::3], lines[2::3]):
        if _is_lyrics_video(title, song_name, artist_name) and _duration_fits(duration, expected_duration):
            return video_id
    return None

def _is_lyrics_video(title, song_name, artist_name):
    """The song and the artist have to be in the title. One of them can be in another alphabet, which can't be compared"""
    same_song = is_similar(title_share(song_name, title), song_name, title)
    same_artist = is_similar(artist_share(artist_name.split(", "), title), artist_name, title)
    return "lyric" in title.lower() and False not in (same_song, same_artist) and True in (same_song, same_artist)

def _duration_fits(duration, expected):
    """Also if one of them is unknown"""
    if not expected or not duration:
        return True
    seconds = parse_duration(duration)
    return seconds is not None and abs(seconds - expected) <= 30

def parse_duration(duration_str):
    """
    Parse duration string (like "45", "3:45" or "1:23:45") to seconds
    """
    try:
        parts = [int(part) for part in duration_str.split(':')]
    except (AttributeError, ValueError):
        return None
    if len(parts) > 3:
        return None
    return sum(part * 60 ** power for power, part in enumerate(reversed(parts)))
