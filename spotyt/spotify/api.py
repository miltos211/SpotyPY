"""Loading lists from Spotify page by page."""
import spotipy

from spotyt.log import get_logger

logger = get_logger("spotify_api")

class SpotifyError(Exception):
    """A request that failed. status: HTTP status, or 500 if Spotify couldn't be reached"""
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status

def read_pages(request, *args, limit, what, hints=None):
    """
    Yields the items of each page. A page is only requested when it is needed.

    Args:
        request: Method of the Spotify client, called with args, limit and offset
        what: What the items are, for the log
        hints: Extra explanation for some HTTP errors, {status: message}
    """
    offset = 0
    while True:
        logger.debug(f"Spotify API call: {request.__name__}(limit={limit}, offset={offset})")
        try:
            page = request(*args, limit=limit, offset=offset)
            items = page.get("items", [])
            logger.debug(f"Spotify API success: got {len(items)} {what} (offset={offset})")
        except spotipy.SpotifyException as e:
            _log_api_error(e, hints or {})
            raise SpotifyError(e.http_status, f"Spotify API: {e.reason}") from e
        except Exception as e:
            logger.error(f"Unexpected Spotify error: {type(e).__name__}: {e}")
            raise SpotifyError(500, f"Unexpected error: {e}") from e

        yield items
        if not page.get("next"):
            return
        offset += limit

def _log_api_error(error, hints):
    logger.error(f"Spotify API error: HTTP {error.http_status} - {error.reason}")
    if error.http_status == 429:  # Rate limiting
        retry_after = (error.headers or {}).get('retry-after', 'unknown')
        logger.warning(f"Spotify rate limit hit: retry-after={retry_after}s")
    elif error.http_status in hints:
        logger.error(hints[error.http_status])
