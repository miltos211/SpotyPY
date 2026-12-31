"""The ready-made presets: their values work, and each one is explained."""
import pytest

from spotyt import Pipeline
from tests.support.modules import load

options, command, presets = load("options"), load("cli_options"), load("presets")


@pytest.mark.parametrize("name", presets.READY_MADE)
def test_ready_made(name, tmp_path):
    values = presets.preset_values(name)
    assert presets.ABOUT.keys() == presets.READY_MADE.keys() and Pipeline(tmp_path, preset=name).preset == name
    assert all(option.lasting and options.as_text(option, value) == presets.READY_MADE[name][option.name] for option, value in values.items())
    assert all(command._usual_value(option) != presets.READY_MADE[name][option.name] for option in values), "only what isn't the default"


def test_no_preset():
    assert presets.preset_values(None) == {} and presets.own_presets() == {}
