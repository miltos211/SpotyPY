"""Reads what kind of image a cover is, and turns it into a JPG that simple players can show."""
import subprocess
from dataclasses import dataclass

from spotyt.log import get_logger

logger = get_logger("images")

BASELINE = (0xC0, 0xC1)  # the simple kinds of JPEG. 0xC2 is progressive
SMALLER = 0.8  # the next width, if an image is still too big
WORST_QUALITY = 8  # below that, a smaller width looks better

def _jpeg_info(data):
    """Returns (kind, width, number of colors), or None if it isn't a readable JPEG"""
    position = 2
    while data[:2] == b"\xff\xd8" and position + 10 <= len(data) and data[position] == 0xFF:
        kind = data[position + 1]
        if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
            return kind, int.from_bytes(data[position + 7:position + 9]), data[position + 9]
        position += 2 + int.from_bytes(data[position + 2:position + 4])
    return None

def image_width(data):
    """In pixels, for JPEG and PNG. 0 if it is unknown"""
    if data[:4] == b"\x89PNG":
        return int.from_bytes(data[16:20])
    info = _jpeg_info(data)
    return info[1] if info else 0

@dataclass(frozen=True)
class ImageRules:
    """What a cover has to be. options.py says what each one does"""
    jpg: bool = True
    max_width: int | None = None
    max_kb: int | None = None
    quality: int = 2

    def __post_init__(self):
        for name, value, least, most in (("max_width", self.max_width, 100, 10_000), ("max_kb", self.max_kb, 20, 10_000), ("quality", self.quality, 1, 31)):
            if not (value is None and name != "quality") and not (type(value) is int and least <= value <= most):
                raise ValueError(f"{name} must be a whole number between {least} and {most}")

    def _is_simple(self, data):
        """Readable for every player: not for printing (CMYK), not grayscale, not progressive"""
        if data[:2] != b"\xff\xd8":
            return False
        info = _jpeg_info(data)
        return not info or (info[0] in BASELINE and info[2] == 3)

    def fits(self, data):
        return (not self.jpg or self._is_simple(data)) and self._is_small(data)

    def _is_small(self, data):
        return not (self.max_width and image_width(data) > self.max_width) and not (self.max_kb and len(data) > self.max_kb * 1000)

    def apply(self, data):
        """The image as it should be. If that doesn't work it stays as it is"""
        if self.fits(data):
            return data
        width = min(filter(None, (self.max_width, image_width(data) or self.max_width or 10_000)))
        quality, result = self.quality, None
        while width >= 100:
            result = _convert(data, width, quality)
            if not result or self._is_small(result):
                break
            width = min(width, image_width(result))
            quality, width = (quality + 2, width) if quality < WORST_QUALITY else (quality, int(width * SMALLER))
        if not result or not self._is_small(result):
            logger.debug("A cover can't be converted, it stays as it is")
            return data
        logger.debug(f"Cover converted: {image_width(data)} pixels, {len(data)} bytes -> {image_width(result)} pixels, {len(result)} bytes")
        return result

def _convert(data, width, quality):
    """A JPG with normal colors, not wider than width. Transparent parts get white. None if ffmpeg can't read the image"""
    picture = f"[0:v]scale='min({width},iw)':-1:flags=lanczos,format=rgba,split[back][front];"
    white = "[back]drawbox=color=white:thickness=fill:replace=1[white];[white][front]overlay=format=rgb,format=yuvj420p"
    command = ["ffmpeg", "-v", "error", "-threads", "1", "-i", "pipe:0", "-filter_complex", picture + white, "-frames:v", "1",
               "-map_metadata", "-1", "-q:v", str(quality), "-f", "mjpeg", "pipe:1"]
    try:
        result = subprocess.run(command, input=data, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        logger.debug(f"ffmpeg didn't convert a cover: {e}")
        return None
    if result.returncode or not _jpeg_info(result.stdout):
        logger.debug(f"ffmpeg didn't convert a cover: {result.stderr.decode(errors='replace').strip()[:200]}")
        return None
    return result.stdout
