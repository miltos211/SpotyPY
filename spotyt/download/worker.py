"""One song: decide if it is needed, download it, add tags and artwork."""
import os
import threading

from spotyt.audio.artwork import embed_art_from_enriched
from spotyt.audio.files import COMPLETE, UNTAGGED, check_song_file
from spotyt.audio.tagger import tag_from_enriched
from spotyt.download.ytdlp import find_lyrics_video, run_yt_dlp_with_context
from spotyt.log import get_logger
from spotyt.store import initialize_download_state, mark_existing_file, should_skip_problem_song, update_download_state

logger = get_logger("download")

def get_song_duration_seconds(entry):
    """Song length from the Spotify data, in seconds"""
    duration_ms = (entry.get('spotify') or {}).get('duration_ms')
    return duration_ms / 1000 if duration_ms else None

def download_song_worker(song_data):
    """Download a song unless it is already on disk. Songs sharing a file run one at a time"""
    index, entry, total, output_dir, shared_context = song_data
    if shared_context['cancelled'].is_set():
        return "cancelled"

    filename = shared_context['filenames'][index - 1]
    file_path = os.path.join(output_dir, f"{filename}.mp3")
    spotify = entry.get('spotify') or {}

    with shared_context['file_locks'][filename]:
        if filename in shared_context['finished_files']:
            mark_existing_file(entry, file_path)
            logger.info(f"[{index}/{total}] Duplicate of a song from this run: {filename}")
            return "skipped"

        file_status = check_song_file(file_path, spotify)
        if file_status == COMPLETE:
            mark_existing_file(entry, file_path)
            logger.info(f"[{index}/{total}] Already downloaded: {filename}")
            return "skipped"
        if file_status == UNTAGGED and entry['download_state']['status'] == 'completed':
            # Download finished earlier, but the run stopped before tagging
            logger.info(f"[{index}/{total}] Already downloaded, adding tags: {filename}")
            result = {"status": "downloaded", "file_path": file_path, "entry": entry}
        else:
            result = _download_song(song_data, filename)

        if isinstance(result, dict):
            shared_context['finished_files'].add(filename)
        return result

def _download_song(song_data, safe_filename):
    """Download a single song with JSON state tracking"""
    index, entry, total, output_dir, shared_context = song_data
    thread_id = threading.get_ident() % 1000
    thread_name = threading.current_thread().name
    process_id = os.getpid()
    
    # Get song info early for logging
    spotify_name = entry.get('spotify', {}).get('name', 'Unknown')
    spotify_artists = entry.get('spotify', {}).get('artists', ['Unknown'])
    song_display = f"{spotify_name} by {', '.join(spotify_artists)}"
    
    logger.debug(f"Using filename: '{safe_filename}' for song: '{spotify_name}'")
    
    logger.debug(f"=== DOWNLOAD WORKER START === Song #{index}: '{song_display}' | Thread: {thread_name} (ID:{thread_id}) | PID: {process_id}")
    logger.debug(f"Download worker started for song {index}")
    
    # Initialize and check download state
    download_state = initialize_download_state(entry)
    
    # Check if this is a problem song that should be skipped
    if should_skip_problem_song(download_state):
        update_download_state(entry, 'skipped', error="High failure rate - automatic skip")
        logger.info(f"[{index}/{total}] Skipped: Problem song ({download_state['failure_count']}/{download_state['attempt_count']} failures)")
        return "skipped"
    
    # Extract song info (already done above for early logging)
    song_duration = get_song_duration_seconds(entry)
    
    logger.debug(f"=== SONG INFO === #{index} | Title: '{spotify_name}' | Artists: {spotify_artists} | Duration: {song_duration}s")
    logger.debug(f"Processing: {spotify_name} by {', '.join(spotify_artists)}")
    
    youtube = entry.get("youtube")
    if not youtube or not youtube.get("id") or not youtube["id"].get("videoId"):
        logger.error(f"=== MISSING VIDEO ID === Song #{index} '{song_display}' | Thread: {thread_name} | No YouTube metadata")
        logger.warning(f"Missing YouTube data for song {index}")
        logger.info(f"[{index}/{total}] Skipped: Missing YouTube metadata - {spotify_name}")
        return "skipped"

    video_id = youtube["id"]["videoId"]
    video_url = f"https://www.youtube.com/watch?v={video_id}"
    
    logger.debug(f"=== DOWNLOAD START === Song #{index} '{song_display}' | Thread: {thread_name} | URL: {video_url}")
    logger.info(f"[{index}/{total}] Downloading: {spotify_name} by {', '.join(spotify_artists)}")
    logger.debug(f"Video URL: {video_url}")

    # Get batch context for smart delay calculation  
    thread_count = shared_context.get('thread_count', 1)
    batch_failures = shared_context.get('batch_failures', 0)
    batch_attempts = shared_context.get('batch_attempts', 0)
    
    # Try primary download with thread-safe filename and context
    download_result = run_yt_dlp_with_context(
        video_url=video_url,
        output_dir=output_dir,
        audio_format="mp3",
        audio_quality="0",
        custom_filename=safe_filename,
        thread_count=thread_count,
        batch_failure_count=batch_failures,
        batch_attempt_count=batch_attempts,
        song_failure_count=download_state['failure_count'],
        song_attempt_count=download_state['attempt_count']
    )
    logger.debug(f"Download attempt with safe filename: '{safe_filename}'")
    
    logger.debug(f"Primary download result: {download_result.get('status', 'Unknown')}")

    # Ctrl+C also stops yt-dlp; don't count that as a failed attempt
    if download_result["status"] != 200 and shared_context['cancelled'].is_set():
        return "cancelled"

    # If primary download failed with YouTube blocking, try lyrics video fallback
    if download_result["status"] == 500:  # YouTube blocking detected
        logger.debug("Trying lyrics video fallback")
        logger.info(f"[{index}/{total}] Searching for lyrics video fallback...")
        
        lyrics_video_id = find_lyrics_video(
            song_name=spotify_name,
            artist_name=', '.join(spotify_artists),
            expected_duration=song_duration
        )
        
        if lyrics_video_id:
            lyrics_url = f"https://www.youtube.com/watch?v={lyrics_video_id}"
            logger.debug(f"Found lyrics video: {lyrics_url}")
            logger.info(f"[{index}/{total}] Trying lyrics video...")
            
            lyrics_result = run_yt_dlp_with_context(
                video_url=lyrics_url,
                output_dir=output_dir,
                audio_format="mp3",
                audio_quality="0",
                custom_filename=safe_filename,
                thread_count=thread_count,
                batch_failure_count=batch_failures,
                batch_attempt_count=batch_attempts,
                song_failure_count=download_state['failure_count'],
                song_attempt_count=download_state['attempt_count']
            )
            
            if lyrics_result["status"] == 200:
                logger.debug("Lyrics video download successful")
                logger.info(f"[{index}/{total}] Lyrics video download successful!")
                download_result = lyrics_result
            else:
                logger.warning("Lyrics video also failed")
        else:
            logger.warning("No suitable lyrics video found")

    # Update JSON state based on download result  
    if download_result["status"] == 200:
        # Success case handled below
        pass
    elif download_result["status"] == 500 and download_result.get("error") == "DL_BOT_DETECTED":
        # Bot detection case - update state with delay info
        delay_applied = download_result.get("delay_applied")
        update_download_state(entry, 'bot_detected', 
                            error="YouTube bot detection", 
                            delay_applied=delay_applied)
        # Update shared context for batch tracking
        with shared_context.get('lock', threading.Lock()):
            shared_context['batch_failures'] = shared_context.get('batch_failures', 0) + 1
            shared_context['batch_attempts'] = shared_context.get('batch_attempts', 0) + 1
        
        logger.warning(f"[{index}/{total}] Failed: Bot detected (delay: {delay_applied:.1f}s)")
        return "failed"
    else:
        # Other failure case
        update_download_state(entry, 'failed', error=download_result.get('error', 'Unknown error'))
        with shared_context.get('lock', threading.Lock()):
            shared_context['batch_failures'] = shared_context.get('batch_failures', 0) + 1
            shared_context['batch_attempts'] = shared_context.get('batch_attempts', 0) + 1
            
        logger.warning(f"[{index}/{total}] Failed: {download_result.get('error', 'Unknown error')}")
        return "failed"

    file_path = download_result["path"]
    if not os.path.isfile(file_path):
        update_download_state(entry, 'failed', error="Downloaded file not found")
        logger.error(f"[{index}/{total}] Failed: Downloaded file not found")
        return "failed"

    file_size = os.path.getsize(file_path)
    
    # Update JSON state for successful download
    update_download_state(entry, 'completed', file_path=file_path)
    
    # Update batch success tracking
    with shared_context.get('lock', threading.Lock()):
        shared_context['batch_attempts'] = shared_context.get('batch_attempts', 0) + 1
        # Note: batch_failures not incremented on success
    
    logger.debug(f"=== DOWNLOAD SUCCESS === Song #{index} '{song_display}' | Thread: {thread_name} | File: {os.path.basename(file_path)} | Size: {file_size} bytes")
    logger.debug(f"Download complete: {file_path} ({file_size} bytes)")
    logger.info(f"[{index}/{total}] Download complete: {os.path.basename(file_path)} (by {', '.join(spotify_artists)})")
    
    logger.debug(f"=== DOWNLOAD WORKER END === Song #{index} '{song_display}' | Thread: {thread_name} | Returning success")
    return {"status": "downloaded", "file_path": file_path, "entry": entry, "song_index": index, "song_name": song_display}

def process_metadata_worker(file_path, entry, thread_id):
    """Worker function for processing metadata and artwork"""
    current_thread = threading.current_thread()
    process_id = os.getpid()
    actual_thread_id = threading.get_ident() % 1000
    
    logger.debug(f"=== METADATA WORKER ENTRY === Worker: {thread_id} | Thread: {current_thread.name} (ID:{actual_thread_id}) | PID: {process_id}")
    logger.debug(f"File: {os.path.basename(file_path)} | Full path: {file_path}")
    logger.debug(f"Entry keys: {list(entry.keys()) if entry else 'None'}")
    logger.debug(f"Starting metadata processing for: {os.path.basename(file_path)}")
    
    # Check file before processing
    logger.debug(f"Checking file existence before metadata processing")
    if not os.path.isfile(file_path):
        logger.error(f"File not found before metadata: {file_path}")
        logger.debug(f"=== METADATA WORKER FAILED === Worker: {thread_id} | Reason: File missing")
        return "failed"
    
    file_size_before = os.path.getsize(file_path)
    logger.debug(f"File exists, size before metadata: {file_size_before} bytes")
    
    # Additional file validation
    if file_size_before == 0:
        logger.error(f"File is empty before metadata processing: {file_path}")
        logger.debug(f"=== METADATA WORKER FAILED === Worker: {thread_id} | Reason: File empty")
        return "failed"
    
    # Tag metadata
    logger.debug(f"=== ABOUT TO CALL TAGGER === File: {file_path}")
    logger.debug(f"Entry passed to tagger: {entry is not None}")
    logger.debug("Starting metadata tagging")
    
    try:
        tag_result = tag_from_enriched(entry, file_path)
        logger.debug(f"=== TAGGER RETURNED === Result: {tag_result}")
    except Exception as e:
        logger.error(f"=== TAGGER EXCEPTION === Error: {str(e)}")
        logger.debug(f"Exception details:", exc_info=True)
        return "failed"
    
    if tag_result["status"] != 200:
        logger.error(f"=== TAGGING FAILED === Error: {tag_result.get('error', 'Unknown error')}")
        logger.debug(f"Failed tag result: {tag_result}")
        return "failed"
    
    logger.debug("=== TAGGING COMPLETED SUCCESSFULLY ===")
    
    # Check file after tagging
    logger.debug(f"Verifying file after tagging")
    if not os.path.isfile(file_path):
        logger.error(f"=== FILE DISAPPEARED === After tagging: {file_path}")
        return "failed"
    
    file_size_after_tags = os.path.getsize(file_path)
    logger.debug(f"File size after tagging: {file_size_after_tags} bytes")
    logger.debug(f"Size change: {file_size_before} -> {file_size_after_tags} bytes")

    # Embed album art
    logger.debug(f"=== ABOUT TO CALL ARTWORK === File: {file_path}")
    logger.debug("Starting artwork embedding")
    
    try:
        art_result = embed_art_from_enriched(entry, file_path)
        logger.debug(f"=== ARTWORK RETURNED === Result: {art_result}")
    except Exception as e:
        logger.error(f"=== ARTWORK EXCEPTION === Error: {str(e)}")
        logger.debug(f"Exception details:", exc_info=True)
        return "failed"
    
    if art_result["status"] != 200:
        logger.error(f"Artwork embedding failed: {art_result.get('error', 'Unknown error')}")
        return "failed"
    
    logger.debug("Artwork embedding completed successfully")
    
    # Final file check
    if not os.path.isfile(file_path):
        logger.error(f"File disappeared after artwork")
        return "failed"
    
    file_size_final = os.path.getsize(file_path)
    logger.debug(f"Final file size: {file_size_final} bytes")
    logger.debug(f"Total size change: {file_size_before} -> {file_size_final} bytes")
    logger.debug(f"=== METADATA WORKER SUCCESS === Worker: {thread_id} | Thread: {current_thread.name} | File: {os.path.basename(file_path)}")
    
    return "success"
