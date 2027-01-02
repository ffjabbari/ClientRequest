"""iteration.004: the Mac's sound (and, if on, the microphone) to text by the ClientRequest Listen app: the transcript, HEARD lines, requests."""
import json
from clientrequest import listen as L
from test_iteration001 import eng  # noqa: F401 (fixture)


def test_a_growing_line_is_finished_by_the_next_line_by_its_final_text_or_by_quiet():
    s = L.Speech("mac", quiet=3, run=1)
    assert s.feed({"seg": 1, "text": "please write"}, 0) == [("grow", "mac", "1.1", "please write")]
    assert s.feed({"seg": 1, "text": "please write a SQL query"}, 1) == [("grow", "mac", "1.1", "please write a SQL query")]
    assert s.feed({"seg": 1, "text": "please write a SQL query"}, 2) == []
    assert s.feed({"seg": 2, "text": "thanks"}, 3) == [("done", "mac", "1.1", "please write a SQL query"), ("grow", "mac", "1.2", "thanks")]
    assert s.tick(4) == [] and s.tick(6.5) == [("done", "mac", "1.2", "thanks")]
    assert s.feed({"seg": 2, "text": "thanks again"}, 7) == []                           # a partial for a finished line is ignored
    assert s.feed({"seg": 2, "text": "thanks again", "final": True}, 8) == [("revise", "mac", "1.2", "thanks again")]
    assert s.feed({"seg": 3, "text": "done now", "final": True}, 9) == [("grow", "mac", "1.3", "done now"), ("done", "mac", "1.3", "done now")]


def test_the_listener_reads_new_whole_lines_keeps_sources_apart_and_starts_the_app_once_a_minute(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "EXE", tmp_path / "cr-listen")
    (tmp_path / "cr-listen").write_text("")
    heard = tmp_path / "heard.jsonl"
    heard.write_text('{"src": "mac", "seg": 9, "text": "old line from before"}\n')
    t, starts = {"now": 100.0}, []
    ears = L.Listener({"listen": {"quiet_seconds": 3}}, heard, starter=lambda: starts.append(1), alive=lambda: False, clock=lambda: t["now"])
    assert ears.ensure() and not ears.ensure() and len(starts) == 1
    with heard.open("a") as f:
        f.write('{"ready": true, "src": "mac"}\n' + json.dumps({"src": "mac", "seg": 1, "text": "we need a report"}) + "\n"
                + json.dumps({"src": "mic", "seg": 1, "text": "sure"}) + "\n" + '{"src": "mac", "seg": 1, "te')
    got = ears.read()
    assert got[0][0] == "ready" and got[1:] == [("grow", "mac", "1.1", "we need a report"), ("grow", "mic", "1.1", "sure")]
    with heard.open("a") as f:
        f.write('xt": "we need a report of students over 27"}\n')
    assert ears.read() == [("grow", "mac", "1.1", "we need a report of students over 27")]
    t["now"] += 5
    assert sorted(ears.read()) == [("done", "mac", "1.1", "we need a report of students over 27"), ("done", "mic", "1.1", "sure")]
    with heard.open("a") as f:  # the app started again: its lines count from 1 again, under a new run
        f.write('{"ready": true, "src": "mac"}\n{"src": "mac", "seg": 1, "text": "hello again"}\n')
    assert ears.read()[1] == ("grow", "mac", "2.1", "hello again")
    t["now"] += 61
    assert ears.ensure() and len(starts) == 2


def test_heard_speech_fills_the_transcript_prints_heard_and_waits_as_a_request(eng):  # noqa: F811
    eng.speech([("ready", {"src": "mac"}), ("grow", "mac", "1.1", "write sql to list"), ("grow", "mic", "1.1", "okay"),
                ("grow", "mac", "1.1", "write sql to list students over 27"), ("done", "mac", "1.1", "write sql to list students over 27"),
                ("revise", "mac", "1.1", "Write SQL to list students over 27.")])
    t = (eng.brain.out / "TRANSCRIPT.txt").read_text()
    lines = [x for x in t.splitlines()[2:] if x]
    assert len(lines) == 2 and lines[0].endswith("[heard]  Write SQL to list students over 27.") and lines[1].endswith("[mic]  okay")
    assert any(x.startswith("HEARD: write sql to list students over 27") for x in eng.said)
    assert any(x.startswith("PENDING:") and "students over 27" in x for x in eng.said)
    assert any("listening to the Mac's sound" in x for x in eng.said)
    eng.command(".", "")
    assert (eng.brain.out / "SQL.sql").exists()


def test_speech_is_never_a_command_and_stops_with_at_meet(eng):  # noqa: F811
    eng.speech([("done", "mac", "1.1", ". auto")])
    assert eng.state.mode == "manual"
    eng.command("@", "meet")
    eng.speech([("done", "mac", "1.2", "write sql for the teachers please")])
    assert not any("teachers please" in x for x in eng.said if x.startswith("HEARD"))


def test_a_spoken_follow_up_joins_the_waiting_request(eng):  # noqa: F811
    eng.speech([("done", "mac", "1.1", "Can you write a SQL query that lists the students older than 30?")])
    eng.speech([("done", "mac", "1.2", "Also show how many courses each one takes")])
    eng.speech([("done", "mac", "1.3", "sounds good")])
    assert eng.state.pending["words"] == "Can you write a SQL query that lists the students older than 30? Also show how many courses each one takes"
    assert any(x.startswith("PENDING: SQL? speech: Can you write") for x in eng.said)


def test_a_one_word_fragment_starts_the_next_line_instead_of_standing_alone():
    s = L.Speech("mac", quiet=3, run=1)
    assert s.feed({"seg": 1, "text": "Write"}, 0) == [("grow", "mac", "1.1", "Write")]
    got = s.feed({"seg": 2, "text": "a SQL query to list students"}, 1)
    assert got == [("drop", "mac", "1.1", ""), ("grow", "mac", "1.2", "Write a SQL query to list students")]
    assert s.feed({"seg": 2, "text": "a SQL query to list students over 31"}, 2) == [("grow", "mac", "1.2", "Write a SQL query to list students over 31")]
    assert s.tick(6) == [("done", "mac", "1.2", "Write a SQL query to list students over 31")]
    assert s.feed({"seg": 3, "text": "next thing here"}, 7) == [("grow", "mac", "1.3", "next thing here")]  # the carry was used once


def test_a_dropped_fragment_leaves_the_transcript(eng):  # noqa: F811
    eng.speech([("grow", "mac", "1.1", "Write"), ("drop", "mac", "1.1", ""), ("grow", "mac", "1.2", "Write a SQL query for students over 31"),
                ("done", "mac", "1.2", "Write a SQL query for students over 31")])
    lines = [x for x in (eng.brain.out / "TRANSCRIPT.txt").read_text().splitlines()[2:] if x]
    assert len(lines) == 1 and lines[0].endswith("Write a SQL query for students over 31")


def test_ordinary_talk_in_a_video_is_not_a_spoken_request(eng):  # noqa: F811
    eng.speech([("done", "mac", "1.1", "It made an impression on me and since then I've looked in the mirror every morning")])
    eng.speech([("done", "mac", "1.2", "Most people think it is all they'll ever need")])
    assert eng.state.pending is None


def test_saying_the_same_request_again_does_not_double_it(eng):  # noqa: F811
    r = "Write a SQL query to list all university students over the age of 31"
    eng.speech([("done", "mac", "1.1", r)])
    eng.speech([("done", "mac", "1.2", r)])
    assert eng.state.pending["words"] == r


def test_a_dot_drafts_the_last_thing_heard_even_when_it_was_misheard(eng):  # noqa: F811
    eng.speech([("done", "mac", "1.1", "Write UL blah to list the university students over the age of 35")])
    assert eng.state.pending is None  # misheard: no word says what kind it is
    eng.command(".", "")
    assert (eng.brain.out / "SQL.sql").exists()
    assert any("the last thing heard, drafted because you typed a dot" in x for x in eng.said)


def test_common_mishearings_of_sql_query_still_count():
    from clientrequest import detect
    assert detect.guess("Write UL quarry to list the university students over the age of 35") == "sql"
    assert detect.guess("write a sequel to list the teachers") == "sql"
