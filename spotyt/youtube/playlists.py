"""Creating playlists on the user's YouTube account."""
from spotyt.errors import QuotaExceeded, YouTubeError
from spotyt.log import get_logger

logger = get_logger("youtube_playlists")

def create_playlist(youtube, title, privacy):
    """Returns the ID of the new playlist. Raises YouTubeError"""
    from googleapiclient.errors import HttpError  # loaded late, see Pipeline
    logger.debug(f"YouTube API call: playlists().insert(title='{title}', privacy='{privacy}')")
    try:
        request = youtube.playlists().insert(
            part="snippet,status",
            body={
                "snippet": {
                    "title": title,
                    "description": "Exported from Spotify.",
                    "defaultLanguage": "en"
                },
                "status": {
                    "privacyStatus": privacy
                }
            }
        )
        response = request.execute()
        
        # Log API response details
        playlist_id = response["id"]
        logger.info(f"YouTube API success: playlist created with ID={playlist_id}")
        
        return playlist_id
        
    except HttpError as e:
        error_content = e.content.decode('utf-8') if e.content else 'No error details'
        logger.error(f"YouTube Data API error: HTTP {e.resp.status} - {error_content}")
        
        if e.resp.status == 403:
            if 'quotaExceeded' in error_content:
                logger.error("YouTube API quota exceeded - daily limit reached")
                logger.error("Wait 24 hours or increase quota limits in Google Cloud Console")
                raise QuotaExceeded("YouTube playlist creation failed: daily quota reached") from e
            elif 'insufficientPermissions' in error_content:
                logger.error("Insufficient YouTube permissions - check OAuth scopes")
            else:
                logger.error("YouTube API access forbidden - check authentication")
        elif e.resp.status == 401:
            logger.error("YouTube authentication failed - token may be expired")
        elif e.resp.status == 429:
            logger.warning("YouTube API rate limited - too many requests per second")
        
        raise YouTubeError(f"YouTube playlist creation failed: HTTP {e.resp.status}") from e
        
    except Exception as e:
        raise YouTubeError(f"Unexpected error creating YouTube playlist: {type(e).__name__}: {e}") from e

def add_video(youtube, playlist_id, video_id):
    """Returns None if YouTube rejects the video. Raises QuotaExceeded if every other video would fail too"""
    from googleapiclient.errors import HttpError
    logger.debug(f"YouTube API call: playlistItems().insert(playlist={playlist_id}, video={video_id})")
    try:
        request = youtube.playlistItems().insert(
            part="snippet",
            body={
                "snippet": {
                    "playlistId": playlist_id,
                    "resourceId": {
                        "kind": "youtube#video",
                        "videoId": video_id
                    }
                }
            }
        )
        response = request.execute()
        
        # Log success with video details
        item_id = response.get("id", "unknown")
        logger.debug(f"YouTube API success: video {video_id} added to playlist (item_id={item_id})")
        
        return response
        
    except HttpError as e:
        error_content = e.content.decode('utf-8') if e.content else 'No error details'
        logger.warning(f"YouTube API error adding video {video_id}: HTTP {e.resp.status} - {error_content}")
        
        if e.resp.status == 403:
            if 'quotaExceeded' in error_content:
                logger.error("YouTube API quota exceeded while adding videos")
                raise QuotaExceeded("YouTube API quota exceeded") from e
            elif 'videoNotFound' in error_content:
                logger.warning(f"Video {video_id} not found or unavailable on YouTube")
            elif 'playlistItemsNotAccessible' in error_content:
                logger.error(f"Cannot add videos to playlist {playlist_id} - permission denied")
        elif e.resp.status == 404:
            logger.warning(f"Video {video_id} not found - may be private or deleted")
        elif e.resp.status == 429:
            logger.warning(f"Rate limited while adding video {video_id} - retrying may help")
            
        # Don't raise exception for individual video failures - let playlist creation continue
        logger.warning(f"Skipping video {video_id} due to API error")
        return None
        
    except Exception as e:
        logger.error(f"Unexpected error adding video {video_id}: {type(e).__name__}: {e}")
        # Don't raise exception - let playlist creation continue
        return None

def get_video_ids(entries):
    """
    The videos found for the songs, in order. Songs without a video are left out.
    If only another video of the song could be downloaded, it is that one
    """
    return [
        (entry.get("download_state") or {}).get("replacement_video_id") or entry["youtube"]["id"]["videoId"]
        for entry in entries
        if entry.get("youtube") and entry["youtube"].get("id") and entry["youtube"]["id"].get("videoId")
    ]

def add_videos(youtube, playlist_id, video_ids):
    """
    Add all videos, in order. Stops when the daily quota runs out.
    Returns (added, left): how many YouTube accepted, and how many the quota left out
    """
    added = 0
    for i, video_id in enumerate(video_ids, 1):
        logger.info(f"[{i}/{len(video_ids)}] Adding: https://www.youtube.com/watch?v={video_id}")
        try:
            if add_video(youtube, playlist_id, video_id) is not None:
                added += 1
        except QuotaExceeded:
            left = len(video_ids) - i + 1
            logger.error(f"Stopped: {left} videos were not added. The quota resets at midnight Pacific Time")
            return added, left
    return added, 0
