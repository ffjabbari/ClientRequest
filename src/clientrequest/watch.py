"""The watcher: every few seconds, a snapshot of the meeting window, its text, and (only when a new request is on screen) a first draft
written into Output/. One function, handle(), does the work for both the live loop and a single image (`--once`), so tests run it directly."""
from __future__ import annotations
import json
import subprocess  # noqa: S404 (fixed argv: osascript)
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


SOURCE_LABEL = {"meet": "", "notes": "(DailyNotes) ", "doc": "(Document) ", "data": "(DailyNotes label) ", "terminal": "", "once": ""}


def handle(brain: Brain, text: str, image: bytes | None, now: datetime | None = None, force: bool = False, fresh: str = "", chat: str | None = None,
           kind: str | None = None, instructions: list[str] | None = None, source: str = "meet") -> dict:
    """One steady screen: is it a new request? If so, draft it and save it. Returns what happened (for the log and tests).
    force: Fred asked for it (".", ". sql"): draft even if a word check or an earlier draft says no. kind: the kind Fred chose."""
    if chat and not force:
        if detect.seen_before(chat, brain.done, brain.same_ratio):
            return {"result": "already drafted"}
        fresh = chat  # the newest chat message is the request candidate
    if chat:
        fresh = chat
    guessed = detect.guess(fresh) if fresh.strip() else detect.guess(text)
    if not guessed and not force:
        return {"result": "no request words"}
    found = agent.check(text, brain.check, fresh)
    if not found and kind:
        found = {"kind": kind, "request_text": " ".join((chat or fresh or text).split())[:2000]}  # Fred said what kind it is
    if not found:
        return {"result": "not a request"}
    if kind:
        found["kind"] = kind
    if chat:
        found["request_text"] = chat  # the client's own words, the whole newest message (the model only decided the kind)
    if not force and detect.seen_before(found["request_text"], brain.done, brain.same_ratio):
        return {"result": "already drafted", "kind": found["kind"]}
    rules_text = instructions(found["kind"]) if callable(instructions) else instructions
    d = agent.draft(found["kind"], text, image, brain.write, found["request_text"], rules_text)
    version = output.next_version(brain.out)
    vpath, latest = output.save(brain.out, found["kind"], version, agent.render(found["kind"], d, version, now or datetime.now()))
    brain.remember(found["request_text"])
    feed(brain.out, found["kind"], now or datetime.now(), vpath, SOURCE_LABEL.get(source, "") + found["request_text"])
    return {"result": "drafted", "kind": found["kind"], "version": version, "file": str(latest), "history": str(vpath), "title": d["title"]}


def run(cfg: dict, once_image: Path | None = None) -> int:
    """Draft from one screenshot (once_image), or run the engine (several inputs, commands and rules: clientrequest.engine)."""
    if not once_image:
        from clientrequest import engine
        return engine.run(cfg)
    from clientrequest import bedrock, capture
    out = ROOT / cfg["output_dir"]
    brain = Brain(out, bedrock.model(cfg["check_model"], cfg["aws_profile"], cfg["region"], 600),
                  bedrock.model(cfg["draft_model"], cfg["aws_profile"], cfg["region"]), cfg["same_request_ratio"])
    r = handle(brain, capture.read_text(once_image), once_image.read_bytes(), force=True, source="once")
    log(f"once {once_image.name}: {r}")
    print(json.dumps(r, indent=1))
    return 0
