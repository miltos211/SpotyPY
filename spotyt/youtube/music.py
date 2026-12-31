"""Searching YouTube Music. It has no quota, unlike the YouTube Data API."""
import os
import threading
import time
from typing import TYPE_CHECKING, Any, Dict, List

from spotyt.config import HEADERS_FILE
from spotyt.errors import YouTubeError
from spotyt.log import get_logger
from spotyt.settings import Search

if TYPE_CHECKING:  # loaded late, see Pipeline
    from ytmusicapi import YTMusic

logger = get_logger("music")

rate_limit_lock = threading.Lock()
last_request_time = 0
empty_in_a_row = 0  # searches for songs that found none

def connect_youtube_music() -> "YTMusic":
    """
    Connect to YouTube Music. Searching needs no login, but browser headers are used if they are there.

    Raises YouTubeError if YouTube Music can't be reached
    """
    from ytmusicapi import YTMusic

    if os.path.exists(HEADERS_FILE):
        try:
            yt = YTMusic(HEADERS_FILE)
            yt.get_home()
            logger.info(f"Using the YouTube Music login in {HEADERS_FILE}")
            return yt
        except Exception as e:
            logger.warning(f"The login in {HEADERS_FILE} doesn't work, searching without it: {e}")

    try:
        yt = YTMusic()
        yt.search("test", limit=1)
        logger.debug("Connected to YouTube Music without a login")
        return yt
    except Exception as e:
        raise YouTubeError(f"Can't reach YouTube Music: {e}") from e

def search_music(yt: "YTMusic", query: str, max_results: int = Search.candidates, pause: float = Search.pause,
                 warn_after_empty: int = Search.warn_after_empty) -> List[Dict[str, Any]]:
    """
    Search for songs, or for anything if there are none. pause: see _request(). warn_after_empty: see options.py.
    Raises YouTubeError if the search fails
    """
    try:
        # Songs are more accurate than videos
        results = _request(yt.search, query, pause, filter="songs", limit=max_results)
        _count_empty(results, warn_after_empty)
        if not results:
            logger.debug(f"No songs found for '{query}', trying general search")
            results = _request(yt.search, query, pause, limit=max_results)

        logger.debug(f"Found {len(results)} results for '{query}'")
        return results

    except Exception as e:
        if len(query) > 100:
            logger.warning(f"Search query very long ({len(query)} chars) - may cause API issues")
        if not query.strip():
            logger.warning("Empty search query provided")
        raise YouTubeError(f"YouTube Music search failed for '{query}': {type(e).__name__}: {e}") from e

def _count_empty(results, warn_after):
    """An outdated ytmusicapi can find nothing without any error. All threads count together"""
    global empty_in_a_row
    with rate_limit_lock:
        empty_in_a_row = 0 if results else empty_in_a_row + 1
        warn = empty_in_a_row and empty_in_a_row == warn_after
    if warn:
        logger.warning(f"{warn_after} searches in a row found no official song. If these aren't rare songs, YouTube Music probably changed "
                       "something. Stop and try: pip install -U ytmusicapi")

def search_videos(yt: "YTMusic", query: str, max_results: int = Search.candidates, pause: float = Search.pause) -> List[Dict[str, Any]]:
    """Search only for normal videos, which anyone can upload. Raises YouTubeError if the search fails"""
    return _search_only(yt, query, "videos", max_results, pause)

def search_isrc(yt: "YTMusic", isrc: str, pause: float = Search.pause) -> List[Dict[str, Any]]:
    """
    Search for one exact recording. It is the first result, or not there at all: then the results are unrelated songs.
    Raises YouTubeError if the search fails
    """
    return _search_only(yt, isrc, "songs", 1, pause)

def _search_only(yt, query, kind, max_results, pause):
    try:
        return _request(yt.search, query, pause, filter=kind, limit=max_results)
    except Exception as e:
        raise YouTubeError(f"YouTube Music search failed for '{query}': {type(e).__name__}: {e}") from e

def _request(func, query, pause=Search.pause, **options):
    """Call YouTube Music, at least pause seconds after the last call. All threads share the pause"""
    global last_request_time
    name = getattr(func, '__name__', str(func))

    with rate_limit_lock:
        wait = pause - (time.time() - last_request_time)
        if wait > 0:
            time.sleep(wait)
        last_request_time = time.time()

    logger.debug(f"YouTube Music API call: {name}('{query}')")
    try:
        return func(query, **options)
    except Exception as e:
        logger.error(f"YouTube Music API error in {name}: {type(e).__name__}: {e}")
        _explain_error(name, str(e))
        raise

def _explain_error(name, message):
    if "quota" in message.lower() or "429" in message:
        logger.error("YouTube Music API quota exceeded or rate limited")
        logger.warning("Consider increasing delays between requests")
    elif "auth" in message.lower() or "401" in message:
        logger.error("YouTube Music authentication failed - the login in headers_auth.json may be too old")
    elif "timeout" in message.lower():
        logger.warning(f"YouTube Music API timeout for {name} - network issue?")
    elif "403" in message:
        logger.error("YouTube Music API access forbidden - check authentication")
    else:
        logger.error(f"Unknown YouTube Music API error: {message}")
