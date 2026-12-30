"""Which of the videos found is the song."""
from spotyt.recognize import artist_share, is_similar, title_share
from spotyt.settings import Search

def _same_length(track, video, difference):
    """None if one of them is unknown"""
    length, expected = video.get("duration_seconds"), track.get("duration_ms")
    return abs(length - expected / 1000) <= difference if length and expected else None

def _is_song(title, artist, length):
    """
    Each is True, False, or None if it can't be compared. The title has to fit. Another artist can be the same one with
    another name, and another alphabet can be the same title, but only if the length fits as well
    """
    if title is None:
        return length is True or bool(artist and length is None)
    return title and (artist is not False or length is True)

def _score(track, video, length_difference):
    """0 if it is another song"""
    title, name = video.get("title") or "", track.get("name") or ""
    singers = " ".join(artist.get("name") or "" for artist in video.get("artists") or [])
    same_title = title_share(name, title)
    same_artist = artist_share(track.get("artists"), f"{singers} {title}")
    same_length = _same_length(track, video, length_difference)
    artist = is_similar(same_artist, " ".join(track.get("artists") or []), singers)
    if not _is_song(is_similar(same_title, name, title), artist, same_length):
        return 0
    return 1 + 2 * same_title + 2 * same_artist + bool(same_length)

def best_video(track, videos, length_difference=Search.length_difference):
    """
    The best one, or None if they are all something else. YouTube's order decides between equals.
    length_difference: seconds a video can be longer or shorter and still count as the same length
    """
    best = max(videos, key=lambda video: _score(track, video, length_difference), default=None)
    return best if best is not None and _score(track, best, length_difference) > 0 else None
