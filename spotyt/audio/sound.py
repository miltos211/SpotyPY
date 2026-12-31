"""Changes how songs sound: the same volume, no long silence at the end, no talking. Always from the unedited file."""
import os
import shutil
from pathlib import Path
from typing import NamedTuple

from mutagen.id3 import ID3
from mutagen.mp3 import MP3

from spotyt.audio.files import COMPLETE, NO_COVER, check_entry_file, edit_copy, save_tags
from spotyt.audio.loudness import Measured, SoundError, convert, measure, volume_change
from spotyt.audio.retag import for_each_file
from spotyt.audio.sponsorblock import NoAnswer, find_parts, usable_parts
from spotyt.audio.volume import (Edit, edit_recipe, has_other_volume, has_our_volume, has_wanted_volume, read_edit, write_edit,
                                 write_volume)
from spotyt.errors import ToolMissing
from spotyt.log import get_logger
from spotyt.songs import normal_video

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
    """settings: a Sound. quality: of MP3s that are converted, see Download. songs_folder: where the MP3s are, folder: for the unedited ones"""
    def __init__(self, settings, quality, songs_folder, folder):
        self.settings, self.quality = settings, quality
        self.songs_folder, self.folder = songs_folder and Path(songs_folder), folder and Path(folder)

    # New songs

    def warn(self):
        """Before downloads whose sound is changed"""
        if self.settings.edits:
            kept = f"The unedited ones are kept in {self.folder}" if self.settings.keep_unedited else "The unedited ones are not kept, so it can't be taken back"
            which = "new songs" if self.settings.edits_all else "new songs from normal videos and lyrics videos"
            logger.warning(f"The sound of {which} is changed. {kept}")

    def edits(self, video_id):
        """If the sound of a song may be changed. video_id: only if it is a normal video, otherwise None"""
        return self.settings.edits_all or bool(self.settings.sponsorblock and video_id)

    def from_video(self, source, folder, name, song, video_id=None):
        """source: the sound as YouTube has it, or already an MP3 if nothing is changed. video_id: see edits(). Returns a NewSong. Raises SoundError"""
        if not self.edits(video_id):
            return NewSong(source)
        try:
            measured, edit, length = self._examine(source, song, video_id)
        except NoAnswer as e:
            logger.warning(f"{name}: {e}, so parts without music are still in it. To remove them: spotyt sound --sponsorblock")
            measured, edit, length = self._examine(source, song, None)
        path, unedited = (os.path.join(folder, kind, f"{name}.mp3") for kind in ("edited", "unedited"))
        os.mkdir(os.path.dirname(path))
        edit = self._convert(source, path, measured, edit)
        if not edit.is_changed or not self.settings.keep_unedited:
            return NewSong(path, None, edit, measured)
        os.mkdir(os.path.dirname(unedited))
        convert(source, unedited, self.quality, length)
        return NewSong(path, unedited, edit, measured)

    def finish(self, song, target):
        """target: where it will be. After the tags were written. Volume tags are no reason to lose a song, so without them there is only a warning"""
        tags = MP3(song.path, ID3=ID3).tags or ID3()
        write_edit(tags, song.edit)
        if self.settings.volume == "tags":
            try:
                self._write_volume(tags, song.measured or measure(song.path, self.settings))
            except SoundError as e:
                logger.warning(f"{os.path.basename(song.path)} has no volume tags: {e}. To add them: spotyt sound")
        save_tags(tags, song.path)
        if song.unedited:
            self._keep(song.unedited, target)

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
        before, video_id = read_edit(tags), normal_video(song)
        recipe = self._recipe(video_id)
        if before.recipe == recipe:
            needs_volume = self.settings.volume == "tags" and not has_wanted_volume(tags, self.settings)
            return Plan(None, before, before, measure(path, self.settings) if needs_volume else None)
        source = self._unedited_of(song, path) if before.is_changed else path
        if not source:
            return None
        if recipe:
            measured, edit, _ = self._examine(source, song, video_id)
            return Plan(source, before, edit, measured)
        return Plan(source, before, Edit(), measure(source, self.settings) if self.settings.volume == "tags" else None)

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
            self._keep(path, path)
        edit_copy(path, change)
        if source and source != path and not plan.edit.is_changed:
            Path(source).unlink()  # the song is that file again, only with newer tags
        return done[0]

    # Helpers

    def _recipe(self, video_id):
        return edit_recipe(self.settings, bool(self.settings.sponsorblock and video_id))

    def _examine(self, source, song, video_id):
        """Returns (Measured without the parts that are cut out, the Edit, the length with them). Raises SoundError, or NoAnswer"""
        marked = find_parts(video_id) if self.settings.sponsorblock and video_id else []
        measured = measure(source, self.settings)
        parts, length = usable_parts(marked, measured.length, (song["spotify"].get("duration_ms") or 0) / 1000), measured.length
        if parts:
            measured = measure(source, self.settings, parts)
        return measured, self._new_edit(measured)._replace(recipe=self._recipe(video_id), parts=parts), length

    def _new_edit(self, measured):
        """Without its recipe"""
        settings = self.settings
        gain = volume_change(measured, settings) if settings.volume == "file" else 0
        cut = measured.length - measured.music_ends - settings.silence_kept
        is_long = measured.loudness is not None and measured.length - measured.music_ends > settings.silence_over
        return Edit("", gain if abs(gain) >= TOO_SMALL else 0, round(cut, 2) if settings.trim_silence and is_long else 0)

    def _convert(self, source, target, measured, edit):
        """Converts only once more if the MP3 has higher peaks than expected. Returns the Edit with the gain it has now"""
        length = measured.length - edit.cut
        convert(source, target, self.quality, length, edit.gain, edit.parts)
        if edit.gain > 0:
            too_high = measure(target, self.settings).peak - self.settings.max_peak
            if too_high > TOO_SMALL:
                edit = edit._replace(gain=round(max(edit.gain - too_high, 0), 2))
                convert(source, target, self.quality, length, edit.gain, edit.parts)
        return edit

    def _volume_tag(self, measured):
        """None if there should be none"""
        is_wanted = self.settings.volume == "tags" and measured and measured.loudness is not None
        return volume_change(measured, self.settings) if is_wanted else None

    def _write_volume(self, tags, measured):
        write_volume(tags, self.settings, self._volume_tag(measured), measured.peak if measured else 0)

    def _unedited_of(self, song, path):
        kept = str(self._place_of(path))
        return kept if check_entry_file(kept, song) in (COMPLETE, NO_COVER) else None

    def _place_of(self, path):
        """The unedited ones are in the same folders and have the same names"""
        return self.folder / os.path.relpath(path, self.songs_folder)

    def _keep(self, path, song_path):
        """A second name for the same file if the drive can do that, so it takes no time. The edited song is a new file"""
        target = self._place_of(song_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and target.samefile(path):
            return
        temp = target.with_name(f".{target.name}.new")
        temp.unlink(missing_ok=True)
        try:
            os.link(path, temp)
        except OSError:
            shutil.copy2(path, temp)
        os.replace(temp, target)

def adjust_sound(songs, paths, editor, threads=1, preview=False, on_progress=None):
    """
    paths: the MP3 of each song. on_progress(done, total, song, result, change) is called after each song. change: a Change, or None.
    Returns how many: {"changed", "same", "failed", "missing", "kept", "no_unedited"}. missing: not downloaded. Raises ToolMissing without ffmpeg
    """
    if not shutil.which("ffmpeg"):
        raise ToolMissing("ffmpeg is needed to change the sound: https://ffmpeg.org")
    return for_each_file(lambda song, path: editor.adjust(song, path, preview), songs, paths, threads, on_progress, (KEPT, NO_UNEDITED))
