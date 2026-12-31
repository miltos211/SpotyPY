"""Finds the YouTube video for each Spotify track."""
import copy
import re
import time
from threading import Event
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from spotyt.config import DEFAULT_THREADS
from spotyt.errors import YouTubeError
from spotyt.log import get_logger
from spotyt.recognize import recording_id
from spotyt.settings import Search
from spotyt.store import get_download_state
from spotyt.threads import as_finished, worker_pool
from spotyt.youtube.candidates import best_video, certain_video, doubts, is_recording, is_too_different, other_explicit
from spotyt.youtube.music import search_isrc, search_music, search_videos

if TYPE_CHECKING:  # loaded late, see Pipeline
    from ytmusicapi import YTMusic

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
    video_id = _video_id(result)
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

def _video_id(result):
    return next((result[key] for key in ('videoId', 'id') if isinstance(result.get(key), str)), None)

def _with_id(results):
    return [result for result in results if _video_id(result)]

def _thumbnails(result):
    sizes = [("default", 120, 90), ("medium", 320, 180), ("high", 480, 360)]  # used if the size is missing
    return {name: {'url': image['url'], 'width': image.get('width', width), 'height': image.get('height', height)}
            for (name, width, height), image in zip(sizes, result.get('thumbnails') or [])
            if isinstance(image, dict) and image.get('url')}

def create_entry(track: Dict[str, Any], youtube: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """One song in the enriched JSON. youtube is None if there is no match"""
    entry = {"spotify": track, "youtube": youtube}
    get_download_state(entry)  # adds an empty one
    return entry

def _find_video(yt, query, track, settings):
    """
    Returns the video or None, how it was found, and how many were compared. If the best song is doubtful, its ISRC or a
    normal video can be better. With one doubt it is still used if there is nothing certain, with more it isn't
    """
    songs = _with_id(search_music(yt, query, settings.candidates, settings.pause, settings.warn_after_empty))
    best, against = _best_song(track, songs, settings)
    if best and not against:
        other = _other_version(yt, track, best, settings)
        return (other, "isrc", len(songs) + 1) if other else (best, "song", len(songs))
    exact = _exact_recording(yt, track, settings)
    if exact:
        return exact, "isrc", len(songs) + 1
    videos = _with_id(search_videos(yt, query, settings.candidates, settings.pause))
    compared = len(songs) + len(videos)
    certain = certain_video(track, videos, settings.length_difference, settings.explicit)
    if certain:
        return certain, "video", compared
    return (best if len(against) == 1 else None), "song", compared

def _best_song(track, songs, settings):
    """Returns the song or None, and what speaks against it"""
    difference, first = settings.length_difference, songs[:settings.candidates]
    possible = [song for song in first if not is_too_different(track, song, settings.max_length_difference)]
    best = best_video(track, possible, difference, settings.explicit)
    against = doubts(track, best, difference) if best else []
    certain = None if best and not against else certain_video(track, songs, difference, settings.explicit)
    return (certain, []) if certain else (best, against)

def _exact_recording(yt, track, settings):
    exact = _with_id(search_isrc(yt, track["isrc"], settings.pause))[:1] if track.get("isrc") else []
    return exact[0] if exact and is_recording(track, exact[0], settings.length_difference) else None

def _other_version(yt, track, best, settings):
    """
    If the song that was found is the clean version instead of the explicit one, or the other way round: the right one,
    or None. An ISRC belongs to the version Spotify has, so it doesn't help to find an explicit one that Spotify doesn't have
    """
    if not other_explicit(track, best, settings.explicit) or (settings.explicit == "prefer" and not track.get("explicit")):
        return None
    try:
        exact = _exact_recording(yt, track, settings)
    except YouTubeError as e:
        logger.debug(f"Keeping the song that was found: {e}")
        return None
    return exact if exact and not other_explicit(track, exact, settings.explicit) else None

def _match_details(track, video, found_by, settings):
    """Saved with the video, so that doubtful ones can be found later. An ISRC belongs to one recording, so it leaves no doubts"""
    against = [] if found_by == "isrc" else doubts(track, video, settings.length_difference)
    return {"found_by": found_by, "duration_seconds": video.get("duration_seconds"), "explicit": video.get("isExplicit"), "doubts": against}

def match_track(yt: "YTMusic", track: Dict[str, Any], index: int, total: int, settings: Search = Search()) -> Dict[str, Any]:
    """Find the video for one track (thread-safe). Raises YouTubeError if the search fails"""
    logger.info(f"[{index}/{total}] {track.get('name', 'Unknown')} by {', '.join(track.get('artists', ['Unknown']))}")

    query = build_search_query(track)
    if not query:
        logger.warning("    Could not build search query")
        return create_entry(track)

    video, found_by, compared = _find_video(yt, query, track, settings)
    if not video:
        logger.warning(f"    None of the {compared} videos found is this song" if compared else "    No results found")
        return create_entry(track)

    youtube = to_youtube_format(video)
    youtube["match"] = _match_details(track, video, found_by, settings)
    logger.info(f"    Found: {video.get('title')} (ID: {youtube['id']['videoId']})")
    if youtube["match"]["doubts"]:
        logger.debug(f"    Not certain, different: {', '.join(youtube['match']['doubts'])}")
    return create_entry(track, youtube)

def _match_unless_stopped(stop, *args):
    return None if stop.is_set() else _match_safely(*args)

def _match_safely(yt, track, index, total, settings):
    """One bad song doesn't stop the others. "search_failed" marks songs worth another try, see search_again()"""
    try:
        return match_track(yt, track, index, total, settings)
    except YouTubeError as e:
        logger.error(f"[{index}/{total}] {e}")
    except Exception as e:
        logger.error(f"Exception processing track {index}: {e}")
    return {**create_entry(track), "search_failed": True}

def _song_key(entry):
    return recording_id(entry.get("spotify") or {})

def _found_video(entry):
    return _video_id({"id": ((entry.get("youtube") or {}).get("id") or {}).get("videoId")})

def _keep_places(entries, earlier):
    """Where the MP3s are, so that they are found if new songs get other names now"""
    paths = {_song_key(entry): get_download_state(entry).get("file_path") for entry in earlier}
    for entry in entries:
        if _song_key(entry) and paths.get(_song_key(entry)):
            entry["download_state"]["file_path"] = paths[_song_key(entry)]

def keep_earlier(entries, earlier):
    """
    Songs whose search failed get their earlier video and download state back. If the search found the same
    video as before, its replacement is still needed
    """
    _keep_places(entries, earlier)
    known = {}
    for entry in earlier:
        if _song_key(entry) and _found_video(entry):
            known.setdefault(_song_key(entry), []).append(entry)
    for entry in entries:
        same_song = known.get(_song_key(entry))
        if not same_song:
            continue
        before = copy.deepcopy(same_song.pop(0) if len(same_song) > 1 else same_song[0])  # a song can be there twice
        if entry.pop("search_failed", False):
            entry.update(youtube=before["youtube"], download_state=get_download_state(before))
        elif _found_video(entry) == _found_video(before):
            replacement = get_download_state(before).get("replacement_video_id")
            if replacement:
                entry["download_state"]["replacement_video_id"] = replacement

def _failed_searches(entries):
    """Earlier versions didn't mark them. If no song at all has a video, probably every search failed"""
    failed = [entry for entry in entries if entry.get("search_failed")]
    return failed or ([] if any(map(_found_video, entries)) else entries)

def search_again(entries, match):
    """
    Another try for songs whose search failed.
    match(tracks) returns the new entries. If YouTube Music still can't be reached, that is only a warning
    """
    failed = _failed_searches(entries)
    if not failed:
        return
    try:
        update_videos(failed, match)
    except YouTubeError as e:
        logger.warning(f"{len(failed)} songs still have no video: {e}")

def without_video(entries):
    return [entry for entry in entries if not _found_video(entry)]

def update_videos(entries, match):
    """Search these songs again. Everything else they have stays, such as the download state. match: see search_again()"""
    logger.info(f"Searching {len(entries)} songs again")
    for entry, new in zip(entries, match([entry["spotify"] for entry in entries])):
        entry.pop("search_failed", None)
        entry.update({key: new[key] for key in ("youtube", "search_failed") if key in new})

def match_threaded(tracks: List[Dict[str, Any]], yt: "YTMusic", max_workers: int = DEFAULT_THREADS,
                   settings: Search = Search()) -> List[Dict[str, Any]]:
    """Find the videos for all tracks, several at the same time. Keeps the order"""
    total = len(tracks)
    logger.info(f"Processing {total} tracks with {max_workers} concurrent threads")

    results = {}
    stop = Event()
    with worker_pool(max_workers, on_stop=stop.set) as executor:
        futures = {executor.submit(_match_unless_stopped, stop, yt, track, index, total, settings): index
                   for index, track in enumerate(tracks, 1)}
        for future in as_finished(futures):
            results[futures[future]] = future.result()

    return [results[index] for index in range(1, total + 1)]

def match_sequential(tracks: List[Dict[str, Any]], yt: "YTMusic", settings: Search = Search()) -> List[Dict[str, Any]]:
    """Find the videos for all tracks, one by one"""
    entries = []
    total = len(tracks)
    for index, track in enumerate(tracks, 1):
        entries.append(_match_safely(yt, track, index, total, settings))
        if index < total:
            time.sleep(settings.pause)  # be respectful to the service
    return entries
