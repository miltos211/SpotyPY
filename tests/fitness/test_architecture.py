"""Fitness functions without exceptions: rules the code already follows and must keep following."""
import re
import subprocess
import sys
import time
import tomllib

import pytest

from tests.fitness.code import git, import_graph, import_name, library, modules
from tests.support.data import entry
from tests.support.modules import IMPORT_PATHS, MODULES, ROOT, load

# Which library folders each one may use
ALLOWED = {"core": set(), "spotify": {"core"}, "audio": {"core"}, "youtube": {"core"}, "download": {"core", "audio"},
           "pipeline": {"core", "spotify", "audio", "youtube", "download"}}

# Outside libraries and the only places that may use them
OWNERS = {
    "spotipy": {"spotify"},
    "googleapiclient": {"youtube"},
    "google_auth_oauthlib": {"youtube"},
    "ytmusicapi": {"youtube"},
    "mutagen": {"audio"},
    "requests": {"audio"},
}

# Import name -> name in requirements.txt
PACKAGE_NAMES = {"dotenv": "python-dotenv", "googleapiclient": "google-api-python-client",
                 "google_auth_oauthlib": "google-auth-oauthlib", "google": "google-auth-oauthlib"}


def test_finds_the_code():
    """Guards the other checks: they would all pass on an empty list"""
    assert len(modules()) >= 20 and ALLOWED.keys() == {m.layer for m in library()}
    assert {import_name(m) for m in modules()} >= set(MODULES.values())


@pytest.mark.parametrize("module", library(), ids=lambda m: m.name)
def test_layers(module):
    """The library never depends on scripts or the command line, and its parts only on core. Downloading also uses audio, never the other way round"""
    layers = {import_name(m): m.layer for m in modules()}
    used = {layers[name] for name in import_graph()[import_name(module)]} - {module.layer}
    assert used <= ALLOWED[module.layer]


def test_pipeline_is_loaded_when_used():
    """Importing one part doesn't load the others and their outside libraries"""
    code = "import sys, spotyt.store; print('spotyt.pipeline' in sys.modules, 'spotipy' in sys.modules); from spotyt import Pipeline"
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True, capture_output=True, text=True)
    assert result.stdout.split() == ["False", "False"]


def test_the_command_starts_without_network_libraries():
    """They take most of the start time, and are loaded when a step needs them"""
    code = f"import sys, spotyt.cli.main; print([name for name in {[*OWNERS, 'google']} if name in sys.modules])"
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True, capture_output=True, text=True)
    assert result.stdout.strip() == "['mutagen']"


def test_no_import_cycles():
    graph, done = import_graph(), set()

    def visit(name, trail):
        assert name not in trail, f"import cycle: {' -> '.join([*trail, name])}"
        if name not in done:
            for other in graph[name]:
                visit(other, [*trail, name])
            done.add(name)

    for name in graph:
        visit(name, [])


@pytest.mark.parametrize("module", modules(), ids=lambda m: m.name)
def test_outside_libraries_stay_in_their_corner(module):
    for name in {i.split(".")[0] for i in module.imports()} & OWNERS.keys():
        assert module.layer in OWNERS[name], f"{name} may only be used in {OWNERS[name]}"


def test_every_dependency_is_declared():
    declared = {re.split(r"[\[<>=~! ]", line)[0].lower() for line in (ROOT / "requirements.txt").read_text().splitlines()
                if line and not line.startswith("#")}
    own = {name.split(".")[0] for name in import_graph()}
    used = {i.split(".")[0] for m in modules() for i in m.imports()} - set(sys.stdlib_module_names) - own
    assert {PACKAGE_NAMES.get(name, name) for name in used} <= declared


def test_the_command_is_installed():
    """pip install -e . reads the same requirements.txt, and spotyt starts the right function"""
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())
    module, function = config["project"]["scripts"]["spotyt"].split(":")
    assert module == MODULES["command"] and callable(getattr(load("command"), function))
    assert config["tool"]["setuptools"]["dynamic"]["dependencies"] == {"file": ["requirements.txt"]}


def test_only_the_downloader_runs_ytdlp():
    assert [m.name for m in modules() if '"yt-dlp"' in m.text] == ["spotyt/download/ytdlp.py"]


def test_no_shell_commands():
    for module in modules():
        assert "shell=True" not in module.text and not module.calls("os.system", "os.popen", "eval", "exec")


def test_no_credentials_in_git():
    names = git("ls-files", "--cached", "--others", "--exclude-standard")
    risky = re.compile(r"(^|/)(\.env.*|.*\.pickle|oauth\.json|browser\.json|headers_auth\.json|client_secret.*|\.cache.*)$")
    assert [n for n in names if risky.search(n)] == []
    secret = re.compile(r"AIza[\w-]{35}|GOCSPX-[\w-]{20,}|ya29\.[\w-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY|"
                        r"CLIENT_(?:ID|SECRET)\s*=\s*['\"]?[0-9a-f]{32}")
    for name in names:
        path = ROOT / name
        if path.is_file():
            assert not secret.search(path.read_text(encoding="utf-8", errors="ignore")), f"possible secret in {name}"


def test_credential_files_are_ignored():
    for name in [".env", "oauth.json", "token.pickle", "headers_auth.json", "client_secret.json", ".cache"]:
        result = subprocess.run(["git", "check-ignore", "-q", "--no-index", name], cwd=ROOT)
        assert result.returncode == 0, f"{name} could be committed by accident"


def test_line_limit_of_new_test_code():
    """Tests are code too"""
    for path in (ROOT / "tests").rglob("*.py"):
        assert len(path.read_text(encoding="utf-8").splitlines()) <= 400, path


def test_import_has_no_side_effects(tmp_path):
    code = f"import sys; sys.path[:0] = {[str(p) for p in IMPORT_PATHS]!r}; import {', '.join(MODULES.values())}"
    result = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, check=True, capture_output=True, text=True)
    assert result.stdout + result.stderr == ""
    assert list(tmp_path.iterdir()) == []


def test_python_version_is_supported():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert config["tool"]["pytest"]["ini_options"]["testpaths"] == ["tests"]
    assert sys.version_info >= (3, 11), "yt-dlp needs Python 3.11 or newer"


@pytest.fixture(scope="module")
def library_of_10000():
    return [entry(n, name=f"Song {n % 3000}", artists=[f"Artist {n % 700}"]) for n in range(10_000)]


class TestSpeed:
    """Generous limits: they catch work that grows with the square of the playlist, not slow computers"""
    def timed(self, action):
        start = time.perf_counter()
        action()
        return time.perf_counter() - start

    def test_naming(self, library_of_10000):
        assert self.timed(lambda: load("filenames").assign_filenames(library_of_10000)) < 2

    def test_saving(self, library_of_10000, tmp_path):
        """Runs after every download"""
        assert self.timed(lambda: load("store").save_tracks(library_of_10000, str(tmp_path / "x.json"))) < 3

    def test_startup(self, tmp_path):
        assert self.timed(lambda: subprocess.run([sys.executable, "-m", MODULES["command"], "--help"], cwd=ROOT, capture_output=True, check=True)) < 10
