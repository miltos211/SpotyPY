"""The options in the command: reading them, explaining them, and asking if a playlist was made with others."""
import argparse
import sys

from spotyt.audio.covers import CoverFinder
from spotyt.cli.common import ask_choice
from spotyt.log import get_logger
from spotyt.options import OPTIONS, as_text, options_of
from spotyt.remembered import NEW, SAME, STOP, remembered_options
from spotyt.settings import Download, Export, Lyrics, Search, Sound, Tags

logger = get_logger("spotyt")

KEEP_TRYING = 3600  # seconds
CLASSES = {"export": Export, "search": Search, "download": Download, "tags": Tags, "covers": CoverFinder, "lyrics": Lyrics,
           "sound": Sound}
TITLES = {"export": "Reading Spotify's lists", "search": "Searching videos", "download": "Downloading", "tags": "Tags", "covers": "Covers",
          "lyrics": "Lyrics", "sound": "Volume and silence"}
LATER = {"tags": "update", "covers": "covers", "lyrics": "lyrics", "sound": "sound"}  # commands that change songs that are there

def _usual_value(option):
    return as_text(option, getattr(CLASSES[option.group](), option.field))

def _reader(option):
    def read(text):
        try:
            return option.read(text)
        except ValueError as e:
            raise argparse.ArgumentTypeError(f"{text!r} is not {option.values}. See: spotyt options") from e
    return read

def add_options(parser, group, only=None):
    """Those of the group. only: names, if not all of them make sense here. What isn't typed is missing in the arguments, so it can be told from the usual value"""
    section = parser.add_argument_group(TITLES[group])
    for option in [option for option in options_of(group) if not only or option.name in only]:
        settings = {"dest": option.name, "default": argparse.SUPPRESS, "help": f"{option.text} (default: {_usual_value(option)})"}
        if option.read:
            section.add_argument(option.flag, type=_reader(option), metavar=option.values, **settings)
        else:
            section.add_argument(option.flag, action=argparse.BooleanOptionalAction, **settings)
    if group == "download" and not only:
        section.add_argument("--keep-trying", action="store_true",
                             help="If YouTube keeps blocking us, try one song about every hour instead of stopping")

def add_answers(parser):
    """For playlists that were made with other options, instead of the question"""
    answers = parser.add_argument_group("If the playlist was made with other options").add_mutually_exclusive_group()
    answers.add_argument("-y", "--yes", action="store_true", help="Don't ask, use the new ones")
    answers.add_argument("--same-options", action="store_true", help="Don't ask, use the ones from last time")

def check_options(parser, args):
    """Returns the parameters for Pipeline. Ends with a message if a value can't be used"""
    typed = {option: vars(args)[option.name] for option in OPTIONS if option.name in args}
    lasting = [option.flag for option in typed if option.lasting]
    if getattr(args, "same_options", False) and lasting:
        parser.error(f"choose either --same-options or {lasting[0]}")
    try:
        return {**read_options(typed, getattr(args, "keep_trying", False)), "on_other_options": _answer(args)}
    except ValueError as e:
        parser.error(str(e))

def read_options(typed, keep_trying=False):
    """typed: {Option: value}. Returns {group: its settings}"""
    values = {group: {option.field: value for option, value in typed.items() if option.group == group} for group in CLASSES}
    if keep_trying:
        values["download"].setdefault("retry_every", KEEP_TRYING)
    return {group: CLASSES[group](**values[group]) for group in CLASSES}

def _answer(args):
    if getattr(args, "yes", False):
        return lambda playlist, changes: NEW
    if getattr(args, "same_options", False):
        return lambda playlist, changes: SAME
    return ask_about_options if sys.stdin.isatty() else _refuse

def describe_changes(playlist, changes):
    lines = [f"  {change.option.name}: {change.before} before, {change.now} now" for change in changes]
    return "\n".join([f"{playlist.name} has songs that were made with other options:", *lines])

def _hint(changes):
    commands = [f"spotyt {command}" for group, command in LATER.items() if any(change.option.group == group for change in changes)]
    return f" To change those as well, use: {', '.join(commands)}" if commands else ""

def ask_about_options(playlist, changes):
    """See on_other_options in Pipeline"""
    question = (f"\n{describe_changes(playlist, changes)}\nNew songs won't match the ones you have.{_hint(changes)} Are you sure?\n"
                "y = yes, use the new ones, s = the same as before, n = stop (y/s/N): ")
    try:
        return {"y": NEW, "s": SAME, "n": STOP}[ask_choice(question, ["y", "s", "n"], "n")]
    except EOFError:
        return STOP

def _refuse(playlist, changes):
    logger.warning(f"{describe_changes(playlist, changes)}\nChoose --same-options, or --yes to use the new ones for new songs.{_hint(changes)}")
    return STOP

def show_unusual_options(playlist):
    """Only the ones that aren't as usual"""
    used = remembered_options(playlist)
    unusual = [f"{option.name} {used[option.name]}" for option in OPTIONS if used.get(option.name, _usual_value(option)) != _usual_value(option)]
    if unusual:
        logger.info(f"Made with: {', '.join(unusual)}")

def show_options(playlist=None):
    """Explains all of them. playlist: also shows what its songs were made with"""
    used = remembered_options(playlist) if playlist else {}
    lines = ['Write them behind a command, such as: spotyt run "My Playlist" --quality 192K']
    for group, title in TITLES.items():
        lines += ["", f"{title}, in Python: {CLASSES[group].__name__}(...)"]
        for option in options_of(group):
            written = f"{option.flag} {option.values}" if option.read else f"{option.flag} or --no-{option.name}"
            lines += [f"  {written}", f"      {option.text}", f"      Default: {_usual_value(option)}. In Python: {option.field}"]
            if option.name in used:
                lines.append(f"      {playlist.name}: {used[option.name]}")
    if playlist and not used:
        lines += ["", f"It isn't known which options {playlist.name} was made with. The next run remembers them"]
    logger.info("\n".join(lines))
    return True
