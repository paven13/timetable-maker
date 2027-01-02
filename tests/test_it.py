"""A college message with every period and break listed, and three period sessions that run over the tea breaks."""
import json
from collections import Counter
from pathlib import Path

import chat
from core import School, check
from excel import data_to_xlsx, xlsx_to_data
from solver import generate


def test_listed_timings_and_long_sessions(monkeypatch):
    kept = json.loads((Path(__file__).parent / "data" / "it.json").read_text(encoding="utf-8"))
    answers = iter(kept["answers"])
    monkeypatch.setattr(chat, "_call", lambda *a, **k: next(answers))
    r = chat.chat(kept["text"], {}, None)
    d = r["data"]
    day = d["timings"][0]["periods"]
    assert [p["start"] for p in day if not p["break"]] == ["08:45", "09:35", "10:45", "11:35", "13:25", "14:15", "15:25"]
    assert [p["start"] for p in day if p["break"]] == ["10:25", "12:25", "15:05"]
    assert len(d["teachers"]) == 31 and len(d["lessons"]) == 81 and d["one_lab_a_day"] == "session" and d["max_in_a_row"] == 3
    assert not [p for p in r["problems"] if "may not have applied" in p], r["problems"]
    back = xlsx_to_data(data_to_xlsx(d))
    assert back["one_lab_a_day"] == "session" and back["sessions_cross_short_breaks"]

    g = generate(d, 60)
    s = School(d)
    assert g["status"] == "ok" and check(s, g["entries"]) == [], g
    busy, rooms, long, load = Counter(), Counter(), Counter(), Counter()
    for e in g["entries"]:
        n, on, p = s.lessons[e["lesson"]], e["day"], e["period"] + 1
        cls = n["groups"][0][0]
        load[cls] += n["length"]
        if n["length"] == 3:
            long[cls, on] += 1
            assert p in (1, 2, 5), (n["subject"], on, p)
            for q in range(p, p + 3):
                rooms[e["room"], on, q] += 1
        if n["subject"] == "Library":
            assert p >= 5
        for t in n["teachers"]:
            for q in range(p, p + n["length"]):
                busy[t, on, q] += 1
    assert set(load.values()) == {31} and len(load) == 9
    assert max(busy.values()) == 1 and max(rooms.values()) == 1 and max(long.values()) == 1
    for t, on in {(t, on) for t, on, _ in busy}:
        mine = {q for x, dd, q in busy if x == t and dd == on}
        assert len(mine) <= 5 and not {1, 2, 3, 4} <= mine, (t, on, mine)
    assert not (busy["Aravind", "Mon", 1] or busy["Akila", "Fri", 7] or busy["Balaji", "Wed", 1])
