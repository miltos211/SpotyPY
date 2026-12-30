"""JSON files that were edited by hand, or made by an earlier version."""
import json

import pytest

from spotyt import Pipeline
from tests.support.data import FRESH_STATE, entry, track
from tests.support.modules import load
from tests.support.processes import needs_permissions

songs, errors = load("songs"), load("errors")


@pytest.fixture
def read(tmp_path):
    def load_file(*data):
        path = tmp_path / "out" / "jazz-enriched.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(list(data)))
        return songs.load_songs(str(path))
    return load_file


def test_good_files_are_not_changed(read):
    assert read(entry(1), entry(3, video_id=None)) == [entry(1), entry(3, video_id=None)]
    assert read(track(1), track(2)) == [track(1), track(2)]
    assert read() == []


@pytest.mark.parametrize("song, complete", [
    ({**entry(1), "download_state": {}}, entry(1)),
    ({**entry(1), "download_state": None}, entry(1)),
    ({"spotify": track(1), "youtube": None}, entry(1, video_id=None)),
    (entry(1, artists=[None, "A"]), entry(1, artists=["A"])),
    (entry(1, artists=None), entry(1, artists=[])),
    (entry(1, name=None), entry(1, name="")),
    (entry(1, duration_ms="long"), entry(1, duration_ms=None)),
    ({**entry(1), "youtube": {"id": {"videoId": "x"}}}, {**entry(1), "youtube": {"id": {"videoId": "x"}, "snippet": {}}}),
], ids=["empty-state", "null-state", "no-state", "null-artist", "no-artists", "no-name", "length", "no-snippet"])
def test_missing_parts_are_completed(read, song, complete):
    complete.setdefault("youtube", None)
    assert [{"youtube": None, **found} for found in read(song)] == [complete]


def test_known_state_is_kept(read):
    state = {"status": "failed", "attempt_count": 2}
    assert read({**entry(1), "download_state": dict(state)})[0]["download_state"] == {**FRESH_STATE, **state}


@pytest.mark.parametrize("song", [
    None, 5, {}, {"title": "x"}, {"spotify": None}, {"spotify": []}, {"name": 5}, entry(1, artists="A"), entry(1, artists=[5]),
    entry(1, isrc=["x"]), {**entry(1), "youtube": "id"}, {**entry(1), "youtube": {"id": "id"}},
    {**entry(1), "youtube": {"id": {"videoId": 5}}}, {**entry(1), "download_state": []},
    {**entry(1), "download_state": {"attempt_count": "3"}}, {**entry(1), "download_state": {"delays_applied": {}}}], ids=repr)
def test_the_unusable_song_is_named(read, song):
    with pytest.raises(errors.DamagedFile, match="Song 2 in .*jazz-enriched.json can't be used"):
        read(entry(1), song)


def test_not_a_list(tmp_path):
    (tmp_path / "a.json").write_text('{"a": 1}')
    with pytest.raises(errors.FileError, match="No list of songs"):
        songs.load_songs(str(tmp_path / "a.json"))


def test_nothing_to_protect(read):
    with pytest.raises(errors.FileError) as failure:
        read({}, {"spotify": None})
    assert not isinstance(failure.value, errors.DamagedFile), "run() starts again"


def test_damaged_run_is_not_replaced(read, tmp_path):
    """Continuing would start again, and forget the progress of all other songs"""
    with pytest.raises(errors.DamagedFile):
        read(entry(1), {"spotify": None})
    with pytest.raises(errors.DamagedFile, match="Song 2.*--fresh"):
        Pipeline(tmp_path).run("jazz")


def test_song_added_by_hand(read, tmp_path):
    """It was the reason to replace the whole file"""
    assert read(entry(1), track(2))[1] == {**entry(2, video_id=None), "search_failed": True}
    assert len(Pipeline(tmp_path).earlier_run("jazz").songs) == 2


@needs_permissions
def test_file_that_cannot_be_read_now(read, tmp_path):
    read(entry(1))
    file = tmp_path / "out" / "jazz-enriched.json"
    file.chmod(0)
    with pytest.raises(errors.FileError, match="Permission denied"):
        Pipeline(tmp_path).run("jazz")
    file.chmod(0o600)
    assert json.loads(file.read_text()) == [entry(1)]
