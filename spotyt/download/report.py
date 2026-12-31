"""What happened between us and YouTube in one run, to see if other settings work better."""
import threading
import time
from collections import Counter

from spotyt.log import get_logger

logger = get_logger("download")

def as_time(seconds):
    """75 -> "1:15", 3675 -> "1:01:15" """
    minutes, seconds = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"

class Report:
    """Used by all threads"""
    def __init__(self):
        self._lock = threading.Lock()
        self._began = time.monotonic()
        self.requested = self.downloaded = 0  # videos
        self.refusals = Counter()  # how often for each reason
        self.first_refusal = None  # after how many videos

    def add(self, result):
        """result: of run_yt_dlp()"""
        with self._lock:
            self.requested += 1
            self.downloaded += result["status"] == 200
            if result.get("refused"):
                self.refusals[result["refused"]] += 1
                self.first_refusal = self.first_refusal or self.requested

    def log(self, waited):
        """waited: seconds, because of refusals. Shows nothing if every song was already there"""
        with self._lock:
            if not self.requested:
                return
            seconds = time.monotonic() - self._began
            per_hour = self.requested / max(seconds, 1) * 3600
            logger.info(f"YouTube: {self.downloaded} of {self.requested} videos downloaded in {as_time(seconds)}, {per_hour:.0f} videos per hour")
            if self.refusals:
                reasons = ", ".join(f"{reason}: {count}" for reason, count in self.refusals.most_common())
                logger.info(f"Refused by YouTube: {reasons}. The first was video {self.first_refusal}. Waited because of it: {as_time(waited)}")
