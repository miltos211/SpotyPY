"""The command spotyt update: gives downloaded songs other tags, shows what changes, and takes it back."""
import sys
from collections import Counter

from spotyt.cli.common import ask_choice
from spotyt.cli.options import describe_changes
from spotyt.log import get_logger
from spotyt.remembered import NEW, SAME, STOP

logger = get_logger("spotyt")

SHOWN = 5  # songs in full, the others only with --debug

NAMES = {"TIT2": "title", "TIT3": "subtitle", "TPE1": "artist", "TPE2": "album artist", "TSOP": "artist for sorting",
         "TSO2": "album artist for sorting", "TALB": "album", "TCMP": "compilation", "TDRC": "year", "TRCK": "track", "TPOS": "disc",
         "TCON": "genre", "TSRC": "ISRC", "TLEN": "length", "WOAR": "Spotify address", "TXXX:ITUNESADVISORY": "explicit",
         "TXXX:ARTISTS": "each artist", "TXXX:MusicBrainz Album Type": "release type", "TXXX:VERSION": "version", "TXXX:SPOTYT_ID": "Spotify ID",
         "TXXX:SPOTYT_ADDED": "date added", "APIC": "cover of the album"}

def _describe_tag(name, before, after):
    if before == after:
        return f"{NAMES.get(name, name)}: {' | '.join(after)} (in a field that more players read)"
    return f"{NAMES.get(name, name)}: {' | '.join(before) or 'nothing'} -> {' | '.join(after) or 'nothing'}"

class Progress:
    """on_progress of Pipeline.update() and undo_update(). undo: the changes are shown the other way round"""
    def __init__(self, undo=False):
        self.tags, self.songs, self.undo = Counter(), 0, undo

    def __call__(self, done, total, song, result, changes):
        if changes:
            self.songs += 1
            self.tags.update(changes.keys())
            lines = [_describe_tag(name, *(reversed(values) if self.undo else values)) for name, values in changes.items()]
            log = logger.info if self.songs <= SHOWN else logger.debug
            log("\n    ".join([song["spotify"].get("name") or "Unknown title", *lines]))
            if self.songs == SHOWN + 1:
                logger.info("... (--debug shows every song)")
        if done % 500 == 0:
            logger.info(f"Looked at {done} of {total}")

    def show(self, counts, changed):
        """changed: the word for it. Returns False if songs failed"""
        if self.tags:
            logger.info("\n  ".join(["How many songs for each tag:", *(f"{NAMES.get(name, name)}: {count}" for name, count in self.tags.most_common())]))
        logger.info(f"{changed}: {counts['changed']}, as they are: {counts['same']}, not downloaded: {counts['missing']}")
        if counts["failed"]:
            logger.warning(f"Failed: {counts['failed']}. They still have the tags they had")
        return not counts["failed"]

def ask_before_change(args, consequence):
    """on_other_options if songs that are there get other options. consequence: what happens to them"""
    def answer(playlist, changes):
        if args.same_options:
            return SAME
        text = describe_changes(playlist, changes)
        if args.preview or args.yes:
            logger.info(text)
            return NEW
        if not sys.stdin.isatty():
            logger.warning(f"{text}\nChoose --yes to change the songs, --same-options for the earlier options, or --preview to only look")
            return STOP
        question = (f"\n{text}\n{consequence} Are you sure?\n"
                    "y = yes, s = use the same options as before, n = stop (y/s/N): ")
        try:
            return {"y": NEW, "s": SAME, "n": STOP}[ask_choice(question, ["y", "s", "n"], "n")]
        except EOFError:
            return STOP
    return answer

def run_update(pipeline, playlist, args):
    """Returns False if songs failed"""
    progress = Progress(args.undo)
    if args.undo:
        return progress.show(pipeline.undo_update(playlist, progress), "Taken back")
    missing = pipeline.without_details(playlist)
    if missing:
        name = "--liked-songs" if args.liked_songs else f'"{args.playlist}"'
        logger.warning(f"{missing} songs have no genres, album artists or totals yet. To add those as well, first use: spotyt details {name}")
    pipeline.on_other_options = ask_before_change(args, "All downloaded songs get the new tags. The music stays as it is, and --undo takes it back.")
    success = progress.show(pipeline.update(playlist, args.preview, progress), "Would change" if args.preview else "Changed")
    if args.preview:
        logger.info("This was only a preview, nothing was changed")
    return success

def run_rename(pipeline, playlist, args):
    """The command spotyt rename. Returns False if songs failed"""
    shown = []

    def show(done, total, song, result, names):
        shown.append(names)
        (logger.info if len(shown) <= 4 * SHOWN else logger.debug)(f"{names[0]}.mp3 -> {names[1]}.mp3")
        if len(shown) == 4 * SHOWN + 1:
            logger.info("... (--debug shows every song)")

    pipeline.on_other_options = ask_before_change(args, "All downloaded songs get the new names. The same command with the earlier names takes it back.")
    counts = pipeline.rename(playlist, args.preview, show)
    logger.info(f"{'Would be renamed' if args.preview else 'Renamed'}: {counts['changed']}, as they are: {counts['same']}, not downloaded: {counts['missing']}")
    if counts["failed"]:
        logger.warning(f"Failed: {counts['failed']}. They have the names they had")
    if args.preview:
        logger.info("This was only a preview, nothing was changed")
    return not counts["failed"]
