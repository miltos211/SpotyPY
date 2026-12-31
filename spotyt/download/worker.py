"""One song: decide if it is needed, download it, add tags and artwork."""
import os
import threading

from spotyt.audio.artwork import embed_art_from_enriched
from spotyt.audio.files import (COMPLETE, NO_COVER, check_song_file, is_own_download, is_playable, note_replacement,
                                noted_replacement, publish, work_folder)
from spotyt.audio.loudness import SoundError
from spotyt.audio.tagger import tag_from_enriched
from spotyt.download.ytdlp import BLOCKED, TRY_LATER, find_lyrics_video, run_yt_dlp
from spotyt.log import get_logger
from spotyt.songs import is_normal_video
from spotyt.store import (forget_unfair_failures, get_download_state, mark_existing_file, remember_replacement,
                          should_skip_problem_song, state_lock, update_download_state)

logger = get_logger("download")

def get_song_duration_seconds(entry):
    """Song length from the Spotify data, in seconds"""
    duration_ms = (entry.get('spotify') or {}).get('duration_ms')
    return duration_ms / 1000 if duration_ms else None

def get_song_names(entry):
    """Returns (title, "Artist 1, Artist 2")"""
    spotify = entry.get('spotify', {})
    return spotify.get('name', 'Unknown'), ', '.join(spotify.get('artists', ['Unknown']))

def get_video_id(entry):
    youtube = entry.get("youtube") or {}
    return (youtube.get("id") or {}).get("videoId")

def download_song(song_data):
    """
    Download a song unless it is already on disk. Songs sharing a file run one at a time.

    Returns {"status": "downloaded", "file_path", "entry"}, "skipped" (already there), "unavailable", "failed" or "cancelled"
    """
    index, entry, total, output_dir, shared_context = song_data
    if shared_context['cancelled'].is_set():
        return "cancelled"

    filename = shared_context['filenames'][index - 1]
    file_path = os.path.join(output_dir, f"{filename}.mp3")
    spotify = entry.get('spotify') or {}

    if index - 1 in shared_context['duplicates']:
        logger.info(f"[{index}/{total}] Same song as {shared_context['duplicates'][index - 1]}, only from another album: {filename}")
        return "skipped"

    with shared_context['file_locks'][filename]:
        if shared_context['cancelled'].is_set():  # while waiting for another song with this file
            return "cancelled"
        if filename in shared_context['finished_files']:
            _use_existing(entry, file_path)
            logger.info(f"[{index}/{total}] Duplicate of a song from this run: {filename}")
            return "skipped"

        file_status = check_song_file(file_path, spotify)
        if file_status == COMPLETE:
            _use_existing(entry, file_path)
            logger.info(f"[{index}/{total}] Already downloaded: {filename}")
            return "skipped"
        if file_status == NO_COVER or is_own_download(file_path, entry):
            _use_existing(entry, file_path)
            logger.info(f"[{index}/{total}] Already downloaded, adding what is missing: {filename}")
            result = _to_tag(shared_context, filename, file_path)
        else:
            result = _fetch_audio(song_data, filename)

        if isinstance(result, dict):
            shared_context['finished_files'].add(filename)
        return result

def _to_tag(shared_context, filename, file_path):
    return {"status": "downloaded", "file_path": file_path, "entry": shared_context['songs'][filename]}

def _use_existing(entry, file_path):
    """Also remembers which video it is, if the run stopped before that was saved"""
    mark_existing_file(entry, file_path)
    replacement = noted_replacement(file_path, get_video_id(entry))
    if replacement:
        remember_replacement(entry, replacement)

def _fetch_audio(song_data, filename):
    """Download one song, with a lyrics video as fallback, and record the result in its download state"""
    index, entry, total, output_dir, shared_context = song_data
    title, artists = get_song_names(entry)
    download_state = get_download_state(entry)
    forget_unfair_failures(download_state)

    if should_skip_problem_song(download_state):
        update_download_state(entry, 'skipped', error="High failure rate - automatic skip")
        logger.info(f"[{index}/{total}] Skipped: Problem song ({download_state['failure_count']}/{download_state['attempt_count']} failures)")
        return "unavailable"

    video_id = get_video_id(entry)
    if not video_id:
        logger.error(f"=== MISSING VIDEO ID === Song #{index} '{title} by {artists}' | Thread: {threading.current_thread().name} | No YouTube metadata")
        logger.warning(f"Missing YouTube data for song {index}")
        logger.info(f"[{index}/{total}] Skipped: Missing YouTube metadata - {title}")
        return "unavailable"

    logger.info(f"[{index}/{total}] Downloading: {title} by {artists}")
    options = {
        "output_dir": output_dir,
        "custom_filename": filename,
        "stop": shared_context['cancelled'],
        "settings": shared_context['settings'],
    }
    result = _download_in_turn(entry, video_id, options, shared_context)

    if _was_stopped(shared_context, result):
        return "cancelled"

    if result["status"] == 500 and shared_context['settings'].lyrics_fallback:  # Blocked or broken, but not private or missing
        result = _try_lyrics_video(song_data, options) or result
        if _was_stopped(shared_context, result):
            return "cancelled"

    return _record_result(song_data, result)

def _was_stopped(shared_context, result):
    """Stopping isn't a failed attempt, also if the download noticed it just before "cancelled" was set"""
    return result["status"] != 200 and shared_context['cancelled'].wait(timeout=1)

def _download_in_turn(entry, video_id, options, shared_context):
    """Waits until the video may be requested, and tries it again if that failed because YouTube blocked us"""
    pace = shared_context['pace']
    again = True
    while again:
        turn = pace.wait_for_turn()
        if not turn:
            return {"status": 500, "error": "Stopped"}
        result = None
        try:
            result = _run_download(entry, video_id, options, shared_context)
            if result["status"] == BLOCKED:
                update_download_state(entry, 'blocked', error=result["error"])
        finally:
            again = pace.finish(turn, video_id, result)
    return result

def _run_download(entry, video_id, options, shared_context):
    """
    Downloads and tags in a temporary folder. Only a finished file is moved to the songs, so nothing half-done is
    left there, and the file always tells which song it is
    """
    video_url = f"https://www.youtube.com/watch?v={video_id}"
    logger.debug(f"Video URL: {video_url} | Filename: {options['custom_filename']}")
    file_path = os.path.join(options["output_dir"], f"{options['custom_filename']}.mp3")
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with work_folder(options["output_dir"]) as folder:
        audio_format = "best" if shared_context['sound'].edits(_normal_video(entry, video_id)) else "mp3"  # so that it is converted only once
        result = run_yt_dlp(video_url=video_url, audio_format=audio_format, **{**options, "output_dir": folder, "custom_filename": os.path.basename(options["custom_filename"])})
        shared_context['report'].add(result)
        if result["status"] != 200:
            return result
        try:
            path = _finish_song(entry, video_id, result["path"], file_path, options['custom_filename'], shared_context)
        except SoundError as e:
            return {"status": 500, "error": str(e)}
        if not publish(path, file_path, entry):
            return {"status": TRY_LATER, "error": f"Something else created {file_path}. It was kept"}
        return {**result, "path": file_path}

def _normal_video(entry, video_id):
    """The ID if it is a normal video or a lyrics video, None for official songs"""
    return video_id if video_id != get_video_id(entry) or is_normal_video(entry["youtube"]) else None

def _finish_song(entry, video_id, downloaded, target, name, shared_context):
    """target: where it will be. Changes the sound if that is wanted, and writes all tags except the cover. Returns the MP3. Raises SoundError"""
    song = shared_context['sound'].from_video(downloaded, os.path.dirname(downloaded), os.path.basename(name), entry, _normal_video(entry, video_id))
    for path in filter(None, (song.path, song.unedited)):
        if not is_playable(path):
            raise SoundError("The downloaded file has no sound")
        tag_from_enriched(shared_context['songs'][name], path, **shared_context['tagging'])
        if video_id != get_video_id(entry):
            note_replacement(path, get_video_id(entry), video_id)
    shared_context['sound'].finish(song, target)
    return song.path

def _try_lyrics_video(song_data, options):
    """Returns the download result, or None if there is no usable lyrics video"""
    index, entry, total, _, shared_context = song_data
    title, artists = get_song_names(entry)
    logger.info(f"[{index}/{total}] Searching for lyrics video fallback...")

    turn = shared_context['pace'].wait_for_turn()
    if not turn:
        return None
    try:
        video_id = find_lyrics_video(song_name=title, artist_name=artists,
                                     expected_duration=get_song_duration_seconds(entry), stop=shared_context['cancelled'],
                                     timeout=shared_context['settings'].lyrics_timeout)
    finally:
        shared_context['pace'].finish(turn, None)
    if shared_context['cancelled'].is_set():
        return None
    if not video_id:
        logger.warning("No suitable lyrics video found")
        return None

    logger.info(f"[{index}/{total}] Trying lyrics video...")
    result = _download_in_turn(entry, video_id, options, shared_context)
    if result["status"] != 200:
        logger.warning("Lyrics video also failed")
        return None

    logger.info(f"[{index}/{total}] Lyrics video download successful!")
    return {**result, "replacement_video_id": video_id}

def _record_result(song_data, result):
    """Write the result of a download to the song's state"""
    index, entry, total, _, shared_context = song_data

    if result["status"] != 200:
        reason = result.get("error", "Unknown error")
        update_download_state(entry, 'no_connection' if result["status"] == TRY_LATER else 'failed', error=reason)
        logger.warning(f"[{index}/{total}] Failed: {reason}")
        return "failed"

    file_path = result["path"]
    with state_lock:  # so that one is never saved without the other
        update_download_state(entry, 'completed', file_path=file_path)
        remember_replacement(entry, result.get("replacement_video_id"))
    logger.debug(f"Download complete: {file_path} ({os.path.getsize(file_path)} bytes)")
    logger.info(f"[{index}/{total}] Download complete: {os.path.basename(file_path)} (by {get_song_names(entry)[1]})")
    return _to_tag(shared_context, shared_context['filenames'][index - 1], file_path)

def add_tags_and_artwork(file_path, entry, covers=None, tagging=None):
    """covers: a CoverFinder. tagging: more parameters for tag_from_enriched(). Returns "success" or "failed" """
    if not os.path.isfile(file_path):
        logger.error(f"File not found before metadata: {file_path}")
        return "failed"
    if os.path.getsize(file_path) == 0:
        logger.error(f"File is empty before metadata processing: {file_path}")
        return "failed"

    if check_song_file(file_path, entry.get("spotify") or {}) in (COMPLETE, NO_COVER):
        return _add_artwork(file_path, entry, covers)
    try:
        result = tag_from_enriched(entry, file_path, **(tagging or {}))
    except Exception as e:
        logger.error(f"=== TAGGER EXCEPTION === Error: {str(e)}")
        logger.debug("Exception details:", exc_info=True)
        return "failed"
    if result["status"] != 200:
        logger.error(f"=== TAGGING FAILED === Error: {result.get('error', 'Unknown error')}")
        return "failed"
    if not os.path.isfile(file_path):
        logger.error(f"=== FILE DISAPPEARED === After tagging: {file_path}")
        return "failed"
    return _add_artwork(file_path, entry, covers)

def _add_artwork(file_path, entry, covers):
    try:
        result = embed_art_from_enriched(entry, file_path, covers)
    except Exception as e:
        logger.error(f"=== ARTWORK EXCEPTION === Error: {str(e)}")
        logger.debug("Exception details:", exc_info=True)
        return "failed"
    if result["status"] != 200:
        logger.error(f"Artwork embedding failed: {result.get('error', 'Unknown error')}")
        return "failed"
    if not os.path.isfile(file_path):
        logger.error("File disappeared after artwork")
        return "failed"

    logger.debug(f"Tags and artwork added: {file_path} ({os.path.getsize(file_path)} bytes)")
    return "success"
