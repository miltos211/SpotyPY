"""The summary of a run: how fast it was and how often YouTube refused."""
from types import SimpleNamespace

import pytest

from tests.support.data import entry
from tests.support.modules import load

botguard, pool, report, ytdlp = load("botguard"), load("pool"), load("report"), load("ytdlp")
BOT = "ERROR: [youtube] abc: Sign in to confirm you\u2019re not a bot. Use --cookies-from-browser or --cookies for the authentication"
SESSION = ("ERROR: [youtube] abc: Video unavailable. This content isn't available, try again later. The current session has been "
           "rate-limited by YouTube for up to an hour. It is recommended to use `-t sleep` to add a delay")
CAPTCHA = "ERROR: [youtube] abc: This video is unavailable. YouTube is requiring a captcha challenge before playback"


@pytest.mark.parametrize("stderr, reason", [
    (BOT, "bot check"), (BOT.upper().replace("\u2019", "'"), "bot check"), (CAPTCHA, "bot check"), (SESSION, "too many requests"),
    ("ERROR: HTTP Error 429: Too Many Requests", "too many requests"), ("ERROR: unable to download video data: HTTP Error 403: Forbidden", "403"),
    ("", None), ("ERROR: Video unavailable", None), ("ERROR: HTTP Error 503: Service Unavailable", None),
    ("ERROR: Private video. Use --cookies for the authentication", None), ("ERROR: Sign in to confirm your age. Use --cookies", None)])
def test_reasons(stderr, reason):
    assert botguard.why_refused(stderr) == reason


@pytest.mark.parametrize("seconds, text", [(0, "0:00"), (59.6, "1:00"), (75, "1:15"), (3675, "1:01:15")])
def test_time(seconds, text):
    assert report.as_time(seconds) == text


@pytest.fixture
def messages(monkeypatch):
    shown = []
    monkeypatch.setattr(report, "logger", SimpleNamespace(info=shown.append))
    return shown


def test_summary(monkeypatch, messages):
    clock = SimpleNamespace(now=0)
    monkeypatch.setattr(report, "time", SimpleNamespace(monotonic=lambda: clock.now))
    run = report.Report()
    for refused in (None, "bot check", "403", "bot check"):
        run.add({"status": 500 if refused else 200, "refused": refused})
    clock.now = 120
    run.log(waited=140)
    assert messages == ["YouTube: 1 of 4 videos downloaded in 2:00, 120 videos per hour",
                        "Refused by YouTube: bot check: 2, 403: 1. The first was video 2. Waited because of it: 2:20"]


@pytest.mark.parametrize("threads", [0, 2])
def test_every_run_ends_with_one(monkeypatch, tmp_path, messages, threads):
    """Also if it is stopped"""
    def download(songs):
        return pool.download_threaded(songs, str(tmp_path), threads) if threads else pool.download_sequential(songs, str(tmp_path))

    monkeypatch.setattr(load("worker"), "run_yt_dlp", lambda **options: {"status": 404, "error": "x"})
    download([entry(1, video_id=None)])
    assert messages == [], "nothing was asked of YouTube"
    download([entry(1), entry(2)])
    assert len(messages) == 1 and messages[0].startswith("YouTube: 0 of 2 videos")

    def stopped(*args):
        raise KeyboardInterrupt
    monkeypatch.setattr(pool, "_finish_all", lambda finished, *args: next(iter(finished))[1]() and stopped())
    with pytest.raises(KeyboardInterrupt):
        download([entry(3)])
    assert messages[1].startswith("YouTube: 0 of 1 videos")
