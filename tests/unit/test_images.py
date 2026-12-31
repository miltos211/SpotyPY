"""Turning covers into JPGs that every player can show. Uses the real ffmpeg."""
import shutil
import subprocess

import pytest
from mutagen.id3 import ID3

from spotyt import CoverFinder
from tests.support.data import JPEG, cover_url, entry, jpeg, make_mp3
from tests.support.modules import load

artwork, images, tagger = load("artwork"), load("images"), load("tagger")
Rules = images.ImageRules
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def ffmpeg(*options, data=None):
    return subprocess.run(["ffmpeg", "-v", "error", *options, "pipe:1"], input=data, capture_output=True, check=True).stdout


def picture(*options, color="red"):
    """A real image, 300 pixels wide"""
    return ffmpeg("-f", "lavfi", "-i", f"color={color}:s=300x300,format=rgba", "-frames:v", "1", *options)


def noise(size):
    """Hard to compress"""
    return ffmpeg("-f", "lavfi", "-i", f"nullsrc=s={size}x{size},geq=random(1)*255:128:128", "-frames:v", "1", "-q:v", "2", "-f", "mjpeg")


PNG = ("-c:v", "png", "-f", "image2pipe")


@needs_ffmpeg
@pytest.mark.parametrize("options, color, expected", [
    (PNG, "red", (254, 0, 0)), (("-f", "gif"), "red", (254, 0, 0)), (("-pix_fmt", "gray", "-f", "mjpeg"), "gray", (128, 128, 128)),
    (PNG, "black@0.0", (255, 255, 255))], ids=["png", "gif", "grayscale", "transparent"])
def test_other_kinds_become_jpg(options, color, expected):
    data = picture(*options, color=color)
    result = Rules().apply(data)
    assert images._jpeg_info(result) == (0xC0, 300, 3) and Rules().fits(result)
    shown = ffmpeg("-i", "pipe:0", "-vf", "scale=1:1,format=rgb24", "-f", "rawvideo", data=result)
    assert all(abs(value - wanted) < 5 for value, wanted in zip(shown, expected, strict=True)), tuple(shown)
    assert Rules(jpg=False).apply(data) == data


@needs_ffmpeg
def test_limits():
    big = noise(600)
    assert Rules().apply(big) == big, "a normal one is never saved again"
    assert images.image_width(Rules(max_width=200).apply(big)) == 200
    limited = Rules(max_kb=100).apply(big)
    assert 20_000 < len(limited) <= 100_000 < len(big) and images.image_width(limited) > 200
    assert images.image_width(Rules(max_kb=100, max_width=250).apply(big)) <= 250


@pytest.mark.parametrize("data", [b"\x89PNG\r\n\x1a\nbroken" * 20, b"RIFF1234WEBP" + b"x" * 200])
def test_broken_images_stay(data):
    assert Rules().apply(data) == data and Rules(max_width=100).apply(data) == data


def test_without_ffmpeg(monkeypatch):
    monkeypatch.setenv("PATH", "")
    assert Rules(max_width=100).apply(jpeg(300)) == jpeg(300)


@pytest.mark.parametrize("data, fine", [(jpeg(640), True), (JPEG, True), (jpeg(640).replace(b"\xff\xc0", b"\xff\xc2"), False), (b"GIF89a", False)])
def test_what_has_to_change(data, fine):
    assert Rules().fits(data) == fine and Rules(jpg=False).fits(data)


@pytest.mark.parametrize("rules", [{"max_width": 5}, {"max_kb": 1.5}, {"quality": 0}, {"quality": None}, {"max_kb": True}])
def test_wrong_settings(rules):
    with pytest.raises(ValueError):
        CoverFinder(**rules)


def test_the_finder_keeps_its_rules():
    finder = CoverFinder(max_kb=500, quality=5).changed(sizes=(300,))
    assert (finder.max_kb, finder.quality, finder.jpg, finder.sizes) == (500, 5, True, (300,))
    assert CoverFinder(max_width=500).enough == 500 and CoverFinder().enough == 641


@needs_ffmpeg
def test_new_and_earlier_songs(web, tmp_path):
    png = picture(*PNG)
    web.pages[cover_url("original")] = web.Response(png)
    song = entry(1, cover_url=cover_url(640))
    assert CoverFinder().find(song).mime_type == "image/jpeg" and CoverFinder(jpg=False).find(song).data == png

    path = make_mp3(tmp_path / "songs" / "Song 1.mp3")
    tagger.tag_from_enriched(song, str(path))
    artwork.embed_cover_art(str(path), noise(700))
    web.requested.clear()
    assert artwork.replace_covers([song], str(path.parent), CoverFinder())["kept"] == 1
    small = CoverFinder(max_kb=100)
    assert artwork.replace_covers([song], str(path.parent), small)["updated"] == 1 and web.requested == []
    cover, = ID3(path).getall("APIC")
    assert len(cover.data) <= 100_000 and cover.mime == "image/jpeg" and "TIT2" in ID3(path)
