"""Builds the timetable with OR-Tools CP-SAT.

Times are solved first with rooms counted per type, then exact rooms are given out.
If that hand-out fails, times and rooms are solved together.
"""
import copy
import math
import os
import time
from collections import defaultdict

from ortools.sat.python import cp_model

from core import LAB, School, check, clock

WORKERS = min(8, os.cpu_count() or 1)
NEEDS = " a week"


class Model:
    def __init__(self, school, joint=False, explain=False):
        self.s, self.m, self.joint, self.explain = school, cp_model.CpModel(), joint, explain
        self.rules = {}  # explain mode: wording -> on/off switch
        self.x, self.y, self.cost = {}, {}, []
        self._variables()
        self._students_and_teachers()
        self._rooms()
        self._fixed_choices()

    def _limit(self, terms, most, rule):
        if self.explain:
            self.m.add(sum(terms) <= most).only_enforce_if(self._switch(rule))
        elif len(terms) > most:
            self.m.add_at_most_one(terms) if most == 1 else self.m.add(sum(terms) <= most)

    def _switch(self, rule):
        if rule not in self.rules:
            self.rules[rule] = self.m.new_bool_var("")
        return self.rules[rule]

    def _ban(self, var, rule):
        if self.explain:
            self.m.add(var == 0).only_enforce_if(self._switch(rule))
        else:
            self.m.add(var == 0)

    def _variables(self):
        s = self.s
        for lid, n in s.lessons.items():
            for slot, (a, b) in n["slots"].items():
                v = self.x[lid, slot] = self.m.new_bool_var("")
                for kind, names in (("teacher", n["teachers"]), ("class", {c for c, _ in n["groups"]})):
                    for name in names:
                        if s.is_away(kind, name, slot[0], a, b):
                            self._ban(v, f"{name} is not available at some times")
                if self.joint and len(n["rooms"]) > 1:
                    for r in n["rooms"]:
                        self.y[lid, slot, r] = self.m.new_bool_var("")
                    self.m.add(sum(self.y[lid, slot, r] for r in n["rooms"]) == v)
            if n["max_per_day"]:
                for day in s.days:
                    self._limit([self.x[lid, sl] for sl in n["slots"] if sl[0] == day], n["max_per_day"],
                                f"{n['label']} at most {n['max_per_day']} a day")
            total = sum(self.x[lid, sl] for sl in n["slots"])
            if self.explain:
                self.m.add(total == n["per_week"]).only_enforce_if(
                    self._switch(f"{n['label']}{n['limits']} needs {n['per_week']} lesson{'s' * (n['per_week'] > 1)} a week"))
            else:
                self.m.add(total == n["per_week"])

    def _cover(self, terms, most_at, rule, extra=None):
        """terms: [(weeks, day, start, end, var)]. At every moment and week, limit how many are running."""
        by = defaultdict(list)
        for weeks, day, a, b, v in terms:
            by[day].append((weeks, a, b, v))
        for day, ts in by.items():
            points = sorted({t[1] for t in ts} | set((extra or {}).get(day, [])))
            weeks = "AB" if any(t[0] != "AB" for t in ts) else "A"
            for p in points:
                last = None
                for w in weeks:
                    now = [v for wk, a, b, v in ts if a <= p < b and w in wk]
                    if now and now != last:
                        self._limit(now, most_at(day, p), rule)
                    last = now

    def _terms(self, lessons):
        return [(n["weeks"], sl[0], a, b, self.x[n["id"], sl]) for n in lessons for sl, (a, b) in n["slots"].items()]

    def _students_and_teachers(self):
        self.by_teacher = defaultdict(list)
        for n in self.s.lessons.values():
            for t in set(n["teachers"]):
                self.by_teacher[t].append(n)
        for t, ls in self.by_teacher.items():
            self._cover(self._terms(ls), lambda *_: 1, f"{t} can teach only one lesson at a time")
            most = self.s.teachers[t].get("max_per_day")
            for day in self.s.days if most else []:
                for w in "AB":
                    load = sum(n["length"] * self.x[n["id"], sl] for n in ls if w in n["weeks"] for sl in n["slots"] if sl[0] == day)
                    if not isinstance(load, int):
                        c = self.m.add(load <= most)
                        if self.explain:
                            c.only_enforce_if(self._switch(f"{t} teaches at most {most} periods a day"))
        most_row = self.s.in_a_row
        for t, ls in self.by_teacher.items() if most_row else []:
            terms = self._terms(ls)
            for timing in {n["timing"] for n in ls}:
                for day, rows in self.s.grid[timing].items():
                    for first in range(len(rows) - most_row):
                        window = rows[first:first + most_row + 1]
                        if len({r[2] for r in window}) > 1:
                            continue  # a break ends the run
                        for w in "AB":
                            load = [v for wk, d, a, b, v in terms if d == day and w in wk for p, q, _ in window if a <= (p + q) // 2 < b]
                            if len(load) > most_row:
                                c = self.m.add(sum(load) <= most_row)
                                if self.explain:
                                    c.only_enforce_if(self._switch(f"{t} has at most {most_row} periods in a row"))
        for cls, t, day, mine in self.s.class_teachers():
            c = self.m.add(sum(self.x[n["id"], (day, 0)] for n in mine if (day, 0) in n["slots"]) >= 1)
            if self.explain:
                c.only_enforce_if(self._switch(f"{t} takes the 1st period of {cls} as class teacher"))
        self.sets = list(self.s.student_sets())
        for label, _, ls in self.sets:
            self._cover(self._terms(ls), lambda *_: 1, f"{label} can have only one lesson at a time")
            labs = [n for n in ls if n["length"] > 1 and (self.s.one_lab == "session" or LAB.search(n["subject"]))] if self.s.one_lab else []
            for day in self.s.days if labs else []:
                for w in "AB":
                    self._limit([self.x[n["id"], sl] for n in labs if w in n["weeks"] for sl in n["slots"] if sl[0] == day], 1,
                                f"{label} has at most 1 lab session a day")

    def _rooms(self):
        s = self.s
        fixed, pools = defaultdict(list), defaultdict(list)
        for n in s.lessons.values():
            if len(n["rooms"]) == 1:
                fixed[n["rooms"][0]] += self._terms([n])
            elif n["rooms"]:
                pools[tuple(n["rooms"])].append(n)

        def capacity(rooms):
            def at(day, p):
                return sum(s.rooms[r].get("holds", 1) for r in rooms if not s.is_away("room", r, day, p, p + 1))
            return at

        def starts(rooms):
            out = defaultdict(list)
            for r in rooms:
                for day, spans in s.away["room", r].items():
                    out[day] += [a for a, _ in spans]
            return out

        if self.joint:
            for (lid, slot, r), v in self.y.items():
                n = s.lessons[lid]
                fixed[r].append((n["weeks"], slot[0], *n["slots"][slot], v))
        else:
            for rooms, ls in pools.items():
                terms = self._terms(ls) + [t for r in rooms for t in fixed.get(r, [])]
                kind = s.rooms[rooms[0]].get("type") or "Classroom"
                self._cover(terms, capacity(rooms), f'there are only {len(rooms)} rooms of type "{kind}"', starts(rooms))
        for r, terms in fixed.items():
            self._cover(terms, capacity([r]), f"{r} can hold only {s.rooms[r].get('holds', 1)} at a time", starts([r]))

    def _fixed_choices(self):
        for key, ls in self.s.together.items():
            for n in ls[1:]:
                for sl in n["slots"]:
                    c = self.m.add(self.x[n["id"], sl] == self.x[ls[0]["id"], sl])
                    if self.explain:
                        c.only_enforce_if(self._switch(f'lessons marked "{key}" must run at the same time'))
        for n, slot, room in self.s.pins:
            v = self.y.get((n["id"], slot, room), self.x[n["id"], slot])
            c = self.m.add(v == 1)
            if self.explain:
                c.only_enforce_if(self._switch(f"{n['label']} is pinned to {slot[0]} {clock(n['slots'][slot][0])}"))

    # ---- preferences -------------------------------------------------------------------------

    def _busy(self, lessons):
        """Yield, per day and week, a 0/1 expression for each period of the timing used most."""
        use = defaultdict(int)
        for n in lessons:
            use[n["timing"]] += n["per_week"] * n["length"]
        grid = self.s.grid[max(use, key=use.get)]
        terms = self._terms(lessons)
        weeks = "AB" if any(n["weeks"] != "AB" for n in lessons) else "A"
        for day, rows in grid.items():
            for w in weeks:
                yield [sum(v for wk, d, a, b, v in terms if d == day and w in wk and a <= (p + q) // 2 < b) for p, q, _ in rows]

    def _holes_before_last(self, lessons, weight):
        """Classes: a free period costs unless it is at the end of the day."""
        for busy in self._busy(lessons):
            later = None
            for b in reversed(busy):
                if later is not None:
                    hole = self.m.new_bool_var("")
                    self.m.add(hole >= later - b)
                    self.cost.append(weight * hole)
                now = self.m.new_bool_var("")
                self.m.add(now >= b)
                if later is not None:
                    self.m.add_implication(later, now)
                later = now

    def _gaps(self, lessons, weight):
        m = self.m
        for busy in self._busy(lessons):
            k = len(busy)
            if k < 3:
                continue
            pre = [m.new_bool_var("") for _ in range(k)]
            suf = [m.new_bool_var("") for _ in range(k)]
            for i in range(k):
                m.add(pre[i] >= busy[i])
                m.add(suf[i] >= busy[i])
                if i:
                    m.add_implication(pre[i - 1], pre[i])
                    m.add_implication(suf[i], suf[i - 1])
            for i in range(1, k - 1):
                g = m.new_bool_var("")
                m.add(g >= pre[i - 1] + suf[i + 1] - busy[i] - 1)
                self.cost.append(weight * g)

    def _excess(self, expr, most, bound, weight):
        if bound > most:
            e = self.m.new_int_var(0, bound - most, "")
            self.m.add(e >= expr - most)
            self.cost.append(weight * e)

    def _even_days(self, lessons, weight):
        """A class has about the same number of periods every day."""
        busy = list(self._busy(lessons))
        total = sum(n["per_week"] * n["length"] for n in lessons)
        low, high = total // len(self.s.days), math.ceil(total / len(self.s.days))
        for day in busy:
            self._excess(sum(day), high, len(day), weight)
            least = min(low, len(day))
            if least:
                short = self.m.new_int_var(0, least, "")
                self.m.add(short >= least - sum(day))
                self.cost.append(weight * short)

    def add_preferences(self):
        s, w = self.s, self.s.prefs
        if w["class_gaps"]:
            for _, _, ls in self.sets:
                self._holes_before_last(ls, w["class_gaps"])
        if w["spread"]:
            for _, _, ls in self.sets:
                self._even_days(ls, 9 * w["spread"])
        for ls in self.by_teacher.values():
            if w["teacher_gaps"]:
                self._gaps(ls, w["teacher_gaps"])
            if w["teacher_load"]:
                total = sum(n["per_week"] * n["length"] for n in ls)
                fair = math.ceil(total / len(s.days)) + 1
                for busy in self._busy(ls):
                    self._excess(sum(busy), fair, len(busy), w["teacher_load"])
                    for i in range(len(busy) - 3):  # more than three periods in a row
                        self._excess(sum(busy[i:i + 4]), 3, 4, w["teacher_load"])
        if w["spread"]:
            by_subject = defaultdict(list)
            for n in s.lessons.values():
                for g in n["groups"]:
                    by_subject[g, n["subject"]].append(n)
            for ls in by_subject.values():
                count = sum(n["per_week"] for n in ls)
                for day in s.days:
                    vs = [self.x[n["id"], sl] for n in ls for sl in n["slots"] if sl[0] == day]
                    self._excess(sum(vs), math.ceil(count / len(s.days)), min(count, len(vs)), 2 * w["spread"])
        if w["hard_early"]:
            for lid, n in s.lessons.items():
                if s.subjects[n["subject"]].get("hard"):
                    for sl in n["slots"]:
                        late = sl[1] - len(s.grid[n["timing"]][sl[0]]) // 2 + 1
                        if late > 0:
                            self.cost.append(w["hard_early"] * late * self.x[lid, sl])
        if self.cost:
            self.m.minimize(sum(self.cost))
        return bool(self.cost)


def _solve(model, seconds, **params):
    sv = cp_model.CpSolver()
    sv.parameters.max_time_in_seconds = max(1, seconds)
    sv.parameters.num_workers = WORKERS
    for k, v in params.items():
        setattr(sv.parameters, k, v)
    return sv, sv.solve(model)


def _assign_rooms(school, chosen, seconds):
    """Give exact rooms to fixed times. Returns {(lesson, slot): room} or None."""
    m, y, by_room = cp_model.CpModel(), {}, defaultdict(list)
    out, used = {}, {}
    pinned = {(n["id"], sl): r for n, sl, r in school.pins if r}
    for lid, sl in chosen:
        n = school.lessons[lid]
        a, b = n["slots"][sl]
        options = [r for r in n["rooms"] if not school.is_away("room", r, sl[0], a, b)]
        if (lid, sl) in pinned:
            options = [r for r in options if r == pinned[lid, sl]]
        if not n["rooms"]:
            out[lid, sl] = None
            continue
        if not options:
            return None
        for r in options:
            v = y[lid, sl, r] = m.new_bool_var("")
            by_room[r].append((n["weeks"], sl[0], a, b, v))
            if (lid, r) not in used:
                used[lid, r] = m.new_bool_var("")
            m.add_implication(v, used[lid, r])
        m.add_exactly_one(y[lid, sl, r] for r in options)
    for r, ts in by_room.items():
        for day, p in {(t[1], t[2]) for t in ts}:
            for w in "AB":
                m.add(sum(v for wk, d, a, b, v in ts if d == day and a <= p < b and w in wk) <= school.rooms[r].get("holds", 1))
    m.minimize(sum(used.values()))  # keep one lesson in one room through the week
    sv, st = _solve(m, seconds)
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    out.update({(lid, sl): r for (lid, sl, r), v in y.items() if sv.value(v)})
    return out


def _slice(school, lessons):
    part = copy.copy(school)
    part.lessons = {n["id"]: n for n in lessons}
    part.together = {k: [n for n in ls if n["id"] in part.lessons] for k, ls in school.together.items()}
    part.together = {k: ls for k, ls in part.together.items() if ls}
    part.pins = [p for p in school.pins if p[0]["id"] in part.lessons]
    return part


def _slices(school):
    """Small groups of lessons that often clash by themselves: one room list, one teacher, one class."""
    groups = defaultdict(list)
    for n in school.lessons.values():
        if n["rooms"]:
            groups[f"lessons in {', '.join(n['rooms'][:4])}"].append(n)
        for t in n["teachers"]:
            groups[f"lessons of teacher {t}"].append(n)
        for c in {c for c, _ in n["groups"]}:
            groups[f"lessons of class {c}"].append(n)
    return groups.items()


def _core(school, joint, end):
    """Rules that cannot all hold together, trimmed by switching them off one at a time."""
    model = Model(school, joint=joint, explain=True)

    def core_of(switches, limit):
        model.m.clear_assumptions()
        model.m.add_assumptions(list(switches.values()))
        sv, st = _solve(model.m, limit)
        if st != cp_model.INFEASIBLE:
            return None
        keep = set(sv.sufficient_assumptions_for_infeasibility())
        return {k: v for k, v in switches.items() if v.index in keep}

    core = core_of(model.rules, max(1, (end - time.monotonic()) / 2))
    for rule in list(core or []):
        if time.monotonic() > end:
            break
        if rule in core:
            core = core_of({k: v for k, v in core.items() if k != rule}, 2) or core
    return list(core or [])


def explain(school, joint, seconds=40):
    """Plain sentences naming rules that clash; empty if the cause was not found in time."""
    end = time.monotonic() + seconds
    rules = []
    for name, lessons in _slices(school):
        if time.monotonic() > end - seconds / 2:
            break
        part = _slice(school, lessons)
        if _solve(Model(part, joint).m, 2)[1] == cp_model.INFEASIBLE:
            rules = _core(part, joint, end)
            if not rules:
                rules = [f"the {name} do not all fit in the week with the other rules set for them"]
            break
    else:
        rules = _core(school, joint, end)
    needs = sorted(r for r in rules if r.endswith(NEEDS))
    rest = sorted(r for r in rules if not r.endswith(NEEDS))
    if len(needs) > 6:
        needs = needs[:5] + [f"and {len(needs) - 5} more lessons like these"]
    return rest + needs


def generate(data, seconds=120):
    """Returns {"status": "ok"|"impossible"|"timeout", ...}. Raises InputError for bad input."""
    began = time.monotonic()
    school = School(data)
    if not school.lessons:
        return {"status": "ok", "entries": [], "seconds": 0}

    def left():
        return seconds - (time.monotonic() - began)

    for joint in (False, True):
        model = Model(school, joint)
        sv, st = _solve(model.m, left())
        if st == cp_model.INFEASIBLE:
            return {"status": "impossible", "rules": explain(school, joint)}
        if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return {"status": "timeout"}

        def pick(sv):
            chosen = [k for k, v in model.x.items() if sv.value(v)]
            if joint:
                rooms = {(l, sl): r for (l, sl, r), v in model.y.items() if sv.value(v)}
                for l, sl in chosen:
                    rooms.setdefault((l, sl), (school.lessons[l]["rooms"] or [None])[0])
                return rooms
            return _assign_rooms(school, chosen, min(20, max(5, left())))

        first = pick(sv)
        if first is None:
            continue  # times fit but exact rooms do not: solve both together
        first_at = time.monotonic() - began
        best, cost = first, None
        if left() > 2:
            hints = [(v, sv.value(v)) for v in (*model.x.values(), *model.y.values())]
            if model.add_preferences():
                for v, value in hints:
                    model.m.add_hint(v, value)
                sv2, st2 = _solve(model.m, left() - 1)
                if st2 in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                    best = pick(sv2) or first
                    cost = [sv2.objective_value, sv2.best_objective_bound]
        entries = [{"lesson": l, "day": sl[0], "period": sl[1], "room": r} for (l, sl), r in best.items()]
        issues = check(school, entries)
        if issues:
            raise RuntimeError(f"The checker rejected the solver's timetable: {issues[:3]}")
        return {"status": "ok", "entries": entries, "seconds": round(time.monotonic() - began, 1),
                "first_seconds": round(first_at, 1), "cost": cost}
    return {"status": "timeout"}
