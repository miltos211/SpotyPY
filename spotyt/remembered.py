"""Remembers which options the songs of a playlist were made with, and notices if a run uses others."""
from contextlib import contextmanager
from dataclasses import dataclass, replace

from spotyt.errors import FileError, SpotytError
from spotyt.locks import locked
from spotyt.log import get_logger
from spotyt.options import GROUPS, OPTIONS, Option, as_text, options_of
from spotyt.presets import preset_texts
from spotyt.recognize import file_key
from spotyt.store import load_tracks, save_tracks

logger = get_logger("options")

# What Pipeline's on_other_options can answer
NEW, SAME, STOP = "new", "same", "stop"

PRESET = "preset"  # where its name is, between the options

@dataclass(frozen=True)
class Change:
    """An option with another value than last time. before and now: as they are written in the command"""
    option: Option
    before: str
    now: str

    def __str__(self):
        return f"{self.option.name}: {self.before} -> {self.now}"

def _file(playlist):
    return playlist.enriched_file.with_name(".options")

def _read_all(path):
    if path.exists():
        try:
            return {name: dict(values) for name, values in load_tracks(str(path)).items()}
        except (FileError, AttributeError, TypeError, ValueError) as e:
            logger.warning(f"Ignoring {path}, it is damaged: {e}")
    return {}

def remembered_options(playlist):
    """{name: text} of the options its songs were made with. Empty if it is unknown"""
    return _read_all(_file(playlist)).get(file_key(playlist.enriched_file.name), {})

def _preset_texts(name):
    """Nothing if it was deleted or can't be read"""
    try:
        return preset_texts(name) if name else {}
    except (ValueError, FileError):
        return {}

def differs_from_preset(playlist, usual):
    """{option: text} of what its songs were made with, if it is neither from its preset nor usual. usual: {option: text}"""
    known = remembered_options(playlist)
    expected = usual | _preset_texts(known.get(PRESET))
    return {option.name: known[option.name] for option in OPTIONS if option.name in known and known[option.name] != expected[option.name]}

def _with_preset(known, preset):
    """known: with the new options. Without a preset the earlier one stays, as long as anything of it is still used"""
    earlier = _preset_texts(known.get(PRESET))
    if preset:
        return known | {PRESET: preset}
    if earlier and not any(known.get(name) == text for name, text in earlier.items()):
        return {name: text for name, text in known.items() if name != PRESET}
    return known

def _remember(playlist, values, preset):
    path = _file(playlist)
    with locked(path, wait=10):
        everything = _read_all(path)
        key = file_key(playlist.enriched_file.name)
        known = _with_preset(everything.get(key, {}) | values, preset)
        if known != everything.get(key):
            save_tracks({**everything, key: known}, str(path))

def _values(settings, options):
    return {option.name: as_text(option, getattr(settings[option.group], option.field)) for option in options}

def _has_songs(playlist):
    return any(not file.name.startswith(".") for file in playlist.songs_folder.rglob("*.mp3"))

def _changes(playlist, settings, options):
    """What isn't remembered was as usual, or as it was before there was an option: there was nothing to choose in the command"""
    usual = _values({group: type(value)() for group, value in settings.items()}, options)
    usual |= {option.name: option.before for option in options if option.before is not None}
    before, now = usual | remembered_options(playlist), _values(settings, options)
    return [Change(option, before[option.name], now[option.name]) for option in options if before[option.name] != now[option.name]]

def _go_back(pipeline, changes):
    """Gives the pipeline the values from before the changes. Its preset isn't used then"""
    pipeline.preset = None
    for group in {change.option.group for change in changes}:
        settings = getattr(pipeline, GROUPS[group])
        setattr(pipeline, GROUPS[group], _with(settings, {change.option: change.before for change in changes if change.option.group == group}))

def _with(settings, texts):
    """texts: {Option: its value as it is written in the command}"""
    try:
        values = {option.field: option.from_text(text) for option, text in texts.items()}
        return settings.changed(**values) if hasattr(settings, "changed") else replace(settings, **values)
    except ValueError as e:
        raise SpotytError(f"The options used before don't work anymore: {e}") from e

def earlier_settings(playlist, group, settings):
    """All that its songs may have been made with: the usual ones, those of versions without options, and the remembered ones"""
    usual, known = type(settings)(), remembered_options(playlist)
    options = options_of(group, lasting=True)
    before = {option: option.before for option in options if option.before is not None}
    return [usual, _with(usual, before), _with(usual, before | {option: known[option.name] for option in options if option.name in known})]

def restore_options(playlist, values, group):
    """values: what remembered_options() was. Only those of the group change"""
    path = _file(playlist)
    with locked(path, wait=10):
        everything = _read_all(path)
        known = everything.setdefault(file_key(playlist.enriched_file.name), {})
        for option in options_of(group):
            known.pop(option.name, None)
            if option.name in values:
                known[option.name] = values[option.name]
        save_tracks(everything, str(path))

def _settings_of(pipeline, groups):
    return {group: getattr(pipeline, GROUPS[group]) for group in groups}

def _put_back(pipeline, settings, preset):
    pipeline.preset = preset
    for group, value in settings.items():
        setattr(pipeline, GROUPS[group], value)

@contextmanager
def lasting_options(pipeline, playlist, *groups, ask=True):
    """
    Remembers the options of these groups for the playlist. If it has songs that were made with others, on_other_options of the
    pipeline decides. With its answer "same" the pipeline has the earlier options until this ends.
    ask: False if all songs get the new ones anyway
    """
    options, before = options_of(*groups, lasting=True), _settings_of(pipeline, groups)
    preset = pipeline.preset
    changes = _changes(playlist, before, options) if ask and _has_songs(playlist) else []
    answer = _decide(pipeline, playlist, changes) if changes else NEW
    try:
        if answer == SAME:
            _go_back(pipeline, changes)
        elif playlist.songs or _has_songs(playlist):  # otherwise nothing was exported yet
            _remember(playlist, _values(before, options), pipeline.preset)
        yield
    finally:
        _put_back(pipeline, before, preset)

@contextmanager
def options_for_update(pipeline, playlist, group, preview=False, also=()):
    """
    Like lasting_options(), if the songs that are there get the new options too: they are remembered once that is done.
    preview: remembers nothing. also: names of options in other groups that matter here. They are asked about, but not remembered
    """
    options, others, preset = options_of(group, lasting=True), [option for option in OPTIONS if option.name in also], pipeline.preset
    mine = _settings_of(pipeline, [group, *(option.group for option in others)])
    changes = _changes(playlist, mine, [*options, *others]) if pipeline.on_other_options and _has_songs(playlist) else []
    same = bool(changes) and _decide(pipeline, playlist, changes) == SAME
    try:
        if same:
            _go_back(pipeline, changes)
        yield
        if not same and not preview:
            _remember(playlist, _values(mine, options), pipeline.preset)
    finally:
        _put_back(pipeline, mine, preset)

def _decide(pipeline, playlist, changes):
    if pipeline.on_other_options is None:
        logger.warning(f"{playlist.name} has songs made with other options ({'; '.join(map(str, changes))}). They stay as they are")
        return NEW
    answer = pipeline.on_other_options(playlist, changes)
    if answer not in (NEW, SAME):
        raise SpotytError("Stopped, nothing was changed")
    return answer
