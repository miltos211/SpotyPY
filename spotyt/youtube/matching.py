"""Finds the YouTube video for each Spotify track."""
import re
import time
from threading import Event
from typing import Any, Dict, List, Optional

from ytmusicapi import YTMusic

from spotyt.config import DEFAULT_THREADS, PAUSE_BETWEEN_SEARCHES
from spotyt.log import get_logger
from spotyt.store import get_download_state
from spotyt.threads import as_finished, worker_pool
from spotyt.youtube.music import search_music

logger = get_logger("matching")

def build_search_query(track: Dict[str, Any]) -> str:
    """Build search query from Spotify track data"""
    name = track.get('name', '')
    artists = track.get('artists', [])
    
    if not name:
        return ""
    
    # Clean up track name (remove common suffixes that might hurt search)
    # Remaster: "- Remaster", "- 2011 Remaster", "- Remastered 2009", "- 2015 Remastered Version"
    clean_name = re.sub(r" - (\d{4} )?Remaster(ed)?( Version)?( \d{4})?$", "", name)
    suffixes_to_remove = [
        " - Radio Version", " - Original Version", " - LP Mix", " - Extended Version"
    ]
    
    for suffix in suffixes_to_remove:
        if clean_name.endswith(suffix):
            clean_name = clean_name[:-len(suffix)]
            break
    
    # Build query: "Artist Song"
    if artists and len(artists) > 0:
        primary_artist = artists[0]
        query = f"{primary_artist} {clean_name}"
    else:
        query = clean_name
    
    return query.strip()

def to_youtube_format(result: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Convert a YouTube Music result to the format of the YouTube Data API, which the later steps expect.

    Returns None if the result has no video ID
    """
    video_id = next((result[key] for key in ('videoId', 'id') if isinstance(result.get(key), str)), None)
    if not video_id:
        return None

    artist = (result.get('artists') or [{}])[0]
    return {
        "kind": "youtube#searchResult",
        "etag": f"ytmusic_{video_id}",  # Fake etag
        "id": {
            "kind": "youtube#video",
            "videoId": video_id
        },
        "snippet": {
            "publishedAt": "2024-01-01T00:00:00Z",  # Default date
            "channelId": artist.get('id', 'unknown'),
            "title": result.get('title', 'Unknown Title'),
            "description": f"Provided by YouTube Music API - {result.get('title', '')}",
            "thumbnails": _thumbnails(result),
            "channelTitle": f"{artist.get('name', 'Unknown')} - Topic",
            "liveBroadcastContent": "none",
            "publishTime": "2024-01-01T00:00:00Z"
        }
    }

def _thumbnails(result):
    sizes = [("default", 120, 90), ("medium", 320, 180), ("high", 480, 360)]  # used if the size is missing
    return {name: {'url': image['url'], 'width': image.get('width', width), 'height': image.get('height', height)}
            for (name, width, height), image in zip(sizes, result.get('thumbnails') or [])}

def create_entry(track: Dict[str, Any], youtube: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """One song in the enriched JSON. youtube is None if there is no match"""
    entry = {"spotify": track, "youtube": youtube}
    get_download_state(entry)  # adds an empty one
    return entry

def match_track(yt: YTMusic, track: Dict[str, Any], index: int, total: int) -> Dict[str, Any]:
    """Find the video for one track (thread-safe)"""
    logger.info(f"[{index}/{total}] {track.get('name', 'Unknown')} by {', '.join(track.get('artists', ['Unknown']))}")

    query = build_search_query(track)
    if not query:
        logger.warning("    Could not build search query")
        return create_entry(track)

    results = search_music(yt, query, max_results=3)
    if not results:
        logger.warning("    No results found")
        return create_entry(track)

    # The first result is the best one
    youtube = to_youtube_format(results[0])
    if not youtube:
        logger.error("    Failed to process result")
        return create_entry(track)

    logger.info(f"    Found: {results[0].get('title')} (ID: {youtube['id']['videoId']})")
    return create_entry(track, youtube)

def _match_unless_stopped(stop, *args):
    return None if stop.is_set() else match_track(*args)

def match_threaded(tracks: List[Dict[str, Any]], yt: YTMusic, max_workers: int = DEFAULT_THREADS) -> List[Dict[str, Any]]:
    """Find the videos for all tracks, several at the same time. Keeps the order"""
    total = len(tracks)
    logger.info(f"Processing {total} tracks with {max_workers} concurrent threads")

    results = {}
    stop = Event()
    with worker_pool(max_workers, on_stop=stop.set) as executor:
        futures = {executor.submit(_match_unless_stopped, stop, yt, track, index, total): index
                   for index, track in enumerate(tracks, 1)}
        for future in as_finished(futures):
            index = futures[future]
            try:
                results[index] = future.result()
            except Exception as e:
                logger.error(f"Exception processing track {index}: {e}")
                results[index] = create_entry(tracks[index - 1])

    return [results[index] for index in range(1, total + 1)]

def match_sequential(tracks: List[Dict[str, Any]], yt: YTMusic) -> List[Dict[str, Any]]:
    """Find the videos for all tracks, one by one"""
    entries = []
    total = len(tracks)
    for index, track in enumerate(tracks, 1):
        try:
            entries.append(match_track(yt, track, index, total))
        except Exception as e:
            logger.error(f"Exception processing track {index}: {e}")
            entries.append(create_entry(track))

        if index < total:
            time.sleep(PAUSE_BETWEEN_SEARCHES)  # be respectful to the service
    return entries
