"""Pipeline: the steps together and the files they use. Fake Spotify, YouTube and yt-dlp."""
import json
import os
import subprocess
from pathlib import Path

import pytest

from spotyt import Pipeline
from tests.support.data import spotify_item
from tests.support.modules import load
from tests.unit.test_spotify import ID, FakeSpotify, playlist

pipeline, models, errors = load("pipeline"), load("models"), load("errors")
pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]

NAMES = ["Rock / Classics?", "3", "Jazz", "???"]


class Library(FakeSpotify):
    lists = 0

    def current_user_playlists(self, limit, offset=0):
        self.lists += 1
        return {"items": [dict(playlist(n), name=name, id=str(n) * 22) for n, name in enumerate(NAMES, 1)], "next": None}


class Music:
    searches = 0

    def search(self, query, **options):
        self.searches += 1
        return [{"videoId": f"id-{query.split()[-1]}", "title": query}] if "Song 9" not in query else []


@pytest.fixture
def spotify(monkeypatch):
    sp = Library([spotify_item(1), spotify_item(2)])
    monkeypatch.setattr(load("spotify_auth"), "connect_spotify", lambda login_file: sp)
    return sp


@pytest.fixture
def music(monkeypatch):
    yt = Music()
    monkeypatch.setattr(load("music"), "connect_youtube_music", lambda: yt)
    return yt


@pytest.fixture(params=[0, 3], ids=["sequential", "threaded"])
def pipe(request, tmp_path, monkeypatch, spotify, music, ytdlp_command, web):
    web.cover()
    return Pipeline(tmp_path / "work", threads=request.param)


@pytest.fixture
def pushed(monkeypatch):
    """What would be sent to YouTube"""
    calls = []
    monkeypatch.setattr(load("youtube_auth"), "connect_youtube", lambda login_file: "yt")
    monkeypatch.setattr(pipeline, "create_playlist", lambda yt, title, privacy: calls.append((title, privacy)) or "PL1")
    monkeypatch.setattr(pipeline, "add_videos", lambda yt, target, ids: calls.append((target, ids)) or (1, len(ids) - 1))
    return calls


def files(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file() and p.name not in (".playlists", ".options"))


def test_run(pipe, music, ytdlp_command, capsys):
    result, counts = pipe.run("jazz")
    assert files(pipe.folder) == ["out/jazz-enriched.json", "out/jazz.json", "songs/jazz/Song 1.mp3", "songs/jazz/Song 2.mp3"]
    assert counts == {"success": 2, "failed": 0, "skipped": 0, "unavailable": 0, "metadata_failed": 0}
    assert json.loads(result.enriched_file.read_text()) == result.songs
    assert [s["download_state"]["file_path"] for s in result.songs] == [str(result.songs_folder / f"Song {n}.mp3") for n in (1, 2)]
    assert capsys.readouterr().out == ""


def test_run_continues(pipe, spotify, music, ytdlp_command):
    pipe.run("jazz")
    (pipe.folder / "songs/jazz/Song 2.mp3").unlink()
    spotify.items.append(spotify_item(3))
    before = len(spotify.calls), music.searches
    result, counts = Pipeline(pipe.folder, pipe.threads).run("jazz")
    assert (counts["success"], counts["skipped"], len(result.songs)) == (1, 1, 2)
    assert (len(spotify.calls), music.searches) == before

    result, counts = pipe.run("jazz", fresh=True)
    assert (counts["success"], counts["skipped"], len(result.songs)) == (1, 2, 3)


@pytest.mark.parametrize("content", ["", "[]", "{}", "[{}, {}]", '[{"name": "Song 1"}]'])
def test_unusable_earlier_run(pipe, content):
    target = pipe.folder / "out/jazz-enriched.json"
    target.parent.mkdir(parents=True)
    target.write_text(content)
    assert pipe.run("jazz")[1]["success"] == 2


def test_liked_songs(pipe, spotify, caplog):
    """A limit is for trying: it has its own files, and is never continued"""
    sample, _ = pipe.run_liked_songs(limit=1)
    assert len(sample.songs) == 1 and pipe.earlier_liked_songs() is None
    result, _ = pipe.run_liked_songs()
    assert result.export_file == pipe.folder / "out" / result.name / f"{result.name}.json" and result.export_file.exists()
    assert len(result.songs) == 2 and sample.name == f"{result.name}_first_1"
    pipe.run_liked_songs(limit=1)
    assert len(pipe.run_liked_songs()[0].songs) == 2

    older = pipe.folder / "out/liked_songs_01-01-20-enriched.json"
    result.enriched_file.rename(older)
    assert pipe.run_liked_songs()[0].name == "liked_songs_01-01-20"
    assert "earlier version" in caplog.text
    assert pipe.run_liked_songs(fresh=True)[0].name == "liked_songs_01-01-20"


def test_liked_songs_from_another_day_again(pipe, spotify, ytdlp_command):
    """fresh keeps the name of the latest run, so its songs are found"""
    result, _ = pipe.run_liked_songs()
    older = "liked_songs_01-01-20"
    result.enriched_file.rename(pipe.folder / f"out/{older}-enriched.json")
    result.songs_folder.rename(pipe.folder / "songs" / older)
    spotify.items.append(spotify_item(3))
    again, counts = pipe.run_liked_songs(fresh=True)
    assert (again.name, len(again.songs)) == (older, 3) and (counts["success"], counts["skipped"]) == (1, 2)
    assert [folder.name for folder in (pipe.folder / "songs").iterdir()] == [older]
    assert pipe.run_liked_songs()[0].name == older and pipe.run_liked_songs(limit=1)[0].name == f"{result.name}_first_1"


def test_first_liked_songs(pipe):
    assert len(pipe.run_liked_songs()[0].songs) == 2


def test_progress(pipe, ytdlp_command):
    ytdlp_command.plan({"id-2": {"error": "Video unavailable"}})
    seen = []
    result = pipe.search(pipe.export("jazz"))
    pipe.download(result, on_progress=lambda done, total, song, result: seen.append((done, total, song["spotify"]["name"], result)))
    assert [s[:2] for s in seen] == [(1, 2), (2, 2)]
    assert {s[2:] for s in seen} == {("Song 1", "success"), ("Song 2", "failed")}
    seen.clear()
    pipe.download(result, on_progress=lambda *args: seen.append(args[0]))
    assert seen == [1, 2]


def test_push(pipe, pushed):
    pipe.search(pipe.export("jazz"))
    result = pipe.push(pipe.load("jazz"))
    assert result == {"url": "https://www.youtube.com/playlist?list=PL1", "added": 1, "failed": 0, "left": 1, "unmatched": 0}
    pipe.push(pipe.load("jazz"), "public", title="My Jazz")
    assert pushed == [("jazz", "private"), ("PL1", ["id-1", "id-2"]), ("My Jazz", "public"), ("PL1", ["id-1", "id-2"])]


def test_push_without_videos(pipe, pushed, spotify):
    spotify.items[:] = [spotify_item(1, name="Song 9")]
    with pytest.raises(errors.SpotytError, match="No videos were found"):
        pipe.push(pipe.search(pipe.export("jazz")))
    assert pushed == []


def test_load(pipe, music):
    with pytest.raises(errors.FileError, match="not exported yet"):
        pipe.load("jazz")
    pipe.export("jazz")
    exported = pipe.load("jazz")
    assert not exported.is_searched
    for step in (pipe.download, pipe.push):
        with pytest.raises(errors.SpotytError, match="run the search first"):
            step(exported)
    pipe.search(exported)
    assert pipe.load("jazz").is_searched and not pipe.load_export("jazz").is_searched
    pipe.search(pipe.load("jazz"))  # searching again is fine
    assert set(pipe.load("jazz").songs[0]) == {"spotify", "youtube", "download_state"}


def test_open_file(pipe, tmp_path, ytdlp_command):
    """Files with names of your own"""
    other = tmp_path / "mine" / "best.json"
    other.parent.mkdir()
    pipe.export("jazz").export_file.rename(other)
    exported = pipe.open_file(other)
    assert (exported.name, exported.enriched_file) == ("best", other.with_name("best-enriched.json"))
    pipe.search(exported)

    searched = pipe.open_file(str(exported.enriched_file), songs_folder=tmp_path / "mp3")
    assert searched.name == "best" and searched.enriched_file == exported.enriched_file
    assert pipe.download(searched)["success"] == 2
    assert files(tmp_path / "mp3") == ["Song 1.mp3", "Song 2.mp3"]
    assert pipe.open_file(searched.enriched_file).songs[0]["download_state"]["status"] == "completed"
    assert pipe.open_file(searched.enriched_file).songs_folder == pipe.folder / "songs/best"
    assert files(pipe.folder) == []


def test_earlier_files(pipe):
    assert pipe.earlier_files() == []
    jazz = pipe.run("jazz")[0]
    liked = pipe.run_liked_songs(limit=1)[0]
    os.utime(jazz.enriched_file, (1, 1))
    os.utime(liked.export_file, (1, 1))
    assert pipe.earlier_files() == [liked.enriched_file, jazz.enriched_file]
    assert pipe.earlier_files(searched=False) == [jazz.export_file, liked.export_file]
    for playlist in (jazz, liked):  # the usual places, whichever file is opened
        for file in (playlist.export_file, playlist.enriched_file):
            opened = pipe.open_file(file)
            assert (opened.enriched_file, opened.songs_folder) == (playlist.enriched_file, playlist.songs_folder)


def test_no_songs(pipe, spotify):
    spotify.items.clear()
    result = pipe.export("jazz")
    for step in (pipe.search, pipe.download):
        with pytest.raises(errors.SpotytError):
            step(result)


@pytest.mark.parametrize("asked, name, playlist_id", [
    ("jazz", "jazz", "3"), (" az ", "az", "3"), (3, "Jazz", "3"), ("1", "Rock_Classics", "1"), ("2", "3", "2"), ("4", "playlist_" + "4" * 22, "4"),
    ("???", "playlist_" + "4" * 22, "4"), (f"https://open.spotify.com/playlist/{ID}?si=x", f"playlist_{ID}", ID),
    (f"https://open.spotify.com/playlist/{ID}/", f"playlist_{ID}", ID), (ID, ID, ID)])
def test_names(tmp_path, spotify, asked, name, playlist_id):
    result = Pipeline(tmp_path).export(asked)
    assert (result.name, spotify.playlist_id[:len(playlist_id)]) == (name, playlist_id)
    assert result.export_file == tmp_path / "out" / f"{name}.json" and result.export_file.exists()
    assert Pipeline(tmp_path).load(asked).songs == result.songs


@pytest.mark.parametrize("asked", ["", "  ", "9", "nothing", "https://open.spotify.com/album/x"])
def test_unknown_playlist(tmp_path, spotify, asked):
    with pytest.raises(errors.SpotifyError, match="Playlist not found"):
        Pipeline(tmp_path).export(asked)
    assert files(tmp_path) == []


def test_numbers_follow_the_list_that_was_shown(tmp_path, spotify):
    pipe = Pipeline(tmp_path)
    assert [p["name"] for p in pipe.playlists()] == NAMES
    pipe.export(1)
    pipe.export("jazz")
    assert spotify.lists == 1


@pytest.mark.parametrize("threads", [-1, 9])
def test_thread_limits(threads):
    with pytest.raises(ValueError):
        Pipeline(threads=threads)


def test_output_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert Pipeline().folder == Path.cwd().resolve() and Pipeline("~/x").folder == (tmp_path / "x").resolve()


def test_songs_folder_cannot_be_created(pipe):
    result = pipe.search(pipe.export("jazz"))
    (pipe.folder / "songs").write_text("a file")
    with pytest.raises(errors.FileError):
        pipe.download(result)


@pytest.mark.parametrize("text", ["Rock Classics", "a/b\\c:d", "  x  ", "__x__", "_ _", "a???b", "Été – 90's", "x.", "日本 語", "a|b*c<d>\"e\"", "***"])
def test_names_of_earlier_runs(text):
    """The rule that named the files up to version 1.0. Otherwise those runs are not found"""
    rule = r"""echo "$1" | sed 's/[<>:"/\\|?*]/_/g' | sed 's/ /_/g' | sed 's/__*/_/g' | sed 's/_$//' | sed 's/^_//'"""
    result = subprocess.run(["bash", "-c", rule, "bash", text], capture_output=True, text=True, check=True)
    assert models.clean_name(text) == result.stdout.strip("\n")


def test_dots_are_not_a_name():
    assert models.clean_name("..") == models.clean_name(".") == "" and models.clean_name("...") == "..."


def test_unknown_attribute():
    with pytest.raises(ImportError):
        from spotyt import Nothing  # noqa: F401
