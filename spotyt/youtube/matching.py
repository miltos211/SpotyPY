"""Finds the YouTube video for each Spotify track."""
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional

from ytmusicapi import YTMusic

from spotyt.log import get_logger
from spotyt.youtube.music import search_youtube_music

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

def create_youtube_metadata(yt_result: Dict[str, Any]) -> Dict[str, Any]:
    """Convert ytmusicapi result to match original YouTube API format"""
    
    # Extract video ID from different possible formats
    video_id = None
    if isinstance(yt_result.get('videoId'), str):
        video_id = yt_result['videoId']
    elif isinstance(yt_result.get('id'), str):
        video_id = yt_result['id']
    
    if not video_id:
        return None
    
    # Get thumbnails - ytmusicapi format
    thumbnails = {}
    if 'thumbnails' in yt_result and yt_result['thumbnails']:
        thumb_list = yt_result['thumbnails']
        if len(thumb_list) >= 1:
            thumbnails['default'] = {
                'url': thumb_list[0]['url'],
                'width': thumb_list[0].get('width', 120),
                'height': thumb_list[0].get('height', 90)
            }
        if len(thumb_list) >= 2:
            thumbnails['medium'] = {
                'url': thumb_list[1]['url'],
                'width': thumb_list[1].get('width', 320),
                'height': thumb_list[1].get('height', 180)
            }
        if len(thumb_list) >= 3:
            thumbnails['high'] = {
                'url': thumb_list[2]['url'], 
                'width': thumb_list[2].get('width', 480),
                'height': thumb_list[2].get('height', 360)
            }
    
    artist = (yt_result.get('artists') or [{}])[0]
    
    # Create YouTube API compatible structure
    youtube_data = {
        "kind": "youtube#searchResult",
        "etag": f"ytmusic_{video_id}",  # Fake etag
        "id": {
            "kind": "youtube#video", 
            "videoId": video_id
        },
        "snippet": {
            "publishedAt": "2024-01-01T00:00:00Z",  # Default date
            "channelId": artist.get('id', 'unknown'),
            "title": yt_result.get('title', 'Unknown Title'),
            "description": f"Provided by YouTube Music API - {yt_result.get('title', '')}",
            "thumbnails": thumbnails,
            "channelTitle": f"{artist.get('name', 'Unknown')} - Topic",
            "liveBroadcastContent": "none",
            "publishTime": "2024-01-01T00:00:00Z"
        }
    }
    
    return youtube_data

def enriched_entry(track: Dict[str, Any], youtube: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """One song in the enriched JSON. youtube is None if there is no match"""
    return {
        "spotify": track,
        "youtube": youtube,
        "download_state": {
            "status": "pending",
            "attempt_count": 0,
            "failure_count": 0,
            "last_error": None,
            "last_attempt": None,
            "delays_applied": [],
            "file_path": None,
            "file_size": None,
            "completed_at": None
        }
    }

def enrich_track_with_youtube(yt: YTMusic, track: Dict[str, Any], index: int, total: int) -> Dict[str, Any]:
    """Enrich a single track with YouTube data (thread-safe)"""
    
    logger.info(f"[{index}/{total}] {track.get('name', 'Unknown')} by {', '.join(track.get('artists', ['Unknown']))}")
    
    # Build search query
    query = build_search_query(track)
    if not query:
        logger.warning(f"    Could not build search query")
        return enriched_entry(track)
    
    # Search YouTube Music
    search_results = search_youtube_music(yt, query, max_results=3)
    
    if not search_results:
        logger.warning(f"    No results found")
        return enriched_entry(track)
    
    # Take the first (best) result
    best_result = search_results[0]
    
    # Convert to YouTube API format
    youtube_metadata = create_youtube_metadata(best_result)
    
    if youtube_metadata:
        video_id = youtube_metadata["id"]["videoId"]
        logger.info(f"    Found: {best_result.get('title')} (ID: {video_id})")
        
        return enriched_entry(track, youtube_metadata)
    else:
        logger.error(f"    Failed to process result")
        return enriched_entry(track)

def enrich_track_worker(args):
    """Worker function for threading - processes a single track"""
    yt, track, index, total = args
    return enrich_track_with_youtube(yt, track, index, total)

def enrich_tracks_with_youtube_music_threaded(tracks: List[Dict[str, Any]], yt: YTMusic, max_workers: int = 3) -> List[Dict[str, Any]]:
    """Enrich all tracks with YouTube Music data using multithreading"""
    
    total = len(tracks)
    logger.info(f"Processing {total} tracks with {max_workers} concurrent threads")
    
    # Prepare worker arguments
    worker_args = [(yt, track, i+1, total) for i, track in enumerate(tracks)]
    
    # Results dictionary to maintain order
    results = {}
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Submit all tasks
        future_to_index = {executor.submit(enrich_track_worker, args): args[2] 
                          for args in worker_args}
        
        # Process completed tasks
        for future in as_completed(future_to_index):
            index = future_to_index[future]
            try:
                result = future.result()
                results[index] = result
            except Exception as e:
                logger.error(f"Exception processing track {index}: {e}")
                results[index] = enriched_entry(tracks[index-1])
    
    # Convert results dict back to ordered list
    enriched_tracks = [results[i] for i in range(1, total + 1)]
    
    return enriched_tracks

def enrich_tracks_with_youtube_music_sequential(tracks: List[Dict[str, Any]], yt: YTMusic, verbose: bool = True) -> List[Dict[str, Any]]:
    """Enrich all tracks with YouTube Music data sequentially (original method)"""
    
    enriched_tracks = []
    total = len(tracks)
    
    for i, track in enumerate(tracks, 1):
        try:
            enriched_tracks.append(enrich_track_with_youtube(yt, track, i, total))
        except Exception as e:
            logger.error(f"Exception processing track {i}: {e}")
            enriched_tracks.append(enriched_entry(track))
        
        # Small delay to be respectful to the service
        if i < total:
            time.sleep(0.1)
    
    return enriched_tracks
