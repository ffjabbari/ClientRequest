"""iteration.003: the call's transcript from Live Captions, and Webex as a meeting window."""
import json
from datetime import datetime
from pathlib import Path
from clientrequest import capture
from clientrequest.transcript import Transcript
from test_iteration001 import eng  # noqa: F401 (fixture)

CAP = "Live Captions\n{}"


def clock(times):
    it = iter(times)
    return lambda: next(it)


def test_caption_lines_go_into_the_transcript_and_a_growing_line_replaces_the_last(eng):  # noqa: F811
    eng.live("captions", CAP.format("the starting point is not written"))
    eng.live("captions", CAP.format("we need a report of"))
    eng.live("captions", CAP.format("we need a report of students over 27"))
    eng.live("captions", CAP.format("and sort them by last name please"))
    t = (eng.brain.out / "TRANSCRIPT.txt").read_text()
    body = [x for x in t.splitlines()[2:] if x]
    assert len(body) == 2
    assert body[0].endswith("[Live Captions]  we need a report of students over 27")
    assert body[1].endswith("and sort them by last name please")
    assert "starting point" not in t
    assert list((eng.brain.out / "Transcript").glob("*.txt"))[0].read_text() == t
    assert oct((eng.brain.out / "TRANSCRIPT.txt").stat().st_mode & 0o777) == "0o600"


def test_meeting_window_lines_are_left_out_unless_asked(tmp_path):
    times = [datetime(2026, 12, 31, 21, 0)] + [datetime(2026, 12, 31, 21, 0, 5)] * 3
    t = Transcript(tmp_path, ("captions",), clock=clock(times))
    t.add("meet", "some shared screen text here")
    assert not (tmp_path / "TRANSCRIPT.txt").exists()
    t.add("captions", "hello there everyone")
    assert "21:00:05  [Live Captions]  hello there everyone" in (tmp_path / "TRANSCRIPT.txt").read_text()
    assert (tmp_path / "Transcript" / "2026-12-31_2100.txt").exists()


def test_a_webex_window_is_a_meeting_window():
    cfg = json.loads((Path(__file__).parents[1] / "config.json").read_text())
    wins = [{"app": "Google Chrome", "title": "Cisco Webex Meetings", "id": 1, "area": 900_000}]
    assert capture.pick(wins, cfg["sources"]["meet"])["id"] == 1
    app = [{"app": "Webex", "title": "Meeting", "id": 2, "area": 900_000}]
    assert capture.pick(app, cfg["sources"]["meet"])["id"] == 2


def test_the_live_captions_settings_page_is_not_the_captions_window():
    rules = [{"app": "*", "title": "Live Captions", "not_apps": ["System Settings"]}, {"app": "Live Captions", "title": ""}]
    settings = {"app": "System Settings", "title": "Live Captions", "id": 3, "area": 900_000}
    assert capture.pick([settings], rules, min_area=20_000) is None
    panel = {"app": "Live Captions", "title": "", "id": 4, "area": 60_000}
    assert capture.pick([settings, panel], rules, min_area=20_000)["id"] == 4


def test_live_captions_is_no_longer_read_from_the_screen():
    cfg = json.loads((Path(__file__).parents[1] / "config.json").read_text())
    assert cfg["sources"]["captions"] == [] and cfg["listen"]["on"] is True  # macOS hides Live Captions' text from screen capture
