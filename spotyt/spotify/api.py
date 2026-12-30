"""Loading lists from Spotify page by page."""
import spotipy

from spotyt.errors import SpotifyError
from spotyt.log import get_logger

logger = get_logger("spotify_api")

def read_items(request, *args, limit, what, convert, hints=None):
    """
    Yields every item, converted. A page is only requested when it is needed.

    Args:
        request: Method of the Spotify client, called with args, limit and offset
        limit: Items per page
        what: What the items are, for the log
        convert: Called with each item. Items for which it returns None are left out
        hints: Extra explanation for some HTTP errors, {status: message}
    """
    offset = 0
    while True:
        logger.debug(f"Spotify API call: {request.__name__}(limit={limit}, offset={offset})")
        try:
            page = request(*args, limit=limit, offset=offset)
            items = [convert(item) for item in page.get("items", [])]
            logger.debug(f"Spotify API success: got {len(items)} {what} (offset={offset})")
        except spotipy.SpotifyException as e:
            _log_api_error(e, hints or {})
            raise SpotifyError(f"Spotify API: {e.reason}", e.http_status) from e
        except Exception as e:
            logger.debug("Exception details:", exc_info=True)
            raise SpotifyError(f"Unexpected Spotify error: {type(e).__name__}: {e}") from e

        yield from (item for item in items if item is not None)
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
