"""Searching YouTube Music. It has no quota, unlike the YouTube Data API."""
import os
import threading
import time
from typing import Any, Dict, List, Optional

from ytmusicapi import YTMusic

from spotyt.log import get_logger

logger = get_logger("music")

# Rate limiting for YouTube Music API
rate_limit_lock = threading.Lock()
last_request_time = 0

# Optional login, made with: ytmusicapi browser --file headers_auth.json
HEADERS_FILE = "headers_auth.json"

def rate_limited_request(func, *args, **kwargs):
    """Execute a function with rate limiting and comprehensive logging"""
    global last_request_time
    
    # Log the API call details
    func_name = getattr(func, '__name__', str(func))
    query_info = args[0] if args else 'unknown'
    
    # Truncate long queries for cleaner logs
    if isinstance(query_info, str) and len(query_info) > 50:
        query_display = query_info[:47] + "..."
    else:
        query_display = query_info
    
    logger.debug(f"YouTube Music API call: {func_name}(query='{query_display}')")
    
    with rate_limit_lock:
        current_time = time.time()
        time_since_last = current_time - last_request_time
        
        # Ensure minimum 0.1 second delay between requests
        if time_since_last < 0.1:
            sleep_time = 0.1 - time_since_last
            logger.debug(f"Rate limiting: sleeping {sleep_time:.3f}s")
            time.sleep(sleep_time)
        
        last_request_time = time.time()
    
    try:
        result = func(*args, **kwargs)
        
        # Log successful result
        if isinstance(result, list):
            logger.debug(f"YouTube Music API success: {func_name} returned {len(result)} results")
        elif isinstance(result, dict):
            logger.debug(f"YouTube Music API success: {func_name} returned data")
        else:
            logger.debug(f"YouTube Music API success: {func_name} completed")
            
        return result
        
    except Exception as e:
        error_type = type(e).__name__
        error_msg = str(e)
        
        logger.error(f"YouTube Music API error in {func_name}: {error_type}: {error_msg}")
        
        # Check for specific ytmusicapi error patterns
        if "quota" in error_msg.lower() or "429" in error_msg:
            logger.error("YouTube Music API quota exceeded or rate limited")
            logger.warning("Consider increasing delays between requests")
        elif "auth" in error_msg.lower() or "401" in error_msg:
            logger.error("YouTube Music authentication failed - the login in headers_auth.json may be too old")
        elif "timeout" in error_msg.lower():
            logger.warning(f"YouTube Music API timeout for {func_name} - network issue?")
        elif "403" in error_msg:
            logger.error("YouTube Music API access forbidden - check authentication")
        else:
            logger.error(f"Unknown YouTube Music API error: {error_msg}")
            
        raise

def setup_ytmusic() -> Optional[YTMusic]:
    """
    Connect to YouTube Music. Searching needs no login, but browser headers are used if they are there.

    Returns None if YouTube Music can't be reached
    """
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
        logger.error(f"Can't reach YouTube Music: {e}")
        return None

def search_youtube_music(yt: YTMusic, query: str, max_results: int = 5) -> List[Dict[str, Any]]:
    """Search YouTube Music for a query (thread-safe with rate limiting)"""
    try:
        logger.debug(f"Searching YouTube Music: '{query}'")
        
        # Search with filter for songs (more accurate than videos) - rate limited
        results = rate_limited_request(yt.search, query, filter="songs", limit=max_results)
        
        if not results:
            # Fallback to general search if no songs found - rate limited
            logger.debug(f"No songs found for '{query}', trying general search")
            results = rate_limited_request(yt.search, query, limit=max_results)
        
        logger.debug(f"Found {len(results)} results for '{query}'")
        return results
        
    except Exception as e:
        error_type = type(e).__name__
        logger.error(f"YouTube Music search failed for '{query}': {error_type}: {e}")
        
        # Additional context for search failures
        if len(query) > 100:
            logger.warning(f"Search query very long ({len(query)} chars) - may cause API issues")
        if not query.strip():
            logger.warning("Empty search query provided")
            
        return []
