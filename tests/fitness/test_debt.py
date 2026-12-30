"""Fitness functions with a ratchet: size, complexity and habits we want to get rid of."""
import ast
from collections import Counter

import pytest
from radon.complexity import cc_visit

from tests.fitness import ratchet
from tests.fitness.code import git, import_graph, import_name, library, modules

MAX_FILE_LINES = 300
MAX_FUNCTION_LINES = 60
MAX_COMPLEXITY = 10


def per_module(measure, source=modules):
    return {m.name: count for m in source() if (count := measure(m))}


def over(limit, value):
    return value if value > limit else 0


def functions(measure):
    return {f"{m.name}::{name}": value for m in modules() for name, value in measure(m) if value}


def long_functions():
    return functions(lambda m: [(f.name, over(MAX_FUNCTION_LINES, f.end_lineno - f.lineno + 1)) for f in m.functions()])


def complex_functions():
    return functions(lambda m: [(b.fullname if hasattr(b, "fullname") else b.name, over(MAX_COMPLEXITY, b.complexity))
                                for b in cc_visit(m.text) if b.letter in "FM"])


def bare_excepts(m):
    return sum(isinstance(n, ast.ExceptHandler) and n.type is None for n in ast.walk(m.tree))


def path_hacks(m):
    return m.calls("sys.path.append", "sys.path.insert")


def duplicate_functions():
    """Top-level functions defined in more than one module"""
    names = Counter(n.name for m in modules() for n in m.tree.body if isinstance(n, ast.FunctionDef))
    return {name: count for name, count in names.items() if count > 1 and name != "main"}


def unused_modules():
    """Library modules that no command, tool or Pipeline reaches"""
    graph = import_graph()
    reached, todo = set(), [import_name(m) for m in modules() if m not in library() or m.layer == "pipeline"]
    while todo:
        name = todo.pop()
        if name not in reached:
            reached.add(name)
            todo += graph.get(name, ())
    return {m.name: 1 for m in library() if m.path.name != "__init__.py" and import_name(m) not in reached}


def hidden_files():
    """Committed files that .gitignore hides, so new neighbours are easily forgotten"""
    return {name: 1 for name in git("ls-files", "-ci", "--exclude-standard")}


RULES = {
    "file_lines": (lambda: per_module(lambda m: over(MAX_FILE_LINES, len(m.text.splitlines()))),
                   f"Keep files under {MAX_FILE_LINES} lines: split by responsibility."),
    "function_lines": (long_functions, f"Keep functions under {MAX_FUNCTION_LINES} lines."),
    "complexity": (complex_functions, f"Keep complexity at {MAX_COMPLEXITY} or below: fewer branches per function."),
    "library_prints": (lambda: per_module(lambda m: m.calls("print"), library), "Library code uses the logger."),
    "script_prints": (lambda: per_module(lambda m: 0 if m in library() else m.calls("print")), "New code uses the logger."),
    "library_prompts": (lambda: per_module(lambda m: m.calls("input"), library), "Only the command line may ask questions."),
    "library_exits": (lambda: per_module(lambda m: m.calls("sys.exit", "exit", "quit"), library), "Raise an error instead."),
    "bare_excepts": (lambda: per_module(bare_excepts), "Name the exception."),
    "path_hacks": (lambda: per_module(path_hacks), "Import from the package instead of changing sys.path."),
    "duplicate_functions": (duplicate_functions, "Share one definition."),
    "unused_modules": (unused_modules, "Delete it or use it."),
    "hidden_files": (hidden_files, "Don't commit files that .gitignore hides."),
}


@pytest.mark.parametrize("rule", RULES)
def test_debt_only_shrinks(rule):
    measure, advice = RULES[rule]
    ratchet.check(rule, measure(), advice)
