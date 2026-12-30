"""What only happens on Windows, checked on every system."""
import io

import pytest

from tests.support.modules import load

system = load("system")


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setattr(system, "WINDOWS", True)
    monkeypatch.setattr(system.time, "sleep", lambda seconds: None)


def busy(times):
    calls = []

    def action(value):
        calls.append(value)
        if len(calls) <= times:
            raise PermissionError("in use")
        return value
    return action, calls


def test_waits_until_the_file_is_free(windows):
    action, calls = busy(3)
    assert system.when_free(action, "x") == "x" and len(calls) == 4


def test_gives_up(windows):
    action, calls = busy(99)
    with pytest.raises(PermissionError):
        system.when_free(action, "x")
    assert len(calls) == len(system.PAUSES) + 1


def test_other_systems_do_not_wait(monkeypatch):
    monkeypatch.setattr(system, "WINDOWS", False)
    action, calls = busy(1)
    with pytest.raises(PermissionError):
        system.when_free(action, "x")
    assert calls == ["x"]


def test_all_letters(windows, monkeypatch):
    stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(system.sys, "stdout", stream)
    system.allow_all_letters()
    print("Κουλ 🧪", file=stream, flush=True)
    assert stream.buffer.getvalue().decode("utf-8").strip() == "Κουλ 🧪"
