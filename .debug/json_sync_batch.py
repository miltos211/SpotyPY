"""Old place of tools/json_sync_batch.py, so that existing commands keep working."""
import runpy
from pathlib import Path

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools" / "json_sync_batch.py"), run_name="__main__")
