"""Makes up school and college descriptions whose right answer is known, lets the model read them, and scores it.

python practice.py 20            read 20 and print what went wrong
python practice.py --again       score every description read before with the present code, without the model
python practice.py --night 8     read for 8 hours, slowly and safely, and write practice/report.txt
The descriptions and right answers are kept in practice/results.jsonl: they are also what real training would need.
"""
import argparse
import ctypes
import hashlib
import json
import os
import random
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import chat
from core import WEEK, clock

OUT = Path(__file__).parent / "practice"
FULL = dict(zip(WEEK, ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")))
PEOPLE = "Anitha Suresh Divya Prakash Lakshmi Farook Ravi Sita John Meena Omar Kavya Arun Nisha Rahul Fatima David Grace Chen Amina Pedro Maria Kofi Ines Yusuf Priya Karthik Selvi Bala Hari Deepa Vikram Asha Joseph Rekha Mohan Sanjay Uma Victor Zara".split()
SCHOOL = "Maths English Science Physics Chemistry Biology History Geography Hindi Tamil French Economics Civics Computer Accounts Commerce".split()
COLLEGE = ["DBMS", "Operating Systems", "Computer Networks", "Web Technology", "Software Engineering", "Data Structures", "Probability and Statistics", "Discrete Maths", "Machine Learning", "Cloud Computing",
           "Digital Electronics", "Signals and Systems", "Thermodynamics", "Fluid Mechanics", "Compiler Design", "Java Programming", "Python", "Microprocessors", "Environmental Science", "Management"]
LABS = {"DBMS", "Operating Systems", "Computer Networks", "Web Technology", "Data Structures", "Machine Learning", "Digital Electronics", "Fluid Mechanics", "Java Programming", "Python", "Microprocessors", "Physics", "Chemistry", "Biology", "Computer"}


def make(seed):
    """(text, right answer). From 10000 on, the text also has the rules schools add at the end."""
    text, want = _plain(seed)
    return _with_rules(seed, text, want) if seed >= 10000 else (text, want)


def _with_rules(seed, text, want):
    r = random.Random(-seed)
    pick, some, more = r.choice, lambda p: r.random() < p, []
    single = [w for w in want["lessons"] if w["length"] == 1 and not w["together"] and w["per_week"] > 1 and w["teacher"]]
    names = list(dict.fromkeys(w["subject"] for w in single))
    if not want["away"] and len(want["days"]) == 5 and some(.4):
        n = pick((3, 4))
        want["days"], want["short"] = WEEK[:6], n
        more.append(pick((f"Saturday only {n} periods.", f"On Saturday only {n} periods.")))
    main = pick(names)
    if some(.7) and not want["once"]:
        want["limits"] = {main: 2}
        more.append(pick((f"Max 2 {main} a day.", f"{main} can be maximum 2 periods a day.", f"Not more than 2 {main} periods per day.", f"{main} at most twice a day.")))
        if some(.6):
            want["once"] = True
            more.append(pick(("Other subjects only once a day.", "All other subjects once a day.", "The remaining subjects should come only once a day.")))
    if some(.5):
        want["early"] = pick([n for n in names])
        more.append(pick((f"{want['early']} only before lunch.", f"{want['early']} should be before lunch only.", f"Keep {want['early']} before lunch.")))
    if some(.5):
        want["leaders"] = {c: pick([w["teacher"] for w in single if c in w["classes"]]) for c in want["classes"]}
        pairs = [f"{t} for {c}" for c, t in want["leaders"].items()]
        more.append(pick(("Class teachers take 1st period Monday to Friday: ", "Class teachers must take the first period every day: ", "Class teachers: ")) + ", ".join(pairs) + ".")
    return text + "\n" + pick((" ", "\n")).join(more), want


def _plain(seed):
    r = random.Random(seed)
    pick, some = r.choice, lambda p: r.random() < p
    college = some(.6)
    days = WEEK[:pick((5, 5, 6))]
    if college:
        classes = pick([["A", "B"], ["A", "B", "C"], ["CSE-A", "CSE-B"], ["IT 2A", "IT 2B"], ["IT 2A", "IT 3A"], ["ECE-1", "ECE-2", "ECE-3"], ["II MECH A", "II MECH B"]])
    else:
        classes = pick([["9A", "9B"], ["9A", "9B", "10A"], ["6A", "6B", "7A", "7B"], ["11 Science", "11 Commerce"], ["5C"], ["Grade 7", "Grade 8"]])
    # ---- hours
    periods, minutes = pick((6, 7, 8)), pick((40, 45, 50, 55, 60))
    start = pick((480, 510, 525, 540, 540, 570))
    after = pick((3, 4))
    lunch = pick((30, 40, 45, 60))
    tea = pick((0, 0, 10, 15))
    rows, t = [], start
    for i in range(1, periods + 1):
        rows.append((t, t + minutes))
        t += minutes + (lunch if i == after else 0) + (tea if tea and i == 2 else 0)
    end = rows[-1][1]
    def say(m, plain=False):
        h, mm = m // 60, m % 60
        style = r.randrange(4)
        if style == 0:
            return clock(m)
        h12 = h % 12 or 12
        text = f"{h12}" if not mm and style != 1 else f"{h12}{pick('.:')}{mm:02}"
        return text + ("" if plain else pick((" am", "am")) if h < 12 else pick((" pm", "pm")))
    lunch_a = rows[after - 1][1]
    teatext = f"{tea} min tea break after 2nd period, " if tea else ""
    size = pick((f"{periods} periods of {minutes} mins", f"{periods} periods a day, {minutes} minutes each", f"{periods} hours a day of {minutes} minutes" if college else f"{periods} periods of {minutes} minutes"))
    lunchtext = pick((f"lunch {say(lunch_a, True)} to {say(lunch_a + lunch, True)}", f"{lunch} minutes lunch after period {after}", f"lunch break of {lunch} min after {after}th period" if after == 4 else f"lunch {lunch} min after 3rd period"))
    span = pick((f"{FULL[days[0]]} to {FULL[days[-1]]}", f"{days[0]} to {days[-1]}", f"{len(days)} days a week ({days[0].lower()}-{days[-1].lower()})", f"{FULL[days[0]].lower()} to {FULL[days[-1]].lower()}"))
    hours = pick((f"{span}, {size} starting {say(start)}, {teatext}{lunchtext}.", f"We work {span} from {say(start)} to {say(end)}, {periods} periods, {teatext}{lunchtext}.",
                  f"Timing: {span}, first period starts at {say(start)}. {size}. {(teatext + lunchtext).capitalize()}."))
    exact = "to " not in hours.split(".")[0] or True
    # ---- people and lessons
    names = r.sample(PEOPLE, 22)
    title = lambda n: pick((n, n, n, "Dr " + n if college else n, "Prof " + n if college else "Mrs " + n))
    staff = iter([title(n) for n in names])
    want, lines, special = [], [], []
    def add(sub, cls, teacher, per, length=1, days_=(), at=(), together=False):
        want.append({"subject": sub, "classes": sorted(cls), "teacher": teacher, "per_week": per, "length": length, "days": list(days_), "periods": list(at), "together": together})
    subjects = r.sample(COLLEGE if college else SCHOOL, r.randint(4, 7) if len(classes) < 4 else 5)
    style = r.randrange(4)
    word = "section" if college else "class"
    items = []
    share = {}
    for sub in subjects:
        n, teacher = r.randint(2, 6), next(staff)
        share[sub] = teacher
        if len(classes) == 2 and some(.15):
            other = next(staff)
            add(sub, [classes[0]], teacher, n)
            add(sub, [classes[1]], other, n)
            items.append((sub, n, f"{teacher} for {classes[0]}, {other} for {classes[1]}"))
        elif len(classes) > 1 and style == 2 and some(.3):
            few = r.sample(classes, r.randint(1, len(classes) - 1))
            add(sub, few, teacher, n)
            items.append((sub, n, teacher, sorted(few, key=classes.index)))
        else:
            add(sub, classes, teacher, n)
            items.append((sub, n, teacher))
    labs, room = [s for s in subjects if s in LABS][:2], ""
    lab_len = pick((2, 3)) if college else 2
    labtext = []
    if labs and some(.8):
        for sub in labs:
            add(sub + " lab", classes, share[sub], 1, lab_len)
        where = pick(("", " in the Computer lab" if college else " in the Science lab"))
        if len(labs) == 2 and some(.5):
            labtext.append(f"{labs[0]} lab ({share[labs[0]]}) and {labs[1]} lab ({share[labs[1]]}) {lab_len} periods each continuous{where}")
        else:
            labtext += [pick((f"{s} lab ({share[s]}) {lab_len} periods continuous{where}", f"{s} lab {lab_len} hours once a week with {share[s]}{where}", f"{s} lab, one block of {lab_len} periods, {share[s]}{where}")) for s in labs]
        if len(labtext) and some(.4):
            special.append(pick(("there is only one lab for all of them.", "only one computer lab is there.")) if college else "There is one science lab.")
    small = [(s, 1) for s in r.sample(["Library", "Sports", "Counselling", "Moral Science", "Yoga", "Club"], r.randint(0, 2))]
    for s, n in small:
        add(s, classes, "", n)
    group = f"each {word}" if len(classes) > 1 else classes[0]
    if style == 0:
        body = f"{group} per week:\n" + ", ".join([f"{s} {n} ({t})" for s, n, t in items] + labtext + [f"{s.lower()} {n}" for s, n in small]) + "."
    elif style == 1:
        body = f"Subjects for {group}, periods per week:\n" + "\n".join([f"{s} - {n} - {t}" for s, n, t in items] + labtext + [f"{s} - {n}" for s, n in small])
    elif style == 2:
        body = ""
        for it in items:
            s, n, t = it[:3]
            whom = " and ".join(it[3]) if len(it) > 3 else pick((f"all {word}{'es' if word == 'class' else 's'}", f"every {word}")) if len(classes) > 1 else classes[0]
            body += (f"{s} is {n} periods a week for {group}, {t}. " if " for " in t else pick((f"{t} teaches {s} to {whom}, {n} times a week. ", f"{t} takes {s} for {whom}, {n} periods a week. ", f"{t} handles {s} ({whom}) {n} hrs a week. ")))
        body += " ".join(x + f" for {group}." for x in labtext) + " " + " ".join(f"{s} once a week for {group}." for s, _ in small)
    else:
        body = "\n".join(f"{c}: " + ", ".join([f"{s} {n} ({t.split(', ')[i].rsplit(' for ', 1)[0] if ' for ' in t else t})" for s, n, t in items] + labtext + [f"{s} {n}" for s, n in small]) for i, c in enumerate(classes))
    # ---- special lessons
    if len(classes) > 1 and some(.35):
        s, t, d = pick(["Aptitude training", "Placement training", "Seminar", "Assembly", "Life skills"]), next(staff), pick(days)
        kind = r.randrange(3)
        both = "both" if len(classes) == 2 else "all"
        if kind == 0:
            special.append(f"{s} on {FULL[d].lower()} last 2 periods for {both} {word}{'es' if word == 'class' else 's'} together, {t}.")
            add(s, classes, t, 1, 2, [d], ["last"], True)
        elif kind == 1:
            special.append(f"{s} is one combined class for {both} {word}{'es' if word == 'class' else 's'}, once a week, by {t}.")
            add(s, classes, t, 1, 1, together=True)
        else:
            special.append(f"{both.capitalize()} {word}{'es' if word == 'class' else 's'} sit together for {s} with {t}, 2 periods a week.")
            add(s, classes, t, 2, 1, together=True)
    elective = None
    if some(.25):
        a, b = pick([("French", "German"), ("AI", "Cyber Security"), ("Music", "Art"), ("Robotics", "Game Design")])
        if a not in subjects and b not in subjects:
            ta, tb, n = next(staff), next(staff), pick((2, 3))
            special.append(pick((f"Elective, {n} periods a week: students choose {a} ({ta}) or {b} ({tb}).", f"students of {group} pick {a} with {ta} or {b} with {tb}, {n} a week.")))
            elective = {"choices": {a: ta, b: tb}, "per_week": n}
    # ---- rules
    away, cap, once = {}, {}, False
    regular = list(dict.fromkeys(w["teacher"] for w in want if w["teacher"]))
    r.shuffle(regular)
    def off(n, d, a, b):
        away.setdefault(n, []).append((d, a, b))
    for n in regular[:r.randint(0, 3)]:
        k, d = r.randrange(7), pick(days)
        call = n + pick(("", "", " sir", " mam"))
        if k == 0:
            special.append(pick((f"{call} is not available on {FULL[d].lower()}.", f"{call} is on leave every {FULL[d]}.")))
            off(n, d, 0, 1440)
        elif k == 1:
            special.append(pick((f"{call} comes only in the morning.", f"{call} is there only in the mornings.")))
            [off(n, x, 720, 1440) for x in days]
        elif k == 2:
            p = pick((1, 2, 3))
            special.append(f"{call} has {pick(('HOD meeting', 'a meeting', 'office work'))} {FULL[d].lower()} {p}{ {1: 'st', 2: 'nd', 3: 'rd'}[p]} period.")
            off(n, d, *rows[p - 1])
        elif k == 3:
            special.append(f"{call} is not free on {FULL[d]} afternoon.")
            off(n, d, 720, 1440)
        elif k == 4:
            special.append(f"{call} can't come before 10 on {FULL[d]}.")
            off(n, d, 0, 600)
        elif k == 5:
            two = sorted(r.sample(days, 2), key=days.index)
            special.append(f"{call} comes only on {FULL[two[0]]} and {FULL[two[1]]}.")
            [off(n, x, 0, 1440) for x in days if x not in two]
        else:
            cap[n] = 4
            special.append(f"{call} can take at most 4 periods a day.")
    if some(.3):
        once = True
        special.append(pick(("dont put the same theory subject twice in a day.", "Same subject should not come twice on one day.", "No subject more than once a day.")))
    if ("Sports", 1) in small and some(.5):
        special.append("Sports should be the last period.")
        next(w for w in want if w["subject"] == "Sports")["periods"] = ["last"]
    r.shuffle(special)
    intro = pick(("Make the timetable for ", "I need a timetable for ", "Please create timetable: ", "")) + (pick((f"{word}{'es' if word == 'class' else 's'} ", f"our {word}{'es' if word == 'class' else 's'} ")) if len(classes) > 1 else "class " if classes[0][0].isdigit() else "") + (", ".join(classes[:-1]) + " and " + classes[-1] if len(classes) > 1 else classes[0]) + "."
    text = "\n".join([intro + pick((" ", "\n")) + hours, "", body.strip(), "", pick((" ", "\n")).join(special)]).strip()
    return text, {"days": days, "rows": rows, "classes": sorted(classes), "lessons": want, "elective": elective, "away": away, "cap": cap, "once": once}


def _name(x):
    return chat._key(x).replace("-", "")


def compare(want, d):
    """What is wrong in the data that was read, as (kind, sentence)."""
    bad = []
    if list(d["days"]) != list(want["days"]):
        bad.append(("days", f"{d['days']} instead of {want['days']}"))
    got = [(chat._time(p["start"]), chat._time(p["end"])) for p in d["timings"][0]["periods"] if not p["break"]] if d["timings"] else []
    if len(got) != len(want["rows"]) or any(abs(a - c) > 5 or abs(b - e) > 5 for (a, b), (c, e) in zip(got, want["rows"])):
        bad.append(("hours", f"{[clock(a) + '-' + clock(b) for a, b in got]} instead of {[clock(a) + '-' + clock(b) for a, b in want['rows']]}"))
    if sorted(_name(c["name"]) for c in d["classes"]) != sorted(map(_name, want["classes"])):
        bad.append(("classes", f"{[c['name'] for c in d['classes']]} instead of {want['classes']}"))
    have = {}
    for n in d["lessons"]:
        if n["together"]:
            continue
        for g in n["groups"]:
            have.setdefault((_name(n["subject"]), _name(g.split(":")[0])), []).append(n)
    seen = set()
    for c in d["classes"]:
        t = want.get("leaders", {}).get(next((x for x in want["classes"] if _name(x) == _name(c["name"])), ""))
        if _name(c.get("class_teacher") or "") != _name(t or ""):
            bad.append(("class teacher", f"{c['name']}: {c.get('class_teacher')} instead of {t}"))
    if want.get("short") and (len(d["timings"]) < 2 and not d["timings"][0].get("exceptions", {}).get("Sat") or sum(not p["break"] for p in d["timings"][0].get("exceptions", {}).get("Sat", [])) not in (0, want["short"])):
        bad.append(("short day", "Saturday"))
    for w in want["lessons"]:
        for c in w["classes"]:
            key = (_name(w["subject"]), _name(c))
            seen.add(key)
            ns = have.get(key, [])
            label = f"{w['subject']} for {c}"
            if len(ns) != 1:
                bad.append(("missing lesson" if not ns else "lesson twice", label))
                continue
            n = ns[0]
            for kind, a, b in (("how often", n["per_week"], w["per_week"]), ("how long", n["length"], w["length"]), ("teacher", sorted(map(_name, n["teachers"])), [_name(w["teacher"])] if w["teacher"] else []),
                               ("together", len(n["groups"]) > 1, w["together"]), ("fixed day", n["days"], w["days"])):
                if a != b:
                    bad.append((kind, f"{label}: {a} instead of {b}"))
            last = [-1, len(want["rows"])]
            if w["subject"] == want.get("early") and w["length"] == 1 and not w["together"]:
                if not n["periods"] or max(n["periods"]) >= len(want["rows"]) or n["periods"] != list(range(1, len(n["periods"]) + 1)):
                    bad.append(("before lunch", f"{label}: {n['periods']}"))
                continue
            if bool(n["periods"]) != bool(w["periods"]) or w["periods"] and not set(n["periods"]) & set(last):
                bad.append(("fixed period", f"{label}: {n['periods']} instead of {w['periods']}"))
            limit = want.get("limits", {}).get(w["subject"]) if w["length"] == 1 and not w["together"] else None
            if limit and n["max_per_day"] != limit:
                bad.append(("limit of one subject", label))
            if want["once"] and not limit and w["length"] == 1 and w["per_week"] > 1 and n["max_per_day"] != max(1, -(-w["per_week"] // len(want["days"]))):
                bad.append(("once a day", label))
    bad += [("extra lesson", f"{s} for {c}") for s, c in have if (s, c) not in seen]
    e, chosen = want["elective"], {n["subject"]: n for n in d["lessons"] if n["together"]}
    if e and {_name(k): _name(v) for k, v in e["choices"].items()} != {_name(k): _name(" ".join(n["teachers"])) for k, n in chosen.items()} or not e and chosen:
        bad.append(("elective", f"{list(chosen)} instead of {e and e['choices']}"))
    elif e and {n["per_week"] for n in chosen.values()} != {e["per_week"]}:
        bad.append(("elective", "how often"))
    from core import parse_unavailable
    for t in {_name(x["name"]) for x in d["teachers"]} | {_name(x) for x in want["away"]}:
        item = next((x for x in d["teachers"] if _name(x["name"]) == t), None)
        off = parse_unavailable(item["unavailable"], d["days"]) if item else {}
        real = [(day, a, b) for k, v in want["away"].items() if _name(k) == t for day, a, b in v]
        probe = lambda spans, day: [any(a < y and x < b for a, b in spans) for x, y in want["rows"]]
        if any(probe(off.get(day, []), day) != probe([(a, b) for dd, a, b in real if dd == day], day) for day in want["days"]):
            bad.append(("absence", f"{t}: {item and item['unavailable']} instead of {[(day, clock(a), clock(min(b, 1439))) for day, a, b in real]}"))
        limit = next((v for k, v in want["cap"].items() if _name(k) == t), 0)
        if item and (item.get("max_per_day") or 0) != limit:
            bad.append(("daily limit", f"{t}: {item.get('max_per_day')} instead of {limit}"))
    return bad


_ask, _kept, ONLY_KEPT = chat._call, None, False


def _remembered(messages, **extra):
    """What the model said for the same instructions and text, kept on disk: a change in the code can be scored again in seconds."""
    global _kept
    OUT.mkdir(exist_ok=True)
    file = OUT / "model.jsonl"
    if _kept is None:
        _kept = dict(json.loads(x) for x in file.open(encoding="utf-8")) if file.exists() else {}
    key = hashlib.sha1(json.dumps([messages, extra], sort_keys=True).encode()).hexdigest()
    if key not in _kept:
        if ONLY_KEPT:
            raise KeyError("not read yet")
        _kept[key] = _ask(messages, **extra)
        with file.open("a", encoding="utf-8") as f:
            f.write(json.dumps([key, _kept[key]], ensure_ascii=False) + "\n")
    return _kept[key]


def one(seed):
    chat._call = _remembered
    text, want = make(seed)
    t = time.time()
    try:
        r = chat.chat(text, {}, None)
        bad = compare(want, r["data"])
    except chat.ChatError as e:
        if "not running" in str(e) or "stopped with error" in str(e):
            raise
        bad = [("could not read", str(e))]
    return {"seed": seed, "text": text, "want": want, "bad": bad, "seconds": round(time.time() - t, 1)}


# ---- the night run: never at the cost of the computer ------------------------------------------
class _Memory(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in ("ram", "ram_free", "page", "page_free", "virt", "virt_free", "ext")]


def health():
    m = _Memory(ctypes.sizeof(_Memory))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    try:
        heat = int(subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader"], capture_output=True, text=True, timeout=10, creationflags=0x08000000).stdout.split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        heat = 0
    class Power(ctypes.Structure):
        _fields_ = [("ac", ctypes.c_byte), ("flag", ctypes.c_byte), ("percent", ctypes.c_byte), ("r", ctypes.c_byte), ("a", ctypes.c_ulong), ("b", ctypes.c_ulong)]
    p = Power()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(p))
    return {"ram_free_gb": round(m.ram_free / 2**30, 1), "commit_free_gb": round(m.page_free / 2**30, 1), "gpu_c": heat, "plugged_in": p.ac != 0}


def report(rows, note=""):
    ok = sum(not x["bad"] for x in rows)
    kinds = Counter(k for x in rows for k in {b[0] for b in x["bad"]})
    parts = sum(2 + len(x["want"]["lessons"]) for x in rows)
    lines = [f"Read {len(rows)} descriptions. Completely right: {ok} ({100 * ok // max(1, len(rows))}%). Single mistakes: {sum(len(x['bad']) for x in rows)}, in about {parts} facts about hours, classes and lessons.",
             f"Average {sum(x['seconds'] for x in rows) / max(1, len(rows)):.0f} s each. {note}", "", "What went wrong, in how many descriptions:"]
    for k, n in kinds.most_common():
        lines.append(f"  {k}: {n}")
        lines += [f"      no. {x['seed']}: {next(b[1] for b in x['bad'] if b[0] == k)}"[:230] for x in rows if any(b[0] == k for b in x["bad"])][:4]
    return "\n".join(lines)


def night(hours, first):
    OUT.mkdir(exist_ok=True)
    stop, log = OUT / "stop.txt", OUT / "results.jsonl"
    stop.unlink(missing_ok=True)
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)  # below normal
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # no sleep while this runs, the screen may go off
    rows = [json.loads(x) for x in log.open(encoding="utf-8")] if log.exists() else []
    until, note, tired, failed, seed = time.time() + hours * 3600, "", 0, 0, max([first, *(x["seed"] + 1 for x in rows)])
    (OUT / "started.json").write_text(json.dumps({"pid": os.getpid(), "started": time.strftime("%Y-%m-%d %H:%M"), **health()}))
    while time.time() < until and not stop.exists():
        h = health()
        if not h["plugged_in"]:
            note = "Stopped early: the charger was unplugged."
            break
        if h["commit_free_gb"] < 1.2 or h["ram_free_gb"] < 1.1 or h["gpu_c"] >= 84:
            tired += 1
            (OUT / "health.txt").open("a").write(f"{time.strftime('%H:%M')} paused: {h}\n")
            subprocess.run(["ollama", "stop", chat.MODEL], capture_output=True, timeout=60, creationflags=0x08000000)  # gives the memory back
            if tired > 20:
                note = f"Stopped early to protect the computer: {h}."
                break
            time.sleep(90)
            continue
        tired = 0
        try:
            x = one(seed)
            failed = 0
        except Exception as e:  # a night run must not end on one bad case, but must not hammer a broken model either
            failed += 1
            (OUT / "health.txt").open("a", encoding="utf-8").write(f"{time.strftime('%H:%M')} no. {seed}: {type(e).__name__}: {e}\n")
            seed += 1
            if failed > 5:
                note = f"Stopped early: the model failed 6 times in a row ({e})."
                break
            time.sleep(60)
            continue
        rows.append(x)
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
        if len(rows) % 5 == 0:
            (OUT / "report.txt").write_text(report(rows, f"Still running, {time.strftime('%H:%M')}. {h}"), encoding="utf-8")
        seed += 1
        time.sleep(4)  # let the graphics card cool
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
    (OUT / "report.txt").write_text(report(rows, note or "Finished normally."), encoding="utf-8")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("count", nargs="?", type=int, default=10)
    a.add_argument("--first", type=int, default=1)
    a.add_argument("--night", type=float, default=0)
    a.add_argument("--again", action="store_true")
    a = a.parse_args()
    if a.again:
        ONLY_KEPT, rows = True, []
        for i in range(a.first, a.first + 5000):
            try:
                rows.append(one(i))
            except KeyError:
                continue
        print(report(rows))
    elif a.night:
        night(a.night, a.first)
    else:
        rows = []
        for i in range(a.first, a.first + a.count):
            rows.append(one(i))
            print(i, rows[-1]["seconds"], "s", str(rows[-1]["bad"] or "right")[:600], flush=True)
        print("\n" + report(rows))
