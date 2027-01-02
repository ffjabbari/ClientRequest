"""iteration.005: .s .p .r .q (any start of sql, program, react, question), ": <words>" corrects what was read or heard, and PENDING
lines that show the kind ClientRequest thinks it is."""
from clientrequest import commands, engine
from test_iteration001 import answer_model, eng  # noqa: F401 (fixture)

MISHEARD = "Write UL blah to list the university students over the age of 35"


def test_any_start_of_the_four_kind_words_is_the_command_and_nothing_else_is():
    for line, want in ((".s", ".sql"), (". s", ".sql"), (".sq", ".sql"), (".SQL", ".sql"), (".p", ".program"), (".prog", ".program"),
                       (".r", ".react"), (".rea", ".react"), (".q", ".question"), (".qu", ".question"), (". question", ".question")):
        assert commands.parse(line) == (want, ""), line
    assert commands.parse(".s students over 35") == (".sql", "students over 35")
    for other in (".NET is fine", ".py", ". status", ". rules", ". postgres", ". go", ".. sql", "..."):
        assert commands.parse(other) is None or commands.parse(other)[0] in (".", "..", "..."), other


def test_dot_s_drafts_a_misheard_request_as_sql(eng):  # noqa: F811
    eng.speech([("done", "mac", "1.1", MISHEARD)])
    eng.command(*commands.parse(".s"))
    assert (eng.brain.out / "SQL.sql").exists()
    assert any(x.startswith("RULE: .sql") and "drafting now as SQL" in x for x in eng.said)


def test_a_correction_is_shown_then_drafted_on_the_dot(eng):  # noqa: F811
    eng.speech([("done", "mac", "1.1", MISHEARD)])
    eng.command(*commands.parse(": SQL query, students over 35"))
    assert not (eng.brain.out / "SQL.sql").exists()  # a correction never drafts by itself
    p = eng.state.pending
    assert p["words"].endswith("(Fred's correction: SQL query, students over 35)") and p["original"] == MISHEARD
    assert any(x.startswith("PENDING: SQL? speech: Write UL blah") for x in eng.said)
    eng.command(*commands.parse(": also sort by last name"))  # a second correction replaces the first, on the original words
    assert eng.state.pending["words"] == f"{MISHEARD} (Fred's correction: also sort by last name)"
    eng.command(".", "")
    assert (eng.brain.out / "SQL.sql").exists()
    assert any("his words win: also sort by last name" in p for p in eng.prompts)


def test_dot_s_with_words_corrects_and_drafts_in_one_line(eng):  # noqa: F811
    eng.speech([("done", "mac", "1.1", MISHEARD)])
    eng.command(*commands.parse(".s students over 35, sorted by last name"))
    assert (eng.brain.out / "SQL.sql").exists()
    assert any("his words win: students over 35, sorted by last name" in p for p in eng.prompts)


def test_pending_shows_the_kind_it_thinks(eng):  # noqa: F811
    eng.candidate("notes", "x", None, fresh="write a python program that counts the books")
    eng.candidate("notes", "x", None, fresh="please build a react dashboard of the grades")
    pend = [x for x in eng.said if x.startswith("PENDING:")]
    assert pend[0].startswith("PENDING: PROGRAM? DailyNotes:") and pend[1].startswith("PENDING: REACT? DailyNotes:")
    assert ".s .p .r .q to choose" in pend[0] and ": to correct" in pend[0]


def test_dot_q_answers_what_was_just_heard(eng, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(engine, "STATE", tmp_path)
    prompts = []
    eng.brain.write = answer_model(prompts)
    eng.speech([("done", "mac", "1.1", "How would you design the layers of a lakehouse for the claims data?")])
    eng.command(*commands.parse(".q"))
    assert (eng.brain.out / "ANSWER.md").exists() and "lakehouse" in prompts[-1]
    assert eng.state.pending is None


def test_a_short_colon_word_that_starts_a_screen_line_still_points_at_the_screen(eng):  # noqa: F811
    screen = "Agenda\nStart with a list of all teachers and their departments\nThanks"
    eng.last_seen = {"source": "doc", "text": screen, "image": None}
    eng.speech([("done", "mac", "1.1", MISHEARD)])
    eng.command(*commands.parse(":sta"))
    assert any("the part that starts with 'sta'" in x for x in eng.said)  # the older :sta still works


def test_nothing_to_correct_says_so(eng):  # noqa: F811
    eng.command(*commands.parse(": it is a SQL query"))
    assert not any(x.startswith("PENDING:") for x in eng.said)


def test_a_question_is_labeled_question_and_a_correction_is_called_a_correction(eng):  # noqa: F811
    eng.speech([("done", "mac", "1.1", "How would you design the tables for a small library that lends books?")])
    assert any(x.startswith("PENDING: QUESTION? speech: How would you design") for x in eng.said)
    eng.speech([("done", "mac", "1.2", "Can you write a SQL query that lists the students older than 30?")])
    assert any(x.startswith("PENDING: SQL? speech: Can you write") for x in eng.said)
    eng.command(*commands.parse(": and sort by last name"))
    assert any(x.startswith("RULE: : and sort by last name (terminal): correction of the waiting request") for x in eng.said)


def test_browser_tabs_and_meets_own_screens_are_not_requests(eng):  # noqa: F811
    from clientrequest import detect
    screen = ("• ffjabbari/Da × | 1 Google Onc × | • Using the A x\n| & Google Mer X | 1 Google On X | Voice - Call x | Voice - Call\n"
              "× G what is the\n#: Apps\nC All Bookmarks\nYou left the meeting\nRejoin\nReturn to home screen\nHow was the audio and video?\n"
              "Your meeting is safe\nNo one can join a meeting unless invited or\nadmitted by the host\nLearn more\n• Feedback")
    assert not detect.looks_like_request(detect.strip_browser(screen))
    eng.screen("meet", screen, None)
    assert eng.state.pending is None
