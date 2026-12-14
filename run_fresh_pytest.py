"""Fresh full-pytest runner for the final verification seal.

Runs every test file (visual regression excluded — it needs RUN_VISUAL=1
and its own server) with a deterministic environment, then prints the
exact passed/failed/skipped counts that get sealed into
docs/FINAL_PRODUCT_VERIFICATION_REPORT.md §F.

Usage:  python run_fresh_pytest.py
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    env = os.environ.copy()
    env.update(
        {
            "PYTHONIOENCODING": "utf-8",
            "AB_LLM_PROVIDER": "none",
        }
    )
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "tests/",
        "--ignore=tests/test_visual.py",
        "-q",
        "--no-header",
    ]
    print("running:", " ".join(cmd), flush=True)
    proc = subprocess.run(cmd, cwd=str(ROOT), env=env)
    print(f"pytest exit code: {proc.returncode}")
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
