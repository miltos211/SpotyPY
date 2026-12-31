"""Is this the same song? Compares recordings, titles and artists."""
import difflib
import hashlib
import re
import unicodedata
from functools import lru_cache

def own_id(spotify):
    """
    Identifies songs without a Spotify URL, such as the user's own files on Spotify. None for a song without a name
    """
    if not spotify.get('name'):
        return None
    parts = [spotify['name'], *(spotify.get('artists') or []), spotify.get('album'), spotify.get('duration_ms')]
    return hashlib.sha256(repr(parts).encode('utf-8', 'replace')).hexdigest()[:32]

def recording_id(spotify):
    """Equal for entries of the same recording. None if nothing is known about the song"""
    return spotify.get('isrc') or spotify.get('id') or own_id(spotify)

def file_key(name):
    """Equal for names that are the same file on macOS or Windows (case, and how accents are stored)"""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).casefold())

@lru_cache(maxsize=1000)  # a title is compared with several videos
def words(text):
    """Without case, accents and punctuation"""
    if (text or "").isascii():
        return tuple(re.findall(r"\w+", (text or "").lower()))
    plain = "".join(c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c))
    return tuple(re.findall(r"\w+", plain.casefold()))

def share(wanted, found):
    """How many of the wanted words were found, 0 to 1. Also finds DRAM in D.R.A.M., and Hurricane in Hurrikan"""
    wanted, found = words(wanted), words(found)
    if not wanted:
        return 0
    together = "".join(wanted)
    if len(together) > 3 and together in "".join(found):
        return 1
    same = [word for word in set(wanted) if word in found
            or len(word) > 4 and difflib.get_close_matches(word, found, n=1, cutoff=0.82)]
    return len(same) / len(set(wanted))

def main_title(title):
    """Without "(feat. X)", "[Live]" or "- 2011 Remaster" """
    return re.sub(r"\s*[(\[].*?[)\]]|\s+-\s.*$", "", title or "") or title or ""

def title_share(title, found):
    return max(share(main_title(title), found), share(title, found))

def artist_share(artists, found):
    return max((share(artist, found) for artist in artists or []), default=0)

def _alphabets(text):
    return {"LATIN" if c.isascii() else unicodedata.name(c, "?").split()[0] for c in set("".join(words(text))) if c.isalpha()}

def is_similar(score, wanted, found):
    """True or False, or None if they can't be compared: one is missing, or they are in different alphabets"""
    if score >= 0.5:
        return True
    return False if _alphabets(wanted) & _alphabets(found) else None
