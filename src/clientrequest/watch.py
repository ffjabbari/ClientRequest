"""The watcher: every few seconds, a snapshot of the meeting window, its text, and (only when a new request is on screen) a first draft
written into Output/. One function, handle(), does the work for both the live loop and a single image (`--once`), so tests run it directly."""
from __future__ import annotations
import json
import signal
import subprocess  # noqa: S404 (fixed argv: osascript)
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from clientrequest import agent, detect, output

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / ".clientrequest"
LOG = Path.home() / "Library" / "Logs" / "clientrequest.log"


def log(line: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {line}\n")


EVENTS = STATE / "events.log"
_last_said: dict[str, float] = {}


def event(kind: str, text: str, alert: bool = False, every: float = 300) -> None:
    """A health line for the session script and the Kiro chat (OK, WAIT, SKIPPED, PROBLEM), and a Mac notification if `alert`.
    The same kind of message is repeated at most every `every` seconds, so a lasting problem doesn't flood the screen."""
    key = f"{kind}:{text[:40]}"
    if time.monotonic() - _last_said.get(key, -1e9) < every:
        return
    _last_said[key] = time.monotonic()
    log(f"{kind}: {text}")
    EVENTS.parent.mkdir(parents=True, exist_ok=True)
    with EVENTS.open("a") as f:
        f.write(f"{kind}: {datetime.now():%Y-%m-%d %H:%M:%S} {text}\n")
    if alert:
        notify(f"ClientRequest: {kind.lower()}", text)


def notify(title: str, text: str) -> None:
    subprocess.run(["/usr/bin/osascript", "-e", f"display notification {json.dumps(text)} with title {json.dumps(title)}"], check=False, capture_output=True)  # noqa: S603


def open_in_editor(editor: str, path: Path) -> None:
    """Show the new draft at once, as a tab in the editor window in front (Kiro or VS Code); the window's folder is not changed."""
    if editor and Path(editor).exists():
        subprocess.run([editor, "--reuse-window", str(path)], check=False, capture_output=True, timeout=20)  # noqa: S603 (a tab in the current window)


def load_config(path: Path = ROOT / "config.json") -> dict:
    return json.loads(path.read_text())


@dataclass
class Brain:
    """What the watcher remembers: the screen's steadiness and the requests already drafted (kept across restarts)."""
    out: Path
    check: Any                      # (prompt, image) -> text: the fast model
    write: Any                      # (prompt, image) -> text: the drafting model
    same_ratio: float = 0.85
    done_file: Path = STATE / "requests.json"
    done: list = field(default_factory=list)

    def __post_init__(self):
        if self.done_file.exists():
            self.done = json.loads(self.done_file.read_text())

    def remember(self, request: str) -> None:
        self.done = (self.done + [request])[-200:]
        self.done_file.parent.mkdir(parents=True, exist_ok=True)
        self.done_file.write_text(json.dumps(self.done))


def feed(out: Path, kind: str, when: datetime, vpath: Path, request: str) -> str:
    """One line per draft in Output/requests.log: "SQL: 2026-12-30 11:18:41 Output/History/V005/SQL.sql: the request"."""
    rel = vpath.relative_to(out.parent) if out.parent in vpath.parents else vpath
    line = f"{kind.upper()}: {when:%Y-%m-%d %H:%M:%S} {rel}: {' '.join(request.split())}"
    with (out / "requests.log").open("a") as f:
        f.write(line + "\n")
    return line


def handle(brain: Brain, text: str, image: bytes | None, now: datetime | None = None, force: bool = False, fresh: str = "", chat: str | None = None) -> dict:
    """One steady screen: is it a new request? If so, draft it and save it. Returns what happened (for the log and tests)."""
    if chat:
        if detect.seen_before(chat, brain.done, brain.same_ratio):
            return {"result": "already drafted"}
        fresh = chat  # the newest chat message is the request candidate
    kind = detect.guess(fresh) if fresh.strip() else detect.guess(text)
    if not kind and not force:
        return {"result": "no request words"}
    found = agent.check(text, brain.check, fresh)
    if not found:
        return {"result": "not a request"}
    if chat:
        found["request_text"] = chat  # the client's own words, the whole newest message (the model only decided the kind)
    if detect.seen_before(found["request_text"], brain.done, brain.same_ratio):
        return {"result": "already drafted", "kind": found["kind"]}
    d = agent.draft(found["kind"], text, image, brain.write, found["request_text"])
    version = output.next_version(brain.out)
    vpath, latest = output.save(brain.out, found["kind"], version, agent.render(found["kind"], d, version, now or datetime.now()))
    brain.remember(found["request_text"])
    feed(brain.out, found["kind"], now or datetime.now(), vpath, found["request_text"])
    return {"result": "drafted", "kind": found["kind"], "version": version, "file": str(latest), "history": str(vpath), "title": d["title"]}


def run(cfg: dict, once_image: Path | None = None) -> int:  # noqa: C901 - the loop and its guards read best in one place
    from clientrequest import bedrock, capture
    out = ROOT / cfg["output_dir"]
    brain = Brain(out, bedrock.model(cfg["check_model"], cfg["aws_profile"], cfg["region"], 600),
                  bedrock.model(cfg["draft_model"], cfg["aws_profile"], cfg["region"]), cfg["same_request_ratio"])
    if once_image:
        r = handle(brain, capture.read_text(once_image), once_image.read_bytes(), force=True)
        log(f"once {once_image.name}: {r}")
        print(json.dumps(r, indent=1))
        return 0
    steady = detect.Steady(cfg["stable_snapshots"], cfg["min_text_chars"])
    stop = {"now": False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))
    if not capture.allowed():
        # macOS needs Fred's yes once. Show its prompt and the Settings page, then stop: the background service starts the watcher
        # again in a few seconds, and a new start sees the permission (a running program would not).
        marker = STATE / "asked-permission"
        if not marker.exists() or time.time() - marker.stat().st_mtime > 300:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.touch()
            capture.ask_permission()
            event("PROBLEM", "one-time step: in the Settings window that just opened, turn on ClientRequest (Screen & System Audio Recording); "
                             "it continues by itself", alert=True, every=0)
        time.sleep(15)
        return 3
    event("OK", "watching started; looking for a Meet, Zoom or Teams meeting window", alert=True, every=0)
    missing_since, seen_window, failures = None, None, 0
    with tempfile.TemporaryDirectory() as tmp:
        shot = Path(tmp) / "screen.png"
        while not stop["now"]:
            try:
                wins = capture.windows()
                if wins and not any(w["title"] for w in wins):
                    event("PROBLEM", "can't read window titles: allow Screen Recording for this app (System Settings, Privacy & Security)", alert=True)
                win = capture.pick(wins, cfg["windows"])
                if not win:
                    missing_since = missing_since or time.monotonic()
                    if time.monotonic() - missing_since > 30:
                        event("WAIT", "no meeting window: open Google Meet (or Zoom or Teams) in front", alert=bool(seen_window), every=600)
                        seen_window = None
                    time.sleep(cfg["interval_seconds"])
                    continue
                missing_since = None
                if seen_window != win["title"]:
                    seen_window = win["title"]
                    event("OK", f"watching {win['app']}: {win['title'][:50]}", alert=True, every=0)
                if not capture.snapshot(win["id"], shot):
                    event("PROBLEM", "can't take a snapshot of the meeting window (Screen Recording permission?)", alert=True)
                else:
                    first = not steady.acted  # the first look treats the whole screen as new: no SKIPPED lines for it
                    text = steady.feed(capture.read_text(shot))
                    if text:
                        r = handle(brain, text, shot.read_bytes(), fresh=steady.fresh, chat=detect.last_chat_message(text, cfg.get("my_names", [])))
                        failures = 0
                        new = " ".join(steady.fresh.split())[:100]
                        if r["result"] != "no request words" or new:
                            log(f"{win['app']}: {r}" + (f" new text: {new!r}" if new else ""))
                        if r["result"] == "not a request" and not first and len(new.split()) >= 3:
                            event("SKIPPED", f"new text didn't look like a request: {new}", alert=True, every=0)
                        if r["result"] == "drafted":
                            notify("ClientRequest", f"New {r['kind'].upper()} draft ({r['version']}): {r['title']}")
                            open_in_editor(cfg.get("open_with", ""), Path(r["file"]))
            except KeyboardInterrupt:
                break
            except Exception as exc:  # noqa: BLE001 - one bad frame or a network blip must not stop the watcher
                failures += 1
                log(f"error: {type(exc).__name__}: {str(exc)[:200]}")
                why = "can't reach AWS Bedrock" if any(w in f"{type(exc).__name__} {exc}" for w in ("Endpoint", "Credential", "Token", "Bedrock", "Throttl", "AccessDenied", "Connect")) else "a draft failed"
                event("PROBLEM", f"{why}: {str(exc)[:120]}", alert=True)
                time.sleep(min(10 * failures, 60))
            time.sleep(cfg["interval_seconds"])
    event("OK", "watching stopped", every=0)
    return 0
