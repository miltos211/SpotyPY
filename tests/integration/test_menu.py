"""The menu: which questions it asks, and what it does with the answers."""
import json
import os

import pytest

from tests.integration.test_pipeline import files, music, pushed, spotify  # noqa: F401 (fixtures)
from tests.integration.test_spotyt_command import run  # noqa: F401 (fixture)
from tests.support.data import entry
from tests.support.modules import load

pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]


@pytest.fixture
def menu(run, monkeypatch):  # noqa: F811
    """Answers the questions, then chooses Exit. Returns what the user sees. menu.questions: what was asked"""
    def call(*replies):
        remaining, call.questions = iter([*replies, "0"]), []

        def answer(question=""):
            call.questions.append(question)
            return next(remaining)
        monkeypatch.setattr("builtins.input", answer)
        code, shown = run()
        assert code == 0 and list(remaining) == [], "every answer must be used"
        return shown
    return call


def test_run_everything(menu, tmp_path):
    assert "Downloaded: 2" in menu("1", "jazz", "", "")
    assert files(tmp_path / "songs") == ["jazz/Song 1.mp3", "jazz/Song 2.mp3"]
    assert not any("Continue it" in question for question in menu.questions)

    assert "already there or skipped: 2" in menu("1", "jazz", "", "2", "n")
    assert any("jazz with 2 songs" in question for question in menu.questions)
    assert "Continuing" not in menu("1", "", "jazz", "no", "0", "")


def test_run_liked_songs(menu, tmp_path):
    assert "Downloaded: 1," in menu("1", "L", "x", "0", "1", "", "")
    assert "Downloaded: 2," in menu("1", "l", "", "", "")
    assert "Continuing" in menu("1", "l", "yes", "", "")
    assert "already there or skipped: 2" in menu("1", "l", "n", "", "", "")


def test_youtube_playlist_after_a_run(menu, pushed):  # noqa: F811
    assert "list=PL1" in menu("1", "jazz", "", "y", "", "")
    menu("1", "jazz", "", "", "y", "My Jazz", "4", "3")
    assert [call for call in pushed if call[0] != "PL1"] == [("jazz", "private"), ("My Jazz", "public")]


def test_continue(menu, tmp_path):
    menu("1", "jazz", "", "")
    menu("1", "l", "1", "", "")
    os.utime(tmp_path / "out/jazz-enriched.json", (1, 1))
    (tmp_path / "songs/jazz/Song 1.mp3").unlink()
    assert "Downloaded: 1, already there or skipped: 1" in menu("2", "3", "2", "", "")
    assert any("1. liked_songs_" in question and "2. jazz\n" in question for question in menu.questions)
    assert not any("Folder for the songs" in question for question in menu.questions)


def test_continue_another_file(menu, tmp_path):
    (tmp_path / "mine.json").write_text(json.dumps([entry(1)]))
    menu("2", "f", "mine.json", "mp3", "", "")
    assert files(tmp_path / "mp3") == ["Song 1.mp3"]
    assert json.loads((tmp_path / "mine.json").read_text())[0]["download_state"]["status"] == "completed"
    menu("4", "3", "F", str(tmp_path / "mine.json"), "", "")
    assert files(tmp_path / "songs") == ["mine/Song 1.mp3"]


def test_one_step_only(menu, tmp_path, pushed):  # noqa: F811
    menu("4", "1", "jazz")
    menu("4", "1", "l", "1")
    os.utime(tmp_path / "out/jazz.json", (1, 1))
    menu("4", "2", "2", "")
    assert (tmp_path / "out/jazz-enriched.json").exists()
    assert "Downloaded: 2" in menu("4", "3", "1", "")
    menu("5", "1", "", "2")
    assert pushed[0] == ("jazz", "unlisted")
    menu("4", "0")


def test_show_playlists(menu):
    assert "[INFO] 3. Jazz (3 tracks)" in menu("3")


def test_problems_lead_back_to_the_menu(menu, tmp_path):
    (tmp_path / "bad.json").write_text("{")
    (tmp_path / "exported.json").write_text(json.dumps([entry(1)["spotify"]]))
    shown = menu("9", "1", "nothing", "", "2", "f", "missing.json", "2", "F", "bad.json", "2", "f", "", "5", "f", "exported.json", "", "")
    for message in ["choose one of", "Playlist not found", "No such file", "Failed to load", "No file chosen", "run the search first"]:
        assert message in shown


def test_nobody_there(run, monkeypatch):  # noqa: F811
    def answer(question):
        raise EOFError
    monkeypatch.setattr("builtins.input", answer)
    assert run() == (0, "")
