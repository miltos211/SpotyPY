"""Talking is cut out of normal videos: new songs, and those that are there. With the real ffmpeg, a made-up sound and a fake SponsorBlock."""
import pytest
from mutagen.id3 import ID3
from mutagen.mp3 import MP3

from spotyt import Sound
from tests.integration.test_pipeline import music, pipe, spotify  # noqa: F401 (fixtures)
from tests.integration.test_sound import adjust, heard, pytestmark, song, studio, unedited, videos  # noqa: F401 (fixtures and marks)
from tests.integration.test_spotyt_command import run  # noqa: F401 (fixture)
from tests.integration.test_update import sound
from tests.support.modules import load
from tests.unit.test_sponsorblock import address, marked

volume = load("volume")
OFF, CUT = Sound(volume="off"), Sound(volume="off", sponsorblock=True)


@pytest.fixture
def talking(studio, pipe, spotify, music, web, monkeypatch):  # noqa: F811
    """The first song is from a normal video of 10 seconds, with talking in the first 2 of them"""
    for item in spotify.items:
        item["track"]["duration_ms"] = 8000
    search = music.search
    pictures = {"id-1": [{"url": "https://i.ytimg.com/vi/id-1"}]}
    monkeypatch.setattr(music, "search", lambda query, **kind: [{**found, "thumbnails": pictures.get(found["videoId"], [])} for found in search(query, **kind)])
    web.pages[address("id-1")] = marked("id-1", (0, 2), videoDuration=10)
    return studio


def looked_up(web):
    return [page for page in web.requested if "sponsor" in page]


def test_new_songs(talking, pipe, web):  # noqa: F811
    playlist = talking(Sound(sponsorblock=True), "mixed")
    assert sorted(talking.calls("format")) == ["best", "mp3"] and unedited(playlist) == ["Song 1.mp3"] and len(looked_up(web)) == 1
    assert MP3(song(playlist)).info.length == pytest.approx(8, abs=0.2)
    tags = ID3(song(playlist))
    assert volume.read_edit(tags) == volume.Edit("sponsorblock", parts=((0, 2),)) and volume.has_our_volume(tags) and tags.getall("APIC")
    assert MP3(playlist.unedited_folder / "Song 1.mp3").info.length == pytest.approx(10, abs=0.2)
    assert adjust(pipe, playlist, pipe.sound_settings) == {"same": 2} and len(looked_up(web)) == 1


def test_songs_that_are_there_and_back(talking, pipe, web):  # noqa: F811
    playlist = talking(OFF, "mp3")
    before, files = sound(playlist), song(playlist).read_bytes()
    assert looked_up(web) == []
    assert adjust(pipe, playlist, CUT, preview=True) == {"changed": 1, "same": 1} and song(playlist).read_bytes() == files
    assert adjust(pipe, playlist, CUT) == {"changed": 1, "same": 1} and adjust(pipe, playlist, CUT) == {"same": 2}
    assert MP3(song(playlist)).info.length == pytest.approx(8, abs=0.2) and unedited(playlist) == ["Song 1.mp3"]
    assert adjust(pipe, playlist, Sound(volume="file", trim_silence=True, sponsorblock=True))["changed"] == 1
    assert MP3(song(playlist)).info.length == pytest.approx(3, abs=0.2) and heard(song(playlist)).loudness == pytest.approx(-14, abs=0.3)
    assert adjust(pipe, playlist, OFF) == {"changed": 1, "same": 1} and sound(playlist) == before and unedited(playlist) == []


def test_nothing_marked(talking, pipe, web):  # noqa: F811
    playlist = talking(OFF, "mp3")
    del web.pages[address("id-1")]
    before = sound(playlist)
    assert adjust(pipe, playlist, CUT) == {"same": 2} and adjust(pipe, playlist, CUT) == {"same": 2}
    assert len(looked_up(web)) == 1 and sound(playlist) == before and unedited(playlist) == []


def test_no_answer(talking, pipe, web):  # noqa: F811
    answer = web.pages[address("id-1")]
    web.pages[address("id-1")] = web.Response(status=500)
    playlist = talking(CUT, "mp3")
    files = song(playlist).read_bytes()
    assert MP3(song(playlist)).info.length == pytest.approx(10, abs=0.2) and unedited(playlist) == []
    assert adjust(pipe, playlist, CUT) == {"failed": 1, "same": 1} and song(playlist).read_bytes() == files
    web.pages[address("id-1")] = answer
    assert adjust(pipe, playlist, CUT)["changed"] == 1  # the next time it works


def test_command(run, talking, pipe):  # noqa: F811
    playlist = talking(OFF, "mp3")
    code, out = run("sound", "jazz", "-o", str(pipe.folder), "--volume", "off", "--sponsorblock", "--yes")
    assert code == 0 and "2.0 s without music removed" in out and "parts without music" in out and unedited(playlist) == ["Song 1.mp3"]
    code, out = run("sound", "jazz", "-o", str(pipe.folder), "--volume", "off", "--yes")
    assert code == 0 and unedited(playlist) == []
