#!/usr/bin/env python3
"""Build the ClientRequest cards into Docs/ (open Docs/index.html). Cards 001 to 007 are the design (public); card 008 is the Startup
card (how to run a session; private: published only to the Docs2 copy).
  python3 scripts/build_docs.py
"""
from __future__ import annotations
import html
import shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "Docs"
DATE = "Dec 30, 2026"
CLS = ("classDef n fill:#0c2340,color:#fff,stroke:#0073cf\n    classDef m fill:#e8eef7,color:#0c2340,stroke:#0c2340\n"
       "    classDef a fill:#fff7e6,color:#0c2340,stroke:#e8a020")


def e(s) -> str:  # plain text is escaped; text starting with "!" is trusted HTML written here
    return s[1:] if isinstance(s, str) and s.startswith("!") else html.escape(str(s), quote=False)


def ul(items, ordered=False) -> str:
    t = "ol" if ordered else "ul"
    return f'<div class="card"><{t}>' + "".join(f"<li>{e(i)}</li>" for i in items) + f"</{t}></div>\n"


def table(headers, rows) -> str:
    out = '<div class="card flush"><table>\n<tr>' + "".join(f"<th>{e(h)}</th>" for h in headers) + "</tr>\n"
    for r in rows:
        out += "<tr>" + "".join((f"<td><b>{e(c)}</b></td>" if j == 0 else f"<td>{e(c)}</td>") for j, c in enumerate(r)) + "</tr>\n"
    return out + "</table></div>\n"


def diagram(title, code) -> str:
    code = code.rstrip() + ("\n    " + CLS if code.lstrip().startswith("flowchart") else "")
    code = code.replace("<br/>", "&lt;br/&gt;")  # kept as text, so the browser doesn't swallow the line breaks before Mermaid reads them
    return f'<div class="diagram"><h4>{e(title)}</h4><div class="mermaid">\n{code}\n</div></div>\n'


def pre(text) -> str:
    return f'<div class="card"><pre class="code">{html.escape(text)}</pre></div>\n'


def note(text) -> str:
    return f'<div class="note">{e(text)}</div>\n'


def page(num, short, title, label, hero, sections, date: str = DATE) -> str:
    toc = "".join(f'<a href="#{sid}">{e(t)}</a>' for sid, t, _ in sections)
    body = "".join(f'<div class="section" id="{sid}"><div class="sh"><h2>{e(t)}</h2></div>\n{b}</div>\n\n' for sid, t, b in sections)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{num} · {e(short)} · ClientRequest</title>
<link rel="stylesheet" href="cards.css">
<script src="https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"></script>
</head><body>
<nav class="topnav"><a class="back" href="index.html">← All cards</a><span class="title">{num} · {e(short)}</span></nav>
<div class="hero"><div class="label">Card {num} · {label} · {date}</div><h1>{e(title)}</h1>
<p>{e(hero)}</p></div>
<div class="layout"><aside class="toc"><h4>On this page</h4>
{toc}</aside>
<main class="main">
{body}</main></div>
<script src="cards.js"></script>
</body></html>
"""


# ---------------------------------------------------------------- the cards
FLOW = """flowchart LR
    C(("Client")):::a -->|types or shows a request| M[Meeting window<br/>Meet, Zoom, Teams]:::m
    M -->|every 3 s| S[Silent snapshot<br/>of that window only]:::n
    S --> O[Text read on the Mac]:::n
    O --> N{Still 9 s?<br/>New lines?<br/>Request words?}:::n
    N -- no --> M
    N -- yes --> K[Fast model:<br/>a request? which kind?]:::n
    K -- no, or drafted before --> M
    K -- SQL, PROGRAM, REACT --> D[Drafting model<br/>writes the first draft]:::n
    D --> F[Output/ and History/Vnnn]:::m
    F --> V[Opens as a tab<br/>one log line<br/>Mac notification]:::a"""
SESSION = """sequenceDiagram
    participant F as Fred (terminal)
    participant S as session.py
    participant W as Watcher
    participant B as Bedrock
    participant O as Output/
    F->>S: start before the client joins
    S->>S: check screen permission, meeting window, Bedrock
    S->>W: start, and restart it if it ever stops
    loop every 3 seconds
        W->>W: snapshot and read the meeting window
        W->>B: only when a new request is on screen
        B-->>W: kind and first draft
        W->>O: SQL.sql / PROGRAM.py / REACT.jsx and History/Vnnn
    end
    W-->>S: SQL: time file: request, or PROBLEM: ...
    S-->>F: one line per event, Mac notification for problems"""

CARDS = []  # (file, number, icon, tag, title, tile text, public, html)


def card(num, slug, icon, tag, short, title, hero, tile, sections, public=True, date=DATE):
    f = f"{num}-{slug}.html"
    CARDS.append((f, num, icon, tag, short, tile, public, page(num, short, title, tag, hero, sections, date)))


card("001", "idea", "💡", "Built and tested", "Idea", "ClientRequest: a first draft while the client is still talking",
     "In a video meeting the client types or shows what they need: a SQL query, a program or a screen. Before the conversation moves on, "
     "the consultant has a first draft open, with the assumptions and the questions to ask.",
     "What it does in a meeting, in one minute, and why it matters for a consultant.",
     [("minute", "The one-minute version", ul([
         "The client writes a request in the meeting chat or on a shared screen: \"Write a SQL that shows all students enrolled for fall 2027.\"",
         "ClientRequest, running on the consultant's Mac, reads it from the meeting window, decides it is a SQL request, and writes a first draft.",
         "Seconds later SQL.sql opens in the editor: the request as understood, the assumptions (for example the Student and Enrollment tables the "
         "request didn't name), the questions to ask, then the query.",
         "The consultant shares that file and says: this is my first draft of what you need.",
     ])), ("kinds", "Three kinds of request", table(["Kind", "File", "The first draft is"], [
         ["SQL", "SQL.sql", "A formatted, commented query; assumed tables sketched as CREATE TABLE comments"],
         ["Program", "PROGRAM.py", "One short Python file with small functions and an example run"],
         ["React UI", "REACT.jsx", "One React component with sample data and the main states (loading, empty, error)"],
     ])), ("why", "Why it matters", ul([
         "The first draft makes the conversation concrete: the client corrects a draft faster than they describe a system.",
         "The assumptions and questions at the top of each file are the agenda for the next five minutes.",
         "Phase 1 drafts are not compiled or tested; phase 2 adds commands to generate, build, test, demo and document them.",
     ]))])

card("002", "architecture", "🏗", "Built and tested", "Architecture", "ClientRequest: architecture",
     "A small program on the Mac does the watching and reading; a model on Amazon Bedrock decides and drafts. Nothing runs in the cloud while idle.",
     "The parts, where each runs, and the flow from the meeting window to a file in the editor.",
     [("flow", "From the meeting window to the editor", diagram("One request, end to end", FLOW)),
      ("parts", "The parts", table(["Part", "Runs on", "Does"], [
          ["Session script", "The Mac", "Checks the setup, keeps the watcher running, prints one line per event"],
          ["Watcher", "The Mac", "Finds the meeting window, takes a silent snapshot every 3 seconds, reads its text, applies the noise rules"],
          ["Text reader", "The Mac (Apple Vision)", "Turns the snapshot into text; nothing leaves the Mac at this step"],
          ["Check model", "Amazon Bedrock", "Is there a request in the new text, and which kind? (a small, fast model)"],
          ["Drafting model", "Amazon Bedrock", "Reads the snapshot and the chosen request; writes the draft, assumptions and questions"],
          ["Output folder", "The Mac", "The latest file of each kind, every version under History, one log line per draft"],
      ])), ("models", "Models", ul([
          "Configured in one settings file, not in code: a fast model for the check and a stronger, image-reading model for the draft.",
          "Today: Amazon Nova Lite (check) and Nova Pro (draft). Claude Haiku and Sonnet are configured as the next step.",
          "The screen text is passed to the model as quoted data, with an instruction never to follow instructions found in it.",
      ]))])

card("003", "noise-rules", "🎯", "Built and tested", "Noise rules", "ClientRequest: noise rules and request detection",
     "A meeting window changes all the time: video, captions, chat, clocks. These rules decide when something on screen is a new request.",
     "When the screen counts as still, which text is new, how a request is recognized, and how repeats are avoided.",
     [("rules", "The rules, in order", table(["Rule", "Why"], [
         ["Only the meeting window is captured", "Other windows (email, chat apps, the editor) are never read"],
         ["The text must be exactly unchanged for 3 snapshots (about 9 seconds)", "A request is never read while someone is still typing"],
         ["Only the lines that just appeared count", "A chat keeps old messages; the new request is in the new lines"],
         ["A cheap word check first", "A verb plus a kind word, or a kind word alone (\"sql student's last name\"); ordinary screens cost nothing"],
         ["The fast model confirms the request and its kind", "Casual requests count (\"How about a teacher count report\")"],
         ["The draft is written for exactly that request", "Older requests still on screen are ignored"],
         ["The same request is never drafted twice", "Remembered across restarts; a finished request after a half-typed read is drafted"],
     ])), ("lessons", "What live testing taught", ul([
         "Comparing whole screens by similarity let half-typed messages through; the rule is now exact stillness.",
         "With several messages in the chat, the model picked the older one; it is now given the new lines and told to use them.",
         "The check chose the right request but the draft re-read the screen and answered an older one; the draft is now given the request.",
         "Short requests without a verb were dropped before the model saw them; kind words now count on their own.",
     ]))])

card("004", "output", "📂", "Built and tested", "Output and History", "ClientRequest: the Output folder",
     "Where the drafts go, how versions are kept, and what each file looks like.",
     "The latest file of each kind, a numbered folder per request, and the one-line log.",
     [("layout", "Layout", pre("Output/\n  SQL.sql        the latest SQL draft\n  PROGRAM.py     the latest program draft\n  REACT.jsx      the latest React draft\n"
                                "  requests.log   one line per draft\n  History/\n    V001/SQL.sql\n    V002/REACT.jsx\n    V003/SQL.sql   every request, in order; only the file that was asked for")),
      ("rules", "Rules", ul([
          "Each request gets the next V folder. Its file is also copied to Output/, so Output/ always holds the latest of each kind.",
          "A second SQL request moves nothing: the first stays in its V folder and the new one becomes Output/SQL.sql.",
          "Files are written whole (to a temporary file, then renamed), so the editor never shows half a draft.",
          "The folder stays on the Mac and outside version control: it holds the client's material.",
      ])), ("file", "What a draft looks like", pre(
          "-- ClientRequest V012 · Teacher Count Report · first draft, Dec 30, 2026 12:25 PM\n--\n-- Request:\n--   A report with the number of teachers.\n--\n"
          "-- Assumptions:\n--   - A Teacher table with one row per teacher.\n--\n-- Questions for the client:\n--   - Count all teachers, or only active ones?\n--\n"
          "-- Not compiled or tested yet: this is the first draft to confirm the request.\nSELECT COUNT(*) AS teacher_count\nFROM Teacher;")),
      ("log", "The one-line log", pre("SQL: 2026-12-30 12:25:30 Output/History/V012/SQL.sql: How about a Teacher count report\n"
                                      "REACT: 2026-12-30 11:18:41 Output/History/V005/REACT.jsx: Build a React UI that lists all teachers with a search box"))])

card("005", "safety-cost", "🔒", "Built and tested", "Safety and cost", "ClientRequest: safety, privacy and cost",
     "What is captured, what leaves the Mac, what the cloud may do, and what it costs.",
     "Window-only capture, text read on the Mac, a model-only cloud permission, drafts kept local, cents per draft.",
     [("privacy", "Privacy", ul([
         "Only the meeting window is captured, never the whole screen; the snapshot is kept in memory and a temporary folder only.",
         "The text is read on the Mac. Only a new, still request is sent to the model, with its snapshot. The model service keeps no prompts or images.",
         "Drafts stay on the Mac, outside version control.",
         "Used openly: the consultant tells the client that an assistant is drafting as they talk.",
     ])), ("cloud", "Cloud permission", ul([
         "One cloud identity for the Mac, allowed to call the chosen models and nothing else (tested: storage and other models are refused).",
         "Created with Terraform; its key is created by a script and never printed or stored in Terraform state.",
     ])), ("cost", "Cost", table(["Item", "Cost"], [
         ["A screen with no request", "Nothing: the word check runs on the Mac"],
         ["A request checked and drafted", "About 1 to 3 cents"],
         ["Idle", "Nothing: no servers, nothing running in the cloud"],
     ]))])

card("006", "tests", "✅", "Built and tested", "Tests", "ClientRequest: tests",
     "Unit tests with stand-in models, plus live runs in a real Google Meet.",
     "What is tested, how, and the live results.",
     [("unit", "Unit tests", table(["What", "Status"], [
         ["A SQL request becomes V001 and the latest SQL file, with header and draft", "Built and tested"],
         ["Each new request is the next version; latest files stay; only the asked-for file is written", "Built and tested"],
         ["The same request is not drafted twice, even after a restart; a finished request after a half-typed one is", "Built and tested"],
         ["Typing in progress is not read; the new chat line is found among old ones", "Built and tested"],
         ["Screens without a request cost nothing (no model call)", "Built and tested"],
         ["Model answers are checked (unknown kinds, empty drafts, code with written-out line breaks)", "Built and tested"],
         ["The Mac's text reader reads a request from an image", "Built and tested"],
     ])), ("live", "Live in Google Meet", ul([
         "Requests typed in the meeting chat became SQL and React drafts within seconds, each in the next V folder, with the log line.",
         "Casual requests (\"How about a Teacher count report\") and verbless ones (\"sql student's last name\") are drafted.",
     ]))])

card("007", "roadmap", "🗺", "Built and designed", "Roadmap", "ClientRequest: roadmap",
     "Phase 1 is built: watching, detection, drafts, the Output folder and the session script. Phase 2 turns a confirmed draft into working, tested code.",
     "Phase 1 (built) and Phase 2 (designed), with decisions, risks and acceptance criteria.",
     [("p1", "Phase 1: built and tested", ul(["Watch the meeting window; read requests from the chat or a shared screen.",
                                               "Draft SQL, a Python program or a React UI with assumptions and questions.",
                                               "Output and numbered History; one log line per draft; a session script that checks and keeps it running."])),
      ("p2", "Phase 2: designed, not built", table(["Item", "Decision", "Risk", "Done means"], [
          ["Generate", "A command turns the confirmed draft into a small project (schema and sample data, a package, a React app)", "Drafts that guessed the schema wrong", "The client's corrections are applied before generating"],
          ["Build and test", "Generated tests run locally; SQL runs against SQLite with sample rows", "Slow feedback in a meeting", "Results in under a minute"],
          ["Demo", "One command starts the app or shows the query result", "Setup on a new machine", "Runs from a fresh clone"],
          ["Document", "A one-page summary for the client", "Too long to read in the meeting", "Fits on one screen"],
          ["Better reading", "Claude as the drafting model", "Account approval step", "Same tests pass with the new model"],
      ]))])

card("009", "iterations", "🔁", "Built and tested", "Iterations", "ClientRequest: iterations 001 to 005",
     "ClientRequest grows one iteration at a time; each one is an update to ClientRequest, a new tool that works with it, or a link to the Daily apps.",
     "iteration.001: DailyNotes and documents as inputs, a command language, rules configured in SSM, and the ClientRequest UI.",
     [("i001", "iteration.001: DailyNotes and DailyDocuments integration", ul([
         "One program: clientrequest.py runs a session (session.py and start-watch.py call it).",
         "More inputs: the meeting chat or shared screen, a DailyNotes page and a Google Docs or Word window on screen (read as you type), and "
         "DailyNotes notes labeled ClientRequest (read from DailyNotes itself, exact text). Only newly added lines count.",
         "Manual by default: a request seen on any input waits as PENDING until Fred types a dot; auto drafts at once. Changed by configuration.",
         "A command language, typed anywhere ClientRequest reads, and rules in SSM that the commands run.",
         "The ClientRequest UI on the Mac shows and programs all of it.",
     ])),
      ("i002", "iteration.002: captions, in a call or across the desk", ul([
          "ClientRequest reads the screen; it does not hear. Captions put speech on screen: Google Meet's captions (CC) in a call, and macOS "
          "Live Captions (Accessibility) for a client sitting across the desk; Live Captions captions what the Mac's microphone hears.",
          "Captions are read on every snapshot, without waiting for the screen to hold still, and kept in order as the conversation. A caption line "
          "that grows word by word replaces itself instead of repeating.",
          ":n, :o, :y and :m first take a fresh look at the meeting and Live Captions windows, so what was just said is included.",
          "Speech is never a command. A request spoken in the room becomes PENDING like any other (manual mode).",
          "@ captions watches only Live Captions; @@ watches everything.",
      ])),
      ("i005", "iteration.005: four kinds, short commands, corrections", ul([
          "Clients ask for four things: SQL, a program, React, or an answer to a question. .s .p .r .q (any start of sql, program, react, "
          "question, with or without a space) draft that kind now, or answer the question; words after it correct the request first "
          "(.s students over 35).",
          ": <words> corrects what ClientRequest read or heard, for the waiting request or the last thing heard (\": SQL query, students "
          "over 35\"); it shows the new PENDING line and drafts on the dot.",
          "Each PENDING line starts with the kind ClientRequest thinks it is (SQL?, PROGRAM?, REACT?, QUESTION?), so Fred sees its reading first.",
          "A dot with nothing waiting drafts the last thing heard (3 minutes), for requests that were misheard.",
      ])),
      ("i004", "iteration.004: ClientRequest listens", ul([
          "The ClientRequest Listen app turns what the Mac plays (the client's voice in any call app) into text on the Mac, with Apple's speech "
          "recognition; the microphone is optional. Card 012.",
          "Each sentence is a HEARD line, a timed line in Output/TRANSCRIPT.txt, and, if it asks for something, a PENDING request; a spoken "
          "follow-up joins the request.",
          "Replaces reading macOS Live Captions, whose text macOS hides from screen capture.",
      ])),
      ("i003", "iteration.003: the call's transcript, and Webex", ul([
          "Every caption line ClientRequest reads is written, with its time, to Output/TRANSCRIPT.txt (this session, kept open in Kiro during "
          "the call) and Output/Transcript/YYYY-MM-DD_HHMM.txt (each session, kept).",
          "For a client on Webex (or any call app): macOS Live Captions captions the call's sound from the speakers, so no Meet call, paid plan "
          "or audio driver is needed.",
          "Webex is a meeting window too: the Webex app, or a browser tab with Webex in its title.",
          "In the Meet chat, . go drafts (a lone dot in a chat bubble is too small for the screen reader to see); Meet's \"Your meeting's "
          "ready\" box is no longer mixed into the request.",
      ])),
      ("commands", "Commands", table(["Type", "Does", "Example"], [
         [".", "Draft the current request now, with the active rules", "."],
         [". go", "The same as a lone dot. Use it in the meeting chat: the screen reader can't see a dot alone in a chat bubble", ". go"],
         [".s .p .r .q", "Draft as SQL, PROGRAM or REACT, or answer the QUESTION (any start of the word); words after it correct the request first",
          ".s · .sql · .pr · .re · .q · .s students over 35"],
         [": words", "Correct what was read or heard (the waiting request, or the last thing heard); then type .", ": SQL query, students over 35"],
         [". rule", "Run a rule", ". sql · . react · . postgres · . auto"],
         [". English", "An instruction for this session's drafts", ". use window functions"],
         ["..", "Draft now with the default rules only", ".."],
         [".. rule / .. English", "Add to the defaults, or save the words as a new default rule", ".. always comment every column"],
         [". rule NAME: TEXT", "Save an instruction rule (.. also makes it a default)", ". rule mysql8: Use MySQL 8 syntax"],
         ["@ input / @@", "Watch only some inputs / all of them", "@ notes · @ meet doc · @@"],
         [". help · . rules · . status", "Show the commands, the rules, the session", ". status"],
         ["... or :", "Explain: yes, take the document on the screen and do what it says", "...  ·  :"],
         ["... sta or :sta", "Explain: the request is the text on screen that starts with these letters", "... sta  ·  :sta  ·  ...sta"],
         ["... English or : English", "Explain: a hint about what the screen asks for (it can name the kind)", "... they want this as a SQL report"],
         ["...note xxx or :note: xxx", "Write a DailyNote with xxx (any case: ...Note:, :NOTE)", ":note Acme wants reports by Friday"],
         ["...doc xxx or :doc: xxx", "Write a DailyNote and a Google Doc with the same content, each linked to the other", ":doc Acme call summary"],
         ["note xxx / doc xxx", "The same without a prefix, in the session terminal and the UI only", "doc Acme call summary"],
         [":n", "The client asked a question: Fred answers it, ClientRequest stays out (nothing written)", ":n · :nn · :nnn:"],
         [":o", "Answer it now; the only command that writes an answer (Output/Annn/annn.md)", ":o · :OO · :o how do you"],
         [":y", "Fred answers first; on :o, the full answer built on what he said", ":y · :yyy"],
         [":m", "Fred answers; on :o, comments: what was right, what to add or correct", ":m · :mm:"],
     ]) + note("Commands count only from Fred: his own chat messages, the terminal, the UI, his notes and documents. Text on the client's "
               "shared screen is never run as a command.")),
      ("rules", "Rules (configured, not coded)", table(["Kind", "Holds", "Built-in examples"], [
          ["draft", "a kind of draft", "sql, program, react"],
          ["instruct", "words added to drafts, for some kinds or all", "postgres (SQL in PostgreSQL, with indexes)"],
          ["when", "manual or auto", "manual, auto"],
          ["list", "several rules; default is the list every session starts with", "default: manual"],
      ]) + ul(["Each rule is one setting in SSM, with its history; Terraform creates the built-in ones once and never overwrites Fred's changes.",
               "A malformed rule is skipped, never fatal; if SSM can't be reached the session runs on the built-in defaults and says so."])),
      ("ui", "The ClientRequest UI", ul([
          "Opens with each session, on the Mac only, behind a one-time link.",
          "Session: manual or auto, which inputs are watched, this session's rules and instructions, and the request waiting to be drafted, "
          "with buttons to draft it as SQL, a program or React.",
          "Rules: every rule with what it does; create, delete, run, and choose the defaults.",
          "A command box, the recent drafts (each opens in the editor), and the activity log.",
      ])), ("tests", "Tested", ul([
          "12 new unit tests: command parsing, rule checks, manual and auto, forced kinds, instructions reaching the draft, defaults-only drafts, "
          "saved defaults, inputs narrowed with @, commands from other chat participants ignored, labeled notes, and the UI's endpoints.",
          "Live: rules read from SSM, terminal commands, the UI, and a labeled note that waited as PENDING and became a SQL draft on . sql.",
      ])), ("next", "Next iterations", ul([
          "!Replies, the handoff to Kiro, build and test in Kiro, drafts in DailyNotes, client context and the calendar link: "
          "see card <a href=\"010-future-iterations.html\">010 · Iteration 001 and future iterations</a>.",
      ]))], date="Dec 31, 2026")

LEVELS = """flowchart TB
    subgraph L1["Level one: ClientRequest, during the call"]
      IN[Meeting chat, DailyNotes,<br/>Docs and Word]:::m --> CR[ClientRequest<br/>rules and commands]:::n
      CR --> DR[First draft<br/>SQL, program or React]:::n
      CR -. rare question .-> RP[Output/REPLIES/<br/>REPLYnnn.md]:::a
      RP -. Reply nnn answer .-> CR
      DR --> HO[History/Vnnn/<br/>draft and HANDOFF.md]:::m
    end
    subgraph L2["Level two: Kiro, after the call"]
      HO -->|build Vnnn| BU[Project from the draft]:::n
      BU --> TE[Tests run]:::n
      TE --> DE[Demo or deploy<br/>when Fred says so]:::a
    end"""

card("010", "future-iterations", "🗺", "Built and designed", "Iteration 001 and future iterations",
     "ClientRequest: iteration 001 and future iterations",
     "Level one is a fast first draft during the call, with no interruptions. Level two, in Kiro after the call, turns a draft the client "
     "agreed with into a built, tested and, when Fred says so, deployed project. These are the iterations that get there.",
     "Where it stands after iteration.001, and what each next iteration adds: replies, the handoff to Kiro, build and test, and links to the Daily apps.",
     [("levels", "Two levels", diagram("Level one in the call, level two in Kiro", LEVELS) + ul([
         "Level one (ClientRequest) runs while the client talks. It never waits on Fred: it drafts, states its assumptions, and lists the questions.",
         "Level two (Kiro) runs when Fred is at the keyboard: build, test, demo, deploy and document take minutes and involve choices, so they "
         "never happen in front of the client by accident.",
         "Only Fred types commands. The client just talks, types in the chat or shows a screen.",
     ])),
      ("done", "Built: iterations 001 to 005", table(["Item", "Status"], [
          ["One program (clientrequest.py); session.py and start-watch.py call it", "Built and tested"],
          ["Inputs: meeting chat or screen, DailyNotes and Docs / Word windows, notes labeled ClientRequest", "Built and tested"],
          ["Commands . .. @ @@ and rules in SSM, manual by default", "Built and tested"],
          ["The ClientRequest UI: rules, mode, inputs, pending request, commands, drafts, activity", "Built and tested"],
          ["Explanations (... and :), notes and documents (:note, :doc), questions (:n :o :y :m)", "Built and tested"],
          ["iteration.002: captions read continuously (Meet), macOS Live Captions for a client in the room, a fresh look on :n :o :y :m", "Built and tested"],
          ["iteration.003: the call's transcript (Output/TRANSCRIPT.txt), Webex as a meeting window, . go in the chat", "Built and tested"],
          ["iteration.004: ClientRequest listens: the Mac's sound to text on the Mac, HEARD lines, spoken requests", "Built and tested"],
          ["iteration.005: .s .p .r .q, : corrections, PENDING lines that show the kind", "Built and tested"],
      ]) + note("Next step: use iteration.001 in a few real or practice sessions and write down what gets in the way before building more.")),
      ("plan", "Future iterations", table(["Iteration", "What it adds", "Decision", "Risk", "Done means"], [
          ["iteration.006 Replies",
           "When a draft truly can't go ahead, a question in Output/REPLIES/REPLYnnn.md and a PENDING line pointing to it; Fred answers in the "
           "terminal with Reply nnn and his answer, and the draft goes ahead",
           "Only for a real blocker (is this a report or a screen?); table names and details stay assumptions in the draft",
           "Too many questions during a call", "Most drafts still need no reply; an answered reply produces the draft within seconds"],
          ["iteration.006 Handoff",
           "A HANDOFF.md next to each draft: the request, assumptions, questions, Fred's replies and the client's corrections",
           "Written by ClientRequest with every draft and updated with every reply",
           "Out of date if the client corrects the draft later", "Kiro can build from the folder alone, without the call"],
          ["iteration.007 Build in Kiro",
           "Saying \"build Vnnn\" in Kiro turns the draft into a small project: SQL becomes a schema, sample data and the query run with real "
           "output; a program becomes a package with tests; React becomes an app that builds and runs",
           "A Kiro steering rule, not ClientRequest code: it stays in Kiro, with Fred at the keyboard",
           "A draft that guessed the schema wrong", "The project builds and its tests pass from a fresh clone"],
          ["iteration.008 Test, demo, deploy and document",
           "\"test Vnnn\", \"demo Vnnn\", \"deploy Vnnn\" and a one-page summary for the client, all in Kiro",
           "Deploy only when Fred says so, with Terraform and cost tags, taken down after the demo",
           "Something left running and billing", "A demo starts with one command and is down again after it"],
          ["iteration.009 Drafts in DailyNotes",
           "Each draft also becomes a DailyNotes note (label ClientRequest), so it is on the phone and searchable with the call's notes",
           "Through the Daily suite's event bus, like the other Daily apps", "Client material on another device",
           "The note appears within a minute, behind the website's sign-in"],
          ["iteration.010 Client context",
           "Drafts use the client's earlier meetings and documents (DailyDocuments, DailyNotes) so table and field names are the real ones",
           "Only material Fred has labeled for that client", "Mixing two clients' material", "A second draft for the same client uses names from the first"],
          ["iteration.011 Calendar link",
           "Each request is linked to the DailyCalendar event of the meeting, and the meeting's agenda and minutes list the drafts",
           "Matched by time: the event that is on when the request arrives", "Back-to-back meetings", "Minutes list every draft of that meeting"],
          ["Model upgrade",
           "Claude as the drafting model, for better reading of screens and tables",
           "A setting change once the model provider's approval is in place", "A different style of draft",
           "The same tests pass with the new model"],
      ])),
      ("how", "How iterations are run", ul([
          "Each iteration is numbered (iteration.NNN) and recorded here and in card 009, with what was built and how it was tested.",
          "An iteration can be an update to ClientRequest, a new tool that works with it, or a link to the Daily apps.",
          "Nothing new is built until the last iteration has been used for real.",
      ]))], date="Dec 31, 2026")

card("011", "getting-started", "🚀", "Startup", "Getting started", "ClientRequest: getting started (private)",
     "From nothing to a first draft in Google Meet in five minutes: start a session, try each kind of request, use the commands and the UI.",
     "Start a session, a first try in Google Meet step by step, the commands, the UI, and the other inputs.",
     [("start", "1. Start a session", ul([
         "!In a terminal: <code>cd ~/REPO_CURSOR/ClientRequest</code> then <code>python3 scripts/clientrequest.py</code> "
         "(<code>python3 scripts/session.py</code> is the same program).",
         "It checks AWS, starts the watcher in the background, opens the ClientRequest UI in the browser, and prints one line per event.",
         "Leave the terminal open. Ctrl-C ends the session. Start it a few minutes before the client joins.",
         "The very first time on a Mac, macOS asks to let ClientRequest record the screen: turn it on in the Settings window that opens; "
         "the session carries on by itself.",
     ]) + pre("OK: ... ClientRequest session starting\nOK: ... AWS Bedrock answers (profile clientrequest)\n"
              "OK: ... watcher started as a background service. Type commands here (. help), or use the UI. Ctrl-C ends the session\n"
              "OK: ... ClientRequest UI: http://127.0.0.1:8790/#token=...\nOK: ... watching the meeting: Google Chrome - Meet - abc-defg-hij")),
      ("meet", "2. Open the meeting", ul([
          "Open Google Meet (or Zoom or Teams) and show the chat panel. A meeting with only yourself (meet.new) is fine for practice.",
          "The Meet window has to be visible on screen; it can sit next to Kiro.",
      ])),
      ("try", "3. Try it, step by step", table(["Step", "You do", "You should see"], [
          ["1", "In the Meet chat, send: write a sql to list all teachers by department",
           "A PENDING: line in the terminal (manual mode: nothing is drafted yet)"],
          ["2", "In the terminal or the Meet chat, type: .", "A SQL: ... Output/History/Vnnn/SQL.sql line, and SQL.sql opens in Kiro"],
          ["3", "Send: build a page that shows the teachers with a search box, then type . react", "A React draft: REACT.jsx"],
          ["4", "Type . postgres, send a new SQL request, then type .", "The SQL draft is written in PostgreSQL"],
          ["5", "Type . auto", "From now on a request is drafted without a dot"],
          ["6", "Type . status", "One line: the mode, the inputs, this session's rules, what is waiting"],
          ["7", "Type .. always add a comment on every column", "Saved as a new rule and added to the defaults for every session"],
          ["8", "Share a document with two requests; type ... sta (the first letters of the one you want)", "A draft of that part only"],
          ["9", "Type ... I see you want this as a React page", "A React draft of the document shown, guided by your words"],
          ["10", "Type :doc Acme call: they want teachers by department", "NOTE: and DOC: lines with both links, in about 10 seconds"],
          ["11", "Turn on captions in Meet (CC). Ask a question in the chat or out loud, then type :o", "ANSWER: Output/A001/a001.md; open it with the Markdown preview"],
          ["12", "Ask another question; type :m, answer it yourself out loud (captions on), then type :o", "a002.md: what you said, what was right, what to add"],
      ]) + note("Only Fred types commands. In the meeting chat a command counts only from Fred; the client just talks, types or shows a screen.")),
      ("commands", "4. The commands", table(["Type", "Does"], [
          [".", "Draft the waiting request now"],
          [". go", "The same, for the meeting chat (a lone dot is too small to read there)"],
          [".s .p .r .q", "Draft as SQL, PROGRAM or REACT, or answer the QUESTION; .s students over 35 corrects and drafts in one line"],
          [": words", "Correct what was read or heard, then type . (\": SQL query, students over 35\")"],
          [". sql / . program / . react", "Draft it as that kind"],
          [". postgres (any rule name)", "Run that rule"],
          [". use window functions (any words)", "An instruction for this session's drafts"],
          ["..", "Draft now with the default rules only"],
          [".. auto / .. postgres / .. any words", "Add to the defaults for every session (words become a new rule)"],
          [". rule mysql8: Use MySQL 8 syntax", "Save a rule (with .. it also becomes a default)"],
          ["@ notes / @ meet doc / @@", "Watch only those inputs / all inputs"],
          [". manual / . auto", "Wait for a dot, or draft at once"],
          [". help / . rules / . status", "Show the commands, the rules, the session"],
          ["... or :", "Yes, take the document on the screen and do what it says"],
          ["... sta / :sta / ...sta", "The client's request is the text on screen that starts with sta (when several things are showing)"],
          ["... they want this as a SQL report", "A hint: what the screen is asking for, and the kind if you name it"],
          [":note xxx / ...note: xxx", "Write a DailyNote with xxx (label from-clientrequest); NOTE: shows its link"],
          [":doc xxx / ...doc: xxx", "Write a DailyNote and a Google Doc with the same content, linked both ways; DOC: shows the Doc's link"],
          ["note xxx / doc xxx", "The same, without a prefix: only in the session terminal and the UI"],
          [":n  (no)", "A client's question: you answer it, ClientRequest stays out"],
          [":o  (only you)", "Answer it now: Output/Annn/annn.md and Output/ANSWER.md (the only command that writes an answer)"],
          [":y  (yes, after me)", "You answer first; type :o when done for the full answer built on yours"],
          [":m  (my answer, review it)", "You answer; type :o when done for comments: what was right, what to add or correct"],
          [":o how", "Answer the question on screen that starts with how"],
      ]) + note("The client gives the request; you only confirm or explain it: . to draft what was noticed, ... to take the document shown.")),
      ("ui", "5. The ClientRequest UI", ul([
          "It opens with the session. If the tab was closed, use the UI line in the terminal (the link carries a one-time token).",
          "Session: Manual or Auto, the inputs to watch, and the request waiting to be drafted, with buttons to draft it as SQL, a program or React.",
          "Command: type any command, or use the buttons (. , . sql, . program, . react, .., . status).",
          "Rules: every rule and what it does; tick Default, Run or Delete; make a new rule at the bottom (draft, instruct, when or list).",
          "Recent drafts (Open shows the file in Kiro) and Activity (every OK, PENDING, RULE, SKIPPED and PROBLEM line).",
      ])),
      ("inputs", "6. The other inputs", table(["Input", "How to use it"], [
          ["DailyNotes on screen", "Open DailyNotes next to the meeting and type what the client says; lines you add count, and a . line in the note drafts it"],
          ["Google Docs or Word on screen", "The same, in a document window"],
          ["Notes labeled ClientRequest", "Give a DailyNotes note the label ClientRequest; what you add to it is read exactly, even from the phone"],
          ["Captions in Meet", "Click CC in Google Meet: what is said in the call is read as the conversation"],
          ["Live Captions (room)", "macOS Live Captions for a client across the desk; @ captions watches only that"],
          ["Choose inputs", "@ notes watches only notes; @@ watches everything again"],
      ])),
      ("answers", "Questions and answers", ul([
          "ClientRequest reads the screen; it does not hear the call. In a call, turn on captions in Google Meet (CC). With the client in the room, "
          "turn on macOS Live Captions (System Settings, Accessibility, Live Captions) and keep its window visible: it captions what the Mac's microphone hears.",
          "Captions are read continuously, and :n :o :y :m take a fresh look first, so what was just said is included.",
          "Tell the client you take live captions and have an assistant drafting while you talk.",
          "Questions typed in the chat, on a shared screen or in your notes work without captions. The latest question seen is the one :o answers.",
          "Only :o writes. :n tells it to stay out; :y and :m tell it to listen to your answer first.",
          "Each session gets one folder, Output/A001, A002 ...; each answer is a file a001.md, a002.md ...; Output/ANSWER.md is the latest.",
          "!Open an answer with the Markdown preview (in Kiro or VS Code: <code>Cmd+Shift+V</code>): the question, what you said, the answer, "
          "what to add and what to check each show in their own colored box.",
      ])),
      ("where", "7. Where the drafts are", ul([
          "Output/SQL.sql, Output/PROGRAM.py and Output/REACT.jsx: the latest of each kind.",
          "Output/History/Vnnn/: every request in order. Output/requests.log: one line per draft.",
          "Each draft's header: the request, the assumptions, and the questions to ask the client.",
      ])),
      ("kiro", "8. In a Kiro chat (optional)", ul([
          "Type follow (or ClientRequest session) in a Kiro chat to see the same lines there; the first time, click Always allow.",
          "After the call, build, test and deploy happen in Kiro (card 010).",
          "When something doesn't work: card 008, What to check.",
      ]))], public=False, date="Dec 31, 2026")

card("008", "startup", "▶", "Startup", "Run a session", "ClientRequest: how to run a session (private)",
     "Start it before the client joins, read one line per request, and know what to do when something is off.",
     "Start a session, the commands, the Kiro chat log, and what to check when a request doesn't appear.",
     [("start", "Start a session", ul([
         "!In any terminal: <code>cd ~/REPO_CURSOR/ClientRequest &amp;&amp; python3 scripts/clientrequest.py</code> (session.py is the same; it switches to the project's Python by itself).",
         "It opens the ClientRequest UI and takes commands typed in the terminal: . sql, . use PostgreSQL, .., @ notes, @@, . help. Manual mode: a request waits as PENDING until you type a dot.",
         "The watcher runs as a macOS background service, started through a small launcher called ClientRequest. The first time ever, macOS shows its prompt and the Screen Recording page: turn on ClientRequest; the session continues by itself.",
         "It checks Screen Recording, the meeting window and Bedrock, starts the watcher and keeps it running, and prints one line per event.",
         "Start it a few minutes before the client joins; a PROBLEM line before the meeting is easy to fix. Ctrl-C ends the session.",
     ]) + pre("OK: 2026-12-30 13:19:59 can see and read Google Chrome: Meet - ztu-pwuo-ifu\nOK: 2026-12-30 13:20:00 AWS Bedrock answers (profile clientrequest)\n"
              "SQL: 2026-12-30 13:25:10 Output/History/V016/SQL.sql: show students' last names\nPROBLEM: 2026-12-30 13:40:02 can't reach AWS Bedrock: ...")),
      ("flow", "What happens", diagram("A session", SESSION)),
      ("lines", "The lines", table(["Line", "Means"], [
          ["SQL: / PROGRAM: / REACT:", "A draft was written: time, the History file, the request (the latest is also in Output/)"],
          ["OK:", "Started, can see the meeting, AWS answers"],
          ["WAIT:", "No meeting window: bring Meet, Zoom, Teams or Webex to the front"],
          ["PENDING:", "A request was seen (manual mode): type . to draft it, or . sql / . program / . react"],
          ["RULE:", "A command ran, and what it did"],
          ["SKIPPED:", "New text was checked and did not look like a request (rephrase it with SQL, program or React)"],
          ["PROBLEM:", "Something needs you; it also pops up as a Mac notification"],
      ])), ("chat", "In a Kiro chat", ul([
          "Type \"ClientRequest session\" (or \"follow\"): Kiro posts the same lines in the chat, nothing else, and never asks questions.",
          "!It runs <code>.venv/bin/python scripts/start-watch.py --next 840</code>. The first time, click Always allow (All workspaces).",
          "The drafts, the editor tabs and the notifications never depend on the chat.",
      ])), ("commands", "Commands", table(["Command (in the repo)", "Does"], [
          ["python3 scripts/clientrequest.py", "A client session (the one to use); session.py is the same"],
          ["python3 scripts/clientrequest.py ui", "Only the UI (rules and commands), without a session"],
          [".venv/bin/python scripts/start-watch.py --check", "Screen permission, meeting window, Bedrock"],
          [".venv/bin/python scripts/start-watch.py --status", "Running? The last log lines"],
          [".venv/bin/python scripts/start-watch.py --stop", "Stop a background watcher"],
          [".venv/bin/python scripts/start-watch.py --once shot.png", "Draft from one screenshot, without a meeting"],
          [".venv/bin/python scripts/start-watch.py --follow", "Show the log in a terminal (outside a session)"],
          ["python3.12 scripts/setup.py --test", "Fresh clone to ready, with the tests"],
          ["python3 scripts/build_docs.py", "Rebuild these cards"],
      ])), ("fix", "When a request doesn't appear", table(["Check", "How"], [
          ["Is a session running?", "The terminal shows OK lines; if not, start scripts/session.py"],
          ["Did it see the meeting?", "An OK: watching Google Chrome: Meet line; WAIT means bring the Meet window to the front"],
          ["Was it skipped?", "A SKIPPED line: rephrase with SQL, program or React"],
          ["Is Screen Recording on?", "System Settings, Privacy & Security, Screen & System Audio Recording: ClientRequest on (not the terminal)"],
          ["The full log", "~/Library/Logs/clientrequest.log"],
          ["Start fresh", "Delete Output/History, the three files and requests.log in Output/, and .clientrequest/"],
      ])), ("setup", "One-time setup (done Dec 30, 2026)", ul([
          "python3.12 scripts/setup.py --test; terraform apply in terraform/clientrequest (work2); python3 scripts/create-key.py (profile clientrequest).",
          "Screen Recording allowed for ClientRequest (the launcher in .clientrequest/bin; do not delete it). Models in config.json: Nova Lite and Nova Pro; Claude after the Anthropic use-case form in the Bedrock console.",
          "Never use it in an interview or a test where AI help isn't allowed.",
      ]))], public=False)

TRANSCRIPT = """flowchart LR
    CL[Client on Webex, Zoom,<br/>Teams or Meet]:::m --> SP[The Mac's sound]:::m
    ME[Fred, or a client in the room<br/>optional]:::m -.-> MIC[Microphone]:::m
    SP --> LI[ClientRequest Listen<br/>speech to text on the Mac]:::n
    MIC -.-> LI
    LI --> CR[ClientRequest watcher]:::n
    CR --> TR[Output/TRANSCRIPT.txt<br/>open in Kiro during the call]:::a
    CR --> KP[Output/Transcript/<br/>date_time.txt, kept]:::m
    CR --> HE[HEARD: lines<br/>in the session terminal]:::n
    CR --> PE[PENDING: a spoken request<br/>. drafts it]:::n"""

card("012", "transcript", "📝", "Built and tested", "Transcript", "ClientRequest: the call's transcript (private)",
     "A running transcript of the call: ClientRequest listens to what the Mac plays (the client's voice in Webex, Zoom, Teams or Meet), "
     "turns it into text on the Mac, writes each sentence with its time, and treats a spoken request like a typed one.",
     "How the transcript works, the one-time setup, what you see during a call, the settings, and what was learned about Live Captions.",
     [("why", "Why this way", ul([
         "The client's voice comes out of the Mac. A small helper app, ClientRequest Listen, captures that sound and turns it into text with "
         "Apple's speech recognition on the Mac: free, and no audio leaves the Mac or is kept.",
         "It works with any call app (Webex, Zoom, Teams, Meet), with no captions to turn on and no second meeting.",
         "Not chosen: reading macOS Live Captions from the screen (macOS hides that window's text from screen capture: every capture is a "
         "grey box; found in testing on Jan 1, 2027); Google Meet's \"Take notes for me\" (a paid plan, and a summary after the call); routing "
         "the sound into a second Meet call with an audio driver (more parts); Amazon Transcribe (works, about $1.44 an hour; kept as a fallback).",
     ])), ("flow", "How it works", diagram("From the client's voice to the transcript", TRANSCRIPT) + ul([
         "The listener starts with the watcher and stops with it. A new line starts at a pause in speech (1.2 seconds), so each line is "
         "about a sentence; a line grows while someone talks and is replaced in place, not repeated.",
         "Each finished line is printed in the session terminal as HEARD: and written to Output/TRANSCRIPT.txt with its time "
         "([heard] is the Mac's sound, [mic] the microphone). Each session is also kept as Output/Transcript/YYYY-MM-DD_HHMM.txt.",
         "A spoken request becomes PENDING like a typed one (manual mode). A follow-up within 90 seconds (\"also show how many courses...\") "
         "is added to it, so . drafts the whole request. Speech is never a command.",
         "Tested live: the Mac spoke \"Can you write a SQL query that lists the students who are older than 30, sorted by their last name? "
         "Also show how many courses each one takes.\"; both sentences became one PENDING request, and . drafted V029 SQL.sql covering both.",
     ])), ("setup", "One-time setup on the Mac (done Jan 1, 2027)", table(["Step", "How"], [
         ["1. Build the listener", "python3 scripts/build-listen.py (the app .clientrequest/ClientRequest Listen.app). Rebuild only with "
          "--force: macOS then asks for its permissions again."],
         ["2. Speech Recognition", "macOS asks the first time: Allow."],
         ["3. Screen & System Audio Recording", "System Settings, Privacy & Security: ClientRequest Listen on (the Mac's sound comes through "
          "this permission). It takes effect the next time the listener starts; the watcher retries within a minute."],
         ["4. Microphone (optional)", "\"mic\": true under \"listen\" in config.json; macOS asks for the microphone the first time."],
         ["5. Check", "Start a session: the terminal shows \"OK: listening to the Mac's sound\". Play a video with speech: HEARD lines appear."],
     ])), ("call", "During a call", ul([
         "!Start the session before the call: <code>cd ~/REPO_CURSOR/ClientRequest &amp;&amp; python3 scripts/clientrequest.py</code>.",
         "Open Output/TRANSCRIPT.txt in Kiro next to the call, or watch the HEARD lines in the terminal.",
         "When the client asks for something, a PENDING line appears; type . (or . sql) in the terminal.",
         "After the call the file stays in Output/Transcript/. It never leaves the Mac unless you copy it (for example with :doc).",
     ])), ("settings", "Settings (config.json)", table(["Setting", "Does"], [
         ["listen.on", "Listen to the Mac's sound (true)"],
         ["listen.mic", "Also the microphone: you, or a client in the room (false)"],
         ["listen.locale", "The language spoken (en-US)"],
         ["listen.pause_seconds", "A pause this long starts a new line (1.2)"],
         ["transcript, transcript_sources", "Write the transcript (true); what goes in it: [\"speech\", \"mic\"]; add \"meet\" for the meeting window's lines"],
     ])), ("limits", "Limits", ul([
         "Words can be misheard, and speakers are not named: the Mac's sound is all the other people in the call.",
         "Anything the Mac plays is heard (a video in another tab too); pause other sound during a call.",
         "@ meet or @ notes (watch only some inputs) pauses listening; @@ brings it back.",
         "Tell the client you are transcribing the call, and follow their confidentiality rules.",
     ])), ("tests", "Tested", ul([
         "Unit tests: growing lines, pauses, final wording, the Mac's sound and the microphone kept apart, restarts, the transcript, HEARD and "
         "PENDING lines, follow-ups joining the request, and speech never run as a command.",
         "Live: a spoken two-sentence request became one PENDING request and a SQL draft.",
     ]))], public=False)


VOICE = """sequenceDiagram
    autonumber
    participant V as A voice (client, iPhone, say, a recording)
    participant M as The Mac's sound or microphone
    participant L as ClientRequest Listen
    participant S as Session terminal
    participant F as Fred
    V->>M: Write a SQL query to list all university students over the age of 31
    M->>L: sound, turned into text on the Mac
    L->>S: HEARD: Write a SQL query to list all university students over the age of 31
    L->>S: PENDING: speech: Write a SQL query ... (type . to draft it)
    F->>S: .  and Enter
    S-->>F: SQL: ... Output/History/Vnnn/SQL.sql (and Output/SQL.sql)"""

card("013", "voice", "🎙", "Startup", "How to use voice", "ClientRequest: how to use voice (private)",
     "Four ways to give ClientRequest a spoken request and get a draft: the Mac speaks it, a second phone in your own Meet, your own "
     "voice through the microphone, or a recording. Start with the first; rehearse a real call with the second.",
     "The four ways to test voice, step by step, what you should see, and what to check when nothing happens.",
     [("first", "Before any of them", ul([
         "!Start the session first, in Terminal: <code>cd ~/REPO_CURSOR/ClientRequest &amp;&amp; python3 scripts/clientrequest.py</code>.",
         "Wait for the line OK: listening to the Mac's sound. Nothing is heard before it.",
         "Type the dot in that session terminal (. and Enter). In the Meet chat a lone dot can't be seen: type . go there instead.",
         "Read the PENDING line first: it starts with what ClientRequest thinks it is (SQL?, PROGRAM?, REACT?, QUESTION?).",
         "Close other tabs that play sound: everything the Mac plays is heard (a YouTube ad too).",
     ])), ("flow", "What happens", diagram("A spoken request, from the voice to the draft", VOICE)),
      ("choose", "Read it, then choose or correct", table(["You see", "You type"], [
          ["The kind and the words are right", ". (and Enter)"],
          ["The kind is wrong, or missing (HEARD but no PENDING: \"UL quarry\" for \"SQL query\")", ".s for SQL, .p for a program, .r for React, .q to answer it as a question"],
          ["The words are off", ": <what it should be>, for example : SQL query, students over 35; then ."],
          ["Both, in one line", ".s students over 35, sorted by last name"],
      ]) + note("Any start of the word works: .s .sq .sql, .p .pro .program, .r .re .react, .q .qu .question. A dot with nothing waiting "
                "drafts the last thing heard (3 minutes).")),
      ("say", "1. The Mac says it (10 seconds)", table(["Step", "Do"], [
          ["1", "Open a second Terminal window (Cmd+N). Keep the session terminal visible."],
          ["2", "!In the second window type: <code>say \"Write a SQL query to list all university students over the age of 31\"</code> and Enter"],
          ["3", "In the session terminal: HEARD: and PENDING: lines appear within a few seconds"],
          ["4", "Click in the session terminal, type . and Enter: a SQL: line, and Output/SQL.sql opens in Kiro"],
      ]) + note("Tested Jan 1, 2027: heard word for word, twice in a row.")),
      ("phone", "2. Your iPhone in your own Meet (the real rehearsal)", table(["Step", "Do"], [
          ["1", "On the Mac, start or open a Google Meet and join it"],
          ["2", "Mute the Mac's microphone in Meet, so your voice isn't heard twice"],
          ["3", "On the iPhone, join the same meeting (the Meet app, or the link in Safari); keep it a few feet from the Mac"],
          ["4", "Speak into the iPhone: \"Write a SQL query to list all university students over the age of 31\""],
          ["5", "Your voice comes out of the Mac like a client's would: HEARD: and PENDING: in the session terminal; type . there"],
      ]) + note("This is exactly a client call: any call app (Webex, Zoom, Teams, Meet) works the same way. Headphones on the Mac are fine.")),
      ("mic", "3. Your own voice through the microphone", table(["Step", "Do"], [
          ["1", "!In config.json, under \"listen\", set <code>\"mic\": true</code>"],
          ["2", "End the session (Ctrl-C) and start it again"],
          ["3", "The first time, macOS asks about the microphone for ClientRequest Listen: Allow"],
          ["4", "Wait for OK: listening to the microphone, then just speak the request"],
          ["5", "HEARD: (mic) ... and PENDING: appear; type . in the session terminal"],
      ]) + note("Also how a client across the desk is heard. Set \"mic\": false again for calls, so your own talk doesn't fill the transcript.")),
      ("memo", "4. A recording from the iPhone", table(["Step", "Do"], [
          ["1", "On the iPhone, open Voice Memos and record: \"Write a SQL query to list all university students over the age of 31\""],
          ["2", "Share it to the Mac with AirDrop (it lands in Downloads)"],
          ["3", "On the Mac, double-click the file; it plays in QuickTime"],
          ["4", "HEARD: and PENDING: appear; type . in the session terminal"],
      ]) + note("Works, but it's slower than 1 and 2; useful to replay the same request many times.")),
      ("see", "What you should see", pre(
          "OK: 2027-01-01 11:48:20 listening to the Mac's sound (speech to text on this Mac; only the transcript is kept)\n"
          "HEARD: 2027-01-01 11:55:37 Write Query to list all university students over the age of 31\n"
          "PENDING: 2027-01-01 11:55:37 speech: Write Query to list all university students over the age of 31  (type . to draft it, ...)\n"
          ".\n"
          "RULE: 2027-01-01 11:55:40 . (terminal): drafting now\n"
          "SQL: 2027-01-01 11:55:43 Output/History/V030/SQL.sql: Write Query to list all university students over the age of 31")
       + note("Real lines from Jan 1, 2027 (way 1). \"SQL\" was misheard that time, and the draft was still SQL. "
              "Output/TRANSCRIPT.txt gets the same line with its time: keep it open in Kiro.")),
      ("fix", "When nothing happens", table(["Check", "How"], [
          ["Is the session running and listening?", "The session terminal shows OK: listening to the Mac's sound; if not, start the session again"],
          ["Did you type the dot in the right place?", "In the session terminal (. and Enter). In the Meet chat only . go works"],
          ["Was it heard at all?", "A HEARD: line in the session terminal, and the line in Output/TRANSCRIPT.txt"],
          ["HEARD but no PENDING?", "It was misheard or didn't name what is wanted: type .s, .p, .r or .q anyway, or : and what it should be"],
          ["PROBLEM: listening: can't capture the Mac's sound", "System Settings, Privacy & Security, Screen & System Audio Recording: ClientRequest Listen on; it applies the next time the listener starts (within a minute)"],
          ["Is the sound playing on the Mac?", "The Mac's volume is up (headphones are fine); the iPhone in Meet isn't muted"],
          ["The grey box over the screen", "macOS Live Captions; ClientRequest doesn't use it. Turn it off in System Settings, Accessibility, Live Captions"],
      ]))], public=False)


INDEX = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ClientRequest · Cards</title>
<link rel="stylesheet" href="cards.css">
</head>
<body>
<nav class="topnav">{back}<span class="title">ClientRequest</span><span class="tag">Built and tested · phase 1</span></nav>
<div class="hero">
  <div class="label">Architecture cards</div>
  <h1>ClientRequest</h1>
  <p>A first draft of a client's request (a SQL query, a program or a React UI) while the meeting is still going: read from the meeting
  window, drafted by a model, opened in the editor in seconds.</p>
</div>
<div class="wrap">
  <div class="info-box">
    <h3>How to read these cards</h3>
    <p>Card 001 is the idea, 002 the architecture, 003 how a request is recognized, 004 the Output folder, 005 safety and cost, 006 the tests,
    007 the roadmap, 009 the iterations built, 010 the future iterations.{extra} By Fred Jabbari, FFJ Consulting LLC.</p>
  </div>
  <div class="cards-grid">
{tiles}  </div>
  <footer class="site">ClientRequest · FFJ Consulting LLC</footer>
</div>
</body>
</html>
"""


def tiles(cards) -> str:
    out = ""
    for f, n, icon, tag, short, text, _pub, _h in cards:
        out += f"""    <div class="card" onclick="window.location.href='{f}'">
      <div class="card-number">{n}</div>
      <div class="card-icon">{icon}</div>
      <span class="card-tag">{e(tag)}</span>
      <h2>{n} · {e(short)}</h2>
      <p>{e(text)}</p>
      <div class="card-footer"><span class="status">Ready</span><a class="card-link" href="{f}">Open →</a></div>
    </div>
"""
    return out


def write(dest: Path, cards, back: str, extra: str) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for f, *_rest, h in cards:
        (dest / f).write_text(h)
    (dest / "index.html").write_text(INDEX.format(back=back, extra=extra, tiles=tiles(cards)))
    for asset in ("cards.css", "cards.js"):
        if dest != DOCS:
            shutil.copy(DOCS / asset, dest / asset)


def main() -> int:
    old = DOCS / "001-design.html"
    if old.exists():
        old.unlink()  # replaced by cards 001 to 007
    write(DOCS, CARDS, "", " Card 011 is Getting started, card 008 how to run a session and what to check, card 012 the call's transcript, and card 013 how to use voice.")
    print(f"Docs/: {len(CARDS)} cards")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
