"""Rules read from the words themselves, in the way people really write them."""
import pytest

from core import School, check
from solver import generate
from wishes import apply_wishes, days_in, short_days, unwrap

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]


def data():
    rows, t = [], 540
    clock = lambda m: f"{m // 60:02}:{m % 60:02}"
    for i in range(1, 9):
        rows.append({"start": clock(t), "end": clock(t + 40), "break": False})
        t += 40
        if i in (2, 4):
            rows.append({"start": clock(t), "end": clock(t + (15 if i == 2 else 40)), "break": True})
            t += 15 if i == 2 else 40
    classes, plan = ["9A", "9B", "10A"], {"English": ("Mary", 6), "Tamil": ("Selvam", 6), "Maths": ("Ramesh", 7), "PT": ("Murugan", 2), "Computer": ("Deepa", 2)}
    lessons = [{"id": f"{s}{c}", "subject": s, "teachers": [t], "groups": [c], "per_week": n, "length": 1, "room": "", "weeks": "Every", "together": "", "days": [], "periods": [], "max_per_day": 0} for s, (t, n) in plan.items() for c in classes]
    lessons += [{**lessons[0], "id": f"lab{c}", "subject": "Computer lab", "teachers": ["Deepa"], "groups": [c], "per_week": 1, "length": 2} for c in classes]
    return {"name": "", "days": list(WEEKDAYS), "timings": [{"name": "Main", "periods": rows, "exceptions": {}}], "subjects": [{"name": s} for s in [*plan, "Computer lab"]], "teachers": [{"name": t, "unavailable": ""} for t in ("Mary", "Selvam", "Ramesh", "Kala", "Murugan", "Deepa")],
            "rooms": [], "classes": [{"name": c, "timing": "Main", "splits": []} for c in classes], "lessons": lessons, "pins": []}


def after(text):
    d = data()
    notes = apply_wishes(text, d)
    return d, {(n["subject"], n["groups"][0]): n for n in d["lessons"]}, notes


@pytest.mark.parametrize("text, maths, english", [
    ("Maths only before lunch, max 2 maths a day. other subjects only once a day.", 2, 1), ("Maths can be maximum 2 periods a day.", 2, 0), ("Not more than 2 Maths periods per day.", 2, 0),
    ("At most two periods of Maths in a day, all other subjects once a day", 2, 1), ("Never put English twice on the same day", 0, 1), ("don't repeat the same subject twice a day", 2, 1),
    ("Ramesh can take at most 4 periods a day.", 0, 0), ("Each class has max 8 periods a day", 0, 0), ("Maths twice a day maximum", 2, 0), ("No subject more than once a day", 2, 1)])
def test_daily_limits(text, maths, english):
    _, n, _ = after(text)
    assert (n["Maths", "9A"]["max_per_day"], n["English", "9A"]["max_per_day"]) == (maths, english) and (n["Computer lab", "9A"]["max_per_day"] == 0 or "same" in text or "No" in text)


@pytest.mark.parametrize("text", ["Maths - Kala for 9A and 9B, Ramesh for 10A.", "Kala teaches Maths only for 9A and 9B. Ramesh teaches Maths only for 10A.", "Maths is taken by Kala sir for 9A, 9B and Ramesh sir for 10A", "For Maths, Kala takes 9A and 9B, and Ramesh takes 10A", "Kala for 9A and 9B, Ramesh for 10A in Maths"])
def test_one_subject_two_teachers(text):
    _, n, _ = after(text)
    assert [n["Maths", c]["teachers"] for c in ("9A", "9B", "10A")] == [["Kala"], ["Kala"], ["Ramesh"]] and n["English", "9A"]["teachers"] == ["Mary"]


@pytest.mark.parametrize("text, subject, periods, days", [
    ("Maths only before lunch", "Maths", [1, 2, 3, 4], []), ("PT only in the last 2 periods, Monday to Friday, one class at a time.", "PT", [-2, -1], WEEKDAYS[:5]), ("PT can be in period 7 or period 8.", "PT", [7, 8], []),
    ("English must be in the first three periods", "English", [1, 2, 3], []), ("PT should be after lunch", "PT", [-4, -3, -2, -1], []), ("Selvam sir leaves after lunch on Friday", "Tamil", [], []), ("PT on Friday last 2 periods", "PT", [], []),
    ("Maths should not be after lunch", "Maths", [1, 2, 3, 4], []), ("No PT before lunch", "PT", [-4, -3, -2, -1], []), ("Maths in the morning and PT in the afternoon", "PT", [-4, -3, -2, -1], []), ("Maths in the morning and PT in the afternoon", "Maths", [1, 2, 3, 4], []),
    ("PT should not be in the last 2 periods", "PT", [1, 2, 3, 4, 5, 6], []), ("Mary is absent after lunch on Monday", "English", [], [])])
def test_allowed_periods(text, subject, periods, days):
    _, n, _ = after(text)
    assert (n[subject, "9A"]["periods"], n[subject, "9A"]["days"]) == (periods, days)


def test_class_teachers_start_the_day_and_the_checker_agrees():
    d, n, (_, said, _, problems, _) = after("class teachers take 1st period Monday to Friday: Mary for 9A, Selvam for 9B,\nRamesh for 10A.\nMaths max 2 a day. other subjects once a day.")
    assert not problems and len(said) == 3 and [c["class_teacher"] for c in d["classes"]] == ["Mary", "Selvam", "Ramesh"] and d["classes"][0]["class_teacher_days"] == WEEKDAYS[:5]
    g = generate(d, 15)
    s = School(d)
    assert g["status"] == "ok" and check(s, g["entries"]) == []
    first = {(e["day"], s.lessons[e["lesson"]]["groups"][0][0]): s.lessons[e["lesson"]]["teachers"] for e in g["entries"] if e["period"] == 0}
    assert all(first[day, c] == [t] for day in WEEKDAYS[:5] for c, t in (("9A", "Mary"), ("9B", "Selvam"), ("10A", "Ramesh")))
    moved = [e for e in g["entries"] if not (e["day"] == "Mon" and e["period"] == 0)]
    assert any("class teacher" in x["message"] for x in check(s, moved))
    _, _, (_, _, _, problems, _) = after("Murugan is class teacher of 9A. Class teachers take the first period")
    assert problems and "only 2 times" in problems[0]


def test_short_days_and_copied_lines():
    assert short_days("Monday to Friday 8 periods, Saturday only\n4 periods.") == ({"Sat": 4}, 8)
    assert short_days("8 periods from Monday to Thursday and 6 periods on Friday") == ({"Fri": 6}, 8)
    assert short_days("Mon to Fri, 7 periods of 45 mins. Aptitude on friday last 2 periods")[0] == {}
    assert days_in("Tuesday and Thursday") == ["Tue", "Thu"] and days_in("mon-fri") == WEEKDAYS[:5]
    assert unwrap("Maths 4 (Ravi)\nEnglish 5 (Sita)") == "Maths 4 (Ravi)\nEnglish 5 (Sita)" and unwrap("9A: Maths 4,\n9B: Maths 5").count("\n") == 1


def test_a_lab_named_again_stays_a_lab():
    import chat
    empty = {k: [] for k in ("days", "timings", "classes", "teachers", "lessons", "electives", "replace", "remove", "show", "not_supported")}
    d = {**chat.blank(), "rooms": [{"name": "Computer lab", "type": "Computer lab", "holds": 1, "unavailable": ""}]}
    d = chat.apply(d, {**empty, "rooms": [{"name": "Computer lab", "type": "Classroom"}, {"name": "Physics Lab", "type": "Classroom"}, {"name": "Room 5", "type": "Classroom"}]})[0]
    assert [r["type"] for r in d["rooms"]] == ["Computer lab", "Physics Lab", "Classroom"]


@pytest.mark.parametrize("text", ["9A class teacher - Mary, 9B class teacher - Selvam", "Mary is the class teacher of 9A. Class teacher of 9B is Selvam", "Class teachers: Mary for 9A, Selvam for 9B"])
def test_class_teacher_wordings(text):
    assert [c.get("class_teacher") for c in after(text)[0]["classes"]] == ["Mary", "Selvam", None] and not after("Who is the class teacher of 9A?")[0]["classes"][0].get("class_teacher")


def test_a_rule_that_was_used_is_not_called_impossible():
    assert after("Commerce exam is in May. PT should be after lunch only")[2][4] == ["PT should be after lunch only"]
