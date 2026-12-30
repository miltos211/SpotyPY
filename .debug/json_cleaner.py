"""Old place of tools/json_cleaner.py, so that existing commands keep working."""
import runpy
from pathlib import Path

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools" / "json_cleaner.py"), run_name="__main__")
