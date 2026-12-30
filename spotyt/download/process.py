"""Runs a command that can be stopped, together with everything it started."""
import contextlib
import os
import signal
import subprocess
import time

WINDOWS = os.name == "nt"

class Stopped(Exception):
    """The run was stopped while the command was running"""

def run_command(command, timeout, stop=None):
    """
    Like subprocess.run() with captured text. Nothing keeps running after a timeout, Ctrl+C, or when `stop` (an Event) is set.
    Raises subprocess.TimeoutExpired or Stopped
    """
    # Apart from us, so that Ctrl+C only reaches this program. It then stops the command itself, in the right order
    apart = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {"start_new_session": True}
    deadline = time.monotonic() + timeout
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace", **apart) as process:
        try:
            while True:
                with contextlib.suppress(subprocess.TimeoutExpired):
                    out, err = process.communicate(timeout=0.2)
                    return subprocess.CompletedProcess(command, process.returncode, out, err)
                if stop and stop.is_set():
                    raise Stopped()
                if time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(command, timeout)
        except BaseException:
            _end(process)
            raise

def _end(process):
    if WINDOWS:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
