"""Which of the videos found is the song."""
import re
import unicodedata

MAX_LENGTH_DIFFERENCE = 5  # seconds

def _words(text):
    """Without case, accents and punctuation"""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c))
    return set(re.findall(r"\w+", plain.casefold()))

def _share(wanted, found):
    """How many of the wanted words were found, 0 to 1"""
    return len(wanted & found) / len(wanted) if wanted else 0

def _main_title(title):
    """Without "(feat. X)", "[Live]" or "- 2011 Remaster" """
    return re.sub(r"\s*[(\[].*?[)\]]|\s+-\s.*$", "", title or "") or title or ""

def _score(track, video):
    """0 if nothing at all points to this song. The title and the artist can be written in another alphabet"""
    title = _words(video.get("title"))
    artists = [artist.get("name") for artist in video.get("artists") or []]
    singer = _words(" ".join(filter(None, artists))) | title
    same_title = max(_share(_words(_main_title(track.get("name"))), title), _share(_words(track.get("name")), title))
    same_artist = max((_share(_words(artist), singer) for artist in track.get("artists") or []), default=0)

    length, expected = video.get("duration_seconds"), track.get("duration_ms")
    same_length = bool(length and expected and abs(length - expected / 1000) <= MAX_LENGTH_DIFFERENCE)
    if same_title < 0.5 and same_artist < 0.5 and not same_length:
        return 0
    return 2 * same_title + 2 * same_artist + same_length

def best_video(track, videos):
    """The best one, or None if they are all something else. YouTube's order decides between equals"""
    best = max(videos, key=lambda video: _score(track, video), default=None)
    return best if best is not None and _score(track, best) > 0 else None
