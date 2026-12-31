"""A song from a best-of gets the album, year and cover of the original: new songs, spotyt update and spotyt covers."""
import json

import pytest
from mutagen.id3 import APIC, ID3

from spotyt import CoverFinder, Download, Files, Tags
from tests.conftest import Response
from tests.integration.test_pipeline import music, pipe, spotify  # noqa: F401 (fixtures)
from tests.integration.test_spotyt_command import run  # noqa: F401 (fixture)
from tests.integration.test_update import everything, sound
from tests.support.data import jpeg, spotify_item
from tests.support.modules import load

pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]

BEST_OF, ALBUM, BIGGER = jpeg(640), jpeg(641), jpeg(1500)
HITS = {"name": "Greatest Hits", "release_date": "1999", "album_type": "compilation", "artists": [{"name": "Various Artists"}], "total_tracks": 40,
        "images": [{"url": "https://covers/hits", "width": 640}]}
FIRST = {"name": "Album", "release_date": "1985", "album_type": "album", "artists": [{"name": "Artist 1"}], "total_tracks": 10,
         "images": [{"url": "https://covers/album", "width": 640}]}
OWN = Tags(original_album=False, earliest_year=False)


@pytest.fixture
def albums(pipe, spotify, web):  # noqa: F811
    """The best-of comes first in the playlist"""
    spotify.items[:] = [spotify_item(1, name="One", album=HITS), spotify_item(2, name="One - Remastered", artists=[{"name": "Artist 1"}], album=FIRST)]
    web.pages.update({"https://covers/hits": Response(BEST_OF), "https://covers/album": Response(ALBUM)})
    pipe.download_settings = Download(sleep=(0, 0), pace=None)
    return pipe


def about(playlist, name="One"):
    tags = ID3(playlist.songs_folder / f"{name}.mp3")
    return str(tags["TALB"]), str(tags.get("TDRC", tags.get("TYER"))), str(tags["TPE2"]), "TCMP" in tags, tags.getall("APIC")[0].data


@pytest.fixture
def best_of(albums):
    """Only that one is downloaded, by an earlier version"""
    albums.tag_settings = OWN
    playlist = albums.export("jazz")
    albums.search(playlist)
    songs, playlist.songs = playlist.songs, playlist.songs[:1]
    albums.download(playlist)
    playlist.songs = songs
    playlist.enriched_file.write_text(json.dumps(songs))
    albums.tag_settings = Tags()
    assert about(playlist)[0] == "Greatest Hits" and about(playlist)[3:] == (True, BEST_OF)
    return albums.load("jazz")


ORIGINAL = ("Album", "1985", "Artist 1", False, ALBUM)


def test_the_original_is_downloaded(albums):
    result, counts = albums.run("jazz")
    assert (counts["success"], counts["skipped"]) == (1, 1)
    assert [file.name for file in result.songs_folder.glob("*.mp3")] == ["One - Remastered.mp3"] and about(result, "One - Remastered") == ORIGINAL
    assert albums.run("jazz")[1]["skipped"] == 2


def test_only_the_best_of_has_a_video(albums):
    playlist = albums.search(albums.export("jazz"))
    playlist.songs[1]["youtube"] = None
    assert albums.download(playlist)["success"] == 1
    assert about(playlist) == ORIGINAL and str(ID3(playlist.songs_folder / "One.mp3")["TIT2"]) == "One"
    saved = json.loads(playlist.enriched_file.read_text())
    assert saved[0]["spotify"]["album"] == "Greatest Hits" and "albums" not in saved[0], "what Spotify says stays as it is"
    assert albums.download(playlist)["skipped"] == 2, "it is still found"
    assert albums.update(playlist)["same"] == 1


def test_update_and_undo(albums, best_of, web):
    before, heard = about(best_of), sound(best_of)
    everywhere, seen, web.requested = everything(albums.folder), [], []
    albums.update(best_of, preview=True, on_progress=lambda *args: seen.append(args))
    changes = next(args[4] for args in seen if args[3] == "changed")
    assert changes["APIC"] == changes["TALB"] == (["Greatest Hits"], ["Album"]) and changes["TCMP"] == (["1"], [])
    assert everything(albums.folder) == everywhere and web.requested == []

    assert albums.update(best_of)["changed"] == 1
    assert about(best_of) == ORIGINAL and sound(best_of) == heard
    assert albums.update(best_of)["changed"] == 0
    assert albums.download(best_of)["skipped"] == 2, "no new download"
    assert albums.undo_update(best_of)["changed"] == 1
    assert about(best_of) == before and sound(best_of) == heard
    assert not list((albums.folder / "out/.undo").rglob("*.old")), "the saved cover isn't needed anymore"


def test_undo_keeps_a_cover_of_the_user(albums, best_of):
    albums.update(best_of)
    path = best_of.songs_folder / "One.mp3"
    tags = ID3(path)
    tags.delall("APIC")
    tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="mine", data=BIGGER))
    tags.save(path, v2_version=3)
    albums.undo_update(best_of)
    assert about(best_of)[0] == "Greatest Hits" and about(best_of)[4] == BIGGER


def test_turning_it_off(albums, best_of):
    before = about(best_of)
    albums.update(best_of)
    albums.tag_settings = OWN
    albums.update(best_of)
    assert about(best_of) == before


def test_without_the_cover_nothing_changes(albums, best_of, web, caplog):
    before = everything(best_of.songs_folder)
    del web.pages["https://covers/album"], web.pages["https://open.spotify.com/oembed"]
    assert albums.update(best_of)["failed"] == 1
    assert everything(best_of.songs_folder) == before and "the cover of Album can't be loaded" in caplog.text


def test_covers_from_youtube_only(albums, best_of):
    """They don't belong to an album"""
    albums.covers = CoverFinder(sources=("youtube",))
    assert albums.update(best_of)["changed"] == 1
    assert about(best_of) == (*ORIGINAL[:4], BEST_OF)


def test_covers_stay_with_the_album(albums, best_of, web):
    albums.update(best_of)
    web.pages["https://covers/album"] = Response(BIGGER)
    web.pages["https://covers/hits"] = Response(jpeg(2000))
    albums.covers = CoverFinder(sizes=("original",))
    path = best_of.songs_folder / "One.mp3"
    tags = ID3(path)
    tags.getall("APIC")[0].data = jpeg(300)
    tags.save(path, v2_version=3)
    albums.update_covers(best_of)
    assert about(best_of)[4] == BIGGER


def test_command(run, spotify, web):  # noqa: F811
    spotify.items[:] = [spotify_item(1, name="One", album=HITS)]
    web.pages.update({"https://covers/hits": Response(BEST_OF), "https://covers/album": Response(ALBUM)})
    assert run("run", "jazz", "--sleep", "0-0", "--pace", "none")[0] == 0
    spotify.items.append(spotify_item(2, name="One - Remastered", artists=[{"name": "Artist 1"}], album=FIRST))
    assert "Downloaded: 0, already there: 2" in run("sync", "jazz")[1]
    code, shown = run("update", "jazz", "--preview")
    assert code == 0 and "cover of the album: Greatest Hits -> Album" in shown
    assert "Greatest Hits" not in run("update", "jazz", "--preview", "--no-original-album", "--yes")[1]
    assert run("update", "jazz")[0] == 0 and "cover of the album: Album -> Greatest Hits" in run("update", "jazz", "--undo")[1]


def test_folders_have_the_album_of_the_tags(albums, best_of):
    """Also if the tags were made with other options than those of the pipeline"""
    albums.tag_settings = OWN
    albums.update(best_of)
    albums.tag_settings, albums.file_settings = Tags(), Files(names="{album}/{title}")
    albums.rename(best_of)
    assert about(best_of, "Greatest Hits/One")[0] == "Greatest Hits"
    albums.update(best_of)
    albums.rename(best_of)
    assert about(best_of, "Album/One")[0] == "Album"
