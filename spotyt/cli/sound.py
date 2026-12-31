"""The command spotyt sound: makes downloaded songs equally loud, removes silence and talking, after a warning."""
from spotyt.audio.sponsorblock import seconds_of
from spotyt.cli.update import ask_before_change
from spotyt.log import get_logger

logger = get_logger("spotyt")

def _warning(playlist, settings):
    """What happens to the MP3s, in words"""
    if not settings.edits:
        return "Only tags are written. Songs whose sound was changed before get their unedited sound back."
    which = "the MP3s" if settings.edits_all else "MP3s from normal videos and lyrics videos, if they have parts without music"
    text = f"This changes the sound of {which}. They are converted again, which costs a little quality."
    if not settings.keep_unedited:
        return f"{text} The unedited ones are NOT kept, so it can't be taken back."
    if not settings.edits_all:
        return f"{text} The unedited ones are kept in {playlist.unedited_folder}. spotyt sound --no-sponsorblock takes it back."
    size = sum(file.stat().st_size for file in playlist.songs_folder.rglob("*.mp3")) / 1e9
    return f"{text} The unedited ones are kept in {playlist.unedited_folder}, which needs up to {size:.1f} GB. spotyt sound --volume off takes it back."

def _describe_change(change):
    parts = []
    if change.edit:
        parts += [f"{seconds_of(change.edit.parts):.1f} s without music removed"] * bool(change.edit.parts)
        parts += [f"volume {change.edit.gain:+.1f} dB"] * bool(change.edit.gain) + [f"{change.edit.cut:.1f} s of silence removed"] * bool(change.edit.cut)
        parts = parts or ["unedited"]
    if change.gain is not None:
        parts.append(f"volume tag {change.gain:+.1f} dB")
    return ", ".join(parts) or "volume tags removed"

def _show_song(done, total, song, result, change):
    log = logger.info if change else logger.debug
    log(f"[{done}/{total}] {song['spotify'].get('name') or 'Unknown title'}: {_describe_change(change) if change else result.replace('_', ' ')}")
    if done % 100 == 0:
        logger.info(f"Looked at {done} of {total}")

def run_sound(pipeline, playlist, args):
    """Returns False if songs failed"""
    warning = _warning(playlist, pipeline.sound_settings)
    pipeline.on_other_options = ask_before_change(args, warning)
    if pipeline.sound_settings.edits and not args.preview:
        logger.warning(warning)
    counts = pipeline.adjust_sound(playlist, args.preview, _show_song)
    logger.info(f"{'Would change' if args.preview else 'Changed'}: {counts['changed']}, as they are: {counts['same']}, not downloaded: {counts['missing']}")
    if counts["kept"]:
        logger.info(f"Left alone, because they have volume tags from another program: {counts['kept']}")
    if counts["no_unedited"]:
        logger.warning(f"Left alone, because they were changed before and there is no unedited file: {counts['no_unedited']}")
    if counts["failed"]:
        logger.warning(f"Failed: {counts['failed']}. They are as they were")
    if args.preview:
        logger.info("This was only a preview, nothing was changed")
    return not counts["failed"]
