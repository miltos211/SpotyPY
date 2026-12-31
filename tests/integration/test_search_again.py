"""YouTube Music can't be reached, or refuses some of the searches."""
import pytest

from tests.integration.test_pipeline import music, pipe, pushed, spotify  # noqa: F401 (fixtures)
from tests.support.data import entry
from tests.support.modules import load

errors, store, common, pipeline = load("errors"), load("store"), load("cli"), load("pipeline")
pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]


@pytest.fixture
def refuse(music, monkeypatch):  # noqa: F811
    """refuse("Song 1"): searches with this text fail. refuse("") refuses all, refuse(None) none"""
    normal = music.search

    def change(text):
        def search(query, **options):
            if text is not None and text in query:
                raise TimeoutError("offline")
            return normal(query, **options)
        monkeypatch.setattr(music, "search", search)
    return change


def videos(playlist):
    return [song["youtube"] and song["youtube"]["id"]["videoId"] for song in playlist.songs]


def test_offline_changes_nothing(pipe, refuse):  # noqa: F811
    result, _ = pipe.run("jazz")
    before = result.enriched_file.read_bytes()
    refuse("")
    with pytest.raises(errors.YouTubeError, match="Nothing was changed"):
        pipe.run("jazz", fresh=True)
    assert result.enriched_file.read_bytes() == before


def test_failed_songs_keep_their_earlier_video(pipe, refuse):  # noqa: F811
    pipe.run("jazz")
    refuse("Song 1")
    result = pipe.search(pipe.load_export("jazz"))
    assert videos(result) == ["id-1", "id-2"]
    assert [song["download_state"]["status"] for song in result.songs] == ["completed", "pending"]
    assert not any("search_failed" in song for song in result.songs)


def test_failed_songs_are_searched_again(pipe, refuse, music):  # noqa: F811
    refuse("Song 1")
    result, counts = pipe.run("jazz")
    assert (videos(result), counts["success"], counts["unavailable"]) == ([None, "id-2"], 1, 1)
    assert pipe.load("jazz").songs[0]["search_failed"] is True

    result, counts = pipe.run("jazz")
    assert counts["unavailable"] == 1, "still offline: only a warning"
    refuse(None)
    music.searches = 0
    result, counts = pipe.run("jazz")
    assert (videos(result), counts["success"], counts["skipped"], music.searches) == (["id-1", "id-2"], 1, 1, 1)
    assert "search_failed" not in pipe.load("jazz").songs[0]


def test_file_of_an_earlier_version_without_any_video(pipe):  # noqa: F811
    """There, failed searches looked like songs without a video"""
    store.save_tracks([entry(1, video_id=None), entry(2, video_id=None)], str(pipe.folder / "out" / "jazz-enriched.json"))
    assert pipe.run("jazz")[1]["success"] == 2


def test_download_without_youtube_music(pipe, monkeypatch, caplog):  # noqa: F811
    def offline():
        raise errors.YouTubeError("Can't reach YouTube Music")

    monkeypatch.setattr(load("music"), "connect_youtube_music", offline)
    songs = [entry(1), {**entry(2, video_id=None), "search_failed": True}]
    store.save_tracks(songs, str(pipe.folder / "out" / "jazz-enriched.json"))
    counts = pipe.run("jazz")[1]
    assert (counts["success"], counts["unavailable"]) == (1, 1) and "still have no video" in caplog.text


def test_nothing_usable_is_a_failure(pipe):  # noqa: F811
    counts = {"success": 0, "failed": 0, "skipped": 0, "unavailable": 2, "metadata_failed": 0}
    playlist = pipe.export("jazz")
    assert common.show_downloads(playlist, counts) is False
    assert common.show_downloads(playlist, {**counts, "skipped": 1}) is True


def test_replacement_survives_a_new_search(pipe, ytdlp_command, pushed):  # noqa: F811
    ytdlp_command.plan({"id-1": {"error": "ERROR: broken"}, "search": "Song 1 (Lyrics)\nlyrics00001\n3:20"})
    pipe.run("jazz")
    result, _ = pipe.run("jazz", fresh=True)
    pipe.push(result)
    assert pushed[-1] == ("PL1", ["lyrics00001", "id-2"])


def test_opened_file_keeps_its_matches_too(pipe, refuse, tmp_path):  # noqa: F811
    path = tmp_path / "mine-enriched.json"
    store.save_tracks([entry(1), entry(2)], str(path))
    refuse("Song 1")
    assert videos(pipe.search(pipe.open_file(path))) == ["video000001", "id-2"]
