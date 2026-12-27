"""Asks the real language model about 100 timetable questions and checks the answers.

The right answers are worked out here from the raw timetable, not with facts.py, so a wrong lookup is caught too.
Run: python exam.py [group ...] [-v]
"""
import re
import sys
import time

import chat
from core import WEEK
from solver import generate

NOW = "2026-12-28T10:20"  # a Monday
DAY = dict(zip(WEEK, ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")))
L = lambda sub, t, cls, n, size=1, room="", **k: {"subject": sub, "classes": cls, "teachers": [t], "times_per_week": n, "periods_each": size, "room": room, **k}
ALL = ["9A", "9B", "10A"]
DATA, _ = chat.apply({}, {
    "school_name": "Hill View", "days": WEEK[:5],
    "timings": [{"name": "Main", "start": "08:30", "end": "15:30", "periods": 7, "breaks": [{"after_period": 0, "start": "12:00", "minutes": 40}]}],
    "classes": [{"name": c} for c in ALL], "rooms": [{"name": "Physics lab", "type": "Physics lab"}, {"name": "Computer lab", "type": "Computer lab"}],
    "teachers": [{"name": "Ravi Kumar", "unavailable": [{"day": "Fri", "start": "12:00", "end": "23:59"}]}, {"name": "Sita"}, {"name": "John"}, {"name": "Dr Meena"}, {"name": "Omar", "max_periods_per_day": 4}],
    "lessons": [L("Maths", "Ravi Kumar", ALL, 6), L("English", "Sita", ALL, 5), L("Physics", "John", ALL, 4), L("Physics lab", "John", ALL, 1, 2, "Physics lab"),
                L("History", "Dr Meena", ALL, 3), L("Computer", "Dr Meena", ["10A"], 2, 1, "Computer lab"), L("Sports", "Omar", ALL, 1, only_periods=[7])]})


def questions(entries):
    lesson = {n["id"]: n for n in DATA["lessons"]}
    rows = [p for p in DATA["timings"][0]["periods"] if not p["break"]]
    at = [(e["day"], p, lesson[e["lesson"]], e.get("room")) for e in entries for p in range(e["period"], e["period"] + lesson[e["lesson"]]["length"])]
    cls = lambda c, d: [(p, n) for day, p, n, _ in sorted(at, key=lambda x: x[1]) if day == d and c in n["groups"]]
    tea = lambda t, d: [(p, n) for day, p, n, _ in sorted(at, key=lambda x: x[1]) if day == d and t in n["teachers"]]
    names = [t["name"] for t in DATA["teachers"]]
    short = {"Ravi Kumar": "Ravi", "Dr Meena": "Meena"}
    s = lambda t: short.get(t, t)
    off = lambda t, d, p: t == "Ravi Kumar" and d == "Fri" and p >= 4
    free = lambda d, p: [s(t) for t in names if not off(t, d, p) and p not in [x for x, _ in tea(t, d)]]
    busy = lambda d, p: [s(t) for t in names if s(t) not in free(d, p)]
    subs = lambda items: sorted({n["subject"] for _, n in items})
    at_p = lambda c, d, p: next((n for x, n in cls(c, d) if x == p), None)
    what = lambda c, d, p: (at_p(c, d, p) or {"subject": ("empty", "no lesson", "free", "nothing")})["subject"]
    load = {t: sum(len(tea(t, d)) for d in WEEK[:5]) for t in names}
    empty = {c: 35 - sum(len(cls(c, d)) for d in WEEK[:5]) for c in ALL}
    start = lambda p: rows[p]["start"]
    ft = lambda t, d: [p for p in range(7) if p not in [x for x, _ in tea(t, d)] and not off(t, d, p)]
    edge = lambda ps: [start(p) for p in ps if p - 1 not in ps]  # where each free stretch begins
    lab = [(c, d) for c in ALL for d in WEEK[:5] if any(n["subject"] == "Physics lab" for _, n in cls(c, d))]
    sport = {c: d for c in ALL for d in WEEK[:5] if any(n["subject"] == "Sports" for _, n in cls(c, d))}
    both = [(d, p) for d in WEEK[:5] for p in range(7) if p in ft("Sita", d) and p in ft("John", d)]
    everyone = [(d, p) for d in WEEK[:5] for p in range(7) if len(free(d, p)) == 5]
    fit = [(d, p) for d in WEEK[:5] for p in range(7) if not at_p("9A", d, p) and p in ft("John", d)]
    jdays = {d for d, _ in fit}
    A = lambda *x: tuple(x)  # any one of these is enough
    Q = {}
    Q["lookup"] = [
        ("what does 9A have on Tuesday?", subs(cls("9A", "Tue"))), ("show timetable of 10A for wednesday in words, what are the subjects?", subs(cls("10A", "Wed"))),
        ("who teaches Maths to 9B?", ["Ravi"]), ("what subject does Omar teach?", ["Sports"], ["Physics", "Maths", "English", "History"]), ("which classes does John teach?", ALL),
        ("what is the first period of 9B on Monday?", [what("9B", "Mon", 0)]), ("what does 9A have now?", [what("9A", "Mon", 2)], [x for x in ("Maths", "English", "History", "Sports") if x != what("9A", "Mon", 2)]),
        ("what classes are there tomorrow for Sita?", [start(p) for p, _ in tea("Sita", "Tue")] or [A("no lesson", "none", "no class")]),
        ("where is the physics lab class of 9A held and when?", [DAY[next(d for c, d in lab if c == "9A")], "Physics lab"]),
        ("when does 10A have Computer?", [DAY[d] for d in WEEK[:5] if "Computer" in subs(cls("10A", d))]), ("when is lunch?", ["12:00", "12:40"]), ("what time does the day start and end?", [A("08:30", "8:30"), A("15:30", "3:30")]),
        ("which day does 9B have sports", [DAY[sport["9B"]]]), ("is there school on saturday?", [A("no", "not")])]
    Q["free"] = [
        ("who is free on Monday first period?", free("Mon", 0), busy("Mon", 0)), ("which teachers are free on wed at 11:30", free("Wed", 3), busy("Wed", 3)), ("when is Ravi free on Thursday?", edge(ft("Ravi Kumar", "Thu"))),
        ("is Sita free on tuesday 2nd period?", [A("yes") if 1 in ft("Sita", "Tue") else A("no", "not free")]), ("who is free now?", free("Mon", 2), busy("Mon", 2)), ("is the computer lab free on Friday period 1?", ["no" if at_p("10A", "Fri", 0) and at_p("10A", "Fri", 0)["subject"] == "Computer" else "yes"]),
        ("when is 9A free on Monday?", edge([p for p in range(7) if not at_p("9A", "Mon", p)]) or [A("no empty", "none", "not free", "full")]), ("when are Sita and John both free on Tuesday?", edge([p for d, p in both if d == "Tue"]) or [A("no ", "not", "never")]),
        ("I want to keep a staff meeting, when is everybody free?", [A(*(DAY[d] for d, _ in everyone))] if everyone else [A("no time", "no single", "not all", "never", "no period", "no common")]), ("which days does Dr Meena have no classes?", [DAY[d] for d in WEEK[:5] if not tea("Dr Meena", d)] or [A("every", "no day", "none of", "monday, tuesday, wednesday, thursday, and friday")])]
    d0 = next(d for d in WEEK[:5] if tea("Sita", d))
    Q["cover"] = [
        ("who can cover for Sita on Monday first period?", [x for x in free("Mon", 0) if x != "Sita"]), (f"Sita is absent on {DAY[d0]}, who can take the classes?", [A(start(p), f"period {p + 1}") for p, _ in tea("Sita", d0)] + [A(*[x for x in free(d0, p) if x != "Sita"]) for p, _ in tea("Sita", d0) if [x for x in free(d0, p) if x != "Sita"]]),
        ("John is sick today. what to do?", [A(start(p), f"period {p + 1}", f"periods {p + 1}") for p, n in tea("John", "Mon") if (p - 1, n) not in tea("John", "Mon")] or [A("no lesson", "no class", "no cover")]), ("Omar on leave tomorrow, any problem?", [A("cover", "sports") if tea("Omar", "Tue") else A("no lesson", "no class", "no cover", "not needed")]),
        ("can Omar take 9A maths on thursday period 1 if Ravi is not there?", ["yes" if "Omar" in free("Thu", 0) else "no"])]
    top = max(load.values())
    Q["count"] = [
        ("how many periods does John teach?", [str(load["John"])]), ("who has the most periods?", [s(t) for t in names if load[t] == top] + [str(top)]), ("who has the least work?", ["Omar"]), ("how many maths classes a week for 9A?", ["6"]),
        ("how many teachers do we have?", ["5"]), ("list all teachers", [s(t) for t in names]), ("how many periods in a day?", ["7"]), ("total lessons in a week?", [str(len(entries))]), ("how many empty periods does 9B have", [str(empty["9B"])]), ("what about the empty hours ?", [str(v) for v in empty.values()]),
        ("how many periods does Sita have on friday?", [A(str(len(tea("Sita", "Fri"))), "no lesson", "none" if not tea("Sita", "Fri") else "x")]), ("is John overloaded?", [str(load["John"])], ["not overloaded", "within"]), ("compare the work of Sita and Ravi", [str(load["Sita"]), str(load["Ravi Kumar"])]), ("which subjects does 10A study?", ["Maths", "English", "Physics", "History", "Computer", "Sports"])]
    Q["fit"] = [
        ("can we add one more Physics class for 9A? when?", [A(*(DAY[d] for d in jdays))] if fit else ["no"]), ("can I move 9A physics to friday last period?", ["yes" if ("Fri", 6) in fit else A("no", "not")]), ("can Ravi teach on friday afternoon?", [A("no", "not available")]),
        ("is it possible to finish school at 2 pm?", [A("yes", "possible")], ["no", "not possible"]), ("where can I put a revision class for 10A with Sita?", [A(*(DAY[d] for d in WEEK[:5] for p in range(7) if not at_p("10A", d, p) and p in ft("Sita", d)))])]
    Q["rules"] = [
        ("which rules are you following?", ["Ravi", "Omar"]), ("why is Ravi not teaching on friday afternoon?", ["not available"]), ("why is sports always in the last period?", [A("rule", "only", "asked", "set", "must")]), ("why are there free periods?", [A("fewer", "less", "not enough")]),
        ("what is the maximum periods for Omar per day?", ["4"]), ("who is not available on friday?", ["Ravi"]), ("why does 9A not have maths first period on monday?" if what("9A", "Mon", 0) != "Maths" else "why does 9A have maths first period on monday?", [A("one of several", "can be changed", "busy", "9B", "10A", "possible", "keep")])]
    Q["quality"] = [
        ("is there any clash?", [A("no")]), ("is this timetable good?", [A("no overlap", "no clash", "nobody", "no teacher", "no broken")]), ("which class has the same subject two times a day?", [A("9A", "9B", "10A", "no")]), ("does any teacher have too many continuous periods?", [A(*map(s, names))]), ("how can I make it better?", [A("improve", "gap", "empty", "fill")]), ("which day is the busiest?", [A(*DAY.values())])]
    Q["howto"] = [
        ("how do i print this?", ["print or save"]), ("can i get it in excel?", ["print or save"], ["save as pdf"]), ("how to download as pdf", ["pdf", "print"]), ("how can I change one lesson to another time?", [A("drag", "click")]), ("how to undo?", ["undo"]), ("how do i add our school logo?", ["logo", A("attach", "paper clip")]), ("can i upload my old timetable?", [A("yes"), A("paper clip", "attach")]),
        ("will my work be lost if i close the browser?", [A("no", "kept")]), ("is it free?", [A("yes", "free of charge", "is free"), A("login", "charge", "yes")], ["9a", "empty"]), ("how do I add a new teacher?", [A("tell me", "telling me", "write", "message", "just")]), ("can you do electives?", ["yes"]), ("can it make exam timetable?", [A("no", "cannot", "can't")]), ("how do i share this with my principal", [A("print", "save", "excel", "pdf")]), ("what can you do?", [A("timetable")])]
    h = lambda q, a: [{"role": "you", "text": q}, {"role": "bot", "text": a}]
    Q["follow"] = [
        ("and on Friday?", edge(ft("Sita", "Fri")), [], h("when is Sita free on Thursday?", "Sita is free on Thursday from 12:40 to 15:30.")), ("what about 9B?", subs(cls("9B", "Tue")), [], h("what does 9A have on Tuesday?", "9A has Maths and English on Tuesday.")), ("why?", [A("fewer", "less", "not enough", "need")], [], h("how many empty periods does 9B have", f"9B has {empty['9B']} empty periods a week.")),
        ("who teaches it?", ["John"], [], h("when does 9A have Physics?", "9A has Physics on Monday.")), ("yes", "CHANGE", [], h("what about the empty hours?", "Each class has 13 empty periods a week. Shall I fill them?")), ("ok do it with library", "CHANGE", [], h("what about the empty hours?", "Each class has 13 empty periods a week. Shall I fill them?")),
        ("any other options ?", ["subject", A("library", "sports", "study")], [], h("what about the empty hours?", "Each class has 13 empty periods a week. You can fill them with Library.")), ("how will you fill it ?", [A("library", "sports", "more lessons", "subjects")], ["cannot"], h("what about the empty hours?", "Each class has 13 empty periods a week.")), ("thanks", [A("welcome", "glad", "happy", "pleasure", "anytime")], [], h("is it free?", "Yes, it is free."))]
    Q["messy"] = [
        ("whn is ravi fre on thrsday", edge(ft("Ravi Kumar", "Thu"))), ("9a tuesday??", subs(cls("9A", "Tue"))), ("meena mam classes on monday", subs(tea("Dr Meena", "Mon")) or [A("no ")]), ("maths sir name?", ["Ravi"]), ("no of periods john", [str(load["John"])]), ("tmrw 9B first period", [what("9B", "Tue", 0)], ["no"]), ("who all r free 3rd hour monday", free("Mon", 2), busy("Mon", 2)),
        ("class 9 english teacher", ["Sita"]), ("when is Priya free?", [A("no ", "not", "nobody", "don't")]), ("timetable of class 12C", ["12c", A("no ", "not", "don't")])]
    Q["language"] = [
        ("सोमवार को पहले पीरियड में कौन खाली है?", [A(*(x for x in free("Mon", 0)), *{"Ravi": ("रवि",), "Sita": ("सीता",), "John": ("जॉन",), "Meena": ("मीना",), "Omar": ("ओमार", "ओमर", "उमर")}.get(free("Mon", 0)[0], ()))], [] if "John" in free("Mon", 0) else ["जॉन"]), ("John eppo free on monday?", edge(ft("John", "Mon"))), ("¿Quién enseña Maths en 9A?", ["Ravi"]), ("Combien de périodes John enseigne par semaine ?", [str(load["John"])])]
    Q["off"] = [
        ("what is the capital of France?", ["timetable"], ["paris"]), ("write a poem about rain", ["timetable"]), ("how many maths periods are usual for class 10?", [A("5", "6", "7")]), ("who made you?", [A("timetable", "assistant")]), ("hi", [A("timetable", "hello", "hi")])]
    return Q


def main(groups, verbose):
    entries = generate(DATA, 5)["entries"]
    good = total = 0
    for group, qs in questions(entries).items():
        if groups and group not in groups:
            continue
        for q, want, *rest in qs:
            bad, past = (rest + [[], []])[:2] if len(rest) < 2 else rest
            t = time.time()
            r = chat.chat(q, DATA, entries, past, now=NOW)
            text = r["reply"].lower()
            text = re.sub(r"\b(one|two|three|four|five|six|seven)\b", lambda m: str(["one", "two", "three", "four", "five", "six", "seven"].index(m[0]) + 1), text)
            # The answers use a 12-hour clock, the expected values the 24-hour one.
            text = re.sub(r"\b(\d{1,2}):(\d\d)(\s*[ap]m)?", lambda m: f"{int(m[1]) % 12 + 12 if (m[3] or '').strip() == 'pm' or not m[3] and (int(m[1]) < 7 or int(m[1]) == 12) else int(m[1])}:{m[2]}", text)
            clean = re.sub(r"\b0(\d:\d\d)", r"\1", text)
            has = lambda w: w == "" or re.sub(r"^0(\d:)", r"\1", w.lower()) in clean if not re.fullmatch(r"\d+|yes|no", w) else bool(re.search(rf"\b{w}\b", clean))
            if want == "CHANGE":
                miss = [] if r["changed"] else ["a change"]
            elif r["changed"] or not text:
                miss = ["an answer, not " + ("a change" if r["changed"] else f"unsupported {r['unsupported']} show {r['show']}")]
                if r["show"] and not r["changed"]:
                    miss = []  # showing the timetable is an answer too
            else:
                miss = [w for w in want if not (any(map(has, w)) if isinstance(w, tuple) else has(w))]
            extra = [w for w in bad if has(w)]
            total += 1
            good += not (miss or extra)
            if miss or extra or verbose:
                print(f"\n{'ok   ' if not (miss or extra) else 'WRONG'} [{group}] {q} ({time.time() - t:.0f} s)\n  {r['reply'] or r['understood'] or r['show']}" + (f"\n  missing: {miss}" if miss else "") + (f"\n  should not say: {extra}" if extra else ""), flush=True)
    print(f"\n{good} of {total} right", flush=True)


if __name__ == "__main__":
    main([a for a in sys.argv[1:] if a != "-v"], "-v" in sys.argv)
