"""All songs of a playlist: threaded or one by one, saving progress after each."""
import os
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager

from spotyt.audio.files import assign_filenames, remove_leftovers
from spotyt.config import DEFAULT_THREADS
from spotyt.download.worker import add_tags_and_artwork, download_song, get_song_names
from spotyt.errors import FileError
from spotyt.log import get_logger
from spotyt.store import get_download_state, save_tracks

logger = get_logger("download")

def create_shared_context(entries, thread_count, output_dir=None):
    """State shared by all download workers"""
    if output_dir:
        remove_leftovers(output_dir)
    filenames = assign_filenames(entries, output_dir)
    for entry in entries:
        get_download_state(entry)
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

def download_threaded(entries, output_dir, max_workers=DEFAULT_THREADS, json_path=None, on_progress=None):
    """Download several songs at the same time, then add tags and artwork one by one. on_progress(done, total, entry)"""
    shared_context = create_shared_context(entries, max_workers, output_dir)
    _log_songs(entries)

    total = len(entries)
    results = {"success": 0, "failed": 0, "skipped": 0, "metadata_failed": 0}
    downloaded = []

    def save_progress():
        if json_path:
            _save(entries, json_path)

    logger.info(f"Processing {total} songs with {max_workers} concurrent download threads...")
    with download_pool(max_workers, shared_context, save_progress) as executor:
        futures = {executor.submit(download_song, (index, entry, total, output_dir, shared_context)): index
                   for index, entry in enumerate(entries, 1)}
        for done, future in enumerate(as_completed(futures), 1):
            index = futures[future]
            result = _get_result(future, index, entries)
            if isinstance(result, dict):
                downloaded.append((index, result))
            else:
                results["skipped" if result == "skipped" else "failed"] += 1
            _finish_song(entries, index, result, done, json_path, on_progress)

    if json_path:
        _save_after_downloads(entries, json_path)

    if downloaded:
        logger.info(f"Processing metadata and artwork sequentially for {len(downloaded)} downloaded songs...")
        for index, song in sorted(downloaded, key=lambda item: item[0]):
            results[_add_metadata(index, total, song)] += 1

    if json_path:
        _save_final_state(entries, json_path)
    return results

def _log_songs(entries):
    for index, entry in enumerate(entries, 1):
        title, artists = get_song_names(entry)
        state = entry['download_state']
        logger.debug(f"Song #{index}: '{title}' by {artists} | Status: {state['status']} ({state['failure_count']}/{state['attempt_count']} failures)")

def _get_result(future, index, entries):
    """The result of download_song. A crash counts as a failed song, so the others continue"""
    total = len(entries)
    try:
        result = future.result()
    except Exception as e:
        logger.error(f"=== FUTURE EXCEPTION === Song #{index}: '{get_song_names(entries[index - 1])[0]}' | Error: {e}")
        logger.debug("Exception details:", exc_info=True)
        logger.error(f"✗ [{index}/{total}] Download exception: {str(e)}")
        return "failed"

    if isinstance(result, dict):
        logger.info(f"✓ [{index}/{total}] Downloaded: {os.path.basename(result['file_path'])}")
    elif result == "skipped":
        logger.info(f"⚠ [{index}/{total}] Skipped")
    else:
        logger.debug(f"Song #{index}: {result}")
        logger.warning(f"✗ [{index}/{total}] Download failed")
    return result

def _finish_song(entries, index, result, done, json_path, on_progress):
    """Saves the progress and reports it"""
    if json_path and result != "skipped":
        _save(entries, json_path)
    if on_progress:
        on_progress(done, len(entries), entries[index - 1])

def _add_metadata(index, total, song):
    """Returns "success" or "metadata_failed" """
    name = os.path.basename(song["file_path"])
    logger.info(f"[{index}/{total}] Processing metadata: {name}")
    try:
        if add_tags_and_artwork(song["file_path"], song["entry"]) == "success":
            logger.info(f"✓ [{index}/{total}] Complete: {name}")
            return "success"
        logger.warning(f"⚠ [{index}/{total}] Downloaded but metadata failed")
    except Exception as e:
        logger.error(f"=== METADATA EXCEPTION === Song #{index}: '{get_song_names(song['entry'])[0]}' | Error: {e}")
        logger.debug("Exception details:", exc_info=True)
        logger.error(f"⚠ [{index}/{total}] Metadata exception: {str(e)}")
    return "metadata_failed"

def _save(entries, json_path):
    """Returns False if it fails. That never stops the downloads"""
    try:
        save_tracks(entries, json_path)
        return True
    except FileError as e:
        logger.error(str(e))
        return False

def _save_after_downloads(entries, json_path):
    if _save(entries, json_path):
        logger.info(f"JSON state saved after downloads: {len(entries)} entries")
    else:
        logger.warning("Failed to save JSON state after downloads")

def _save_final_state(entries, json_path):
    """Raises FileError: without this file, the next run doesn't know what happened"""
    save_tracks(entries, json_path)
    logger.info(f"Final JSON state saved: {len(entries)} entries")
    count = Counter(entry['download_state']['status'] for entry in entries)
    logger.info(f"JSON state summary - Completed: {count['completed']}, Failed: {count['failed']}, Skipped: {count['skipped']}")

def download_sequential(entries, output_dir, json_path=None, on_progress=None):
    """Process songs sequentially (original method). on_progress(done, total, entry)"""
    logger.debug("Starting sequential processing")
    
    total = len(entries)
    downloaded = []
    skipped = failed = 0

    logger.debug(f"Starting download phase for {total} tracks")
    logger.info(f"Downloading {total} tracks sequentially...")
    
    # Create basic shared context for sequential mode
    shared_context = create_shared_context(entries, 1, output_dir)
    
    # Download phase
    for i, entry in enumerate(entries, 1):
        song_data = (i, entry, total, output_dir, shared_context)
        result = download_song(song_data)
        
        if isinstance(result, dict) and result["status"] == "downloaded":
            downloaded.append(result)
        elif result == "skipped":
            skipped += 1
        else:
            failed += 1

        _finish_song(entries, i, result, i, json_path, on_progress)

    # Skipped songs may have updated state too
    if json_path:
        _save(entries, json_path)

    logger.debug(f"Download phase complete. Downloaded: {len(downloaded)}, Skipped: {skipped}, Failed: {failed}")
    logger.info(f"Starting metadata embedding...")

    # Metadata phase
    done = 0
    for i, item in enumerate(downloaded, 1):
        logger.info(f"[{i}/{len(downloaded)}] Processing: {os.path.basename(item['file_path'])}")
        result = add_tags_and_artwork(item["file_path"], item["entry"])
        
        if result == "success":
            done += 1
        else:
            failed += 1

    if json_path:
        _save_final_state(entries, json_path)
    return {"success": done, "failed": failed, "skipped": skipped, "metadata_failed": 0}
