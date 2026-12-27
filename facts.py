"""Exact facts for answering questions about a timetable.

Everything that needs looking up, counting or comparing happens here. The language model only words the answer.
"""
import datetime
import re
from collections import Counter, defaultdict
from difflib import get_close_matches

from core import WEEK, InputError, School, check, clock, periods_text, twelve

FULL = dict(zip(WEEK, ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")))
ORDINAL = {w: i for i, w in enumerate(("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"), 1)}
TITLES = {"mr", "mrs", "ms", "miss", "dr", "prof", "professor", "sir", "madam", "class", "section", "grade", "room", "the", "and", "for", "with", "lab"}
SMALL = 24  # up to this many classes and teachers, a question that names nobody gets the whole timetable


def _n(k, one, many=None):
    return f"{k} {one if k == 1 else many or one + 's'}"


def _names(items, most=12):
    items = list(items)
    return ", ".join(items[:most]) + (f" and {len(items) - most} more" if len(items) > most else "") if items else "nobody"


def _words(text):
    return re.findall(r"[^\W_]+", text.lower())


def mentioned(names, text):
    """The names a person means: whole, without the title, one part of it, or with a small spelling mistake."""
    low, words, hit = text.lower(), _words(text), []
    for name in sorted(names, key=len, reverse=True):  # "Physics lab" first, so that it does not also count as "Physics"
        parts = [p for p in _words(name) if p not in TITLES] or _words(name)
        whole = r"[\s_-]*".join(map(re.escape, parts if len(parts) < len(_words(name)) and _words(name)[-1] != "lab" else _words(name)))
        low, found = re.subn(rf"(?<!\w){whole}(?!\w)", " ", low)
        if found:
            hit.append(name)
    if hit:
        return hit
    for name in names:
        parts = [p for p in _words(name) if p not in TITLES and len(p) > 2 and not p.isdigit()]
        if any(p in words for p in parts) or any(len(p) > 3 and get_close_matches(p, [w for w in words if len(w) > 3], 1, .8) for p in parts):
            hit.append(name)
    return hit


def _classes(names, text):
    hit = mentioned(names, text)
    for m in re.finditer(r"\b(?:class|grade|std|standard|year)\s*(\d{1,2})\b(?!\s*[-]?\s*[a-z]\b)", text.lower()):  # "class 9" means 9A, 9B
        hit += [c for c in names if re.match(rf"\D*{m[1]}(?!\d)", c) and c not in hit]
    return hit


def _days(text, today):
    low, out = text.lower(), []
    for w in WEEK:
        if re.search(rf"\b{w.lower()}(?:s|day|days|sday|nesday|rsday|urday|r|rs|nes)?\b", low):
            out.append(w)
    if today is not None:
        for pattern, step in ((r"\bday after tomorrow\b", 2), (r"(?<!after )\b(?:tomorrow|tmrw|tomorow|tommorow)\b", 1), (r"\b(?:today|now|right now|currently|tonight)\b", 0), (r"\byesterday\b", -1)):
            if re.search(pattern, low):
                out.append(WEEK[(today.weekday() + step) % 7])
    return list(dict.fromkeys(out))


def _clocks(low, start):
    """Clock times in a text, in minutes. "2" without am or pm is the afternoon if the day starts later than that."""
    times = []
    for m in re.finditer(r"\b(?:at|by|around)\s+(\d{1,2})(?:[:.](\d{2}))?\s*([ap]m?)?\b|\b(\d{1,2})[:.](\d{2})\s*([ap]m?)?\b|\b(\d{1,2})\s*([ap])\.?m\b", low):
        h, mm, half = int(m[1] or m[4] or m[7]), int(m[2] or m[5] or 0), m[3] or m[6] or m[8]
        t = h * 60 + mm
        if half and half[0] == "p" and h < 12 or not half and start is not None and t < start:
            t += 720
        times.append(t)
    return times


def _slots(text, rows, now):
    """Which periods of a day the text points at, by number, by word or by clock."""
    low, size, out = text.lower(), len(rows), set()
    for m in re.finditer(r"\b(?:period|hour|p)\s*(\d{1,2})\b|\b(\d{1,2})(?:st|nd|rd|th)\b", low):
        out.add(int(m[1] or m[2]))
    out |= {i for w, i in ORDINAL.items() if re.search(rf"\b{w}\b(?!\s+(?:last|half))", low)}
    if re.search(r"\b(?:second last|last but one)\b", low):
        out.add(size - 1)
    elif re.search(r"\b(?:last|final)\s+(?:period|hour|class|lesson|slot)\b", low):
        out.add(size)
    times = _clocks(low, rows[0][0] if rows else None)
    if now is not None and re.search(r"\b(?:now|right now|currently)\b", low):
        times.append(now)
    out |= {i for t in times for i, (a, b, _) in enumerate(rows, 1) if a <= t < b}
    return sorted(i for i in out if 1 <= i <= size), bool(times) and not out


def _runs(numbers):
    """1, 2, 3, 6 -> '1-3, 6'"""
    out = []
    for i in numbers:
        if out and out[-1][1] == i - 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


class Sheet:
    def __init__(self, data, entries):
        self.s = s = School({**data, "pins": []})
        self.data = data
        self.at = []
        for e in entries:
            n = s.lessons.get(e.get("lesson"))
            if n:
                rows = s.grid[n["timing"]][e["day"]][e["period"]:e["period"] + n["length"]]
                if rows:
                    self.at.append({"n": n, "day": e["day"], "a": rows[0][0], "b": rows[-1][1], "p": e["period"], "room": e.get("room") or ""})
        self.at.sort(key=lambda x: (WEEK.index(x["day"]), x["a"]))
        first = next(iter(s.grid))
        self.index = defaultdict(list)
        for x in self.at:
            for key in {("class", c) for c, _ in x["n"]["groups"]} | {("teacher", t) for t in x["n"]["teachers"]} | {("room", x["room"])}:
                self.index[key].append(x)
        self.timing = {("class", c): v["timing"] for c, v in s.classes.items()}
        for t in s.teachers:
            used = Counter(x["n"]["timing"] for x in self.of("teacher", t))
            self.timing["teacher", t] = used.most_common(1)[0][0] if used else first
        for r in s.rooms:
            used = Counter(x["n"]["timing"] for x in self.of("room", r))
            self.timing["room", r] = used.most_common(1)[0][0] if used else first

    def of(self, kind, name):
        return self.index.get((kind, name), [])

    def rows(self, kind, name, day):
        return self.s.grid[self.timing[kind, name]].get(day, [])

    def busy(self, kind, name, day, a, b):
        now = [x for x in self.of(kind, name) if x["day"] == day and x["a"] < b and a < x["b"]]
        return len(now) >= self.s.rooms[name].get("holds", 1) if kind == "room" else bool(now)

    def free(self, kind, name, day):
        return [i for i, (a, b, _) in enumerate(self.rows(kind, name, day), 1) if not self.busy(kind, name, day, a, b) and not self.s.is_away(kind, name, day, a, b)]

    def times(self, kind, name, day, periods):
        """'periods 3-4 (10:15-12:00)'"""
        rows, out = self.rows(kind, name, day), []
        for part in _runs(periods).split(", ") if periods else []:
            a, _, b = part.partition("-")
            out.append(f"period{'s' if b else ''} {part} ({clock(rows[int(a) - 1][0])}-{clock(rows[int(b or a) - 1][1])})")
        return ", ".join(out)

    def who(self, x, kind):
        n = x["n"]
        groups = ", ".join(c + (f" {p}" if p and p != n["subject"] else "") for c, p in n["groups"])
        parts = ", ".join(p for _, p in n["groups"] if p and p != n["subject"]) if kind == "class" else ""
        bits = [parts and f"batch {parts}", kind != "class" and f"with {groups}", kind != "teacher" and (" and ".join(n["teachers"]) or "no teacher"), kind != "room" and x["room"] and f"in {x['room']}",
                n["weeks"] != "AB" and f"week {n['weeks']} only"]
        return f"{n['subject']} ({', '.join(b for b in bits if b)})"

    def day(self, kind, name, day):
        rows = self.rows(kind, name, day)
        index = lambda x: [i for i, (a, b, _) in enumerate(rows, 1) if x["a"] < b and a < x["b"]]
        have = [x for x in self.of(kind, name) if x["day"] == day]
        text = (f"{len(have)} lessons: " if len(have) > 1 else "") + "; ".join(f"period {_runs(index(x))} {clock(x['a'])}-{clock(x['b'])} {self.who(x, kind)}" for x in have) or "no lessons"
        away = [i for i, (a, b, _) in enumerate(rows, 1) if self.s.is_away(kind, name, day, a, b)]
        free = self.times(kind, name, day, self.free(kind, name, day))
        return f"{FULL[day]}: {text}. {'Empty' if kind == 'class' else 'Free'}{' for part of the day' if have and free else ''}: {free or 'none'}." + (f" Not available: {self.times(kind, name, day, away)}." if away else "")

    def total(self, kind, name):
        return sum(x["n"]["length"] for x in self.of(kind, name))


def _count_lines(f):
    s, out = f.s, []
    loads = sorted(((f.total("teacher", t), t) for t in s.teachers), reverse=True)
    if loads:
        spare = {t: sum(len(f.free("teacher", t, d)) for d in s.days) for t in s.teachers}
        out.append("Periods a week by teacher, most first: " + ", ".join(f"{t} {k} (free {spare[t]})" for k, t in loads[:150]) + ".")
        top, low = loads[0][0], loads[-1][0]
        out.append(f"The most periods: {_names(t for k, t in loads if k == top)}, {top} a week. The fewest: {_names(t for k, t in loads if k == low)}, {low} a week.")
        daily = {(t, d): sum(x["n"]["length"] for x in f.of("teacher", t) if x["day"] == d) for t in s.teachers for d in s.days}
        best = max(daily.values(), default=0)
        out.append(f"The busiest day of any teacher: {_names(f'{t} on {FULL[d]}' for (t, d), k in daily.items() if k == best)}, {_n(best, 'period')}.")
    by_day = {d: sum(x["n"]["length"] for x in f.at if x["day"] == d) for d in s.days}
    if by_day:
        out.append("Lesson periods by day, all classes: " + ", ".join(f"{FULL[d]} {k}" for d, k in by_day.items()) + f". Busiest day: {_names(FULL[d] for d, k in by_day.items() if k == max(by_day.values()))}. "
                   f"Lightest day: {_names(FULL[d] for d, k in by_day.items() if k == min(by_day.values()))}.")
    return out


def _empty_lines(f):
    s = f.s
    empty = {c: sum(len(f.free("class", c, d)) for d in s.days) for c in s.classes}
    whole = {c: sum(len(f.rows("class", c, d)) for d in s.days) for c in s.classes}
    if not any(empty.values()):
        return ["No class has an empty period."]
    return ["Empty periods a week: " + ", ".join(f"{c} has {k} empty periods a week (of {whole[c]})" for c, k in empty.items()) + f". Total {sum(empty.values())}. "
            "Reason: the lessons asked for need fewer periods than the week has."]


def _rule_lines(f):
    s, out = f.s, []
    for (kind, name), days in s.away.items():
        if days:
            out.append(f"{name} is not available: " + "; ".join(f"{FULL[d]} " + ", ".join("all day" if (a, b) == (0, 1440) or a == 0 and b >= 1439 else f"until {clock(b)}" if a == 0 else f"from {clock(a)}" if b >= 1439 else f"{clock(a)}-{clock(b)}" for a, b in v)
                                                              for d, v in days.items()) + ".")
    caps = defaultdict(list)
    for t, v in s.teachers.items():
        if v.get("max_per_day"):
            caps[v["max_per_day"]].append(t)
    out += [f"At most {k} periods a day: {'every teacher' if len(ts) == len(s.teachers) else _names(ts)}." for k, ts in caps.items()]
    out += [f"Class teacher of {c}: {v['class_teacher']}" + (f", takes the 1st period on {', '.join(FULL[d] for d in v['class_teacher_days'])}." if v.get("class_teacher_days") else ".") for c, v in s.classes.items() if v.get("class_teacher")]
    seen = set()
    for n in s.lessons.values():
        rule = "; ".join(x for x in (n["days"] and "only on " + ", ".join(FULL[d] for d in n["days"]), n["periods"] and "only in " + periods_text(n["periods"]),
                                     n["max_per_day"] and f"at most {n['max_per_day']} a day") if x)
        if rule and (n["subject"], rule) not in seen:
            seen.add((n["subject"], rule))
            out.append(f"{n['subject']}: {rule}.")
    for ls in s.together.values():
        out.append("Elective, each student chooses one: " + " or ".join(f"{n['subject']} ({', '.join(n['teachers']) or 'no teacher'})" for n in ls) + ". They run at the same time.")
    return (["Special rules: " + " ".join(out)] if out else ["Special rules: none."]) + ["Always kept: no teacher, class or room has two lessons at once. Aimed for: few gaps, each subject spread over the week, even days for teachers."]


def _quality_lines(f, entries):
    s, gaps, heavy, rows = f.s, {}, [], []
    for t in s.teachers:
        k = 0
        for d in s.days:
            mine = [i for i, (a, b, _) in enumerate(f.rows("teacher", t, d), 1) if f.busy("teacher", t, d, a, b)]
            k += mine[-1] - mine[0] + 1 - len(mine) if mine else 0
            run = max((int(b or a) - int(a) + 1 for a, _, b in (x.partition("-") for x in _runs(mine).split(", ") if x)), default=0)
            rows.append((run, t, d))
        gaps[t] = k
    for c in s.classes:
        for d in s.days:
            for sub, k in Counter(x["n"]["subject"] for x in f.of("class", c) if x["day"] == d and not any(p for _, p in x["n"]["groups"])).items():
                if k > 1:
                    heavy.append(f"{c} {sub} {k} times on {FULL[d]}")
    wrong = check(s, entries)
    out = [f"Overlap check: {'no overlaps and no broken rules' if not wrong else ' '.join(x['message'] for x in wrong[:5])}.",
           f"Free periods between a teacher's lessons (gaps), whole week: {', '.join(f'{t} {k}' for t, k in sorted(gaps.items(), key=lambda x: -x[1])[:30])}."]
    if rows:
        best = max(rows)[0]
        out.append(f"Most periods in a row without a free period: {best}, {_names(f'{t} on {FULL[d]}' for k, t, d in rows if k == best)}.")
    out.append("Same subject more than once a day: " + (_names(heavy, 20) if heavy else "never") + ".")
    return out


def _cover(f, teacher, day):
    s, out = f.s, []
    for x in (x for x in f.of("teacher", teacher) if x["day"] == day):
        classes = {c for c, _ in x["n"]["groups"]}
        found = []
        for t in s.teachers:
            if t == teacher or s.is_away("teacher", t, day, x["a"], x["b"]) or f.busy("teacher", t, day, x["a"], x["b"]):
                continue
            mine = f.of("teacher", t)
            same, knows = any(y["n"]["subject"] == x["n"]["subject"] for y in mine), any(c in classes for y in mine for c, _ in y["n"]["groups"])
            load = sum(y["n"]["length"] for y in mine if y["day"] == day)
            found.append((not same, not knows, load, t + (" (teaches this subject)" if same else " (teaches this class)" if knows else "")))
        out.append(f"- period {x['p'] + 1} {clock(x['a'])}-{clock(x['b'])} {x['n']['subject']} with {', '.join(sorted(classes))}: free teachers, best first: {_names((z[3] for z in sorted(found)), 6)}")
    return [f"If {teacher} is absent on {FULL[day]}, these lessons need cover:", *out] if out else [f"{teacher} has no lessons on {FULL[day]}, so no cover is needed."]


MOVE = r"\b(?:add|extra|more|move|shift|another|fit|put|swap|place)\b"


def _extra(f, cls, teachers):
    s, out = f.s, []
    for t in teachers:
        fits = []
        for d in s.days:
            ok = [i for i in f.free("class", cls, d) if (lambda r: not f.busy("teacher", t, d, r[0], r[1]) and not s.is_away("teacher", t, d, r[0], r[1]))(f.rows("class", cls, d)[i - 1])]
            if ok:
                fits.append(f"{FULL[d]} {f.times('class', cls, d, ok)}")
        out.append(f"Times when {cls} and {t} are both free, so a lesson could be added or moved there: {'; '.join(fits) or 'none'}.")
    return out


def _common(f, teachers, days):
    s, best = f.s, []
    timing = f.timing["teacher", teachers[0]]
    for d in days:
        for i, (a, b, _) in enumerate(s.grid[timing].get(d, []), 1):
            free = [t for t in teachers if not f.busy("teacher", t, d, a, b) and not s.is_away("teacher", t, d, a, b)]
            best.append((len(free), d, i, a, b, [t for t in teachers if t not in free]))
    top = max((x[0] for x in best), default=0)
    label = "all teachers" if len(teachers) == len(s.teachers) else " and ".join(teachers)
    slots = [f"{FULL[d]} period {i} ({clock(a)}-{clock(b)})" + (f" without {_names(miss, 4)}" if miss else "") for k, d, i, a, b, miss in best if k == top]
    if top == len(teachers):
        slots = [f"{FULL[d]} {f.times('teacher', teachers[0], d, here)}" for d in days if (here := [i for k, w, i, *_ in best if w == d and k == top])]
        return [f"Times when {label} are free together: {_names(slots, 15)}."]
    return [f"There is no time when {label} are all free. The best times have {top} of {len(teachers)} free: {_names(slots, 8)}."]


def _basics(f, today, now):
    s, out = f.s, []
    if today:
        w = WEEK[today.weekday()]
        out.append(f"Today is {FULL[w]}, {today.day} {today:%B %Y}, {clock(now)}." + ("" if w in s.days else f" {FULL[w]} is not a working day."))
        ahead = next(WEEK[(today.weekday() + i) % 7] for i in range(1, 8) if WEEK[(today.weekday() + i) % 7] in s.days)
        out.append(f"The next working day after today is {FULL[ahead]}.")
    if f.data.get("name"):
        out.append(f"Name: {f.data['name']}.")
    out.append(f"Working days: {', '.join(FULL[d] for d in s.days)} ({len(s.days)} days).")
    out.append(f"{_n(len(s.classes), 'class', 'classes')}: {_names(s.classes, 80)}. {_n(len(s.teachers), 'teacher')}: {_names(s.teachers, 160)}. "
               + (f"{_n(len(s.rooms), 'room')} and labs: {_names(s.rooms, 60)}. " if s.rooms else "No rooms or labs were given. ") + f"{_n(len(s.subjects), 'subject')}: {_names(s.subjects, 80)}.")
    for t in f.data["timings"]:
        for label, rows in (("", t["periods"]), *((" on " + FULL[d], r) for d, r in (t.get("exceptions") or {}).items())):
            teach = [p for p in rows if not p.get("break")]
            if teach:
                pauses = ", ".join(f"{p['start']}-{p['end']}" for p in rows if p.get("break"))
                use = [c for c, v in s.classes.items() if v["timing"] == t["name"]]
                out.append(f"Day{label}{' for ' + _names(use) if len(f.data['timings']) > 1 else ''}: starts {teach[0]['start']}, ends {teach[-1]['end']}, {_n(len(teach), 'period')}: "
                           + ", ".join(f"{i}. {p['start']}-{p['end']}" for i, p in enumerate(teach, 1)) + f". Break or lunch: {pauses or 'none'}.")
    out.append(f"Lessons a week, all classes: {len(f.at)}.")
    return out


NEEDED = """Tell me these things and I will make the timetable:
- Working days and hours: start time, end time, how many periods a day, and the breaks
- Classes or sections, and lab batches if there are any
- For each subject: the teacher, the classes, and how many periods a week
- Labs: how many periods together, and which room
- Rules, if there are any: when a teacher is away, a daily limit, fixed periods, electives, combined lectures

Write it all in one message, in any order, or attach an Excel, PDF or photo with the paper clip. You can add what is missing later.

For example: School runs Monday to Friday, 9:00 AM to 3:30 PM, 7 periods, lunch 12:00 to 12:40. Classes 9A and 9B. Ravi teaches Maths to both, 6 a week. Sita teaches English to both, 5 a week. Ravi is not available on Friday afternoon."""

HOW = (  # how the screen works: the words of a question, and the one right answer
    (r"\bexcel|spreadsheet|xlsx", 'Yes, Excel works both ways. To get an Excel file: click "Print or save" above the timetable and choose Excel. To use your own Excel file: click the paper clip next to the message box.'),
    (r"\bprint|\bpdf\b|download|hard ?copy", 'To print or get a PDF: click "Print or save" above the timetable. For a PDF choose "Save as PDF" in the print window.'),
    (r"\bshare|\bsend\b|principal|\bwhatsapp|\bemail", 'To share it: click "Print or save" above the timetable to make a PDF or Excel file, then send that file yourself. "Save" at the top makes a file that can be opened again in this program on another computer.'),
    (r"\bupload|\battach|\bimport|old timetable|photo|picture|scan", "Yes, a file can be used: click the paper clip next to the message box and choose an Excel, PDF or photo."),
    (r"\blogo", 'To add a logo: attach the picture with the paper clip and write "this is our logo".'),
    (r"\bundo|go back|mistake", 'To undo: click "Undo this change" under the last answer.'),
    (r"\b(?:how|where|can i)\b.*\b(?:change|move|shift|drag|swap)\b", "To move a lesson by hand: drag it to another time, or click it and choose the day, time or room. It then stays there."),
    (r"\blost?\b|\bclose\b|\bsaved?\b|browser|refresh", 'The work is kept in this browser, so it is still there after closing it. To be safe or to use another computer, click "Save" at the top to make a file and "Open" to load it.'),
    (r"\bis (?:it|this)(?: \w+)? free\b|\bcost|\bprice|\bpay\b|\blog ?in|sign up|internet|\bprivate|\bdata safe", "This program is free of charge, needs no login, and everything stays on this computer."),
    (r"\bhow\b.*\b(?:add|remove|delete|replace|enter|give)\b", "To add, change or remove anything (a teacher, class, subject, rule): just write it as a message, for example: Add teacher Anita, she teaches Art to 9A twice a week."),
    (r"\belective|optional subject", "Electives work: the choices run at the same time, because each student takes one. The user writes, for example: Elective, 3 a week for CSE-A and CSE-B: AI with Dr Meera or Cloud with Mr John."),
    (r"\bexam|\bholiday|\battendance|\bmarks\b|invigilat", "No, this is only for the weekly timetable. Exam timetables, holidays, attendance and marks cannot be made here."),
)


def _topics(f, low, entries):
    """Lines for questions about the whole timetable or the program. They make the long list of every class unnecessary."""
    s, out = f.s, [line for words, line in HOW if re.search(words, low)]
    if re.fullmatch(r"\W*(?:ok(?:ay)?|many|thanks?|thank you|thx|so much|very much|great|good|nice|super|\W)+", low.strip()):
        return ["The user only says thanks or that it is fine. Reply: You are welcome! Nothing else."]
    if re.search(r"\b(?:usual|usually|normal|normally|recommended|ideal|common|generally)\b", low):
        out.append("General advice, not from this timetable: many schools give 5 to 7 periods a week each to Maths and to the main language, 4 to 6 to each science, 2 to 4 to history or geography, 1 to 2 to sports and arts. Schools and boards differ. Say that this is common practice.")
    if re.search(r"\bfill\b", low) and re.search(r"\bhow\b", low):
        out.append("Filling works like this: the user says with what. Either more lessons of the subjects each class already has, with the same teachers and shared out evenly, or one activity such as Library, Sports or Study hour. Then the timetable is made again. The exact days are not known before that.")
    load = {t: f.total("teacher", t) for t in s.teachers}
    if load and re.search(r"\b(?:least|less|fewest|light(?:est)?|lowest|minimum)\b", low) and not re.search(r"\bday\b", low):
        out.append(f"The teacher with the least work: {_names(t for t, k in load.items() if k == min(load.values()))}, {_n(min(load.values()), 'period')} a week.")
    if load and re.search(r"\b(?:most|highest|maximum|busiest|heaviest)\b", low) and not re.search(r"\bday\b", low):
        out.append(f"The teacher with the most work: {_names(t for t, k in load.items() if k == max(load.values()))}, {_n(max(load.values()), 'period')} a week.")
    if load and re.search(r"overload|too much|too many|burden|work ?load|\bfair|\bcompare", low):
        out.append("Answer: I cannot judge that, because no limit was given; the school decides. Begin with this, not with Yes or No, then give the numbers: " + "; ".join(f"{t} {k} a week, at most {max(sum(x['n']['length'] for x in f.of('teacher', t) if x['day'] == d) for d in s.days)} on one day" for t, k in load.items()) + ".")
    if re.search(r"\b(?:good|better|best|improve|quality|problem|issue|wrong|perfect|weak|continuous|in a row|back to back|gaps?|clash|overlap|conflict|twice|two times|repeat)", low):
        out += _quality_lines(f, entries) + _empty_lines(f)
        if re.search(r"better|improve", low):
            out.append('Ways to make it better: click "Improve" above the timetable for fewer gaps; fill the empty periods; tell me a rule, such as a daily limit for a teacher.')
    if re.search(r"\b(?:finish|end|close|over|shorter|leave)\b", low) and (ends := [t for t in _clocks(low, 480) if t > 660]):
        for name, grid in s.grid.items():
            fit = sum(b <= ends[-1] for rows in grid.values() for _, b, _ in rows)
            use = {c: sum(len(grid[d]) - len(f.free("class", c, d)) for d in grid) for c, v in s.classes.items() if v["timing"] == name}
            if use:
                fits = max(use.values()) <= fit
                fixed = sorted({n["subject"] for n in s.lessons.values() if any(p > min(sum(b <= ends[-1] for _, b, _ in rows) for rows in grid.values()) for p in n["periods"])})
                out.append(f"Answer: {'Yes, it is possible' if fits else 'No, not with the present periods and lessons'}. If every day ended at {clock(ends[-1])}, there would be {fit} periods a week, and the fullest class needs {max(use.values())}."
                           + (f" {_names(fixed)} must move to an earlier period, because the rule puts it later than that." if fixed and fits else "") + (f" To do it, write: School ends at {clock(ends[-1])}." if fits else " Shorter periods or fewer lessons would make it possible."))
    return out


def fact_sheet(data, entries, question, history=(), now=None):
    return twelve(_fact_sheet(data, entries, question, history, now))


def _fact_sheet(data, entries, question, history, now):
    """Exact facts for one question, the ones it asks for last. The model words the answer; it never has to count."""
    if not entries:  # nothing to look up yet: only the program itself and what it needs
        how = [line for words, line in HOW if re.search(words, question.lower())]
        return "\n".join(["No timetable has been made yet." + (f" Classes given so far: {_names(c['name'] for c in data['classes'])}." if data.get("classes") else ""), NEEDED, *how])
    try:
        f = Sheet(data, entries)
    except InputError as e:
        return "There is no valid timetable yet. Problems: " + " ".join(e.problems[:10])
    s = f.s
    clock_now = now.hour * 60 + now.minute if now else None
    before = " ".join(str(m.get("text") or "") for m in [m for m in history if m.get("role") == "you"][-1:])
    short = len(_words(question)) <= 8

    def find(get):
        return get(question) or (get(before) if short and before else [])
    classes = _classes(s.classes, question)
    teachers = mentioned(s.teachers, question)
    subjects = mentioned(s.subjects, question)
    rooms = [r for r in mentioned(s.rooms, question) if r not in subjects or re.search(r"\b(?:free|room|where|use|empty|booked)", question.lower())]
    if not (classes or teachers or rooms or subjects) and short and before:
        classes, teachers, subjects, rooms = _classes(s.classes, before), mentioned(s.teachers, before), mentioned(s.subjects, before), mentioned(s.rooms, before)
    days = find(lambda t: _days(t, now))
    asked = (before + " " if short else "") + question
    low = asked.lower()

    out = _basics(f, now, clock_now) + _count_lines(f) + _rule_lines(f) + _quality_lines(f, entries) + _empty_lines(f)
    last = []
    off = [d for d in days if d not in s.days]
    if off:
        last.append(f"{' and '.join(FULL[d] for d in off)}: not a working day, so there are no lessons.")
    days = [d for d in days if d in s.days]
    if days and not off and "next" not in low and len(days) == 1 and now and re.search(r"\btoday|now\b", low):
        last.append(f"Today is {FULL[days[0]]}.")
    elif now and len(days) == 1 and re.search(r"\b(?:tomorrow|tmrw|tomorow|tommorow)\b", low):
        last.append(f"Tomorrow is {FULL[days[0]]}.")
    show = days or s.days
    people = [("class", c) for c in classes] + [("teacher", t) for t in teachers] + [("room", r) for r in rooms]
    nobody = not people and not subjects
    topics = _topics(f, question.lower() if len(_words(question)) > 2 or not before or re.search(r"thank|thx|great|\bok", question.lower()) else low, entries)
    whole = bool(topics) and nobody and not days
    if whole:
        pass
    elif nobody and len(s.classes) + len(s.teachers) <= SMALL:
        people = [("class", c) for c in s.classes] + ([("teacher", t) for t in s.teachers] if days else [])
    elif nobody and days and len(s.classes) <= SMALL:
        people = [("class", c) for c in s.classes]
    start, precise = len(last), False
    for kind, name in people[:30]:
        last.append(f"{name} ({kind}), {f.total(kind, name)} periods a week" + (" in this timetable" if days else "") + ":")
        lines = ["- " + f.day(kind, name, d) for d in show]
        if kind == "class" and days and not re.search(MOVE + r"|\b(?:free|empty|gaps?|open|vacant|available|unused)\b", low):
            lines = [x.split(" Empty")[0] for x in lines]  # only the lessons were asked for
        last += lines
        if kind == "class":
            got = defaultdict(set)
            for x in f.of("class", name):
                got[x["n"]["subject"]].update(x["n"]["teachers"])
            per = Counter()
            for n in s.lessons.values():
                if any(c == name for c, _ in n["groups"]):
                    per[n["subject"]] = max(per[n["subject"]], n["per_week"] * n["length"])
            if not days:
                last.append(f"- Subjects of {name}: " + "; ".join(f"{sub} with {' and '.join(sorted(t)) or 'no teacher'}, {_n(per[sub], 'period')} a week" for sub, t in got.items()) + ".")
        if kind == "teacher":
            given = defaultdict(set)
            for x in f.of("teacher", name):
                given[x["n"]["subject"]].update(c for c, _ in x["n"]["groups"])
            if not days:
                last.append(f"- {name} teaches " + ("; ".join(f"{sub} to {', '.join(sorted(c))}" for sub, c in given.items()) or "nothing yet") + ", and no other subject.")
            empty = [FULL[d] for d in s.days if not any(x["day"] == d for x in f.of("teacher", name))]
            if not days:
                last.append(f"- Days on which {name} has no lesson: {', '.join(empty)}." if empty else f"- {name} has at least one lesson on every working day, so there is no day without lessons.")
    for sub in subjects[:6]:
        have = [x for x in f.at if x["n"]["subject"] == sub and (not classes or any(c in classes for c, _ in x["n"]["groups"]))]
        last.append(f"{sub}: taught by {_names(sorted({t for x in have for t in x['n']['teachers']}))}.")
        for c in classes or sorted({c for x in have for c, _ in x["n"]["groups"]})[:20]:
            mine = [x for x in have if any(g == c for g, _ in x["n"]["groups"]) and x["day"] in show]
            if mine:
                last.append(f"- {c}: {_n(sum(x['n']['length'] for x in mine), 'period')}{' on the days asked' if days else ' a week'}: "
                            + ", ".join(f"{FULL[x['day']]} period {_runs(range(x['p'] + 1, x['p'] + 1 + x['n']['length']))} {clock(x['a'])}-{clock(x['b'])}" for x in mine) + ".")
            elif classes:
                last.append(f"- {c}: no {sub}{' on the days asked' if days else ''}.")
    end = len(last)
    timings = dict.fromkeys(s.classes[c]["timing"] for c in (classes or s.classes))
    for t in timings:
        for d in show if days or not nobody else []:
            rows = s.grid[t].get(d, [])
            want, outside = _slots(question if _slots(question, rows, clock_now)[0] or not short else asked, rows, clock_now)
            if outside and days:
                last.append(f"{FULL[d]}: no lesson runs at that time, it is a break or outside the hours.")
            if not want and nobody and re.search(r"\b(?:free|cover|available|empty|who|room)", low):
                want = range(1, len(rows) + 1)
            precise = precise or bool(days) and 0 < len(want) <= 2
            for i in want if days or len(s.days) * len(want) <= 14 else []:
                a, b, _ = rows[i - 1]
                now_on = [x for x in f.at if x["day"] == d and x["a"] < b and a < x["b"]]
                idle = [x for x in s.teachers if not f.busy("teacher", x, d, a, b) and not s.is_away("teacher", x, d, a, b)]
                open_ = [r for r in s.rooms if not f.busy("room", r, d, a, b) and not s.is_away("room", r, d, a, b)]
                last.append(f"{FULL[d]} period {i} ({clock(a)}-{clock(b)}): free teachers, who can cover: {_names(idle, 40)}. " + (f"Free rooms: {_names(open_, 20) if open_ else 'none'}. " if s.rooms else "")
                            + ("Lessons: " + "; ".join(f.who(x, "") for x in now_on[:30]) + "." if len(now_on) <= 30 else ""))
                for kind, name in people if not nobody else []:  # the plain yes or no for this name and time
                    mine = [x for x in now_on if x in f.of(kind, name)]
                    state = ("not available" if s.is_away(kind, name, d, a, b) else f"{'; '.join(f.who(x, kind) for x in mine)}{chr(44) + " so not free then" if kind != "class" else ", so nothing else can be added or moved there" if re.search(MOVE, low) else ""}" if f.busy(kind, name, d, a, b)
                             else "empty, no lesson" if kind == "class" else "free, so can take a lesson or cover then" if kind == "teacher" else "free")
                    last.append(f"{name} on {FULL[d]} period {i}{', which is now' if clock_now is not None and re.search(r'now|current', low) and a <= clock_now < b else ''}: {state}.")
    if precise:  # a question about one moment: the whole days around it only confuse
        del last[start:end]
    last += topics
    if re.search(r"\bwhy\b", low) and (days or subjects) and not re.search(r"\b(?:empty|free)\b", low):
        last.append("Why a lesson is at one time and not another: if no special rule above explains it, this is one of several timetables that keep all rules, and it can be changed by dragging the lesson or by writing the wish. Empty periods are not the reason.")
    if days and not precise and re.search(r"\bfree\b|\bavailable\b|\bempty\b", low):
        last += [f"{name} is free on {FULL[d]} at these times: {f.times(kind, name, d, f.free(kind, name, d)) or 'none'}." for kind, name in people[:6] for d in days if not nobody]
    if teachers and re.search(r"\b(?:absent|leave|sick|ill|cover|substitut|replac|missing|off|come|coming|out|instead)", low):
        for t in teachers[:2]:
            for d in show:
                last += _cover(f, t, d)
    if len(teachers) > 1:
        last += _common(f, teachers, show)
    elif re.search(r"\b(?:meeting|all teachers|all the teachers|every teacher|everyone|everybody|all staff|staff|all faculty|together)\b", low) and s.teachers:
        last += _common(f, list(s.teachers), show)
    if classes and (subjects or teachers) and re.search(r"\b(?:add|extra|more|move|shift|another|fit|possible|can|could|swap|revision|where)\b", low):
        for c in classes[:3]:
            found = teachers or sorted({t for x in f.of("class", c) if x["n"]["subject"] in subjects for t in x["n"]["teachers"]})
            last += _extra(f, c, found[:3])
    return "\n".join(out) + "\n\nMost useful for this question:\n" + "\n".join(last or ["(the lines above)"])


def parse_now(text):
    try:
        return datetime.datetime.fromisoformat(str(text)[:16])
    except ValueError:
        return None
