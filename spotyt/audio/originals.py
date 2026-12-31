"""The same song on several albums: which one is the original, and which MP3 is used."""
import os
import re

from spotyt.audio.filenames import assign_filenames
from spotyt.audio.files import COMPLETE, NO_COVER, check_entry_file
from spotyt.audio.tags import VARIOUS_ARTISTS
from spotyt.audio.versions import release_year, same_songs
from spotyt.recognize import words

# What a song has from its album. The rest, such as its title and ISRC, says which recording it is
ALBUM_FIELDS = ("album", "album_id", "album_artists", "album_type", "album_tracks", "disc_tracks", "disc_total", "disc_number", "track_number",
                "release_date", "cover_url")

BEST_OF = re.compile(r"\b(best of|(very|the) best|greatest|hits|essentials?|anthology|the singles|the collection|the complete|soundtrack)\b", re.IGNORECASE)
EDITION = re.compile(r"\b(deluxe|expanded|anniversary|edition|remaster(ed)?|reissue|bonus|clean)\b", re.IGNORECASE)
KINDS = {"single": 1, "compilation": 2}  # albums come first

def _kind(track):
    if BEST_OF.search(track.get("album") or "") or VARIOUS_ARTISTS in (track.get("album_artists") or []):
        return KINDS["compilation"]
    return KINDS.get(track.get("album_type"), 0)

def _main_album(track):
    """Equal for an album and its deluxe edition"""
    return words(re.sub(r"\s*[(\[].*|\s+-\s.*", "", track.get("album") or ""))

def original_of(songs, group):
    """
    The position of the one from the original album: albums before singles before collections and soundtracks, then the earliest year, then
    the plain edition. An anniversary edition often has the year of the album or its own, so all editions count as the earliest of them
    """
    tracks = {position: songs[position]["spotify"] for position in group}
    years = {}
    for track in tracks.values():
        album = _main_album(track)
        years[album] = min(years.get(album, "9999"), release_year(track) or "9999")

    def rank(position):
        track = tracks[position]
        return _kind(track), years[_main_album(track)], bool(EDITION.search(track.get("album") or "")), str(track.get("release_date") or "9999")
    return min(tracks, key=rank)

def _with_album(song, other):
    """The song with the album of the other. Both stay as they are"""
    track, source = song["spotify"], other["spotify"]
    kept = {field: value for field, value in track.items() if field not in ALBUM_FIELDS}
    album = {field: source[field] for field in ALBUM_FIELDS if field in source}
    return {**song, "spotify": {**kept, **album, "cover_from": source.get("spotify_url")}}

def _choices(songs, filenames, folder, is_usable):
    """
    Yields (positions of a song, those that are downloaded, the original, the one whose MP3 is used). The last is the original if
    it can be, but an MP3 that is there comes first. None if there is no MP3 and none can be downloaded
    """
    for group in same_songs(songs):
        original = original_of(songs, group)
        there = [position for position in group
                 if check_entry_file(os.path.join(folder or "", f"{filenames[position]}.mp3"), songs[position]) in (COMPLETE, NO_COVER)]
        possible = there or [position for position in group if is_usable(songs[position])]
        yield group, there, original, original if original in possible else next(iter(possible), None)

def find_duplicates(songs, filenames, folder, is_usable):
    """
    {position: the name of the file that is used instead}, for songs that are there from another album. Never one that is downloaded.
    is_usable(song): if it can be downloaded
    """
    return {position: filenames[used] for group, there, _, used in _choices(songs, filenames, folder, is_usable) if used is not None
            for position in group if position not in there and filenames[position] != filenames[used]}

def with_original_albums(songs, filenames, folder, use=True, is_usable=lambda song: True):
    """
    The songs as they are tagged: if the MP3 of a song from several albums isn't the original's, it gets the original's album.
    If there are several MP3s, only one of them does, and none if the original has its own. use: False for their own albums.
    Songs that are on several albums also get "albums": the song with each of them, as earlier versions may have tagged it
    """
    result = list(songs)
    for group, _, original, used in _choices(songs, filenames, folder, is_usable):
        for position in group:
            song = songs[position]
            if not song["spotify"].get("spotify_url"):  # the user's own file, which is recognized by its album
                continue
            shares = use and used is not None and filenames[position] == filenames[used]
            albums = [_with_album(song, songs[other]) for other in group]
            result[position] = {**(albums[group.index(original)] if shares else song), "albums": albums}
    return result

def with_album_of(song, album):
    """The song as it was tagged. album: the one in its MP3"""
    return next((other for other in song.get("albums", []) if other["spotify"].get("album") == album), song)

def names_by_album(songs, folder, patterns, use=True, is_usable=lambda song: True):
    """Like assign_filenames(), but if the names have the album, it is the one that is written into the tags. The others: see with_original_albums()"""
    names = assign_filenames(songs, folder, patterns)
    if "{album" not in patterns[0]:
        return names
    return assign_filenames(with_original_albums(songs, names, folder, use, is_usable), folder, patterns)
