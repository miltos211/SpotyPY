"""When the next video may be requested. Shared by all threads, because YouTube sees them as one."""
import math
import random
import threading
import time
from collections import Counter
from dataclasses import dataclass

from spotyt.download.botguard import FORBIDDEN
from spotyt.download.report import as_time
from spotyt.errors import YouTubeBlocked
from spotyt.log import get_logger

logger = get_logger("download")

FIRST_PACE = (1, 4)  # seconds between the free songs, so that the threads don't start together
FORBIDDEN_IN_A_ROW = 3  # by then it isn't about the videos
CALM_AFTER = 10  # downloads that work, until the pauses start with the shortest again

def _sleep(stop, seconds):
    stop.wait(seconds)

@dataclass(frozen=True)
class Turn:
    """Permission to request one video. pause: how many pauses there were before"""
    pause: int

class Pace:
    """
    Leaves time between the requests. If YouTube blocks us, everything waits, then one video is tried alone.
    Each block makes the next pause longer.
    settings: pace, free_songs, pauses and retry_every of Download. stop: Event that ends the waiting
    """
    def __init__(self, settings, stop):
        self._settings, self._stop = settings, stop
        self._lock = threading.Lock()
        self._next = 0  # when the next video can start
        self._started = 0
        self._pause = 0  # how many so far
        self._level = 0  # how many of settings.pauses were used up
        self._worked = 0  # downloads since the last block
        self._testing = False  # after a pause, until a download works
        self._test_runs = False
        self._forbidden = Counter()  # videos in a row that got a 403
        self._tried_again = set()  # videos, after a 403
        self._paused = 0  # seconds, with what is left of the current pause

    def wait_for_turn(self):
        """Returns a Turn, which has to be given to finish(), or None if the run was stopped"""
        while not self._stop.is_set():
            with self._lock:
                wait = self._next - time.monotonic()
                if self._testing and self._test_runs:
                    wait = 1
                elif wait <= 0:
                    self._test_runs = self._testing
                    self._started += 1
                    self._next = time.monotonic() + self._gap()
                    return Turn(self._pause)
            _sleep(self._stop, min(wait, 1))
        return None

    def paused_seconds(self):
        """How long everything waited because of blocks"""
        with self._lock:
            left = self._next - time.monotonic() if self._testing and not self._test_runs and self._next != math.inf else 0
            return self._paused - max(0, left)

    def _gap(self):
        if self._settings.pace is None:
            return 0
        free = self._started < self._settings.free_songs and not self._pause
        return random.uniform(*(FIRST_PACE if free else self._settings.pace))

    def finish(self, turn, video_id, result=None):
        """
        Call this after each request. result: of run_yt_dlp(), or None if it crashed.
        Returns True if the same video should be tried again. Raises YouTubeBlocked if waiting didn't help
        """
        with self._lock:
            current = turn.pause == self._pause  # otherwise it started before the pause and says nothing new
            if current:
                self._test_runs = False
            refused = result and result.get("refused")
            if result and result["status"] == 200:
                self._note_success(current)
            elif refused == FORBIDDEN:
                return self._note_forbidden(video_id, current)
            elif refused:
                if current:
                    self._start_pause(refused)
                return True
            return False

    def _note_success(self, current):
        self._forbidden.clear()
        if not current:
            return
        self._testing = False
        self._worked += 1
        if self._worked >= CALM_AFTER:
            self._level = 0

    def _note_forbidden(self, video_id, current):
        """One can be a bad moment, or this video. Several videos in a row are a block"""
        if not current:
            return True
        self._forbidden[video_id] += 1
        if len(self._forbidden) > 1 and self._forbidden.total() >= FORBIDDEN_IN_A_ROW:
            self._start_pause(FORBIDDEN)
            return True
        first_time = video_id not in self._tried_again
        self._tried_again.add(video_id)
        return first_time

    def _start_pause(self, reason):
        pauses, last = self._settings.pauses, self._level >= len(self._settings.pauses)
        if last and self._settings.retry_every is None:
            self._next = math.inf  # until the other threads are stopped
            raise YouTubeBlocked(f"YouTube blocks the downloads ({reason})" + (", also after the longest pause" if pauses else "")
                                 + ". Try again in a few hours, the next run continues from here")
        seconds = (self._settings.retry_every if last else pauses[self._level]) * random.uniform(0.8, 1.2)
        self._level += 1
        self._pause += 1
        self._worked, self._testing = 0, True
        self._forbidden.clear()
        self._next = time.monotonic() + seconds
        self._paused += seconds
        logger.warning(f"YouTube blocks us ({reason}). All downloads wait for {as_time(seconds)}, then one song is tried")
