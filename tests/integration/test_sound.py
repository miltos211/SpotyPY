"""The volume and the end of songs: new ones, and those that are there. With the real ffmpeg and made-up sounds."""
import shutil
from dataclasses import replace

import pytest
from mutagen.id3 import ID3, TXXX
from mutagen.mp3 import MP3

from spotyt import Lyrics, Sound
from tests.integration.test_pipeline import music, pipe, spotify  # noqa: F401 (fixtures)
from tests.integration.test_spotyt_command import run  # noqa: F401 (fixture)
from tests.integration.test_update import sound
from tests.support.modules import load
from tests.unit.test_loudness import make_sound

measure, volume = load("loudness").measure, load("volume")
remembered_options = load("remembered").remembered_options
FFMPEG = shutil.which("ffmpeg")
pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow, pytest.mark.skipif(not FFMPEG, reason="needs ffmpeg")]
OFF, FILE, TRIM = Sound(volume="off"), Sound(volume="file"), Sound(volume="off", trim_silence=True)


@pytest.fixture(scope="module")
def videos(tmp_path_factory):
    """A loud song with silence at the end, and one that is fine"""
    folder = tmp_path_factory.mktemp("youtube")
    files = {ending: [make_sound(folder / f"loud.{ending}", 4, -5, 6), make_sound(folder / f"fine.{ending}", 4, -10)] for ending in ("opus", "mp3")}
    return {**files, "mixed": [files["opus"][0], files["mp3"][1]]}


@pytest.fixture
def studio(pipe, ytdlp_command, videos, monkeypatch):  # noqa: F811
    monkeypatch.setenv("REAL_FFMPEG", FFMPEG)
    pipe.lyrics_settings = Lyrics(lyrics="off")

    def get(settings, ending="opus"):
        playlist = pipe.search(pipe.export("jazz"))
        ytdlp_command.plan({song["youtube"]["id"]["videoId"]: {"sound": file} for song, file in zip(playlist.songs, videos[ending])})
        pipe.sound_settings = settings
        assert pipe.download(playlist)["success"] == 2
        return playlist
    get.calls = ytdlp_command.calls
    return get


def song(playlist, number=1):
    return playlist.songs_folder / f"Song {number}.mp3"


def unedited(playlist):
    return sorted(file.name for file in playlist.unedited_folder.glob("*")) if playlist.unedited_folder.exists() else []


def heard(path):
    return measure(str(path), Sound())


def adjust(pipe, playlist, settings, preview=False):  # noqa: F811
    """Returns only the counts that aren't 0"""
    pipe.sound_settings = settings
    return {result: count for result, count in pipe.adjust_sound(playlist, preview).items() if count}


def test_new_songs_with_tags(studio):
    playlist = studio(Sound(), "mp3")
    tags = ID3(song(playlist))
    assert studio.calls("format") == ["mp3", "mp3"] and unedited(playlist) == []
    assert float(str(tags["TXXX:REPLAYGAIN_TRACK_GAIN"]).split()[0]) == pytest.approx(-14 - heard(song(playlist)).loudness, abs=0.1)
    assert tags.getall("APIC") and "TXXX:SPOTYT_SOUND" not in tags


def test_new_songs_that_are_changed(studio, pipe):  # noqa: F811
    playlist = studio(Sound(volume="file", trim_silence=True))
    result, before = heard(song(playlist)), heard(playlist.unedited_folder / "Song 1.mp3")
    assert studio.calls("format") == ["best", "best"] and unedited(playlist) == ["Song 1.mp3"]
    assert result.loudness == pytest.approx(-14, abs=0.3) and result.length == pytest.approx(5, abs=0.2)
    assert before.loudness > -10 and before.length == pytest.approx(10, abs=0.2)
    tags = ID3(song(playlist))
    assert tags.getall("APIC") and str(tags["TIT2"]) == "Song 1" and not volume.has_our_volume(tags)
    assert adjust(pipe, playlist, pipe.sound_settings) == {"same": 2} and pipe.download(playlist)["skipped"] == 2


def test_nothing_is_kept(studio, pipe):  # noqa: F811
    playlist = studio(Sound(volume="file", keep_unedited=False))
    before = song(playlist).read_bytes()
    assert unedited(playlist) == [] and adjust(pipe, playlist, OFF) == {"no_unedited": 1, "same": 1}
    assert song(playlist).read_bytes() == before


def test_tags_for_songs_that_are_there(studio, pipe):  # noqa: F811
    playlist = studio(OFF, "mp3")
    before, tags = sound(playlist), ID3(song(playlist))
    assert adjust(pipe, playlist, Sound(), preview=True) == {"changed": 2} and ID3(song(playlist)) == tags
    assert adjust(pipe, playlist, Sound()) == {"changed": 2} and adjust(pipe, playlist, Sound()) == {"same": 2}
    after = ID3(song(playlist))
    assert sound(playlist) == before and all(after[name] == tags[name] for name in tags) and volume.has_our_volume(after)
    assert adjust(pipe, playlist, Sound(loudness=-18)) == {"changed": 2}
    assert adjust(pipe, playlist, OFF) == {"changed": 2} and ID3(song(playlist)).keys() == tags.keys() and sound(playlist) == before


def test_change_songs_that_are_there_and_go_back(studio, pipe):  # noqa: F811
    playlist = studio(OFF, "mp3")
    before, tags, files = sound(playlist), ID3(song(playlist)), song(playlist).read_bytes()
    assert adjust(pipe, playlist, FILE, preview=True) == {"changed": 1, "same": 1} and song(playlist).read_bytes() == files and unedited(playlist) == []
    assert adjust(pipe, playlist, FILE) == {"changed": 1, "same": 1}
    assert heard(song(playlist)).loudness == pytest.approx(-14, abs=0.3)
    assert (playlist.unedited_folder / "Song 1.mp3").read_bytes() == files
    assert all(ID3(song(playlist))[name] == tags[name] for name in tags)

    assert adjust(pipe, playlist, Sound(volume="file", loudness=-20))["changed"] == 2  # from the unedited one, not from the changed one
    assert heard(song(playlist)).loudness == pytest.approx(-20, abs=0.3) and unedited(playlist) == ["Song 1.mp3", "Song 2.mp3"]
    assert (playlist.unedited_folder / "Song 1.mp3").read_bytes() == files

    newer = ID3(song(playlist))
    newer.add(TXXX(encoding=3, desc="MINE", text="stays"))
    newer.save(song(playlist), v2_version=3)
    assert adjust(pipe, playlist, OFF) == {"changed": 2} and sound(playlist) == before and unedited(playlist) == []
    assert str(ID3(song(playlist))["TXXX:MINE"]) == "stays" and "TXXX:SPOTYT_SOUND" not in ID3(song(playlist))


def test_from_changed_to_tags(studio, pipe):  # noqa: F811
    playlist = studio(FILE)
    assert adjust(pipe, playlist, Sound()) == {"changed": 2} and unedited(playlist) == []
    assert heard(song(playlist)).loudness > -10 and volume.has_our_volume(ID3(song(playlist)))


def test_silence(studio, pipe):  # noqa: F811
    playlist = studio(OFF, "mp3")
    assert adjust(pipe, playlist, TRIM) == {"changed": 1, "same": 1}
    assert MP3(song(playlist)).info.length == pytest.approx(5, abs=0.2) and heard(song(playlist)).loudness > -10
    assert volume.read_edit(ID3(song(playlist))).cut == pytest.approx(5, abs=0.2)


def test_drive_without_links(studio, pipe, monkeypatch):  # noqa: F811
    playlist = studio(OFF, "mp3")
    files = song(playlist).read_bytes()
    monkeypatch.setattr("spotyt.audio.sound.os.link", lambda *paths: (_ for _ in ()).throw(OSError("not supported")))
    assert adjust(pipe, playlist, FILE)["changed"] == 1
    assert (playlist.unedited_folder / "Song 1.mp3").read_bytes() == files and unedited(playlist) == ["Song 1.mp3"]


def test_failed_conversion_changes_nothing(studio, pipe, monkeypatch):  # noqa: F811
    playlist = studio(OFF, "mp3")
    files = song(playlist).read_bytes()

    def broken(*arguments, **more):
        raise load("loudness").SoundError("no")
    monkeypatch.setattr("spotyt.audio.sound.convert", broken)
    assert adjust(pipe, playlist, FILE) == {"failed": 1, "same": 1} and song(playlist).read_bytes() == files
    monkeypatch.undo()
    monkeypatch.setenv("REAL_FFMPEG", FFMPEG)
    assert adjust(pipe, playlist, FILE)["changed"] == 1  # the next time it works


def test_tags_from_another_program_stay(studio, pipe):  # noqa: F811
    playlist = studio(OFF, "mp3")
    tags = ID3(song(playlist))
    tags.add(TXXX(encoding=3, desc="replaygain_track_gain", text="-3.00 dB"))
    tags.save(song(playlist), v2_version=3)
    before = song(playlist).read_bytes()
    assert adjust(pipe, playlist, Sound()) == {"kept": 1, "changed": 1} and adjust(pipe, playlist, FILE)["kept"] == 1
    assert song(playlist).read_bytes() == before


def test_command(run, studio, pipe):  # noqa: F811
    playlist = studio(OFF, "mp3")
    files = song(playlist).read_bytes()

    def sound_command(*options):
        return run("sound", "jazz", "-o", str(pipe.folder), *options)
    code, out = sound_command( "--volume", "file", "--preview", "--yes")
    assert code == 0, out
    assert "only a preview" in out and "Would change: 1" in out and song(playlist).read_bytes() == files
    code, out = sound_command( "--volume", "file")  # nobody can be asked
    assert code == 1 and song(playlist).read_bytes() == files
    code, out = sound_command( "--volume", "file", "--yes")
    assert code == 0 and "changes the sound" in out and "Changed: 1" in out and song(playlist).read_bytes() != files
    code, out = sound_command( "--same-options")
    assert code == 0 and "Changed: 0" in out


@pytest.mark.parametrize("answer, used", [("same", "192K"), ("new", "0")])
def test_quality_is_asked_about(studio, pipe, monkeypatch, answer, used):  # noqa: F811
    """Only if MP3s are converted. It isn't remembered, because the others keep theirs"""
    pipe.download_settings = replace(pipe.download_settings, quality="192K")
    playlist = studio(FILE, "mp3")
    mine = pipe.download_settings = replace(pipe.download_settings, quality=0)
    questions, qualities, editor = [], [], pipe._sound_editor
    pipe.on_other_options = lambda playlist, changes: questions.append([str(change) for change in changes]) or answer
    monkeypatch.setattr(pipe, "_sound_editor", lambda playlist: qualities.append(str(pipe.download_settings.quality)) or editor(playlist))
    adjust(pipe, playlist, FILE)
    assert questions == [["quality: 192K -> 0"]] and qualities == [used]
    assert pipe.download_settings is mine and remembered_options(playlist)["quality"] == "192K"
    pipe.on_other_options = lambda *args: pytest.fail("tags have no quality") if any(change.option.name == "quality" for change in args[1]) else "new"
    adjust(pipe, playlist, Sound())
