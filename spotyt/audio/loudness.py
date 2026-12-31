"""Measures how loud a song is and where it ends, and converts it once with all changes. Uses ffmpeg."""
import math
import re
import subprocess
from typing import NamedTuple

from mutagen.mp3 import MP3

SILENT = -70  # LUFS. What ffmpeg says if there is nothing to hear
AT_THE_END = 0.2  # seconds. A silence that ends this close to the end is the end

class SoundError(Exception):
    """The sound of one song can't be measured or converted"""

class Measured(NamedTuple):
    """loudness: in LUFS, None if it is silent. peak: in dB, can be above 0. length and music_ends: in seconds"""
    loudness: float | None
    peak: float
    length: float
    music_ends: float

def _run_ffmpeg(*arguments):
    command = ["ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-threads", "1", *arguments]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise SoundError((result.stderr.strip().splitlines() or [f"ffmpeg stopped ({result.returncode})"])[-1])
    return result

def _last_number(pattern, text):
    found = re.findall(pattern, text)
    if not found:
        raise SoundError("ffmpeg can't measure the sound")
    return float(found[-1])

def _end_of_music(report, length):
    starts = re.findall(r"silence_start: (-?[\d.]+)", report)
    ends = re.findall(r"silence_end: ([\d.]+)", report)
    if not starts or (len(ends) == len(starts) and float(ends[-1]) < length - AT_THE_END):
        return length
    return max(float(starts[-1]), 0)

def _without(parts):
    """The start of a list of filters. parts: ((start, end), ...) in seconds"""
    skipped = "+".join(f"between(t,{start},{end})" for start, end in parts)
    return f"aselect='not({skipped})',asetpts=N/SR/TB," if parts else ""

def measure(path, settings, parts=()):
    """
    settings: a Sound, which says what counts as silence. parts: ((start, end), ...), measures the song as if they were gone.
    Plays the whole song, which takes a second or two. Raises SoundError
    """
    filters = f"{_without(parts)}silencedetect=noise={settings.silence_level}dB:d={max(settings.silence_over, 0.1)},ebur128=peak=true:framelog=verbose"
    result = _run_ffmpeg("-i", path, "-map", "0:a:0", "-af", filters, "-f", "null", "-progress", "pipe:1", "-")
    loudness = _last_number(r"\bI:\s+(-?[\d.]+|-?inf|nan) LUFS", result.stderr)
    peak = _last_number(r"\bPeak:\s+(-?[\d.]+|-?inf|nan) dBFS", result.stderr)
    length = _last_number(r"out_time_us=(\d+)", result.stdout) / 1_000_000
    is_silent = not math.isfinite(peak) or not loudness > SILENT
    return Measured(None if is_silent else loudness, peak, length, _end_of_music(result.stderr, length))

def volume_change(measured, settings):
    """In dB. The peak only limits how much louder a song gets: it never makes a quiet one even quieter"""
    if measured.loudness is None:
        return 0.0
    change = settings.loudness - measured.loudness
    return round(min(change, max(settings.max_peak - measured.peak, 0)), 2)

def convert(source, target, quality, length, gain=0, parts=()):
    """
    Makes an MP3 without tags. quality: like in Download. length: how many seconds of it, after the parts are cut out, see measure().
    gain: in dB, the same for the whole song.
    Raises SoundError, also if the MP3 has another length
    """
    changes = ["-af", f"{_without(parts)}volume={gain}dB"] if gain or parts else []
    size = ["-b:a", quality.lower()] if isinstance(quality, str) else ["-q:a", str(quality)]
    _run_ffmpeg("-y", "-i", source, "-map", "0:a:0", "-map_metadata", "-1", *changes, "-t", f"{length:.3f}", "-c:a", "libmp3lame", *size, target)
    if abs(MP3(target).info.length - length) > 1:
        raise SoundError("The converted MP3 has the wrong length")
