#!/usr/bin/env python3
"""A ClientRequest session: start it before the client joins, leave it running, read its lines.
  .venv/bin/python scripts/session.py

What it does:
  1. Checks that it can see window titles (Screen Recording), find the meeting window and call Bedrock; says what to fix if not.
  2. Starts the watcher and keeps it running (restarts it within seconds if it ever stops).
  3. Prints one line for everything that happens:
       SQL: <time> <file>: <request>         a draft was written (also PROGRAM: and REACT:)
       OK: / WAIT: / SKIPPED: / PROBLEM:     what the watcher is doing, and anything that needs you
     Problems also pop up as Mac notifications, over Google Meet.
Ctrl-C ends the session and stops the watcher. Run it in Kiro's terminal (Ctrl+`) or any terminal that has Screen Recording permission.
"""
from __future__ import annotations
import os
import signal
import subprocess  # noqa: S404 (fixed argv: this repo's own scripts)
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
_VENV = ROOT / ".venv" / "bin" / "python"
if _VENV.exists() and Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
    os.execv(str(_VENV), [str(_VENV), str(Path(__file__).resolve()), *sys.argv[1:]])  # use the project's Python (it has the packages)
sys.path.insert(0, str(ROOT / "src"))
for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
    os.environ.pop(k, None)
from clientrequest import watch  # noqa: E402
PY, START = sys.executable, str(ROOT / "scripts" / "start-watch.py")


def say(kind: str, text: str) -> None:
    print(f"{kind}: {datetime.now():%Y-%m-%d %H:%M:%S} {text}", flush=True)


def preflight(cfg: dict) -> bool:
    """Only what this terminal can check: Bedrock. The screen is checked by the watcher itself (it runs as its own background program)."""
    from clientrequest import bedrock
    try:
        bedrock.model(cfg["check_model"], cfg["aws_profile"], cfg["region"], 5)("Say OK", None)
        say("OK", f"AWS Bedrock answers (profile {cfg['aws_profile']})")
        return True
    except Exception as exc:  # noqa: BLE001
        say("PROBLEM", f"can't reach AWS Bedrock: {str(exc)[:120]}")
        return False


class Tail:
    """New lines of a file since the session started."""
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        self.pos = path.stat().st_size

    def lines(self) -> list[str]:
        size = self.path.stat().st_size
        if size < self.pos:
            self.pos = 0
        if size == self.pos:
            return []
        with self.path.open() as f:
            f.seek(self.pos)
            text = f.read()
        self.pos = size
        return [x for x in text.splitlines() if x.strip()]


def watcher_pid() -> int | None:
    try:
        pid = int((watch.STATE / "watch.pid").read_text())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def main() -> int:
    from clientrequest import service
    cfg = watch.load_config()
    say("OK", "ClientRequest session starting")
    if not preflight(cfg):
        say("PROBLEM", "the session did not start: fix the line above, then run it again. Once it starts, it keeps running until Ctrl-C")
        watch.notify("ClientRequest: problem", "Session not started: see the terminal")
        return 1
    drafts, events = Tail(ROOT / cfg["output_dir"] / "requests.log"), Tail(watch.EVENTS)
    subprocess.run([PY, START, "--stop"], cwd=ROOT, capture_output=True, check=False)  # an older watcher started another way
    service.start()  # macOS keeps it running (and restarts it) until the session ends
    say("OK", "watcher started as a background service; type requests in the meeting chat. Ctrl-C ends the session")
    stop = {"now": False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))
    quiet_since = time.monotonic()
    try:
        while not stop["now"]:
            for line in events.lines() + drafts.lines():
                print(line, flush=True)
            if watcher_pid():
                quiet_since = time.monotonic()
            elif time.monotonic() - quiet_since > 60:
                say("PROBLEM", "the watcher has not been running for a minute; see ~/Library/Logs/clientrequest.log")
                watch.notify("ClientRequest: problem", "The watcher is not running: see the terminal")
                quiet_since = time.monotonic()
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        service.stop()
        time.sleep(2)
        for line in events.lines() + drafts.lines():
            print(line, flush=True)
        say("OK", "ClientRequest session ended")
    return 0


if __name__ == "__main__":
    sys.exit(main())
