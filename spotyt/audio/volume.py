"""The tags about the sound: how loud a song is, for players that adjust the volume, and what was changed in it."""
import json
from typing import NamedTuple

from mutagen.id3 import COMM, TXXX

GAIN, PEAK, REFERENCE = "REPLAYGAIN_TRACK_GAIN", "REPLAYGAIN_TRACK_PEAK", "REPLAYGAIN_REFERENCE_LOUDNESS"
APPLE = "iTunNORM"  # the same for Apple Music, called Sound Check there
VOLUME_MARK = "SPOTYT_VOLUME"  # which settings our volume tags are from
EDIT_MARK = "SPOTYT_SOUND"  # what was changed in the sound

class Edit(NamedTuple):
    """
    recipe: the settings it was made with, "" if the sound was left alone. gain: in dB. cut: seconds of silence that are gone.
    parts: what was cut out before that, as ((start, end), ...) in seconds of the unedited file.
    They are 0 or empty if the song was fine as it was
    """
    recipe: str = ""
    gain: float = 0
    cut: float = 0
    parts: tuple = ()

    @property
    def is_changed(self):
        return bool(self.gain or self.cut or self.parts)

def edit_recipe(settings, with_parts=False):
    """What decides how the sound is changed. Empty if it stays as it is. with_parts: if SponsorBlock was asked for this song"""
    parts = [f"volume {settings.loudness:g} {settings.max_peak:g}"] if settings.volume == "file" else []
    if settings.trim_silence:
        parts.append(f"silence {settings.silence_over:g} {settings.silence_kept:g} {settings.silence_level:g}")
    return ", ".join(parts + ["sponsorblock"] * with_parts)

def _values_of(tags, name):
    return [str(text) for frame in tags.getall(f"TXXX:{name}") for text in frame.text]

def read_edit(tags):
    try:
        edit = Edit(**json.loads(_values_of(tags, EDIT_MARK)[0]))
        return edit._replace(parts=tuple((start, end) for start, end in edit.parts))
    except (IndexError, TypeError, ValueError):
        return Edit()

def write_edit(tags, edit):
    tags.delall(f"TXXX:{EDIT_MARK}")
    if edit.recipe:
        tags.add(TXXX(encoding=3, desc=EDIT_MARK, text=json.dumps(edit._asdict())))

def _mark(settings, gain):
    return f"{settings.loudness:g} {settings.max_peak:g} {gain}"

def _is_about_volume(frame):
    name = getattr(frame, "desc", "").lower()
    return frame.FrameID == "RVA2" or name.startswith("replaygain_") or name == APPLE.lower()

def has_our_volume(tags):
    """False if another program changed them since then"""
    gains, marks = _values_of(tags, GAIN), _values_of(tags, VOLUME_MARK)
    return bool(gains and marks) and marks[0].endswith(f" {gains[0]}")

def has_other_volume(tags):
    return any(map(_is_about_volume, tags.values())) and not has_our_volume(tags)

def has_wanted_volume(tags, settings):
    return has_our_volume(tags) and _values_of(tags, VOLUME_MARK) == [_mark(settings, _values_of(tags, GAIN)[0])]

def _for_apple(gain, peak):
    """Ten numbers. Apple Music uses the first two pairs, and the highest sample. What the others mean isn't known"""
    def number(value):
        return f"{min(max(round(value), 0), 65534):08X}"
    first, second = number(1000 * 10 ** (-gain / 10)), number(2500 * 10 ** (-gain / 10))
    highest = number(32768 * peak)
    return "".join(f" {part}" for part in (first, first, second, second, *["00000000"] * 2, highest, highest, *["00000000"] * 2))

def write_volume(tags, settings, gain=None, peak=0):
    """gain and peak: in dB. None: only removes ours"""
    if has_our_volume(tags):
        for key in [key for key, frame in tags.items() if _is_about_volume(frame) or key == f"TXXX:{VOLUME_MARK}"]:
            del tags[key]
    if gain is not None:
        shown, highest = f"{gain:.2f} dB", 10 ** (peak / 20)
        texts = {GAIN: shown, PEAK: f"{highest:.6f}", REFERENCE: f"{settings.loudness:.2f} LUFS", VOLUME_MARK: _mark(settings, shown)}
        for name, text in texts.items():
            tags.add(TXXX(encoding=3, desc=name, text=text))
        tags.add(COMM(encoding=0, lang="eng", desc=APPLE, text=_for_apple(gain, highest)))
