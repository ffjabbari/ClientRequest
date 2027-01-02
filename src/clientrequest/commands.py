"""Fred's commands (iteration.001). A line that starts with a prefix, typed anywhere ClientRequest reads: the session terminal, the UI,
the meeting chat (Fred's own messages only), a DailyNotes note, a Google Doc or a Word document.
  .                  do it now: draft the current request with the active rules
  . go  (. now)      the same; use it in the meeting chat, where a lone dot is too small for the screen reader to see
  .s .p .r .q        draft as SQL, PROGRAM or REACT, or answer the QUESTION (any start of the word: .sq .sql .pr .react .qu .question;
                     with or without a space); words after it correct the request first: .s students over 35
  : <words>          correct the waiting request (or the last thing heard): ": SQL query, students over 35"; then type .
  . <rule>           run a rule (sql, react, postgres, auto, manual, ...)
  . <English>        an instruction for the drafts, kept for this session
  ..                 do it now with the default rules only
  .. <rule>          add the rule to the defaults (every session)
  .. <English>       save the instruction as a rule and add it to the defaults
  . rule NAME: TEXT  save an instruction rule NAME (.. also adds it to the defaults)
  @ <source>         watch only that input: meet, notes, doc, data
  @@                 watch every input
  . help / . rules / . status   show the commands, the rules, or what the session is doing
  ...  or  :         explain: yes, take the document on the screen and do what it says
  ... sta / :sta     explain: the client's request is the text on screen that starts with "sta"
  ... <English>      explain: a hint about what the screen is asking for ("... they want this as a SQL report")
  ...note xxx  :note: xxx    write a DailyNote with xxx (also ...Note: xxx, :Note xxx; any case)
  ...doc xxx   :doc: xxx     write a DailyNote and a Google Doc with the same content, each linked to the other
  note xxx / doc xxx         the same, without a prefix: only in the session terminal and the UI
  :n   (no)          the client asked a question: I answer it, you stay out (nothing is written)
  :o   (only you)    answer it now: the answer goes to Output/Annn/annn.md (the only command that writes an answer)
  :y   (yes, after)  I answer first, you listen; on :o, write the full answer built on what I said
  :m   (my answer)   I answer, you listen; on :o, write comments: what's right, what to add or correct
  :o how             answer the question on screen that starts with "how"   (:nn :nnn :o: :OO ... all the same)
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from clientrequest.rules import KINDS, NAME, RuleError, expand

LINE = re.compile(r"^\s*(\.\.|@@|\.|@)(?:\s+(.*?))?\s*$")
ASK = re.compile(r"^\s*(?::|\.\.\.)\s*(n+|o+|y+|m+)\b\s*:?\s*(.*?)\s*$", re.I)
BARE_ASK = re.compile(r"^\s*(n+|o+|y+|m+)\s*:?\s*$", re.I)
NOTE_CMD = re.compile(r"^\s*(?:\.\.\.|:)\s*(note|doc)\b\s*:?\s*(.*?)\s*$", re.I)
BARE_NOTE = re.compile(r"^\s*(note|doc)\b\s*:?\s+(\S.*?)\s*$", re.I)
EXPLAIN = re.compile(r"^\s*(\.\.\.|:)(?!\.)\s*(.*?)\s*$")  # "..." or ":" with or without a space before the words
SOURCES = {"meet": "meet", "meeting": "meet", "chat": "meet", "zoom": "meet", "teams": "meet", "notes": "notes", "note": "notes",
           "dailynotes": "notes", "doc": "doc", "docs": "doc", "document": "doc", "word": "doc", "google": "doc", "data": "data", "label": "data",
           "captions": "captions", "caption": "captions", "cc": "captions", "live": "captions", "room": "captions"}
ALL_SOURCES = ("meet", "notes", "doc", "data", "captions")
KIND_WORDS = ("sql", "program", "react", "question")  # what clients ask for; .s .p .r .q and any start of these words
SHORT = re.compile(r"^\s*\.\s*([A-Za-z]+)(?:\s+(.*?))?\s*$")
GO_WORDS = ("go", "now", "do it")


def parse(line: str, bare: bool = False) -> tuple[str, str] | None:
    """(prefix, argument) for a command line, else None. Ordinary text (".NET", "@home") is not a command.
    bare=True (the session terminal and the UI only): "note xxx" and "doc xxx" count without a prefix."""
    q = ASK.match(line or "") or (BARE_ASK.match(line or "") if bare else None)
    if q:
        return "ask-" + q.group(1)[0].lower(), (q.group(2) if q.lastindex and q.lastindex >= 2 else "") or ""
    n = NOTE_CMD.match(line or "") or (BARE_NOTE.match(line or "") if bare else None)
    if n:
        return n.group(1).lower(), n.group(2)
    k = short_kind(line or "")
    if k:
        return k
    e = EXPLAIN.match(line or "")
    if e and not re.match(r"^\s*:\s*[-)(/|]", line):  # ":)" or ":-" is not an explanation
        return e.group(1), e.group(2)
    m = LINE.match(line or "")
    if not m:
        return None
    prefix, arg = m.group(1), (m.group(2) or "").strip()
    if line.strip().startswith(".@") or (arg and not line.strip()[len(prefix):][:1].isspace()):
        return None
    return prefix, arg


def short_kind(line: str) -> tuple[str, str] | None:
    """(".sql", "students over 35") for ".s students over 35", ". sq", ".SQL", ".p", ".react", ".q"...; None for anything else (".NET")."""
    if line.lstrip().startswith(".."):
        return None
    m = SHORT.match(line)
    if not m:
        return None
    word = m.group(1).lower()
    hits = [k for k in KIND_WORDS if k.startswith(word)]
    return (f".{hits[0]}", (m.group(2) or "").strip()) if len(hits) == 1 else None


def commands_in(text: str) -> tuple[list[tuple[str, str]], str]:
    """The command lines in a piece of text, and the rest of the text (the possible request)."""
    cmds, rest = [], []
    for ln in text.splitlines():
        c = parse(ln)
        (cmds.append(c) if c else rest.append(ln))
    return cmds, "\n".join(rest)


@dataclass
class State:
    """What the session is doing now; written to .clientrequest/state.json for the UI and the terminal."""
    mode: str = "manual"
    sources: list = field(default_factory=lambda: list(ALL_SOURCES))
    session_rules: list = field(default_factory=list)      # rule names applied in this session
    instructions: list = field(default_factory=list)       # English instructions given in this session
    pending: dict | None = None                            # the newest request seen but not drafted (manual mode)

    def as_dict(self) -> dict:
        return {"mode": self.mode, "sources": self.sources, "session_rules": self.session_rules, "instructions": self.instructions,
                "pending": {k: v for k, v in (self.pending or {}).items() if k != "image"} or None}


def start(rules: dict) -> State:
    """A new session from the default list: its when-rule sets the mode (manual unless configured otherwise)."""
    st = State()
    for n in expand(["default"], rules):
        if rules[n]["does"] == "when":
            st.mode = rules[n]["mode"]
    return st


def instructions_for(kind: str, st: State, rules: dict, defaults_only: bool = False) -> list[str]:
    """The instructions a draft of this kind gets: default instruct rules, then (unless defaults_only) this session's rules and words."""
    names = expand(["default"], rules) + ([] if defaults_only else expand(st.session_rules, rules))
    out = []
    for n in dict.fromkeys(names):
        r = rules.get(n, {})
        if r.get("does") == "instruct" and (not r["applies_to"] or kind in r["applies_to"]) and r["text"] not in out:
            out.append(r["text"])
    return out + ([] if defaults_only else [i for i in st.instructions if i not in out])


def slug(text: str, rules: dict) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:24].strip("-") or "rule"
    base = base if base[0].isalpha() else f"r-{base}"
    name, n = base, 2
    while name in rules:
        name, n = f"{base}-{n}", n + 1
    return name


def run(prefix: str, arg: str, st: State, rules: dict, store) -> dict:
    """Apply one command. Returns {"say": what to tell Fred, "draft": None or {"kind": forced kind or None, "defaults_only": bool}}."""
    word = arg.split(":", 1)[0].strip().lower() if arg else ""
    if prefix.startswith(".") and prefix[1:] in KIND_WORDS:
        kind = prefix[1:]
        fix = f" with your correction: {arg[:100]}" if arg else ""
        if kind == "question":
            return {"say": "answering the question now" + fix, "ask": {"mode": "o", "anchor": ""}, "correct": arg}
        return {"say": f"drafting now as {kind.upper()}" + fix, "draft": {"kind": kind, "defaults_only": False}, "correct": arg}
    if prefix in ("@", "@@"):
        if prefix == "@@" or not arg:
            st.sources = list(ALL_SOURCES)
            return {"say": "watching every input: meeting chat and captions, DailyNotes, documents, notes labeled ClientRequest, and the Mac's sound"}
        wanted = [SOURCES[w] for w in re.findall(r"[a-z]+", arg.lower()) if w in SOURCES]
        if not wanted:
            return {"say": f"unknown input {arg!r}: use meet, notes, doc, data or captions"}
        st.sources = list(dict.fromkeys(wanted))
        return {"say": f"watching only: {', '.join(st.sources)}"}
    if prefix.startswith("ask-"):
        mode = prefix[-1]
        say = {"n": "you answer this one; I stay out", "o": "answering now", "y": "listening to your answer; type :o when you're done and I'll write the full answer",
               "m": "listening to your answer; type :o when you're done and I'll write comments on it"}[mode]
        return {"say": say + (f" (the question that starts with {arg!r})" if arg else ""), "ask": {"mode": mode, "anchor": arg}}
    if prefix in ("note", "doc"):
        what = "a DailyNote and a Google Doc, linked both ways" if prefix == "doc" else "a DailyNote"
        return {"say": f"writing {what}" + (f": {arg[:80]}" if arg else " from the request waiting"), "note": {"text": arg, "doc": prefix == "doc"}}
    if prefix in ("...", ":"):
        return {"say": "explanation: " + (f"{arg[:120]}" if arg else "take the document on the screen and do what it says"), "explain": arg}
    keep = prefix == ".."
    if arg.strip().lower() in GO_WORDS:  # ". go": the same as a lone dot, which the screen reader can't see in a chat bubble
        arg = ""
    if not arg:
        return {"say": "drafting now" + (" with the default rules only" if keep else ""), "draft": {"kind": None, "defaults_only": keep}}
    if word in ("help", "rules", "status") and ":" not in arg:
        return {"say": word, "show": word}
    m = re.match(r"(?i)^rule\s+([a-z][a-z0-9-]{0,30})\s*:\s*(.+)$", arg)
    if m:
        name, text = m.group(1).lower(), m.group(2).strip()
        try:
            store.put(name, {"does": "instruct", "text": text, "applies_to": [], "about": "saved from a command"})
        except RuleError as exc:
            return {"say": f"not saved: {exc}"}
        rules[name] = store.rules[name]
        st.session_rules.append(name)
        return {"say": f"saved rule {name}" + _add_default(name, rules, store, keep)}
    if NAME.match(word) and word in rules and word == arg.strip().lower():
        r = rules[word]
        extra = _add_default(word, rules, store, keep) if keep else ""
        if r["does"] == "draft":
            return {"say": f"drafting now as {r['kind'].upper()}{extra}", "draft": {"kind": r["kind"], "defaults_only": False}}
        if r["does"] == "when":
            st.mode = r["mode"]
            return {"say": f"mode: {r['mode']} ({'drafts as soon as a request appears' if r['mode'] == 'auto' else 'drafts when you type .'}){extra}"}
        st.session_rules.append(word)
        if r["does"] == "list":
            for n in expand([word], rules):
                if rules[n]["does"] == "when":
                    st.mode = rules[n]["mode"]
        return {"say": f"rule {word} applied" + (f": {r.get('text', '')}" if r["does"] == "instruct" else "") + extra}
    if word in KINDS:  # ". sql for the teachers" style: draft as that kind
        return {"say": f"drafting now as {word.upper()}", "draft": {"kind": word, "defaults_only": False}}
    if keep:  # ".. <English>": a new default rule
        name = slug(arg, rules)
        try:
            store.put(name, {"does": "instruct", "text": arg, "applies_to": [], "about": "saved from a .. command"})
        except RuleError as exc:
            return {"say": f"not saved: {exc}"}
        rules[name] = store.rules[name]
        return {"say": f"saved rule {name}" + _add_default(name, rules, store, True)}
    st.instructions.append(arg[:500])
    return {"say": f"instruction for this session: {arg[:120]}"}


def _add_default(name: str, rules: dict, store, keep: bool) -> str:
    if not keep:
        return ""
    d = dict(rules.get("default") or {"does": "list", "items": [], "about": "The rules every session starts with"})
    items = list(d.get("items") or [])
    if rules.get(name, {}).get("does") == "when":
        items = [i for i in items if rules.get(i, {}).get("does") != "when"]  # one when-rule in the defaults
    if name not in items:
        items.append(name)
    d["items"] = items
    store.put("default", d)
    rules["default"] = store.rules["default"]
    return "; added to the defaults"
