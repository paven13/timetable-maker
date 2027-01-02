"""School data: parsing, input checks, and an independent checker for finished timetables.

Names are the ids. A group is "10A" (whole class) or "10A:B1" (one part of a split).
A result entry is {"lesson": id, "day": "Mon", "period": 0, "room": "Lab 1" or None}.
"""
import math
import re
from collections import Counter, defaultdict
from itertools import combinations, product

LEVELS = {"Off": 0, "Low": 1, "Medium": 3, "High": 9}
PREFERENCES = {
    "class_gaps": "High",
    "teacher_gaps": "Medium",
    "spread": "Medium",
    "hard_early": "Medium",
    "teacher_load": "Medium",
}
CLASSROOM = "Classroom"
WEEK = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class InputError(Exception):
    def __init__(self, problems):
        super().__init__("\n".join(problems))
        self.problems = problems


LAB = re.compile(r"\b(?:lab|labs|laboratory|practicals?|workshop)\b", re.I)


def mins(text):
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", str(text or "").strip())
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise ValueError(f'"{text}" is not a time. Write it like 08:30.')
    return int(m[1]) * 60 + int(m[2])


def clock(m):
    return f"{m // 60:02}:{m % 60:02}"


def twelve(text):
    """For people to read: 14:45 becomes 2:45 PM. Everything inside the program stays 24-hour."""
    def one(m):
        h = int(m[1])
        return f"{h % 12 or 12}:{m[2]} {'AM' if h < 12 else 'PM'}"
    text = re.sub(r"(?<=\d)\s?[-\u2013]\s?(?=\d\d:\d\d)", " to ", text)
    return re.sub(r"(?<![\d:])([01]\d|2[0-3]):([0-5]\d)(?![\d:])(?!\s*[ap]\.?m)", one, text, flags=re.I)


def periods_text(periods):
    """[-2, -1] becomes "the last 2 periods", [1, 2, 3] "periods 1 to 3"."""
    ps = sorted(set(periods))
    if len(ps) > 1 and ps == list(range(-len(ps), 0)):
        return f"the last {len(ps)} periods"
    if len(ps) > 2 and ps == list(range(ps[0], ps[-1] + 1)) and ps[0] > 0:
        return f"periods {ps[0]} to {ps[-1]}"
    return " or ".join("the last period" if p == -1 else f"period {p}" if p > 0 else f"period {-p} from the end" for p in ps)


def overlap(a, b, c, d):
    return a < d and c < b


def parse_unavailable(text, days):
    """'Fri 13:00-17:00; Sat' -> {'Fri': [(780, 1020)], 'Sat': [(0, 1440)]}"""
    out = defaultdict(list)
    for item in re.split(r"[;\n]", text or ""):
        item = item.strip()
        if not item:
            continue
        m = re.fullmatch(r"(\S+)(?:\s+(\S+?)\s*-\s*(\S+))?", item)
        day = next((d for d in [*days, *WEEK] if m and d.lower() == m[1].lower()), None)  # non-working days are harmless
        if not day:
            raise ValueError(f'"{item}" is not understood. Write it like "Fri 13:00-17:00" or "Sat".')
        start, end = (mins(m[2]), mins(m[3])) if m[2] else (0, 1440)
        if end <= start:
            raise ValueError(f'"{item}" ends before it starts.')
        out[day].append((start, end))
    return out


class School:
    """Validated view of the raw data. Raises InputError listing every problem found."""

    def __init__(self, data):
        self.data, self.problems = data, []
        self.days = [d for d in data.get("days", []) if d]
        if not self.days:
            self.problems.append("Choose at least one working day.")
        self.prefs = {k: LEVELS.get((data.get("preferences") or {}).get(k, v), LEVELS[v]) for k, v in PREFERENCES.items()}
        self.one_lab = data.get("one_lab_a_day")
        self.cross_breaks = bool(data.get("sessions_cross_short_breaks"))
        self.in_a_row = data.get("max_in_a_row") or 0
        self.block_starts = data.get("block_starts") or {}
        self.subjects = self._named("subjects", "subject")
        self.teachers = self._named("teachers", "teacher")
        self.rooms = self._named("rooms", "room")
        self.classes = self._named("classes", "class")
        self._timings(self._named("timings", "timing"))
        self.away = {}
        for kind, items in (("teacher", self.teachers), ("room", self.rooms), ("class", self.classes)):
            for name, item in items.items():
                try:
                    self.away[kind, name] = parse_unavailable(item.get("unavailable"), self.days)
                except ValueError as e:
                    self.problems.append(f"{kind.capitalize()} {name}, not available: {e}")
        for name, r in self.rooms.items():
            if not self._count(r.get("holds", 1)):
                self.problems.append(f"Room {name}: lessons at once must be a whole number from 1 to 100.")
        for name, t in self.teachers.items():
            if t.get("max_per_day") and not self._count(t["max_per_day"]):
                self.problems.append(f"Teacher {name}: most periods a day must be a whole number, or blank.")
        self.parts = {}
        for name, c in self.classes.items():
            if c.get("timing") not in self.grid:
                self.problems.append(f"Class {name}: choose its timing.")
            if c.get("home_room") and c["home_room"] not in self.rooms:
                self.problems.append(f'Class {name}: home room "{c["home_room"]}" is not in the room list.')
            splits = [[p for p in s if p] for s in c.get("splits") or []]
            splits = [s for s in splits if s]
            flat = [p for s in splits for p in s]
            if len(flat) != len(set(flat)):
                self.problems.append(f"Class {name}: each part of a split needs a different name.")
            if math.prod(len(s) for s in splits) > 200:
                self.problems.append(f"Class {name}: too many splits. Merge some of them.")
                splits = []
            self.parts[name] = splits
            if c.get("class_teacher") and c["class_teacher"] not in self.teachers:
                self.problems.append(f'Class {name}: class teacher "{c["class_teacher"]}" is not in the teacher list.')
        if self.problems:
            raise InputError(self.problems)
        self._lessons(data.get("lessons") or [])
        if self.problems:
            raise InputError(self.problems)
        self._pins(data.get("pins") or [])
        self._loads()
        if self.problems:
            raise InputError(self.problems)

    @staticmethod
    def _count(v, most=100):
        return isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= most

    def _named(self, key, word):
        out = {}
        for item in self.data.get(key) or []:
            name = (item.get("name") or "").strip()
            if not name:
                self.problems.append(f"A {word} has no name.")
            elif name in out:
                self.problems.append(f'Two {word} entries are called "{name}".')
            elif word == "class" and ":" in name:
                self.problems.append(f'Class name "{name}" cannot contain ":".')
            elif word in ("class", "teacher") and "," in name:
                self.problems.append(f'The {word} name "{name}" cannot contain a comma.')
            out[name] = item
        return out

    def _timings(self, timings):
        # grid[timing][day] = [(start, end, run)]; periods in the same run have no break between them
        self.grid = {}
        for name, t in timings.items():
            self.grid[name] = {}
            special = t.get("exceptions") or {}
            for day in self.days:
                rows, run, last = [], 0, -1
                for p in special.get(day, t.get("periods") or []):
                    try:
                        a, b = mins(p.get("start")), mins(p.get("end"))
                    except ValueError as e:
                        self.problems.append(f"Timing {name}, {day}: {e}")
                        break
                    if a < last or b <= a:
                        self.problems.append(f"Timing {name}, {day}: {clock(a)}-{clock(b)} is out of order or overlaps the row before it.")
                        break
                    last = b
                    if p.get("break"):
                        run += 0 if self.cross_breaks and b - a < 30 else 1
                    else:
                        rows.append((a, b, run))
                self.grid[name][day] = rows
            if not any(self.grid[name].values()) and not self.problems:
                self.problems.append(f"Timing {name} has no periods.")

    def _lessons(self, lessons):
        self.lessons = {}
        types = defaultdict(list)
        for name, r in self.rooms.items():
            types[r.get("type") or CLASSROOM].append(name)
        self.room_types = dict(types)
        for i, raw in enumerate(lessons):
            groups = [g for g in raw.get("groups") or [] if g]
            label = f"{raw.get('subject') or 'Lesson ' + str(i + 1)} for {', '.join(groups) or 'no class'}"
            bad = []
            if raw.get("subject") not in self.subjects:
                bad.append(f'subject "{raw.get("subject") or ""}" is not in the subject list')
            teachers = [t for t in raw.get("teachers") or [] if t]
            bad += [f'teacher "{t}" is not in the teacher list' for t in teachers if t not in self.teachers]
            split = []
            for g in groups:
                cls, _, part = g.partition(":")
                if cls not in self.classes or (part and not any(part in s for s in self.parts[cls])):
                    bad.append(f'class or part "{g}" does not exist')
                split.append((cls, part))
            if not groups:
                bad.append("choose a class")
            if any(self.groups_clash(a, b) for a, b in combinations(split, 2)):
                bad.append("the same students are listed twice")
            for key, word in (("per_week", "times per week"), ("length", "periods each")):
                if not self._count(raw.get(key, 1)):
                    bad.append(f"{word} must be a whole number from 1 to 100")
            if raw.get("max_per_day") and not self._count(raw["max_per_day"]):
                bad.append("most times a day must be a whole number, or blank")
            if not all(isinstance(p, int) and p for p in raw.get("periods") or []):
                bad.append("allowed periods must be numbers such as 1 or -1")
            if raw.get("weeks", "Every") not in ("Every", "A", "B"):
                bad.append("weeks must be Every, A or B")
            if not raw.get("id") or raw.get("id") in self.lessons:
                bad.append("it has a missing or repeated id")
            timing = {self.classes[c]["timing"] for c, _ in split if c in self.classes}
            if len(timing) > 1:
                bad.append("its classes use different timings, so they cannot be taught together")
            # Which rooms may host it: a named room, a type, the home room, or any classroom.
            want, rooms = raw.get("room"), None
            if want in self.rooms:
                rooms = [want]
            elif want:
                rooms = types.get(want)
                if not rooms:
                    bad.append(f'no room or room type is called "{want}"')
            else:
                home = self.classes.get(split[0][0], {}).get("home_room") if len(split) == 1 and not split[0][1] else None
                rooms = [home] if home else types.get(CLASSROOM)
            if bad:
                self.problems.append(f"{label}: {'; '.join(bad)}.")
                continue
            n = dict(id=raw["id"], label=label, subject=raw["subject"], teachers=teachers, groups=split,
                     per_week=raw.get("per_week", 1), length=raw.get("length", 1),
                     weeks="AB" if raw.get("weeks", "Every") == "Every" else raw["weeks"],
                     together=(raw.get("together") or "").strip(), rooms=rooms or [], timing=timing.pop())
            n["days"], n["periods"] = raw.get("days") or [], raw.get("periods") or []
            n["max_per_day"] = raw.get("max_per_day") or 0
            limits = [f"only {', '.join(n['days'])}"] if n["days"] else []
            if n["periods"]:
                limits.append("only in " + periods_text(n["periods"]))
            if n["max_per_day"]:
                limits.append(f"at most {n['max_per_day']} a day")
            n["limits"] = f" ({'; '.join(limits)})" if limits else ""
            n["slots"] = self._slots(n)
            self.lessons[n["id"]] = n
            if len(n["slots"]) < n["per_week"]:
                self.problems.append(f"{label}{n['limits']}: needs {n['per_week']} places of {n['length']} unbroken periods a week, "
                                     f"but only {len(n['slots'])} are possible.")
            elif n["max_per_day"] and n["max_per_day"] * len({d for d, _ in n["slots"]}) < n["per_week"]:
                self.problems.append(f"{label}{n['limits']}: {n['per_week']} times a week cannot fit within that daily limit.")
        self.together = defaultdict(list)
        for n in self.lessons.values():
            if n["together"]:
                self.together[n["together"]].append(n)
        for key, ls in self.together.items():
            if len({(n["per_week"], n["length"], n["timing"]) for n in ls}) > 1:
                self.problems.append(f'Lessons marked "{key}" run at the same time, so they need the same timing, times per week and length.')
            for a, b in combinations(ls, 2):
                if set(a["weeks"]) & set(b["weeks"]):
                    if set(a["teachers"]) & set(b["teachers"]):
                        self.problems.append(f'"{a["label"]}" and "{b["label"]}" run at the same time but share a teacher.')
                    if any(self.groups_clash(g, h) for g in a["groups"] for h in b["groups"]):
                        self.problems.append(f'"{a["label"]}" and "{b["label"]}" run at the same time but share students.')

    def _slots(self, n):
        out = {}
        for day, rows in self.grid[n["timing"]].items():
            for p in range(len(rows) - n["length"] + 1):
                last = rows[p + n["length"] - 1]
                if rows[p][2] == last[2] and self.allowed(n, day, p):
                    out[day, p] = (rows[p][0], last[1])
        return out

    def allowed(self, n, day, period):
        for kind, starts in self.block_starts.items():  # "a project can start only in period 1, 3, 5 or 7"
            if n["length"] > 1 and kind in n["subject"].lower() and period + 1 not in starts:
                return False
        """Periods count from 1; -1 is the last period of that day. A long lesson may just touch an allowed period."""
        size = len(self.grid[n["timing"]][day])
        want = {p - 1 if p > 0 else size + p for p in n["periods"]}
        span = set(range(period, period + n["length"]))
        return (not n["days"] or day in n["days"]) and (not want or (span <= want if len(want) >= n["length"] else bool(want & span)))

    def class_teachers(self):
        """(class, teacher, day, lessons) for every day that starts with the class teacher."""
        for name, c in self.classes.items():
            t = c.get("class_teacher")
            mine = [n for n in self.lessons.values() if t in n["teachers"] and any(g == name for g, _ in n["groups"])] if t else []
            for day in c.get("class_teacher_days") or [] if mine else []:
                if day in self.days and self.grid[c["timing"]][day]:
                    yield name, t, day, mine

    def groups_clash(self, a, b):
        if a[0] != b[0]:
            return False
        if not a[1] or not b[1] or a[1] == b[1]:
            return True
        # Two parts of the same split are different students; parts of different splits may share students.
        return not any(a[1] in s and b[1] in s for s in self.parts[a[0]])

    def is_away(self, kind, name, day, start, end):
        return any(overlap(start, end, a, b) for a, b in self.away[kind, name].get(day, []))

    def student_sets(self):
        """(label, class, lessons) for every set of students that must never be double-booked."""
        by_class = defaultdict(list)
        for n in self.lessons.values():
            for cls, part in n["groups"]:
                by_class[cls].append((part, n))
        for cls, items in by_class.items():
            used = {p for p, _ in items if p}
            splits = [s for s in ([p for p in sp if p in used] for sp in self.parts[cls]) if s]
            for pick in product(*splits):
                yield cls + (f" ({', '.join(pick)})" if pick else ""), cls, [n for p, n in items if not p or p in pick]

    def _pins(self, pins):
        self.pins = []
        count = Counter()
        for p in pins:
            n = self.lessons.get(p.get("lesson"))
            if not n:
                continue  # the lesson was deleted after it was pinned
            slot = (p.get("day"), p.get("period"))
            if slot not in n["slots"]:
                self.problems.append(f"{n['label']} is pinned to {slot[0]}, which no longer fits the timing. Unpin it.")
                continue
            room = p.get("room") or None
            if room and room not in n["rooms"]:
                self.problems.append(f"{n['label']} is pinned to room {room}, which it is not allowed to use. Unpin it.")
                continue
            count[n["id"]] += 1
            self.pins.append((n, slot, room))
        for lid, c in count.items():
            if c > self.lessons[lid]["per_week"]:
                self.problems.append(f"{self.lessons[lid]['label']}: {c} pins but only {self.lessons[lid]['per_week']} lessons a week.")

    def _loads(self):
        """Simple arithmetic that catches the most common impossible inputs in plain words."""
        def blocks(kind, name, timing, length):
            """How many separate lessons of this length fit in the week, around breaks and absences."""
            total = 0
            for day, rows in self.grid[timing].items():
                size, last = 0, None
                for a, b, run in [*rows, (0, 0, None)]:
                    if run is None or run != last or self.is_away(kind, name, day, a, b):
                        total += size // length
                        size = 0
                    if run is not None and not self.is_away(kind, name, day, a, b):
                        size += 1
                    last = run
            return total

        def compare(who, kind, names, lessons):
            timings = {n["timing"] for n in lessons}
            if len(timings) != 1:
                return  # mixed clocks: leave it to the solver
            timing = timings.pop()
            for length in sorted({1} | {n["length"] for n in lessons}):
                holds = lambda r: self.rooms[r].get("holds", 1) if kind == "room" else 1
                free = sum(blocks(kind, name, timing, length) * holds(name) for name in names)
                need = max(sum(n["per_week"] * (n["length"] // length) for n in lessons if w in n["weeks"]) for w in "AB")
                if need > free:
                    what = "periods" if length == 1 else f"lessons of {length} periods in a row"
                    self.problems.append(f"{who}: {need} {what} needed each week, but only {free} fit.")
                    return

        by_teacher, by_rooms = defaultdict(list), defaultdict(list)
        for n in self.lessons.values():
            for t in set(n["teachers"]):
                by_teacher[t].append(n)
            if n["rooms"]:
                by_rooms[tuple(n["rooms"])].append(n)
        for t, ls in by_teacher.items():
            compare(f"Teacher {t}", "teacher", [t], ls)
        for label, cls, ls in self.student_sets():
            compare(f"Class {label}", "class", [cls], ls)
        for rooms, ls in by_rooms.items():
            kind = self.rooms[rooms[0]].get("type") or CLASSROOM
            compare(f"Room {rooms[0]}" if len(rooms) == 1 else f"The {len(rooms)} rooms of type {kind}", "room", rooms, ls)


def check(school, entries):
    """Re-verify a timetable from scratch, sharing no logic with the solver's model.

    Returns [{"message", "entries": [index, ...]}]; empty means every hard rule holds.
    """
    issues, placed, seen = [], [], Counter()

    def report(message, *idx):
        issues.append({"message": message, "entries": list(idx)})

    for i, e in enumerate(entries):
        n = school.lessons.get(e.get("lesson"))
        if not n:
            report("A placed lesson no longer exists. Generate again.", i)
            continue
        seen[n["id"]] += 1
        rows = school.grid[n["timing"]].get(e.get("day"), [])
        p = e.get("period")
        block = rows[p:p + n["length"]] if isinstance(p, int) and p >= 0 else []
        if len(block) < n["length"]:
            report(f"{n['label']} does not fit in the day at this place.", i)
            continue
        if len({r[2] for r in block}) > 1:
            report(f"{n['label']} runs across a break on {e['day']}.", i)
        if not school.allowed(n, e["day"], p):
            report(f"{n['label']}{n['limits']} is placed outside its allowed days or periods.", i)
        start, end = block[0][0], block[-1][1]
        when = f"{e['day']} {clock(start)}"
        for t in n["teachers"]:
            if school.is_away("teacher", t, e["day"], start, end):
                report(f"{t} is not available, {when}.", i)
        for cls in {c for c, _ in n["groups"]}:
            if school.is_away("class", cls, e["day"], start, end):
                report(f"{cls} is not available, {when}.", i)
        room = e.get("room")
        if n["rooms"] and room not in n["rooms"]:
            report(f"{n['label']} is in {room or 'no room'}, which is not a room it can use.", i)
        elif room and school.is_away("room", room, e["day"], start, end):
            report(f"{room} is not available, {when}.", i)
        placed.append((i, n, e["day"], start, end, room))
    for n in school.lessons.values():
        if seen[n["id"]] != n["per_week"]:
            report(f"{n['label']} is placed {seen[n['id']]} times instead of {n['per_week']}.")
        for day in school.days:
            mine = [x[0] for x in placed if x[1] is n and x[2] == day]
            if n["max_per_day"] and len(mine) > n["max_per_day"]:
                report(f"{n['label']} is on {day} {len(mine)} times, more than {n['max_per_day']}.", *mine)
    for label, _, ls in school.student_sets() if school.one_lab else []:
        for day in school.days:
            for w in "AB":
                mine = [x for x in placed if x[2] == day and x[1] in ls and w in x[1]["weeks"] and x[1]["length"] > 1 and (school.one_lab == "session" or LAB.search(x[1]["subject"]))]
                if len(mine) > 1:
                    report(f"{label} has {len(mine)} lab sessions on {day}.", *[x[0] for x in mine])
                    break
    for name in school.teachers if school.in_a_row else []:
        for day in school.days:
            for w in "AB":
                mine = [x for x in placed if x[2] == day and name in x[1]["teachers"] and w in x[1]["weeks"]]
                run, last = 0, None
                for i, n, _, start, end, _ in sorted(mine, key=lambda x: x[3]):
                    rows = school.grid[n["timing"]][day]
                    where = [r[2] for r in rows if r[0] == start]
                    run = run + n["length"] if last == (start, where[0] if where else None) else n["length"]
                    after = [k for k, r in enumerate(rows) if r[1] == end]
                    nxt = rows[after[0] + 1] if after and after[0] + 1 < len(rows) else None
                    last = (nxt[0], nxt[2]) if nxt and nxt[2] == rows[after[0]][2] else None
                    if run > school.in_a_row:
                        report(f"{name} has more than {school.in_a_row} periods in a row on {day}.", i)
                        break
    for cls, t, day, mine in school.class_teachers():
        if not any(x[1] in mine and x[2] == day and x[3] == school.grid[x[1]["timing"]][day][0][0] for x in placed):
            report(f"{cls} does not start with its class teacher {t} on {day}.")
    by_day = defaultdict(list)
    for x in placed:
        by_day[x[2]].append(x)
    for name, t in school.teachers.items():
        for day, xs in by_day.items():
            for w in "AB":
                mine = [x for x in xs if name in x[1]["teachers"] and w in x[1]["weeks"]]
                if t.get("max_per_day") and sum(x[1]["length"] for x in mine) > t["max_per_day"]:
                    report(f"{name} teaches more than {t['max_per_day']} periods on {day}.", *[x[0] for x in mine])
                    break
    for day, xs in by_day.items():
        for (i, a, _, s1, e1, _), (j, b, _, s2, e2, _) in combinations(xs, 2):
            if not overlap(s1, e1, s2, e2) or not set(a["weeks"]) & set(b["weeks"]):
                continue
            when = f"{day} {clock(max(s1, s2))}"
            for t in set(a["teachers"]) & set(b["teachers"]):
                report(f"{t} has two lessons at once, {when}: {a['label']} and {b['label']}.", i, j)
            hit = {g[0] for g in a["groups"] for h in b["groups"] if school.groups_clash(g, h)}
            for cls in hit:
                report(f"{cls} has two lessons at once, {when}: {a['label']} and {b['label']}.", i, j)
        for name, r in school.rooms.items():
            mine = [x for x in xs if x[5] == name]
            for w in "AB":
                for x in mine:
                    now = [y for y in mine if y[3] <= x[3] < y[4] and w in y[1]["weeks"]]
                    if w in x[1]["weeks"] and len(now) > r.get("holds", 1):
                        msg = f"{name} has too many lessons at once, {day} {clock(x[3])}."
                        if not any(k["message"] == msg for k in issues):
                            report(msg, *[y[0] for y in now])
    for key, ls in school.together.items():
        spots = {frozenset((x[2], x[3]) for x in placed if x[1] is n) for n in ls}
        if len(spots) > 1:
            report(f'Lessons marked "{key}" should run at the same time but do not.',
                   *[x[0] for x in placed if x[1] in ls])
    return issues
