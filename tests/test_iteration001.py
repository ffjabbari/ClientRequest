"""iteration.001: DailyNotes and DailyDocuments as inputs, Fred's commands (. .. @ @@), rules in SSM, manual mode, the UI."""
import json
import urllib.request
import pytest
from clientrequest import commands, detect, engine, rules as R, sources
from clientrequest.watch import Brain
from test_clientrequest import fake_check, fake_draft, SQL


@pytest.fixture
def eng(tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "COMMANDS_FILE", tmp_path / "commands.jsonl")
    monkeypatch.setattr(engine, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(engine, "STATE", tmp_path)
    said = []
    monkeypatch.setattr(engine, "event", lambda kind, text, alert=False, every=300: said.append(f"{kind}: {text}"))
    prompts = []
    write = lambda p, i: prompts.append(p) or fake_draft(SQL)(p, i)  # noqa: E731
    brain = Brain(tmp_path / "Output", fake_check("sql", "Teachers by department"), write, 0.97, tmp_path / "done.json")
    cfg = {"stable_snapshots": 1, "min_text_chars": 5, "my_names": ["Fred Jabbari"]}
    e = engine.Engine(cfg, brain, R.MemoryStore(), opener=None, alert=lambda *a: None)
    e.said, e.prompts = said, prompts
    return e


def test_command_lines_are_recognized_and_ordinary_text_is_not():
    assert commands.parse(".") == (".", "") and commands.parse("..") == ("..", "") and commands.parse("@@") == ("@@", "")
    assert commands.parse(". sql") == (".sql", "") and commands.parse("  .. always add comments ") == ("..", "always add comments")
    assert commands.parse("@ notes") == ("@", "notes")
    for not_cmd in (".NET is fine", "@home", "Write a SQL. Thanks", "", "a . b", "....", ":) thanks", "time: 10:30"):
        assert commands.parse(not_cmd) is None, not_cmd
    cmds, rest = commands.commands_in("Client wants teachers by department\n. sql\nmore notes")
    assert cmds == [(".sql", "")] and rest == "Client wants teachers by department\nmore notes"


def test_rules_are_checked_before_saving():
    s = R.MemoryStore()
    assert s.put("mysql", {"does": "instruct", "text": "Use MySQL 8", "applies_to": ["sql", "bogus"]})["applies_to"] == ["sql"]
    for name, bad in (("Bad Name", {"does": "draft", "kind": "sql"}), ("x", {"does": "fly"}), ("x", {"does": "draft", "kind": "excel"}),
                      ("x", {"does": "when", "mode": "sometimes"}), ("x", {"does": "instruct", "text": ""}), ("loop", {"does": "list", "items": ["loop"]})):
        with pytest.raises(R.RuleError):
            s.put(name, bad)
    with pytest.raises(R.RuleError):
        s.delete("default")
    assert R.expand(["default"], s.load()) == ["manual"]


def test_a_session_starts_manual_and_a_request_waits_for_a_dot(eng):
    assert eng.state.mode == "manual"
    eng.candidate("notes", "Client wants a SQL of teachers by department", None, fresh="Client wants a SQL of teachers by department")
    assert eng.state.pending["source"] == "notes" and any(s.startswith("PENDING: ") and " DailyNotes: " in s for s in eng.said)
    assert not (eng.brain.out / "SQL.sql").exists()
    eng.command(".", "")
    assert (eng.brain.out / "SQL.sql").exists() and eng.state.pending is None
    line = (eng.brain.out / "requests.log").read_text()
    assert line.startswith("SQL: ") and "(DailyNotes) Teachers by department" in line


def test_dot_rule_forces_the_kind_and_instructions_reach_the_draft(eng):
    eng.brain.check = lambda p, i: '{"request": false}'  # the model isn't sure; Fred is
    eng.command(".", "use PostgreSQL window functions")
    eng.command(".", "postgres")
    eng.candidate("meet", "screen", None, chat="list the teachers by department with counts")
    eng.command(".", "react")
    assert (eng.brain.out / "REACT.jsx").exists()
    p = eng.prompts[-1]
    assert "use PostgreSQL window functions" in p and "Use PostgreSQL syntax" not in p  # postgres applies to SQL only
    eng.candidate("meet", "screen", None, chat="list teachers by department as a query")
    eng.command(".", "sql")
    assert "Use PostgreSQL syntax" in eng.prompts[-1] and "use PostgreSQL window functions" in eng.prompts[-1]


def test_double_dot_uses_only_the_defaults_and_saves_new_defaults(eng):
    eng.command(".", "use MySQL")
    eng.candidate("meet", "screen", None, chat="write a sql of teachers")
    eng.command("..", "")
    assert "use MySQL" not in eng.prompts[-1]
    eng.command("..", "always add a comment on every column")
    name = [n for n in eng.rules if n.startswith("always-add")][0]
    assert name in R.expand(["default"], eng.rules) and eng.store.rules[name]["does"] == "instruct"
    eng.command("..", "auto")
    assert eng.state.mode == "auto" and R.expand(["default"], eng.rules).count("manual") == 0
    eng.command(".", "rule mysql8: Use MySQL 8 syntax")
    assert eng.rules["mysql8"]["text"] == "Use MySQL 8 syntax" and "mysql8" not in R.expand(["default"], eng.rules)


def test_auto_mode_drafts_at_once_and_at_narrows_the_inputs(eng):
    eng.command(".", "auto")
    eng.command("@", "notes")
    assert eng.state.sources == ["notes"]
    eng.candidate("meet", "screen", None, chat="write a sql of all teachers")
    assert not (eng.brain.out / "SQL.sql").exists()  # the meeting is not being watched now
    eng.candidate("notes", "a SQL of all teachers by department", None, fresh="a SQL of all teachers by department")
    assert (eng.brain.out / "SQL.sql").exists()
    eng.command("@@", "")
    assert eng.state.sources == list(commands.ALL_SOURCES)


def test_commands_in_the_meeting_chat_count_only_from_fred(eng):
    mine = "In-call messages\n11:04PM\nwrite a sql of all teachers\n11:05PM\n. sql\nSend a message"
    eng.candidate("meet", "x", None, chat="write a sql of all teachers")
    eng.screen("meet", mine, None)
    assert (eng.brain.out / "SQL.sql").exists()
    theirs = "In-call messages\nAlex Kim 11:07 PM\n. auto\nSend a message"
    eng.screen("meet", theirs, None)
    assert eng.state.mode == "manual" and any("a command from Alex Kim was ignored" in s for s in eng.said)
    assert detect.chat_message(theirs, ["Fred Jabbari"]) == (". auto", "Alex Kim")


def test_dot_with_nothing_seen_says_so(eng):
    eng.command(".", "")
    assert any(s.startswith("SKIPPED: nothing to draft yet") for s in eng.said)


def test_terminal_and_ui_commands_arrive_through_the_commands_file(eng):
    engine.send(". auto", "terminal")
    engine.send("reload", "ui")
    eng.read_commands()
    assert eng.state.mode == "auto" and any("(terminal): mode: auto" in s for s in eng.said)
    st = json.loads(engine.STATE_FILE.read_text())
    assert st["mode"] == "auto" and "sql" in st["rules"]


def test_labeled_notes_report_only_added_lines():
    notes = [{"id": "n1", "title": "Acme call", "body": "intro", "labels": ["clientrequest"]}, {"id": "n2", "title": "groceries", "labels": []}]
    ln = sources.LabeledNotes(lambda: notes, every=0)
    assert ln.changes(0) == []  # what was there at the start is the baseline
    notes[0] = {**notes[0], "body": "intro\nThey want a SQL of teachers by department\n. sql"}
    ch = ln.changes(1)
    assert len(ch) == 1 and ch[0]["new"] == "They want a SQL of teachers by department\n. sql"
    assert ln.changes(2) == []


def test_notes_changes_run_their_commands(eng):
    eng.notes([{"note_id": "n1", "title": "Acme", "new": "They want a SQL of teachers by department\n. sql", "text": "Acme\nThey want..."}])
    assert (eng.brain.out / "SQL.sql").exists() and "(DailyNotes label)" in (eng.brain.out / "requests.log").read_text()


def test_the_ui_lists_saves_runs_and_deletes_rules(tmp_path, monkeypatch):
    from clientrequest import ui
    monkeypatch.setattr(engine, "COMMANDS_FILE", tmp_path / "commands.jsonl")
    monkeypatch.setattr(engine, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(engine, "STATE", tmp_path)
    monkeypatch.setattr(ui, "EVENTS", tmp_path / "events.log")
    srv, link = ui.serve({"output_dir": "Output", "ui_port": 0}, R.MemoryStore(), port=0)
    base, token = link.split("/#token=")
    def call(method, path, body=None, tok=token):
        req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body else None,
                                     headers={"x-token": tok, "content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        assert call("GET", "/api/state", tok="wrong")[0] == 403
        code, st = call("GET", "/api/state")
        assert code == 200 and "postgres" in st["rules"] and st["defaults"] == ["manual"]
        assert call("POST", "/api/rules", {"name": "mysql", "rule": {"does": "instruct", "text": "Use MySQL 8"}, "default": True})[0] == 200
        assert "mysql" in call("GET", "/api/state")[1]["defaults"]
        assert call("POST", "/api/rules", {"name": "Bad!", "rule": {"does": "draft"}})[0] == 400
        assert call("POST", "/api/command", {"line": ". sql"})[0] == 200 and call("POST", "/api/command", {"line": "sql"})[0] == 400
        assert json.loads((tmp_path / "commands.jsonl").read_text().splitlines()[-1]) == {"line": ". sql", "from": "ui"}
        assert call("DELETE", "/api/rules/mysql")[0] == 200 and "mysql" not in call("GET", "/api/state")[1]["defaults"]
        assert call("DELETE", "/api/rules/default")[0] == 400
        assert call("POST", "/api/open", {"file": "../config.json"})[0] == 400
        with urllib.request.urlopen(base + "/", timeout=5) as r:
            assert b"ClientRequest" in r.read()
    finally:
        srv.shutdown()


def test_a_request_on_a_shared_document_is_seen_while_old_chat_stays(eng):
    chat = "In-call messages\n11:04PM\nhello everyone\nSend a message"
    eng.steady["meet"].fresh = chat
    eng.screen("meet", chat, None)                      # an old chat message: not a request
    assert eng.state.pending is None
    shared = "Client presenting\nWrite a SQL to list all teachers by department\n" + chat
    eng.steady["meet"].fresh = "Client presenting\nWrite a SQL to list all teachers by department"
    eng.screen("meet", shared, None)                    # the chat didn't change; the shared document did
    assert eng.state.pending and "teachers by department" in eng.state.pending["words"]
    eng.command(".", "")
    assert (eng.brain.out / "SQL.sql").exists()


SHARED = """Meet - Project kickoff
Client is presenting
Status report for the board
Start with a list of teachers by department,
then count the courses each teaches.
Mute Camera Leave call"""


def test_explanation_commands_are_recognized():
    for line, want in (("...", ("...", "")), (":", (":", "")), ("... sta", ("...", "sta")), ("...sta", ("...", "sta")),
                       (":sta", (":", "sta")), (": sta", (":", "sta")), ("... they want a SQL report", ("...", "they want a SQL report"))):
        assert commands.parse(line) == want, line
    assert detect.find_block(SHARED, "sta") == "Status report for the board\nStart with a list of teachers by department,\nthen count the courses each teaches.\nMute Camera Leave call"
    assert detect.find_block(SHARED, "start").startswith("Start with a list") and detect.find_block(SHARED, "zz") is None


def test_dots_alone_take_the_whole_document(eng):
    eng.screen("notes", SHARED, b"img")
    eng.command("...", "")
    assert (eng.brain.out / "SQL.sql").exists() and any("using the whole DailyNotes" in s for s in eng.said)


def test_first_letters_pick_the_part_of_the_screen(eng):
    eng.screen("notes", SHARED, None)
    eng.command(":", "start")
    assert any("the part that starts with 'start'" in s for s in eng.said)
    assert "<request>Teachers by department</request>" in eng.prompts[-1] or "Start with a list of teachers" in eng.prompts[-1]


def test_a_hint_guides_the_draft_and_can_choose_the_kind(eng):
    eng.brain.check = lambda p, i: '{"request": false}'
    eng.screen("notes", "Quarterly numbers\nRevenue by region and quarter", None)
    eng.command("...", "I see you want this turned into a React dashboard")
    assert (eng.brain.out / "REACT.jsx").exists()
    assert "Fred explains what the client is asking for: I see you want this turned into a React dashboard" in eng.prompts[-1]


def test_commands_on_the_clients_shared_screen_are_never_run(eng):
    eng.steady["meet"].fresh = "Agenda\n. auto\n: anything"
    eng.screen("meet", "Agenda\n. auto\n: anything", None)
    assert eng.state.mode == "manual" and not any(s.startswith("RULE") for s in eng.said)


def test_explaining_with_nothing_on_screen_says_so(eng):
    eng.command("...", "")
    assert any(s.startswith("SKIPPED: nothing on screen to explain") for s in eng.said)


def test_talk_after_the_request_doesnt_replace_it(eng):
    eng.candidate("meet", "screen", None, chat="write a sql to list all teachers by department")
    eng.candidate("meet", "screen", None, chat="sounds good, I will get back to you on that tomorrow")
    eng.candidate("notes", "notes", None, fresh="Client is in Houston, about 40 staff")
    assert "teachers by department" in eng.state.pending["words"]
    assert not (eng.brain.out / "SQL.sql").exists()  # manual: nothing is drafted until Fred's dot
    eng.command(".", "")
    assert "teachers by department" in (eng.brain.out / "requests.log").read_text() or (eng.brain.out / "SQL.sql").exists()


def test_what_counts_as_a_request():
    for yes in ("write a sql to list all teachers", "Can you list all teachers by department?", "show me students per course this fall", "report of grades"):
        assert detect.looks_like_request(yes), yes
    for no in ("sounds good, I will get back to you on that tomorrow", "Client is in Houston, about 40 staff", "thanks!", "11:05 PM"):
        assert not detect.looks_like_request(no), no


def test_note_and_doc_commands_in_every_form():
    for line in (":Note: call notes", "...Note: call notes", "...Note call notes", "...note call notes", ":note call notes", ":NOTE call notes"):
        assert commands.parse(line) == ("note", "call notes"), line
    for line in ("...doc call notes", ":doc call notes", "...Doc: call notes", ":doc: call notes", ":DOC: call notes"):
        assert commands.parse(line) == ("doc", "call notes"), line
    assert commands.parse("note call notes") is None and commands.parse("note call notes", bare=True) == ("note", "call notes")
    assert commands.parse("Doc call notes", bare=True) == ("doc", "call notes")
    assert commands.parse(": notes for later") == (":", "notes for later")  # "notes" is not the note command


def test_a_doc_command_asks_the_suite_and_reports_when_linked(eng):
    sent = []
    eng.emit = sent.extend
    eng.command("doc", "Acme call: they want teachers by department")
    ev = sent[0]
    assert ev["type"] == "clientrequest.note.requested" and ev["source"] == "clientrequest" and ev["data"]["doc"] is True
    assert ev["data"]["text"] == "Acme call: they want teachers by department"
    eng.track([])
    assert not any(s.startswith("NOTE") for s in eng.said)
    eng.track([{"id": "n1", "link": f"clientrequest:{ev['id']}", "body": "Acme call"}])
    assert any(s.startswith("NOTE: DailyNote written") for s in eng.said) and eng.notes_out
    eng.track([{"id": "n1", "link": f"clientrequest:{ev['id']}", "body": "Acme call\n\nDocument: Acme call https://docs.google.com/d/1"}])
    assert any("DOC: Google Doc linked both ways" in s and "https://docs.google.com/d/1" in s for s in eng.said) and not eng.notes_out


def test_a_note_command_with_no_words_uses_the_waiting_request(eng):
    sent = []
    eng.emit = sent.extend
    eng.candidate("meet", "screen", None, chat="write a sql to list all teachers by department")
    eng.command("note", "")
    assert sent[0]["data"]["text"] == "write a sql to list all teachers by department" and sent[0]["data"]["doc"] is False


def answer_model(prompts):
    return lambda p, i: prompts.append(p) or json.dumps({"title": "Medallion layers", "answer": "Bronze holds raw data, silver cleaned, gold for reports.",
                                                         "add": ["Mention Unity Catalog for access"], "unsure": ["Their exact data volumes"]})


def test_question_commands_in_every_form():
    for line, want in ((":n", "ask-n"), (":nn", "ask-n"), (":nnn:", "ask-n"), (":Y", "ask-y"), (":yyy", "ask-y"), (":o", "ask-o"), (":OO:", "ask-o"),
                       (":m", "ask-m"), ("...o", "ask-o")):
        assert commands.parse(line) == (want, ""), line
    assert commands.parse(":o how do you") == ("ask-o", "how do you")
    assert commands.parse("o") is None and commands.parse("o", bare=True) == ("ask-o", "")
    assert commands.parse(":no thanks") == (":", "no thanks") and commands.parse(":note x") == ("note", "x")
    assert detect.looks_like_question("How would you design the medallion layers?") and detect.looks_like_question("can you explain unity catalog to the team")
    assert not detect.looks_like_question("Sounds good.") and not detect.looks_like_question("write a sql of teachers")


def test_only_o_writes_an_answer(eng, tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "STATE", tmp_path)
    prompts = []
    eng.brain.write = answer_model(prompts)
    eng.live("meet", "Mute Camera Leave call")  # the first look is the starting point
    eng.live("meet", "Mute Camera Leave call\nHow would you design the medallion layers?")
    assert eng.question["text"] == "How would you design the medallion layers?"
    eng.command("ask-n", "")
    assert eng.question is None and not list(eng.brain.out.glob("A*")) and any("I stay out" in s for s in eng.said)
    eng.live("meet", "Mute Camera Leave call\nCan you explain how Unity Catalog controls access?")
    eng.command("ask-o", "")
    f = eng.brain.out / "A001" / "a001.md"
    md = f.read_text()
    assert md.startswith("# A001 · Q001 · Medallion layers") and "> [!NOTE]\n> **The client asked**\n>\n> Can you explain how Unity Catalog" in md
    assert "> [!TIP]" in md and "> [!WARNING]" in md and (eng.brain.out / "ANSWER.md").read_text() == md
    assert "ANSWER: " in (eng.brain.out / "requests.log").read_text() and "Fred answered first" not in prompts[-1]


def test_y_listens_to_fred_then_o_builds_on_it(eng, tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "STATE", tmp_path)
    prompts = []
    eng.brain.write = answer_model(prompts)
    eng.steady["notes"].fresh = "What does a lakehouse give us over a warehouse?"
    eng.screen("notes", "What does a lakehouse give us over a warehouse?", None)
    eng.command("ask-y", "")
    assert not list(eng.brain.out.glob("A*"))  # listening: nothing written yet
    eng.steady["notes"].fresh = "Fred: one copy of the data for BI and ML, open formats, cheaper storage"
    eng.screen("notes", "...", None)
    eng.command("ask-o", "")
    p = prompts[-1]
    assert "Fred answered first" in p and "one copy of the data for BI and ML" in p
    md = (eng.brain.out / "A001" / "a001.md").read_text()
    assert "What Fred said" in md and "one copy of the data" in md and "Fred could also say" in md


def test_m_writes_a_review_and_the_next_answer_is_a002(eng, tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "STATE", tmp_path)
    (tmp_path / "session.json").write_text("s1")
    prompts = []
    eng.brain.write = answer_model(prompts)
    eng.question = {"text": "Why Delta Lake?", "source": "meet", "context": ""}
    eng.command("ask-m", "")
    eng.hear("meet", "Fred: ACID tables on object storage", "")
    eng.command("ask-o", "")
    assert "Review it" in prompts[-1]
    md = (eng.brain.out / "A001" / "a001.md").read_text()
    assert "Review of Fred's answer" in md and "To add or correct" in md and "> [!CAUTION]" in md
    eng.question = {"text": "And Unity Catalog?", "source": "meet", "context": ""}
    eng.command("ask-o", "")
    assert (eng.brain.out / "A001" / "a002.md").exists()


def test_o_with_first_words_picks_the_question(eng, tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "STATE", tmp_path)
    prompts = []
    eng.brain.write = answer_model(prompts)
    eng.screen("notes", "Agenda\nHow do we load the meter data nightly?\nWhy is the dashboard slow?", None)
    eng.command("ask-o", "why")
    assert "<question>Why is the dashboard slow?</question>" in prompts[-1]


def test_o_with_no_question_says_so(eng):
    eng.command("ask-o", "")
    assert any(s.startswith("SKIPPED: no question seen yet") for s in eng.said)



def test_a_caption_line_that_grows_replaces_itself():
    from clientrequest import captions
    r = captions.Reader()
    assert r.update("Mute Camera Leave call") == []
    assert r.update("Mute Camera\nHow would you design") == [("How would you design", False)]
    assert r.update("Mute Camera\nHow would you design the medallion layers?") == [("How would you design the medallion layers?", True)]
    assert r.update("Mute Camera\nHow would you design the medallion layers?") == []
    assert r.update("Mute Camera\nFred Jabbari: bronze is the raw data as it lands") == [("Fred Jabbari: bronze is the raw data as it lands", False)]
    assert captions.speech_lines("11:05 PM\n(3364) YouTube | Pickleball\nok\nSend a message\nthe data lands in bronze") == ["the data lands in bronze"]


def test_captions_build_the_conversation_and_y_then_o_uses_it(eng, tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "STATE", tmp_path)
    prompts = []
    eng.brain.write = answer_model(prompts)
    looks = []
    eng.look = lambda: looks.append(1)
    eng.live("captions", "Live Captions")
    eng.live("captions", "Live Captions\nwhat would the gold layer hold for billing")
    eng.live("captions", "Live Captions\nwhat would the gold layer hold for billing every month?")
    assert eng.question["text"] == "what would the gold layer hold for billing every month?"
    eng.command("ask-y", "")
    eng.live("captions", "Live Captions\nthe gold layer holds daily usage per customer")
    eng.live("captions", "Live Captions\nthe gold layer holds daily usage per customer and the bill totals")
    eng.command("ask-o", "")
    p = prompts[-1]
    assert "<question>what would the gold layer hold for billing every month?</question>" in p
    assert "daily usage per customer and the bill totals" in p and p.count("daily usage per customer") == 1  # grown, not repeated
    assert len(looks) == 2  # a fresh look on :y and on :o


def test_speech_in_the_room_is_never_a_command(eng):
    eng.live("captions", "Live Captions")
    eng.live("captions", "Live Captions\n. auto and then dot sql please")
    assert eng.state.mode == "manual"


def test_captions_can_be_switched_off(eng):
    eng.command("@", "meet notes")
    eng.live("captions", "x y z")
    eng.live("captions", "x y z\nhow do we bill the customers monthly?")
    assert eng.question is None


# Dec 31, 2026 live test: Meet's "Your meeting's ready" box was over the chat, and the ". sql" bubble came in the same minute
REAL = ("In-call messages\nX\nLet participants send messages\nYour meeting's ready\nX\n8:36 PM\nAdd others\n"
        "Or share this meeting link with others you want in\nwrite sql to list women over age Of\nthe meeting\n"
        "24 taking classes at the university\nmeet.google.com/jya-crtp-ben\nPeople who use this meeting link must get your\n"
        "permission before they can join.\n{cmd}Send a message\nJoined as ffjabbari@gmail.com")


def test_meets_ready_box_is_not_part_of_the_chat_message():
    msg = detect.last_chat_message(REAL.format(cmd=""))
    assert msg == "write sql to list women over age Of 24 taking classes at the university"


def test_a_command_bubble_in_the_same_minute_runs_and_its_bullet_dot_counts(eng):
    eng.screen("meet", REAL.format(cmd="• sql\n"), None)  # the screen reader shows the dot of ". sql" as a bullet
    assert (eng.brain.out / "SQL.sql").exists()
    assert any("women over age" in p for p in eng.prompts)


def test_dot_go_drafts_like_a_lone_dot(eng):
    eng.screen("meet", REAL.format(cmd=". go\n"), None)
    assert (eng.brain.out / "SQL.sql").exists()
    assert commands.parse(". go") == (".", "go") and commands.run(".", "go", commands.State(), {}, None)["draft"]["kind"] is None
