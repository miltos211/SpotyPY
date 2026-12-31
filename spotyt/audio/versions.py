"""What the title of a song says about its version, and when the song first came out."""
import re

from spotyt.recognize import recording_id, words

# At the end of a title: "(...)", "[...]" or "- ..."
ENDING = re.compile(r"\s*(?:\(([^()]+)\)|\[([^\[\]]+)\]|\s-\s+((?:(?!\s-\s).)+))$")

# Says nothing about the music itself. "Radiohead Remix", "Live" or "New Voyager Radio Edit" do, so they stay in the title
PLAIN = re.compile(r"""
    ((\d{4}|digital|digitally|stereo|mono)\s+)* remaster(ed)? (\s+version)? (\s+\d{4})?
    | (original\s+)? (radio|single|album|full\s+length)\s+ (edit|version|mix)
    | original (\s+(version|mix))? | edit | (mono|stereo)(\s+(version|mix))? | bonus(\s+track)? | deluxe(\s+(edition|version))?
""", re.VERBOSE | re.IGNORECASE)

LABELS = {
    "Remix": re.compile(r"\b(remix|rmx|rework)\b", re.IGNORECASE),
    # Not in "Dying to Live" or "Live Forever"
    "Live": re.compile(r"\blive\s+(at|in|from|on|mtv|acoustic|version|sessions?|show)\b|^live\s*($|[;,/])|\bacoustic\W+live$", re.IGNORECASE),
    "Acoustic": re.compile(r"\bacoustic\b", re.IGNORECASE),
    "Instrumental": re.compile(r"\binstrumental\b", re.IGNORECASE),
    "Demo": re.compile(r"\bdemo\b", re.IGNORECASE),
}

SAME_LENGTH = 3000  # milliseconds between two releases of a recording

def _endings(title):
    """Yields (what comes before, the text of the ending), from the last one to the first"""
    while (found := ENDING.search(title)) and title[:found.start()].strip():
        title = title[:found.start()].strip()
        yield title, next(filter(None, found.groups())).strip()

def split_title(title):
    """("Song", "Radio Edit; 2011 Remaster") for "Song (Radio Edit) - 2011 Remaster". The second part can be empty"""
    extras = []
    for before, ending in _endings(title):
        if not all(PLAIN.fullmatch(part.strip()) for part in re.split(r"[;/,]", ending)):
            break
        title = before
        extras.insert(0, ending)
    return title, "; ".join(extras)

def version_labels(title):
    """Such as ["Acoustic", "Live"]"""
    endings = [ending for _, ending in _endings(title)]
    return [label for label, pattern in LABELS.items() if any(pattern.search(ending) for ending in endings)]

def _same_song_key(track):
    """None if too little is known. Clean and explicit versions are different songs"""
    title, artist = words(split_title(track.get("name") or "")[0]), words((track.get("artists") or [""])[0])
    return (title, artist, bool(track.get("explicit"))) if title and artist and track.get("duration_ms") else None

def _add_to_group(similar, position, length):
    """similar: [(length of the first song, positions)]"""
    for first, group in similar:
        if abs(first - length) <= SAME_LENGTH:
            group.append(position)
            return
    similar.append((length, [position]))

def same_songs(songs):
    """
    Lists of positions: songs with the same title, artist and length, such as an original and its remaster.
    Live versions and remixes have another title
    """
    groups = {}
    for position, track in enumerate(song.get("spotify") or {} for song in songs):
        key = _same_song_key(track)
        if key:
            _add_to_group(groups.setdefault(key, []), position, track["duration_ms"])
    return [group for similar in groups.values() for _, group in similar if len(group) > 1]

def release_year(track):
    """As a text, or None if it isn't known"""
    year = str(track.get("release_date") or "").strip().split("-")[0]
    return year if re.fullmatch(r"(19|20)\d\d", year) else None

def _releases(songs):
    """Lists of songs with the same title and artist"""
    groups = {}
    for track in (song["spotify"] for song in songs):
        if release_year(track) and track.get("duration_ms") and track.get("artists"):
            key = words(split_title(track.get("name") or "")[0]), words(track["artists"][0])
            groups.setdefault(key, []).append(track)
    return groups.values()

def earliest_years(songs):
    """
    The same recording is often on several albums, with a different year on each. If more than one of them is in the
    playlist: {recording_id(): the earliest year}
    """
    years = {}
    for group in _releases(songs):
        for track in group if len(group) > 1 else []:
            same = [release_year(other) for other in group if abs(other["duration_ms"] - track["duration_ms"]) <= SAME_LENGTH]
            years[recording_id(track)] = min([*same, years.get(recording_id(track), "9999")])
    return years
