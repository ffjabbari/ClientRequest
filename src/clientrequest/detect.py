"""Deciding when the screen shows something new and still, and whether it looks like a request. Pure functions, no AWS.
Noise rules: act only on text that held still for N snapshots, that changed since the last frame acted on, and that names a kind of work."""
from __future__ import annotations
import difflib
import re
from dataclasses import dataclass, field

KINDS = {
    "sql": ["sql", "sal", "sequel", "query", "quarry", "queries", "report", "select ", "join", "table", "tables", "database", "schema", "group by", "where clause"],
    "program": ["program", "python", "script", "function", "class ", "api", "endpoint", "algorithm", "code that", "write code"],
    "react": ["react", " ui", "user interface", "screen", "page", "component", "form", "dashboard", "front end", "frontend", "web app"],
}
VERBS = ["how about", "what about", "can you", "could you", "please", "i want", "i need", "we need", "let's", "write", "create", "build", "design", "develop", "make", "show", "generate", "implement", "give me", "need", "list", "find", "return"]


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def similar(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio() if a and b else 0.0


STRONG = {"sql": [" sql ", " sal ", " sequel ", " query ", " quarry ", " report "], "program": [" python ", " program ", " script "], "react": [" react ", " ui "]}


def guess(text: str) -> str | None:
    """A cheap first look: a verb plus a kind word, or a kind word that needs no verb ("sql student's last name"). The model decides."""
    t = f" {re.sub(r'[^a-z0-9 ]', ' ', norm(text))} "
    for kind, words in STRONG.items():
        if any(w in t for w in words):
            return kind
    if not any(v in t for v in VERBS):
        return None
    scores = {k: sum(t.count(w) for w in ws) for k, ws in KINDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else None


@dataclass
class Steady:
    """Feed it each snapshot's text; it answers with the text once the screen has held still and differs from the last frame acted on."""
    stable_needed: int = 2
    min_chars: int = 25
    last: str = ""
    count: int = 0
    acted: str = ""
    fresh: str = ""                 # lines that appeared since the last screen acted on (where a new request is)
    history: list = field(default_factory=list)

    def feed(self, text: str) -> str | None:
        if len(norm(text)) < self.min_chars:
            self.last, self.count = text, 0
            return None
        if norm(text) == norm(self.last):  # exactly the same: a few typed letters must count as a change, so nothing is read mid-sentence
            self.count += 1
        else:
            self.last, self.count = text, 1
        if self.count >= self.stable_needed and norm(text) != norm(self.acted):
            self.fresh = new_lines(self.acted, text)
            self.acted = text
            return text
        return None


STAMP = re.compile(r"^\s*\d{1,2}[:.]\d{2}\s?(AM|PM|am|pm)?\s*$")
CHAT_END = ("send a message", "hover over a message", "message everyone", "type message", "write a message")


def last_chat_message(text: str, names: list[str] | None = None) -> str | None:
    """The newest meeting-chat message, whole: the lines after the last time stamp ("11:17PM"), up to the message box or a name.
    Meet, Zoom and Teams put a time above each message; wrapped lines stay together. None when the screen has no chat messages."""
    lines = [x.strip() for x in text.splitlines()]
    marks = [i for i, x in enumerate(lines) if STAMP.match(x)]
    if not marks:
        return None
    skip = {n.lower() for n in (names or [])}
    popup = any(x.lower().startswith(POPUP_START) for x in lines)
    out = []
    for x in lines[marks[-1] + 1:]:
        low = x.lower()
        if not x or any(low.startswith(e) for e in CHAT_END) or low in skip:
            break
        if meet_ui(low, popup):
            continue  # Meet's "Your meeting's ready" box sits over the chat; its lines get mixed into the message
        x = BULLET.sub(". ", x)  # the screen reader sees the dot of ". sql" as a bullet
        out.append(("\n" if out and x.startswith((".", "@", ":")) else " ") + x if out else x)  # a command bubble stays its own line
    msg = "".join(out).strip()
    return msg if len(msg) >= 8 or msg.startswith((".", "@", ":")) else None  # a short message can still be a command (". sql")


# Meet's "Your meeting's ready" box, shown over the chat at the start of a call
POPUP_START = ("your meeting's ready", "your meeting’s ready", "or share this meeting link")
POPUP_LINES = ("your meeting's ready", "your meeting’s ready", "add others", "or share this meeting link", "people who use this meeting link",
               "permission before they can join", "copy link", "share joining info", "joined as ")
BULLET = re.compile(r"^[•·◦▪]\s+(?=\S)")


def meet_ui(low: str, popup: bool) -> bool:
    if re.match(r"^(https://)?meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}$", low) or low.startswith("joined as "):
        return True
    return popup and (low.startswith(POPUP_LINES) or low == "the meeting")


NAMED_STAMP = re.compile(r"^\s*(?P<who>[A-Z][\w'.-]*(?: [A-Z][\w'.-]*){0,3})\s+\d{1,2}[:.]\d{2}\s?(AM|PM|am|pm)?\s*$")
NAME_LINE = re.compile(r"^[A-Z][\w'.-]*(?: [A-Z][\w'.-]*){0,3}$")


def chat_message(text: str, names: list[str] | None = None) -> tuple[str | None, str | None]:
    """The newest chat message (as last_chat_message) and who sent it, if the screen shows a name with it ("Alex Kim 11:05 PM", or a
    name on the line above the time). None as the sender means it couldn't tell (Meet shows no name on your own messages)."""
    lines = [x.strip() for x in text.splitlines()]
    plain = [i for i, x in enumerate(lines) if STAMP.match(x)]
    named = [i for i, x in enumerate(lines) if NAMED_STAMP.match(x)]
    if named and (not plain or named[-1] > plain[-1]):
        i = named[-1]
        who = NAMED_STAMP.match(lines[i]).group("who")
        rest = "\n".join(["00:00"] + lines[i + 1:])
        return last_chat_message(rest, names), who
    msg = last_chat_message(text, names)
    if not msg or not plain:
        return msg, None
    above = lines[plain[-1] - 1] if plain[-1] > 0 else ""
    return msg, (above if NAME_LINE.match(above) and len(above.split()) >= 2 else None)


BROWSER = re.compile(r"[×]|\s[xX]\s*\||\|\s|^#?:?\s*Apps$|All Bookmarks|^f\s|Backgammon|Google Keep", re.M)


MEET_SCREENS = ("you left the meeting", "rejoin", "return to home screen", "returning to home screen", "how was the audio and video",
                "very bad", "very good", "your meeting is safe", "no one can join a meeting unless invited", "admitted by the host",
                "learn more", "feedback", "upgrade", "your meeting's ready", "add others", "share joining info", "you're the only one here",
                "others may see your video differently", "turn on captions", "present now", "leave call", "raise hand")


def strip_browser(text: str) -> str:
    """The browser's tab titles ("Google Mer × | Voice - Call x |"), its bookmarks bar, and Meet's own screens ("You left the meeting",
    "No one can join a meeting unless invited") sit in the meeting window too: they are not the meeting."""
    out = []
    for x in text.splitlines():
        low = re.sub(r"^[•·*\s]+", "", x.strip()).lower().rstrip("?.! ")
        if BROWSER.search(x.strip()) or any(low.startswith(m) for m in MEET_SCREENS):
            continue
        out.append(x)
    return "\n".join(out)


def looks_like_request(text: str) -> bool:
    """A kind word ("sql", "report", "react"...), or a request word ("list", "show", "can you"...) in a sentence of four words or more.
    Talk ("sounds good, I'll get back to you") is neither."""
    t = f" {re.sub(r'[^a-z0-9 ]', ' ', norm(text))} "
    return bool(guess(text)) or (len(t.split()) >= 4 and any(f" {v} " in t for v in VERBS))


QUESTION_START = ("what", "how", "why", "when", "where", "who", "which", "can ", "could ", "would ", "should ", "do ", "does ", "did ",
                  "is ", "are ", "will ", "have ", "has ", "tell me", "explain")


def looks_like_question(text: str) -> bool:
    """A question someone asked: it ends with a question mark, or starts like one (what, how, can you, explain...), in four words or more."""
    t = norm(text)
    return len(t.split()) >= 3 and (t.rstrip().endswith("?") or (len(t.split()) >= 4 and t.startswith(QUESTION_START)))


def find_block(text: str, start: str, max_lines: int = 12) -> str | None:
    """The part of the screen that starts with these letters ("sta" finds "Start with a list of..."): that line and the lines after it, up to
    a chat time stamp, the chat's message box, or max_lines. None if no line starts that way (then the words are a hint, not an anchor)."""
    want = norm(start)
    if len(want) < 2:
        return None
    lines = [x.strip() for x in text.splitlines()]
    for i, x in enumerate(lines):
        if norm(x).startswith(want):
            out = []
            for y in lines[i:i + max_lines]:
                if out and (STAMP.match(y) or NAMED_STAMP.match(y) or any(y.lower().startswith(e) for e in CHAT_END)):
                    break
                out.append(y)
            return "\n".join(out)
    return None


def new_lines(before: str, after: str) -> str:
    """The lines of `after` that were not on screen in `before` (chat messages keep scrolling up; the new one is here)."""
    old = {norm(x) for x in before.splitlines()}
    return "\n".join(x for x in after.splitlines() if norm(x) and norm(x) not in old)


MISREADS = {"sal": "sql", "sgl": "sql", "sq1": "sql", "reaci": "react", "pythen": "python"}  # what the screen reader gets wrong


def words(text: str) -> list[str]:
    return [MISREADS.get(w, w) for w in re.findall(r"[a-z0-9']+", text.lower())]


def seen_before(request: str, previous: list[str], ratio: float) -> bool:
    """True when this request was already drafted (same words, give or take what the text reader got wrong)."""
    new = norm(request)
    for p in previous:
        old = norm(p)
        if len(new) > len(old) + 5 and similar(new[: len(old)], old) >= 0.9:
            continue  # the same request, now finished (an earlier read caught it half-typed): draft it
        # the same request read again: the same words (after fixing misreads), or letter for letter almost the same.
        # A changed word ("show" -> "count") is a new request.
        if words(request) == words(p) or (similar(request, p) >= ratio and len(words(request)) == len(words(p))
                                          and sum(x != y for x, y in zip(words(request), words(p), strict=True)) == 0):
            return True
    return False
