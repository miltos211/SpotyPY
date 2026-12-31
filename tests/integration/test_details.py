"""Album artists, genres, totals and so on: with each export, and added to files of earlier versions."""
import json

import pytest

from tests.integration.test_pipeline import music, pipe  # noqa: F401 (fixtures)
from tests.integration.test_spotyt_command import run  # noqa: F401 (fixture)
from tests.support.data import spotify_item, track
from tests.support.modules import load
from tests.unit.test_spotify import FakeSpotify, error, playlist

details, settings, songs = load("spotify_details"), load("settings"), load("songs")
pytestmark = [pytest.mark.usefixtures("web"), pytest.mark.slow]

NEW = {"added_at", "artist_ids", "album_id", "album_artists", "album_type", "album_tracks", "genres", "disc_tracks", "disc_total"}
GENRES = {"A1": [], "A2": ["trap"], "A3": ["rock", "folk"]}


def full_item(n, artists=("A1",), album="AL1", total=3, disc=1):
    item = spotify_item(n, artists=[{"name": f"Name {a}", "id": a} for a in artists], disc_number=disc, album={
        "name": "Album", "id": album, "release_date": "2001", "album_type": "album", "total_tracks": total,
        "artists": [{"name": "Name A1", "id": "A1"}]})
    return {**item, "added_at": f"2020-01-0{n}T00:00:00Z"}


class Spotify(FakeSpotify):
    broken = ()  # what doesn't work, such as "artists"
    discs = {"AL1": [1, 1, 2], "BIG": [1] * 40 + [2] * 30, "ONE": [1]}

    def _answer(self, name, ids, known):
        self.asked.append((name, len(ids)))
        if name in self.broken:
            raise error(500)
        return {name: [known.get(key) for key in ids]}

    def artists(self, ids):
        return self._answer("artists", ids, {key: {"genres": genres} for key, genres in GENRES.items()})

    def albums(self, ids):
        return self._answer("albums", ids, {key: {"id": key, "tracks": self._songs(key, 50, 0)} for key in self.discs})

    def album_tracks(self, album_id, limit, offset):
        self.asked.append(("album_tracks", offset))
        return self._songs(album_id, limit, offset)

    def _songs(self, key, limit, offset):
        discs = self.discs[key]
        return {"items": [{"disc_number": disc} for disc in discs[offset:offset + limit]], "next": "more" if offset + limit < len(discs) else None}


@pytest.fixture
def spotify(monkeypatch):
    sp = Spotify([full_item(1), full_item(2, ("A1", "A3", "A2"), disc=2)])
    sp.current_user_playlists = lambda limit, offset=0: {"items": [dict(playlist(1), name="Jazz", id="3" * 22)], "next": None}
    monkeypatch.setattr(load("spotify_auth"), "connect_spotify", lambda login_file: sp)
    monkeypatch.setattr(details.time, "sleep", lambda seconds: None)
    return sp


def make_old(playlist):
    """As an earlier version saved it. Also returns the content"""
    for file in (playlist.enriched_file, playlist.export_file):
        data = json.loads(file.read_text())
        for song in data:
            for field in NEW:
                song.get("spotify", song).pop(field, None)
        file.write_text(json.dumps(data))
    return json.loads(playlist.enriched_file.read_text())


def test_export(pipe, spotify):  # noqa: F811
    first, second = pipe.export("jazz").songs
    assert first == {**first, "added_at": "2020-01-01T00:00:00Z", "artist_ids": ["A1"], "album_id": "AL1", "album_artists": ["Name A1"],
                     "album_type": "album", "album_tracks": 3, "genres": [], "disc_tracks": 2, "disc_total": 2}
    assert second["genres"] == ["rock", "folk"] and (second["disc_tracks"], second["disc_total"]) == (1, 2)
    assert spotify.asked == [("artists", 3), ("albums", 1)]


def test_export_without_them(pipe, spotify):  # noqa: F811
    pipe.export_settings = settings.Export(details=False)
    assert "genres" not in pipe.export("jazz").songs[0] and spotify.asked == []


@pytest.mark.parametrize("broken, missing", [(("artists",), {"genres"}), (("albums",), {"disc_tracks", "disc_total"}), (("artists", "albums"), {"genres", "disc_tracks", "disc_total"})])
def test_problems_never_cost_the_export(pipe, spotify, caplog, broken, missing):  # noqa: F811
    spotify.broken = broken
    result, counts = pipe.run("jazz")
    assert counts["success"] == 2 and {field for field in NEW if field not in result.songs[0]["spotify"]} >= missing
    assert "Spotify doesn't tell more about the" in caplog.text
    spotify.broken = ()
    assert pipe.add_details(result) == 0 and NEW <= result.songs[1]["spotify"].keys()


@pytest.mark.parametrize("liked", [True, False])
def test_earlier_version(pipe, spotify, liked):  # noqa: F811
    result, _ = pipe.run_liked_songs() if liked else pipe.run("jazz")
    new = json.loads(result.enriched_file.read_text())
    old = make_old(result)
    old[0]["spotify"].update(name="Changed by hand", genres=["mine"])
    result.enriched_file.write_text(json.dumps(old))
    spotify.asked.clear()
    songs_before = {file: file.read_bytes() for file in result.songs_folder.iterdir()}

    again = pipe.earlier_liked_songs() if liked else pipe.load("jazz")
    assert pipe.add_details(again) == 0
    saved = json.loads(result.enriched_file.read_text())
    assert saved[0]["spotify"] == {**new[0]["spotify"], "name": "Changed by hand", "genres": ["mine"]} and saved[1] == new[1]
    assert [song["download_state"] for song in saved] == [song["download_state"] for song in old]
    assert NEW <= json.loads(result.export_file.read_text())[1].keys()
    assert "tracks" not in dict(spotify.asked)  # the list already had them
    assert {file: file.read_bytes() for file in result.songs_folder.iterdir()} == songs_before
    spotify.asked.clear()
    calls = len(spotify.calls)
    assert pipe.add_details(again) == 0 and spotify.asked == [] and len(spotify.calls) == calls


def test_song_that_is_no_longer_in_the_list(pipe, spotify):  # noqa: F811
    result, _ = pipe.run("jazz")
    make_old(result)
    gone = spotify.items.pop(0)
    spotify.tracks = lambda ids: {"tracks": [gone["track"]]}
    again = pipe.load("jazz")
    assert pipe.add_details(again) == 0
    assert again.songs[0]["spotify"]["album_type"] == "album" and "added_at" not in again.songs[0]["spotify"]


def test_song_that_spotify_no_longer_has(pipe, spotify):  # noqa: F811
    result, _ = pipe.run("jazz")
    make_old(result)
    del spotify.items[0]
    assert pipe.add_details(pipe.load("jazz")) == 1


def test_big_albums_and_singles(spotify):
    tracks = [load("spotify_tracks").to_track(full_item(n, album=album, total=total, disc=disc)["track"])
              for n, (album, total, disc) in enumerate([("BIG", 70, 2), ("ONE", 1, 1), ("GONE", 5, 1)], 1)]
    assert details.add_details(spotify, tracks, pause=0) == 0
    assert [(song["disc_tracks"], song["disc_total"]) for song in tracks] == [(30, 2), (1, 1), (None, None)]
    assert spotify.asked == [("artists", 1), ("albums", 2), ("album_tracks", 0), ("album_tracks", 50)]


def test_many_songs_in_few_requests(spotify):
    tracks = [track(n, artists=["X"]) | {"artist_ids": [f"X{n}"], "album_id": f"L{n}", "album_artists": [], "album_type": "album", "album_tracks": 9}
              for n in range(1, 121)]
    assert details.add_details(spotify, tracks + [track(1, id=None)], pause=0) == 0
    assert spotify.asked == [("artists", 50), ("artists", 50), ("artists", 20), *[("albums", 20)] * 6]


def test_unusual_answers(spotify, caplog):
    spotify.albums = lambda ids: {"albums": [{"id": "AL1"}]}
    tracks = [load("spotify_tracks").to_track(full_item(1)["track"])]
    assert details.add_details(spotify, tracks, pause=0) == 1 and tracks[0]["genres"] == []
    assert "answer was unusual" in caplog.text


def test_login_problem_is_an_error(spotify):
    def ask(ids):
        raise load("errors").LoginError("no login")
    spotify.artists = ask
    with pytest.raises(load("errors").LoginError):
        details.add_details(spotify, [load("spotify_tracks").to_track(full_item(1)["track"])], pause=0)


@pytest.mark.parametrize("field, value", [("genres", "rock"), ("genres", [1]), ("album_tracks", "3"), ("added_at", 5), ("artist_ids", None)])
def test_unusable_values_in_a_file_are_left_out(tmp_path, field, value):
    path = tmp_path / "songs.json"
    path.write_text(json.dumps([track(1, album_type="single", **{field: value})]))
    song, = songs.load_songs(path)
    assert field not in song and song["album_type"] == "single"


def test_command(run, spotify, tmp_path):  # noqa: F811
    assert run("run", "jazz", "-o", str(tmp_path))[0] == 0
    result = load("pipeline").Pipeline(tmp_path).load("jazz")
    make_old(result)
    assert run("details", "jazz", "-o", str(tmp_path), "--details-pause", "0")[0] == 0
    assert NEW <= json.loads(result.enriched_file.read_text())[0]["spotify"].keys()
    make_old(result)
    spotify.items.clear()
    code, shown = run("details", "jazz", "-o", str(tmp_path))
    assert code == 1 and "2 songs still lack something" in shown
