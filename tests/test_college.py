"""A real college message that once failed, with the answers the model really gave. Every rule in it is checked on the finished timetable."""
import json
from collections import Counter
from pathlib import Path

import chat
from core import LAB, School, check
from excel import data_to_xlsx, xlsx_to_data
from solver import generate
from wishes import digits


def test_number_words_become_digits_but_names_stay():
    assert digits("fifty minutes, Lab One, periods five, six or seven") == "50 minutes, Lab One, periods 5, 6 or 7"
    assert digits("periods one to three at nine in the morning") == "periods 1 to 3 at 9 in the morning"


def test_the_college(monkeypatch):
    kept = json.loads((Path(__file__).parent / "data" / "college.json").read_text(encoding="utf-8"))
    answers = iter(kept["answers"])
    monkeypatch.setattr(chat, "_call", lambda *a, **k: next(answers))
    d = chat.chat(kept["text"], {}, None)["data"]
    teaching = [p for p in d["timings"][0]["periods"] if not p["break"]]
    assert len(teaching) == 7 and teaching[0] == {"start": "09:00", "end": "09:50", "break": False} and teaching[4]["start"] == "13:10"
    g = generate(d, 60)
    s = School(d)
    assert g["status"] == "ok" and check(s, g["entries"]) == []
    load, daily, labs, spots = Counter(), Counter(), Counter(), []
    for e in g["entries"]:
        n = s.lessons[e["lesson"]]
        cls, day, p = n["groups"][0][0], e["day"], e["period"] + 1
        load[cls] += n["length"]
        assert len(n["teachers"]) == (0 if n["subject"] == "Library" else 1)
        if LAB.search(n["subject"]):
            labs[cls, day] += 1
            assert n["length"] == 3 and p in (1, 2, 5)
        else:
            daily[cls, n["subject"], day] += 1
        if n["subject"] == "Library":
            assert p in (5, 6, 7)
        spots += [(t, day, q) for t in n["teachers"] for q in range(p, p + n["length"])]
    assert len(load) == 9 and set(load.values()) == {27}
    assert max(daily.values()) == 1 and max(labs.values()) == 1 and len(spots) == len(set(spots))
    assert all(q <= 4 for t, _, q in spots if t == "Kavya")
    assert not {("Vimal", "Mon", 1), ("Meena", "Wed", 1), ("Arun", "Fri", 7)} & set(spots)
    assert all(n["max_per_day"] == 1 for n in d["lessons"] if n["length"] == 1 and n["subject"] != "Library")
    assert xlsx_to_data(data_to_xlsx(d))["one_lab_a_day"]


def test_days_are_even_and_no_false_warnings(monkeypatch):
    kept = json.loads((Path(__file__).parent / "data" / "college.json").read_text(encoding="utf-8"))
    answers = iter(kept["answers"])
    monkeypatch.setattr(chat, "_call", lambda *a, **k: next(answers))
    r = chat.chat(kept["text"], {}, None)
    assert not [p for p in r["problems"] if "may not have applied" in p or "left out" in p], r["problems"]
    s = School(r["data"])
    g = generate(r["data"], 10)  # the time the screen gives
    load = Counter()
    for e in g["entries"]:
        load[s.lessons[e["lesson"]]["groups"][0][0], e["day"]] += s.lessons[e["lesson"]]["length"]
    assert len(load) == 45 and set(load.values()) <= {5, 6}, sorted(load.values())


def test_rules_that_nothing_used_are_reported():
    from wishes import unapplied
    d = {"lessons": [{"subject": "Maths", "periods": [], "days": [], "max_per_day": 0}], "teachers": [{"name": "Ravi", "unavailable": "Mon", "max_per_day": 0}]}
    lost = "Ravi must not teach two periods in a row. Maths must not follow Physics. Ravi is on leave on Monday. Only one class in any period."
    assert unapplied(lost, d, []) == ["Ravi must not teach two periods in a row", "Maths must not follow Physics"]


def test_afternoon_is_after_lunch_and_leaving_early():
    from digest import real_names, rules
    rows = [(540, 590), (590, 640), (640, 690), (690, 740), (790, 840), (840, 890), (890, 940)]
    u = {"away": [{"words": "Sita is not available in the afternoon", "teacher": "Sita", "days": ["Mon"], "when": "afternoon", "start": "", "end": "", "periods": []}], "comes_only": [], "teacher_limit": []}
    got = {t["name"]: t["unavailable"] for t in rules(u, ["Mon"], rows, "Sita is not available in the afternoon.\nRavi leaves after the sixth period on Monday.")}
    assert got["Sita"][0]["start"] == "13:10"  # not 12:00, which would take the 4th period away
    assert got["Ravi"] == [{"day": "Mon", "start": "14:50", "end": "15:40"}]
    lesson = lambda s, t: {"subject": s, "teachers": t}
    kept, out = real_names([lesson("Maths", ["Ravi", "Kumar"]), lesson("Information Technology", []), lesson("Astrology", [])], "IT: the Information Technology department. Maths by Ravi.")
    assert [n["subject"] for n in kept] == ["Maths"] and kept[0]["teachers"] == ["Ravi"] and out == ["Kumar", "Information Technology", "Astrology"]
