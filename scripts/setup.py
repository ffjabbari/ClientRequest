#!/usr/bin/env python3
"""From a fresh clone to ready: a virtual environment with the dependencies, and the tests.
  python3.12 scripts/setup.py          set up
  python3.12 scripts/setup.py --test   set up, then run the tests
Then, once per Mac: apply terraform/clientrequest (work2), run scripts/create-key.py, allow Screen Recording, and start watching.
"""
from __future__ import annotations
import subprocess  # noqa: S404 (fixed argv)
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]


def run(cmd: list[str]) -> None:
    if subprocess.run(cmd, cwd=ROOT, check=False).returncode:  # noqa: S603
        raise SystemExit(f"failed: {' '.join(cmd)}")


def main(argv: list[str]) -> int:
    if sys.platform != "darwin":
        raise SystemExit("ClientRequest runs on macOS (screen capture and text reading use the Mac's own tools).")
    venv = ROOT / ".venv"
    if not venv.exists():
        run([sys.executable, "-m", "venv", str(venv)])
    py = str(venv / "bin" / "python")
    run([py, "-m", "pip", "install", "-q", "-e", ".[dev]"])
    run([py, "-c", "import sys; sys.path.insert(0, 'src'); from clientrequest import service; print('launcher:', service.build_launcher())"])
    run([sys.executable, str(ROOT / "scripts" / "build-listen.py")])  # the listener app (built once; keeps its macOS permissions)
    if "--test" in argv:
        run([py, "-m", "pytest"])
    print("Ready. Next: .venv/bin/python scripts/start-watch.py --check")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
