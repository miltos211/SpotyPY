"""Finds the cover of a song online: the biggest one first, then smaller ones, then the next source."""
import re
import threading
import time
from dataclasses import asdict, dataclass
from operator import attrgetter

from spotyt.audio.files import detect_image_format
from spotyt.audio.images import ImageRules, image_width
from spotyt.log import get_logger

logger = get_logger("covers")

ORIGINAL = "original"  # as the label uploaded it: often 1000 to 2000 pixels, and up to a few MB
SIZES = (ORIGINAL, 640, 300)
SOURCES = ("spotify", "youtube")

# How Spotify's links name the sizes. The original is not documented, so others have to follow it
SPOTIFY_SIZES = {ORIGINAL: "000082c1", 640: "0000b273", 300: "00001e02", 64: "00004851"}
VIDEO_IMAGES = ("maxresdefault", "sddefault", "hqdefault")  # 1280, 640 and 480 wide. Only the last one always exists

MAX_IMAGE_BYTES = 10_000_000
KEPT_COVERS = 50
TRY_AGAIN = {408, 429}  # the other 4xx answers stay the same
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Accept": "image/*,*/*;q=0.8"}

_connections = threading.local()

class NoCover(Exception):
    """The link has no usable image"""

@dataclass(frozen=True)
class Cover:
    data: bytes
    mime_type: str

    @property
    def width(self):
        """In pixels. 0 if it is unknown"""
        return image_width(self.data)

def make_cover(data):
    return Cover(data, detect_image_format(data))

def _check_sizes(sizes):
    if not sizes or not all(size == ORIGINAL or isinstance(size, int) and size > 0 for size in sizes):
        raise ValueError('sizes must be "original" or widths in pixels')

class CoverFinder:
    """
    Remembers the latest covers, so an album is only downloaded once. Can be used by several threads.

    sizes: "original" or widths in pixels, tried in this order. Spotify has "original", 640, 300 and 64
    youtube_sizes: the same for songs on YouTube. Without it: sizes, but not the original
    sources: tried in this order. "spotify" has the album cover, "youtube" the picture of the video that was found
    retries: how often a link is tried if the connection fails
    timeout: seconds to wait for an answer
    jpg, max_width, max_kb, quality: how covers are converted, see ImageRules
    """
    def __init__(self, sizes=SIZES, sources=SOURCES, retries=3, timeout=15, youtube_sizes=None,
                 jpg=ImageRules.jpg, max_width=ImageRules.max_width, max_kb=ImageRules.max_kb, quality=ImageRules.quality):
        if youtube_sizes is None:
            youtube_sizes = [size for size in sizes if size != ORIGINAL] or [640]
        _check_sizes(sizes)
        _check_sizes(youtube_sizes)
        if not sources or not set(sources) <= LINKS.keys():
            raise ValueError(f"sources must be some of: {', '.join(LINKS)}")
        if retries < 1:
            raise ValueError("retries must be 1 or more")
        self.sizes, self.sources, self.retries, self.timeout = tuple(sizes), tuple(sources), retries, timeout
        self.youtube_sizes = tuple(youtube_sizes)
        self.rules = ImageRules(jpg, max_width, max_kb, quality)
        self._known = {}  # link -> Cover, or None if there is none
        self._lock = threading.Lock()

    jpg, max_width, max_kb, quality = (property(attrgetter(f"rules.{name}")) for name in ("jpg", "max_width", "max_kb", "quality"))

    def changed(self, **options):
        """A new one with other options"""
        return CoverFinder(**{"sizes": self.sizes, "sources": self.sources, "retries": self.retries, "timeout": self.timeout,
                              "youtube_sizes": self.youtube_sizes, **asdict(self.rules), **options})

    @property
    def enough(self):
        """The width from which a cover can't get better. Only originals are wider than Spotify's 640"""
        return min(max(641 if size == ORIGINAL else size for size in self.sizes), self.max_width or 641)

    def find(self, song):
        """song: one of the enriched JSON. Returns a Cover, or None"""
        for source in self.sources:
            for link in LINKS[source](self, song):
                cover = self._get(link)
                if cover:
                    logger.debug(f"Cover from {source}: {cover.width} pixels, {len(cover.data)} bytes")
                    return cover
        return None

    def _get(self, link):
        with self._lock:
            if link in self._known:
                return self._known[link]
        try:
            cover = download_image(link, self.retries, self.timeout)
            cover = make_cover(self.rules.apply(cover.data))
        except NoCover as e:
            logger.debug(str(e))
            cover = None
        except Exception as e:
            logger.debug(f"No cover from {link}: {e}")
            return None  # maybe next time
        with self._lock:
            self._known[link] = cover
            if len(self._known) > KEPT_COVERS:
                del self._known[next(iter(self._known))]
        return cover

# The links of each source, best first

def _spotify_links(finder, song):
    spotify = song.get("spotify") or {}
    saved = spotify_sizes(spotify.get("cover_url"), finder.sizes)
    yield from saved
    song_link = spotify.get("cover_from") or spotify.get("spotify_url")  # cover_from: see audio/originals.py
    if song_link:  # songs exported by an earlier version, or the cover was changed
        yield from (link for link in spotify_sizes(ask_spotify(song_link, finder.timeout), finder.sizes) if link not in saved)

def _youtube_links(finder, song):
    thumbnails = ((song.get("youtube") or {}).get("snippet") or {}).get("thumbnails") or {}
    links = [(thumbnails.get(quality) or {}).get("url") for quality in ("high", "medium", "default")]
    return dict.fromkeys(bigger for link in links if link for bigger in youtube_sizes(link, finder.youtube_sizes))

SPOTIFY = "spotify"
LINKS = {SPOTIFY: _spotify_links, "youtube": _youtube_links}

def spotify_sizes(link, sizes=SIZES):
    """The same cover in these sizes"""
    if not link:
        return []
    parts = re.fullmatch(r"(.+/image/ab67616d)[0-9a-f]{8}([0-9a-f]+)", link)
    return [parts[1] + SPOTIFY_SIZES[size] + parts[2] for size in sizes if size in SPOTIFY_SIZES] if parts else [link]

def youtube_sizes(link, sizes=SIZES):
    """Songs have square covers in any size. Videos have a few pictures, whatever the sizes are"""
    if re.search(r"=w\d+-h\d+", link):
        return [re.sub(r"=w\d+-h\d+.*", "=s0", link) if size == ORIGINAL else re.sub(r"=w\d+-h\d+", f"=w{size}-h{size}", link) for size in sizes]
    video = re.match(r"(https://i\.ytimg\.com/vi/[^/]+/)", link)
    return [f"{video[1]}{name}.jpg" for name in VIDEO_IMAGES] if video else [link]

def _get_quickly(url, **options):
    """Like requests.get(), but keeps the connection for the next cover. Each thread has its own, without cookies"""
    from http.cookiejar import DefaultCookiePolicy  # loaded late, see Pipeline
    import requests
    if not hasattr(_connections, "session"):
        _connections.session = requests.Session()
        _connections.session.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))
    return _connections.session.get(url, headers=HEADERS, **options)

def ask_spotify(spotify_url, timeout=15):
    """The link to the cover of a song, without a login. None if Spotify doesn't know"""
    try:
        with _get_quickly("https://open.spotify.com/oembed", params={"url": spotify_url}, timeout=timeout) as response:
            response.raise_for_status()
            return response.json().get("thumbnail_url")
    except Exception as e:
        logger.debug(f"Spotify has no cover link for {spotify_url}: {e}")
        return None

def download_image(url, retries=3, timeout=15):
    """Returns a Cover. Raises NoCover if there is none, or another exception if the connection failed every time"""
    for attempt in range(1, retries + 1):
        try:
            return _download(url, timeout)
        except NoCover:
            raise
        except Exception:
            if attempt == retries:
                raise
            time.sleep(1)

def _download(url, timeout):
    content = b""
    with _get_quickly(url, timeout=timeout, stream=True) as response:
        if 400 <= response.status_code < 500 and response.status_code not in TRY_AGAIN:
            raise NoCover(f"No image at {url} ({response.status_code})")
        response.raise_for_status()
        for chunk in response.iter_content(65536):
            content += chunk
            if len(content) > MAX_IMAGE_BYTES:
                raise NoCover(f"Image bigger than {MAX_IMAGE_BYTES // 1_000_000} MB: {url}")
    mime_type = detect_image_format(content)
    if not mime_type or len(content) < 100:
        raise NoCover(f"Not an image: {url}")
    return Cover(content, mime_type)
