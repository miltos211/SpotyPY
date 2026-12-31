"""Putting covers into MP3s. Finding them: test_covers.py"""
import pytest
from mutagen.id3 import APIC, ID3

from spotyt import CoverFinder
from tests.support.data import JPEG, PNG, cover_url, entry, jpeg, make_mp3
from tests.support.modules import load

artwork = load("artwork")


@pytest.fixture
def song(tmp_path):
    return make_mp3(tmp_path / "song.mp3")


def covers(path):
    return ID3(path).getall("APIC")


def test_cover_is_found_and_added(web, song):
    web.cover()
    assert artwork.embed_art_from_enriched(entry(1), str(song)) == {"status": 200, "size": len(JPEG), "mime_type": "image/jpeg"}
    assert covers(song)[0].data == JPEG


def test_own_cover_finder(web, song):
    web.pages[cover_url(300)] = web.Response(PNG)
    web.pages[cover_url("original")] = web.Response(JPEG)
    small = CoverFinder(sizes=(300,))
    assert artwork.embed_art_from_enriched(entry(1, cover_url=cover_url(640)), str(song), small)["mime_type"] == "image/png"


def test_no_cover_changes_nothing(web, song):
    before = song.read_bytes()
    assert artwork.embed_art_from_enriched(entry(1), str(song))["status"] == 400
    assert song.read_bytes() == before


class TestUpdate:
    """Bigger covers for songs that are already there"""
    @pytest.fixture
    def update(self, tmp_path, web):
        def run(old, online, **changes):
            path, data = tmp_path / "Song 1.mp3", entry(1, cover_url=cover_url(640), **changes)
            if old is not None:
                load("tagger").tag_from_enriched(entry(1), str(make_mp3(path)))
                if old:
                    artwork.embed_cover_art(str(path), old)
            web.pages.update({cover_url(size): web.Response(jpeg(1400 if size == "original" else size)) for size in online})
            steps = []
            counts = artwork.replace_covers([data], [str(tmp_path / "Song 1.mp3")], on_progress=lambda *step: steps.append(step))
            result = next(name for name, count in counts.items() if count)
            assert steps == [(1, 1, data, result)] and sum(counts.values()) == 1
            return result, [load("images").image_width(c.data) for c in covers(path)] if path.exists() else None
        return run

    @pytest.mark.parametrize("old, online, expected", [
        (jpeg(300), [640], ("updated", [640])),
        (jpeg(640), ["original"], ("updated", [1400])),
        (jpeg(640), [640], ("kept", [640])),
        (jpeg(640), [300], ("kept", [640])),
        (jpeg(300), [], ("kept", [300])),
        (b"", [300], ("updated", [300])),
        (b"", [], ("failed", [])),
        (None, [640], ("missing", None)),
    ], ids=["bigger", "original", "same", "smaller", "offline", "had-none", "still-none", "not-downloaded"])
    def test_result(self, update, old, online, expected):
        assert update(old, online) == expected

    def test_big_enough_is_not_searched(self, update, web):
        assert update(jpeg(1000), ["original"]) == ("kept", [1000]) and web.requested == []

    def test_another_song_is_not_touched(self, update):
        assert update(jpeg(300), [640], spotify_url="x", isrc="y", id="z") == ("missing", [300])

    def test_cannot_be_saved(self, update, monkeypatch):
        embed = artwork.embed_cover_art
        monkeypatch.setattr(artwork, "embed_cover_art", lambda path, data, *mime: embed(path, data) if data == jpeg(300) else {"status": 400, "error": "full"})
        assert update(jpeg(300), [640]) == ("failed", [300])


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


@pytest.mark.parametrize("data, mime", [
    (JPEG, "image/jpeg"), (PNG, "image/png"), (b"GIF89a", "image/gif"), (b"RIFF....WEBPVP8", "image/webp"),
    (b"RIFF....WAVE", None), (b"<html>", None), (b"", None)])
def test_image_format(data, mime):
    assert artwork.detect_image_format(data) == mime
