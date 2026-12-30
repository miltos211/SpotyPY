"""Building the yt-dlp command, reading its result, and reacting to bot blocks."""
import subprocess
from types import SimpleNamespace

import pytest
from hypothesis import given, strategies as st

from tests.support.modules import load

ytdlp = load("ytdlp")
URL = "https://www.youtube.com/watch?v=abc"
BOT_ERROR = "ERROR: Sign in to confirm you're not a bot. Use --cookies-from-browser or --cookies"


@pytest.fixture
def run(monkeypatch, tmp_path):
    """Replaces subprocess.run. run.creates: files yt-dlp leaves behind"""
    fake = SimpleNamespace(code=0, out="", err="", creates=["Song.mp3"], commands=[], kwargs=None, sleeps=[], error=None)

    def subprocess_run(cmd, **kwargs):
        fake.commands.append(cmd)
        fake.kwargs = kwargs
        if fake.error:
            raise fake.error
        for name in fake.creates:
            (tmp_path / name).write_bytes(b"audio")
        return SimpleNamespace(returncode=fake.code, stdout=fake.out, stderr=fake.err)

    monkeypatch.setattr(ytdlp.subprocess, "run", subprocess_run)
    monkeypatch.setattr(ytdlp.time, "sleep", fake.sleeps.append)
    fake.download = lambda **kw: ytdlp.run_yt_dlp(URL, str(tmp_path), custom_filename="Song", **kw)
    return fake


def test_successful_download(run, tmp_path):
    result = run.download()
    assert (result["status"], result["path"]) == (200, str(tmp_path / "Song.mp3"))
    assert run.kwargs["timeout"] == 300


def test_command_options(run, tmp_path):
    run.download()
    cmd = run.commands[0]
    options = dict(zip(cmd, cmd[1:]))
    assert cmd[0] == "yt-dlp" and cmd[-1] == URL
    assert {"-x", "--no-playlist", "--force-overwrites"} <= set(cmd)
    assert options["--audio-format"] == "mp3"
    assert options["--audio-quality"] == "0"
    assert options["--js-runtimes"] == "node"
    assert options["-o"] == str(tmp_path / "Song.%(ext)s")


def test_command_stays_polite(run):
    """Settings that lower the chance of being blocked"""
    run.download()
    options = dict(zip(run.commands[0], run.commands[0][1:]))
    assert (options["--sleep-interval"], options["--max-sleep-interval"]) == ("5", "15")
    assert options["--limit-rate"] == "1M"
    assert options["--concurrent-fragments"] == "2"


def test_does_not_override_youtube_clients(run):
    """Forcing player clients broke all downloads in December 2026"""
    run.download()
    assert "extractor-args" not in " ".join(run.commands[0])


def test_creates_output_folder(run, tmp_path):
    run.creates = []
    ytdlp.run_yt_dlp(URL, str(tmp_path / "new" / "folder"), custom_filename="Song")
    assert (tmp_path / "new" / "folder").is_dir()


def test_finds_slightly_renamed_file(run, tmp_path):
    run.creates = ["Song [abc].mp3"]
    assert run.download()["path"] == str(tmp_path / "Song [abc].mp3")


@pytest.mark.known_bug("a finished download without a file is matched to another song starting with the same words")
def test_does_not_pick_up_another_song(run):
    run.creates = ["Song of the Sea.mp3"]
    assert run.download()["status"] == 404


def test_success_without_a_file(run):
    run.creates = []
    assert run.download()["status"] == 404


def test_without_custom_name_uses_the_newest_file(run, tmp_path):
    assert ytdlp.run_yt_dlp(URL, str(tmp_path))["path"] == str(tmp_path / "Song.mp3")
    assert run.commands[0][run.commands[0].index("-o") + 1].endswith("%(title)s.%(ext)s")


def test_without_custom_name_and_no_file(run, tmp_path):
    run.creates = []
    assert ytdlp.run_yt_dlp(URL, str(tmp_path))["status"] == 404


@pytest.mark.parametrize("stderr, status, error", [
    ("ERROR: Video unavailable", 500, "Video unavailable"),
    ("ERROR: The downloaded file is empty", 500, "Empty file"),
    ("ERROR: Private video. Sign in", 404, "private"),
    ("ERROR: This video is private", 404, "private"),
    ("ERROR: something new", 500, "yt-dlp failed"),
])
def test_failures(run, stderr, status, error):
    run.code, run.err, run.creates = 1, stderr, []
    result = run.download()
    assert result["status"] == status and error in result["error"]
    assert run.sleeps == [], "only bot blocks should wait"


@pytest.mark.parametrize("raised, message", [
    (subprocess.TimeoutExpired("yt-dlp", 300), "timeout"), (FileNotFoundError("yt-dlp"), "yt-dlp")])
def test_process_errors_become_results(run, raised, message):
    run.error = raised
    result = run.download()
    assert result["status"] == 500 and message in result["error"]


def test_warnings_do_not_fail_a_download(run):
    run.out = "done"
    run.err = ("WARNING: Some tv client https formats have been skipped as they are DRM protected\n"
               "Some web client https formats have been skipped\nYouTube is forcing SABR streaming")
    assert run.download()["status"] == 200


def test_bot_block_waits_and_reports(run, monkeypatch, tmp_path):
    run.code, run.err, run.creates = 1, BOT_ERROR, []
    received = {}
    monkeypatch.setattr(ytdlp, "calculate_smart_bot_delay", lambda **kw: received.update(kw) or 77.0)
    result = ytdlp.run_yt_dlp_with_context(
        URL, str(tmp_path), custom_filename="Song", thread_count=3,
        batch_failure_count=2, batch_attempt_count=5, song_failure_count=1, song_attempt_count=4)
    assert (result["status"], result["error"], result["delay_applied"]) == (500, "DL_BOT_DETECTED", 77.0)
    assert run.sleeps == [77.0]
    assert received == {"thread_count": 3, "recent_failure_count": 2, "recent_attempt_count": 5,
                        "song_failures": 1, "song_attempts": 4}


@pytest.mark.parametrize("stderr, blocked", [
    (BOT_ERROR, True), (BOT_ERROR.upper(), True), ("use --cookies-from-browser or --cookies", True),
    ("", False), ("ERROR: Video unavailable", False),
])
def test_bot_detection(stderr, blocked):
    assert ytdlp.detect_youtube_bot_blocking(stderr) is blocked


def test_bot_detection_with_curly_apostrophe():
    """YouTube's own wording uses a curly apostrophe; the cookies hint still gives it away"""
    assert ytdlp.detect_youtube_bot_blocking(
        "ERROR: [youtube] abc: Sign in to confirm you\u2019re not a bot. "
        "Use --cookies-from-browser or --cookies for the authentication.")


@pytest.mark.parametrize("args, expected", [
    ({}, 80),
    ({"thread_count": 2}, 112),
    ({"recent_failure_count": 1, "recent_attempt_count": 2}, 120),
    ({"song_failures": 1, "song_attempts": 1}, 120),
    ({"thread_count": 3, "recent_failure_count": 1, "recent_attempt_count": 4, "song_failures": 1, "song_attempts": 2}, 225),
])
def test_delay_formula(monkeypatch, args, expected):
    monkeypatch.setattr(ytdlp.random, "uniform", lambda low, high: (low + high) / 2)
    assert ytdlp.calculate_smart_bot_delay(**args) == pytest.approx(expected)


counts = st.integers(0, 50)


@given(st.integers(1, 8), counts, counts, counts, counts)
def test_property_delay_is_60_to_240_seconds(threads, failures, extra, song_failures, song_extra):
    delay = ytdlp.calculate_smart_bot_delay(threads, failures, failures + extra, song_failures, song_failures + song_extra)
    assert 60 <= delay <= 240


@pytest.mark.parametrize("text, seconds", [
    ("3:45", 225), ("1:23:45", 5025), ("0:07", 7), ("", None), ("abc", None), ("a:b", None), ("1:2:3:4", None), (None, None)])
def test_parse_duration(text, seconds):
    assert ytdlp.parse_duration(text) == seconds


@pytest.mark.known_bug("yt-dlp prints durations under a minute as plain seconds")
def test_parse_duration_under_a_minute():
    assert ytdlp.parse_duration("45") == 45


@pytest.mark.parametrize("entry, seconds", [
    ({"spotify": {"duration_ms": 1500}}, 1.5), ({}, None), ({"spotify": {}}, None), ({"spotify": None}, None)])
def test_song_duration(entry, seconds):
    assert ytdlp.get_song_duration_seconds(entry) == seconds
    assert load("fetch").get_song_duration_seconds(entry) == seconds


class TestLyricsSearch:
    def results(self, run, *videos):
        run.creates, run.out = [], "\n".join("\n".join(video) for video in videos)

    def test_prefers_a_lyrics_video(self, run):
        self.results(run, ("Song live", "id1", "3:20"), ("Song (Lyrics)", "id2", "3:20"))
        assert ytdlp.search_youtube_for_lyrics("q", 200) == "id2"
        assert "ytsearch5:q" in run.commands[0]

    @pytest.mark.parametrize("duration, expected", [("3:50", "id2"), ("3:51", "id1"), ("2:50", "id2"), ("2:49", "id1")])
    def test_duration_must_be_within_30_seconds(self, run, duration, expected):
        self.results(run, ("Song", "id1", "9:00"), ("Song lyrics", "id2", duration))
        assert ytdlp.search_youtube_for_lyrics("q", 200) == expected

    def test_without_expected_duration(self, run):
        self.results(run, ("Song", "id1", "1:00"), ("Song LYRIC video", "id2", "9:00"))
        assert ytdlp.search_youtube_for_lyrics("q") == "id2"

    def test_nothing_found(self, run):
        self.results(run)
        assert ytdlp.search_youtube_for_lyrics("q") is None

    def test_search_failure(self, run):
        run.code, run.err = 1, "boom"
        assert ytdlp.search_youtube_for_lyrics("q") is None
        run.error = OSError("boom")
        assert ytdlp.search_youtube_for_lyrics("q") is None

    def test_tries_other_wordings(self, monkeypatch):
        queries = []
        monkeypatch.setattr(ytdlp, "search_youtube_for_lyrics", lambda q, d: queries.append(q) or (len(queries) == 3 and "id"))
        assert ytdlp.find_lyrics_video("Don't Stop!", "Queen", 100) == "id"
        assert queries == ["Queen Dont Stop lyrics", "Queen Dont Stop lyric video", "Dont Stop Queen lyrics"]

    def test_gives_up(self, monkeypatch):
        monkeypatch.setattr(ytdlp, "search_youtube_for_lyrics", lambda q, d: None)
        assert ytdlp.find_lyrics_video("a", "b") is None
        assert ytdlp.find_lyrics_video(None, "b") is None
