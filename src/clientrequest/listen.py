"""ClientRequest's ears (iteration.004): the Mac's sound turned into text by the "ClientRequest Listen" app (mac/listen/, built by
scripts/build-listen.py). It captures what the Mac plays (the client's voice in Webex, Zoom, Teams or Meet) and transcribes it on this
Mac with Apple's speech recognition; no audio leaves the Mac and none is kept. The app appends JSON lines to .clientrequest/heard.jsonl;
this module starts it, reads the new lines, and turns them into finished lines of speech.
A line's text grows while someone talks ({"src": "mac", "seg": 3, "text": "so we need"}, then "so we need a report"); the app starts a
new line at a pause. A line is finished when the next one starts, when its final text arrives, or after a few quiet seconds."""
from __future__ import annotations
import json
import os
import subprocess  # noqa: S404 (fixed argv: open, pgrep)
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / ".clientrequest" / "ClientRequest Listen.app"
EXE = APP / "Contents" / "MacOS" / "cr-listen"
HEARD = ROOT / ".clientrequest" / "heard.jsonl"


@dataclass
class Speech:
    """One stream of speech (src "mac": the Mac's sound; "mic": the microphone). Turns the listener's records into updates:
    ("grow", src, seg, text) while a line grows, ("done", src, seg, text) when it is finished, ("revise", src, seg, text) when a finished
    line's final wording differs (for the transcript only)."""
    src: str = "mac"
    quiet: float = 3.0
    run: int = 1  # which start of the listener app: its line numbers start at 1 again each time
    seg: int | None = None
    text: str = ""
    changed: float = 0.0
    finished: dict = field(default_factory=dict)  # seg -> its text when finished
    carry: str = ""    # a fragment of one or two words cut off by a new line: it starts the next line instead of standing alone
    carried: str = ""  # the key of that fragment's line, to take it out of the transcript
    carry_for: int | None = None  # the line the fragment starts

    def feed(self, rec: dict, now: float) -> list[tuple]:
        seg, text = rec.get("seg"), " ".join(str(rec.get("text", "")).split())
        if seg is None or not text:
            return []
        if seg in self.finished:
            if rec.get("final") and text != self.finished[seg]:
                self.finished[seg] = text
                return [("revise", self.src, f"{self.run}.{seg}", text)]
            return []
        out: list[tuple] = []
        if self.seg is not None and seg != self.seg:
            if len(self.text.split()) < 3 and not self.finished.get(self.seg):
                self.carry, self.carried = self.text, f"{self.run}.{self.seg}"
                self.finished[self.seg] = self.text
                out.append(("drop", self.src, self.carried, ""))
                self.seg, self.text = None, ""
            else:
                out += self._finish()
        if self.carry and seg != self.seg:
            self.carry_for = seg
        if self.carry and getattr(self, "carry_for", None) == seg:
            text = f"{self.carry} {text}"
        if seg != self.seg or text != self.text:
            self.seg, self.text, self.changed = seg, text, now
            out.append(("grow", self.src, f"{self.run}.{seg}", text))
        if rec.get("final"):
            out += self._finish()
        return out

    def tick(self, now: float) -> list[tuple]:
        return self._finish() if self.seg is not None and self.text and now - self.changed >= self.quiet else []

    def _finish(self) -> list[tuple]:
        if self.seg is None or not self.text:
            return []
        self.finished[self.seg] = self.text
        done = ("done", self.src, f"{self.run}.{self.seg}", self.text)
        if getattr(self, "carry_for", None) == self.seg:
            self.carry, self.carry_for = "", None
        self.seg, self.text = None, ""
        if len(self.finished) > 500:
            for k in sorted(self.finished)[:250]:
                del self.finished[k]
        return [done]


class Listener:
    """Starts the listener app (again if it stops) and reads what it heard since the last call."""

    def __init__(self, cfg: dict, heard: Path = HEARD, starter=None, alive=None, clock=time.monotonic):
        self.cfg, self.heard, self.clock = cfg.get("listen", {}), heard, clock
        self.starter = starter or self._open
        self.alive = alive or self._alive
        self.pos = heard.stat().st_size if heard.exists() else 0
        self.started_at = 0.0
        self.streams: dict[str, Speech] = {}
        self.run = 0

    @property
    def on(self) -> bool:
        return bool(self.cfg.get("on", True)) and EXE.exists()

    def ensure(self) -> bool:
        """Start the app if it isn't running (at most once a minute). True when it was started now."""
        if not self.on or self.alive() or self.clock() - self.started_at < 60:
            return False
        self.started_at = self.clock()
        self.starter()
        return True

    def read(self) -> list[tuple]:
        out: list[tuple] = []
        if self.heard.exists():
            size = self.heard.stat().st_size
            if size < self.pos:
                self.pos = 0
            if size > self.pos:
                with self.heard.open("rb") as f:
                    f.seek(self.pos)
                    chunk = f.read()
                end = chunk.rfind(b"\n") + 1  # only whole lines; a half-written one waits for the next read
                self.pos += end
                for ln in chunk[:end].decode(errors="replace").splitlines():
                    try:
                        rec = json.loads(ln)
                    except json.JSONDecodeError:
                        continue
                    if "error" in rec:
                        out.append(("error", str(rec["error"])))
                    elif rec.get("ready"):
                        self.run += 1
                        self.streams.pop(str(rec.get("src", "mac")), None)
                        out.append(("ready", rec))
                    else:
                        out += self._stream(str(rec.get("src", "mac"))).feed(rec, self.clock())
        for sp in self.streams.values():
            out += sp.tick(self.clock())
        return out

    def _stream(self, src: str) -> Speech:
        if src not in self.streams:
            self.streams[src] = Speech(src, float(self.cfg.get("quiet_seconds", 3)), run=self.run)
        return self.streams[src]

    def stop(self) -> None:
        subprocess.run(["pkill", "-f", str(EXE)], check=False, capture_output=True)  # noqa: S603,S607

    def _open(self) -> None:
        self.heard.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["open", "-g", "-n", str(APP), "--args", "--out", str(self.heard), "--watch", str(os.getpid()),  # noqa: S603,S607
                        "--locale", str(self.cfg.get("locale", "en-US")), "--seg", str(self.cfg.get("seg_seconds", 45)),
                        "--pause", str(self.cfg.get("pause_seconds", 1.2)), *(["--mic"] if self.cfg.get("mic") else [])],
                       check=False, capture_output=True)

    def _alive(self) -> bool:
        return subprocess.run(["pgrep", "-f", str(EXE)], check=False, capture_output=True).returncode == 0  # noqa: S603,S607
