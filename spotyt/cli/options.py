"""The options in the command: reading them, explaining them, and asking if a playlist was made with others."""
import argparse
import shlex
import sys
from functools import partial

from spotyt.cli.common import ask_choice
from spotyt.errors import SpotytError
from spotyt.log import get_logger
from spotyt.options import OPTIONS, as_text, options_of
from spotyt.pipeline import KINDS as CLASSES
from spotyt.presets import ABOUT, READY_MADE, check_new_name, delete_preset, own_presets, preset_values, save_preset
from spotyt.remembered import NEW, PRESET, SAME, STOP, differs_from_preset, remembered_options

logger = get_logger("spotyt")

KEEP_TRYING = 3600  # seconds
TITLES = {"export": "Reading Spotify's lists", "search": "Searching videos", "download": "Downloading", "tags": "Tags", "covers": "Covers",
          "lyrics": "Lyrics", "sound": "Volume, silence and talking", "files": "Names and folders"}
LATER = {"tags": "update", "covers": "covers", "lyrics": "lyrics", "sound": "sound", "files": "rename"}  # commands that change songs that are there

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

def add_presets(parser):
    presets = parser.add_argument_group("Presets")
    presets.add_argument("--preset", metavar="NAME", help=f"Several options at once: {', '.join(READY_MADE)}, or one of your own. Options that you "
                         "write as well are used instead of its own. See: spotyt presets")
    presets.add_argument("--save-preset", metavar="NAME", help="Save the options of this command as your own preset, and use it")

def add_answers(parser):
    """For playlists that were made with other options, instead of the question"""
    answers = parser.add_argument_group("If the playlist was made with other options").add_mutually_exclusive_group()
    answers.add_argument("-y", "--yes", action="store_true", help="Don't ask, use the new ones")
    answers.add_argument("--same-options", action="store_true", help="Don't ask, use the ones from last time")

def check_options(parser, args):
    """Returns the parameters for Pipeline. Ends with a message if a value can't be used"""
    typed = {option: vars(args)[option.name] for option in OPTIONS if option.name in args}
    lasting = ["--preset"] * bool(getattr(args, "preset", None)) + [option.flag for option in typed if option.lasting]
    if getattr(args, "same_options", False) and lasting:
        parser.error(f"choose either --same-options or {lasting[0]}")
    try:
        return {**read_options(_all_values(args, typed)), "on_other_options": _answer(args)}
    except (ValueError, SpotytError) as e:
        parser.error(str(e))

def _all_values(args, typed):
    """typed: {Option: value}. Also says in args.to_save what a new preset gets. Raises ValueError"""
    if getattr(args, "keep_trying", False):
        typed = {next(option for option in OPTIONS if option.name == "retry-every"): KEEP_TRYING, **typed}
    values = {**preset_values(getattr(args, "preset", None)), **typed}
    if getattr(args, "save_preset", None):
        check_new_name(args.save_preset)
        args.to_save = values
    return values

def use_preset(args):
    """Saves a new one, if the user wants that. Returns the name for Pipeline. Raises SpotytError"""
    if not getattr(args, "save_preset", None):
        return getattr(args, "preset", None)
    save_preset(args.save_preset, args.to_save)
    logger.info(f"Saved the preset {args.save_preset}. To use it: --preset {shlex.quote(args.save_preset)}")
    return args.save_preset

def read_options(typed):
    """typed: {Option: value}. Returns {group: its settings}"""
    values = {group: {option.field: value for option, value in typed.items() if option.group == group} for group in CLASSES}
    return {group: CLASSES[group](**values[group]) for group in CLASSES}

def _answer(args):
    if getattr(args, "yes", False):
        return lambda playlist, changes: NEW
    if getattr(args, "same_options", False):
        return lambda playlist, changes: SAME
    return partial(ask_about_options if sys.stdin.isatty() else _refuse, preset=getattr(args, "save_preset", None) or getattr(args, "preset", None))

def describe_changes(playlist, changes):
    lines = [f"  {change.option.name}: {change.before} before, {change.now} now" for change in changes]
    preset = remembered_options(playlist).get(PRESET)
    return "\n".join([f"{playlist.name} has songs that were made with other options{f' (preset {preset})' if preset else ''}:", *lines])

def _hint(changes, preset):
    end = f" --preset {shlex.quote(preset)}" if preset else ""
    commands = [f"spotyt {command}{end}" for group, command in LATER.items() if any(change.option.group == group for change in changes)]
    return f" To change those as well, use: {', '.join(commands)}" if commands else ""

def ask_about_options(playlist, changes, preset=None):
    """See on_other_options in Pipeline"""
    question = (f"\n{describe_changes(playlist, changes)}\nNew songs won't match the ones you have.{_hint(changes, preset)} Are you sure?\n"
                "y = yes, use the new ones, s = the same as before, n = stop (y/s/N): ")
    try:
        return {"y": NEW, "s": SAME, "n": STOP}[ask_choice(question, ["y", "s", "n"], "n")]
    except EOFError:
        return STOP

def _refuse(playlist, changes, preset=None):
    logger.warning(f"{describe_changes(playlist, changes)}\nChoose --same-options, or --yes to use the new ones for new songs.{_hint(changes, preset)}")
    return STOP

def show_unusual_options(playlist):
    """Its preset, and what is neither from there nor as usual"""
    preset, others = remembered_options(playlist).get(PRESET), differs_from_preset(playlist, {option.name: _usual_value(option) for option in OPTIONS})
    unusual = [f"preset {preset}"] * bool(preset) + [f"{name} {text}" for name, text in others.items()]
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
    if used.get(PRESET):
        lines += ["", f"{playlist.name} was made with the preset {used[PRESET]}"]
    if playlist and not used:
        lines += ["", f"It isn't known which options {playlist.name} was made with. The next run remembers them"]
    logger.info("\n".join(lines))
    return True

def show_presets(delete=None):
    """delete: the name of an own one that is deleted first. Raises SpotytError"""
    if delete:
        delete_preset(delete)
        logger.info(f"Deleted the preset {delete}. Songs made with it stay as they are")
    lines = ['Use one behind a command, such as: spotyt run "My Playlist" --preset jellyfin']
    for name, texts in [*READY_MADE.items(), *sorted(own_presets().items())]:
        lines += ["", name, f"  {ABOUT.get(name, 'Your own')}", *(f"    {option}: {text}" for option, text in texts.items())]
    lines += ["", "Everything else is as usual, see: spotyt options",
              "To change songs you already have, use it with: " + ", ".join(f"spotyt {command}" for command in LATER.values()),
              "To make your own: spotyt presets --save-preset car --volume file --lyrics off"]
    logger.info("\n".join(lines))
    return True
