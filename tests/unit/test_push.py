"""Creating the YouTube playlist."""
import json
from types import SimpleNamespace

import pytest
from googleapiclient.errors import HttpError

from tests.support.data import entry
from tests.support.modules import load

pipeline, errors = load("pipeline"), load("errors")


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
    path.write_text(json.dumps([entry(1), entry(2, video_id=None), entry(3), {**entry(4), "youtube": {"id": {}}}]))
    return path


@pytest.fixture
def youtube(monkeypatch):
    yt = FakeYouTube()
    monkeypatch.setattr(load("youtube_auth"), "connect_youtube", lambda login_file: yt)
    return yt


def push(path, *args, **options):
    pipe = pipeline.Pipeline()
    return pipe.push(pipe.open_file(path), *args, **options)


def test_creates_playlist_in_order(enriched, youtube):
    result = push(enriched, "unlisted", title="Mine")
    assert youtube.created["snippet"]["title"] == "Mine"
    assert youtube.created["status"] == {"privacyStatus": "unlisted"}
    assert youtube.added == ["video000001", "video000003"]
    assert result == {"url": "https://www.youtube.com/playlist?list=PL1", "added": 2, "failed": 0, "left": 0, "unmatched": 2}


def test_private_by_default(enriched, youtube):
    push(enriched)
    assert youtube.created["status"] == {"privacyStatus": "private"} and youtube.created["snippet"]["title"] == "enriched"


@pytest.mark.parametrize("error", [http_error(403, "videoNotFound"),
                                   http_error(403, "playlistItemsNotAccessible"), http_error(404), http_error(429), OSError("x")])
def test_one_bad_video_does_not_stop_the_rest(enriched, youtube, error):
    youtube.errors["video000001"] = error
    result = push(enriched)
    assert (result["added"], result["failed"], youtube.added) == (1, 1, ["video000003"])


def test_stops_when_the_quota_runs_out(enriched, youtube, caplog):
    enriched.write_text(json.dumps([entry(n) for n in range(1, 7)]))
    youtube.errors = {"video000002": http_error(404), "video000004": http_error(403, "quotaExceeded")}
    result = push(enriched)
    assert youtube.added == ["video000001", "video000003"], "nothing may be tried after the quota error"
    assert (result["added"], result["failed"], result["left"]) == (2, 1, 3)
    assert "3 videos were not added" in caplog.text


@pytest.mark.parametrize("error, kind", [
    (http_error(403, "quotaExceeded"), errors.QuotaExceeded), (http_error(403, "insufficientPermissions"), errors.YouTubeError),
    (http_error(403), errors.YouTubeError), (http_error(401), errors.YouTubeError), (http_error(429), errors.YouTubeError),
    (OSError("x"), errors.YouTubeError)])
def test_playlist_failure(enriched, youtube, error, kind):
    youtube.errors["playlist"] = error
    with pytest.raises(kind):
        push(enriched)
    assert youtube.added == []


@pytest.mark.parametrize("content", [None, "{", "[]", "{}", "[1]", json.dumps([entry(1, video_id=None)])])
def test_bad_input(tmp_path, youtube, content):
    path = tmp_path / "x.json"
    if content is not None:
        path.write_text(content)
    with pytest.raises(errors.SpotytError):
        push(path)
    assert youtube.created is None
