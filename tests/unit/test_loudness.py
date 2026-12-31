"""Measuring and converting made-up sounds with the real ffmpeg."""
import shutil
import subprocess

import pytest
from mutagen.id3 import COMM, ID3, RVA2, TXXX
from mutagen.mp3 import MP3

from spotyt import Sound
from tests.support.modules import load

loudness, volume = load("loudness"), load("volume")
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def make_sound(path, seconds=4, decibels=-20, silence=0, source="sine=440:"):
    """A tone, and silence after it"""
    filters = f"volume={decibels + 18}dB,apad=pad_dur={silence}"  # ffmpeg's tone has a peak of -18 dB. It is 4 LUFS below its peak
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"{source}d={seconds}", "-af", filters, str(path)], check=True)
    return str(path)


@needs_ffmpeg
@pytest.mark.parametrize("ending", ["mp3", "opus", "m4a"])
def test_measure(tmp_path, ending):
    result = loudness.measure(make_sound(tmp_path / f"a.{ending}", 4, -20, 5), Sound())
    assert result.length == pytest.approx(9, abs=0.1) and result.music_ends == pytest.approx(4, abs=0.2)
    louder = loudness.measure(make_sound(tmp_path / f"b.{ending}", 4, -10, 0), Sound())
    assert louder.loudness - result.loudness == pytest.approx(10, abs=0.5) and louder.peak - result.peak == pytest.approx(10, abs=0.7)
    assert louder.music_ends == louder.length


@needs_ffmpeg
def test_silent_song(tmp_path):
    result = loudness.measure(make_sound(tmp_path / "a.mp3", source="anullsrc="), Sound())
    assert result.loudness is None and loudness.volume_change(result, Sound()) == 0


@needs_ffmpeg
def test_not_a_sound(tmp_path):
    (tmp_path / "a.mp3").write_text("nothing" * 1000)
    with pytest.raises(loudness.SoundError):
        loudness.measure(str(tmp_path / "a.mp3"), Sound())


@needs_ffmpeg
@pytest.mark.parametrize("quality", [0, "192K"])
def test_convert(tmp_path, quality):
    source, target = make_sound(tmp_path / "a.opus", 4, -20, 5), str(tmp_path / "b.mp3")
    before = loudness.measure(source, Sound())
    loudness.convert(source, target, quality, 5, 6)
    after = loudness.measure(target, Sound())
    assert after.loudness - before.loudness == pytest.approx(6, abs=0.5) and after.length == pytest.approx(5, abs=0.1)
    assert quality == 0 or MP3(target).info.bitrate == 192_000
    with pytest.raises(loudness.SoundError, match="length"):
        loudness.convert(source, target, quality, 20)


@pytest.mark.parametrize("measured, peak, expected", [
    (-10, 0.5, -4),    # too loud
    (-20, -10, 6),     # quiet
    (-20, -4, 3),      # up to the peak
    (-20, 1, 0),       # already higher than that: stays, instead of getting quieter
    (None, 0, 0)])
def test_volume_change(measured, peak, expected):
    assert loudness.volume_change(loudness.Measured(measured, peak, 200, 200), Sound()) == expected


@pytest.mark.parametrize("report, end", [
    ("", 100), ("silence_start: 0\nsilence_end: 5", 100),
    ("silence_start: 90\nsilence_end: 100 | silence_duration: 10", 90), ("silence_start: 50\nsilence_end: 60\nsilence_start: 95", 95),
    ("silence_start: -0.01\nsilence_end: 100", 0)])
def test_end_of_music(report, end):
    assert loudness._end_of_music(report, 100) == end


def test_volume_tags():
    tags, settings = ID3(), Sound()
    volume.write_volume(tags, settings, -4.1, 0.5)
    assert str(tags["TXXX:REPLAYGAIN_TRACK_GAIN"]) == "-4.10 dB" and str(tags["TXXX:REPLAYGAIN_TRACK_PEAK"]) == "1.059254"
    fields = str(tags["COMM:iTunNORM:eng"]).split()
    assert len(fields) == 10 and int(fields[0], 16) == 2570 and all(len(field) == 8 for field in fields)
    assert volume.has_wanted_volume(tags, settings) and not volume.has_wanted_volume(tags, Sound(loudness=-18)) and not volume.has_other_volume(tags)
    volume.write_volume(tags, settings)
    assert not tags


@pytest.mark.parametrize("frame", [TXXX(encoding=3, desc="replaygain_track_gain", text="-3 dB"), COMM(encoding=0, lang="eng", desc="iTunNORM", text=" 1"),
                                   RVA2(desc="track", channel=1, gain=-3, peak=1)])
def test_tags_of_another_program(frame):
    tags = ID3()
    tags.add(frame)
    assert volume.has_other_volume(tags)
    volume.write_volume(tags, Sound())
    assert len(tags) == 1


def test_changed_by_another_program():
    tags = ID3()
    volume.write_volume(tags, Sound(), -4)
    tags.add(TXXX(encoding=3, desc="REPLAYGAIN_TRACK_GAIN", text="-9.00 dB"))
    assert volume.has_other_volume(tags) and not volume.has_our_volume(tags)


def test_edit_mark():
    tags, edit = ID3(), volume.Edit("volume -14 -1", -3.5, 2.25)
    volume.write_edit(tags, edit)
    assert volume.read_edit(tags) == edit
    volume.write_edit(tags, volume.Edit())
    assert not tags and volume.read_edit(tags) == volume.Edit()
    tags.add(TXXX(encoding=3, desc="SPOTYT_SOUND", text="broken"))
    assert volume.read_edit(tags) == volume.Edit()


@pytest.mark.parametrize("settings", [{"volume": "loud"}, {"loudness": 3}, {"max_peak": 1}, {"silence_over": 1, "silence_kept": 2},
                                      {"silence_level": 0}, {"loudness": "x"}])
def test_wrong_settings(settings):
    with pytest.raises(ValueError):
        Sound(**settings)
