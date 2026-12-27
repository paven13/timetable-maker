"""Speed test at the size target: python bench.py [seconds]"""
import random
import sys
import time


def big_school(sections=60, teachers=150, seed=1, labs=5):
    rnd = random.Random(seed)
    def day(start, n, length, breaks):
        rows, t = [], start
        for i in range(n):
            rows.append({"start": f"{t//60:02}:{t%60:02}", "end": f"{(t+length)//60:02}:{(t+length)%60:02}"})
            t += length
            if i + 1 in breaks:
                rows.append({"start": f"{t//60:02}:{t%60:02}", "end": f"{(t+breaks[i+1])//60:02}:{(t+breaks[i+1])%60:02}", "break": True})
                t += breaks[i + 1]
        return rows
    timings = [{"name": "Junior", "periods": day(480, 7, 45, {3: 20})},
               {"name": "Senior", "periods": day(540, 8, 50, {2: 10, 5: 40})}]
    theory = {"Maths": 6, "English": 5, "Physics": 4, "Chemistry": 4, "Biology": 3, "History": 3, "Computing": 3}
    subjects = [{"name": s, "hard": s in ("Maths", "Physics")} for s in [*theory, "Sports"]]
    staff = [{"name": f"T{i:03}", "subject": subjects[i % 8]["name"], "load": 0} for i in range(teachers)]
    def teacher(sub, load, not_these=()):
        t = min((t for t in staff if t["subject"] == sub and t["name"] not in not_these), key=lambda t: (t["load"], rnd.random()))
        t["load"] += load
        return t["name"]
    classes, lessons = [], []
    def add(sub, groups, per, length=1, t=None, **k):
        lessons.append(dict(id=f"L{len(lessons)}", subject=sub, groups=groups, per_week=per, length=length,
                            teachers=[t or teacher(sub, per * length)], **k))
    for i in range(sections):
        senior, name = i % 2, f"S{i:02}"
        classes.append({"name": name, "timing": "Senior" if senior else "Junior", "home_room": f"R{i:02}" if i < sections * .9 else "",
                        "splits": [["B1", "B2"]] if senior else []})
        for sub, per in theory.items():
            add(sub, [name], per)
        add("Sports", [name], 2, room="Ground")
        if senior:
            for k, (a, b) in enumerate((("Physics", "Chemistry"), ("Chemistry", "Physics"))):
                add(a, [f"{name}:B1"], 1, 2, room=f"{a} lab", together=f"{name}-{k}")
                add(b, [f"{name}:B2"], 1, 2, room=f"{b} lab", together=f"{name}-{k}")
            for w, sub in (("A", "Computing"), ("B", "Biology")):
                add(sub, [name], 1, 2, room=f"{sub} lab", weeks=w)
    rooms = [{"name": f"R{i:02}", "type": "Classroom"} for i in range(int(sections * .9) + 6)]
    rooms += [{"name": f"{s} lab {i}", "type": f"{s} lab"} for s in ("Physics", "Chemistry", "Biology", "Computing") for i in range(labs)]
    rooms += [{"name": "Ground", "type": "Ground", "holds": 5}]
    for i, t in enumerate(staff):
        t["unavailable"] = rnd.choice(["Fri 13:00-17:30", "Mon 08:00-10:00", "Wed"]) if i % 5 == 0 else ""
    return {"name": "Speed test", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"], "timings": timings, "subjects": subjects,
            "teachers": staff, "rooms": rooms, "classes": classes, "lessons": lessons}


def quality(data, entries):
    """Free periods stuck between lessons, counted on the clock grid of each class or teacher."""
    from collections import defaultdict
    from core import School
    s = School(data)
    out = {}
    who = {"class": lambda n: {c for c, _ in n["groups"]}, "teacher": lambda n: n["teachers"]}
    for kind, names in who.items():
        busy = defaultdict(set)
        for e in entries:
            n = s.lessons[e["lesson"]]
            for name in names(n):
                busy[name, n["timing"], e["day"]].update(range(e["period"], e["period"] + n["length"]))
        out[kind + " gaps"] = sum(max(b) - min(b) + 1 - len(b) for b in busy.values())
    days = defaultdict(int)
    for e in entries:
        n = s.lessons[e["lesson"]]
        days[n["groups"][0], n["subject"], e["day"]] += 1
    out["same subject 3+ times in a day"] = sum(v > 2 for v in days.values())
    return out


if __name__ == "__main__":
    from solver import generate
    data = big_school()
    print(len(data["teachers"]), "teachers", len(data["classes"]), "classes", len(data["rooms"]), "rooms",
          sum(l["per_week"] for l in data["lessons"]), "lessons a week; busiest teacher",
          max(t["load"] for t in data["teachers"]), "periods")
    t = time.time()
    r = generate(data, int(sys.argv[1]) if len(sys.argv) > 1 else 60)
    print({k: v if k != "entries" else len(v) for k, v in r.items()}, "total", round(time.time() - t, 1), "s")
    if r["status"] == "ok":
        print(quality(data, r["entries"]))
