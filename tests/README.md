# Tests

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest                    # everything, about a minute
python -m pytest -m "not slow"      # quick run, no real processes
python -m pytest --cov              # with coverage (must stay above 94%)
```

Tests never touch the network, your accounts, `songs/` or `out/`. Each one runs in a temporary folder
with dummy credentials, and a fake `yt-dlp` stands in for the real one. So they can't tell you
whether Spotify or YouTube changed something: try a small real playlist for that.

| Folder | What it checks |
| --- | --- |
| `unit/` | One part at a time |
| `integration/` | Whole steps: resume, Ctrl+C, `kill -9`, `start.sh`, and the full pipeline |
| `fitness/` | The architecture itself |
| `support/` | Test data and fakes. `modules.py` says where each part lives: update it when files move |

## Fitness functions

`test_architecture.py` has strict rules: layers, no import cycles, who may use which library, declared
dependencies, no credentials in git, speed with 10,000 songs.

`test_debt.py` covers what isn't clean yet: long files and functions, complexity, `print()` in library code,
`sys.path` changes, duplicates, unused modules. Today's numbers are in `baseline.toml`. They can go down, never up.

```bash
python -m tests.fitness.ratchet                     # after cleaning up: lower the numbers
python -m tests.fitness.ratchet old.py=new/place.py # after moving a file: take its numbers along
```

## Known bugs

`@pytest.mark.known_bug("...")` marks a test for something that is broken today. It is expected to fail.
Once you fix the bug the test run fails with `XPASS(strict)`: remove the marker and it becomes a normal test.

```bash
python -m pytest -m known_bug       # list them
```
