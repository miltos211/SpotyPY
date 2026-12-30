"""Paths, command-line helpers and logging."""
import argparse
import logging
import os

import pytest
from hypothesis import given, strategies as st

from tests.support.modules import load

paths, cli, log = load("paths"), load("cli"), load("log")


class TestPaths:
    def test_resolve(self, tmp_path, monkeypatch):
        monkeypatch.setenv("HOME", str(tmp_path))
        assert paths.resolve_path("~/x") == tmp_path / "x"
        assert paths.resolve_path("a/../b") == (tmp_path / "b").resolve()
        assert paths.resolve_path("") is None and paths.resolve_path("bad\0path", must_exist=True) is None
        assert paths.resolve_path("missing", must_exist=True) is None
        assert paths.resolve_path("new/dir/file", create_parent=True) and (tmp_path / "new" / "dir").is_dir()

    def test_input_file(self, tmp_path):
        good = tmp_path / "x.JSON"
        good.write_text("{}")
        (tmp_path / "bin.json").write_bytes(b"\xff\xfe\xff")
        assert paths.validate_input_file(good, [".json"]) == (True, good.resolve(), "")
        for bad, reason in [("", "empty"), ("no", "not found"), (tmp_path, "not a file"), ("bin.json", "Cannot read")]:
            valid, path, error = paths.validate_input_file(bad)
            assert (valid, path) == (False, None) and reason in error
        assert "extensions" in paths.validate_input_file(good, [".txt"])[2]

    def test_output_file(self, tmp_path):
        assert paths.validate_output_file("new/x.json")[0] and (tmp_path / "new").is_dir()
        assert list((tmp_path / "new").iterdir()) == [], "the write check must clean up"
        assert not paths.validate_output_file("")[0] and not paths.validate_output_file("/dev/null/x")[0]

    def test_directory(self, tmp_path):
        assert paths.validate_directory("d")[0] and (tmp_path / "d").is_dir()
        (tmp_path / "file").touch()
        for args in [("",), ("file",), ("gone", True, True), ("/dev/null/x",)]:
            assert not paths.validate_directory(*args)[0]

    @pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
    def test_read_only_folder(self, tmp_path):
        locked = tmp_path / "locked"
        locked.mkdir()
        locked.chmod(0o500)
        assert not paths.validate_directory(locked)[0]
        assert not paths.validate_output_file(locked / "x")[0]
        assert not paths.validate_output_file(locked / "sub" / "x")[0]
        locked.chmod(0o700)

    @pytest.mark.parametrize("raw, limit, expected", [
        ("", 255, "unnamed_file"), ("a/b:c", 255, "a_b_c"), (" .x. ", 255, "x"), ("...", 255, "unnamed_file"),
        ("a\nb", 255, "ab"), ("abcdef.mp3", 8, "abcd.mp3"), ("abcdef", 3, "abc")])
    def test_safe_filename(self, raw, limit, expected):
        assert paths.safe_filename(raw, limit) == expected

    @given(st.text())
    def test_property_safe_filename(self, raw):
        assert 0 < len(paths.safe_filename(raw)) <= 255 and not set(paths.safe_filename(raw)) & set('<>:"/\\|?*')

    def test_unique_filename(self, tmp_path, monkeypatch):
        assert paths.get_unique_filename(tmp_path / "a", "mp3") == tmp_path / "a.mp3"
        (tmp_path / "a.mp3").touch()
        assert paths.get_unique_filename(tmp_path / "a", ".mp3") == tmp_path / "a_1.mp3"
        monkeypatch.setattr(paths.Path, "exists", lambda self: True)
        with pytest.raises(RuntimeError):
            paths.get_unique_filename("a")

    def test_validator_collects_errors(self, tmp_path):
        class Log:
            lines = []
            error = debug = lines.append
        (tmp_path / "in.json").write_text("{}")
        with paths.PathValidator(Log()) as check:
            assert check.validate_input("in.json") and check.validate_output("out.json") and check.validate_dir("d")
            assert not check.has_errors()
            check.validate_input("no"), check.validate_output(""), check.validate_dir("")
        assert len(check.get_errors()) == 3 and len(Log.lines) == 6


class TestCli:
    @pytest.mark.parametrize("kind, options", [
        ("general", set()), ("input", {"input"}), ("output", {"output"}), ("threaded", {"threads"}),
        ("io", {"input", "output", "threads"})])
    def test_common_arguments(self, kind, options):
        parser = cli.create_standard_parser("d", "e")
        cli.add_common_arguments(parser, kind)
        assert set(vars(parser.parse_args([]))) == options | {"quiet", "debug"}

    @pytest.mark.parametrize("count, valid", [(-1, False), (0, True), (8, True), (9, False)])
    def test_thread_count(self, count, valid):
        assert cli.validate_thread_count(count)[0] is valid

    def test_prompts(self, answers):
        answers("x", "a")
        assert cli.prompt_user_choice("?", ["a", "b"]) == "a"
        answers("")
        assert cli.prompt_user_choice("?", ["a", "b"], "b") == "b"
        answers("x", "9", "2")
        assert cli.prompt_number_range("?", 1, 3) == 2
        answers("")
        assert cli.prompt_number_range("?", 1, 3, 3) == 3

    @pytest.mark.parametrize("error, success, code", [(None, True, 0), (None, False, 1), (KeyboardInterrupt, True, 1), (ValueError, True, 1)])
    def test_context(self, error, success, code):
        with pytest.raises(SystemExit) as stop:
            with cli.CLIContext("s", argparse.Namespace(quiet=True), log.create_logger) as context:
                context.set_success(success)
                if error:
                    raise error
        assert stop.value.code == code

    def test_script_helpers(self):
        assert cli.setup_script_environment("s", argparse.Namespace()) is None
        logger = cli.setup_script_environment("s", argparse.Namespace(quiet=True), log.create_logger)
        for success, code in [(True, 0), (False, 1)]:
            with pytest.raises(SystemExit) as stop:
                cli.handle_script_exit(logger, success)
            assert stop.value.code == code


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

    @pytest.mark.parametrize("role", ["store", "botguard", "worker", "pool", "ytdlp", "tagger", "artwork", "youtube_auth", "spotify_auth", "spotify_tracks"])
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

    def test_adapter(self, capsys):
        adapter = log.create_logger("adapter")
        adapter.success("done"), adapter.progress(1, 2), adapter.progress(1, 2, "x")
        adapter.debug_log("w", "warn"), adapter.debug_log("i", "?"), log.thread_safe_print("p")
        assert capsys.readouterr().out.splitlines() == [
            "[INFO] ✓ done", "[INFO] Progress: 1/2", "[INFO] [1/2] x", "[WARNING] w", "[INFO] i", "p"]

    def test_adapter_accepts_exc_info(self):
        log.create_logger("adapter").debug("x", exc_info=True)

    def test_adapter_exception_has_a_stack_trace(self, capsys):
        adapter = log.create_logger("adapter")
        try:
            1 / 0
        except ZeroDivisionError:
            adapter.exception("broke")
        assert "[ERROR] broke\nTraceback" in capsys.readouterr().out

    def test_thread_id(self, tmp_path):
        from threading import Thread
        logger = log.setup_logging("threads")
        thread = Thread(target=logger.info, args=("hi",))
        thread.start(), thread.join()
        assert "] [T" in (tmp_path / "logs" / "threads.log").read_text()
