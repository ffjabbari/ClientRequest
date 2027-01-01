"""The call's transcript (iteration.003): every caption line ClientRequest reads, with its time, in a text file Fred can keep open in Kiro
during the call. Output/TRANSCRIPT.txt is always this session's transcript; Output/Transcript/YYYY-MM-DD_HHMM.txt keeps each session.
A caption line that grows word by word replaces the last line instead of being added again. The files stay on the Mac (Output/ is
git-ignored) and are readable by Fred only."""
from __future__ import annotations
import os
from datetime import datetime
from pathlib import Path

LABELS = {"speech": "heard", "mic": "mic", "captions": "Live Captions", "meet": "meeting"}


class Transcript:
    def __init__(self, out: Path, sources: tuple[str, ...] = ("speech", "mic", "captions"), clock=datetime.now):
        self.out, self.sources, self.clock = Path(out), tuple(sources), clock
        self.started = clock()
        self.lines: list[list[str]] = []  # [time, source, text]
        self.keys: dict[str, int] = {}     # a line's key (the listener's "mac:3") -> its index, so a growing line replaces itself
        self.path = self.out / "Transcript" / f"{self.started:%Y-%m-%d_%H%M}.txt"
        self.latest = self.out / "TRANSCRIPT.txt"

    def add(self, source: str, line: str, grows: bool = False, key: str | None = None) -> None:
        if source not in self.sources or not line.strip():
            return
        if key is not None and key in self.keys:
            self.lines[self.keys[key]][2] = line.strip()
        elif key is not None:
            self.keys[key] = len(self.lines)
            self.lines.append([f"{self.clock():%H:%M:%S}", source, line.strip()])
        elif grows and self.lines and self.lines[-1][1] == source:
            self.lines[-1][2] = line.strip()
        else:
            self.lines.append([f"{self.clock():%H:%M:%S}", source, line.strip()])
        self.write()

    def drop(self, key: str) -> None:
        """Take a line out (a fragment that became the start of the next line)."""
        if key in self.keys:
            i = self.keys.pop(key)
            del self.lines[i]
            self.keys = {k: (j - 1 if j > i else j) for k, j in self.keys.items()}
            self.write()

    def text(self) -> str:
        head = f"Transcript, session started {self.started:%Y-%m-%d %H:%M} (words can be misheard; speakers are not named: [heard] is the Mac's sound, [mic] the microphone)\n\n"
        return head + "".join(f"{t}  [{LABELS.get(s, s)}]  {x}\n" for t, s, x in self.lines)

    def write(self) -> None:
        body = self.text()
        for p in (self.path, self.latest):
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(body)
            os.chmod(tmp, 0o600)
            tmp.replace(p)
