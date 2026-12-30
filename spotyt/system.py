"""Differences between Windows and other systems."""
import os
import sys
import time

WINDOWS = os.name == "nt"
PAUSES = (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1)  # seconds

def when_free(action, *args):
    """
    action(*args). Windows refuses to open or replace a file while another program uses it, such as a virus scanner.
    That is usually over in a moment, so it tries again
    """
    for pause in PAUSES if WINDOWS else ():
        try:
            return action(*args)
        except PermissionError:
            time.sleep(pause)
    return action(*args)

def allow_all_letters():
    """Otherwise Windows can't write Greek names or emoji to a file or another program, only to a window"""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if WINDOWS and stream and hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8")
