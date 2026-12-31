"""Loads the songs of a JSON file. It can be edited by hand, or made by an earlier version."""
from spotyt.errors import DamagedFile, FileError
from spotyt.store import get_download_state, load_tracks

TEXT = (str, type(None))
NUMBER = (int, type(None))
STATE_TYPES = {
    "status": TEXT, "last_error": TEXT, "file_path": TEXT, "replacement_video_id": TEXT,
    "attempt_count": (int, type(None)), "failure_count": (int, type(None)), "delays_applied": (list, type(None)),
}

# Extras of the export. Unusable ones are left out, and can be added again
DETAILS = {"added_at": TEXT, "album_id": TEXT, "album_type": TEXT, "album_tracks": NUMBER, "disc_tracks": NUMBER, "disc_total": NUMBER,
           "album_artists": list, "artist_ids": list, "genres": list}

def load_songs(path):
    """Completes what is missing. Raises FileError, or DamagedFile if some songs are fine. It names the first unusable one"""
    songs = load_tracks(path)
    if not isinstance(songs, list):
        raise FileError(f"No list of songs in {path}")
    problems = {number: problem for number, song in enumerate(songs, 1) if (problem := _check_song(song))}
    if problems:
        number, problem = next(iter(problems.items()))
        kind = DamagedFile if len(problems) < len(songs) else FileError
        raise kind(f"Song {number} in {path} can't be used: {problem}. Correct or remove it")
    if any("spotify" in song for song in songs):
        songs = [song if "spotify" in song else _added_by_hand(song) for song in songs]
    return songs

def _added_by_hand(track):
    """A song without a search result, in a file of the search. The download searches it"""
    song = {"spotify": track, "youtube": None, "search_failed": True}
    get_download_state(song)
    return song

def is_normal_video(youtube):
    """
    If anyone could have uploaded it, so that there can be talking in it. Official songs only show their cover.
    Earlier versions didn't save how it was found, but the pictures of normal videos are from another address
    """
    pictures = ((youtube or {}).get("snippet") or {}).get("thumbnails") or {}
    from_video = any("ytimg.com" in str(picture.get("url")) for picture in pictures.values() if isinstance(picture, dict))
    return from_video or ((youtube or {}).get("match") or {}).get("found_by") == "video"

def normal_video(song):
    """The ID of the video that was downloaded, if it is a normal one or a lyrics video. None for official songs"""
    replacement = (song.get("download_state") or {}).get("replacement_video_id")
    return replacement or ((song["youtube"].get("id") or {}).get("videoId") if is_normal_video(song.get("youtube")) else None)

# These return what is wrong, or None

def _check_song(song):
    if not isinstance(song, dict) or not song.keys() & {"spotify", "name"}:
        return "it has no name"
    if "spotify" not in song:
        return _check_track(song)
    return _check_track(song["spotify"]) or _check_video(song.get("youtube")) or _check_state(song)

def _check_track(track):
    if not isinstance(track, dict):
        return "its Spotify data is missing"
    for field in ("name", "album", "release_date", "spotify_url", "id", "isrc", "cover_url"):
        if not isinstance(track.get(field), TEXT):
            return f'"{field}" is not a text'
    track["name"] = track.get("name") or ""
    if not isinstance(track.get("duration_ms"), (int, float)):
        track["duration_ms"] = None
    for field, kind in DETAILS.items():
        if field in track and not _is_usable(track[field], kind):
            del track[field]
    return _check_artists(track)

def _is_usable(value, kind):
    return isinstance(value, kind) and (kind is not list or all(isinstance(part, TEXT) for part in value))

def _check_artists(track):
    artists = track.get("artists") or []
    if not isinstance(artists, list) or not all(isinstance(artist, TEXT) for artist in artists):
        return '"artists" is not a list of names'
    track["artists"] = [artist for artist in artists if artist]
    return None

def _check_video(youtube):
    if youtube is None:
        return None
    video = youtube.get("id") if isinstance(youtube, dict) else youtube
    if not isinstance(video, dict) or not isinstance(video.get("videoId"), TEXT):
        return '"youtube" has no usable video ID'
    if not isinstance(youtube.get("snippet"), dict):
        youtube["snippet"] = {}
    return None

def _check_state(song):
    if song.get("download_state") is None:
        song.pop("download_state", None)
    state = get_download_state(song)
    if not isinstance(state, dict):
        return '"download_state" is not usable'
    wrong = [name for name, types in STATE_TYPES.items() if not isinstance(state.get(name), types)]
    return f'"download_state" has an unusable {wrong[0]}' if wrong else None
