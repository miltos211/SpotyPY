from spotyt.youtube.search import search_youtube_track

# Import proper logging system
from spotyt.log import get_logger

# Initialize logger for this module
logger = get_logger("enrich")

def enrich_tracks_with_youtube(tracks, yt_client, verbose=False):
    """
    Given a list of Spotify tracks, return a list of dicts with full Spotify + YouTube info.
    Each entry will be:
    {
        "spotify": { ... original track ... },
        "youtube": { ... matched YouTube item ... }  # or None if no match
    }
    """
    enriched = []
    total = len(tracks)
    matched = 0

    for i, track in enumerate(tracks, 1):
        if verbose:
            logger.info(f"[{i}/{total}] Searching: {track['name']} by {', '.join(track['artists'])}")

        youtube_url, search_query, response_data, matched_item = search_youtube_track(
            track,
            yt_client,
            return_debug=True
        )

        if matched_item:
            matched += 1

        enriched.append({
            "spotify": track,
            "youtube": matched_item
        })

    if verbose:
        logger.info(f"\n✅ Enrichment complete! Matched {matched}/{total} tracks.")

    return enriched
