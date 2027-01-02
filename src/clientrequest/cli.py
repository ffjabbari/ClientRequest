"""ClientRequest, one program (iteration.001). scripts/clientrequest.py, scripts/session.py and scripts/start-watch.py all call main().
  python3 scripts/clientrequest.py              a client session: checks, starts the watcher, opens the UI, prints one line per event,
                                                and takes commands typed here (. sql, . use PostgreSQL, .., @ notes, @@, . help)
  python3 scripts/clientrequest.py ui           only the UI (rules, commands, drafts), without starting a session
  python3 scripts/clientrequest.py --status | --stop | --check | --once FILE.png | --follow | --next 840
  (internal) --foreground runs the watcher itself; --background starts it as a macOS background service
"""
from __future__ import annotations
import json
import os
import signal
import subprocess  # noqa: S404 (fixed argv: open)
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from clientrequest import commands, engine, watch

ROOT = watch.ROOT
PID = watch.STATE / "watch.pid"
for _k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
    os.environ.pop(_k, None)  # dead keys in a shell profile would override the AWS profile


def say(kind: str, text: str) -> None:
    print(f"{kind}: {datetime.now():%Y-%m-%d %H:%M:%S} {text}", flush=True)


def running() -> int | None:
    try:
        pid = int(PID.read_text())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


class Tail:
    """New lines of a file since this program started."""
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


def store(cfg: dict):
    from clientrequest import rules as R
    try:
        s = R.SSMStore(cfg["aws_profile"], cfg["region"], cfg.get("rules_prefix", R.PREFIX))
        s.load()
        return s
    except Exception as exc:  # noqa: BLE001
        say("PROBLEM", f"can't reach the rules in SSM ({str(exc)[:80]}); the UI shows the built-in defaults")
        return R.MemoryStore()


def bedrock_ok(cfg: dict) -> bool:
    from clientrequest import bedrock
    try:
        bedrock.model(cfg["check_model"], cfg["aws_profile"], cfg["region"], 5)("Say OK", None)
        say("OK", f"AWS Bedrock answers (profile {cfg['aws_profile']})")
        return True
    except Exception as exc:  # noqa: BLE001
        say("PROBLEM", f"can't reach AWS Bedrock: {str(exc)[:120]}")
        return False


def start_ui(cfg: dict, open_browser: bool = True):
    from clientrequest import ui
    try:
        srv, link = ui.serve(cfg, store(cfg))
    except OSError:
        srv, link = ui.serve(cfg, store(cfg), port=0)  # the usual port is taken: any free one
    say("OK", f"ClientRequest UI: {link}")
    if open_browser:
        subprocess.run(["/usr/bin/open", link], check=False, capture_output=True)  # noqa: S603
    return srv


def read_terminal() -> None:
    """Commands typed in the session terminal go to the engine; anything else gets a hint."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        if commands.parse(line, bare=True) or line.startswith((".", ":", "@")):
            engine.send(line, "terminal")  # the watcher decides: it always runs the newest code, even in a session started earlier
        else:
            say("RULE", "commands start with . .. @ or @@ (type . help)")


def session(cfg: dict) -> int:
    from clientrequest import service
    say("OK", "ClientRequest session starting")
    if not bedrock_ok(cfg):
        say("PROBLEM", "the session did not start: fix the line above, then run it again. Once it starts, it keeps running until Ctrl-C")
        watch.notify("ClientRequest: problem", "Session not started: see the terminal")
        return 1
    drafts, events = Tail(ROOT / cfg["output_dir"] / "requests.log"), Tail(watch.EVENTS)
    watch.STATE.mkdir(exist_ok=True)
    (watch.STATE / "session.json").write_text(datetime.now().isoformat(timespec="seconds"))  # one answers folder (Annn) per session
    stop_other()
    service.start()  # macOS keeps the watcher running (and restarts it) until the session ends
    say("OK", "watcher started as a background service. Type commands here (. help), or use the UI. Ctrl-C ends the session")
    start_ui(cfg)
    if sys.stdin and sys.stdin.isatty():
        threading.Thread(target=read_terminal, daemon=True).start()
    stop = {"now": False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))
    quiet_since = time.monotonic()
    try:
        while not stop["now"]:
            for line in events.lines() + drafts.lines():
                print(line, flush=True)
            if running():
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


def stop_other() -> None:
    """Stop a watcher started another way (an older session, --background, --foreground)."""
    from clientrequest import service
    service.stop()
    pid = running()
    if pid:
        os.kill(pid, signal.SIGTERM)
        for _ in range(40):
            try:
                os.kill(pid, 0)
                time.sleep(0.5)
            except OSError:
                break
    PID.unlink(missing_ok=True)


def check(cfg: dict) -> int:
    from clientrequest import capture
    print(f"screen permission for this program: {'yes' if capture.allowed() else 'no (the session asks for it)'}")
    wins = capture.windows()
    for src in ("meet", "notes", "doc", "captions"):
        win = capture.pick(wins, cfg["sources"][src], min_area=20_000 if src == "captions" else 200_000)
        print(f"{src} window: {win['app'] + ' - ' + win['title'][:60] if win else 'none open now'}")
        if win and src == "meet":
            with tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / "t.png"
                ok = capture.snapshot(win["id"], p)
                print(f"  snapshot: {'ok' if ok else 'failed'}" + (f"; text read: {len(capture.read_text(p))} characters" if ok else ""))
    caps = [w for w in wins if "caption" in (w["app"] + " " + w["title"]).lower()]
    if caps:
        print("windows with 'caption' in their name: " + "; ".join(f"{w['app']} - {w['title']} ({w['area']} px)" for w in caps))
    bedrock_ok(cfg)
    print(f"rules: {', '.join(sorted(store(cfg).load()))}")
    return 0


def next_lines(cfg: dict, seconds: int) -> int:
    """For the Kiro chat: wait for new draft lines (and RULE, PENDING, SKIPPED, PROBLEM lines), print them, exit."""
    if not running():
        say("PROBLEM", "the watcher is not running: start a session (python3 scripts/clientrequest.py)")
        return 0
    files = {"feed": ROOT / cfg["output_dir"] / "requests.log", "events": watch.EVENTS}
    posf = watch.STATE / "next.pos"
    pos = json.loads(posf.read_text()) if posf.exists() else {}
    for k, f in files.items():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.touch()
        pos.setdefault(k, f.stat().st_size)
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        out = []
        for k, f in files.items():
            size = f.stat().st_size
            if size < pos[k]:
                pos[k] = 0
            if size > pos[k]:
                with f.open() as fh:
                    fh.seek(pos[k])
                    new = fh.read().splitlines()
                out += [x for x in new if x.strip() and (k == "feed" or x.startswith(("PROBLEM", "SKIPPED", "RULE", "PENDING", "NOTE", "DOC", "ANSWER")))]
                pos[k] = size
        posf.write_text(json.dumps(pos))
        if out:
            print("\n".join(out), flush=True)
            return 0
        if not running():
            say("PROBLEM", "the watcher stopped: start a session (python3 scripts/clientrequest.py)")
            return 0
        time.sleep(2)
    return 0


def main(argv: list[str]) -> int:  # noqa: C901 - one place for every way to start it
    cfg = watch.load_config()
    if "--foreground" in argv:
        watch.STATE.mkdir(exist_ok=True)
        PID.write_text(str(os.getpid()))
        try:
            return watch.run(cfg)
        finally:
            if PID.exists() and PID.read_text().strip() == str(os.getpid()):
                PID.unlink()
    if "--background" in argv:
        from clientrequest import service
        service.start()
        print(f"watching (background service). Drafts appear in {ROOT / cfg['output_dir']}. Stop with: python3 scripts/clientrequest.py --stop")
        return 0
    if "--next" in argv:
        i = argv.index("--next")
        return next_lines(cfg, int(argv[i + 1]) if len(argv) > i + 1 else 840)
    if "--follow" in argv:
        t = Tail(ROOT / cfg["output_dir"] / "requests.log")
        try:
            while True:
                for line in t.lines():
                    print(line, flush=True)
                time.sleep(1)
        except KeyboardInterrupt:
            return 0
    if "--check" in argv:
        return check(cfg)
    if "--once" in argv:
        return watch.run(cfg, Path(argv[argv.index("--once") + 1]).resolve())
    if "--status" in argv:
        pid = running()
        print(f"watcher: {'running (pid ' + str(pid) + ')' if pid else 'not running'}")
        if engine.STATE_FILE.exists():
            st = json.loads(engine.STATE_FILE.read_text())
            print(f"mode {st.get('mode')}; inputs {', '.join(st.get('sources', []))}; defaults {', '.join(st.get('defaults', []))}")
        if watch.LOG.exists():
            print("".join(watch.LOG.read_text().splitlines(keepends=True)[-8:]))
        return 0
    if "--stop" in argv:
        stop_other()
        print("stopped")
        return 0
    if argv[:1] == ["ui"]:
        start_ui(cfg)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return 0
    if argv and argv[0] not in ("session",):
        print(__doc__)
        return 2
    return session(cfg)
