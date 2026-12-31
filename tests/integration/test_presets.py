"""Presets: ready-made and own ones, for new songs and for songs that are there, and which one a playlist was made with."""
import json

import pytest

from spotyt import Download, Files, Lyrics, Pipeline, Sound
from tests.integration.test_menu import menu  # noqa: F401 (fixture)
from tests.integration.test_options import asked  # noqa: F401 (fixture)
from tests.integration.test_pipeline import files, music, pipe, spotify  # noqa: F401 (fixtures)
from tests.integration.test_spotyt_command import run  # noqa: F401 (fixture)
from tests.support.modules import load

config, errors, presets, remembered = load("config"), load("errors"), load("presets"), load("remembered")
pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]
CAR = {"quality": "5", "lyrics": "off"}


@pytest.fixture
def car():
    config.PRESETS_FILE.parent.mkdir(parents=True, exist_ok=True)
    config.PRESETS_FILE.write_text(json.dumps({"car": CAR}))


def used(folder, name="jazz"):
    return remembered.remembered_options(Pipeline(folder).load(name))


# From Python

def test_in_python(tmp_path, car):
    pipeline = Pipeline(tmp_path, preset="jellyfin")
    assert pipeline.file_settings.names == "{albumartist}/{album} ({year})/{track} {title}" and pipeline.lyrics_settings.place == "both"
    assert pipeline.download_settings == Download()
    mine = Pipeline(tmp_path, preset="jellyfin", lyrics=Lyrics(), files=Files(names="{artist}/{title}"))
    assert mine.lyrics_settings == Lyrics() and mine.file_settings.names == "{artist}/{title}"
    assert Pipeline(tmp_path, preset="mp3-player").sound_settings == Sound(volume="file")
    assert Pipeline(tmp_path, preset="car").download_settings.quality == 5
    with pytest.raises(ValueError, match="no preset called bus. There are: apple, car, jellyfin, mp3-player"):
        Pipeline(tmp_path, preset="bus")


def test_remembered(pipe, asked):  # noqa: F811
    """Only a run that uses it changes it, and it is gone once nothing of it is left"""
    result, _ = pipe.run("jazz")
    assert "preset" not in remembered.remembered_options(result)
    pipe.preset, pipe.lyrics_settings = "apple", Lyrics(lyrics="plain")
    pipe.run("jazz")
    assert asked == [["lyrics: best -> plain"]] and remembered.remembered_options(result)["preset"] == "apple"
    pipe.preset, pipe.download_settings = None, Download(quality=5)
    pipe.run("jazz")
    assert remembered.remembered_options(result)["preset"] == "apple"
    pipe.lyrics_settings = Lyrics()
    pipe.run("jazz")
    assert "preset" not in remembered.remembered_options(result)


@pytest.mark.parametrize("fresh", [False, True])
def test_same_as_before_keeps_the_preset(pipe, asked, fresh):  # noqa: F811
    pipe.preset, pipe.lyrics_settings = "apple", Lyrics(lyrics="plain")
    result, _ = pipe.run("jazz")
    pipe.preset, pipe.lyrics_settings, asked.answer = "jellyfin", Lyrics(place="both"), "same"
    pipe.run("jazz", fresh=fresh)
    known = remembered.remembered_options(result)
    assert (known["preset"], known["lyrics"], known["lyrics-place"]) == ("apple", "plain", "mp3") and pipe.preset == "jellyfin"


# The command

def test_run_and_typed_options(run, tmp_path):  # noqa: F811
    assert run("run", "jazz", "--preset", "jellyfin", "--lyrics-place", "mp3")[0] == 0
    known = used(tmp_path)
    assert known["preset"] == "jellyfin" and known["file-names"].startswith("{albumartist}") and known["lyrics-place"] == "mp3"
    songs = files(tmp_path / "songs")
    assert len(songs) == 2 and all(song.count("/") == 3 and song.endswith(".mp3") for song in songs)
    assert "Made with: preset jellyfin, lyrics-place mp3\n" in run("status", "jazz")[1]
    assert "jazz was made with the preset jellyfin" in run("options", "jazz")[1]


def test_not_used_by_itself(run, tmp_path):  # noqa: F811
    run("run", "jazz", "--preset", "jellyfin")
    code, shown = run("run", "jazz")
    assert code == 1 and "other options (preset jellyfin)" in shown and "nothing was changed" in shown
    assert run("run", "jazz", "--same-options")[0] == 0 and used(tmp_path)["preset"] == "jellyfin"
    assert run("run", "jazz", "--preset", "jellyfin")[0] == 0
    code, shown = run("run", "jazz", "--preset", "apple")
    assert code == 1 and "spotyt lyrics --preset apple, spotyt rename --preset apple" in shown


def test_songs_that_are_there(run, tmp_path):  # noqa: F811
    """Switching converts the same files, and back"""
    run("run", "jazz")
    before = files(tmp_path / "songs")
    assert run("rename", "jazz", "--preset", "jellyfin", "--preview")[0] == 0 and "preset" not in used(tmp_path)
    assert run("rename", "jazz", "--preset", "jellyfin", "--yes")[0] == 0 and used(tmp_path)["preset"] == "jellyfin"
    moved = files(tmp_path / "songs")
    assert len(moved) == len(before) and moved != before
    assert run("rename", "jazz", "--yes")[0] == 0 and files(tmp_path / "songs") == before and "preset" not in used(tmp_path)


def test_own_preset(run, tmp_path):  # noqa: F811
    code, shown = run("run", "jazz", "--preset", "apple", "--quality", "5", "--keep-trying", "--save-preset", "my car")
    assert code == 0 and "To use it: --preset 'my car'" in shown and used(tmp_path)["preset"] == "my car"
    assert presets.own_presets() == {"my car": {"lyrics": "plain", "quality": "5", "retry-every": "3600"}}
    assert run("run", "jazz", "--preset", "my car")[0] == 0
    assert "Made with: preset my car\n" in run("status", "jazz")[1]
    code, shown = run("presets", "--delete", "my car")
    assert code == 0 and "Deleted the preset my car" in shown and "Your own" not in shown
    assert "Made with: preset my car, quality 5, lyrics plain\n" in run("status", "jazz")[1]
    assert run("run", "jazz", "--preset", "my car")[0] == 2


def test_only_saving_and_showing(run, tmp_path):  # noqa: F811
    code, shown = run("presets", "--volume", "file", "--save-preset", "car")
    assert code == 0 and "Saved the preset car" in shown and "\ncar\n  Your own\n    volume: file\n" in shown
    assert all(f"\n{name}\n  {text}" in shown for name, text in presets.ABOUT.items())
    assert files(tmp_path / "songs") == []
    assert run("presets", "--volume", "file", "--save-preset", "car")[0] == 0
    code, shown = run("presets", "--volume", "off", "--save-preset", "car")
    assert code == 1 and "already another preset called car" in shown and presets.own_presets() == {"car": {"volume": "file"}}


@pytest.mark.parametrize("argv, code, message", [
    (["run", "jazz", "--preset", "bus"], 2, "no preset called bus"), (["run", "jazz", "--preset", "apple", "--same-options"], 2, "either --same-options or --preset"),
    (["presets", "--save-preset", "apple", "--quality", "5"], 2, "ready-made"), (["presets", "--save-preset", "../x", "--quality", "5"], 2, "letters"),
    (["presets", "--save-preset", "x"], 1, "at least one option"), (["presets", "--save-preset", "x", "--quality", "99"], 2, "quality must be"),
    (["presets", "--delete", "apple"], 1, "can't be deleted"), (["presets", "--delete", "bus"], 1, "no preset called bus")])
def test_wrong_use(run, tmp_path, argv, code, message):  # noqa: F811
    result, shown = run(*argv)
    assert result == code and message in shown and not config.PRESETS_FILE.exists() and "Unexpected" not in shown


@pytest.mark.parametrize("content, message", [
    ("[]", "is damaged"), ('{"car": 5}', "is damaged"), ('{"car": {"quality": 5}}', "is damaged"), ("{", "Failed to load"),
    ('{"car": {"wings": "2"}}', "doesn't exist: wings"), ('{"car": {"quality": "99"}}', "quality must be"), ('{"car": {"sleep": "x"}}', "doesn't work")])
def test_damaged_file(run, car, content, message):  # noqa: F811
    config.PRESETS_FILE.write_text(content)
    code, shown = run("run", "jazz", "--preset", "car")
    assert code == 2 and message in shown and config.PRESETS_FILE.read_text() == content
    assert run("run", "jazz")[0] == 0, "only matters if it is used"


def test_in_the_menu(run, menu, monkeypatch, tmp_path):  # noqa: F811
    run("run", "jazz", "--preset", "jellyfin")
    assert "nothing was changed" in menu("1", "jazz", "y", "", "n")
    assert "already there: 2" in menu("1", "jazz", "y", "", "s", "n") and used(tmp_path)["preset"] == "jellyfin"
