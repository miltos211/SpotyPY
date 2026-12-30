"""Settings and logging."""
import logging
import os

import pytest

from tests.support.modules import load

log = load("log")


class TestConfig:
    def test_env_of_the_current_folder_wins(self, tmp_path, monkeypatch):
        config = load("config")
        (tmp_path / "project.env").write_text("SPOTYT_A=project\nSPOTYT_B=project\nSPOTYT_C=project\n")
        (tmp_path / ".env").write_text("SPOTYT_A=here\nSPOTYT_B=here\n")
        (tmp_path / "sub").mkdir()
        monkeypatch.chdir(tmp_path / "sub")
        monkeypatch.setattr(config, "ENV_FILE", tmp_path / "project.env")
        for name, value in [("A", "shell"), ("B", ""), ("C", "")]:
            monkeypatch.setenv(f"SPOTYT_{name}", value)
            if not value:
                monkeypatch.delenv(f"SPOTYT_{name}")
        config.load_env()
        assert [os.environ[f"SPOTYT_{name}"] for name in "ABC"] == ["shell", "here", "project"]


class TestLogging:
    @pytest.mark.parametrize("level, quiet, on_screen", [
        ("DEBUG", False, "DIWE"), ("INFO", False, "IWE"), ("INFO", True, "WE"), ("DEBUG", True, "WE")])
    def test_console_and_file(self, capsys, tmp_path, level, quiet, on_screen):
        logger = log.setup_logging("demo", level, quiet)
        for name, letter in [("debug", "D"), ("info", "I"), ("warning", "W"), ("error", "E")]:
            getattr(logger, name)(f"<{letter}>")
        shown = capsys.readouterr().out
        assert "".join(c for c in "DIWE" if f"<{c}>" in shown) == on_screen
        written = (tmp_path / "logs" / "demo.log").read_text()
        assert "".join(c for c in "DIWE" if f"<{c}>" in written) == ("DIWE" if level == "DEBUG" else "IWE")
        assert "[MAIN]" in written

    def test_setup_twice_does_not_duplicate(self, capsys):
        log.setup_logging("twice")
        log.setup_logging("twice").info("once")
        assert capsys.readouterr().out.count("once") == 1

    @pytest.mark.parametrize("role", ["store", "botguard", "worker", "pool", "music", "matching", "ytdlp", "tagger", "artwork", "youtube_auth", "spotify_auth", "spotify_tracks"])
    @pytest.mark.parametrize("level, quiet, on_screen", [
        ("DEBUG", False, "DIWE"), ("INFO", False, "IWE"), ("INFO", True, "WE")])
    def test_library_follows_the_main_script(self, capsys, tmp_path, role, level, quiet, on_screen):
        """Its loggers already exist when the script starts logging"""
        library = load(role).logger
        log.setup_logging("main", level, quiet)
        for name, letter in [("debug", "D"), ("info", "I"), ("warning", "W"), ("error", "E")]:
            getattr(library, name)(f"<{letter}>")
        shown = capsys.readouterr().out
        assert "".join(c for c in "DIWE" if f"<{c}>" in shown) == on_screen
        assert [f.name for f in (tmp_path / "logs").iterdir()] == ["main.log"]
        name = library.name.removeprefix("spotyt.")
        assert f"[ERROR] [MAIN] {name}: <E>" in (tmp_path / "logs" / "main.log").read_text()

    def test_silent_until_a_script_sets_it_up(self, capsys, tmp_path):
        log.get_logger("early").error("x")
        assert capsys.readouterr() == ("", "") and list(tmp_path.iterdir()) == []

    def test_new_loggers_inherit_settings(self):
        log.setup_logging("main", "DEBUG", True)
        assert log.get_logger("brand-new").getEffectiveLevel() == logging.DEBUG
        assert log.get_logger().name == "spotyt.test_utils"

    def test_thread_id(self, tmp_path):
        from threading import Thread
        logger = log.setup_logging("threads")
        thread = Thread(target=logger.info, args=("hi",))
        thread.start(), thread.join()
        assert "] [T" in (tmp_path / "logs" / "threads.log").read_text()
