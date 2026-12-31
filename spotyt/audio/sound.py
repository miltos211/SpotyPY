"""Changes how songs sound: the same volume for all, and no long silence at the end. Always from the unedited file."""
import os
import shutil
from pathlib import Path
from typing import NamedTuple

from mutagen.id3 import ID3
from mutagen.mp3 import MP3

from spotyt.audio.files import COMPLETE, NO_COVER, check_entry_file, edit_copy, save_tags
from spotyt.audio.loudness import Measured, SoundError, convert, measure, volume_change
from spotyt.audio.retag import for_each_file
from spotyt.audio.volume import (Edit, edit_recipe, has_other_volume, has_our_volume, has_wanted_volume, read_edit, write_edit,
                                 write_volume)
from spotyt.errors import ToolMissing
from spotyt.log import get_logger

logger = get_logger("sound")

TOO_SMALL = 0.5  # dB. Nobody hears that, so it is no reason to convert a song

# Results of SoundEditor.adjust(), besides changed, same, failed and missing
KEPT = "kept"                # has volume tags from another program
NO_UNEDITED = "no_unedited"  # was changed before, and the unedited file is gone

class Change(NamedTuple):
    """
    edit: what is changed in the sound compared to the unedited file, None if that stays as it is
    gain: for the volume tags, None if there are none
    """
    edit: Edit | None
    gain: float | None

class Plan(NamedTuple):
    """
    source: the unedited file, None if the sound stays as it is. before and edit: what was changed in it, and what will be.
    measured: None if that isn't needed
    """
    source: str | None
    before: Edit
    edit: Edit
    measured: Measured | None

class NewSong(NamedTuple):
    """A download on its way. unedited: a second MP3 without the changes, or None"""
    path: str
    unedited: str | None = None
    edit: Edit = Edit()
    measured: Measured | None = None

class SoundEditor:
    """settings: a Sound. quality: of MP3s that are converted, see Download. folder: for the unedited files"""
    def __init__(self, settings, quality, folder):
        self.settings, self.quality, self.folder = settings, quality, folder and Path(folder)

    # New songs

    def warn(self):
        """Before downloads whose sound is changed"""
        if self.settings.edits:
            kept = f"The unedited ones are kept in {self.folder}" if self.settings.keep_unedited else "The unedited ones are not kept, so it can't be taken back"
            logger.warning(f"The sound of new songs is changed. {kept}")

    def from_video(self, source, folder, name):
        """source: the sound as YouTube has it, or already an MP3 if nothing is changed. Returns a NewSong. Raises SoundError"""
        if not self.settings.edits:
            return NewSong(source)
        measured = measure(source, self.settings)
        path, unedited = (os.path.join(folder, kind, f"{name}.mp3") for kind in ("edited", "unedited"))
        os.mkdir(os.path.dirname(path))
        edit = self._convert(source, path, measured, self._new_edit(measured))
        if not edit.is_changed or not self.settings.keep_unedited:
            return NewSong(path, None, edit, measured)
        os.mkdir(os.path.dirname(unedited))
        convert(source, unedited, self.quality, measured.length)
        return NewSong(path, unedited, edit, measured)

    def finish(self, song):
        """After the tags were written. Volume tags are no reason to lose a song, so without them there is only a warning"""
        tags = MP3(song.path, ID3=ID3).tags or ID3()
        write_edit(tags, song.edit)
        if self.settings.volume == "tags":
            try:
                self._write_volume(tags, song.measured or measure(song.path, self.settings))
            except SoundError as e:
                logger.warning(f"{os.path.basename(song.path)} has no volume tags: {e}. To add them: spotyt sound")
        save_tags(tags, song.path)
        if song.unedited:
            self._keep(song.unedited)

    # Songs that are there

    def adjust(self, song, path, preview=False):
        """Returns (one of the words above, a Change or None)"""
        try:
            return self._adjust(song, path, preview)
        except Exception as e:
            logger.error(f"{os.path.basename(path)}: its sound stays as it is: {e}")
            logger.debug("Exception details:", exc_info=True)
            return "failed", None

    def _adjust(self, song, path, preview):
        tags = ID3(path)
        if self.settings.volume != "off" and has_other_volume(tags):
            return KEPT, None
        plan = self._plan_for(song, path, tags)
        return self._carry_out(plan, path, tags, preview) if plan else (NO_UNEDITED, None)

    def _carry_out(self, plan, path, tags, preview):
        has_old_volume = self.settings.volume != "tags" and has_our_volume(tags)
        if plan.measured or plan.source or has_old_volume:
            change = self._describe(plan, plan.edit if preview else self._write(path, plan))
            if has_old_volume or change != Change(None, None):
                return "changed", change
        return "same", None

    def _describe(self, plan, edit):
        is_edited = plan.source and (edit.is_changed or plan.before.is_changed)
        return Change(edit if is_edited else None, self._volume_tag(plan.measured))

    def _plan_for(self, song, path, tags):
        """Returns None if the unedited file is needed, but gone"""
        before, recipe = read_edit(tags), edit_recipe(self.settings)
        if before.recipe == recipe:
            needs_volume = self.settings.volume == "tags" and not has_wanted_volume(tags, self.settings)
            return Plan(None, before, before, measure(path, self.settings) if needs_volume else None)
        source = self._unedited_of(song, path) if before.is_changed else path
        if not source:
            return None
        measured = measure(source, self.settings) if recipe or self.settings.volume == "tags" else None
        return Plan(source, before, self._new_edit(measured) if recipe else Edit(), measured)

    def _write(self, path, plan):
        """Returns the Edit as it was done"""
        source, done = plan.source, [plan.edit]

        def change(copy):
            tags = MP3(copy, ID3=ID3).tags
            if source and plan.edit.is_changed:
                done[0] = self._convert(source, f"{copy}.new.mp3", plan.measured, plan.edit)
                os.replace(f"{copy}.new.mp3", copy)
            elif source and source != path:
                shutil.copyfile(source, copy)
            write_edit(tags, done[0])
            self._write_volume(tags, plan.measured)
            save_tags(tags, copy)
            return {"status": 200}
        if source == path and plan.edit.is_changed and self.settings.keep_unedited:
            self._keep(path)
        edit_copy(path, change)
        if source and source != path and not plan.edit.is_changed:
            Path(source).unlink()  # the song is that file again, only with newer tags
        return done[0]

    # Helpers

    def _new_edit(self, measured):
        settings = self.settings
        gain = volume_change(measured, settings) if settings.volume == "file" else 0
        cut = measured.length - measured.music_ends - settings.silence_kept
        is_long = measured.loudness is not None and measured.length - measured.music_ends > settings.silence_over
        return Edit(edit_recipe(settings), gain if abs(gain) >= TOO_SMALL else 0, round(cut, 2) if settings.trim_silence and is_long else 0)

    def _convert(self, source, target, measured, edit):
        """Converts only once more if the MP3 has higher peaks than expected. Returns the Edit with the gain it has now"""
        length = measured.length - edit.cut
        convert(source, target, self.quality, length, edit.gain)
        if edit.gain > 0:
            too_high = measure(target, self.settings).peak - self.settings.max_peak
            if too_high > TOO_SMALL:
                edit = edit._replace(gain=round(max(edit.gain - too_high, 0), 2))
                convert(source, target, self.quality, length, edit.gain)
        return edit

    def _volume_tag(self, measured):
        """None if there should be none"""
        is_wanted = self.settings.volume == "tags" and measured and measured.loudness is not None
        return volume_change(measured, self.settings) if is_wanted else None

    def _write_volume(self, tags, measured):
        write_volume(tags, self.settings, self._volume_tag(measured), measured.peak if measured else 0)

    def _unedited_of(self, song, path):
        kept = str(self.folder / os.path.basename(path))
        return kept if check_entry_file(kept, song) in (COMPLETE, NO_COVER) else None

    def _keep(self, path):
        """A second name for the same file if the drive can do that, so it takes no time. The edited song is a new file"""
        self.folder.mkdir(parents=True, exist_ok=True)
        target = self.folder / os.path.basename(path)
        if target.exists() and target.samefile(path):
            return
        temp = self.folder / f".{target.name}.new"
        temp.unlink(missing_ok=True)
        try:
            os.link(path, temp)
        except OSError:
            shutil.copy2(path, temp)
        os.replace(temp, target)

def adjust_sound(songs, folder, editor, threads=1, preview=False, on_progress=None):
    """
    on_progress(done, total, song, result, change) is called after each song. change: a Change, or None.
    Returns how many: {"changed", "same", "failed", "missing", "kept", "no_unedited"}. missing: not downloaded. Raises ToolMissing without ffmpeg
    """
    if not shutil.which("ffmpeg"):
        raise ToolMissing("ffmpeg is needed to change the sound: https://ffmpeg.org")
    return for_each_file(lambda song, path: editor.adjust(song, path, preview), songs, folder, threads, on_progress, (KEPT, NO_UNEDITED))
