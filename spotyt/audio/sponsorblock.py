"""Asks SponsorBlock which parts of a video have no music, such as talking at the start. Its users mark them: https://sponsor.ajay.app"""
import hashlib
import json
from typing import NamedTuple

from spotyt.audio.loudness import SoundError
from spotyt.log import get_logger

logger = get_logger("sponsorblock")

ADDRESS = "https://sponsor.ajay.app/api/skipSegments/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; music-tagger)"}
KIND = "music_offtopic"
TIMEOUT = 15  # seconds
TRIES = 2
AT_THE_EDGE = 1  # seconds. A part that starts this close to the start begins there, and the same for the end
SAME_VIDEO = 2  # seconds. If the length differs by more, the parts are from another version of the video
TOO_SHORT = 5  # seconds. If a song gets shorter than on Spotify by more than this, something with music was marked

class NoAnswer(SoundError):
    """It isn't known if there are such parts"""

class Part(NamedTuple):
    """In seconds. length: of the whole video when this was marked, 0 if it isn't known"""
    start: float
    end: float
    length: float = 0

def find_parts(video_id):
    """Returns a list of Parts. SponsorBlock only gets the start of a code made from the ID, so it doesn't learn which video it is. Raises NoAnswer"""
    problem = None
    for _ in range(TRIES):
        try:
            return _ask(video_id)
        except Exception as e:
            problem = e
            logger.debug(f"No answer from SponsorBlock: {type(e).__name__}: {e}")
    raise NoAnswer("SponsorBlock doesn't answer") from problem

def _ask(video_id):
    import requests  # loaded late, see Pipeline
    code = hashlib.sha256(video_id.encode()).hexdigest()[:4]
    query = {"service": "YouTube", "categories": json.dumps([KIND]), "actionTypes": json.dumps(["skip"])}
    with requests.Session() as session:
        response = session.get(ADDRESS + code, params=query, headers=HEADERS, timeout=TIMEOUT)
    if response.status_code == 404:
        return []
    response.raise_for_status()
    marked = [part for video in response.json() if video["videoID"] == video_id for part in video["segments"]]
    return [Part(*map(float, part["segment"]), float(part.get("videoDuration") or 0)) for part in marked
            if part["category"] == KIND and part.get("votes", 0) >= 0]

def _merged(parts, length):
    """[(start, end)], in order and without overlaps"""
    result = []
    for start, end, _ in sorted(parts):
        start, end = 0 if start <= AT_THE_EDGE else start, length if length - end <= AT_THE_EDGE else end
        if result and start <= result[-1][1]:
            start, before = result.pop()
            end = max(end, before)
        result.append((round(start, 3), round(end, 3)))
    return result

def usable_parts(parts, length, expected=None):
    """
    What can be cut from a file with this length: ((start, end), ...). Empty if nothing should be.
    expected: how long the song is on Spotify, None or 0 if that isn't known
    """
    result = _merged([part for part in parts if part.end > part.start and (not part.length or abs(part.length - length) <= SAME_VIDEO)], length)
    left = length - seconds_of(result)
    if left < max(1, (expected or 0) - TOO_SHORT):
        logger.debug(f"Not cut, only {left:.0f} of {length:.0f} seconds would be left: {result}")
        return ()
    return tuple(result)

def seconds_of(parts):
    return sum(end - start for start, end in parts)
