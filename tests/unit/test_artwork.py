"""Finding, downloading and embedding cover art."""
import pytest
from mutagen.id3 import APIC, ID3

from tests.support.data import JPEG, PNG, entry, make_mp3
from tests.support.modules import load

artwork = load("artwork")


@pytest.fixture
def song(tmp_path):
    return make_mp3(tmp_path / "song.mp3")


def covers(path):
    return ID3(path).getall("APIC")


def test_spotify_cover_is_preferred(web, song):
    web.cover()
    result = artwork.embed_art_from_enriched(entry(1), str(song))
    assert result == {"status": 200, "size": len(JPEG), "mime_type": "image/jpeg"}
    assert covers(song)[0].data == JPEG
    assert web.requested == ["https://open.spotify.com/oembed", "https://i.scdn.co/640x640/cover"]


def test_small_spotify_cover_if_large_is_missing(web, song):
    web.cover()
    web.pages["https://i.scdn.co/300x300/cover"] = web.Response(PNG)
    del web.pages["https://i.scdn.co/640x640/cover"]
    assert artwork.embed_art_from_enriched(entry(1), str(song))["mime_type"] == "image/png"


def test_youtube_thumbnail_fallback(web, song):
    web.pages["https://img/1.jpg"] = web.Response(PNG)
    assert artwork.embed_art_from_enriched(entry(1), str(song))["status"] == 200
    assert covers(song)[0].data == PNG


@pytest.mark.parametrize("data", [entry(1), entry(1, video_id=None), entry(1, spotify_url=None), {"spotify": None}],
                         ids=["nothing-online", "no-match", "no-url", "no-data"])
def test_no_artwork_available(web, song, data):
    before = song.read_bytes()
    assert artwork.embed_art_from_enriched(data, str(song))["status"] == 400
    assert song.read_bytes() == before


def test_match_without_thumbnails(web, song):
    data = entry(1)
    data["youtube"]["snippet"]["thumbnails"] = {}
    assert artwork.embed_art_from_enriched(data, str(song))["status"] == 400


def test_embed_failure_tries_every_source(web, tmp_path):
    web.cover()
    web.pages["https://img/1.jpg"] = web.Response(PNG)
    assert artwork.embed_art_from_enriched(entry(1), str(tmp_path / "gone.mp3"))["status"] == 400
    assert "https://img/1.jpg" in web.requested


def test_embedding_replaces_the_old_cover(song):
    artwork.embed_cover_art(str(song), JPEG)
    artwork.embed_cover_art(str(song), PNG, "image/png")
    assert [c.mime for c in covers(song)] == ["image/png"]


def test_embedding_replaces_a_cover_from_another_program(song):
    tags = ID3()
    tags.add(APIC(encoding=3, mime="image/png", type=3, desc="Front", data=PNG))
    tags.save(song)
    artwork.embed_cover_art(str(song), JPEG)
    assert [c.data for c in covers(song)] == [JPEG]


def test_embedding_keeps_other_tags(song):
    load("tagger").tag_from_enriched(entry(1), str(song))
    artwork.embed_cover_art(str(song), JPEG)
    assert load("songfiles").check_song_file(str(song), entry(1)["spotify"]) == "complete"


@pytest.mark.parametrize("image", [None, b"", b"x" * 99])
def test_embed_rejects_bad_images(song, image):
    assert artwork.embed_cover_art(str(song), image)["status"] == 400


def test_embed_rejects_bad_files(tmp_path):
    assert "does not exist" in artwork.embed_cover_art(str(tmp_path / "no.mp3"), JPEG)["error"]
    (tmp_path / "junk.mp3").write_bytes(b"junk" * 500)
    assert artwork.embed_cover_art(str(tmp_path / "junk.mp3"), JPEG)["status"] == 400


def test_download_retries(web, monkeypatch):
    replies = iter([web.Response(status=500), web.Response(b"tiny"), web.Response(JPEG)])
    monkeypatch.setattr(artwork.requests, "get", lambda url, **kw: next(replies))
    assert artwork.download_image("u") == {"status": 200, "data": JPEG, "mime_type": "image/jpeg", "size": len(JPEG)}


def test_a_web_page_is_no_cover(web, song):
    """Some servers answer with a page instead of an error. The next source is used"""
    web.cover()
    web.pages["https://i.scdn.co/640x640/cover"] = web.Response(b"<html>" + b"x" * 500)
    web.pages["https://i.scdn.co/300x300/cover"] = web.Response(PNG)
    assert "not an image" in artwork.download_image("https://i.scdn.co/640x640/cover")["error"]
    assert artwork.embed_art_from_enriched(entry(1), str(song))["mime_type"] == "image/png"


def test_huge_download_is_stopped(web, monkeypatch):
    monkeypatch.setattr(artwork, "MAX_IMAGE_BYTES", 1_000_000)
    page = web.Response(JPEG + b"x" * 90_000_000)
    read = []
    chunks = page.iter_content(65536)
    page.iter_content = lambda size: (read.append(chunk) or chunk for chunk in chunks)
    web.pages["big"] = page
    assert "bigger than 1 MB" in artwork.download_image("big", max_retries=1)["error"] and len(read) < 20


def test_download_gives_up(web):
    assert "after 3 attempts" in artwork.download_image("https://nowhere")["error"]
    assert len(web.requested) == 3
    assert artwork.download_image("u", max_retries=0)["status"] == 400


def test_try_multiple_skips_empty_urls(web):
    web.pages["b"] = web.Response(JPEG)
    assert artwork.try_multiple_sources([None, "", "b"])["status"] == 200


def test_oembed_without_thumbnail(web):
    web.pages["https://open.spotify.com/oembed"] = web.Response(payload={})
    assert "No thumbnail_url" in artwork.fetch_spotify_cover_url("x")["error"]


@pytest.mark.parametrize("data, mime", [
    (JPEG, "image/jpeg"), (PNG, "image/png"), (b"GIF89a", "image/gif"), (b"RIFF....WEBPVP8", "image/webp"),
    (b"RIFF....WAVE", None), (b"<html>", None), (b"", None)])
def test_image_format(data, mime):
    assert artwork.detect_image_format(data) == mime


def test_thumbnail_order():
    thumbs = {q: {"url": f"https://i.ytimg.com/{q}/hqdefault.jpg"} for q in ("default", "high", "medium")}
    assert artwork.get_youtube_thumbnail_urls({"snippet": {"thumbnails": thumbs}}) == [
        "https://i.ytimg.com/high/maxresdefault.jpg", "https://i.ytimg.com/high/hqdefault.jpg",
        "https://i.ytimg.com/medium/hqdefault.jpg", "https://i.ytimg.com/default/hqdefault.jpg"]


@pytest.mark.parametrize("data", [None, {}, "text", {"snippet": {}}, {"snippet": {"thumbnails": {"high": {}}}}])
def test_no_thumbnails(data):
    assert artwork.get_youtube_thumbnail_urls(data) == []
