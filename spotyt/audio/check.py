"""Looks for broken and wrong MP3s: plays each one without sound and compares its length. Changes nothing."""
import os
import re
import shutil
import subprocess
from threading import Event

from mutagen.mp3 import MP3

from spotyt.audio.files import COMPLETE, DAMAGED, NO_COVER, assign_filenames, check_entry_file
from spotyt.errors import ToolMissing
from spotyt.log import get_logger
from spotyt.settings import Search
from spotyt.threads import as_finished, worker_pool

logger = get_logger("check")

CUT_OFF = 2  # seconds that can be missing at the end. The length in the file is not always exact

def _play(path):
    """Returns (how many seconds could be played, the first problem or "")"""
    command = ["ffmpeg", "-v", "error", "-nostdin", "-threads", "1", "-i", path, "-map", "0:a", "-f", "null", "-progress", "pipe:1", "-"]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    times = re.findall(r"^out_time_us=(\d+)", result.stdout, re.MULTILINE)
    problems = result.stderr.strip().splitlines() or ([f"ffmpeg stopped ({result.returncode})"] if result.returncode else [])
    return int(times[-1]) / 1_000_000 if times else 0, problems[0] if problems else ""

def _wrong_length(song, played, most):
    """Such as "40 seconds too long", or "" """
    expected = (song["spotify"].get("duration_ms") or 0) / 1000
    if not expected or most is None or abs(played - expected) <= most:
        return ""
    return f"{abs(played - expected):.0f} seconds too {'long' if played > expected else 'short'}"

def _examine(song, path, most):
    """Returns (result, explanation), see check_songs()"""
    status = check_entry_file(path, song)
    if status == DAMAGED:
        return "broken", "not a readable MP3"
    if status not in (COMPLETE, NO_COVER):
        return "missing", ""
    length = MP3(path).info.length
    played, problem = _play(path)
    if problem or played < length - CUT_OFF:
        return "broken", problem or f"ends after {played:.0f} of {length:.0f} seconds"
    difference = _wrong_length(song, played, most)
    return ("wrong_length", difference) if difference else ("fine", "")

def check_songs(songs, folder, threads=1, most=Search.max_length_difference, on_progress=None):
    """
    most: how many seconds a song can be longer or shorter than on Spotify. None: don't compare
    on_progress(done, total, song, result, explanation) is called after each song.
    Returns {"fine", "broken", "wrong_length", "missing"}, each with a list of songs. missing: not downloaded.
    Raises ToolMissing without ffmpeg
    """
    if not shutil.which("ffmpeg"):
        raise ToolMissing("ffmpeg is needed to check songs: https://ffmpeg.org")
    results, stop = {"fine": [], "broken": [], "wrong_length": [], "missing": []}, Event()

    def check(song, name):
        return None if stop.is_set() else _examine(song, os.path.join(folder, f"{name}.mp3"), most)

    with worker_pool(threads or 1, on_stop=stop.set) as executor:
        futures = {executor.submit(check, song, name): song for song, name in zip(songs, assign_filenames(songs, folder))}
        for done, future in enumerate(as_finished(futures), 1):
            song, (result, explanation) = futures[future], future.result()
            results[result].append(song)
            if on_progress:
                on_progress(done, len(songs), song, result, explanation)
    return results
