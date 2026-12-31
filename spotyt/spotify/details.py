"""More about each song: album, date liked, genres and totals. Everything here is an extra, so problems are only warnings."""
import time
from collections import Counter
from itertools import islice

from spotyt.errors import LoginError, SpotifyError
from spotyt.log import get_logger
from spotyt.settings import Export
from spotyt.spotify.api import read_items, send
from spotyt.spotify.tracks import to_track

logger = get_logger("spotify_details")

ALBUM = ("album_id", "album_artists", "album_type", "album_tracks", "artist_ids")  # Spotify sends these with each song
GENRES = ("genres",)
DISCS = ("disc_tracks", "disc_total")
ALBUM_PAGE = 50  # how many of its songs Spotify sends with an album

def _missing(tracks, fields):
    """The songs that lack one of them. Without an ID, Spotify can't be asked"""
    return [track for track in tracks if track.get("id") and any(field not in track for field in fields)]

def _batches(values, size):
    """Each value once"""
    values = iter(dict.fromkeys(value for value in values if value))
    while batch := list(islice(values, size)):
        yield batch

def _read(request, ids, size, name, pause):
    """
    Yields what Spotify knows about each ID, as (ID, data). data is None if it doesn't have it anymore.
    name: of the list in the answer. If a request fails, that is a warning, and the rest is left out
    """
    for batch in _batches(ids, size):
        try:
            found = send(lambda: request(batch)[name])
        except SpotifyError as e:
            logger.warning(f"Spotify doesn't tell more about the {name}: {e}")
            return
        time.sleep(pause)
        yield from zip(batch, found)

def _copy(source, track, fields):
    """Only what is missing"""
    for field in fields:
        if field in source and field not in track:
            track[field] = source[field]

def copy_details(sources, tracks):
    """Between lists of the same songs. What a song already has stays as it is"""
    known = {}
    for source in sources:
        if source.get("id"):
            known.setdefault(source["id"], source)
    for track in tracks:
        _copy(known.get(track.get("id"), {}), track, (*ALBUM, "added_at", *GENRES, *DISCS))

def _add_album(sp, tracks, pause):
    songs = _missing(tracks, ALBUM)
    found = {key: to_track(data) for key, data in _read(sp.tracks, (song["id"] for song in songs), 50, "tracks", pause) if data}
    for song in songs:
        _copy(found.get(song["id"], {}), song, ALBUM)

def _add_genres(sp, tracks, pause):
    """Spotify only has genres for artists. A song gets those of its first artist who has some, or an empty list"""
    songs = [song for song in _missing(tracks, GENRES) if "artist_ids" in song]
    ids = (artist for song in songs for artist in song["artist_ids"])
    answers = _read(sp.artists, ids, 50, "artists", pause)
    found = {key: data.get("genres") or [] if data else [] for key, data in answers}
    for song in songs:
        _choose_genres(song, found)

def _choose_genres(song, found):
    """found: {artist ID: genres}. Leaves the song as it is if Spotify wasn't asked about all of its artists"""
    genres = [found.get(artist) for artist in song["artist_ids"] if artist]
    if None not in genres:
        song["genres"] = next(filter(None, genres), [])

def _discs(sp, album):
    """{disc: how many songs it has}"""
    songs = album["tracks"]
    items = songs["items"]
    if songs.get("next"):
        items = read_items(sp.album_tracks, album["id"], limit=ALBUM_PAGE, what="songs of an album", convert=dict)
    return Counter(song.get("disc_number") or 1 for song in items)

def _add_discs(sp, tracks, pause):
    songs = [song for song in _missing(tracks, DISCS) if song.get("album_id")]
    for song in songs:
        if song.get("album_tracks") == 1:
            song.update(disc_tracks=1, disc_total=1)
    songs = _missing(songs, DISCS)
    by_album = {}
    for song in songs:
        by_album.setdefault(song["album_id"], []).append(song)
    for key, album in _read(sp.albums, by_album, 20, "albums", pause):
        discs = _discs(sp, album) if album else {}
        for song in by_album[key]:
            song.update(disc_tracks=discs.get(song.get("disc_number") or 1), disc_total=max(discs, default=None))

def lacking_details(tracks):
    """How many songs lack something that Spotify could be asked for"""
    return len(_missing(tracks, (*ALBUM, *GENRES, *DISCS)))

def add_details(sp, tracks, listed=None, pause=Export.pause):
    """
    Adds what is missing to the songs, and changes nothing they already have.
    listed: returns the same songs as they are in the user's list now, for the date they were added
    pause: seconds between two requests
    Returns how many songs still lack something. Raises LoginError
    """
    steps = [("albums", _add_album), ("genres", _add_genres), ("totals", _add_discs)]
    if listed and any("added_at" not in track for track in tracks):
        steps.insert(0, ("dates", lambda sp, tracks, pause: copy_details(listed(), tracks)))
    for name, step in steps:
        logger.debug(f"Asking Spotify for {name}")
        try:
            step(sp, tracks, pause)
        except LoginError:
            raise
        except SpotifyError as e:
            logger.warning(f"Not every song gets its {name}: {e}")
        except (AttributeError, KeyError, TypeError) as e:
            logger.warning(f"Not every song gets its {name}, Spotify's answer was unusual: {type(e).__name__}: {e}")
    return lacking_details(tracks)
