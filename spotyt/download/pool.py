"""All songs of a playlist: threaded or one by one, saving progress after each."""
import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager

from spotyt.audio.files import assign_filenames
from spotyt.download.worker import download_song_worker, process_metadata_worker
from spotyt.log import get_logger
from spotyt.store import initialize_download_state, save_enriched_json

logger = get_logger("download")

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
