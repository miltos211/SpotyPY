"""start.sh and resume_download.sh, with stand-ins for the Python steps."""
import json
import os
import pty
import re
import select
import shutil
import subprocess
import sys
import time

import pytest

from tests.conftest import write_executable
from tests.support.modules import MODULES, ROOT, START_SH, TOOLS

pytestmark = pytest.mark.slow

# Acts as `python`: real for -c and for the status of a playlist, otherwise logs the call and writes what the step would write
FAKE_PYTHON = f"""
import json, os, sys, time
args = sys.argv[1:]
if args[0] == "-c":
    sys.exit(int(os.environ.get("NO_PACKAGES", 0)))
if args[0] == "-m":
    args = args[1:]
step, args = os.path.basename(args[0]), args[1:]
if step == {MODULES["command"]!r}:
    step, args = args[0], args[1:]
if step == "status" and args[0] == "1":
    print("[INFO] Successfully fetched 2 playlists\\n[INFO] Name: " + os.environ.get("NAME", "Rock_Classics") + "\\n[INFO] Earlier run: none")
    sys.exit()
if step == "status" and os.environ.get("FAIL") != "status":
    os.environ["PYTHONPATH"] = {str(ROOT)!r}
    os.execv(sys.executable, [sys.executable, "-m", {MODULES["command"]!r}, "status", *args])
with open("steps.log", "a") as f:
    f.write(json.dumps([step, *args]) + "\\n")
if step == os.environ.get("FAIL"):
    print("[ERROR] It failed")
    sys.exit(1)
if step == "list":
    print("[INFO] 1. Rock Classics (3 tracks)\\n[INFO] 2. Jazz (4 tracks)")
if step == "run":
    name = time.strftime("liked_songs_%d-%m-%y") if "--liked-songs" in args else os.environ.get("NAME", "Mix")
    os.makedirs("out", exist_ok=True)
    os.makedirs("songs/" + name, exist_ok=True)
    open("songs/" + name + "/a.mp3", "w").close()
    if "--fresh" in args:
        json.dump([{{"spotify": {{}}}}], open("out/" + name + "-enriched.json", "w"))
sys.exit(json.loads(os.environ.get("EXIT_CODES", "{{}}")).get(step, 0))
"""


@pytest.fixture
def shell(tmp_path, tmp_path_factory, monkeypatch):
    tools = tmp_path_factory.mktemp("bin")
    (tools / "fake.py").write_text(FAKE_PYTHON)
    write_executable(tools / "python", f'exec "{sys.executable}" "{tools}/fake.py" "$@"')
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")
    shutil.copy(START_SH, tmp_path / "start.sh")

    class Shell:
        folder = tmp_path

        def run(self, *args, stdin="n"):
            self.result = subprocess.run(["bash", "start.sh", *args], input=stdin, capture_output=True, text=True)
            return self.steps()

        def steps(self):
            log = tmp_path / "steps.log"
            lines = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
            log.unlink(missing_ok=True)
            self.calls = lines
            return [line[0] for line in lines]

        def earlier_run(self, name, content='[{"spotify": {}}]'):
            (tmp_path / "out").mkdir(exist_ok=True)
            path = tmp_path / "out" / f"{name}-enriched.json"
            path.write_text(content)
            return path

        def terminal(self, *args, reply):
            """Runs with a real terminal and answers the prompts"""
            pid, fd = pty.fork()
            if pid == 0:
                os.execvp("bash", ["bash", "start.sh", *args])
            output, replies, end = "", list(reply), time.time() + 20
            while time.time() < end:
                if not select.select([fd], [], [], 0.2)[0]:
                    continue
                try:
                    chunk = os.read(fd, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                output += chunk.decode(errors="replace")
                if replies and re.search(replies[0][0], output):
                    os.write(fd, replies.pop(0)[1].encode())
            os.waitpid(pid, 0)
            assert not replies, output
            return self.steps()

    return Shell()


def test_full_run(shell, monkeypatch):
    monkeypatch.setenv("NAME", "My_List_Best")
    shell.run("My List: Best?")
    assert shell.calls == [["run", "My List: Best?", "--fresh"]]
    assert shell.result.returncode == 0, shell.result.stderr
    assert "out/My_List_Best-enriched.json" in shell.result.stdout and "songs/My_List_Best\n" in shell.result.stdout
    assert "Pipeline completed successfully" in shell.result.stdout
    assert re.search(r"Total songs downloaded:\s+1", shell.result.stdout)


def test_youtube_playlist_is_opt_in(shell):
    shell.run("Mix", stdin="y")
    assert shell.calls == [["run", "Mix", "--fresh"], ["push", "Mix"]]


@pytest.mark.parametrize("name, playlist", [("Rock_Classics", "Rock_Classics"), ("3", "1")])
def test_number(shell, monkeypatch, name, playlist):
    """After the download the number may mean another playlist. A name that is a number itself would be misread"""
    monkeypatch.setenv("NAME", name)
    shell.run("1", stdin="y")
    assert shell.calls == [["run", "1", "--fresh"], ["push", playlist]]
    assert f"songs/{name}\n" in shell.result.stdout


def test_debug(shell):
    shell.run("--debug", "Mix", stdin="y")
    assert [call[-1] for call in shell.calls] == ["--debug"] * 2


@pytest.mark.parametrize("step, steps", [("status", ["status"]), ("run", ["run"])])
def test_failed_step_stops_the_run(shell, monkeypatch, step, steps):
    monkeypatch.setenv("FAIL", step)
    assert shell.run("Mix", stdin="y") == steps
    assert shell.result.returncode != 0 and "completed successfully" not in shell.result.stdout
    assert "It failed" in shell.result.stdout


def test_failed_push_is_only_a_warning(shell, monkeypatch):
    monkeypatch.setenv("FAIL", "push")
    shell.run("Mix", stdin="y")
    assert shell.result.returncode == 0
    assert "this is optional" in shell.result.stdout and "completed successfully" in shell.result.stdout


def test_missing_packages(shell, monkeypatch):
    monkeypatch.setenv("NO_PACKAGES", "1")
    assert shell.run("Mix") == [] and "Required packages" in shell.result.stdout


def test_no_arguments_shows_playlists(shell):
    shell.run(stdin="Mix\nn")
    assert shell.calls == [["list"], ["run", "Mix", "--fresh"]] and "Rock Classics" in shell.result.stdout


class TestResume:
    def test_resume(self, shell):
        shell.earlier_run("Mix")
        shell.run("Mix", "--resume")
        assert shell.calls == [["run", "Mix"]] and "(1 songs)" in shell.result.stdout

    @pytest.mark.parametrize("flags", [["--fresh"], []], ids=["fresh", "no terminal"])
    def test_fresh(self, shell, flags):
        shell.earlier_run("Mix")
        shell.run("Mix", *flags)
        assert shell.calls == [["run", "Mix", "--fresh"]]

    @pytest.mark.parametrize("content", [None, "{broken"])
    def test_nothing_to_resume(self, shell, content):
        if content:
            shell.earlier_run("Mix", content)
        shell.run("Mix", "--resume")
        assert shell.calls == [["run", "Mix", "--fresh"]] and "No earlier run" in shell.result.stdout

    @pytest.mark.parametrize("reply, flags", [("y", []), ("\n", []), ("n", ["--fresh"])])
    def test_question(self, shell, reply, flags):
        shell.earlier_run("Mix")
        shell.terminal("Mix", reply=[(r"Resume it\?.*: $", reply), (r"YouTube playlist\?.*: $", "n")])
        assert shell.calls == [["run", "Mix", *flags]]


class TestLikedSongs:
    def test_full_run(self, shell):
        shell.run("--liked-songs", "--test-limit", "5", stdin="y")
        (run, push) = shell.calls
        assert run == ["run", "--liked-songs", "--limit", "5", "--fresh"]
        assert push[0] == "push" and re.fullmatch(r"liked_songs_\d\d-\d\d-\d\d", push[1])

    def test_resumes_the_newest_run(self, shell):
        old, new = shell.earlier_run("liked_songs_31-01-25"), shell.earlier_run("liked_songs_02-02-25")
        os.utime(old, (1, 1))
        shell.run("--liked-songs", "--resume", stdin="y")
        assert shell.calls == [["run", "--liked-songs"], ["push", "liked_songs_02-02-25"]]
        assert new.exists()

    def test_test_limit_never_resumes(self, shell):
        shell.earlier_run("liked_songs_01-01-25")
        shell.run("--liked-songs", "--test-limit", "2", "--resume")
        assert shell.calls == [["run", "--liked-songs", "--limit", "2", "--fresh"]]


class TestResumeScript:
    def run(self, shell, monkeypatch, codes, *args):
        monkeypatch.setenv("EXIT_CODES", json.dumps(codes))
        result = subprocess.run([TOOLS / "resume_download.sh", *args], capture_output=True, text=True)
        return result.returncode, shell.steps()

    @pytest.fixture(autouse=True)
    def files(self, tmp_path):
        (tmp_path / "x.json").write_text("[]")
        (tmp_path / "songs").mkdir()

    @pytest.mark.parametrize("sync_code", [0, 1, 2])
    def test_steps(self, shell, monkeypatch, sync_code):
        code, steps = self.run(shell, monkeypatch, {"json_sync_batch.py": sync_code}, "x.json", "songs", "2")
        if sync_code == 2:
            assert (code, steps) == (1, ["json_sync_batch.py"])
        else:
            assert (code, steps) == (sync_code, ["json_sync_batch.py", MODULES["fetch"], "json_sync_batch.py"])
            assert shell.calls[1][-2:] == ["-t", "2"] and "--dry-run" in shell.calls[-1]

    @pytest.mark.parametrize("args", [[], ["x.json"], ["nope.json", "songs"], ["x.json", "nope"]])
    def test_bad_arguments(self, shell, monkeypatch, args):
        assert self.run(shell, monkeypatch, {}, *args) == (1, [])
