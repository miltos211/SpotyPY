"""Finding covers: the biggest first, then smaller ones, then the next source."""
import threading

import pytest
import requests

from spotyt import CoverFinder
from tests.support.data import JPEG, PNG, cover_url, entry, jpeg
from tests.support.modules import load

covers = load("covers")
OEMBED = "https://open.spotify.com/oembed"
SONG = "https://lh3.googleusercontent.com/abc=w{0}-h{0}-l90-rj"
WIDTHS = {"original": 1400, 640: 640, 300: 300}


def with_thumbnail(link, **changes):
    song = entry(1, **changes)
    song["youtube"]["snippet"]["thumbnails"] = {"default": {"url": link}}
    return song


@pytest.fixture
def sizes_there(web):
    """Spotify has only these sizes. Returns the function to set them"""
    def set_sizes(*sizes):
        web.pages.update({cover_url(size): web.Response(jpeg(WIDTHS[size])) for size in sizes})
    return set_sizes


@pytest.mark.parametrize("there, width", [(("original", 640, 300), 1400), ((640, 300), 640), ((300,), 300)])
def test_biggest_cover_first(web, sizes_there, there, width):
    sizes_there(*there)
    assert CoverFinder().find(entry(1, cover_url=cover_url(640))).width == width
    assert web.requested == [cover_url(size) for size in ("original", 640, 300) if WIDTHS[size] >= width], "nothing else is asked"


def test_own_sizes(web, sizes_there):
    sizes_there("original", 640, 300)
    song = entry(1, cover_url=cover_url(640))
    assert [CoverFinder(sizes=sizes).find(song).width for sizes in ((300,), (640, "original"))] == [300, 640]


def test_songs_of_earlier_versions(web, sizes_there):
    """They have no saved link"""
    sizes_there(640)
    web.pages[OEMBED] = web.Response(payload={"thumbnail_url": cover_url(300)})
    assert CoverFinder().find(entry(1)).width == 640
    assert web.requested == [OEMBED, cover_url("original"), cover_url(640)]


def test_saved_link_no_longer_works(web):
    web.cover()
    old = "https://i.scdn.co/image/ab67616d0000b273aaaa"
    assert CoverFinder().find(entry(1, cover_url=old)).data == JPEG


def test_youtube_is_the_fallback(web):
    web.pages[SONG.format(300)] = web.Response(jpeg(300))
    song = with_thumbnail(SONG.format(60), cover_url=cover_url(640))
    assert CoverFinder().find(song).width == 300
    assert [link for link in web.requested if "googleusercontent" in link] == [SONG.format(640), SONG.format(300)], "no original"


@pytest.mark.parametrize("options, tried", [
    ({"youtube_sizes": ("original", 300)}, ["https://lh3.googleusercontent.com/abc=s0", SONG.format(300)]),
    ({"sizes": (300,)}, [SONG.format(300)]),
    ({"sizes": ("original",)}, [SONG.format(640)]),
])
def test_own_youtube_sizes(web, options, tried):
    CoverFinder(sources=("youtube",), **options).find(with_thumbnail(SONG.format(60)))
    assert web.requested == tried


def test_own_sources(web):
    web.cover()
    web.pages["https://img/1.jpg"] = web.Response(PNG)
    assert CoverFinder(sources=("youtube", "spotify")).find(entry(1)).data == PNG
    assert web.requested == ["https://img/1.jpg"]
    assert CoverFinder(sources=["spotify"]).find(entry(1)).data == JPEG


def test_pictures_of_videos():
    link = "https://i.ytimg.com/vi/video000001/hqdefault.jpg?sqp=-oaymwEWCJADEOEB"
    assert covers.youtube_sizes(link) == [f"https://i.ytimg.com/vi/video000001/{name}.jpg" for name in ("maxresdefault", "sddefault", "hqdefault")]


def test_an_album_is_downloaded_once(web, sizes_there):
    sizes_there(640)
    finder = CoverFinder()
    assert finder.find(entry(1, cover_url=cover_url(640))) == finder.find(entry(2, cover_url=cover_url(640)))
    assert web.requested == [cover_url("original"), cover_url(640)]


def test_only_the_latest_covers_are_remembered(web, monkeypatch):
    monkeypatch.setattr(covers, "KEPT_COVERS", 2)
    finder = CoverFinder()
    for link in "abcab":
        finder._get(link)
    assert web.requested == list("abcab") and len(finder._known) == 2


def test_connection_problems_are_not_remembered(web, sizes_there):
    song = entry(1, cover_url=cover_url(640))
    web.pages.update({cover_url(size): web.Response(status=503) for size in ("original", 640, 300)})
    finder = CoverFinder(retries=2)
    assert finder.find(song) is None and web.requested.count(cover_url("original")) == 2
    sizes_there("original")
    assert finder.find(song).width == 1400


@pytest.mark.parametrize("song", [entry(1), entry(1, video_id=None), entry(1, spotify_url=None), {"spotify": None}, with_thumbnail(None)],
                         ids=["nothing-online", "no-match", "no-url", "no-data", "no-thumbnail"])
def test_nothing_found(web, song):
    assert CoverFinder().find(song) is None


@pytest.mark.parametrize("options", [{"sizes": ()}, {"sizes": ("big",)}, {"sizes": (0,)}, {"youtube_sizes": ("big",)}, {"sources": ()}, {"sources": ("bing",)}, {"retries": 0}])
def test_wrong_options(options):
    with pytest.raises(ValueError):
        CoverFinder(**options)


def test_download_tries_again(web, monkeypatch):
    replies = iter([web.Response(status=500), web.Response(status=429), web.Response(JPEG)])
    monkeypatch.setattr(covers, "_get_quickly", lambda url, **kw: next(replies))
    assert covers.download_image("u") == covers.Cover(JPEG, "image/jpeg")


def test_missing_image_is_asked_once(web):
    with pytest.raises(covers.NoCover, match="404"):
        covers.download_image("https://nowhere")
    assert len(web.requested) == 1


@pytest.mark.parametrize("content", [b"<html>" + b"x" * 500, JPEG[:50]], ids=["web page", "tiny"])
def test_no_image(web, content):
    web.pages["u"] = web.Response(content)
    with pytest.raises(covers.NoCover, match="Not an image"):
        covers.download_image("u")


def test_huge_download_is_stopped(web, monkeypatch):
    monkeypatch.setattr(covers, "MAX_IMAGE_BYTES", 1_000_000)
    page = web.Response(JPEG + b"x" * 90_000_000)
    read = []
    chunks = page.iter_content(65536)
    page.iter_content = lambda size: (read.append(chunk) or chunk for chunk in chunks)
    web.pages["big"] = page
    with pytest.raises(covers.NoCover, match="bigger than 1 MB"):
        covers.download_image("big")
    assert len(read) < 20


@pytest.mark.parametrize("data, width", [
    (jpeg(640), 640), (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x03\x20", 800), (JPEG, 0), (b"", 0), (b"\xff\xd8\xff", 0), (b"GIF89a", 0)])
def test_width(data, width):
    assert load("images").image_width(data) == width


def test_the_connection_is_kept(web, monkeypatch):
    """And no cookies, so that every request looks like the first"""
    monkeypatch.setattr(covers, "_connections", threading.local())
    used = []
    monkeypatch.setattr(requests.Session, "get", lambda session, url, **options: used.append(session) or web.Response(JPEG))
    for number in range(3):
        covers.download_image(f"https://img/{number}")
    covers.ask_spotify("https://open.spotify.com/track/1")
    assert len(used) == 4 and len(set(map(id, used))) == 1
    assert used[0].cookies.get_policy().is_not_allowed("open.spotify.com")
