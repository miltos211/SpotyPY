import sys
import os
import json
import time
import threading
import argparse
import re
from pathlib import Path
from queue import Queue
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
import multiprocessing

# Setup path to .lib/
sys.path.append(os.path.join(os.path.dirname(__file__), '.lib'))

from spotyt.download.ytdlp import run_yt_dlp, run_yt_dlp_with_context, ensure_output_dir, find_lyrics_video
from spotyt.audio.tagger import tag_from_enriched
from spotyt.audio.artwork import embed_art_from_enriched

# Import logging utilities
from spotyt.log import create_logger

# Import path utilities
from utils.paths import PathValidator, validate_input_file, validate_directory

# Filenames and checks for existing files
from spotyt.audio.files import assign_filenames, check_song_file, COMPLETE, UNTAGGED

# Import CLI utilities
from utils.cli import add_common_arguments, validate_thread_count, create_standard_parser, COMMON_EPILOGS

# Initialize logger
logger = None

# Guards download_state while the JSON is being saved
state_lock = threading.RLock()

def print_menu():
    print("\n=== YouTube Music Fetcher (Threaded Mode) ===")
    print("1. Start download from enriched JSON (with threading)")
    print("2. Start download from enriched JSON (no threading)")
    print("0. Exit")

def prompt_path(prompt, must_exist=False):
    while True:
        path = input(f"{prompt.strip()} ").strip()
        logger.debug(f"User entered path: '{path}'")
        
        if not path:
            print(" Path cannot be empty.")
            continue
            
        if must_exist and not os.path.exists(path):
            logger.error(f"Path does not exist: {path}")
            print(" Path does not exist.")
            continue
            
        logger.debug(f"Path validated: {path}")
        return path

def prompt_thread_count():
    """Ask user for number of threads to use"""
    while True:
        try:
            count = input("Number of concurrent downloads (1-8, default 3): ").strip()
            if not count:
                return 3
            count = int(count)
            if 1 <= count <= 8:
                return count
            print(" Please enter a number between 1 and 8.")
        except ValueError:
            print(" Please enter a valid number.")

def load_enriched_json(path):
    logger.debug(f"Loading JSON from: {path}")
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        logger.debug(f"Successfully loaded JSON with {len(data)} entries")
        return data
    except Exception as e:
        logger.error(f"Failed to load JSON: {e}")
        print(f" Failed to load JSON: {e}")
        return None

def save_enriched_json(data, path):
    """Save download state. Writes a temp file first, so an interruption can't corrupt the JSON"""
    logger.debug(f"Saving JSON to: {path}")
    temp_path = f"{path}.tmp"
    try:
        with state_lock:
            content = json.dumps(data, indent=2, ensure_ascii=False)
        with open(temp_path, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(temp_path, path)
        logger.debug(f"Successfully saved JSON with {len(data)} entries")
        return True
    except Exception as e:
        logger.error(f"Failed to save JSON: {e}")
        return False

def create_shared_context(entries, thread_count):
    """State shared by all download workers"""
    filenames = assign_filenames(entries)
    for entry in entries:
        initialize_download_state(entry)
    return {
        'thread_count': thread_count,
        'batch_failures': 0,
        'batch_attempts': 0,
        'lock': threading.Lock(),
        'filenames': filenames,
        'file_locks': {name: threading.Lock() for name in filenames},
        'finished_files': set(),
        'cancelled': threading.Event()
    }

def initialize_download_state(entry):
    """Initialize download_state if it doesn't exist"""
    if 'download_state' not in entry:
        entry['download_state'] = {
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
    return entry['download_state']

def should_skip_problem_song(download_state, max_failure_rate=0.8):
    """Check if song should be skipped due to high failure rate"""
    if download_state['attempt_count'] >= 3:  # Only skip after multiple attempts
        failure_rate = download_state['failure_count'] / download_state['attempt_count']
        if failure_rate >= max_failure_rate:
            logger.warning(f"Skipping problem song - failure rate: {failure_rate:.1%} ({download_state['failure_count']}/{download_state['attempt_count']})")
            return True
    return False

def update_download_state(entry, status, error=None, file_path=None, delay_applied=None):
    """Update download_state with attempt results"""
    with state_lock:
        return _update_download_state(entry, status, error, file_path, delay_applied)

def _update_download_state(entry, status, error, file_path, delay_applied):
    download_state = initialize_download_state(entry)
    
    if status != 'skipped':  # skipping a song is not an attempt
        download_state['attempt_count'] += 1
    download_state['last_attempt'] = time.strftime('%Y-%m-%d %H:%M:%S')
    
    # Update based on status
    if status in ['failed', 'bot_detected']:
        download_state['failure_count'] += 1
        download_state['last_error'] = error
        download_state['status'] = 'failed'
    elif status == 'completed':
        download_state['status'] = 'completed'
        download_state['file_path'] = file_path
        download_state['completed_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
        if file_path and os.path.exists(file_path):
            download_state['file_size'] = os.path.getsize(file_path)
    elif status == 'skipped':
        download_state['status'] = 'skipped'
    
    # Track delays applied
    if delay_applied:
        download_state['delays_applied'].append({
            'delay': delay_applied,
            'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
        })
    
    return download_state

def get_song_duration_seconds(entry):
    """Extract song duration from Spotify data and convert to seconds"""
    try:
        spotify_data = entry.get('spotify', {})
        duration_ms = spotify_data.get('duration_ms')
        if duration_ms:
            duration_seconds = duration_ms / 1000
            return duration_seconds
    except Exception as e:
        return None
    return None

def process_single_song_complete(song_data):
    """
    Process a single song from start to finish (download + metadata + artwork)
    This runs in its own thread
    """
    index, entry, total, output_dir, shared_context = song_data
    thread_id = threading.get_ident() % 1000  # Short thread ID for logging
    
    logger.debug(f"=== Starting complete processing for song {index}/{total} ===")
    
    try:
        # Phase 1: Download
        download_result = download_song_worker(song_data)
        
        if isinstance(download_result, dict) and download_result["status"] == "downloaded":
            logger.debug(f"Download successful, proceeding to metadata")
            
            # Phase 2: Process metadata and artwork
            metadata_result = process_metadata_worker(download_result["file_path"], download_result["entry"], thread_id)
            
            if metadata_result == "success":
                logger.debug(f"Song {index} completed successfully")
                return {"status": "success", "index": index, "path": download_result["file_path"]}
            else:
                logger.error(f"Metadata failed for song {index}")
                return {"status": "metadata_failed", "index": index}
        else:
            logger.error(f"Download failed for song {index}: {download_result}")
            return {"status": download_result, "index": index}
            
    except Exception as e:
        logger.error(f"Exception in song {index}: {e}")
        return {"status": "exception", "index": index, "error": str(e)}

def mark_existing_file(entry, file_path):
    """Record a file that is already on disk, without counting a download attempt"""
    with state_lock:
        download_state = initialize_download_state(entry)
        download_state['status'] = 'completed'
        download_state['file_path'] = file_path
        download_state['file_size'] = os.path.getsize(file_path)
        download_state['completed_at'] = download_state['completed_at'] or time.strftime('%Y-%m-%d %H:%M:%S')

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

@contextmanager
def download_pool(max_workers, shared_context, save_progress):
    """Thread pool that, on Ctrl+C, drops queued songs and saves progress"""
    executor = ThreadPoolExecutor(max_workers=max_workers)
    try:
        yield executor
    except KeyboardInterrupt:
        shared_context['cancelled'].set()
        logger.warning("Interrupted - stopping downloads and saving progress")
        save_progress()
        executor.shutdown(wait=True, cancel_futures=True)
        save_progress()  # Include downloads that were still finishing
        raise
    finally:
        executor.shutdown(wait=True)

def process_songs_threaded(entries, output_dir, max_workers=3, json_path=None):
    """Process songs using hybrid approach: threaded downloads, sequential metadata with JSON state tracking"""
    logger.debug(f"=== HYBRID PROCESSING START === Workers: {max_workers}, Songs: {len(entries)}, PID: {os.getpid()}")
    logger.debug(f"Output directory: {output_dir}")
    logger.debug(f"JSON state tracking: {'enabled' if json_path else 'disabled'}")
    
    # Create shared context for batch tracking and thread coordination
    shared_context = create_shared_context(entries, max_workers)
    
    # Log all song assignments upfront
    logger.debug(f"=== SONG ASSIGNMENT TABLE ===")
    for i, entry in enumerate(entries):
        song_name = entry.get('spotify', {}).get('name', 'Unknown')
        song_artists = entry.get('spotify', {}).get('artists', ['Unknown'])
        download_state = entry.get('download_state', {})
        status = download_state.get('status', 'pending')
        attempts = download_state.get('attempt_count', 0)
        failures = download_state.get('failure_count', 0)
        logger.debug(f"Song #{i+1}: '{song_name}' by {', '.join(song_artists)} | Status: {status} ({failures}/{attempts} failures)")
    logger.debug(f"=== END SONG ASSIGNMENT TABLE ===")
    
    logger.debug(f"Starting hybrid processing with {max_workers} download workers")
    
    total = len(entries)
    results = {"success": 0, "failed": 0, "skipped": 0, "metadata_failed": 0}
    downloaded_files = []
    
    # Prepare song data for workers (now includes shared_context)
    song_data_list = [(i+1, entry, total, output_dir, shared_context) for i, entry in enumerate(entries)]
    logger.debug(f"=== PREPARED SONG DATA === {len(song_data_list)} song data tuples created with shared context")
    
    logger.info(f"Processing {total} songs with {max_workers} concurrent download threads...")
    
    # Phase 1: Threaded downloads
    logger.debug(f"=== THREAD POOL START === Creating ThreadPoolExecutor with {max_workers} workers | PID: {os.getpid()}")
    def save_progress():
        if json_path:
            save_enriched_json(entries, json_path)

    with download_pool(max_workers, shared_context, save_progress) as executor:
        logger.debug(f"=== SUBMITTING TASKS === About to submit {len(song_data_list)} download tasks")
        
        # Submit all download tasks with detailed logging
        future_to_song = {}
        for i, song_data in enumerate(song_data_list):
            song_index, entry, total, output_dir, shared_context = song_data
            song_name = entry.get('spotify', {}).get('name', 'Unknown')
            future = executor.submit(download_song_worker, song_data)
            future_to_song[future] = song_data
            logger.debug(f"=== TASK SUBMITTED === #{song_index}: '{song_name}' | Future ID: {id(future)}")
        
        logger.debug(f"=== ALL TASKS SUBMITTED === {len(future_to_song)} tasks queued for execution")
        
        # Process completed downloads with enhanced tracking
        completed_count = 0
        for future in as_completed(future_to_song):
            completed_count += 1
            logger.debug(f"=== TASK COMPLETED === {completed_count}/{len(future_to_song)} | Future ID: {id(future)}")
            song_data = future_to_song[future]
            song_index = song_data[0]
            song_entry = song_data[1]
            song_name = song_entry.get('spotify', {}).get('name', 'Unknown')
            logger.debug(f"=== PROCESSING RESULT === Song #{song_index}: '{song_name}' | Future ID: {id(future)}")
            
            try:
                download_result = future.result()
                logger.debug(f"=== FUTURE RESULT === Song #{song_index}: Status = {type(download_result).__name__}")
                
                if isinstance(download_result, dict) and download_result["status"] == "downloaded":
                    downloaded_files.append((song_index, download_result["file_path"], download_result["entry"]))
                    logger.debug(f"=== DOWNLOAD SUCCESS === Song #{song_index}: '{song_name}' | File: {os.path.basename(download_result['file_path'])}")
                    logger.info(f"✓ [{song_index}/{total}] Downloaded: {os.path.basename(download_result['file_path'])}")
                elif download_result == "skipped":
                    results["skipped"] += 1
                    logger.debug(f"=== DOWNLOAD SKIPPED === Song #{song_index}: '{song_name}'")
                    logger.info(f"⚠ [{song_index}/{total}] Skipped")
                else:
                    results["failed"] += 1
                    logger.debug(f"=== DOWNLOAD FAILED === Song #{song_index}: '{song_name}' | Result: {download_result}")
                    logger.warning(f"✗ [{song_index}/{total}] Download failed")
                    
            except Exception as e:
                results["failed"] += 1
                logger.error(f"=== FUTURE EXCEPTION === Song #{song_index}: '{song_name}' | Error: {e}")
                logger.debug(f"Exception details:", exc_info=True)
                logger.error(f"✗ [{song_index}/{total}] Download exception: {str(e)}")
                download_result = "failed"

            if download_result != "skipped":
                save_progress()
    
    logger.debug(f"=== THREAD POOL END === All download tasks completed | Downloaded: {len(downloaded_files)}, Failed: {results['failed']}, Skipped: {results['skipped']}")
    
    # Save JSON state after download phase
    if json_path:
        logger.debug("Saving JSON state after download phase")
        if save_enriched_json(entries, json_path):
            logger.info(f"JSON state saved after downloads: {len(entries)} entries")
        else:
            logger.warning("Failed to save JSON state after downloads")
    
    # Phase 2: Sequential metadata and artwork processing
    if downloaded_files:
        logger.debug(f"=== METADATA PHASE START === Processing {len(downloaded_files)} downloaded files sequentially")
        logger.info(f"Processing metadata and artwork sequentially for {len(downloaded_files)} downloaded songs...")
        
        # CRITICAL FIX: Sort downloaded files by song_index to ensure correct metadata assignment
        # Previously files were processed in random completion order, causing metadata cross-contamination
        downloaded_files.sort(key=lambda x: x[0])  # Sort by song_index (first element of tuple)
        logger.debug(f"=== SORTED DOWNLOAD LIST === Files sorted by song index for correct metadata assignment")
        
        for metadata_task_num, (song_index, file_path, entry) in enumerate(downloaded_files, 1):
            song_name = entry.get('spotify', {}).get('name', 'Unknown')
            logger.debug(f"=== METADATA TASK START === {metadata_task_num}/{len(downloaded_files)} | Song #{song_index}: '{song_name}' | File: {os.path.basename(file_path)}")
            try:
                logger.info(f"[{song_index}/{total}] Processing metadata: {os.path.basename(file_path)}")
                metadata_result = process_metadata_worker(file_path, entry, f"sequential-{metadata_task_num}")
                
                if metadata_result == "success":
                    results["success"] += 1
                    logger.debug(f"=== METADATA SUCCESS === {metadata_task_num}/{len(downloaded_files)} | Song #{song_index}: '{song_name}'")
                    logger.info(f"✓ [{song_index}/{total}] Complete: {os.path.basename(file_path)}")
                else:
                    results["metadata_failed"] += 1
                    logger.debug(f"=== METADATA FAILED === {metadata_task_num}/{len(downloaded_files)} | Song #{song_index}: '{song_name}' | Result: {metadata_result}")
                    logger.warning(f"⚠ [{song_index}/{total}] Downloaded but metadata failed")
                    
            except Exception as e:
                results["metadata_failed"] += 1
                logger.error(f"=== METADATA EXCEPTION === {metadata_task_num}/{len(downloaded_files)} | Song #{song_index}: '{song_name}' | Error: {e}")
                logger.debug(f"Exception details:", exc_info=True)
                logger.error(f"⚠ [{song_index}/{total}] Metadata exception: {str(e)}")
    
    logger.debug(f"=== METADATA PHASE END === All metadata processing completed")
    
    # Final JSON state save
    if json_path:
        logger.debug("Final JSON state save")
        if save_enriched_json(entries, json_path):
            logger.info(f"Final JSON state saved: {len(entries)} entries")
            
            # Log final statistics
            completed_count = sum(1 for entry in entries if entry.get('download_state', {}).get('status') == 'completed')
            failed_count = sum(1 for entry in entries if entry.get('download_state', {}).get('status') == 'failed')
            skipped_count = sum(1 for entry in entries if entry.get('download_state', {}).get('status') == 'skipped')
            
            logger.info(f"JSON state summary - Completed: {completed_count}, Failed: {failed_count}, Skipped: {skipped_count}")
        else:
            logger.error("Failed to save final JSON state")
    
    return results

def process_songs_sequential(entries, output_dir, json_path=None):
    """Process songs sequentially (original method)"""
    logger.debug("Starting sequential processing")
    
    total = len(entries)
    downloaded = []
    skipped = failed = 0

    logger.debug(f"Starting download phase for {total} tracks")
    logger.info(f"Downloading {total} tracks sequentially...")
    
    # Create basic shared context for sequential mode
    shared_context = create_shared_context(entries, 1)
    
    # Download phase
    for i, entry in enumerate(entries, 1):
        song_data = (i, entry, total, output_dir, shared_context)
        result = download_song_worker(song_data)
        
        if isinstance(result, dict) and result["status"] == "downloaded":
            downloaded.append(result)
        elif result == "skipped":
            skipped += 1
        else:
            failed += 1

        if json_path and result != "skipped":
            save_enriched_json(entries, json_path)

    # Skipped songs may have updated state too
    if json_path:
        save_enriched_json(entries, json_path)

    logger.debug(f"Download phase complete. Downloaded: {len(downloaded)}, Skipped: {skipped}, Failed: {failed}")
    logger.info(f"Starting metadata embedding...")

    # Metadata phase
    done = 0
    for i, item in enumerate(downloaded, 1):
        logger.info(f"[{i}/{len(downloaded)}] Processing: {os.path.basename(item['file_path'])}")
        result = process_metadata_worker(item["file_path"], item["entry"], "main")
        
        if result == "success":
            done += 1
        else:
            failed += 1

    return {"success": done, "failed": failed, "skipped": skipped, "metadata_failed": 0}

def parse_arguments():
    """Parse command line arguments"""
    epilog = COMMON_EPILOGS["downloader"].format(script="yt_FetchMK1.py")
    parser = create_standard_parser(
        description='Download audio files from enriched YouTube Music data',
        epilog=epilog
    )
    
    # Add common arguments (input, output, threads, quiet)
    add_common_arguments(parser, script_type="io")
    
    # Add script-specific arguments
    parser.add_argument('--artwork-dir', type=str,
                        help='Temporary artwork directory (default: same as output)')
    
    return parser.parse_args()

def run_cli_mode(args):
    """Run in CLI mode with provided arguments"""
    logger.info("CLI Mode Started")
    logger.debug(f"Input: {args.input}")
    logger.debug(f"Output: {args.output}")
    logger.debug(f"Threads: {args.threads}")
    
    # Validate input file
    is_valid, input_path, error = validate_input_file(args.input, extensions=['.json'])
    if not is_valid:
        logger.error(f"Invalid input file: {error}")
        return False
    
    logger.debug(f"Validated input file: {input_path}")
    
    # Validate and set up directories
    is_valid, output_dir, error = validate_directory(args.output, create=True)
    if not is_valid:
        logger.error(f"Invalid output directory: {error}")
        return False
    
    if args.artwork_dir:
        is_valid, artwork_dir, error = validate_directory(args.artwork_dir, create=True)
        if not is_valid:
            logger.error(f"Invalid artwork directory: {error}")
            return False
    else:
        artwork_dir = output_dir
    
    logger.debug(f"Validated directories - Output: {output_dir}, Artwork: {artwork_dir}")
    
    # Load data
    entries = load_enriched_json(str(input_path))
    if not entries:
        logger.error("No entries loaded from JSON file")
        return False
    
    # Validate thread count
    thread_count = args.threads
    is_valid, error = validate_thread_count(thread_count, max_threads=8)
    if not is_valid:
        logger.error(error)
        return False
    
    logger.info(f"Processing {len(entries)} tracks...")
    
    # Process tracks
    start_time = time.time()
    
    if thread_count == 0:
        logger.info("Using sequential processing")
        results = process_songs_sequential(entries, str(output_dir), json_path=str(input_path))
    else:
        logger.info(f"Using threaded processing with {thread_count} workers")
        logger.info(f"JSON state tracking enabled: {str(input_path)}")
        results = process_songs_threaded(entries, str(output_dir), thread_count, json_path=str(input_path))
    
    end_time = time.time()
    duration = end_time - start_time
    
    # Print results
    print(f"\n=== Summary ===")
    print(f" Success: {results['success']}")
    print(f" Failed: {results['failed']}")
    print(f" Skipped: {results['skipped']}")
    if results['metadata_failed'] > 0:
        print(f" Metadata Failed: {results['metadata_failed']}")
    print(f" Time: {duration:.2f} seconds")
    
    logger.info(f"Processing completed in {duration:.2f}s - Success: {results['success']}, Failed: {results['failed']}, Skipped: {results['skipped']}")
    
    return results['success'] > 0 or results['skipped'] > 0  # Success if any files processed

def run_interactive_mode():
    """Run in interactive menu mode"""
    logger.debug("=== Interactive Mode Started ===")
    logger.debug(f"Python version: {sys.version}")
    logger.debug(f"Working directory: {os.getcwd()}")
    logger.debug(f"Script path: {__file__}")
    
    while True:
        print_menu()
        choice = input("Choose an option: ").strip()
        logger.debug(f"User choice: '{choice}'")

        if choice in ["1", "2"]:
            logger.debug("Starting download process")
            
            json_path = prompt_path("Enter path to enriched JSON:", must_exist=True)
            output_dir = prompt_path("Enter output directory for audio files:")
            artwork_tmp = prompt_path("Enter temporary artwork folder (can be same as output):")

            logger.debug(f"Paths configured - JSON: {json_path}, Output: {output_dir}, Artwork: {artwork_tmp}")

            logger.debug("Ensuring output directories exist")
            ensure_output_dir(output_dir)
            ensure_output_dir(artwork_tmp)
            logger.debug("Directories created/verified")

            entries = load_enriched_json(json_path)
            if not entries:
                logger.warning("No entries loaded, returning to menu")
                continue

            start_time = time.time()
            
            if choice == "1":  # Threaded
                thread_count = prompt_thread_count()
                logger.debug(f"Using {thread_count} threads")
                logger.info(f"JSON state tracking enabled: {json_path}")
                results = process_songs_threaded(entries, output_dir, thread_count, json_path=json_path)
            else:  # Sequential
                results = process_songs_sequential(entries, output_dir, json_path=json_path)

            end_time = time.time()
            duration = end_time - start_time
            
            logger.debug(f"All processing complete in {duration:.2f} seconds")
            print(f"\n=== Summary ===")
            print(f" Success: {results['success']}")
            print(f" Failed: {results['failed']}")
            print(f" Skipped: {results['skipped']}")
            if results['metadata_failed'] > 0:
                print(f" Metadata Failed: {results['metadata_failed']}")
            print(f" Time: {duration:.2f} seconds")

        elif choice == "0":
            logger.debug("User chose to exit")
            print(" Goodbye!")
            break
        else:
            logger.debug(f"Invalid choice: {choice}")
            print(" Invalid option. Try again.")

def main():
    global logger
    args = parse_arguments()
    
    # Initialize logger with configurable debug level
    from spotyt.log import setup_logging, LoggerAdapter
    log_level = "DEBUG" if args.debug else "INFO"
    setup_logging("yt_fetch", level=log_level, quiet=args.quiet)
    logger = LoggerAdapter("yt_fetch")
    
    logger.info("YouTube Music Fetcher started")
    logger.debug(f"Arguments: {vars(args)}")
    
    try:
        # Check if CLI arguments were provided
        if args.input and args.output:
            # CLI mode
            logger.info("Running in CLI mode")
            success = run_cli_mode(args)
            logger.info(f"CLI mode completed: {'success' if success else 'failure'}")
            sys.exit(0 if success else 1)
        else:
            # Interactive mode (if missing required args for CLI)
            if args.input or args.output or args.threads > 0:
                logger.error("For CLI mode, both --input and --output are required")
                print("ERROR: For CLI mode, both --input and --output are required")
                print("Run without arguments for interactive mode")
                sys.exit(1)
            logger.info("Running in interactive mode")
            run_interactive_mode()
    except KeyboardInterrupt:
        logger.info("Application interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()