import re
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import chat
from core import School, check
from solver import generate


def facts(**k):
    return {**{x: [] for x in ("days", "timings", "classes", "rooms", "teachers", "lessons", "electives", "replace", "remove", "show", "not_supported")}, "kind": "change", **k}


def timing(**k):
    return {**dict(name="Main", start="", end="", periods=0, minutes=0, breaks=[]), **k}


def teach(subject, classes, teachers, times=0, each=1, **k):
    return dict(subject=subject, classes=classes, teachers=teachers, times_per_week=times, periods_each=each, **k)


FIRST = facts(
    days=["Mon", "Tue", "Wed", "Thu", "Fri"],
    timings=[timing(start="08:30", end="15:30", periods=7, breaks=[{"after_period": 0, "start": "12:00", "minutes": 40}])],
    classes=[{"name": "9A", "batches": ["B1", "B2"]}, {"name": "9B"}],
    teachers=[{"name": "Ravi", "unavailable": [{"day": "Fri", "start": "12:00", "end": "23:59"}], "max_periods_per_day": 4}],
    lessons=[teach("Maths", ["all"], ["Ravi"], 6), teach("Physics lab", ["9A"], ["John"], 1, 2, room="Physics lab", batches=["B1", "B2"]),
             teach("English", ["9A", "9B"], ["Sita"])])


def test_first_message_becomes_a_checked_timetable():
    d, notes = chat.apply({}, FIRST)
    rows = d["timings"][0]["periods"]
    assert rows[0]["start"] == "08:30" and len([r for r in rows if not r["break"]]) == 7 and rows[-1]["end"] <= "15:30"
    assert d["teachers"][0]["unavailable"] == "Fri 12:00-23:59" and d["teachers"][0]["max_per_day"] == 4
    assert any("one Physics lab" in a for a in notes["assumed"]) and any("English" in a for a in notes["assumed"])
    r = generate(d, 5)
    assert r["status"] == "ok" and check(School(d), r["entries"]) == []


def test_follow_up_changes_only_what_was_said():
    d, _ = chat.apply({}, FIRST)
    e, _ = chat.apply(d, facts(teachers=[{"name": "mr. ravi", "unavailable": [{"day": "Mon", "start": "00:00", "end": "23:59"}]}], lessons=[teach("maths", [], [], 5)]))
    assert len(e["teachers"]) == len(d["teachers"]) and e["teachers"][0]["unavailable"] == "Fri 12:00-23:59; Mon"
    maths = [n for n in e["lessons"] if n["subject"] == "Maths"]
    assert [n["per_week"] for n in maths] == [5, 5] and maths[0]["teachers"] == ["Ravi"]
    lab = [n for n in chat.apply(e, facts(lessons=[teach("Physics lab", ["9A"], ["Meena"])]))[0]["lessons"] if n["subject"] == "Physics lab"]
    assert [(n["groups"], n["teachers"], n["length"]) for n in lab] == [(["9A:B1"], ["Meena"], 2), (["9A:B2"], ["Meena"], 2)]
    assert d["teachers"][0]["unavailable"] == "Fri 12:00-23:59"  # the original is untouched


def test_removing_and_short_saturday():
    d, _ = chat.apply({}, FIRST)
    d, _ = chat.apply(d, facts(remove=[{"kind": "class", "name": "9B"}, {"kind": "absences", "name": "Ravi"}, {"kind": "room", "name": "Moon"}],
                               timings=[timing(only_days=["Sat"], end="11:30")]))
    assert {n["groups"][0].split(":")[0] for n in d["lessons"]} == {"9A"} and d["teachers"][0]["unavailable"] == ""
    assert d["days"][-1] == "Sat" and d["timings"][0]["exceptions"]["Sat"][-1]["end"] <= "11:30" and len(d["timings"]) == 1


def test_day_layout():
    rows, _ = chat.lay_out({"start": 480, "end": 960, "periods": 8, "breaks": [{"after": 4, "start": 0, "minutes": 40}]})
    assert (rows[0]["end"], rows[4], rows[-1]["end"]) == ("08:55", {"start": "11:40", "end": "12:20", "break": True}, "16:00")
    rows, note = chat.lay_out({"start": 510, "end": 930, "periods": 7, "breaks": [{"after": 0, "start": 720, "minutes": 40}]})
    assert note is None and {"start": "12:00", "end": "12:40", "break": True} in rows and rows[-1]["end"] == "15:30" and len(rows) == 8
    assert "not 12:00" in chat.lay_out({"start": 510, "periods": 7, "minutes": 50, "breaks": [{"after": 0, "start": 720, "minutes": 40}]})[1]
    _, note = chat.lay_out({"start": 480, "end": 900, "periods": 8, "minutes": 60, "breaks": []})
    assert "end at 16:00, not 15:00" in note
    assert [chat._time(t) for t in ("8", "8:30", "1:15 pm", "12 am", "noonish")] == [480, 510, 795, 0, None]


def test_model_failures_are_plain_sentences(monkeypatch):
    class Reply:
        def __init__(self, **k): self.k = k
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self, *a): return json.dumps(self.k).encode()
    for reply, words in ((Reply(done_reason="length", message={"content": "{"}), "too long"), (Reply(done_reason="stop", message={"content": "oops"}), "could not read")):
        monkeypatch.setattr(chat.urllib.request, "urlopen", lambda *a, **k: reply)
        with pytest.raises(chat.ChatError, match=words):
            chat.chat("hi", {})
    def down(*a, **k): raise ConnectionRefusedError
    monkeypatch.setattr(chat.urllib.request, "urlopen", down)
    with pytest.raises(chat.ChatError, match="not running"):
        chat.chat("hi", {})


def test_facts_and_filling_empty_periods():
    d, _ = chat.apply({}, FIRST)
    entries = generate(d, 5)["entries"]
    free, _ = chat._free(School(d), entries)
    sheet = chat.fact_sheet(d, entries, "empty hours?")
    assert f"9B has {free['9B']} empty periods a week" in sheet and "Ravi is not available: Friday from 12:00 PM" in sheet
    mine = [l for l in sheet.split("9B (class)")[1].splitlines()[1:6]]
    spans = [m for l in mine for m in re.findall(r"(\d+)(?:-(\d+))? \(", re.split(r"Empty[^:]*:", l)[1])]
    assert sum(int(b or a) - int(a) + 1 for a, b in spans) == free["9B"]
    full, notes = chat.apply(d, facts(fill_empty=True, fill_with="Library"), entries)
    assert not any("still" in p for p in notes["problems"])
    r = generate(full, 5)
    assert r["status"] == "ok" and check(School(full), r["entries"]) == []
    assert sum(chat._free(School(full), r["entries"])[0].values()) <= 2
    more, notes = chat.apply(d, facts(fill_empty=True), entries)
    assert sum(n["per_week"] for n in more["lessons"]) > sum(n["per_week"] for n in d["lessons"])
    assert generate(more, 5)["status"] == "ok"


def test_question_changes_nothing(monkeypatch):
    d, _ = chat.apply({}, FIRST)
    monkeypatch.setattr(chat, "ask_model", lambda *a: facts(kind="question", days=["Sat"]))
    monkeypatch.setattr(chat, "_call", lambda messages, **k: "**9B** has some.")
    r = chat.chat("what about the empty hours?", d, [])
    assert not r["changed"] and r["reply"] == "9B has some."


def test_replace_and_rules_for_all_teachers():
    d, _ = chat.apply({}, FIRST)
    old = d["lessons"][0]["teachers"][0]
    e, notes = chat.apply(d, facts(replace=[{"old": old, "new": "Nina"}], teachers=[{"name": "all", "max_periods_per_day": 4}]))
    assert not any(old in n["teachers"] for n in e["lessons"]) and any("Nina" in n["teachers"] for n in e["lessons"])
    assert all(t["max_per_day"] == 4 for t in e["teachers"]) and not any(t["name"] == "all" for t in e["teachers"])
    _, notes = chat.apply(d, facts(replace=[{"old": "Nobody", "new": "Nina"}]))
    assert notes["problems"]


def test_free_teachers_are_worked_out_in_code():
    d, _ = chat.apply({}, FIRST)
    entries, s = generate(d, 5)["entries"], School(d)
    sheet = chat.fact_sheet(d, entries, "who is free on Monday period 1?")
    first = [e for e in entries if e["day"] == "Mon" and e["period"] == 0]
    line = next(l for l in sheet.splitlines() if l.startswith("Monday period 1 "))
    free = line.split("cover: ")[1].split(".")[0]
    assert first and all(t not in free for e in first for t in s.lessons[e["lesson"]]["teachers"])


def test_day_ends_exactly_when_minutes_do_not_divide():
    rows, _ = chat.lay_out({"start": 540, "end": 1020, "periods": 8, "breaks": [{"after": 4, "start": 0, "minutes": 60}]})
    assert rows[-1]["end"] == "17:00" and sum(not r["break"] for r in rows) == 8


def test_short_break_keeps_lunch_and_new_class_copies_counts():
    d, _ = chat.apply({}, facts(timings=[{"name": "Main", "start": "09:00", "end": "15:30", "periods": 7, "breaks": [{"after_period": 0, "start": "12:00", "minutes": 40}]}],
                                classes=[{"name": "9A"}], lessons=[{"subject": "Maths", "classes": ["9A"], "teachers": ["Ravi"], "times_per_week": 6, "periods_each": 1}]))
    d, _ = chat.apply(d, facts(timings=[{"name": "Main", "breaks": [{"after_period": 2, "start": "", "minutes": 10}]}], classes=[{"name": "9B"}],
                               lessons=[{"subject": "Maths", "classes": ["9B"], "teachers": [], "times_per_week": 0, "periods_each": 0}]))
    rows = d["timings"][0]["periods"]
    assert [(r["start"], r["end"]) for r in rows if r["break"]][1] == ("12:00", "12:40") and sum(r["break"] for r in rows) == 2
    assert sum(not r["break"] for r in rows) == 7 and rows[-1]["end"] == "15:30" and all(x["end"] == y["start"] for x, y in zip(rows, rows[1:]))
    assert [(n["per_week"], n["teachers"]) for n in d["lessons"]] == [(6, ["Ravi"]), (6, ["Ravi"])]


def test_no_guessed_pronoun(monkeypatch):
    monkeypatch.setattr(chat, "_call", lambda messages, **k: "Ravi is free at 09:00. She likes it, her day is short.")
    assert chat.answer("when is Ravi free?", {"teachers": [{"name": "Ravi"}, {"name": "Sita"}], "lessons": [{}]}, []) == "Ravi is free at 9:00 AM. Ravi likes it, Ravi's day is short."


def test_college_electives_and_combined_lecture():
    d, notes = chat.apply({}, facts(
        classes=[{"name": "CSE-A"}, {"name": "CSE-B"}],
        lessons=[{"subject": "Ethics", "classes": ["all"], "combined": True, "teachers": ["Bose"], "times_per_week": 2, "periods_each": 1},
                 {"subject": "Maths", "classes": ["all"], "combined": False, "teachers": ["Rao"], "times_per_week": 4, "periods_each": 1}],
        electives=[{"classes": ["CSE-A", "CSE-B"], "times_per_week": 3, "periods_each": 1, "choices": [{"subject": "AI", "teacher": "Meera"}, {"subject": "Cloud", "teacher": "John"}]}]))
    assert not notes["problems"] and len(d["lessons"]) == 5
    r = generate(d, 5)
    assert r["status"] == "ok" and check(School(d), r["entries"]) == []
    when = lambda sub: sorted((e["day"], e["period"]) for e in r["entries"] if next(n for n in d["lessons"] if n["id"] == e["lesson"])["subject"] == sub)
    assert when("AI") == when("Cloud") and len(when("AI")) == 3 and len(when("Ethics")) == 2
    assert chat._free(School(d))[0] == chat._free(School(d), r["entries"])[0]
    again, _ = chat.apply(d, facts(electives=[{"classes": [], "times_per_week": 2, "periods_each": 0, "choices": [{"subject": "AI", "teacher": ""}, {"subject": "Cloud", "teacher": ""}]}]))
    assert len(again["lessons"]) == 5 and {n["per_week"] for n in again["lessons"] if n["together"]} == {2}
    third, notes = chat.apply(d, facts(electives=[{"classes": [], "times_per_week": 0, "periods_each": 0, "choices": [{"subject": "Robotics", "teacher": "Arun"}]}],
                                       lessons=[{"subject": "AI", "classes": ["CSE-B"], "teachers": ["Meera"], "times_per_week": 3, "periods_each": 1}]))
    chosen = [n for n in third["lessons"] if n["together"]]
    assert not notes["problems"] and len(chosen) == 3 and len({n["together"] for n in chosen}) == 1 and len(third["lessons"]) == 6
    r = generate(third, 5)
    assert r["status"] == "ok" and check(School(third), r["entries"]) == []
    more, _ = chat.apply(d, facts(lessons=[{"subject": "AI", "classes": ["all"], "teachers": [], "times_per_week": 4, "periods_each": 0}]))
    assert len(more["lessons"]) == 5 and {n["per_week"] for n in more["lessons"] if n["together"]} == {4}


def test_every_kind_of_question_gets_its_exact_facts():
    d, _ = chat.apply({}, FIRST)
    entries, s = generate(d, 5)["entries"], School(d)
    now = chat.parse_now("2026-12-28T10:20")  # a Monday
    ask = lambda q, h=(): chat.fact_sheet(d, entries, q, h, now).split("Most useful")[1]
    busy = lambda t, day, p: any(e["day"] == day and e["period"] <= p < e["period"] + s.lessons[e["lesson"]]["length"] and t in s.lessons[e["lesson"]]["teachers"] for e in entries)
    for q, day in (("whn is ravi fre tmrw 1st period", "Tue"), ("is Ravi free today first hour?", "Mon"), ("Ravi thursday period 1", "Thu")):
        line = next(l for l in ask(q).splitlines() if l.startswith("Ravi on "))
        assert ("not free" in line) == busy("Ravi", day, 0)
    assert "- Friday:" in ask("and on Friday?", [{"role": "you", "text": "when is Sita free on Thursday?"}]) and "Sita (teacher)" in ask("and on Friday?", [{"role": "you", "text": "when is Sita free on Thursday?"}])
    assert "free of charge" in ask("is it free?") and "paper clip" in ask("can i upload a pdf?") and "both free" in ask("can we add one more English class for 9A?")
    assert "not a working day" in ask("any class on sunday?")
    cover = ask("Sita is absent on Monday")
    for l in (l for l in cover.splitlines() if l.startswith("- period") and "best first" in l):
        p = int(re.match(r"- period (\d+)", l)[1]) - 1
        assert not busy("Ravi", "Mon", p) or "Ravi" not in l.split("best first:")[1]


def test_asking_for_an_unknown_class_does_not_add_it(monkeypatch):
    d, _ = chat.apply({}, FIRST)
    monkeypatch.setattr(chat, "ask_model", lambda *a: facts(kind="show", classes=[{"name": "12C"}], show=["12C"]))
    monkeypatch.setattr(chat, "_call", lambda *a, **k: "There is no class 12C.")
    r = chat.chat("timetable of class 12C", d, generate(d, 5)["entries"])
    assert not r["changed"] and r["reply"] == "There is no class 12C." and r["data"] == d


def test_questions_before_there_is_a_timetable(monkeypatch):
    monkeypatch.setattr(chat, "ask_model", lambda *a: facts(kind="question"))
    monkeypatch.setattr(chat, "_call", lambda messages, **k: "Fine.")
    days = {"days": ["Mon", "Tue"], "timings": [], "classes": [], "teachers": [], "rooms": [], "subjects": [], "lessons": []}
    timed = {**days, "timings": [{"name": "Main", "periods": [], "exceptions": {}}]}
    for data, asks in (({}, "Which days"), (days, "Which days"), (timed, "What are your classes"), ({**timed, "classes": [{"name": "9A", "timing": "Main"}]}, "Who teaches")):
        for q in ("each faculty handles multiple subjects", "is it free?", "who is free on monday?", "hi"):
            assert asks in chat.chat(q, data, None)["reply"]
        assert "- Classes or sections" in chat.chat("what details do you need?", data, None)["reply"]
    first = chat.chat("hi", {}, None)["reply"]
    second = chat.chat("we have 8 labs", {}, None, [{"role": "you", "text": "hi"}, {"role": "bot", "text": first}])["reply"]
    assert "Which days" not in second and "working days" in second  # not the same words again


def test_a_vague_sentence_changes_nothing(monkeypatch):
    d, _ = chat.apply({}, FIRST)
    entries = generate(d, 5)["entries"]
    monkeypatch.setattr(chat, "_call", lambda *a, **k: "Yes, that works.")
    monkeypatch.setattr(chat, "ask_model", lambda *a: facts(lessons=[{"subject": "Maths", "teachers": ["Ravi"], "classes": ["9A"], "times_per_week": 9, "periods_each": 1}], not_supported=["each of the faculty handles multiple subjets"]))
    vague = chat.chat("each of the faculty handles multiple subjets", d, entries)
    assert not vague["changed"] and vague["reply"] and not vague["unsupported"]
    assert chat.chat("more maths for 9A please", d, entries)["changed"]
