"""
Known debt is stored in baseline.toml. It may shrink but never grow.

After cleaning something up, run:  python -m tests.fitness.ratchet
It lowers the numbers, and refuses to raise any.

After moving a file, name the move so its debt moves along:
    python -m tests.fitness.ratchet old/file.py=new/file.py
This also works for one function: old/file.py::name=new/file.py::name
"""
import sys
import tomllib
from pathlib import Path

BASELINE = Path(__file__).with_name("baseline.toml")


def read():
    return tomllib.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.exists() else {}


def compare(allowed, current):
    """Returns (things that got worse, things that got better)"""
    worse = {k: f"{allowed.get(k, 0)} -> {v}" for k, v in current.items() if v > allowed.get(k, 0)}
    better = {k: f"{v} -> {current.get(k, 0)}" for k, v in allowed.items() if current.get(k, 0) < v}
    return worse, better


def check(rule, current, advice):
    worse, better = compare(read().get(rule, {}), current)
    assert not worse, f"{rule} got worse: {worse}. {advice}"
    assert not better, f"{rule} improved: {better}. Lock it in with: python -m tests.fitness.ratchet"


def write(rules):
    lines = ["# Known debt. Lower it with: python -m tests.fitness.ratchet"]
    for rule, values in rules.items():
        lines += ["", f"[{rule}]"] + [f'"{key}" = {value}' for key, value in sorted(values.items())]
    BASELINE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def rename(rules, moves):
    """Carries debt over to the new name of a file or function"""
    def new_name(key):
        if key in moves:
            return moves[key]
        path, separator, function = key.partition("::")
        return moves.get(path, path) + separator + function
    return {rule: {new_name(key): value for key, value in values.items()} for rule, values in rules.items()}


def main():
    from tests.fitness.test_debt import RULES
    current = {rule: measure() for rule, (measure, _) in RULES.items()}
    if BASELINE.exists():
        old = rename(read(), dict(move.split("=") for move in sys.argv[1:]))
        worse = {rule: w for rule, values in current.items() if (w := compare(old.get(rule, {}), values)[0])}
        if worse:
            sys.exit(f"Refusing to raise the baseline: {worse}")
    write(current)


if __name__ == "__main__":
    main()
