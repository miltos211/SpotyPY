"""Builders for the data the pipeline passes around."""
import copy

# One silent MPEG-1 Layer III frame: 128 kbit/s, 44.1 kHz, 417 bytes, about 26 ms
MP3_FRAME = b"\xff\xfb\x90\x00" + b"\x00" * 413
JPEG = b"\xff\xd8\xff\xe0" + b"j" * 500
PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 500


def jpeg(width):
    """The start of a square JPEG: another part, then the one with the size"""
    size = width.to_bytes(2, "big")
    return b"\xff\xd8\xff\xe0\x00\x10" + b"j" * 14 + b"\xff\xc0\x00\x11\x08" + size + size + b"j" * 200


def cover_url(size):
    code = {"original": "000082c1", 640: "0000b273", 300: "00001e02"}[size]
    return f"https://i.scdn.co/image/ab67616d{code}{'c0' * 12}"


FRESH_STATE = {
    "status": "pending", "attempt_count": 0, "failure_count": 0, "last_error": None,
    "last_attempt": None, "delays_applied": [], "file_path": None, "file_size": None,
    "completed_at": None,
}


def make_mp3(path, frames=40):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(MP3_FRAME * frames)
    return path


def track(n=1, **changes):
    """A track as written by the Spotify export step"""
    result = {
        "name": f"Song {n}", "artists": [f"Artist {n}"], "album": f"Album {n}",
        "release_date": "2001-02-03", "explicit": False, "track_number": n, "disc_number": 1,
        "duration_ms": 200_000, "spotify_url": f"https://open.spotify.com/track/{n:022d}",
        "id": f"{n:022d}", "isrc": f"USABC{n:07d}", "cover_url": None,
    }
    result.update(changes)
    return result


def entry(n=1, video_id="auto", state=None, **changes):
    """A track as written by the search step"""
    video_id = f"video{n:06d}" if video_id == "auto" else video_id
    youtube = None
    if video_id:
        youtube = {
            "id": {"kind": "youtube#video", "videoId": video_id},
            "snippet": {"title": f"Song {n}", "thumbnails": {"high": {"url": f"https://img/{n}.jpg"}}},
        }
    return {
        "spotify": track(n, **changes), "youtube": youtube,
        "download_state": {**copy.deepcopy(FRESH_STATE), **(state or {})},
    }


def spotify_item(n=1, **changes):
    """A playlist item as returned by the Spotify API"""
    flat = track(n)
    raw = {
        "name": flat["name"], "artists": [{"name": a} for a in flat["artists"]],
        "album": {"name": flat["album"], "release_date": flat["release_date"]},
        "explicit": flat["explicit"], "track_number": n, "disc_number": 1,
        "duration_ms": flat["duration_ms"], "external_urls": {"spotify": flat["spotify_url"]},
        "id": flat["id"], "external_ids": {"isrc": flat["isrc"]},
    }
    raw.update(changes)
    return {"track": raw}
