"""Which of the videos found is the song."""
from spotyt.recognize import artist_share, is_similar, main_title, share, title_share, words
from spotyt.settings import Search
from spotyt.youtube.sounds import has_known_sounds, sound_share

# In the title or the channel's name, but not in the song's
OTHER_VERSIONS = frozenset("""
    8d acapella acoustic bass bootleg but clean concert cover covers doomer drumless drums edit fitness guitar hz instrumental
    instrumentals isolated karaoke lesson live mashup mix nightcore orchestral parody piano pitched reaction remix remixed
    reverb rework ringtone session sessions slowed sped tribute tutorial vocals workout yedit zumba
""".split())
# In the song's name, but not in the title. Others, such as "Edit", are often left out
NAMED_VERSIONS = frozenset("acoustic instrumental live nightcore orchestral piano remix rework slowed sped".split())
COVER_NOTES = ("originally performed by", "originally by", "made famous by", "made popular by", "in the style of", "as performed by")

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

def _singers(video):
    return " ".join(artist.get("name") or "" for artist in video.get("artists") or [])

def _artist_share(track, text):
    artists = track.get("artists") or []
    return max([artist_share(artists, text), *(sound_share(artist, text) for artist in artists)])

def _same_artist(track, video):
    """None if it can't be compared"""
    singers = _singers(video)
    found = _artist_share(track, f"{singers} {video.get('title') or ''}")
    return is_similar(found, " ".join(track.get("artists") or []), singers)

def _score(track, video, length_difference):
    """0 if it is another song"""
    title, name = video.get("title") or "", track.get("name") or ""
    if not words(name) and name.strip() not in title:  # a title such as "@!#?@!"
        return 0
    same_title = max(title_share(name, title), sound_share(main_title(name), title))
    same_artist = _artist_share(track, f"{_singers(video)} {title}")
    same_length = _same_length(track, video, length_difference)
    if not _is_song(is_similar(same_title, name, title), _same_artist(track, video), same_length):
        return 0
    return 1 + 2 * same_title + 2 * same_artist + bool(same_length) - 0.5 * _is_other_version(track, video)

def is_too_different(track, video, most=Search.max_length_difference):
    """If the lengths differ by more than most, in seconds. None allows any length"""
    return most is not None and _same_length(track, video, most) is False

def other_explicit(track, video, explicit=Search.explicit):
    """Is it the clean version instead of the explicit one, or the other way round? Normal videos don't say. explicit: see options.py"""
    found = video.get("isExplicit")
    if found is None or explicit == "any":
        return False
    return not found if explicit == "prefer" else found != bool(track.get("explicit"))

def best_video(track, videos, length_difference=Search.length_difference, explicit=Search.explicit):
    """
    The best one, or None if they are all something else. YouTube's order decides between equals.
    length_difference: seconds a video can be longer or shorter and still count as the same length
    explicit: decides between videos that fit equally well
    """
    scores = [_score(track, video, length_difference) for video in videos]
    scores = [score and score - 0.25 * other_explicit(track, video, explicit) for score, video in zip(scores, videos)]
    best = max(scores, default=0)
    return videos[scores.index(best)] if best > 0 else None

def _written_together(wanted, found):
    """Finds Womans Head in Woman's Head, but not Sara in Sarah Jane"""
    together = "".join(wanted)
    return any("".join(found[start:end]) == together
               for start in range(len(found)) for end in range(start + 1, len(found) + 1))

def _same_title(track, video, own_channel):
    """
    Every word has to be there, or sound the same in another alphabet. If that can't be compared either, such as Japanese,
    the artist's channel and the length decide
    """
    title, main = video.get("title") or "", main_title(track.get("name"))
    wanted, found = words(main), words(title)
    if not wanted:
        return False
    if set(wanted) <= set(found) or _written_together(wanted, found) or sound_share(main, title) >= 0.75:
        return True
    return own_channel and _is_unreadable(track, title) and _same_length(track, video, 2)

def _is_unreadable(track, title):
    """In an alphabet whose sounds aren't known"""
    name = track.get("name") or ""
    return not (has_known_sounds(name) and has_known_sounds(title)) and is_similar(share(name, title), name, title) is None

def _version_words(text):
    return {"remix" if word == "rmx" else word for word in words(text)}

def _is_other_version(track, video):
    """A missing "Live" or "Remix" in the title doesn't matter if the length is the same"""
    name, title = _version_words(track.get("name")), _version_words(video.get("title"))
    known = name.union(words(track.get("album")), words(" ".join(track.get("artists") or [])))
    if track.get("explicit") is False:
        known = known | {"clean"}
    found = title.union(words(_singers(video)))
    missing = NAMED_VERSIONS & name - found and not _same_length(track, video, 2)
    return bool(OTHER_VERSIONS & found - known or missing or _is_cover(track, video))

def _is_cover(track, video):
    name, found = (" ".join(words(text)) for text in (track.get("name"), f"{video.get('title') or ''} {_singers(video)}"))
    return any(note in found and note not in name for note in COVER_NOTES)

def doubts(track, video, length_difference=Search.length_difference):
    """What speaks against a video of best_video(), such as ["length", "artist"]"""
    against = {
        "length": _same_length(track, video, length_difference) is False,
        "title": not _same_title(track, video, False),
        "artist": _same_artist(track, video) is False,
        "version": _is_other_version(track, video),
    }
    return [name for name, applies in against.items() if applies]

def certain_video(track, videos, length_difference=Search.length_difference, explicit=Search.explicit):
    """
    Like best_video(), but for videos anyone can upload: title, artist and length all have to fit, and it can't be a cover,
    karaoke, live or changed version. The artist's own channel comes first. None if no video is that certain
    """
    certain = []
    for video in videos:
        singers = _singers(video)
        own_channel = _artist_share(track, singers) >= 0.75
        if (_same_length(track, video, length_difference) and not _is_other_version(track, video)
                and _artist_share(track, f"{singers} {video.get('title') or ''}") >= 0.75
                and _same_title(track, video, own_channel)):
            certain.append((not own_channel, other_explicit(track, video, explicit), len(certain), video))
    return min(certain, key=lambda found: found[:3])[3] if certain else None

def is_recording(track, video, length_difference=Search.length_difference):
    """
    Is this first result of a search for the ISRC the song? If YouTube doesn't know the ISRC, it returns any song.
    The name of the version doesn't matter here, because the ISRC belongs to one version
    """
    fits = _same_title(track, video, False) or _artist_share(track, _singers(video)) >= 0.75
    return bool(fits and _same_length(track, video, length_difference))
