"""Loading lists from Spotify page by page."""
from functools import partial

from spotyt.errors import SpotifyError, SpotytError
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
        items, has_more = _read_page(partial(request, *args, limit=limit, offset=offset), convert, hints or {})
        logger.debug(f"Spotify API success: got {len(items)} {what} (offset={offset})")
        yield from (item for item in items if item is not None)
        if not has_more:
            return
        offset += limit

def _read_page(request, convert, hints):
    """Returns (converted items, whether there are more pages)"""
    from spotipy import SpotifyException  # loaded late, see Pipeline
    try:
        page = request()
        return [convert(item) for item in get_field(page, "items") or []], bool(page.get("next"))
    except SpotytError:  # also if the login fails, which happens at the first request
        raise
    except SpotifyException as e:
        _log_api_error(e, hints)
        raise SpotifyError(f"Spotify API: {e.reason}", e.http_status) from e
    except Exception as e:
        logger.debug("Exception details:", exc_info=True)
        raise SpotifyError(f"Unexpected Spotify error: {type(e).__name__}: {e}") from e

def get_field(data, *names):
    """
    The value of the first of these fields that has one. Spotify renames fields: the current name comes first.
    Returns None if they are all empty. Raises SpotifyError if there are none, so that nothing gets lost unnoticed
    """
    if not any(name in data for name in names):
        raise SpotifyError(f"Spotify's answer has an unknown format, there is no {' or '.join(names)}")
    return next((data[name] for name in names if data.get(name) is not None), None)

def _log_api_error(error, hints):
    logger.error(f"Spotify API error: HTTP {error.http_status} - {error.reason}")
    if error.http_status == 429:  # Rate limiting
        retry_after = (error.headers or {}).get('retry-after', 'unknown')
        logger.warning(f"Spotify rate limit hit: retry-after={retry_after}s")
    elif error.http_status in hints:
        logger.error(hints[error.http_status])
