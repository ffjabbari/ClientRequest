#!/usr/bin/env python3
"""Kept for the background service launcher and the Kiro chat (--foreground, --next); calls the same program."""
import os
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
_VENV = ROOT / ".venv" / "bin" / "python"
if _VENV.exists() and Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
    os.execv(str(_VENV), [str(_VENV), str(Path(__file__).resolve()), *sys.argv[1:]])  # use the project's Python (it has the packages)
sys.path.insert(0, str(ROOT / "src"))
from clientrequest import cli  # noqa: E402
if __name__ == "__main__":
    sys.exit(cli.main(sys.argv[1:] or [a for a in ["--background"] if a]))
