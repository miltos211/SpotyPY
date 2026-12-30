"""The saved logins. Only the user can read them: they give access to the Spotify and YouTube accounts."""
import os
import tempfile
from pathlib import Path

from spotyt.log import get_logger

logger = get_logger("logins")

def private_folder(path):
    """Creates the folder of a login. A folder that somebody else made keeps its permissions. Raises OSError"""
    folder = Path(path).parent
    is_ours = not folder.exists() or folder.name == ".spotyt"
    folder.mkdir(parents=True, exist_ok=True)
    if is_ours:
        folder.chmod(0o700)

def save_login(path, text):
    """Raises OSError"""
    private_folder(path)
    handle, temp_path = tempfile.mkstemp(dir=Path(path).parent)  # only readable by the user
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(temp_path, path)
    finally:
        Path(temp_path).unlink(missing_ok=True)

def take_over(old, new):
    """
    Copies the login of an earlier version, if it is the user's own. Only once, so that deleting the new one is enough
    to log out. Without one, the user has to log in
    """
    done = new.with_suffix(".copied")
    try:
        if done.exists() or new.exists() or not old.is_file() or (hasattr(os, "getuid") and old.stat().st_uid != os.getuid()):
            return
        old.chmod(0o600)
        save_login(new, old.read_text(encoding="utf-8"))
        done.touch()
        logger.info(f"The login in {old} was copied to {new}")
    except (OSError, ValueError) as e:
        logger.warning(f"Can't use the earlier login in {old}: {e}")
