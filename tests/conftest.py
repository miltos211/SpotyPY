"""
Keeps every test away from the real accounts, network, songs/ and out/.
"""
import json
import logging
import os
import socket
import stat
import sys
import tempfile
from pathlib import Path

import pytest

from tests.support import modules
from tests.support.data import JPEG

# The scripts load .env on import. Values that already exist win, so real credentials never get in.
DUMMY_ENV = {
    "SPOTIFY_CLIENT_ID": "test", "SPOTIFY_CLIENT_SECRET": "test",
    "SPOTIPY_CLIENT_ID": "test", "SPOTIPY_CLIENT_SECRET": "test",
    "SPOTIPY_REDIRECT_URI": "http://127.0.0.1:1/callback",
    "YT_CLIENT_ID": "test", "YT_CLIENT_SECRET": "test", "YT_REDIRECT_URI": "http://127.0.0.1:1/",
}
os.environ.update(DUMMY_ENV)

# Importing the library creates logs/ in the current folder, so import from a temporary one
_import_dir = tempfile.TemporaryDirectory(prefix="spotyt-import-", ignore_cleanup_errors=True)
_previous_dir = os.getcwd()
os.chdir(_import_dir.name)
try:
    modules.add_import_paths()
    for _role in modules.MODULES:
        modules.load(_role)
finally:
    os.chdir(_previous_dir)


def pytest_collection_modifyitems(items):
    """known_bug tests must fail today, and complain once the bug is gone"""
    for item in items:
        marker = item.get_closest_marker("known_bug")
        if marker:
            item.add_marker(pytest.mark.xfail(reason=f"known bug: {marker.args[0]}", strict=True))


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    """Every test runs in its own empty folder, without network access"""
    def blocked(*args, **kwargs):
        raise RuntimeError("A test tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    monkeypatch.chdir(tmp_path)


class LogRecorder(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append(record)

    def text(self, level=logging.DEBUG):
        return "\n".join(r.getMessage() for r in self.records if r.levelno >= level)


@pytest.fixture
def logs(monkeypatch):
    """Gives the four scripts a real LoggerAdapter, like main() does, and records messages"""
    recorder = LogRecorder()
    backend = logging.getLogger("tests.scripts")
    backend.handlers[:] = [recorder]
    backend.propagate = False
    backend.setLevel(logging.DEBUG)
    adapter = modules.load("log").LoggerAdapter("tests.scripts")
    for role in modules.SCRIPTS:
        monkeypatch.setattr(modules.load(role), "logger", adapter)
    return recorder


@pytest.fixture
def answers(monkeypatch):
    """Queue up replies to input()"""
    def queue(*replies):
        remaining = iter(replies)
        monkeypatch.setattr("builtins.input", lambda prompt="": next(remaining))
    return queue


class Response:
    def __init__(self, content=b"", payload=None, status=200):
        self.content, self.payload, self.status = content, payload, status

    def raise_for_status(self):
        if self.status >= 400:
            raise RuntimeError(f"HTTP {self.status}")

    def json(self):
        return self.payload


@pytest.fixture
def web(monkeypatch):
    """Fake HTTP for artwork. web.pages maps URLs to a Response; others give 404"""
    class Web:
        Response = Response
        pages = {}
        requested = []

        def cover(self):
            """Make every song have a working Spotify cover"""
            self.pages["https://open.spotify.com/oembed"] = Response(
                payload={"thumbnail_url": "https://i.scdn.co/300x300/cover"})
            self.pages["https://i.scdn.co/640x640/cover"] = Response(JPEG)

    fake = Web()
    fake.pages, fake.requested = {}, []

    def get(url, **kwargs):
        fake.requested.append(url)
        return fake.pages.get(url, Response(status=404))

    artwork = modules.load("artwork")
    monkeypatch.setattr(artwork.requests, "get", get)
    monkeypatch.setattr(artwork.time, "sleep", lambda seconds: None)
    return fake


class FakeYtDlp:
    def __init__(self, home):
        self.home = home
        self.plan({})

    def plan(self, plan):
        (self.home / "plan.json").write_text(json.dumps(plan), encoding="utf-8")

    def calls(self, kind="start"):
        log = self.home / "calls.log"
        lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
        return [line.split(" ", 1)[1] for line in lines if line.startswith(kind + " ")]

    def forget_calls(self):
        (self.home / "calls.log").unlink(missing_ok=True)


@pytest.fixture
def ytdlp_command(tmp_path_factory, monkeypatch):
    """Puts a fake yt-dlp first on PATH"""
    home = tmp_path_factory.mktemp("ytdlp")
    write_executable(home / "yt-dlp", f'exec "{sys.executable}" "{modules.ROOT}/tests/support/fake_ytdlp.py" "$@"')
    monkeypatch.setenv("FAKE_YTDLP", str(home))
    monkeypatch.setenv("PATH", f"{home}{os.pathsep}{os.environ['PATH']}")
    return FakeYtDlp(home)


def write_executable(path: Path, body):
    path.write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path
