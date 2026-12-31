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
    from clientrequest import bedrock, capture
    good = True
    wins = capture.windows()
    if wins and not any(w["title"] for w in wins):
        app = {"Apple_Terminal": "Terminal", "iTerm.app": "iTerm", "vscode": "Visual Studio Code", "kiro": "Kiro", "WarpTerminal": "Warp"}.get(
            os.environ.get("TERM_PROGRAM", ""), "the app this terminal runs in")
        say("PROBLEM", f"Screen Recording is off for {app}: System Settings, Privacy & Security, Screen & System Audio Recording, "
                       f"turn on {app}, quit it (Cmd-Q), reopen it, and run the session again (or use Kiro's terminal panel, which is allowed)")
        good = False
    else:
        win = capture.pick(wins, cfg["windows"])
        if win:
            with tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / "t.png"
                if capture.snapshot(win["id"], p) and capture.read_text(p):
                    say("OK", f"can see and read {win['app']}: {win['title'][:50]}")
                else:
                    say("PROBLEM", "found the meeting window but couldn't capture or read it")
                    good = False
        else:
            say("WAIT", "no meeting window yet: open Google Meet (or Zoom or Teams); the session keeps looking")
    try:
        bedrock.model(cfg["check_model"], cfg["aws_profile"], cfg["region"], 5)("Say OK", None)
        say("OK", f"AWS Bedrock answers (profile {cfg['aws_profile']})")
    except Exception as exc:  # noqa: BLE001
        say("PROBLEM", f"can't reach AWS Bedrock: {str(exc)[:120]}")
        good = False
    return good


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


def main() -> int:
    cfg = watch.load_config()
    subprocess.run([PY, START, "--stop"], cwd=ROOT, capture_output=True, check=False)  # one watcher only: this session's
    say("OK", "ClientRequest session starting")
    if not preflight(cfg):
        say("PROBLEM", "the session did not start: fix the line(s) above, then run it again. Once it starts, it keeps running until Ctrl-C")
        watch.notify("ClientRequest: problem", "Session not started: see the terminal")
        return 1
    drafts, events = Tail(ROOT / cfg["output_dir"] / "requests.log"), Tail(watch.EVENTS)
    stop = {"now": False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))
    child, restarts = None, []
    try:
        while not stop["now"]:
            if child is None or child.poll() is not None:
                if child is not None:
                    say("PROBLEM", f"the watcher stopped (exit {child.returncode}); restarting it")
                    watch.notify("ClientRequest: problem", "The watcher stopped; restarting it")
                restarts = [t for t in restarts if time.monotonic() - t < 300] + [time.monotonic()]
                if len(restarts) > 5:
                    say("PROBLEM", "the watcher keeps stopping; see ~/Library/Logs/clientrequest.log")
                    watch.notify("ClientRequest: problem", "The watcher keeps stopping: see the terminal")
                    return 1
                with watch.LOG.open("a") as logf:
                    child = subprocess.Popen([PY, START, "--foreground"], cwd=ROOT, stdout=logf, stderr=logf)  # noqa: S603
            for line in events.lines():
                print(line, flush=True)
            for line in drafts.lines():
                print(line, flush=True)
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        if child and child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=20)
            except subprocess.TimeoutExpired:
                child.kill()
        for line in events.lines() + drafts.lines():
            print(line, flush=True)
        say("OK", "ClientRequest session ended")
    return 0


if __name__ == "__main__":
    sys.exit(main())
