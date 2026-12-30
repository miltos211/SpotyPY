"""Starting and stopping real processes, on macOS, Linux and Windows."""
import os
import signal
import stat
import subprocess
import sys

import pytest

WINDOWS = os.name == "nt"
needs_permissions = pytest.mark.skipif(WINDOWS, reason="Windows has no file permissions like 600")

# Ctrl+C reaches every process in a console window. So: join the window of the process, then press it there
PRESS_CTRL_C = """
import ctypes, sys
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.FreeConsole()
if not kernel.AttachConsole(int(sys.argv[1])):
    sys.exit(f"AttachConsole: error {ctypes.get_last_error()}")
kernel.SetConsoleCtrlHandler(None, True)  # not for this process itself
if not kernel.GenerateConsoleCtrlEvent(0, 0):
    sys.exit(f"GenerateConsoleCtrlEvent: error {ctypes.get_last_error()}")
"""

# Windows processes can inherit "ignore Ctrl+C", for example from a build server. Run this first in the process
ALLOW_CTRL_C = "import ctypes; ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)" if WINDOWS else ""


def start(command, **options):
    """Apart from the tests, so that stopping it doesn't stop them: an own process group, or an own console window"""
    apart = {"creationflags": subprocess.CREATE_NEW_CONSOLE} if WINDOWS else {"start_new_session": True}
    return subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **apart, **options)


def press_ctrl_c(process):
    """For the process and everything it started, like in a terminal"""
    if WINDOWS:
        subprocess.run([sys.executable, "-c", PRESS_CTRL_C, str(process.pid)], check=True)
    else:
        os.killpg(process.pid, signal.SIGINT)


def kill(process):
    """The process and everything it started, without a chance to clean up"""
    if WINDOWS:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)  # it may just have ended
    else:
        os.killpg(process.pid, signal.SIGKILL)


def make_command(folder, name, script):
    """A command that runs a Python script: a small shell script, or an .exe because Windows only finds those"""
    if WINDOWS:
        from pip._vendor.distlib.scripts import ScriptMaker  # what pip uses to install commands
        source = folder / "source" / f"{name}.py"  # in the same folder, ScriptMaker would think it's already done
        source.parent.mkdir(exist_ok=True)
        source.write_text(f"#!python\nimport runpy\nrunpy.run_path({str(script)!r}, run_name='__main__')\n", encoding="utf-8")
        ScriptMaker(str(source.parent), str(folder)).make(source.name)
        assert (folder / f"{name}.exe").exists()
        return
    path = folder / name
    path.write_text(f'#!/bin/bash\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
