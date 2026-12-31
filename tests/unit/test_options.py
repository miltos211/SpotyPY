"""The list of options: complete, readable, and the same in the command, in Python and in the README."""
import dataclasses
import inspect

import pytest

from spotyt import CoverFinder, Download, Export, Files, Lyrics, Search, Sound, Tags
from tests.support import readme
from tests.support.modules import load

options, command = load("options"), load("cli_options")
CLASSES = {"export": Export, "search": Search, "download": Download, "tags": Tags, "covers": CoverFinder, "lyrics": Lyrics,
           "sound": Sound, "files": Files}


def test_every_setting_is_an_option():
    fields = {(group, name) for group, kind in CLASSES.items() for name in inspect.signature(kind).parameters}
    assert fields == {(option.group, option.field) for option in options.OPTIONS}
    assert len({option.name for option in options.OPTIONS}) == len(options.OPTIONS)
    assert dataclasses.is_dataclass(Search) and options.CLASSES == {group: kind.__name__ for group, kind in CLASSES.items()}


@pytest.mark.parametrize("option", [option for option in options.OPTIONS if option.read], ids=lambda option: option.name)
def test_default_can_be_written(option):
    """What is shown as the default, typed again, gives the default"""
    value = getattr(CLASSES[option.group](), option.field)
    assert option.read(options.as_text(option, value)) == value
    CLASSES[option.group](**{option.field: value})


@pytest.mark.parametrize("name, text, value", [
    ("quality", "192K", "192K"), ("quality", "5", 5), ("speed-limit", "none", None), ("speed-limit", "0.5", 0.5), ("sleep", "0-2.5", (0, 2.5)),
    ("pace", "None", None), ("pauses", "60, 120", (60, 120)), ("pauses", "", ()), ("retry-every", "none", None),
    ("cover-sizes", "original,300", ("original", 300)), ("cover-sources", "youtube", ("youtube",))])
def test_reading(name, text, value):
    option = next(option for option in options.OPTIONS if option.name == name)
    assert option.read(text) == value


def test_equal_numbers_look_equal():
    option = next(option for option in options.OPTIONS if option.name == "length-difference")
    assert options.as_text(option, 5.0) == options.as_text(option, 5) == "5" and options.as_text(option, 2.5) == "2.5"


def test_only_lasting_ones():
    assert [option.name for option in options.options_of("search", lasting=True)] == ["length-difference", "max-length-difference", "explicit", "candidates"]


def test_options_page_is_up_to_date():
    text = readme.PAGE.read_text(encoding="utf-8")
    assert readme.PART.search(text) and text == readme.updated(text), "run python -m tests.support.readme"


def test_changed_covers():
    finder = CoverFinder(sizes=("original",), sources=("youtube",), retries=1, timeout=2, youtube_sizes=(64,))
    changed = finder.changed(sizes=(300,))
    assert (changed.sizes, changed.sources, changed.retries, changed.timeout, changed.youtube_sizes) == ((300,), ("youtube",), 1, 2, (64,))
