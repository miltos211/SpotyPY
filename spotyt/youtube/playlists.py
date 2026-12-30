"""Creating playlists on the user's YouTube account."""
from googleapiclient.errors import HttpError

from spotyt.log import get_logger

logger = get_logger("youtube_playlists")

def create_playlist(youtube, title, privacy):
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
        
        # Log quota usage if available in response headers
        if hasattr(request, '_http_response') and hasattr(request._http_response, 'headers'):
            headers = request._http_response.headers
            quota_cost = headers.get('X-Quota-Cost')
            quota_remaining = headers.get('X-RateLimit-Remaining')
            if quota_cost:
                logger.debug(f"YouTube API quota cost: {quota_cost} units")
            if quota_remaining:
                logger.info(f"YouTube API quota remaining: {quota_remaining} units")
        
        return playlist_id
        
    except HttpError as e:
        error_content = e.content.decode('utf-8') if e.content else 'No error details'
        logger.error(f"YouTube Data API error: HTTP {e.resp.status} - {error_content}")
        
        if e.resp.status == 403:
            if 'quotaExceeded' in error_content:
                logger.error("YouTube API quota exceeded - daily limit reached")
                logger.error("Wait 24 hours or increase quota limits in Google Cloud Console")
            elif 'insufficientPermissions' in error_content:
                logger.error("Insufficient YouTube permissions - check OAuth scopes")
            else:
                logger.error("YouTube API access forbidden - check authentication")
        elif e.resp.status == 401:
            logger.error("YouTube authentication failed - token may be expired")
        elif e.resp.status == 429:
            logger.warning("YouTube API rate limited - too many requests per second")
        
        raise Exception(f"YouTube playlist creation failed: HTTP {e.resp.status}")
        
    except Exception as e:
        logger.error(f"Unexpected error creating YouTube playlist: {type(e).__name__}: {e}")
        raise

def add_video_to_playlist(youtube, playlist_id, video_id):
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
        
        # Log quota usage if available
        if hasattr(request, '_http_response') and hasattr(request._http_response, 'headers'):
            headers = request._http_response.headers
            quota_cost = headers.get('X-Quota-Cost')
            if quota_cost:
                logger.debug(f"YouTube API quota cost: {quota_cost} units")
        
        return response
        
    except HttpError as e:
        error_content = e.content.decode('utf-8') if e.content else 'No error details'
        logger.warning(f"YouTube API error adding video {video_id}: HTTP {e.resp.status} - {error_content}")
        
        if e.resp.status == 403:
            if 'quotaExceeded' in error_content:
                logger.error("YouTube API quota exceeded while adding videos")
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
