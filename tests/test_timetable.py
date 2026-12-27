import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
from core import InputError, School, check
from solver import generate

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"]


def periods(*rows):
    return [{"start": a, "end": b, "break": bool(k)} for a, b, *k in rows]


def lesson(id, subject, teachers, groups, per_week=1, length=1, **k):
    return dict(id=id, subject=subject, teachers=teachers, groups=groups, per_week=per_week, length=length, **k)


def school():
    """Two clocks, shared teachers, lab batches, electives, week A/B and a shared hall."""
    return {
        "days": DAYS,
        "timings": [
            {"name": "Early", "periods": periods(("08:00", "08:45"), ("08:45", "09:30"), ("09:30", "09:50", 1), ("09:50", "10:35"), ("10:35", "11:20"))},
            {"name": "Late", "periods": periods(("09:00", "10:00"), ("10:00", "11:00"), ("11:00", "11:30", 1), ("11:30", "12:30"), ("12:30", "13:30")),
             "exceptions": {"Fri": periods(("09:00", "10:00"), ("10:00", "11:00"))}},
        ],
        "subjects": [{"name": n, "hard": n == "Maths"} for n in ("Maths", "Physics", "Chemistry", "French", "German", "Sports")],
        "teachers": [{"name": "Asha", "unavailable": "Fri 08:00-10:30"}, {"name": "Ben"}, {"name": "Chen"}, {"name": "Dina", "unavailable": "Mon"}],
        "rooms": [{"name": "R1"}, {"name": "R2"}, {"name": "R3"}, {"name": "PL", "type": "Lab"}, {"name": "CL", "type": "Lab"}, {"name": "Hall", "type": "Hall", "holds": 2}],
        "classes": [
            {"name": "6A", "timing": "Early", "home_room": "R1", "splits": []},
            {"name": "11A", "timing": "Late", "home_room": "R2", "splits": [["B1", "B2"], ["Fr", "Ge"]]},
        ],
        "lessons": [
            lesson("a", "Maths", ["Asha"], ["6A"], 5),
            lesson("b", "Maths", ["Asha"], ["11A"], 5),
            lesson("c", "Physics", ["Ben"], ["11A:B1"], 1, 2, room="Lab", together="lab"),
            lesson("d", "Chemistry", ["Chen"], ["11A:B2"], 1, 2, room="Lab", together="lab"),
            lesson("e", "French", ["Ben"], ["11A:Fr"], 2, together="lang"),
            lesson("f", "German", ["Dina"], ["11A:Ge"], 2, together="lang"),
            lesson("g", "Sports", ["Chen"], ["6A"], 2, room="Hall"),
            lesson("h", "Physics", ["Ben"], ["6A"], 1, 2, weeks="A", room="PL"),
            lesson("i", "Chemistry", ["Ben"], ["6A"], 1, 2, weeks="B", room="CL"),
        ],
    }


def problems(data):
    with pytest.raises(InputError) as e:
        School(data)
    return "\n".join(e.value.problems)


@pytest.fixture(scope="module")
def solved():
    r = generate(school(), 8)
    assert r["status"] == "ok"
    return r["entries"]


def test_mixed_school_is_clash_free(solved):
    assert len(solved) == 20
    assert check(School(school()), solved) == []


def test_checker_catches_each_broken_rule(solved):
    s = School(school())
    def messages(**change):
        lid = change.pop("lesson")
        es = copy.deepcopy(solved)
        next(e for e in es if e["lesson"] == lid).update(change)
        return " ".join(i["message"] for i in check(s, es))
    b = next(e for e in solved if e["lesson"] == "b")
    c = next(e for e in solved if e["lesson"] == "c")
    assert "Asha is not available" in messages(lesson="a", day="Fri", period=0)
    assert "across a break" in messages(lesson="c", period=1, day="Mon")
    assert "two lessons at once" in messages(lesson="b", day=c["day"], period=c["period"])
    assert "not a room it can use" in messages(lesson="c", room="R1")
    assert "same time" in messages(lesson="e", day=b["day"], period=b["period"])
    assert "does not fit" in messages(lesson="b", day="Fri", period=3)
    assert "instead of" in " ".join(i["message"] for i in check(s, solved[1:]))


def test_clock_overlap_between_different_timings():
    s = School(school())
    # 6A 09:50-10:35 against 11A 10:00-11:00: different period numbers, same teacher, same moment.
    es = [{"lesson": "a", "day": "Mon", "period": 2, "room": "R1"}, {"lesson": "b", "day": "Mon", "period": 1, "room": "R2"}]
    assert any("Asha has two lessons at once" in i["message"] for i in check(s, es))


def test_week_a_and_b_share_a_place_and_hall_holds_two():
    s = School(school())
    ab = [{"lesson": "h", "day": "Mon", "period": 0, "room": "PL"}, {"lesson": "i", "day": "Mon", "period": 0, "room": "CL"}]
    assert not any("at once" in i["message"] for i in check(s, ab))


def test_class_starts_on_time():
    d = school()
    d["lessons"] = [lesson("a", "Physics", ["Ben"], ["6A"], 10)]
    r = generate(d, 5)
    by_day = {day: sorted(e["period"] for e in r["entries"] if e["day"] == day) for day in DAYS}
    assert all(ps == list(range(len(ps))) for ps in by_day.values())


def test_spoken_limits():
    d = school()
    d["teachers"][1]["max_per_day"] = 2
    d["lessons"] = [lesson("a", "Physics", ["Ben"], ["6A"], 5, periods=[-1]), lesson("b", "Maths", ["Asha"], ["6A"], 4, max_per_day=1),
                    lesson("c", "French", ["Ben"], ["6A"], 5), lesson("d", "Sports", [], ["6A"], 1, 2, days=["Fri"])]
    r = generate(d, 5)
    assert r["status"] == "ok" and check(School(d), r["entries"]) == []
    at = lambda lid: [(e["day"], e["period"]) for e in r["entries"] if e["lesson"] == lid]
    assert {p for _, p in at("a")} == {3} and len({x for x, _ in at("b")}) == 4 and at("d")[0][0] == "Fri"
    moved = [dict(e, period=0) if e["lesson"] == "a" else e for e in r["entries"]]
    assert any("outside its allowed" in i["message"] for i in check(School(d), moved))
    d["lessons"][0]["per_week"] = 6
    assert "only 5 are possible" in problems(d)


def test_pins_are_kept(solved):
    d = school()
    d["pins"] = [{"lesson": "g", "day": "Thu", "period": 3, "room": "Hall"}]
    r = generate(d, 5)
    assert any(e["lesson"] == "g" and e["day"] == "Thu" and e["period"] == 3 for e in r["entries"])


def test_input_problems_are_named():
    d = school(); d["lessons"][0]["teachers"] = ["Nobody"]
    assert 'teacher "Nobody" is not in the teacher list' in problems(d)
    d = school(); d["teachers"][0]["unavailable"] = "Someday"
    assert "Asha" in problems(d)
    d = school(); d["lessons"][0]["per_week"] = 40
    assert "needs 40 places" in problems(d)
    d = school(); d["lessons"][0]["groups"] = ["6A", "11A"]
    assert "different timings" in problems(d)
    d = school(); d["timings"][0]["periods"][1]["start"] = "08:30"
    assert "overlaps the row before" in problems(d)


def test_room_shortage_is_explained_in_numbers():
    d = school()
    # Three periods a day: 15 in the week, but only one double lesson fits per day.
    d["timings"][0]["periods"] = periods(("08:00", "09:00"), ("09:00", "10:00"), ("10:00", "11:00"))
    d["lessons"] = [lesson(f"x{i}", "Physics", [], ["6A"], 1, 2, room="PL") for i in range(6)]
    assert "Room PL: 6 lessons of 2 periods in a row needed each week, but only 5 fit" in problems(d)


def test_subtle_clash_names_the_rules():
    d = school()
    # Each teacher alone fits, but both can only come Monday first period, for the same class.
    away = "Mon 08:45-15:00; Tue; Wed; Thu; Fri"
    d["teachers"] = [{"name": "Asha", "unavailable": away}, {"name": "Ben", "unavailable": away}]
    d["lessons"] = [lesson("a", "Maths", ["Asha"], ["6A"]), lesson("b", "Physics", ["Ben"], ["6A"])]
    r = generate(d, 10)
    assert r["status"] == "impossible"
    text = " ".join(r["rules"])
    assert "Asha is not available" in text and "Ben is not available" in text and "6A" in text


def test_exact_rooms_when_counting_rooms_is_not_enough():
    d = school()
    d["days"] = ["Mon"]
    d["timings"] = [{"name": "Early", "periods": periods(("08:00", "09:00"), ("09:00", "10:00"), ("10:00", "11:00"))}]
    d["rooms"] = [{"name": "L1", "type": "Lab"}, {"name": "L2", "type": "Lab"}]
    d["classes"] = [{"name": n, "timing": "Early"} for n in ("6A", "6B", "6C")]
    d["lessons"] = [lesson("a", "Physics", [], ["6A"], room="L1"), lesson("b", "Physics", [], ["6B"], room="L2"),
                    lesson("c", "Physics", [], ["6C"], 1, 2, room="Lab")]
    d["pins"] = [{"lesson": "a", "day": "Mon", "period": 1}, {"lesson": "b", "day": "Mon", "period": 2}]
    r = generate(d, 5)
    assert r["status"] == "ok" and check(School(d), r["entries"]) == []
    # One lab is always free, but never the same one for both periods.
    d["pins"].append({"lesson": "c", "day": "Mon", "period": 1})
    r = generate(d, 5)
    assert r["status"] == "impossible" and any("pinned" in x for x in r["rules"])


def test_excel_round_trip():
    from excel import data_to_xlsx, xlsx_to_data
    raw = school()
    raw["lessons"][0].update(days=["Mon", "Tue", "Wed"], periods=[1, 2, -1], max_per_day=2)
    d = xlsx_to_data(data_to_xlsx(raw))
    a, b = School(raw), School(d)
    assert a.grid == b.grid and a.away == b.away and a.parts == b.parts and a.prefs == b.prefs
    strip = lambda s: [{k: v for k, v in n.items() if k != "id"} for n in s.lessons.values()]
    assert strip(a) == strip(b)


def test_excel_timetable_and_formula_text(solved):
    import io
    from openpyxl import load_workbook
    from excel import timetable_to_xlsx
    d = school()
    d["name"] = "=1+1"
    wb = load_workbook(io.BytesIO(timetable_to_xlsx(d, solved)))
    assert wb.sheetnames == ["Classes", "Teachers", "Rooms"]
    assert wb["Classes"]["A1"].data_type == "s"
    assert any("Maths" in str(c.value) for row in wb["Classes"].iter_rows() for c in row)


def test_api():
    from fastapi.testclient import TestClient
    from app import app
    c = TestClient(app)
    assert c.get("/").status_code == 200
    r = c.post("/api/generate", json={"data": school(), "seconds": 5}).json()
    assert r["status"] == "ok"
    assert c.post("/api/check", json={"data": school(), "entries": r["entries"]}).json() == {"issues": []}
    bad = school(); bad["days"] = []
    assert c.post("/api/generate", json={"data": bad}).json()["status"] == "input"
    assert c.post("/api/read", content=b"PK not a workbook").status_code == 400


def test_times_are_shown_on_a_12_hour_clock():
    from core import twelve
    assert twelve("08:30-12:00, 12:40 to 14:45 and 00:05") == "8:30 AM to 12:00 PM, 12:40 PM to 2:45 PM and 12:05 AM"
    assert twelve("at 9:15 AM, 02:10 PM") == "at 9:15 AM, 02:10 PM"
