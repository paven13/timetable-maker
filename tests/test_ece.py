"""A college message that once failed badly: headed lists of labs and projects, a short Saturday and many teacher rules.
The extracted data and the finished timetable are both checked."""
import json
from collections import Counter
from pathlib import Path

import chat
from core import LAB, School, check
from excel import data_to_xlsx, xlsx_to_data
from solver import generate


def read(monkeypatch):
    kept = json.loads((Path(__file__).parent / "data" / "ece.json").read_text(encoding="utf-8"))
    answers = iter(kept["answers"])
    monkeypatch.setattr(chat, "_call", lambda *a, **k: next(answers))
    return chat.chat(kept["text"], {}, None)


def test_what_was_extracted(monkeypatch):
    r = read(monkeypatch)
    d = r["data"]
    need = {c: sum(n["per_week"] * n["length"] for n in d["lessons"] if any(g.split(":")[0] == c for g in n["groups"])) for c in ("III-A", "III-B", "IV-A", "IV-B")}
    assert need == {"III-A": 33, "III-B": 33, "IV-A": 34, "IV-B": 34}
    labs = {(n["groups"][0], n["subject"]): (n["teachers"], n["per_week"], n["length"], n["room"]) for n in d["lessons"] if LAB.search(n["subject"])}
    assert len(labs) == 8 and all(v[1:3] == (1, 3) for v in labs.values())
    assert labs["III-B", "Signal Processing Lab"] == (["Kumar"], 1, 3, "Lab Circuit") and labs["IV-A", "VLSI Lab"][3] == "Lab Design"
    projects = {n["groups"][0]: (n["teachers"], n["per_week"], n["length"]) for n in d["lessons"] if n["subject"] in ("Mini Project", "Project Work")}
    assert projects == {"III-A": (["Lavanya"], 1, 2), "III-B": (["Mohan"], 1, 2), "IV-A": (["Irfan"], 1, 2), "IV-B": (["Harini"], 1, 2)}
    assert not {"Lab", "Labs", "Projects", "Electronics"} & {n["subject"] for n in d["lessons"]}
    assert all(t["max_per_day"] == 5 for t in d["teachers"]) and d["max_in_a_row"] == 3 and d["one_lab_a_day"]
    assert sum(not p["break"] for p in d["timings"][0]["exceptions"]["Sat"]) == 4
    assert not [p for p in r["problems"] if "may not have applied" in p], r["problems"]
    back = xlsx_to_data(data_to_xlsx(d))
    assert back["max_in_a_row"] == 3 and back["block_starts"] == d["block_starts"]


def test_the_finished_timetable(monkeypatch):
    d = read(monkeypatch)["data"]
    g = generate(d, 30)
    s = School(d)
    assert g["status"] == "ok" and check(s, g["entries"]) == [], g
    busy, labs, theory = Counter(), Counter(), Counter()
    for e in g["entries"]:
        n, day, p = s.lessons[e["lesson"]], e["day"], e["period"] + 1
        spots = range(p, p + n["length"])
        for t in n["teachers"]:
            for q in spots:
                busy[t, day, q] += 1
        if LAB.search(n["subject"]):
            labs[n["groups"][0][0], day] += 1
            assert p in (1, 2, 5, 6) and day != "Sat"
        elif "Project" in n["subject"]:
            assert p in (1, 3, 5, 7) and day != "Sat"
        elif n["subject"] == "Library":
            assert p >= 5
        elif n["subject"] == "Sports":
            assert day == "Sat" and p == 3 and n["length"] == 2
        else:
            theory[n["id"], day] += 1
    assert max(busy.values()) == 1 and max(labs.values()) == 1 and max(theory.values()) == 1
    for t in {t for t, _, _ in busy}:
        for day in d["days"]:
            mine = {q for x, dd, q in busy if x == t and dd == day}
            assert len(mine) <= 5
            assert not any(set(range(a, a + 4)) <= mine for a in (1, 5)), (t, day, mine)  # lunch ends a run
    assert not {q for t, day, q in busy if t == "Anand" and day == "Wed" and q > 4}
    assert not {q for t, day, q in busy if t == "Irfan" and day == "Thu" and q > 5}
    assert not [1 for t, day, q in busy if t == "Fathima" and q == 1 or t == "Jothi" and day == "Sat"]
