"""The JSON file with all songs, and the download state kept for each of them."""
import json
import marshal
import os
import re
import threading
import time
import uuid
from pathlib import Path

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

def _as_json(data):
    return json.dumps(data, indent=2, ensure_ascii=False)

class SongTexts:
    """
    Makes the same text as _as_json(), for saving again and again during the downloads. Songs are only turned into text
    again if their download state changed. Other changes are not noticed, so the last save has to be a normal one
    """
    def __init__(self):
        self._known = {}  # position -> (state, text)

    def as_json(self, songs):
        return "[\n  " + ",\n  ".join(self._text(position, song) for position, song in enumerate(songs)) + "\n]"

    def _text(self, position, song):
        state = marshal.dumps(song["download_state"])
        known_state, text = self._known.get(position, (None, None))
        if state != known_state:
            text = _as_json(song).replace("\n", "\n  ")
            self._known[position] = state, text
        return text

def save_tracks(data, path, texts=None):
    """
    Writes a temp file of its own first, so an interruption or a second run can't corrupt the JSON. Raises FileError
    texts: a SongTexts, to be faster
    """
    logger.debug(f"Saving JSON to: {path}")
    temp_path = f"{path}.{uuid.uuid4().hex}.tmp"
    before = file_version(path)
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with state_lock:
            content = texts.as_json(data) if texts else _as_json(data)
        with open(temp_path, "w", encoding="utf-8") as f:
            if before:
                os.chmod(temp_path, os.stat(path).st_mode & 0o777)  # a private file stays private
            f.write(content)
        os.replace(temp_path, path)
        logger.debug(f"Successfully saved JSON with {len(data)} entries")
    except Exception as e:
        raise FileError(f"Failed to save JSON to {path}: {e}") from e
    finally:
        Path(temp_path).unlink(missing_ok=True)

def remove_temp_files(path):
    """Those of a run that was killed. Only while the path is locked"""
    path = Path(path)
    for file in path.parent.glob("*.tmp"):
        if re.fullmatch(re.escape(path.name) + r"(\.[0-9a-f]{32})?\.tmp", file.name):
            file.unlink(missing_ok=True)

def file_version(path):
    """Changes when the file is saved. Empty if there is no file"""
    try:
        info = os.stat(path)
    except OSError:
        return ()
    return info.st_mtime_ns, info.st_size, info.st_ino

def get_download_state(entry):
    """The state of a song. Adds what is missing"""
    state = entry.setdefault('download_state', {})
    if isinstance(state, dict):
        for key, value in _new_state().items():
            if state.get(key) is None:
                state[key] = value
    return state

def _new_state():
    return {
        "status": "pending",
        "attempt_count": 0,
        "failure_count": 0,
        "last_error": None,
        "last_attempt": None,
        "file_path": None,
        "file_size": None,
        "completed_at": None
    }

def forget_unfair_failures(download_state):
    """Earlier versions blamed the song when yt-dlp wasn't installed, or when YouTube blocked us"""
    with state_lock:
        _forget_unfair_failures(download_state)

def _forget_unfair_failures(download_state):
    blocks = len(download_state.pop('delays_applied', None) or [])  # one for each bot check
    for count in ('attempt_count', 'failure_count'):
        download_state[count] = max(0, download_state[count] - blocks)
    if re.search(r"No such file or directory: '?yt-dlp|WinError 2\b|rate-limited by YouTube|requiring a captcha", download_state.get('last_error') or ""):
        download_state.update(attempt_count=0, failure_count=0, last_error=None)

def should_skip_problem_song(download_state, max_failure_rate=0.8):
    """Check if song should be skipped due to high failure rate"""
    if download_state['attempt_count'] >= 3:  # Only skip after multiple attempts
        failure_rate = download_state['failure_count'] / download_state['attempt_count']
        if failure_rate >= max_failure_rate:
            logger.warning(f"Skipping problem song - failure rate: {failure_rate:.1%} ({download_state['failure_count']}/{download_state['attempt_count']})")
            return True
    return False

def update_download_state(entry, status, error=None, file_path=None):
    """Update download_state with attempt results. status: completed, failed, blocked, skipped or no_connection"""
    with state_lock:
        return _update_download_state(entry, status, error, file_path)

def _update_download_state(entry, status, error, file_path):
    download_state = get_download_state(entry)
    
    if status not in ('skipped', 'no_connection', 'blocked'):  # says nothing about the song
        download_state['attempt_count'] += 1
    download_state['last_attempt'] = time.strftime('%Y-%m-%d %H:%M:%S')
    
    # Update based on status
    if status == 'failed':
        download_state['failure_count'] += 1
        download_state['last_error'] = error
        download_state['status'] = 'failed'
    elif status in ('no_connection', 'blocked'):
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
    
    return download_state

def remember_replacement(entry, video_id):
    """The video that was downloaded because the one found by the search doesn't work. None if that one works"""
    with state_lock:
        download_state = get_download_state(entry)
        download_state.pop("replacement_video_id", None)
        if video_id:
            download_state["replacement_video_id"] = video_id

def mark_existing_file(entry, file_path):
    """Record a file that is already on disk, without counting a download attempt"""
    with state_lock:
        download_state = get_download_state(entry)
        download_state['status'] = 'completed'
        download_state['file_path'] = file_path
        download_state['file_size'] = os.path.getsize(file_path)
        download_state['completed_at'] = download_state['completed_at'] or time.strftime('%Y-%m-%d %H:%M:%S')
