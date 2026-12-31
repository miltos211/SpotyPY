"""What the command and the menu show in the same way."""
from spotyt.errors import SpotytError
from spotyt.log import get_logger

logger = get_logger("spotyt")

def ask_choice(question, choices, default=None):
    """The text is part of input(), so it isn't mixed with the log messages"""
    while True:
        answer = input(question).strip().lower() or default
        if answer in choices:
            return answer
        logger.warning("Please choose one of the options")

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

def show_new_songs(tracks):
    for track in tracks:
        logger.info(f"{track.get('name') or 'Unknown title'} by {', '.join(track.get('artists') or [])}")
    logger.info(f"New on Spotify: {len(tracks)}. This was only a preview, nothing was changed")
    return True

def show_cover(done, total, song, result):
    logger.info(f"[{done}/{total}] {song['spotify']['name']}: {result}")

def show_covers(counts):
    logger.info(f"Better covers: {counts['updated']}, kept: {counts['kept']}, not downloaded: {counts['missing']}")
    if counts["failed"]:
        logger.warning(f"Without a cover: {counts['failed']}")
    return not counts["failed"]

def show_song_lyrics(done, total, song, result):
    log = logger.debug if result in ("kept", "missing") else logger.info
    log(f"[{done}/{total}] {song['spotify']['name']}: {'instrumental' if song.get('lyrics') == 'instrumental' else result}")

def show_lyrics(counts):
    logger.info(f"Timed lyrics: {counts['timed']}, plain: {counts['plain']}, there already: {counts['kept']}, none: {counts['none']}, "
                f"not downloaded: {counts['missing']}")
    if counts["removed"]:
        logger.info(f"Removed: {counts['removed']}")
    if counts["failed"]:
        logger.warning(f"No answer: {counts['failed']}. The next time asks for them again")
    return not counts["failed"]

def show_checked_song(done, total, song, result, explanation):
    if result in ("broken", "wrong_length"):
        logger.warning(f"{song['spotify']['name']} by {', '.join(song['spotify'].get('artists') or [])}: {result.replace('_', ' ')}, {explanation}")
    if done % 100 == 0 or done == total:
        logger.info(f"Checked {done} of {total}")

def show_check(results):
    """Returns False if there are bad songs"""
    counts = {result: len(songs) for result, songs in results.items()}
    logger.info(f"Fine: {counts['fine']}, broken: {counts['broken']}, wrong length: {counts['wrong_length']}, not downloaded: {counts['missing']}")
    return not counts["broken"] and not counts["wrong_length"]

def show_details(missing):
    """Returns False if something is missing"""
    if missing:
        logger.warning(f"{missing} songs still lack something. Try again later, or Spotify no longer has them")
    return not missing

def show_push(result):
    """Returns False if videos are missing because of the quota, or if none were added"""
    logger.info(f"Added: {result['added']}, failed: {result['failed']}, left out by the quota: {result['left']}")
    if result["unmatched"]:
        logger.warning(f"Not in the playlist, because no video was found: {result['unmatched']}")
    logger.info(f"Playlist: {result['url']}")
    return result["added"] > 0 and result["left"] == 0
