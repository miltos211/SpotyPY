"""Saved logins are private."""
import os
import stat
from pathlib import Path

import pytest

from tests.support.modules import ROOT, load

logins = load("logins")


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "home" / ".spotyt" / "youtube.json"


def test_only_the_user_can_read_them(path):
    path.parent.mkdir(parents=True, mode=0o755)
    path.write_text("old")
    path.chmod(0o644)
    logins.save_login(path, "secret")
    assert (path.read_text(), mode(path), mode(path.parent)) == ("secret", 0o600, 0o700)
    assert os.listdir(path.parent) == ["youtube.json"]


def test_folder_of_another_program(tmp_path):
    """Only a new one is made private, the login in it always"""
    theirs, new = tmp_path / "theirs", tmp_path / "new"
    theirs.mkdir()
    theirs.chmod(0o755)
    for folder, expected in ((theirs, 0o755), (new, 0o700)):
        logins.save_login(folder / "youtube.json", "secret")
        assert (mode(folder), mode(folder / "youtube.json")) == (expected, 0o600)


def test_failed_save_keeps_the_old_login(path, monkeypatch):
    logins.save_login(path, "old")
    monkeypatch.setattr(logins.os, "replace", lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        logins.save_login(path, "new")
    assert path.read_text() == "old" and os.listdir(path.parent) == ["youtube.json"]


def test_take_over(path, tmp_path):
    old = tmp_path / ".cache"
    logins.take_over(old, path)
    assert not path.exists()
    old.write_text("first")
    logins.take_over(old, path)
    old.write_text("second")
    logins.take_over(old, path)
    assert path.read_text() == "first" and mode(path) == 0o600


def test_deleted_login_does_not_come_back(path, tmp_path):
    old = tmp_path / ".cache"
    old.write_text("login")
    old.chmod(0o644)
    logins.take_over(old, path)
    assert mode(old) == 0o600
    path.unlink()
    logins.take_over(old, path)
    assert not path.exists()


def test_somebody_elses_login_is_not_used(path, tmp_path, monkeypatch):
    (tmp_path / ".cache").write_text("theirs")
    monkeypatch.setattr(logins.os, "getuid", lambda: -5)
    logins.take_over(tmp_path / ".cache", path)
    assert not path.exists()


def test_unreadable_old_login_is_only_a_warning(path, tmp_path, caplog):
    (tmp_path / ".cache").write_bytes(b"\xff\xfe\xff")
    logins.take_over(tmp_path / ".cache", path)
    assert "earlier login" in caplog.text and not path.exists()


def test_logins_are_not_in_the_project():
    """Checked in the source, because the tests replace the paths"""
    text = (ROOT / "spotyt" / "config.py").read_text(encoding="utf-8")
    assert text.count('= Path.home() / ".spotyt" /') == 3  # and the user's own presets


def test_tests_never_use_the_real_logins():
    for role in ("config", "spotify_auth", "youtube_auth", "presets"):
        for name, value in vars(load(role)).items():
            if name.endswith(("_LOGIN", "PRESETS_FILE")) and isinstance(value, Path):
                assert Path.home() / ".spotyt" not in value.parents and ROOT not in value.parents, name
