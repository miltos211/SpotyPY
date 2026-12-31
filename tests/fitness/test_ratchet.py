"""The ratchet guards everything else, so check that it really catches things."""
import pytest

from tests.fitness import ratchet


def test_compare():
    allowed = {"same": 5, "worse": 5, "better": 5, "gone": 1}
    worse, better = ratchet.compare(allowed, {"same": 5, "worse": 6, "better": 4, "new": 1})
    assert worse == {"worse": "5 -> 6", "new": "0 -> 1"} and better == {"better": "5 -> 4", "gone": "1 -> 0"}


def test_debt_follows_a_moved_file():
    assert ratchet.rename({"r": {"a.py": 1, "a.py::f": 2, "b.py": 3}}, {"a.py": "x/a.py"}) == {
        "r": {"x/a.py": 1, "x/a.py::f": 2, "b.py": 3}}


def test_debt_follows_a_moved_function():
    assert ratchet.rename({"r": {"a.py": 1, "a.py::f": 2, "a.py::g": 3}}, {"a.py::f": "b.py::h"}) == {
        "r": {"a.py": 1, "b.py::h": 2, "a.py::g": 3}}


def test_refuses_to_raise(monkeypatch, tmp_path):
    monkeypatch.setattr(ratchet, "BASELINE", tmp_path / "baseline.toml")
    monkeypatch.setattr("sys.argv", ["ratchet"])
    ratchet.main()
    rules = ratchet.read()
    rules["script_prints"][next(iter(rules["script_prints"]))] -= 1
    ratchet.write(rules)
    before = ratchet.BASELINE.read_text()
    with pytest.raises(SystemExit, match="Refusing"):
        ratchet.main()
    assert ratchet.BASELINE.read_text() == before
