"""Replay a night file and diff every graded field.  python replay_night0.py <base_url> <night.json>

Thin wrapper around tests/run_night.py (kept for the command used in the team brief)."""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tests"))
from run_night import run  # noqa: E402

if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
    night = sys.argv[2] if len(sys.argv) > 2 else "docs/Night_Watch_Night_0.json"
    _, failed = asyncio.run(run(url.rstrip("/"), night))
    sys.exit(1 if failed else 0)
