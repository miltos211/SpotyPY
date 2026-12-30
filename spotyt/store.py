"""The JSON file with all songs, and the download state kept for each of them."""
import json
import os
import threading
import time

from spotyt.errors import FileError
from spotyt.log import get_logger

logger = get_logger("store")

# Guards download_state while the JSON is being saved
state_lock = threading.RLock()

def load_tracks(path):
    """Raises FileError"""
    logger.debug(f"Loading JSON from: {path}")
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        logger.debug(f"Successfully loaded JSON with {len(data)} entries")
        return data
    except Exception as e:
        raise FileError(f"Failed to load JSON: {e}") from e

def save_tracks(data, path):
    """Writes a temp file first, so an interruption can't corrupt the JSON. Raises FileError"""
    logger.debug(f"Saving JSON to: {path}")
    temp_path = f"{path}.tmp"
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with state_lock:
            content = json.dumps(data, indent=2, ensure_ascii=False)
        with open(temp_path, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(temp_path, path)
        logger.debug(f"Successfully saved JSON with {len(data)} entries")
    except Exception as e:
        raise FileError(f"Failed to save JSON: {e}") from e

def get_download_state(entry):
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
    download_state = get_download_state(entry)
    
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

def mark_existing_file(entry, file_path):
    """Record a file that is already on disk, without counting a download attempt"""
    with state_lock:
        download_state = get_download_state(entry)
        download_state['status'] = 'completed'
        download_state['file_path'] = file_path
        download_state['file_size'] = os.path.getsize(file_path)
        download_state['completed_at'] = download_state['completed_at'] or time.strftime('%Y-%m-%d %H:%M:%S')
