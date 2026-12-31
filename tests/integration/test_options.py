"""Playlists remember their options, and a run with others is noticed."""
import json

import pytest

from spotyt import CoverFinder, Download, Pipeline, Search
from tests.integration.test_menu import menu  # noqa: F401 (fixture)
from tests.integration.test_pipeline import files, music, pipe, spotify  # noqa: F401 (fixtures)
from tests.integration.test_spotyt_command import run  # noqa: F401 (fixture)
from tests.support.modules import load

errors, command_options = load("errors"), load("cli_options")
remembered_options = load("remembered").remembered_options
pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]


@pytest.fixture
def asked(pipe):  # noqa: F811
    """The questions so far. asked.answer: what is answered"""
    class Asked(list):
        answer = "new"

        def __call__(self, playlist, changes):
            self.append([str(change) for change in changes])
            return self.answer
    pipe.on_other_options = Asked()
    return pipe.on_other_options


def quality(result):
    return remembered_options(result)["quality"]


@pytest.fixture
def used(monkeypatch):
    """The settings of each download"""
    ytdlp, settings = load("ytdlp"), []
    build = ytdlp._build_command
    monkeypatch.setattr(ytdlp, "_build_command", lambda *args: settings.append(args[-1]) or build(*args))
    return settings


def test_same_options_are_no_question(pipe, asked):  # noqa: F811
    result, _ = pipe.run("jazz")
    pipe.run("jazz")
    pipe.run("jazz", fresh=True)
    pipe.download_settings = Download(speed_limit=None, sleep=(0, 0))  # doesn't change the songs
    pipe.run("jazz")
    assert asked == []
    assert remembered_options(result) == {
        "length-difference": "5", "max-length-difference": "30", "explicit": "same", "candidates": "5", "quality": "0", "lyrics-fallback": "on", "duplicates": "skip", "cover-sizes": "original,640,300",
        "cover-sources": "spotify,youtube", "youtube-cover-sizes": "640,300", "cover-jpg": "on", "cover-max-width": "none", "cover-max-kb": "none",
        "cover-quality": "2", "artists": "all", "artist-separator": "; ", "separate-artists": "on",
        "album-artist": "album", "clean-titles": "on", "version-labels": "on", "sort-names": "the,a,an", "earliest-year": "on", "original-album": "on", "totals": "on",
        "compilation": "on", "genres": "1", "release-type": "on", "date-added": "off", "lyrics": "best", "lyrics-place": "mp3", "lyrics-length-difference": "5",
        "volume": "tags", "loudness": "-14", "max-peak": "-1", "trim-silence": "off", "silence-over": "3", "silence-kept": "1", "silence-level": "-60", "sponsorblock": "off", "file-names": "{title}"}


def test_new_ones(pipe, asked, used):  # noqa: F811
    result, _ = pipe.run("jazz")
    (result.songs_folder / "Song 2.mp3").unlink()
    pipe.download_settings, pipe.covers = Download(quality="192K"), CoverFinder(sizes=(300,))
    pipe.run("jazz")
    assert asked == [["quality: 0 -> 192K", "cover-sizes: original,640,300 -> 300", "youtube-cover-sizes: 640,300 -> 300"]]
    assert str(used[-1].quality) == "192K" and quality(result) == "192K"
    pipe.run("jazz")
    assert len(asked) == 1


def test_same_as_before(pipe, asked, used):  # noqa: F811
    pipe.download_settings = Download(quality=5, lyrics_fallback=False)
    result, _ = pipe.run("jazz")
    (result.songs_folder / "Song 2.mp3").unlink()
    mine = pipe.download_settings = Download(quality=0, timeout=100)
    finder = pipe.covers = CoverFinder(retries=1)
    asked.answer = "same"
    pipe.run("jazz")
    assert str(used[-1].quality) == "5" and quality(result) == "5"
    assert pipe.download_settings is mine and pipe.covers is finder, "only for this playlist"


@pytest.mark.parametrize("fresh", [False, True])
def test_stop(pipe, asked, music, fresh):  # noqa: F811
    result, _ = pipe.run("jazz")
    before, music.searches = result.enriched_file.read_bytes(), 0
    pipe.download_settings, asked.answer = Download(quality=9), "stop"
    with pytest.raises(errors.SpotytError, match="nothing was changed"):
        pipe.run("jazz", fresh=fresh)
    assert result.enriched_file.read_bytes() == before and quality(result) == "0" and music.searches == 0
    assert len(asked) == 1


def test_songs_of_earlier_versions(pipe, asked):  # noqa: F811
    """They were made with the usual options, but had other tags"""
    result, _ = pipe.run("jazz")
    (pipe.folder / "out/.options").unlink()
    pipe.run("jazz")
    assert len(asked) == 1 and "artists: first -> all" in asked[0] and "sort-names: none -> the,a,an" in asked[0]
    assert not any(change.startswith(("quality", "genres", "artist-separator")) for change in asked.pop())
    pipe.run("jazz")
    assert asked == []
    (pipe.folder / "out/.options").write_text('["damaged"]')
    pipe.download_settings = Download(quality=9)
    pipe.run("jazz")
    assert asked[0][0] == "quality: 0 -> 9" and quality(result) == "9"


def test_no_songs_no_question(pipe, asked):  # noqa: F811
    result, _ = pipe.run("jazz")
    for file in result.songs_folder.glob("*.mp3"):
        file.unlink()
    (result.songs_folder / "._Song 1.mp3").touch()
    pipe.download_settings = Download(quality=9)
    pipe.run("jazz")
    pipe.run("Rock")
    assert asked == []
    assert json.loads((pipe.folder / "out/.options").read_text()).keys() == {"jazz-enriched.json", "rock-enriched.json"}


def test_unknown_playlist_leaves_nothing(pipe):  # noqa: F811
    with pytest.raises(errors.SpotytError):
        pipe.run("nothing", fresh=True)
    assert not (pipe.folder / "out/.options").exists()


def test_searching(pipe, asked, music, monkeypatch):  # noqa: F811
    monkeypatch.setattr(music, "search", lambda query, **kind: [])
    result, _ = pipe.run("jazz")
    result.songs_folder.joinpath("Song 9.mp3").touch()
    pipe.search_settings = Search(length_difference=9)
    pipe.search_missing(result)
    assert asked == [["length-difference: 5 -> 9"]]
    pipe.search_settings = Search(candidates=2)
    pipe.search(result)
    assert len(asked) == 1 and remembered_options(result)["candidates"] == "2"


def test_without_an_answer_there_is_a_warning(pipe, caplog):  # noqa: F811
    pipe.run("jazz")
    pipe.download_settings = Download(quality=9)
    load("log").get_logger("options").addHandler(caplog.handler)
    pipe.run("jazz")
    assert "quality: 0 -> 9" in caplog.text


def test_values_that_dont_work_anymore(pipe, asked):  # noqa: F811
    result, _ = pipe.run("jazz")
    file = pipe.folder / "out/.options"
    file.write_text(file.read_text().replace('"quality": "0"', '"quality": "99"'))
    asked.answer = "same"
    with pytest.raises(errors.SpotytError, match="don't work anymore"):
        pipe.run("jazz")
    assert result.songs


# The command

def test_command(run, tmp_path):  # noqa: F811
    assert run("run", "jazz", "--quality", "5")[0] == 0
    code, shown = run("run", "jazz")
    assert code == 1 and "quality: 5 before, 0 now" in shown and "--same-options" in shown and "nothing was changed" in shown
    assert run("run", "jazz", "--same-options")[0] == 0
    assert "Made with: quality 5\n" in run("status", "jazz")[1]
    assert run("run", "jazz", "--yes")[0] == 0 and run("run", "jazz")[0] == 0
    assert "Made with" not in run("status", "jazz")[1]


@pytest.mark.parametrize("answer, code, used", [("y", 0, "9"), ("s", 0, "0"), ("", 1, "0"), ("n", 1, "0"), (EOFError, 1, "0")])
def test_question(run, monkeypatch, tmp_path, answer, code, used):  # noqa: F811
    def reply(question):
        assert "quality: 0 before, 9 now" in question and "Are you sure" in question
        if answer is EOFError:
            raise EOFError
        return answer
    run("run", "jazz")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", reply)
    assert run("run", "jazz", "--quality", "9")[0] == code
    assert quality(Pipeline(tmp_path).load("jazz")) == used


def test_question_in_the_menu(run, menu):  # noqa: F811
    run("run", "jazz", "--quality", "5")
    assert "nothing was changed" in menu("1", "jazz", "y", "", "n")
    assert "already there: 2" in menu("1", "jazz", "y", "", "s", "n")


def test_every_option_reaches_the_pipeline():
    typed = ["--length-difference", "9", "--search-pause", "1", "--pace", "none", "--no-lyrics-fallback", "--cover-sizes", "300", "--keep-trying"]
    parser = load("command").build_parser()
    result = command_options.check_options(parser, parser.parse_args(["run", "jazz", *typed]))
    assert result["search"] == Search(length_difference=9, pause=1)
    assert result["download"] == Download(pace=None, lyrics_fallback=False, retry_every=3600)
    assert result["covers"].sizes == (300,) and result["covers"].youtube_sizes == (300,)


@pytest.mark.parametrize("argv, message", [
    (["--quality", "best"], "quality must be"), (["--sleep", "5"], "'5' is not SHORTEST-LONGEST"), (["--candidates", "x"], "NUMBER"),
    (["--cover-sources", "bing"], "sources must be"), (["--same-options", "--quality", "3"], "either --same-options or --quality"),
    (["--same-options", "--yes"], "not allowed with")])
def test_wrong_options(run, tmp_path, argv, message):  # noqa: F811
    code, shown = run("run", "jazz", *argv)
    assert code == 2 and message in shown and files(tmp_path) == []


def test_explaining(run):  # noqa: F811
    code, shown = run("options")
    assert code == 0 and all(option.flag in shown and option.text in shown for option in command_options.OPTIONS)
    code, shown = run("options", "jazz")
    assert code == 1 and "no earlier run" in shown
    run("run", "jazz", "--quality", "5")
    assert "      jazz: 5\n" in run("options", "jazz")[1]
    assert run("options", "jazz", "--liked-songs")[0] == 1


def test_explaining_an_earlier_version(run, tmp_path):  # noqa: F811
    run("run", "jazz")
    (tmp_path / "out/.options").unlink()
    assert "isn't known" in run("options", "jazz")[1]


def test_liked_songs_ask_before_the_search(pipe, asked, music):  # noqa: F811
    result, _ = pipe.run_liked_songs()
    before, music.searches = result.enriched_file.read_bytes(), 0
    pipe.download_settings, asked.answer = Download(quality=9), "stop"
    with pytest.raises(errors.SpotytError, match="nothing was changed"):
        pipe.run_liked_songs(fresh=True)
    assert result.enriched_file.read_bytes() == before and music.searches == 0 and asked == [["quality: 0 -> 9"]]


def test_playlist_without_a_search(pipe):  # noqa: F811
    for method in (pipe.check, pipe.update_covers):
        with pytest.raises(errors.SpotytError, match="run the search first"):
            method(pipe.export("jazz"))
