"""The call's transcript (iteration.003): every caption line ClientRequest reads, with its time, in a text file Fred can keep open in Kiro
during the call. Output/TRANSCRIPT.txt is always this session's transcript; Output/Transcript/YYYY-MM-DD_HHMM.txt keeps each session.
A caption line that grows word by word replaces the last line instead of being added again. The files stay on the Mac (Output/ is
git-ignored) and are readable by Fred only."""
from __future__ import annotations
import os
from datetime import datetime
from pathlib import Path

LABELS = {"captions": "Live Captions", "meet": "meeting"}


class Transcript:
    def __init__(self, out: Path, sources: tuple[str, ...] = ("captions",), clock=datetime.now):
        self.out, self.sources, self.clock = Path(out), tuple(sources), clock
        self.started = clock()
        self.lines: list[list[str]] = []  # [time, source, text]
        self.path = self.out / "Transcript" / f"{self.started:%Y-%m-%d_%H%M}.txt"
        self.latest = self.out / "TRANSCRIPT.txt"

    def add(self, source: str, line: str, grows: bool = False) -> None:
        if source not in self.sources or not line.strip():
            return
        if grows and self.lines and self.lines[-1][1] == source:
            self.lines[-1][2] = line.strip()
        else:
            self.lines.append([f"{self.clock():%H:%M:%S}", source, line.strip()])
        self.write()

    def text(self) -> str:
        head = f"Transcript, session started {self.started:%Y-%m-%d %H:%M} (read from the screen; words can be misheard, speakers are not named)\n\n"
        return head + "".join(f"{t}  [{LABELS.get(s, s)}]  {x}\n" for t, s, x in self.lines)

    def write(self) -> None:
        body = self.text()
        for p in (self.path, self.latest):
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(body)
            os.chmod(tmp, 0o600)
            tmp.replace(p)
