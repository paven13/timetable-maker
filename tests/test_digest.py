"""The working-out after the model has read a long description. The model's part is replaced by what it really answered."""
import json

import chat
import digest
from core import School, check
from solver import generate

TEXT = """Make the timetable for 3rd year IT, sections A and B. Monday to Friday, 7 periods of 45 mins starting 9am, lunch 12 to 12.30 after 4th period.

each section per week:
Web Technology 4 (Anitha), DBMS 4 (Suresh), Computer Networks 4 (Divya), Software Engineering 4 (Prakash), Probability and Statistics 5 (Lakshmi), Open Elective 3 (Farook), Web Technology lab (Anitha) and DBMS lab (Suresh) 3 periods each continuous, library 1, counselling 1.

only one computer lab for both sections. open elective must be at the same time for A and B, both sit together. Aptitude training on friday last 2 periods for both sections together, outside trainer.
Lakshmi mam comes only in the morning. Divya is not available on wednesday. Prakash sir has HOD meeting monday 1st period. counselling is monday last period, Suresh takes A and Anitha takes B.
dont put the same theory subject twice in a day."""
L, EVERY, OWN, BOTH, ROW = digest._l, "every class", "these classes, each on its own", "these classes together in one room", digest.ROW
FRAME = {"school_name": "", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"], "timings": [{"name": "Main", "classes": [], "only_days": [], "start": "09:00", "end": "17:15", "periods": 7, "minutes": 45,
         "breaks": [{"after_period": 4, "start": "12:00", "end": "12:30", "minutes": 0}]}], "classes": [{"name": "A", "batches": []}, {"name": "B", "batches": []}], "rooms": [{"name": "Computer lab", "how_many": 1}]}
LESSONS = {"lessons": [L("Web Technology 4 (Anitha)", "Web Technology", ["Anitha"], OWN, 4, classes=["B"]), L("DBMS 4 (Suresh)", "DBMS", ["Suresh"], OWN, 4, classes=["A"]), L("Computer Networks 4 (Divya)", "Computer Networks", ["Divya"], EVERY, 4),
                       L("Software Engineering 4 (Prakash)", "Software Engineering", ["Prakash"], EVERY, 4), L("Probability and Statistics 5 (Lakshmi)", "Probability and Statistics", ["Lakshmi"], EVERY, 5),
                       L("Open Elective 3 (Farook)", "Open Elective", ["Farook"], BOTH, 3, classes=["A", "B"]),
                       L("Web Technology lab (Anitha) and DBMS lab (Suresh) 3 periods each continuous", "Web Technology lab", ["Anitha"], EVERY, 3, ROW), L("DBMS lab (Suresh) 3 periods each continuous", "DBMS lab", ["Suresh"], EVERY, 3, ROW),
                       L("library 1", "Library", [], EVERY, 1), L("counselling 1", "Counselling", [], BOTH, 1, classes=["A", "B"], days=["Mon"], periods=["7"]),
                       L("Aptitude training on friday last 2 periods for both sections together", "Aptitude training", [], BOTH, 2, ROW, classes=["A", "B"], sessions=1, days=["Fri"], periods=["6", "7"])], "choices": []}
RULES = {"away": [{"words": "", "teacher": "Divya", "days": ["Wed"], "when": "whole day", "start": "", "end": "", "periods": []}, {"words": "", "teacher": "Prakash", "days": ["Mon"], "when": "periods", "start": "", "end": "", "periods": ["1"]}],
         "comes_only": [{"words": "", "teacher": "Lakshmi", "days": [], "part": "morning"}], "teacher_limit": [], "subject_once_a_day": True, "only_periods": [], "not_possible": []}


def fake(frame=FRAME, lessons=LESSONS, rules=RULES):
    def call(messages, **extra):
        return json.dumps({digest.FRAME_TEXT: frame, digest.LESSONS_TEXT: lessons, digest.RULES_TEXT: rules}[messages[0]["content"]])
    return call


def test_a_real_college_description(monkeypatch):
    monkeypatch.setattr(chat, "_call", fake())
    r = chat.chat(TEXT, {}, None)
    d, s = r["data"], School(r["data"])
    need = {c: sum(n["per_week"] * n["length"] for n in s.lessons.values() if any(g == c for g, _ in n["groups"])) for c in "AB"}
    assert need == {"A": 34, "B": 34} and d["timings"][0]["periods"][-1]["end"] == "14:45" and not any("17:15" in p or "5:15" in p for p in r["problems"])
    assert {(n["groups"][0], n["teachers"][0]) for n in d["lessons"] if n["subject"] == "Counselling"} == {("A", "Suresh"), ("B", "Anitha")}
    assert all(n["periods"] in ([7], [-1]) for n in d["lessons"] if n["subject"] == "Counselling")
    assert {n["room"] for n in d["lessons"] if n["length"] == 3} == {"Computer lab"}
    g = generate(d, 15)
    assert g["status"] == "ok" and check(s, g["entries"]) == []
    training = next(n["id"] for n in d["lessons"] if n["subject"] == "Aptitude training")
    assert [(e["day"], e["period"]) for e in g["entries"] if e["lesson"] == training] == [("Fri", 5)]
    again = chat.chat(TEXT, d, None)["data"]  # sent a second time, nothing doubles
    assert len(again["lessons"]) == len(d["lessons"])


def test_plain_numbers_win_over_the_model():
    assert digest._day_size("8 periods of 45 mins, 10 min tea break after 2nd period, 60 minutes lunch after period 4") == (8, 45)
    assert digest._day_size("from 8am to 3.55pm, 8 periods, 60 minutes lunch after period 4") == (8, None)
    assert digest._parts("9A: Maths 4 (Ravi)\n9B: Maths 5 (Sita)\n\nRavi is away on friday.", ["9A", "9B"]) == ["9A: Maths 4 (Ravi)", "9B: Maths 5 (Sita)", "Ravi is away on friday."]
    assert digest._named("Maths 4 a week for A and IT 2B", ["A", "B", "IT 2B"]) == ["A", "IT 2B"]


def test_two_teachers_and_a_weekly_count():
    text = "sections P and Q. each section per week: Maths 4 (Rekha for P, Jyoti for Q). Both sections sit together for Seminar with Neha, 2 periods a week."
    u = {"lessons": [L("Maths 4 (Rekha for P, Jyoti for Q)", "Maths", ["Rekha", "Jyoti"], EVERY, 4), L("sit together for Seminar with Neha", "Seminar", ["Neha"], BOTH, 2, ROW, classes=["P", "Q"]),
                     L("There is one science lab", "Science lab", [], EVERY, 0, "not said")], "choices": []}
    got, _ = digest.lessons(u, ["P", "Q"], {}, [{"name": "Science lab"}], text)
    assert [(n["subject"], n["teachers"], n["classes"], n["times_per_week"], n["periods_each"]) for n in got] == [
        ("Maths", ["Rekha"], ["P"], 4, 1), ("Maths", ["Jyoti"], ["Q"], 4, 1), ("Seminar", ["Neha"], ["P", "Q"], 2, 1)]


def test_absences_batches_and_rooms():
    text = "Ravi sir is there only in the mornings. Sita comes only on Monday and Tuesday. DBMS lab 3 hours for each batch, 2 batches B1 B2 per section, in computer lab. We have two physics labs."
    r = {"away": [{"words": "Ravi sir is there only in the mornings", "teacher": "Ravi", "days": [], "when": "morning", "start": "", "end": "", "periods": []},
                  {"words": "Sita comes only on Monday and Tuesday", "teacher": "Sita", "days": ["Mon", "Tue"], "when": "whole day", "start": "", "end": "", "periods": []}],
         "comes_only": [], "teacher_limit": [{"teacher": "all", "periods_a_day": 3}]}
    got = {t["name"]: t for t in digest.rules(r, ["Mon", "Tue", "Wed"], [(540, 600)], text)}
    assert [x["start"] for x in got["Ravi"]["unavailable"]] == ["12:00"] * 3 and [x["day"] for x in got["Sita"]["unavailable"]] == ["Wed"] and "all" not in got
    u = {"lessons": [L("DBMS lab 3 hours for each batch", "DBMS lab", ["Kumar"], "each batch on its own", 3, ROW, classes=["B1", "B2"])], "choices": []}
    got, _ = digest.lessons(u, ["CSE-A", "CSE-B"], {"CSE-A": ["B1", "B2"], "CSE-B": ["B1", "B2"]}, [], text)
    assert [(n["classes"], n["batches"], n["periods_each"]) for n in got] == [(["CSE-A"], ["B1", "B2"], 3), (["CSE-B"], ["B1", "B2"], 3)]
    f = digest.frame(text, {"days": [], "timings": [], "classes": [], "rooms": [{"name": "Computer lab", "how_many": 2}, {"name": "Physics lab", "how_many": 2}]})
    assert [r["lessons_at_once"] for r in f["rooms"]] == [0, 2]


def test_one_class_and_the_end_of_the_day():
    text = "class 5C, monday to saturday from 9am to 3:25 pm, 6 periods, 15 min tea break after 2nd period. 5C: English 2 (Rekha), Maths 6 (Meena)"
    u = {"days": ["Mon"], "timings": [{"name": "Main", "classes": [], "only_days": [], "start": "09:00", "end": "", "periods": 6, "minutes": 15, "breaks": []}], "classes": [{"name": "5C"}, {"name": "English"}], "rooms": []}
    f = digest.frame(text, u)
    assert f["days"] == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    assert [c["name"] for c in f["classes"]] == ["5C"] and (f["timings"][0]["end"], f["timings"][0]["minutes"]) == ("15:25", 0)


def test_a_new_day_does_not_replace_the_week():
    d = {**chat.blank(), "days": ["Mon", "Tue", "Wed", "Thu", "Fri"]}
    empty = {k: [] for k in ("timings", "classes", "rooms", "teachers", "lessons", "electives", "replace", "remove", "show", "not_supported")}
    assert chat.apply(d, {**empty, "days": ["Sat"]})[0]["days"] == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    assert chat.apply(d, {**empty, "days": ["Mon", "Tue", "Wed", "Thu"]})[0]["days"] == ["Mon", "Tue", "Wed", "Thu"]


def test_nothing_is_lost_and_nothing_is_counted_twice():
    part = "each section per week: Maths 4 (Ravi), English 5 (Sita), Club 1, Yoga 2."
    got = digest._left_out(part, [L("Maths 4 (Ravi)", "Maths", ["Ravi"], EVERY, 4), L("English 5 (Sita)", "English", ["Sita"], EVERY, 5)], ["A", "B"])
    assert [(n["subject"], n["number"]) for n in got] == [("Club", 1), ("Yoga", 2)]
    text = "Elective, 2 periods a week: students choose French (Ana) or German (Otto). Ravi has a meeting friday 1st period."
    u = {"lessons": [L("Elective, 2 periods a week", "Elective", ["Ana", "Otto"], EVERY, 2), L("Ravi has a meeting friday 1st period", "Maths", ["Ravi"], EVERY, 4, days=["Fri"], periods=["1"])],
         "choices": [{"classes": ["A"], "number": 0, "options": [{"subject": "French", "teacher": "Ana", "room": ""}, {"subject": "German", "teacher": "Otto", "room": ""}]}]}
    taught, electives = digest.lessons(u, ["A"], {}, [], text)
    assert taught == [] and electives[0]["times_per_week"] == 2


def test_the_school_with_class_teachers_and_a_short_saturday(monkeypatch):
    """A real message that once failed, with the answers the model really gave."""
    import json
    from collections import Counter
    from pathlib import Path

    from core import School, check
    from solver import generate
    kept = json.loads((Path(__file__).parent / "data" / "school.json").read_text(encoding="utf-8"))
    answers = iter(kept["answers"])
    monkeypatch.setattr(chat, "_call", lambda *a, **k: next(answers))
    d = chat.chat(kept["text"], {}, None)["data"]
    maths = {n["groups"][0]: n for n in d["lessons"] if n["subject"] == "Maths"}
    assert {c: n["teachers"] for c, n in maths.items()} == {"9A": ["Kala"], "9B": ["Kala"], "10A": ["Ramesh"]}
    assert all(n["max_per_day"] == 2 and n["periods"] == [1, 2, 3, 4] for n in maths.values())
    assert [c["class_teacher"] for c in d["classes"]] == ["Mary", "Selvam", "Ramesh"]
    g = generate(d, 20)
    s = School(d)
    assert g["status"] == "ok" and check(s, g["entries"]) == []
    size = Counter()
    for e in g["entries"]:
        size[s.lessons[e["lesson"]]["groups"][0][0]] += s.lessons[e["lesson"]]["length"]
    assert size == {"9A": 38, "9B": 38, "10A": 38} and max(e["period"] for e in g["entries"] if e["day"] == "Sat") <= 3
