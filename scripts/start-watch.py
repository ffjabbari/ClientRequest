#!/usr/bin/env python3
"""Start, stop or check the ClientRequest watcher.
  .venv/bin/python scripts/start-watch.py              start watching in the background (log: ~/Library/Logs/clientrequest.log)
  .venv/bin/python scripts/start-watch.py --stop       stop it
  .venv/bin/python scripts/start-watch.py --status     is it running? the last lines of the log
  .venv/bin/python scripts/start-watch.py --check      can it see the meeting window, read text, and call Bedrock?
  .venv/bin/python scripts/start-watch.py --foreground watch in this terminal (Ctrl-C stops)
  .venv/bin/python scripts/start-watch.py --once FILE.png   draft from one screenshot (for trying it without a meeting)
  .venv/bin/python scripts/start-watch.py --next 840   (for Kiro chat) start watching if needed, wait up to 840 s for the next request(s),
                                                       print only their lines (KIND: time file: request), then exit
  .venv/bin/python scripts/start-watch.py --follow     start watching if needed, then show each request here as it is drafted:
                                                       SQL: <time> <file>: <request>   (Ctrl-C stops showing; the watcher keeps going)
"""
from __future__ import annotations
import os
import signal
import subprocess  # noqa: S404 (fixed argv: this same script)
import sys
import tempfile
import time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
_VENV = ROOT / ".venv" / "bin" / "python"
if _VENV.exists() and Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
    os.execv(str(_VENV), [str(_VENV), str(Path(__file__).resolve()), *sys.argv[1:]])  # use the project's Python (it has the packages)
sys.path.insert(0, str(ROOT / "src"))
from clientrequest import watch  # noqa: E402
PID = watch.STATE / "watch.pid"


def running() -> int | None:
    try:
        pid = int(PID.read_text())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def check(cfg: dict) -> int:
    from clientrequest import bedrock, capture
    wins = capture.windows()
    titled = [w for w in wins if w["title"]]
    print(f"windows on screen: {len(wins)}; with titles: {len(titled)}" + ("" if titled else
          "  <- allow Screen Recording: System Settings, Privacy & Security, Screen Recording, turn on Terminal (or VS Code), then reopen it"))
    win = capture.pick(wins, cfg["windows"])
    print(f"meeting window: {win['app'] + ' - ' + win['title'][:60] if win else 'none open now (open a Meet or Zoom window to test)'}")
    if win:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "t.png"
            ok = capture.snapshot(win["id"], p)
            print(f"snapshot: {'ok' if ok else 'failed'}" + (f"; text read: {len(capture.read_text(p))} characters" if ok else ""))
    try:
        bedrock.model(cfg["check_model"], cfg["aws_profile"], cfg["region"], 5)("Say OK", None)
        print(f"Bedrock ({cfg['aws_profile']}): ok")
    except Exception as exc:  # noqa: BLE001
        print(f"Bedrock ({cfg['aws_profile']}): {str(exc)[:160]}  <- run scripts/create-key.py once")
    return 0


def main(argv: list[str]) -> int:
    cfg = watch.load_config()
    if "--next" in argv:
        if not running():
            real, sys.stdout = sys.stdout, open(os.devnull, "w")  # noqa: SIM115
            try:
                main([])
            finally:
                sys.stdout = real
        # the drafts, plus the watcher's SKIPPED and PROBLEM lines, so nothing fails silently in the chat either
        files = {"feed": ROOT / cfg["output_dir"] / "requests.log", "events": watch.EVENTS}
        posf = watch.STATE / "next.pos"
        import json as _json
        pos = _json.loads(posf.read_text()) if posf.exists() else {}
        for k, f in files.items():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.touch()
            pos.setdefault(k, f.stat().st_size)
        i = argv.index("--next")
        end = time.monotonic() + (int(argv[i + 1]) if len(argv) > i + 1 else 840)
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
                    out += [x for x in new if x.strip() and (k == "feed" or x.startswith(("PROBLEM", "SKIPPED")))]
                    pos[k] = size
            posf.write_text(_json.dumps(pos))
            if out:
                print("\n".join(out), flush=True)
                return 0
            if not running():
                print("PROBLEM: the watcher is not running: start scripts/session.py")
                return 0
            time.sleep(2)
        return 0
    if "--follow" in argv:
        if not running():
            main([])
        feed = ROOT / cfg["output_dir"] / "requests.log"
        feed.touch()
        print(f"Showing new requests (watcher pid {running()}). Type a request in the meeting; Ctrl-C stops showing.", flush=True)
        with feed.open() as f:
            f.seek(0, 2)
            try:
                while True:
                    line = f.readline()
                    if line:
                        print(line.rstrip(), flush=True)
                    else:
                        if not running():
                            print("(the watcher stopped)")
                            return 0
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
        if watch.LOG.exists():
            print("".join(watch.LOG.read_text().splitlines(keepends=True)[-8:]))
        return 0
    if "--stop" in argv:
        pid = running()
        if pid:
            os.kill(pid, signal.SIGTERM)
            for _ in range(40):  # wait for it to finish its current frame, so a new watcher never overlaps it
                try:
                    os.kill(pid, 0)
                    time.sleep(0.5)
                except OSError:
                    break
            print("stopped")
        else:
            print("not running")
        PID.unlink(missing_ok=True)
        return 0
    if "--foreground" in argv:
        watch.STATE.mkdir(exist_ok=True)
        PID.write_text(str(os.getpid()))
        try:
            return watch.run(cfg)
        finally:
            if PID.exists() and PID.read_text().strip() == str(os.getpid()):  # only our own: a newer watcher may have started
                PID.unlink()
    if running():
        print(f"already watching (pid {running()}). Stop with --stop.")
        return 0
    watch.STATE.mkdir(exist_ok=True)
    watch.LOG.parent.mkdir(parents=True, exist_ok=True)
    with watch.LOG.open("a") as logf:
        p = subprocess.Popen([sys.executable, __file__, "--foreground"], stdout=logf, stderr=logf, start_new_session=True, cwd=ROOT)  # noqa: S603
    print(f"watching (pid {p.pid}). Drafts appear in {ROOT / cfg['output_dir']}. Stop with: .venv/bin/python scripts/start-watch.py --stop")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
