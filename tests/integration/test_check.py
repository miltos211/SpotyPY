"""Looking for broken songs and wrong lengths."""
import shutil
import subprocess

import pytest

from tests.conftest import write_executable
from tests.integration.test_pipeline import music, pipe, spotify  # noqa: F401 (fixtures)
from tests.integration.test_spotyt_command import run  # noqa: F401 (fixture)
from tests.support.data import track
from tests.support.modules import load

check, errors, tagger = load("check"), load("errors"), load("tagger")
pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]


@pytest.fixture
def plays(monkeypatch):
    """What ffmpeg says about each file: {part of its name: (seconds, problem)}. The others play for 200 seconds"""
    known = {}
    monkeypatch.setattr(check, "_play", lambda path: next((result for name, result in known.items() if name in path), (200, "")))
    return known


def names(results):
    return {result: [song["spotify"]["name"] for song in songs] for result, songs in results.items() if songs}


def test_results(pipe, plays):  # noqa: F811
    result, _ = pipe.run("jazz")
    seen = []
    found = names(pipe.check(result, lambda *args: seen.append(args)))
    assert found.keys() == {"fine"} and sorted(found["fine"]) == ["Song 1", "Song 2"]
    assert {args[0] for args in seen} == {1, 2} and seen[0][1] == 2
    plays.update({"Song 1": (231, ""), "Song 2": (200, "Header missing")})
    assert names(pipe.check(result)) == {"wrong_length": ["Song 1"], "broken": ["Song 2"]}
    (result.songs_folder / "Song 1.mp3").unlink()
    (result.songs_folder / "Song 2.mp3").write_bytes(b"x" * 2000)
    before = result.enriched_file.read_bytes()
    assert names(pipe.check(result)) == {"missing": ["Song 1"], "broken": ["Song 2"]}
    assert result.enriched_file.read_bytes() == before and (result.songs_folder / "Song 2.mp3").exists()


@pytest.mark.parametrize("seconds, length, most, result", [
    (230, 230, 30, "fine"), (169, 169, 30, "wrong_length"), (900, 900, None, "fine"), (100, 200, 30, "broken"), (198.5, 200, 30, "fine")])
def test_lengths(pipe, plays, monkeypatch, seconds, length, most, result):  # noqa: F811
    playlist, _ = pipe.run("jazz")
    monkeypatch.setattr(check, "MP3", lambda path: type("File", (), {"info": type("Info", (), {"length": length})}))
    plays.update({"Song": (seconds, "")})
    assert list(names(check.check_songs(playlist.songs, [str(playlist.songs_folder / "Song 1.mp3")], 1, most))) == [result]


def test_reading_ffmpeg(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    write_executable(tmp_path / "ffmpeg", "echo out_time_us=N/A; echo out_time_us=1500000; echo out_time_us=2500000; echo progress=end")
    assert check._play("song.mp3") == (2.5, "")
    write_executable(tmp_path / "ffmpeg", "echo Header missing >&2; echo again >&2; exit 1")
    assert check._play("song.mp3") == (0, "Header missing")
    write_executable(tmp_path / "ffmpeg", "exit 3")
    assert check._play("song.mp3") == (0, "ffmpeg stopped (3)")


def test_without_ffmpeg(monkeypatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(errors.ToolMissing):
        check.check_songs([], [])


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_real_files(tmp_path):
    song = {"spotify": track(1, duration_ms=20_000)}
    path = tmp_path / "Song 1.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=20", "-q:a", "0", str(path)], check=True)
    assert tagger.tag_from_enriched(song, str(path))["status"] == 200
    assert names(check.check_songs([song], [str(tmp_path / "Song 1.mp3")])) == {"fine": ["Song 1"]}
    data = path.read_bytes()
    path.write_bytes(data[:len(data) // 2])
    assert names(check.check_songs([song], [str(tmp_path / "Song 1.mp3")])) == {"broken": ["Song 1"]}


def test_command(run, plays):  # noqa: F811
    assert run("check", "--liked-songs")[0] == 1
    run("run", "jazz")
    code, shown = run("check", "jazz")
    assert code == 0 and "Checked 2 of 2" in shown and "Fine: 2, broken: 0, wrong length: 0, not downloaded: 0" in shown
    plays["Song 2"] = (210, "")
    assert run("check", "jazz")[0] == 0
    code, shown = run("check", "jazz", "--max-length-difference", "5")
    assert code == 1 and "Song 2 by Artist 2: wrong length, 10 seconds too long" in shown
