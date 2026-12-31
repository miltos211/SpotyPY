"""Puts lyrics into MP3s or next to them. Never replaces lyrics that someone else put there."""
import hashlib
import os
from pathlib import Path
from typing import NamedTuple

from mutagen.id3 import ID3, TXXX, USLT
from mutagen.mp3 import MP3

from spotyt.audio.files import COMPLETE, NO_COVER, check_entry_file, edit_copy, save_tags
from spotyt.audio.lrclib import NoAnswer, is_timed, without_times
from spotyt.audio.volume import read_edit
from spotyt.log import get_logger

logger = get_logger("lyrics")

MARK = "SPOTYT_LYRICS"  # in the MP3: a fingerprint of the lyrics that are from us, in the MP3 or next to it
ENDINGS = (".lrc", ".txt")  # timed and plain

# Results of LyricsWriter.add()
TIMED, PLAIN = "timed", "plain"  # added
KEPT = "kept"                    # nothing to do
NONE = "none"                    # LRCLIB has no lyrics for it, or not the wanted ones
FAILED = "failed"                # no answer, or they can't be saved
REMOVED = "removed"
MISSING = "missing"              # not downloaded

class Present(NamedTuple):
    """The lyrics of an MP3. ours: they are from this program and nobody changed them"""
    inside: str
    beside: str
    ours: bool

    @property
    def text(self):
        return self.inside or self.beside

def _mark_of(text):
    return hashlib.sha256(text.strip().encode()).hexdigest()[:16]

def _beside(path):
    """The files next to the MP3 that players look for"""
    return [Path(path).with_suffix(ending) for ending in ENDINGS]

def _text_inside(tags):
    texts = [str(frame.text).strip() for frame in tags.getall("USLT")]
    return "\n\n".join(filter(None, texts)) or ("?" if tags.getall("SYLT") else "")  # those are timed in another way, and never from us

def _text_beside(path):
    return next((file.read_text(encoding="utf-8", errors="replace").strip() or "?" for file in _beside(path) if file.exists()), "")

def read_lyrics(path):
    tags = ID3(path)
    inside, beside = _text_inside(tags), _text_beside(path)
    marks = {str(text) for frame in tags.getall(f"TXXX:{MARK}") for text in frame.text}
    return Present(inside, beside, all(_mark_of(text) in marks for text in (inside, beside) if text))

def _change_tags(path, text, mark):
    """text: "" removes them, None leaves them as they are. mark: the fingerprint, or None. Raises an exception if that fails"""
    def change(copy):
        tags = MP3(copy, ID3=ID3).tags
        if text is not None:
            tags.delall("USLT")
        if text:
            tags.add(USLT(encoding=3, lang="XXX", desc="", text=text))  # XXX: the language isn't known
        tags.delall(f"TXXX:{MARK}")
        if mark:
            tags.add(TXXX(encoding=3, desc=MARK, text=mark))
        save_tags(tags, copy)
        return {"status": 200}
    edit_copy(path, change)

class LyricsWriter:
    """finder: a LyricsFinder, which also has the settings. again: also asks for songs that had no lyrics last time"""
    def __init__(self, finder, again=False):
        self.finder, self.settings, self.again = finder, finder.settings, again

    def add(self, song, path):
        """
        Returns one of the words above. Notes in the song if there are no lyrics, so that the next time doesn't ask for them:
        song["lyrics"] is "instrumental", "none", or "plain" if there are no timed ones
        """
        if check_entry_file(path, song) not in (COMPLETE, NO_COVER):
            return MISSING
        try:
            return self._add(song, path)
        except NoAnswer as e:
            logger.debug(f"{os.path.basename(path)}: {e}")
        except Exception as e:
            logger.error(f"{os.path.basename(path)}: its lyrics can't be saved: {type(e).__name__}: {e}")
            logger.debug("Exception details:", exc_info=True)
        return FAILED

    def _add(self, song, path):
        present = read_lyrics(path)
        if self.settings.lyrics == "off":
            return self._remove(path, present)
        if not present.text:
            return self._get(song, path, present) or NONE
        if not present.ours or self._is_wanted(present.text):
            return self._complete(path, present)
        if self.settings.lyrics == PLAIN:  # the timed ones without the times
            return self._save(path, without_times(present.text), present)
        return self._get(song, path, present) or KEPT

    def _get(self, song, path, present):
        """Returns None if there are none"""
        if not self.again and self._has_none(song):
            return None
        text = self._choose(song, self.finder.find(song["spotify"]), path)
        return self._save(path, text, present) if text else None

    def _is_wanted(self, text):
        return self.settings.lyrics == "best" or is_timed(text) == (self.settings.lyrics == TIMED)

    def _has_none(self, song):
        return song.get("lyrics") in ("instrumental", "none") or song.get("lyrics") == "plain" and self.settings.lyrics == TIMED

    def _choose(self, song, found, path):
        """The wanted text, or "" """
        song.pop("lyrics", None)
        if not found.plain and not found.timed:
            song["lyrics"] = "instrumental" if found.instrumental else "none"
            return ""
        if self.settings.lyrics == PLAIN:
            return found.plain
        timed = found.timed if self._has_same_length(song, path) else ""
        if self.settings.lyrics == TIMED and not timed:
            song["lyrics"] = "plain"
        return timed or (found.plain if self.settings.lyrics == "best" else "")

    def _has_same_length(self, song, path):
        """A video with an intro is longer than the song, so all times would be wrong"""
        most, expected = self.settings.length_difference, (song["spotify"].get("duration_ms") or 0) / 1000
        file = MP3(path, ID3=ID3)
        return most is None or not expected or abs(file.info.length + read_edit(file.tags).cut - expected) <= most

    def _complete(self, path, present):
        """If the place was changed, they are copied to the other one as well"""
        inside, beside = self.settings.place in ("mp3", "both"), self.settings.place in ("file", "both")
        if not present.ours or not (inside and not present.inside or beside and not present.beside):
            return KEPT
        return self._save(path, present.text, present)

    def _save(self, path, text, present):
        """present: what is replaced, all of it ours. Lyrics that are in another place than the wanted one are replaced there too"""
        inside = self.settings.place in ("mp3", "both") or present.inside
        beside = self.settings.place in ("file", "both") or present.beside
        _change_tags(path, text if inside else None, _mark_of(text))
        if beside:
            self._delete_files(path, present)
            with open(_beside(path)[0 if is_timed(text) else 1], "x", encoding="utf-8") as file:
                file.write(text + "\n")
        return TIMED if is_timed(text) else PLAIN

    def _delete_files(self, path, present):
        for file in _beside(path) if present.beside and present.ours else []:
            if file.exists() and _mark_of(file.read_text(encoding="utf-8")) == _mark_of(present.beside):
                file.unlink()

    def _remove(self, path, present):
        """Only ours"""
        if not present.text or not present.ours:
            return KEPT
        self._delete_files(path, present)
        _change_tags(path, "" if present.inside else None, None)
        return REMOVED

def add_lyrics(songs, paths, writer, on_progress=None, save=lambda: None):
    """
    paths: the MP3 of each song. Songs sharing one are handled once. save() is called now and then, because songs get notes.
    on_progress(done, total, song, result) is called after each song. Stops if LRCLIB no longer answers.
    Returns how many songs ended in each way: {"timed", "plain", "kept", "none", "failed", "removed", "missing"}
    """
    counts = dict.fromkeys((TIMED, PLAIN, KEPT, NONE, FAILED, REMOVED, MISSING), 0)
    files = {path: song for path, song in reversed(list(zip(paths, songs)))}
    try:
        for done, (path, song) in enumerate(reversed(files.items()), 1):
            result = writer.add(song, path)
            counts[result] += 1
            if on_progress:
                on_progress(done, len(files), song, result)
            if writer.finder.gave_up:
                logger.warning("LRCLIB doesn't answer anymore. Try again later, songs that have lyrics now are not asked for again")
                break
            if done % 25 == 0:
                save()
    finally:
        save()
    return counts
