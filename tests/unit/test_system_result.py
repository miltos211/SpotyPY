"""The script that decides what the run on another system on GitHub means."""
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / ".github" / "system_result.sh"
pytestmark = pytest.mark.skipif(os.name == "nt", reason="only runs on Ubuntu")


@pytest.mark.parametrize("run, state, code, text", [
    ("7", "completed 1000000065 success", 0, "passed"),
    ("7", "completed 1000000065 failure", 1, "::error"),
    ("7", "completed 1000000065 cancelled", 1, "::error"),
    ("7", "completed 0 cancelled", 0, "::warning"),
    ("7", "completed 0 failure", 0, "::warning"),
    ("7", "queued 0 null", 0, "::warning"),
    ("7", "in_progress 1000000065 null", 1, "No result"),
    ("", "", 1, "No result"),
])
def test_what_the_run_means(tmp_path, run, state, code, text):
    gh = tmp_path / "gh"
    gh.write_text(f'#!/bin/sh\n[ "$1" = run ] && echo "{run}" || echo "{state}"\n')
    gh.chmod(0o755)
    env = {"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", "TRIES": "2", "PAUSE": "0",
           "GITHUB_REPOSITORY": "a/b", "GITHUB_SHA": "abc", "GITHUB_REF_NAME": "v1"}
    result = subprocess.run(["bash", str(SCRIPT), "macos-latest"], env=env, capture_output=True, text=True)
    assert result.returncode == code, result.stdout + result.stderr
    assert text in result.stdout
