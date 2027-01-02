"""The ClientRequest engine (iteration.001): several inputs, Fred's commands, and rules from SSM.
Inputs: the meeting window (chat or shared screen), a DailyNotes window, a Google Docs or Word window (all read from the screen), and
DailyNotes notes labeled ClientRequest (read from DailyNotes' data). Commands (". sql", "..", "@ notes", ...) come from any input, the
session terminal or the UI. In manual mode (the default) a request waits as PENDING until Fred types "."; in auto mode it is drafted at once.
"""
from __future__ import annotations
import json
import re
import signal
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from clientrequest import captions as C, commands, detect, rules as R
from clientrequest.transcript import Transcript
from clientrequest import listen as L
from clientrequest.watch import STATE, Brain, event, handle, log, notify, open_in_editor

COMMANDS_FILE = STATE / "commands.jsonl"   # lines the terminal and the UI send: {"line": ". sql", "from": "terminal"}
STATE_FILE = STATE / "state.json"          # what the session is doing, for the UI
SCREEN_SOURCES = ("meet", "notes", "doc")
LIVE_SOURCES = ("meet", "captions")  # read every snapshot as a conversation (captions roll while people talk)
ASKS_FOR = ("write", "create", "build", "make", "generate", "draft", "give me", "list", "show", "code")  # in a question, these ask for a draft
FOLLOW_UP = ("also", "and ", "plus", "then", "but ", "with ", "sorted", "sort ", "include", "add ", "only ", "make it", "and also")
NAMES = {"meet": "meeting", "notes": "DailyNotes", "doc": "document", "data": "notes labeled ClientRequest", "captions": "speech",
         "terminal": "terminal", "ui": "UI"}


class Engine:
    def __init__(self, cfg: dict, brain: Brain, store: Any, opener=None, alert=notify, emit=None):
        self.cfg, self.brain, self.store, self.opener, self.alert, self.emit = cfg, brain, store, opener, alert, emit
        self.notes_out: list[dict] = []  # notes and documents asked for, until they are written and linked
        self.rules = self._load()
        self.state = commands.start(self.rules)
        self.steady = {s: detect.Steady(cfg["stable_snapshots"], cfg["min_text_chars"]) for s in SCREEN_SOURCES}
        self.chat_seen: str | None = None
        self.last_seen: dict | None = None  # the latest screen of any input, for "..." and ":"
        self.heard: list[tuple[str, str]] = []  # (source, line) of new text since the session started: what was said or typed
        self.question: dict | None = None       # the latest question seen, for :o
        self.listening: dict | None = None      # after :y or :m: Fred is answering; :o writes
        self.readers = {s: C.Reader() for s in LIVE_SOURCES}
        self.last_speech: dict | None = None    # the last finished line of speech, for a dot when nothing is pending
        self.transcript = Transcript(brain.out, tuple(cfg.get("transcript_sources", ["speech", "mic", "captions"]))) if cfg.get("transcript", True) else None
        self.look = None                        # () -> None: a fresh look at the live windows (set by run), used by :n :o :y :m
        self.cmd_pos = COMMANDS_FILE.stat().st_size if COMMANDS_FILE.exists() else 0
        self.reloaded = time.monotonic()
        self.save_state()

    # ---------- rules ----------
    def _load(self) -> dict:
        try:
            rules = self.store.load()
        except Exception as exc:  # noqa: BLE001 - SSM unreachable: run on the built-in defaults and say so
            event("PROBLEM", f"can't read the rules from SSM ({str(exc)[:80]}); using the built-in defaults", alert=True)
            rules = {}
        return rules or {k: dict(v) for k, v in R.DEFAULTS.items()}

    def reload(self) -> None:
        self.rules = self._load()
        self.reloaded = time.monotonic()
        self.save_state()

    # ---------- inputs ----------
    def screen(self, source: str, text: str, image: bytes | None, first: bool = False) -> None:
        """A steady screen from one window: run any new commands in it, then treat the rest as a possible request."""
        if source == "meet":
            text = detect.strip_browser(text)
        self.last_seen = {"source": source, "text": text, "image": image}
        if source == "meet":
            msg, author = detect.chat_message(text, self.cfg.get("my_names", []))
            if msg and msg != self.chat_seen:  # a new chat message: that is the request (or a command)
                self.chat_seen = msg
                cmds, rest = commands.commands_in(msg)
                if cmds and author and author.lower() not in {n.lower() for n in self.cfg.get("my_names", [])} | {"you"}:
                    event("SKIPPED", f"a command from {author} was ignored (only Fred's commands count): {msg[:80]}", every=0)
                    return
                if rest.strip() and not first:  # the request first, then the commands that act on it
                    self.candidate(source, text, image, chat=" ".join(rest.split()))
                for c in cmds:
                    self.command(*c, source=source)
                return
        fresh = self.steady[source].fresh if source in self.steady else text
        if source == "meet":
            fresh = detect.strip_browser(fresh)
        cmds, rest = commands.commands_in(fresh)
        if first:
            return  # the first look sees everything as new: it only sets the starting point
        if source not in LIVE_SOURCES:  # the meeting is heard continuously by live(); notes and documents are heard here
            self.hear(source, rest, text)
        if rest.strip():
            self.candidate(source, text, image, fresh=rest)
        if source == "meet":
            return  # the meeting's shared screen is the client's: commands there are never run (only Fred's chat messages)
        for c in cmds:
            self.command(*c, source=source)

    def notes(self, changes: list[dict]) -> None:
        for ch in changes:
            self.last_seen = {"source": "data", "text": ch["text"], "image": None}
            self.hear("data", commands.commands_in(ch["new"])[1], ch["text"])
            cmds, rest = commands.commands_in(ch["new"])
            if rest.strip():
                self.candidate("data", ch["text"], None, fresh=rest)
            for c in cmds:
                self.command(*c, source="data")

    def candidate(self, source: str, text: str, image: bytes | None, fresh: str = "", chat: str | None = None) -> dict | None:
        if source not in self.state.sources:
            return None
        if self.state.mode == "auto":
            return self._draft(source, text, image, fresh, chat, force=False)
        words = chat or fresh
        p = self.state.pending
        if source == "captions" and p and p.get("source") == "captions" and self._recent(p, 90) and (
                detect.norm(words).startswith(FOLLOW_UP) or (detect.looks_like_request(words) and not detect.guess(words))) and (
                detect.norm(words) not in detect.norm(p["words"]) and detect.similar(words, p["words"]) < 0.85):
            joined = " ".join(f"{p['words']} {words}".split())  # a spoken follow-up ("also show how many courses...") adds to the request
            text, fresh = joined, joined
            words = joined
        elif not detect.looks_like_request(words):
            return None  # talk, not a request ("sounds good, I'll get back to you"): it never replaces the request waiting for a dot
        elif source == "captions" and not detect.guess(words):
            return None  # speech must name what is wanted (SQL, a program, an app, a report): people say "I need" and "make" all the time
        self.state.pending = {"source": source, "text": text, "image": image, "fresh": fresh, "chat": chat, "at": datetime.now().isoformat(timespec="seconds"),
                              "words": " ".join(words.split())[:1200]}
        self.say_pending()
        self.save_state()
        return None

    def say_pending(self, why: str = "") -> None:
        """PENDING: with the kind ClientRequest thinks it is, so Fred sees its reading before he acts."""
        p = self.state.pending
        kind = detect.guess(p["words"])
        if detect.looks_like_question(p["words"]) and not any(f" {v} " in f" {detect.norm(p['words'])} " for v in ASKS_FOR):
            kind = "question"  # "how would you design the tables...?" is a question, not a request for SQL
        label = f"{kind.upper()}?" if kind else "?"
        event("PENDING", f"{label} {NAMES.get(p['source'], p['source'])}: {p['words'][:200]}{why}  (. to draft · .s .p .r .q to choose · : to correct)",
              every=0)

    def pending_or_heard(self) -> dict | None:
        """The waiting request, or else the last thing heard (3 minutes), made the waiting request."""
        if self.state.pending:
            return self.state.pending
        if self.last_speech and (datetime.now() - self.last_speech["at"]).total_seconds() <= 180:
            t = self.last_speech["text"]
            self.state.pending = {"source": "captions", "text": t, "image": None, "fresh": t, "chat": None,
                                  "at": datetime.now().isoformat(timespec="seconds"), "words": t[:1200]}
            return self.state.pending
        return None

    def correct(self, words: str) -> dict | None:
        """: <words> or .s <words>: Fred's correction of what ClientRequest read or heard ("SQL query, students over 35")."""
        p = self.pending_or_heard()
        if not p:
            event("SKIPPED", "nothing to correct yet: no request is waiting and nothing was heard in the last 3 minutes", every=0)
            return None
        base = p.setdefault("original", p["words"])
        p["words"] = f"{base} (Fred's correction: {words.strip()[:400]})"
        p["fresh"] = p["words"]
        if p.get("chat"):
            p["chat"] = p["words"]
        p["extra"] = [f"Fred corrects what was read or heard; his words win: {words.strip()[:400]}"]
        self.say_pending()
        self.save_state()
        return p

    def _anchors(self, words: str) -> bool:
        """":sta": a few letters that start a line on the screen point at that part of it (the older use of :)."""
        screen = (self.last_seen or {}).get("text", "")
        return len(words.split()) == 1 and len(words) <= 12 and bool(screen) and detect.find_block(screen, words) is not None

    @staticmethod
    def _recent(p: dict, seconds: float) -> bool:
        try:
            return (datetime.now() - datetime.fromisoformat(p["at"])).total_seconds() <= seconds
        except (KeyError, ValueError):
            return False

    # ---------- commands ----------
    def command(self, prefix: str, arg: str, source: str = "terminal") -> dict:
        res = commands.run(prefix, arg, self.state, self.rules, self.store)
        fixing = prefix == ":" and "explain" in res and bool(res["explain"]) and not self._anchors(res["explain"]) and bool(self.pending_or_heard())
        say = f"correction of the waiting request: {res['explain'][:120]} (type . to draft it)" if fixing else res["say"]
        event("RULE", f"{prefix} {arg}".strip() + f" ({NAMES.get(source, source)}): {say}", every=0)
        if res.get("show"):
            for line in self.show(res["show"]):
                event("RULE", line, every=0)
        if res.get("correct"):
            self.correct(res["correct"])
        if res.get("draft"):
            self.draft_now(**res["draft"])
        if "explain" in res:
            if fixing:
                self.correct(res["explain"])  # ": SQL query, students over 35": a correction of the request, drafted on the dot
            else:
                self.explain(res["explain"])
        if "note" in res:
            self.write_note(**res["note"])
        if "ask" in res:
            if prefix == ".question":  # .q: the waiting request (or the last thing heard) is the question
                p = self.pending_or_heard()
                if p:
                    self.question = {"text": p["words"], "source": p["source"], "context": p.get("text") or p["words"],
                                     "at": datetime.now().isoformat(timespec="seconds")}
                    self.listening = None
                    self.state.pending = None
            self.ask(**res["ask"])
        self.save_state()
        return res

    def show(self, what: str) -> list[str]:
        if what == "help":
            return [x.strip() for x in commands.__doc__.splitlines()[2:] if x.strip()]
        if what == "rules":
            defaults = set(R.expand(["default"], self.rules))
            return [f"{n}: {r['does']} {r.get('kind') or r.get('mode') or ', '.join(r.get('items', [])) or r.get('text', '')[:60]}"
                    + (" (default)" if n in defaults else "") for n, r in sorted(self.rules.items())]
        st = self.state
        return [f"mode {st.mode}; inputs {', '.join(st.sources)}; session rules {', '.join(st.session_rules) or 'none'}; "
                f"instructions {len(st.instructions)}; pending: {(st.pending or {}).get('words', 'nothing')[:80]}"]

    def draft_now(self, kind: str | None = None, defaults_only: bool = False) -> dict | None:
        had = self.state.pending
        p = self.pending_or_heard()  # Fred's dot says it was a request, even when speech was misheard ("UL quarry" for "SQL query")
        if p and not had:
            self.say_pending("  [the last thing heard, drafted because you typed a dot]")
        if not p:
            event("SKIPPED", "nothing to draft yet: no new request has been seen since the session started", every=0)
            return None
        r = self._draft(p["source"], p["text"], p.get("image"), p.get("fresh", ""), p.get("chat"), force=True, kind=kind, defaults_only=defaults_only,
                        extra=p.get("extra"))
        if r and r["result"] == "drafted":
            self.state.pending = None
        elif r:
            event("SKIPPED", "couldn't tell what kind of request this is: type . sql, . program or . react", alert=True, every=0)
        self.save_state()
        return r

    # ---------- the conversation, read continuously (iteration.002) ----------
    def live(self, source: str, text: str) -> None:
        """Every snapshot of the meeting or Live Captions: new caption and chat lines, in order; a growing caption line replaces the last."""
        if source not in self.state.sources:
            return
        for line, grows in self.readers[source].update(text):
            if self.transcript:
                self.transcript.add(source, line, grows)
            if grows and self.heard and self.heard[-1][0] == source:
                self.heard[-1] = (source, line)
            else:
                self.heard = (self.heard + [(source, line)])[-400:]
            if detect.looks_like_question(line) and not self.listening:
                self.question = {"text": line, "source": source, "context": text[-5000:], "at": datetime.now().isoformat(timespec="seconds")}
            if source == "captions":  # speech in the room: a possible request (manual: PENDING), never a command
                self.candidate(source, text, None, fresh=line)

    def speech(self, updates: list[tuple]) -> None:
        """What the listener heard (src "mac": the Mac's sound, "mic": the microphone): the transcript grows with it; each finished line is
        printed as HEARD, kept as the conversation, and may be a request (PENDING in manual mode) or a question. Speech is never a command."""
        for u in updates:
            if u[0] == "ready":
                what = "the microphone" if u[1].get("src") == "mic" else "the Mac's sound"
                event("OK", f"listening to {what} (speech to text on this Mac; only the transcript is kept)", every=0)
            elif u[0] == "error":
                event("PROBLEM", f"listening: {u[1]}", alert=True, every=600)
            elif "captions" not in self.state.sources:
                continue
            elif u[0] == "drop":
                if self.transcript:
                    self.transcript.drop(f"{u[1]}:{u[2]}")
            elif u[0] in ("grow", "done", "revise"):
                _, src, seg, text = u
                if self.transcript:
                    self.transcript.add("mic" if src == "mic" else "speech", text, key=f"{src}:{seg}")
                if u[0] == "done":
                    event("HEARD", ("(mic) " if src == "mic" else "") + text[:300], every=0)
                    self.last_speech = {"text": text, "at": datetime.now()}
                    self.heard = (self.heard + [("captions", text)])[-400:]
                    if detect.looks_like_question(text) and not self.listening:
                        self.question = {"text": text, "source": "captions", "context": text, "at": datetime.now().isoformat(timespec="seconds")}
                    self.candidate("captions", text, None, fresh=text)

    # ---------- questions and answers (:n :o :y :m) ----------
    def hear(self, source: str, new_text: str, screen: str) -> None:
        """Remember new text (the conversation) and the latest question in it."""
        lines = [x.strip() for x in (new_text or "").splitlines() if x.strip()]
        if not lines:
            return
        self.heard = (self.heard + [(source, x) for x in lines])[-400:]
        whole = " ".join(lines)
        found = whole if detect.looks_like_question(whole) and len(whole) < 600 else next((x for x in reversed(lines) if detect.looks_like_question(x)), None)
        if found and not self.listening:
            self.question = {"text": found, "source": source, "context": screen[-5000:], "at": datetime.now().isoformat(timespec="seconds")}
            self.save_state()

    def ask(self, mode: str, anchor: str = "") -> dict | None:
        if self.look:
            try:
                self.look()  # what was just said: read the live windows now, not at the next pause
            except Exception as exc:  # noqa: BLE001
                log(f"fresh look failed: {exc}")
        q = self.question
        if anchor:
            block = detect.find_block((self.last_seen or {}).get("text", ""), anchor) if self.last_seen else None
            q = {"text": block or anchor, "source": (self.last_seen or {}).get("source", "terminal"), "context": (self.last_seen or {}).get("text", "")}
        if mode == "o" and self.listening:
            q = q if anchor else self.listening["question"]
        if not q:
            event("SKIPPED", "no question seen yet: type :o and the first words of the question (:o how do you...)", every=0)
            return None
        if mode == "n":
            event("ANSWER", f"you answer this one; I stay out: {q['text'][:120]}", every=0)
            self.question, self.listening = None, None
            self.save_state()
            return None
        if mode in ("y", "m"):
            self.listening = {"mode": mode, "question": q, "since": len(self.heard)}
            event("ANSWER", f"listening to your answer ({'full answer' if mode == 'y' else 'comments'} on :o): {q['text'][:120]}", every=0)
            self.save_state()
            return None
        how, said = "o", ""
        if self.listening:
            how = self.listening["mode"]
            said = "\n".join(x for _, x in self.heard[self.listening["since"]:] if x.strip() and x.strip() != q["text"].strip())
        return self._answer(q, how, said)

    def _answer(self, q: dict, how: str, said: str) -> dict | None:
        from clientrequest import answers
        try:
            a = answers.ask(q["text"], q.get("context", ""), said, how, self.brain.write)
        except Exception as exc:  # noqa: BLE001
            event("PROBLEM", f"couldn't write the answer: {str(exc)[:120]}", alert=True, every=0)
            return None
        folder = answers.conversation(self.brain.out, self._conversation_folder())
        self._conversation_folder(folder.name)
        now = datetime.now()
        path = answers.save(folder, answers.render(answers.next_number(folder), folder.name, q["text"], a, how, said, now))
        answers.feed(self.brain.out, now, path, q["text"])
        self.alert("ClientRequest", f"Answer written ({folder.name}/{path.name}): {a['title']}")
        if self.opener:
            self.opener(path)
        self.question, self.listening = None, None
        self.save_state()
        return {"result": "answered", "file": str(path), "title": a["title"]}

    def _conversation_folder(self, set_to: str | None = None) -> str | None:
        """One Annn folder per session (kept across watcher restarts in the same session)."""
        conv, sess = STATE / "conversation.json", STATE / "session.json"
        session = sess.read_text().strip() if sess.exists() else "none"
        if set_to:
            conv.write_text(json.dumps({"session": session, "folder": set_to}))
            return set_to
        if conv.exists():
            c = json.loads(conv.read_text())
            if c.get("session") == session and (self.brain.out / c.get("folder", "")).is_dir():
                return c["folder"]
        return None

    def write_note(self, text: str, doc: bool = False) -> dict | None:
        """:note / :doc: DailyNotes writes the note (label from-clientrequest); for :doc, DailyDocuments writes a Google Doc with the same
        content and each links to the other. ClientRequest only asks, on the Daily suite's event bus; track() reports when it is done."""
        text = (text or (self.state.pending or {}).get("words", "")).strip()
        if not text:
            event("SKIPPED", "nothing to write: say what the note should hold (:note the client wants...)", every=0)
            return None
        if not self.emit:
            event("PROBLEM", "can't reach the Daily suite to write the note", alert=True, every=0)
            return None
        rid = f"cr-{datetime.now():%Y%m%d%H%M%S}-{len(self.notes_out)}"
        title = text.splitlines()[0][:80]
        self.emit([{"spec": "daily-event/1", "source": "clientrequest", "type": "clientrequest.note.requested", "id": rid,
                    "time": datetime.now().astimezone().isoformat(timespec="seconds"), "user": "fred", "origin": "suite", "subject": f"clientrequest:{rid}",
                    "data": {"title": title, "text": text[:20000], "doc": doc}}])
        rec = {"id": rid, "title": title, "doc": doc, "at": time.monotonic(), "note": None, "doc_url": None}
        self.notes_out.append(rec)
        return rec

    def track(self, items: list[dict]) -> None:
        """Report the notes (and documents) asked for as they appear: NOTE: when the note is written, DOC: when the Google Doc is linked."""
        for rec in list(self.notes_out):
            n = next((i for i in items if i.get("link") == f"clientrequest:{rec['id']}" and not i.get("deleted_at")), None)
            if n and not rec["note"]:
                rec["note"] = n["id"]
                event("NOTE", f"DailyNote written: {rec['title']}  https://ffjconsultingllc.com/docs2/dailynotes/#note-{n['id']}", every=0)
            if n and rec["doc"]:
                m = re.search(r"Document: .*?(https://\S+)", str(n.get("body", "")))
                if m:
                    event("DOC", f"Google Doc linked both ways: {rec['title']}  {m.group(1)}", every=0)
                    self.notes_out.remove(rec)
                    continue
            if n and not rec["doc"]:
                self.notes_out.remove(rec)
                continue
            if time.monotonic() - rec["at"] > 180:
                event("PROBLEM", f"the {'document' if rec['doc'] and rec['note'] else 'note'} for {rec['title']!r} hasn't appeared after 3 minutes", alert=True, every=0)
                self.notes_out.remove(rec)

    def explain(self, words: str) -> dict | None:
        """... or : from Fred. Alone: draft from the whole screen. Letters that start a line on screen: that part is the request.
        Anything else: a hint that guides the draft (and its kind, if it names one)."""
        seen = self.last_seen or (self.state.pending and {k: self.state.pending.get(k) for k in ("source", "text", "image")})
        if not seen or not seen.get("text"):
            event("SKIPPED", "nothing on screen to explain yet: open the meeting, a note or a document first", every=0)
            return None
        text, src = seen["text"], seen["source"]
        block = detect.find_block(text, words) if words else None
        hint = [] if (block or not words) else [f"Fred explains what the client is asking for: {words[:500]}"]
        kind = detect.guess(words) if hint else None
        if hint and kind and not any(w in f" {words.lower()} " for w in (" sql ", " sal ", " query ", " report ", " python ", " program ", " script ", " react ", " ui ")):
            kind = None  # a verb alone ("I see you want...") doesn't choose the kind
        fresh = block or ((self.state.pending or {}).get("words") if hint and self.state.pending else None) or text
        event("RULE", f"explanation: using {'the part that starts with ' + repr(words[:30]) if block else 'the whole ' + NAMES.get(src, src)}"
              + (f", as {kind.upper()}" if kind else "") + (", with your hint" if hint else ""), every=0)
        r = self._draft(src, text, seen.get("image"), fresh, None, force=True, kind=kind, extra=hint)
        if r and r["result"] == "drafted":
            self.state.pending = None
        elif r:
            event("SKIPPED", "couldn't tell what kind of request this is: add . sql, . program or . react", alert=True, every=0)
        self.save_state()
        return r

    def _draft(self, source, text, image, fresh, chat, force, kind=None, defaults_only=False, extra=None) -> dict:
        def instr(k):
            return commands.instructions_for(k, self.state, self.rules, defaults_only) + list(extra or [])
        try:
            r = handle(self.brain, text, image, force=force, fresh=fresh, chat=chat, kind=kind, instructions=instr, source=source)
        except ValueError as exc:  # the model returned nothing usable: say so, keep the request waiting
            event("PROBLEM", f"the draft failed: {str(exc)[:120]}; try again with . or . sql / . program / . react", alert=True, every=0)
            return {"result": "failed"}
        log(f"{source}: {r}")
        if r["result"] == "drafted":
            self.alert("ClientRequest", f"New {r['kind'].upper()} draft ({r['version']}): {r['title']}")
            if self.opener:
                self.opener(Path(r["file"]))
        return r

    def read_commands(self) -> None:
        """Lines sent by the session terminal and the UI."""
        if not COMMANDS_FILE.exists():
            return
        size = COMMANDS_FILE.stat().st_size
        if size < self.cmd_pos:
            self.cmd_pos = 0
        if size == self.cmd_pos:
            return
        with COMMANDS_FILE.open() as f:
            f.seek(self.cmd_pos)
            lines = f.read().splitlines()
        self.cmd_pos = size
        for ln in lines:
            try:
                msg = json.loads(ln)
            except ValueError:
                continue
            if msg.get("line") == "reload":
                self.reload()
                event("RULE", "rules reloaded", every=0)
                continue
            c = commands.parse(str(msg.get("line", "")), bare=msg.get("from") in ("terminal", "ui"))
            if c:
                self.command(*c, source=str(msg.get("from", "terminal")))
            elif msg.get("from") in ("terminal", "ui"):
                event("RULE", f"not a command: {str(msg.get('line', ''))[:60]} (type . help)", every=0)

    def save_state(self) -> None:
        STATE.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({**self.state.as_dict(), "question": (self.question or {}).get("text"),
                                   "listening": (self.listening or {}).get("mode"), "rules": self.rules, "defaults": R.expand(["default"], self.rules),
                                   "updated": datetime.now().isoformat(timespec="seconds")}, indent=1))
        tmp.replace(STATE_FILE)


def send(line: str, who: str = "terminal") -> None:
    """Hand a command line to the running engine (used by the session terminal and the UI)."""
    STATE.mkdir(parents=True, exist_ok=True)
    with COMMANDS_FILE.open("a") as f:
        f.write(json.dumps({"line": line, "from": who}) + "\n")


def run(cfg: dict) -> int:  # noqa: C901 - the loop and its guards read best in one place
    from clientrequest import bedrock, capture, sources
    root = Path(__file__).resolve().parents[2]
    brain = Brain(root / cfg["output_dir"], bedrock.model(cfg["check_model"], cfg["aws_profile"], cfg["region"], 600),
                  bedrock.model(cfg["draft_model"], cfg["aws_profile"], cfg["region"]), cfg["same_request_ratio"])
    if not capture.allowed():
        marker = STATE / "asked-permission"
        if not marker.exists() or time.time() - marker.stat().st_mtime > 300:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.touch()
            capture.ask_permission()
            event("PROBLEM", "one-time step: in the Settings window that just opened, turn on ClientRequest (Screen & System Audio Recording); "
                             "it continues by itself", alert=True, every=0)
        time.sleep(15)
        return 3
    try:
        store = R.SSMStore(cfg["aws_profile"], cfg["region"], cfg.get("rules_prefix", R.PREFIX))
    except Exception:  # noqa: BLE001
        store = R.MemoryStore()
    import boto3
    bus = boto3.Session(profile_name=cfg["aws_profile"], region_name=cfg["region"]).client("events")

    def emit(entries: list[dict]) -> None:
        r = bus.put_events(Entries=[{"EventBusName": cfg.get("suite_bus", "daily-suite"), "Source": "clientrequest", "DetailType": e["type"],
                                     "Detail": json.dumps(e)} for e in entries])
        if r.get("FailedEntryCount"):
            raise RuntimeError("the Daily suite's event bus refused the note")
    eng = Engine(cfg, brain, store, opener=lambda p: open_in_editor(cfg.get("open_with", ""), p), emit=emit)
    notes = sources.LabeledNotes(sources.dailynotes_query(cfg["aws_profile"], cfg["region"], cfg.get("notes_table", "dailynotes")),
                                 cfg.get("notes_label", "clientrequest"))
    stop = {"now": False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))
    live_shot = Path(tempfile.mkdtemp()) / "live.png"

    def look() -> None:
        wins_now = capture.windows()
        for src in LIVE_SOURCES:
            w = capture.pick(wins_now, cfg["sources"].get(src, []), min_area=20_000 if src == "captions" else 200_000)
            if w and capture.snapshot(w["id"], live_shot):
                eng.live(src, capture.read_text(live_shot))
    eng.look = look
    ears = L.Listener(cfg)
    if not L.EXE.exists():
        event("WAIT", "the listener isn't built: python3 scripts/build-listen.py (speech to text for the transcript)", every=0)
    event("OK", f"watching started (mode {eng.state.mode}; inputs: meeting and its captions, DailyNotes, documents, notes labeled ClientRequest, "
                "the Mac's sound)", alert=True, every=0)
    windows_seen: dict[str, str | None] = {s: None for s in SCREEN_SOURCES}
    missing_since, failures = None, 0
    with tempfile.TemporaryDirectory() as tmp:
        shot = Path(tmp) / "screen.png"
        while not stop["now"]:
            try:
                eng.read_commands()
                if "captions" in eng.state.sources:
                    ears.ensure()
                    eng.speech(ears.read())
                if time.monotonic() - eng.reloaded > 60:
                    eng.reload()
                wins = capture.windows()
                if wins and not any(w["title"] for w in wins):
                    event("PROBLEM", "can't read window titles: Screen Recording is off for ClientRequest", alert=True)
                for src in SCREEN_SOURCES:
                    if src not in eng.state.sources:
                        continue
                    win = capture.pick(wins, cfg["sources"][src] if "sources" in cfg else cfg["windows"])
                    if src == "meet":
                        missing_since = None if win else (missing_since or time.monotonic())
                        if not win and time.monotonic() - missing_since > 30:
                            event("WAIT", "no meeting window: open Google Meet (or Zoom, Teams or Webex) in front", alert=bool(windows_seen["meet"]), every=600)
                    if not win:
                        windows_seen[src] = None
                        continue
                    if windows_seen[src] != win["title"]:
                        windows_seen[src] = win["title"]
                        event("OK", f"watching the {NAMES[src]}: {win['app']} - {win['title'][:50]}", every=0)
                    if not capture.snapshot(win["id"], shot):
                        continue
                    first = not eng.steady[src].acted
                    raw = capture.read_text(shot)
                    if src in LIVE_SOURCES:
                        eng.live(src, raw)  # captions and chat, every snapshot
                    text = eng.steady[src].feed(raw)
                    if text:
                        eng.screen(src, text, shot.read_bytes(), first=first)
                if "captions" in eng.state.sources:
                    cw = capture.pick(wins, cfg["sources"].get("captions", []), min_area=20_000)
                    if windows_seen.get("captions") != (cw or {}).get("title", None if not cw else ""):
                        windows_seen["captions"] = (cw or {}).get("title") if cw else None
                        if cw:
                            event("OK", f"reading Live Captions: {cw['app']} - {cw['title'][:40]}", every=0)
                    if cw and capture.snapshot(cw["id"], shot):
                        eng.live("captions", capture.read_text(shot))
                if "data" in eng.state.sources:
                    eng.notes(notes.changes())
                if eng.notes_out:
                    eng.track(notes.last_items or notes.query())
                failures = 0
            except KeyboardInterrupt:
                break
            except Exception as exc:  # noqa: BLE001 - one bad frame or a network blip must not stop the watcher
                failures += 1
                log(f"error: {type(exc).__name__}: {str(exc)[:200]}")
                why = "can't reach AWS" if any(w in f"{type(exc).__name__} {exc}" for w in ("Endpoint", "Credential", "Token", "Throttl", "AccessDenied", "Connect")) else "a step failed"
                event("PROBLEM", f"{why}: {str(exc)[:120]}", alert=True)
                time.sleep(min(10 * failures, 60))
            time.sleep(cfg["interval_seconds"])
    ears.stop()
    event("OK", "watching stopped", every=0)
    return 0
