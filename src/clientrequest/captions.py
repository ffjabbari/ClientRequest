"""Live captions as a conversation (iteration.002). Captions keep rolling while people talk, so they are read on every snapshot, without
waiting for the screen to hold still. A caption line grows word by word ("How would" -> "How would you design the layers?"): the growing
line replaces the last one instead of being added again. Sources: Google Meet's captions (in the meeting window) and macOS Live Captions
(a small window that captions what the Mac's microphone hears, for a client across the desk). Captions are speech: never commands."""
from __future__ import annotations
import re
from collections import deque
from dataclasses import dataclass, field
from clientrequest.detect import CHAT_END, STAMP, norm, similar

NOISE = re.compile(r"[|×·•]|https?://|\.com\b|^\(\d+\)")


def speech_lines(text: str) -> list[str]:
    """Lines that can be speech: three words or more, not a time stamp, a tab title, a link or the chat box."""
    out = []
    for x in (y.strip() for y in text.splitlines()):
        low = x.lower()
        if len(x.split()) < 3 or STAMP.match(x) or NOISE.search(x) or any(low.startswith(e) for e in CHAT_END):
            continue
        out.append(x)
    return out


@dataclass
class Reader:
    """Turns successive snapshots of a window into new conversation lines: [(line, replaces_the_last_line)]."""
    prev: set = field(default_factory=set)
    recent: deque = field(default_factory=lambda: deque(maxlen=300))
    last: str = ""
    started: bool = False

    def update(self, text: str) -> list[tuple[str, bool]]:
        lines = speech_lines(text)
        if not self.started:  # the first look is the starting point, not the conversation
            self.started, self.prev = True, set(lines)
            self.recent.extend(norm(x) for x in lines)
            return []
        out = []
        for ln in lines:
            key = norm(ln)
            if ln in self.prev or key in self.recent:
                continue
            grows = bool(self.last) and len(ln) > len(self.last) and (key.startswith(norm(self.last)[:20]) or similar(ln[: len(self.last)], self.last) > 0.9)
            out.append((ln, grows))
            self.last = ln
            self.recent.append(key)
        self.prev = set(lines)
        return out
