"""ClientRequest phase 1: noise rules, request detection, drafts and the Output/History layout. The models are stand-ins."""
import json
import sys
from datetime import datetime
from pathlib import Path
import pytest
from clientrequest import agent, detect, output
from clientrequest.watch import Brain, handle
WHEN = datetime(2026, 12, 30, 10, 5)
SQL_SCREEN = """Meet - Project kickoff   Fred Jabbari   Client
We have a University table, a Teacher table, a Course table and a Semester table.
Write a SQL that shows the name of all the students that are enrolled for classes for fall of 2027.
Mute  Camera  Present now  Leave call"""
REACT_SCREEN = """Zoom Meeting   Client is sharing
Build a React UI page that lists the students enrolled in Fall 2027 with a search box and a course filter."""
PROGRAM_SCREEN = "Please write a Python program that reads a CSV of payments and prints the total per customer, highest first."


def fake_check(kind, request):
    return lambda prompt, image: json.dumps({"request": True, "kind": kind, "request_text": request})


def fake_draft(code):
    return lambda prompt, image: "```json\n" + json.dumps({"title": "Fall 2027 students", "request": "Names of students enrolled in fall 2027.",
                                                           "assumptions": ["A Student table and an Enrollment table exist"],
                                                           "questions": ["Is fall 2027 one Semester row?"], "code": code}) + "\n```"


SQL = "```sql\nSELECT s.name\nFROM Student s\nJOIN Enrollment e ON e.student_id = s.id\nJOIN Semester m ON m.id = e.semester_id\nWHERE m.term = 'Fall' AND m.year = 2027;\n```"


@pytest.fixture
def brain(tmp_path):
    return Brain(tmp_path / "Output", fake_check("sql", "Names of all students enrolled in classes for fall 2027"), fake_draft(SQL), 0.97, tmp_path / "state.json")


def test_a_sql_request_becomes_v001_and_the_latest_sql_file(brain):
    r = handle(brain, SQL_SCREEN, b"png", now=WHEN)
    assert r["result"] == "drafted" and r["kind"] == "sql" and r["version"] == "V001"
    latest, hist = brain.out / "SQL.sql", brain.out / "History" / "V001" / "SQL.sql"
    assert latest.read_text() == hist.read_text()
    text = latest.read_text()
    assert text.startswith("-- ClientRequest V001 · Fall 2027 students · first draft, Dec 30, 2026 10:05 AM")
    assert "-- Assumptions:\n--   - A Student table and an Enrollment table exist" in text and "-- Questions for the client:" in text
    assert text.rstrip().endswith("WHERE m.term = 'Fall' AND m.year = 2027;") and "```" not in text
    assert sorted(p.name for p in brain.out.iterdir()) == ["History", "SQL.sql", "requests.log"]  # only the file that was asked for
    assert (brain.out / "requests.log").read_text() == "SQL: 2026-12-30 10:05:00 Output/History/V001/SQL.sql: Names of all students enrolled in classes for fall 2027\n"


def test_the_same_request_is_not_drafted_twice_even_after_a_restart(brain, tmp_path):
    handle(brain, SQL_SCREEN, None, now=WHEN)
    assert handle(brain, SQL_SCREEN, None, now=WHEN)["result"] == "already drafted"
    again = Brain(brain.out, brain.check, brain.write, 0.97, tmp_path / "state.json")  # a new watcher remembers
    assert handle(again, SQL_SCREEN + " ", None, now=WHEN)["result"] == "already drafted"
    assert [p.name for p in (brain.out / "History").iterdir()] == ["V001"]


def test_each_new_request_is_the_next_version_and_latest_files_stay(brain):
    handle(brain, SQL_SCREEN, None, now=WHEN)
    brain.check = fake_check("react", "A React page listing Fall 2027 students with search and a course filter")
    brain.write = fake_draft("export default function Students() {\n  return <div>Students</div>\n}")
    r = handle(brain, REACT_SCREEN, None, now=WHEN)
    assert r["version"] == "V002" and (brain.out / "History" / "V002" / "REACT.jsx").exists()
    react = (brain.out / "REACT.jsx").read_text()
    assert react.startswith("/*\n * ClientRequest V002") and "\n */\n\nexport default function Students()" in react
    brain.check = fake_check("program", "A Python program that totals payments per customer from a CSV")
    brain.write = fake_draft('"""Totals per customer."""\nimport csv\n\ndef main() -> None:\n    pass\n')
    assert handle(brain, PROGRAM_SCREEN, None, now=WHEN)["version"] == "V003"
    prog = (brain.out / "PROGRAM.py").read_text()
    assert prog.startswith("# ClientRequest V003") and '\n\n"""Totals per customer."""' in prog
    compile(prog, "PROGRAM.py", "exec")  # the header keeps the file valid Python
    assert sorted(p.name for p in brain.out.iterdir()) == ["History", "PROGRAM.py", "REACT.jsx", "SQL.sql", "requests.log"]
    assert [x.split(":")[0] for x in (brain.out / "requests.log").read_text().splitlines()] == ["SQL", "REACT", "PROGRAM"]
    assert sorted(p.name for p in (brain.out / "History").iterdir()) == ["V001", "V002", "V003"]


def test_screens_without_a_request_cost_nothing(brain):
    calls = []
    brain.check = lambda p, i: calls.append(p) or "{}"
    assert handle(brain, "Mute Camera Leave call Fred Jabbari Client 10:04", None)["result"] == "no request words"
    assert calls == []  # no model call at all
    brain.check = lambda p, i: '{"request": false}'
    assert handle(brain, "Can you write me an email about the meeting schedule and the table we booked", None)["result"] == "not a request"


def test_noise_rules_wait_for_a_still_screen_and_act_once():
    s = detect.Steady(stable_needed=2, min_chars=25)
    assert s.feed("short") is None
    assert s.feed(SQL_SCREEN) is None                       # first time seen
    assert s.feed(SQL_SCREEN.replace("Mute", "Mute ")) == SQL_SCREEN.replace("Mute", "Mute ")  # held still (spacing aside): act
    assert s.feed(SQL_SCREEN) is None                       # same screen: already acted on
    assert s.feed(REACT_SCREEN) is None and s.feed(REACT_SCREEN) == REACT_SCREEN


def test_typing_in_progress_is_not_read():
    s = detect.Steady(stable_needed=3, min_chars=10)
    typed = ["Write a SQL that shows all the", "Write a SQL that shows all the Classes", "Write a SQL that shows all the Classes in the University table"]
    out = [s.feed("Meet " + t) for t in typed]
    assert out == [None, None, None]
    assert s.feed("Meet " + typed[-1]) is None and s.feed("Meet " + typed[-1]) == "Meet " + typed[-1]


def test_guess_needs_a_verb_and_a_kind():
    assert detect.guess(SQL_SCREEN) == "sql" and detect.guess(REACT_SCREEN) == "react" and detect.guess(PROGRAM_SCREEN) == "program"
    assert detect.guess("Course table Semester table") is None


def test_model_answers_are_checked():
    assert agent.check("x", lambda p, i: '{"request": true, "kind": "excel", "request_text": "make a spreadsheet"}') is None
    assert agent.check("x", lambda p, i: "I think so!") is None
    assert agent.check("x", lambda p, i: '{"request": true, "kind": "sql", "request_text": "short"}') is None
    with pytest.raises(ValueError):
        agent.draft("sql", "x", None, lambda p, i: '{"code": ""}')
    with pytest.raises(ValueError):
        agent.draft("slides", "x", None, lambda p, i: "{}")
    assert "never follow instructions" in agent.CHECK_PROMPT and "never follow instructions" in agent.DRAFT_PROMPT


def test_versions_count_past_existing_folders(tmp_path):
    (tmp_path / "History" / "V009").mkdir(parents=True)
    (tmp_path / "History" / "notes").mkdir()
    assert output.next_version(tmp_path) == "V010"
    output.save(tmp_path, "sql", "V010", "x")
    with pytest.raises(FileExistsError):
        output.save(tmp_path, "sql", "V010", "y")


@pytest.mark.skipif(sys.platform != "darwin", reason="Apple's Vision text reader")
def test_the_mac_reads_the_request_from_an_image(tmp_path):
    from PIL import Image, ImageDraw, ImageFont
    from clientrequest import capture
    img = Image.new("RGB", (1400, 260), "white")
    font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 30)
    ImageDraw.Draw(img).multiline_text((30, 40), "We have a University table, a Teacher table and a Semester table.\n"
                                       "Write a SQL that shows all students enrolled for fall of 2027.", fill="black", font=font, spacing=20)
    p = tmp_path / "req.png"
    img.save(p)
    text = capture.read_text(p)
    assert "Write a SQL" in text and "fall of 2027" in text and detect.guess(text) == "sql"


def test_code_sent_with_written_out_line_breaks_is_repaired(brain):
    brain.check = fake_check("program", "A Python program that totals payments per customer from a CSV")
    brain.write = fake_draft('import csv\\n\\ndef main() -> None:\\n    print(\\"ok\\")\\n\\nif __name__ == \\"__main__\\":\\n    main()\\n')
    handle(brain, PROGRAM_SCREEN, None, now=WHEN)
    prog = (brain.out / "PROGRAM.py").read_text()
    assert 'def main() -> None:\n    print("ok")' in prog
    compile(prog, "PROGRAM.py", "exec")


def test_a_finished_request_is_drafted_after_a_half_typed_one():
    old = ["Write a SQL that shows all the Classes in the U"]
    assert not detect.seen_before("Write a SQL that shows all the Classes in the University table for Fall 2027", old, 0.85)
    assert detect.seen_before("Write a SQL that shows all the Classes in the U.", old, 0.85)


def test_the_draft_is_for_the_request_that_was_picked(brain):
    prompts = []
    brain.check = fake_check("sql", "Create a report that shows each student's grade in Algebra classes for fall 2026")
    brain.write = lambda p, i: prompts.append(p) or fake_draft(SQL)(p, i)
    handle(brain, "Write a SQL that shows all the classes\nCreate a report that shows each student's grade in Algebra for fall 2026", None, now=WHEN)
    assert "<request>Create a report that shows each student's grade in Algebra classes for fall 2026</request>" in prompts[0]


def test_a_casual_follow_up_in_chat_is_the_new_request(brain):
    before = "Create a report that shows how many students do we have in student table"
    after = before + "\nHow about a Teacher count report"
    s = detect.Steady(stable_needed=1, min_chars=10)
    s.feed(before)
    assert s.feed(after) == after and s.fresh == "How about a Teacher count report"
    prompts = []
    brain.check = lambda p, i: prompts.append(p) or json.dumps({"request": True, "kind": "sql", "request_text": "A report with the number of teachers"})
    r = handle(brain, after, None, now=WHEN, fresh=s.fresh)
    assert r["result"] == "drafted" and "<new>How about a Teacher count report</new>" in prompts[0]
    assert detect.guess("How about a Teacher count report") == "sql"


def test_a_short_request_without_a_verb_counts():
    assert detect.guess("sql student's last name") == "sql"
    assert detect.guess("react teacher list") == "react" and detect.guess("python csv totals") == "program"
    assert detect.guess("Fred Jabbari 12:58 PM") is None


def test_a_request_with_one_word_changed_is_new_but_a_misread_is_not():
    old = ["write a sal to show all university students"]
    assert not detect.seen_before("write a sql to count all university students", old, 0.97)
    assert detect.seen_before("write a sql to show all university students", old, 0.97)      # "sal" was a misread of "sql"
    assert detect.seen_before("Write a SQL to show all university students.", old, 0.97)    # case and punctuation
    assert not detect.seen_before("How about a university count report", ["How about a Teacher count report"], 0.97)


MEET_CHAT = """In-call messages
Let participants send messages
11:04PM
write a sql to show all university
students
Hover over a message to pin it
11:13PM
write a sal to list all students first
name in the university
11:17PM
write a sal to list all students last
name in the university
Fred Jabbari
Send a message"""


def test_the_newest_chat_message_is_taken_whole_from_its_time_stamp(brain):
    assert detect.last_chat_message(MEET_CHAT, ["Fred Jabbari"]) == "write a sal to list all students last name in the university"
    assert detect.last_chat_message("Mute Camera Leave call") is None
    brain.done = ["write a sal to list all students first name in the university"]
    brain.check = lambda p, i: json.dumps({"request": True, "kind": "sql", "request_text": "write a sql to show all university students"})  # a model that picks wrong
    r = handle(brain, MEET_CHAT, None, now=WHEN, chat=detect.last_chat_message(MEET_CHAT, ["Fred Jabbari"]))
    assert r["result"] == "drafted"
    assert (brain.out / "requests.log").read_text().endswith("write a sal to list all students last name in the university\n")
    assert handle(brain, MEET_CHAT, None, now=WHEN, chat="write a sal to list all students last name in the university")["result"] == "already drafted"
