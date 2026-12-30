"""Creating the YouTube playlist."""
import json
from types import SimpleNamespace

import pytest
from googleapiclient.errors import HttpError

from tests.support.data import entry
from tests.support.modules import load

push = load("push")
pytestmark = pytest.mark.usefixtures("logs")


def http_error(status, reason="nope"):
    return HttpError(SimpleNamespace(status=status, reason=reason), reason.encode())


class FakeYouTube:
    """errors: {video id or "playlist": exception}"""
    def __init__(self, errors=None):
        self.errors, self.created, self.added = errors or {}, None, []

    def playlists(self):
        return SimpleNamespace(insert=self._create)

    def playlistItems(self):
        return SimpleNamespace(insert=self._add)

    def _request(self, key, action):
        def execute():
            if key in self.errors:
                raise self.errors[key]
            return action()
        return SimpleNamespace(execute=execute)

    def _create(self, part, body):
        self.created = body
        return self._request("playlist", lambda: {"id": "PL1"})

    def _add(self, part, body):
        video = body["snippet"]["resourceId"]["videoId"]
        assert body["snippet"]["playlistId"] == "PL1"
        return self._request(video, lambda: self.added.append(video) or {"id": "item"})


@pytest.fixture
def enriched(tmp_path):
    path = tmp_path / "enriched.json"
    path.write_text(json.dumps([entry(1), entry(2, video_id=None), entry(3), {"youtube": {"id": {}}}]))
    return path


@pytest.fixture
def youtube(monkeypatch):
    yt = FakeYouTube()
    monkeypatch.setattr(push, "connect_youtube", lambda: yt)
    return yt


def run(monkeypatch, *argv):
    monkeypatch.setattr("sys.argv", ["push", *map(str, argv)])
    return push.run_cli_mode(push.parse_arguments())


def test_creates_playlist_in_order(monkeypatch, enriched, youtube, capsys):
    assert run(monkeypatch, "-i", enriched, "-t", "Mine", "-p", "unlisted") is True
    assert youtube.created["snippet"]["title"] == "Mine"
    assert youtube.created["status"] == {"privacyStatus": "unlisted"}
    assert youtube.added == ["video000001", "video000003"]
    assert "https://www.youtube.com/playlist?list=PL1" in capsys.readouterr().out


def test_private_by_default(monkeypatch, enriched, youtube):
    run(monkeypatch, "-i", enriched, "-t", "Mine")
    assert youtube.created["status"] == {"privacyStatus": "private"}


@pytest.mark.parametrize("error", [http_error(403, "videoNotFound"),
                                   http_error(403, "playlistItemsNotAccessible"), http_error(404), http_error(429), OSError("x")])
def test_one_bad_video_does_not_stop_the_rest(monkeypatch, enriched, youtube, error):
    youtube.errors["video000001"] = error
    assert run(monkeypatch, "-i", enriched, "-t", "Mine") is True
    assert youtube.added == ["video000003"]


def test_summary_counts_failures(monkeypatch, enriched, youtube, capsys):
    youtube.errors["video000001"] = http_error(404)
    run(monkeypatch, "-i", enriched, "-t", "Mine")
    summary = capsys.readouterr().out
    assert "Success: 1 videos" in summary and "Failed: 1 videos" in summary
    assert "Total API queries: 3" in summary


def test_stops_when_the_quota_runs_out(monkeypatch, enriched, youtube, capsys, caplog):
    enriched.write_text(json.dumps([entry(n) for n in range(1, 7)]))
    youtube.errors = {"video000002": http_error(404), "video000004": http_error(403, "quotaExceeded")}
    assert run(monkeypatch, "-i", enriched, "-t", "Mine") is False
    assert youtube.added == ["video000001", "video000003"], "nothing may be tried after the quota error"
    summary = capsys.readouterr().out
    for line in ["Success: 2 videos", "Failed: 1 videos", "Total API queries: 5"]:
        assert line in summary
    assert "3 videos were not added" in caplog.text


def test_no_video_added_is_a_failure(monkeypatch, enriched, youtube):
    youtube.errors = {"video000001": http_error(404), "video000003": http_error(404)}
    assert run(monkeypatch, "-i", enriched, "-t", "Mine") is False


def test_menu_counts_failures(enriched, youtube, answers, logs):
    youtube.errors["video000001"] = http_error(404)
    answers(str(enriched), "Mine", "private")
    push.run_interactive_mode()
    assert "1 of 2 videos added" in logs.text()


@pytest.mark.parametrize("error", [http_error(403, "quotaExceeded"), http_error(403, "insufficientPermissions"),
                                   http_error(403), http_error(401), http_error(429), OSError("x")])
def test_playlist_failure(monkeypatch, enriched, youtube, error):
    youtube.errors["playlist"] = error
    assert run(monkeypatch, "-i", enriched, "-t", "Mine") is False
    assert youtube.added == []


@pytest.mark.parametrize("content", [None, "{", "[]", json.dumps([entry(1, video_id=None)])])
def test_bad_input(monkeypatch, tmp_path, youtube, content):
    path = tmp_path / "x.json"
    if content is not None:
        path.write_text(content)
    assert run(monkeypatch, "-i", path, "-t", "Mine") is False
    assert youtube.created is None


def test_login_failure(monkeypatch, enriched):
    monkeypatch.setattr(push, "connect_youtube", lambda: (_ for _ in ()).throw(load("errors").LoginError("x")))
    assert run(monkeypatch, "-i", enriched, "-t", "Mine") is False


def test_menu(enriched, youtube, answers):
    answers(str(enriched), "Mine", "7", "3")
    push.run_interactive_mode()
    assert youtube.created["status"] == {"privacyStatus": "public"} and len(youtube.added) == 2


def test_menu_bad_input(tmp_path, youtube, answers):
    answers("missing")
    push.run_interactive_mode()
    (tmp_path / "x.json").write_text("[]")
    answers("x.json", "Mine", "private")
    push.run_interactive_mode()
    assert youtube.created is None


@pytest.mark.parametrize("argv, code", [(["-i", "x"], 1), (["-t", "x"], 1), (["-i", "missing", "-t", "x"], 1)])
def test_exit_codes(monkeypatch, argv, code):
    monkeypatch.setattr("sys.argv", ["push", *argv])
    with pytest.raises(SystemExit) as stop:
        push.main()
    assert stop.value.code == code


def test_success_exit_code_and_interrupt(monkeypatch, enriched, youtube):
    monkeypatch.setattr("sys.argv", ["push", "-i", str(enriched), "-t", "x", "-q"])
    with pytest.raises(SystemExit) as stop:
        push.main()
    assert stop.value.code == 0
    monkeypatch.setattr("sys.argv", ["push"])
    for error in (KeyboardInterrupt, RuntimeError):
        def fail():
            raise error
        monkeypatch.setattr(push, "run_interactive_mode", fail)
        with pytest.raises(SystemExit) as stop:
            push.main()
        assert stop.value.code == 1
