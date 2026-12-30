"""Reads the project's own source code for the architecture checks."""
import ast
import functools
import subprocess
from dataclasses import dataclass
from pathlib import Path

from tests.support.modules import ROOT


@dataclass(frozen=True)
class Module:
    path: Path

    @property
    def name(self):
        return self.path.relative_to(ROOT).as_posix()

    @property
    def layer(self):
        """entry (commands users run), tools, cli, pipeline (what `from spotyt import ...` offers), core (other files
        directly in spotyt/), or the library folder, e.g. spotify"""
        parts = self.path.relative_to(ROOT).parts
        if len(parts) == 1:
            return "entry"
        if parts[0] == "spotyt" and parts[1] in ("__init__.py", "pipeline.py"):
            return "pipeline"
        return "tools" if parts[0] in ("tools", ".debug") else "core" if len(parts) == 2 else parts[1]

    @functools.cached_property
    def text(self):
        return self.path.read_text(encoding="utf-8")

    @functools.cached_property
    def tree(self):
        return ast.parse(self.text)

    def calls(self, *names):
        """How often these are called, e.g. "print" or "sys.exit" """
        return sum(isinstance(n, ast.Call) and ast.unparse(n.func) in names for n in ast.walk(self.tree))

    def package(self, level):
        """What the dots in a relative import stand for"""
        parts = import_name(self).split(".")
        up = level - (self.path.name == "__init__.py")
        return ".".join(parts[:len(parts) - up]) if level else ""

    def imports(self):
        """Full names of everything imported, also inside functions"""
        found = set()
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                found |= {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                source = ".".join(filter(None, [self.package(node.level), node.module]))
                found |= {source} | {f"{source}.{alias.name}" for alias in node.names}
        return found

    def functions(self):
        return [n for n in ast.walk(self.tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()


@functools.cache
def modules():
    """Every Python file of the project itself. Includes new files that aren't committed yet"""
    names = set(git("ls-files", "*.py")) | set(git("ls-files", "--others", "--exclude-standard", "*.py"))
    paths = {ROOT / n for n in names if not n.startswith(("tests/", "old_scripts/"))}
    paths |= set((ROOT / ".debug").rglob("*.py"))
    return [Module(p) for p in sorted(paths) if p.exists()]


def library():
    """The part that works without a command line"""
    return [m for m in modules() if m.layer not in ("entry", "tools", "cli")]


def import_name(module):
    """The name others import it by, e.g. spotyt.log"""
    parts = list(module.path.relative_to(ROOT).with_suffix("").parts)
    if parts[0] == ".debug":
        parts = parts[1:]
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


@functools.cache
def import_graph():
    """{module: project modules it imports}"""
    names = {import_name(m) for m in modules()}
    return {import_name(m): {i for i in m.imports() if i in names} for m in modules()}
