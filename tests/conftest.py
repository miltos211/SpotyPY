"""
Keeps every test away from the real accounts, network, songs/ and out/.
"""
import json
import os
import socket
import stat
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from tests.support import modules
from tests.support.data import JPEG, cover_url

# Values that already exist win over .env, so real credentials never get in. The sandbox also hides the real .env.
DUMMY_ENV = {
    "SPOTIFY_CLIENT_ID": "test", "SPOTIFY_CLIENT_SECRET": "test",
    "SPOTIPY_CLIENT_ID": "test", "SPOTIPY_CLIENT_SECRET": "test",
    "SPOTIPY_REDIRECT_URI": "http://127.0.0.1:1/callback",
    "YT_CLIENT_ID": "test", "YT_CLIENT_SECRET": "test", "YT_REDIRECT_URI": "http://127.0.0.1:1/",
}
os.environ.update(DUMMY_ENV)

modules.add_import_paths()
for _role in modules.MODULES:
    modules.load(_role)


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
    monkeypatch.setattr(modules.load("config"), "ENV_FILE", tmp_path / ".env")
    logins = {"SPOTIFY_LOGIN": tmp_path / "logins" / "spotify.json", "OLD_SPOTIFY_LOGIN": tmp_path / "old" / ".cache",
              "YOUTUBE_LOGIN": tmp_path / "logins" / "youtube.json", "PRESETS_FILE": tmp_path / "logins" / "presets.json"}
    for role in ("config", "spotify_auth", "youtube_auth", "presets"):
        for name, path in logins.items():
            if hasattr(modules.load(role), name):
                monkeypatch.setattr(modules.load(role), name, path)
    monkeypatch.chdir(tmp_path)
    yield
    modules.load("log").reset_logging()


@pytest.fixture
def answers(monkeypatch):
    """Queue up replies to input()"""
    def queue(*replies):
        remaining = iter(replies)
        monkeypatch.setattr("builtins.input", lambda prompt="": next(remaining))
    return queue


class Response:
    def __init__(self, content=b"", payload=None, status=200, headers=None):
        self.content, self.payload, self.status_code, self.headers = content, payload, status, headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self.payload

    def iter_content(self, size):
        return (self.content[start:start + size] for start in range(0, len(self.content), size))

    def __enter__(self):
        return self

    def __exit__(self, *error):
        pass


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
                payload={"thumbnail_url": cover_url(300)})
            self.pages[cover_url("original")] = Response(JPEG)

    fake = Web()
    fake.pages, fake.requested = {}, []

    def get(url, **kwargs):
        fake.requested.append(url)
        return fake.pages.get(url, Response(status=404))

    covers = modules.load("covers")
    monkeypatch.setattr(requests.Session, "get", lambda session, url, **options: get(url, **options))
    monkeypatch.setattr(covers, "time", SimpleNamespace(sleep=lambda seconds: None))  # only there, not everywhere
    monkeypatch.setattr(modules.load("lrclib"), "time", SimpleNamespace(sleep=lambda seconds: None, monotonic=lambda: 0))
    return fake


class Clock:
    """Waiting for YouTube takes no time, but the clock moves on. waits: what was waited for"""
    def __init__(self):
        self.now, self.waits, self._lock = 1000.0, [], threading.Lock()

    def sleep(self, stop, seconds):
        with self._lock:
            self.now += seconds
            self.waits.append(seconds)
            count = len(self.waits)
        time.sleep(0 if count % 20 else 0.001)  # lets other threads work. Not longer each time: GitHub's Macs need 10 times as long


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    pace, fake = modules.load("pace"), Clock()
    monkeypatch.setattr(pace, "time", SimpleNamespace(monotonic=lambda: fake.now))
    monkeypatch.setattr(pace, "_sleep", fake.sleep)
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
    """Puts a fake yt-dlp, ffmpeg and node first on PATH"""
    home = tmp_path_factory.mktemp("ytdlp")
    monkeypatch.setenv("FAKE_YTDLP", str(home))
    monkeypatch.setenv("FAKE_PYTHON", sys.executable)
    monkeypatch.setenv("PATH", f"{modules.ROOT / 'tests/support/bin'}{os.pathsep}{os.environ['PATH']}")
    return FakeYtDlp(home)


def write_executable(path: Path, body):
    path.write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path
