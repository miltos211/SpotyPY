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
from tests.support.modules import OLD_TOOLS, SCRIPTS, START_SH, TOOLS

pytestmark = pytest.mark.slow

STEP_OF = {path.name: step for step, path in SCRIPTS.items()}

# Acts as `python`: real for -c, otherwise logs the call and writes what the step would write
FAKE_PYTHON = f"""
import json, os, sys, time
args = sys.argv[1:]
if args[0] == "-c":
    if "import spotipy" in args[1]:
        sys.exit(int(os.environ.get("NO_PACKAGES", 0)))
    os.execv(sys.executable, [sys.executable, *args])
step = {STEP_OF!r}.get(os.path.basename(args[0]), os.path.basename(args[0]))
with open("steps.log", "a") as f:
    f.write(json.dumps([step, *args[1:]]) + "\\n")
if step == os.environ.get("FAIL"):
    sys.exit(1)
target = args[args.index("-o") + 1] if "-o" in args else None
if "--liked-songs" in args:
    name = time.strftime("liked_songs_%d-%m-%y")
    target = f"out/{{name}}/{{name}}.json"
    os.makedirs(os.path.dirname(target), exist_ok=True)
if step == "exporter" and "-l" in args and "--quiet" not in args:
    print("[INFO] Listing 2 playlists\\n[INFO] 1. Rock Classics (3 tracks)\\n[INFO] 2. Jazz (4 tracks)")
elif step in ("exporter", "search") and target:
    json.dump([{{}}, {{}}], open(target, "w"))
elif step == "fetch":
    open(os.path.join(target, "a.mp3"), "w").close()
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

        def earlier_run(self, name, content='[{"a": 1}]'):
            (tmp_path / "out").mkdir(exist_ok=True)
            path = tmp_path / "out" / f"{name}-enriched.json"
            path.write_text(content)
            return path

        def option(self, step, flag):
            call = next(c for c in self.calls if c[0] == step)
            return call[call.index(flag) + 1]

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


ALL = ["exporter", "search", "fetch"]


def test_full_run(shell):
    assert shell.run("My List: Best?") == ALL
    assert shell.result.returncode == 0, shell.result.stderr
    assert shell.option("exporter", "-p") == "My List: Best?"
    assert shell.option("search", "-i") == shell.option("exporter", "-o")
    assert shell.option("fetch", "-i") == shell.option("search", "-o") == "out/My_List_Best-enriched.json"
    assert shell.option("fetch", "-o") == "songs/My_List_Best"
    assert "Pipeline completed successfully" in shell.result.stdout
    assert re.search(r"Total songs downloaded:\s+1", shell.result.stdout)


def test_youtube_playlist_is_opt_in(shell):
    assert shell.run("Mix", stdin="y") == ALL + ["push"]
    assert (shell.option("push", "-t"), shell.option("push", "-p")) == ("Mix", "private")


@pytest.mark.parametrize("flag", [[], ["--debug"]])
def test_log_flag(shell, flag):
    """Normal progress by default, so never --quiet"""
    shell.run(*flag, "Mix")
    assert len(shell.calls) == 3
    assert all([a for a in call if a in ("--debug", "--quiet")] == flag for call in shell.calls)


@pytest.mark.parametrize("step", ALL)
def test_failed_step_stops_the_run(shell, monkeypatch, step):
    monkeypatch.setenv("FAIL", step)
    assert shell.run("Mix") == ALL[:ALL.index(step) + 1]
    assert shell.result.returncode != 0 and "completed successfully" not in shell.result.stdout


def test_failed_push_is_only_a_warning(shell, monkeypatch):
    monkeypatch.setenv("FAIL", "push")
    shell.run("Mix", stdin="y")
    assert shell.result.returncode == 0
    assert "this is optional" in shell.result.stdout and "completed successfully" in shell.result.stdout


def test_missing_packages(shell, monkeypatch):
    monkeypatch.setenv("NO_PACKAGES", "1")
    assert shell.run("Mix") == [] and "Required packages" in shell.result.stdout


@pytest.mark.parametrize("url", ["https://open.spotify.com/playlist/AbC123?si=x", "https://open.spotify.com/playlist/AbC123/"])
def test_url_always_gives_the_same_folder(shell, url):
    shell.run(url)
    assert shell.option("fetch", "-o") == "songs/playlist_AbC123"


def test_index_uses_the_playlist_name(shell):
    shell.run("1")
    assert shell.option("fetch", "-o") == "songs/Rock_Classics"


def test_no_arguments_shows_playlists(shell):
    shell.run(stdin="Mix\nn")
    assert "Rock Classics" in shell.result.stdout


class TestResume:
    def test_resume(self, shell):
        shell.earlier_run("Mix")
        assert shell.run("Mix", "--resume") == ["fetch"]
        assert shell.option("fetch", "-i") == "out/Mix-enriched.json"

    def test_fresh(self, shell):
        shell.earlier_run("Mix")
        assert shell.run("Mix", "--fresh") == ALL

    def test_no_terminal_means_fresh(self, shell):
        shell.earlier_run("Mix")
        assert shell.run("Mix") == ALL

    @pytest.mark.parametrize("content", [None, "{broken"])
    def test_nothing_to_resume(self, shell, content):
        if content:
            shell.earlier_run("Mix", content)
        assert shell.run("Mix", "--resume") == ALL
        assert "No earlier run" in shell.result.stdout

    @pytest.mark.parametrize("reply, steps", [("y", ["fetch"]), ("\n", ["fetch"]), ("n", ALL)])
    def test_question(self, shell, reply, steps):
        shell.earlier_run("Mix")
        assert shell.terminal("Mix", reply=[(r"Resume it\?.*: $", reply), (r"YouTube playlist\?.*: $", "n")]) == steps


class TestLikedSongs:
    def test_full_run(self, shell):
        assert shell.run("--liked-songs", "--test-limit", "5") == ALL
        assert shell.option("exporter", "--test-limit") == "5"
        assert re.fullmatch(r"songs/liked_songs_\d\d-\d\d-\d\d", shell.option("fetch", "-o"))

    def test_resumes_the_newest_run(self, shell):
        old, new = shell.earlier_run("liked_songs_31-01-25"), shell.earlier_run("liked_songs_02-02-25")
        os.utime(old, (1, 1))
        assert shell.run("--liked-songs", "--resume") == ["fetch"]
        assert shell.option("fetch", "-o") == "songs/liked_songs_02-02-25"
        assert new.exists()

    def test_test_limit_never_resumes(self, shell):
        shell.earlier_run("liked_songs_01-01-25")
        assert shell.run("--liked-songs", "--test-limit", "2", "--resume") == ALL


@pytest.mark.parametrize("folder", [TOOLS, OLD_TOOLS], ids=["tools", "old place"], scope="class")
class TestResumeScript:
    def run(self, shell, monkeypatch, codes, *args):
        monkeypatch.setenv("EXIT_CODES", json.dumps(codes))
        result = subprocess.run([self.folder / "resume_download.sh", *args], capture_output=True, text=True)
        return result.returncode, shell.steps()

    @pytest.fixture(autouse=True)
    def files(self, tmp_path, folder):
        self.folder = folder
        (tmp_path / "x.json").write_text("[]")
        (tmp_path / "songs").mkdir()

    @pytest.mark.parametrize("sync_code", [0, 1, 2])
    def test_steps(self, shell, monkeypatch, sync_code):
        code, steps = self.run(shell, monkeypatch, {"json_sync_batch.py": sync_code}, "x.json", "songs", "2")
        if sync_code == 2:
            assert (code, steps) == (1, ["json_sync_batch.py"])
        else:
            assert (code, steps) == (sync_code, ["json_sync_batch.py", "fetch", "json_sync_batch.py"])
            assert shell.option("fetch", "-t") == "2" and "--dry-run" in shell.calls[-1]

    @pytest.mark.parametrize("args", [[], ["x.json"], ["nope.json", "songs"], ["x.json", "nope"]])
    def test_bad_arguments(self, shell, monkeypatch, args):
        assert self.run(shell, monkeypatch, {}, *args) == (1, [])
