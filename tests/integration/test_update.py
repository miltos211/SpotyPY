"""spotyt update: songs that are already there get today's tags, and it can be taken back."""
import json
import shutil
from types import SimpleNamespace

import pytest
from mutagen.id3 import COMM, ID3, TCON, TDRC, TIT2, TPE1, TPE2, USLT

from spotyt import Tags
from tests.integration.test_menu import menu  # noqa: F401 (fixture)
from tests.integration.test_pipeline import music, pipe, spotify  # noqa: F401 (fixtures)
from tests.integration.test_spotyt_command import run  # noqa: F401 (fixture)
from tests.support.modules import load

errors, retag, undo = load("errors"), load("retag"), load("undo")
remembered_options = load("remembered").remembered_options
pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]

OLD = Tags(artists="first", separate_artists=False, album_artist="song", clean_titles=False, version_labels=False, sort_names=None,
           earliest_year=False, totals=False, compilation=False, release_type=False)
DONE = {"changed": 2, "same": 0, "failed": 0, "missing": 0}


@pytest.fixture
def old(pipe):  # noqa: F811
    """Two songs with the tags of earlier versions. Nothing is remembered about them"""
    new, pipe.tag_settings = pipe.tag_settings, OLD
    pipe.run("jazz")
    pipe.tag_settings = new
    (pipe.folder / "out/.options").unlink()
    result = pipe.load("jazz")
    result.songs[0]["spotify"].update(name="Song 1 - 2011 Remaster", artists=["The Artist", "Guest"], album_artists=["The Artist"])
    path = result.songs_folder / "Song 1.mp3"
    tags = ID3(path)
    for frame, text in {TIT2: "Song 1 - 2011 Remaster", TPE1: "The Artist", TPE2: "The Artist, Guest"}.items():
        tags.add(frame(encoding=1, text=text))
    tags.save(path, v2_version=3)
    return result


def songs(playlist):
    return {file.name: file.read_bytes() for file in playlist.songs_folder.glob("*.mp3")}


def tags(playlist, number=1):
    return {name: str(frame) for name, frame in ID3(playlist.songs_folder / f"Song {number}.mp3").items() if not name.startswith("APIC")}


def sound(playlist):
    return [b"".join(retag._music(file)) for file in sorted(playlist.songs_folder.glob("*.mp3"))]


def everything(folder):
    return {file: file.read_bytes() for file in folder.rglob("*") if file.is_file()}


def test_update_and_undo(pipe, old):  # noqa: F811
    path = old.songs_folder / "Song 1.mp3"
    mine = ID3(path)
    mine.add(COMM(encoding=3, lang="eng", desc="", text="my note"))
    mine.add(USLT(encoding=3, lang="eng", desc="", text="la la"))
    mine.save(path)
    before, heard, covers, json_before = tags(old), sound(old), mine.getall("APIC"), old.enriched_file.read_bytes()
    seen = []
    assert pipe.update(old, on_progress=lambda *args: seen.append(args)) == DONE
    after = tags(old)
    assert after == {**before, **after} and after["TIT2"] == "Song 1" and after["TIT3"] == "2011 Remaster"
    assert after["TPE1"] == "The Artist; Guest" and after["TPE2"] == "The Artist" and after["TSOP"] == "Artist, The; Guest"
    assert after["COMM::eng"] == "my note" and after["USLT::eng"] == "la la" and ID3(path).getall("APIC") == covers
    assert sound(old) == heard and old.enriched_file.read_bytes() == json_before
    assert sorted(args[0] for args in seen) == [1, 2] and seen[0][1] == 2 and seen[0][3] == "changed"
    assert remembered_options(old)["artists"] == "all"
    assert pipe.update(old) == {**DONE, "changed": 0, "same": 2}

    assert pipe.undo_update(old) == DONE
    assert tags(old) == before and sound(old) == heard and remembered_options(old).get("artists") is None
    with pytest.raises(errors.SpotytError, match="no update"):
        pipe.undo_update(old)


def test_preview_changes_nothing(pipe, old):  # noqa: F811
    before, seen = everything(pipe.folder), []
    assert pipe.update(old, preview=True, on_progress=lambda *args: seen.append(args)) == DONE
    changes = next(args[4] for args in seen if args[2] is old.songs[0])
    assert changes["TPE1"] == (["The Artist"], ["The Artist; Guest"]) and changes["TIT3"] == ([], ["2011 Remaster"])
    assert everything(pipe.folder) == before


def test_turning_an_option_off(pipe, old):  # noqa: F811
    pipe.tag_settings = Tags(date_added=True)
    old.songs[1]["spotify"]["added_at"] = "2020-01-02T00:00:00Z"
    pipe.update(old)
    path = old.songs_folder / "Song 2.mp3"
    theirs = ID3(path)
    theirs["TIT3"] = load("tags").TIT3(encoding=3, text="from another program")
    theirs.save(path)
    assert tags(old, 2)["TXXX:SPOTYT_ADDED"] == "2020-01-02"
    pipe.tag_settings = OLD
    pipe.update(old)
    assert "TXXX:SPOTYT_ADDED" not in tags(old, 2) and "TSOP" not in tags(old, 2) and tags(old, 2)["TIT3"] == "from another program"
    assert tags(old)["TIT2"] == "Song 1 - 2011 Remaster" and "TIT3" not in tags(old) and tags(old)["TPE2"] == "The Artist, Guest"
    pipe.undo_update(old)
    assert tags(old, 2)["TXXX:SPOTYT_ADDED"] == "2020-01-02" and remembered_options(old)["date-added"] == "on"


def test_year_in_the_wrong_field(pipe, old):  # noqa: F811
    pipe.update(old)
    path = old.songs_folder / "Song 2.mp3"
    wrong = ID3(path)
    wrong.add(TDRC(encoding=3, text="2001"))
    wrong.save(path, v2_version=3)
    assert "TDRC" in ID3(path, translate=False)
    assert pipe.update(old) == {**DONE, "changed": 1, "same": 1}
    assert str(ID3(path, translate=False)["TYER"]) == "2001" and "TDRC" not in ID3(path, translate=False)


@pytest.mark.parametrize("error", [KeyboardInterrupt, errors.FileError("full")])
def test_stopped_halfway(pipe, old, error):  # noqa: F811
    before = tags(old, 1), tags(old, 2)
    pipe.threads = 0

    def stop(done, *_):
        raise error
    with pytest.raises(error if isinstance(error, type) else type(error)):
        pipe.update(old, on_progress=stop)
    assert (tags(old, 1), tags(old, 2)) != before and remembered_options(old).get("artists") is None
    assert pipe.update(old)["failed"] == 0 and tags(old)["TPE1"] == "The Artist; Guest"
    while undo.last_update(old):
        pipe.undo_update(old)
    assert (tags(old, 1), tags(old, 2)) == before


def test_undo_keeps_later_changes(pipe, old):  # noqa: F811
    pipe.update(old)
    path = old.songs_folder / "Song 1.mp3"
    mine = ID3(path)
    mine["TPE1"].text = ["My spelling"]
    mine.add(TCON(encoding=3, text="mine"))
    mine.save(path)
    (old.songs_folder / "Song 2.mp3").unlink()
    assert pipe.undo_update(old) == {**DONE, "changed": 1, "missing": 1}
    assert tags(old)["TPE1"] == "My spelling" and tags(old)["TCON"] == "mine" and tags(old)["TIT2"] == "Song 1 - 2011 Remaster"


def test_songs_that_cannot_be_changed(pipe, old, monkeypatch):  # noqa: F811
    before = songs(old)
    monkeypatch.setattr(retag, "save_tags", lambda tags, path: open(path, "ab").write(b"noise"))
    assert pipe.update(old) == {**DONE, "changed": 0, "failed": 2} and songs(old) == before
    monkeypatch.undo()
    pipe.update(old)
    monkeypatch.setattr(retag, "save_tags", lambda tags, path: 1 / 0)
    after = songs(old)
    assert pipe.undo_update(old)["failed"] == 2 and songs(old) == after
    monkeypatch.undo()
    assert pipe.undo_update(old) == DONE, "a failed one can be tried again"


def test_old_tags_that_cannot_be_saved(pipe, old):  # noqa: F811
    before = songs(old)
    (old.enriched_file.parent / ".undo").write_text("in the way")
    with pytest.raises(errors.FileError, match="nothing more is changed"):
        pipe.update(old)
    assert songs(old) == before


def test_only_the_last_updates_are_kept(pipe, old, monkeypatch):  # noqa: F811
    monkeypatch.setattr(undo, "KEPT", 2)
    for artists in ("all", "first", "all"):
        pipe.tag_settings = Tags(artists=artists)
        pipe.update(old)
    folder = undo._folder(old)
    assert len(list(folder.iterdir())) == 2
    file = undo.last_update(old)[0]
    file.write_text(file.read_text() + '{"file": "Song 9.mp3", "chan')  # the power went off
    assert "Song 9.mp3" not in undo.last_update(old)[2]
    pipe.undo_update(old)
    assert tags(old)["TPE1"] == "The Artist"
    undo.last_update(old)[0].write_text("damaged\n")
    with pytest.raises(errors.FileError, match="damaged"):
        pipe.undo_update(old)


def test_unusual_characters_survive(tmp_path):
    playlist = load("models").Playlist("jazz", tmp_path)
    changes = {"TIT2": [["a\u2028b\x85"], ["Ω\n"]]}
    with undo.UndoLog(playlist, {}) as log:
        log.note({}, "/songs/x\u2028.mp3", changes)
    assert undo.last_update(playlist)[2] == {"x\u2028.mp3": changes}


@pytest.mark.parametrize("answer, artist, remembered", [("new", "The Artist; Guest", "all"), ("same", "The Artist", None), ("stop", "The Artist", None)])
def test_other_options_are_asked(pipe, old, answer, artist, remembered):  # noqa: F811
    asked = []
    pipe.on_other_options = lambda playlist, changes: asked.append(changes) or answer
    if answer == "stop":
        with pytest.raises(errors.SpotytError, match="nothing was changed"):
            pipe.update(old)
    else:
        pipe.update(old)
    assert len(asked) == 1 and tags(old)["TPE1"] == artist and remembered_options(old).get("artists") == remembered


class TestCommand:
    @pytest.fixture
    def before(self, run):  # noqa: F811
        """Songs made with other options"""
        run("run", "jazz", "--artists", "first", "--no-release-type", "--sort-names", "artist")
        return load("pipeline").Pipeline().load("jazz")

    def test_preview_then_update_then_undo(self, run, before):  # noqa: F811
        old = songs(before)
        code, shown = run("update", "jazz", "--preview")
        assert code == 0 and "sort-names: artist before, the,a,an now" in shown and "only a preview" in shown
        assert "artist for sorting: 1, Artist -> Artist 1" in shown and "Would change: 2, as they are: 0" in shown
        assert "How many songs for each tag" in shown and "first use: spotyt details" in shown and songs(before) == old
        code, shown = run("update", "jazz")
        assert code == 1 and "Choose --yes to change the songs" in shown and songs(before) == old
        code, shown = run("update", "jazz", "--yes")
        assert code == 0 and "Changed: 2" in shown and tags(before)["TSOP"] == "Artist 1"
        code, shown = run("update", "jazz", "--undo")
        assert code == 0 and "artist for sorting: Artist 1 -> 1, Artist" in shown and "Taken back: 2" in shown
        assert tags(before)["TSOP"] == "1, Artist" and remembered_options(before)["sort-names"] == "artist"
        assert run("update", "jazz", "--undo")[0] == 1
        code, shown = run("update", "jazz", "--same-options")
        assert code == 0 and "Changed: 0, as they are: 2" in shown

    def test_a_run_mentions_it(self, run, before):  # noqa: F811
        assert "use: spotyt update" in run("run", "jazz")[1]
        assert "use: spotyt update" not in run("run", "jazz", "--artists", "first", "--no-release-type", "--sort-names", "artist", "--quality", "5")[1]

    def test_long_lists_are_short(self, monkeypatch):
        update = load("cli_update")
        progress = update.Progress()
        shown = []
        monkeypatch.setattr(update, "logger", SimpleNamespace(info=shown.append, warning=shown.append, debug=lambda text: None))
        song = {"spotify": {"name": "Long"}}
        for number in range(1, 501):
            progress(number, 900, song, "changed", {"TDRC": (["2001"], ["2001"])})
        assert sum(text.startswith("Long") for text in shown) == update.SHOWN and "--debug shows every song" in shown[5]
        assert "a field that more players read" in shown[0] and "Looked at 500 of 900" in shown
        progress(501, 900, song, "changed", {"TDRC": ([], ["2001"]), "TCON": ([], ["rock"])})
        assert not progress.show({"changed": 499, "same": 0, "failed": 1, "missing": 0}, "Changed")
        assert "How many songs for each tag:\n  year: 501\n  genre: 1" in shown

    @pytest.mark.parametrize("answer, code", [("y", 0), ("s", 0), ("n", 1)])
    def test_question(self, run, before, answers, monkeypatch, answer, code):  # noqa: F811
        monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
        old = songs(before)
        answers(answer)
        assert run("update", "jazz")[0] == code and (songs(before) != old) == (answer == "y")

    def test_no_earlier_run(self, run):  # noqa: F811
        assert run("update", "--liked-songs")[0] == 1


def test_undo_file_is_readable(pipe, old):  # noqa: F811
    pipe.update(old)
    first, *lines = undo.last_update(old)[0].read_text().splitlines()
    assert json.loads(first) == {"options": {}} and {json.loads(line)["file"] for line in lines} == {"Song 1.mp3", "Song 2.mp3"}


def test_undo_when_the_songs_are_somewhere_else(pipe, old):  # noqa: F811
    before, moved = tags(old), old.songs_folder.with_name("moved")
    pipe.update(old)
    old.songs_folder.rename(moved)
    with pytest.raises(errors.SpotytError, match="nothing was taken back"):
        pipe.undo_update(old)
    assert remembered_options(old)["artists"] == "all"
    if old.songs_folder.exists():
        shutil.rmtree(old.songs_folder)
    moved.rename(old.songs_folder)
    assert pipe.undo_update(old) == DONE and tags(old) == before
