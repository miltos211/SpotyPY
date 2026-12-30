"""One run at a time for the same files, also if they are separate programs."""
import contextlib
import errno
import os
import threading
import time
from pathlib import Path

from spotyt.errors import FileError
from spotyt.log import get_logger

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt

logger = get_logger("locks")

IN_USE = {errno.EACCES, errno.EAGAIN, errno.EDEADLK}

_owners = {}  # path -> the thread that locked it

@contextlib.contextmanager
def locked(path, wait=0):
    """
    Raises FileError if another run still uses the path after `wait` seconds. The thread that locked a path may
    lock it again. The lock is a hidden file next to the path, and also ends if the program is killed.
    """
    path = Path(path).resolve()
    if _owners.get(path) == threading.get_ident():
        yield
        return

    lock_path = path.with_name(f".{path.name}.lock")
    file = _acquire(path, lock_path, time.monotonic() + wait)
    _owners[path] = threading.get_ident()
    try:
        yield
    finally:
        del _owners[path]
        _release(file, lock_path)

def _acquire(path, lock_path, deadline):
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        while True:
            file = open(lock_path, "a", encoding="utf-8")
            if _try_lock(file):
                if _is_current(file, lock_path):
                    return file
                file.close()  # the run before us just removed it: try again with a new one
                continue
            file.close()
            if time.monotonic() >= deadline:
                raise FileError(f"Another run is using {path}. Wait until it has finished")
            time.sleep(0.05)
    except OSError as e:
        raise FileError(f"Failed to lock {path}: {e}") from e

def _try_lock(file):
    try:
        if fcntl:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError as e:
        if e.errno in IN_USE:
            return False
        logger.warning(f"This drive has no file locks. Don't start two runs at once: {e}")
    return True

def _is_current(file, lock_path):
    try:
        return os.path.samestat(os.fstat(file.fileno()), os.stat(lock_path))
    except FileNotFoundError:
        return False

def _release(file, lock_path):
    if fcntl:
        lock_path.unlink(missing_ok=True)  # while it is still locked, so nobody else's file is removed
        file.close()
    else:
        file.close()
        with contextlib.suppress(OSError):  # another run already opened it
            lock_path.unlink()
