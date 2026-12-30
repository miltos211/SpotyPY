"""What the command and the menu show in the same way."""
from spotyt.errors import SpotytError
from spotyt.log import get_logger

logger = get_logger("spotyt")

def describe_error(error):
    """The message to show when something stops"""
    return str(error) if isinstance(error, SpotytError) else f"Unexpected error: {error}"

def show_playlists(playlists):
    for number, playlist in enumerate(playlists, 1):
        logger.info(f"{number}. {playlist['name']} ({playlist['tracks']} tracks)")

def show_downloads(playlist, counts):
    """Returns False if there are no songs at all"""
    logger.info(f"Downloaded: {counts['success']}, already there: {counts['skipped']}, failed: {counts['failed']}")
    if counts["unavailable"]:
        logger.warning(f"No video, or it failed too often: {counts['unavailable']}")
    if counts["metadata_failed"]:
        logger.warning(f"Downloaded without tags: {counts['metadata_failed']}")
    logger.info(f"Songs: {playlist.songs_folder}")
    return counts["success"] > 0 or counts["skipped"] > 0

def show_cover(done, total, song, result):
    logger.info(f"[{done}/{total}] {song['spotify']['name']}: {result}")

def show_covers(counts):
    logger.info(f"Bigger covers: {counts['updated']}, kept: {counts['kept']}, not downloaded: {counts['missing']}")
    if counts["failed"]:
        logger.warning(f"Without a cover: {counts['failed']}")
    return not counts["failed"]

def show_push(result):
    """Returns False if videos are missing because of the quota, or if none were added"""
    logger.info(f"Added: {result['added']}, failed: {result['failed']}, left out by the quota: {result['left']}")
    if result["unmatched"]:
        logger.warning(f"Not in the playlist, because no video was found: {result['unmatched']}")
    logger.info(f"Playlist: {result['url']}")
    return result["added"] > 0 and result["left"] == 0
