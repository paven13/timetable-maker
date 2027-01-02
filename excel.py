"""Excel in and out. The input workbook doubles as the template."""
import datetime
import io
import re
from collections import defaultdict

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from core import PREFERENCES, InputError, School, clock, twelve

SHEETS = {
    "School": ["Setting", "Value"],
    "Timings": ["Timing", "Day (blank = every day)", "Start", "End", "Break"],
    "Subjects": ["Subject", "Hard"],
    "Teachers": ["Teacher", "Not available", "Most periods a day"],
    "Rooms": ["Room", "Type", "Lessons at once", "Not available"],
    "Classes": ["Class", "Timing", "Home room", "Splits", "Not available", "Class teacher", "Takes 1st period on"],
    "Lessons": ["Subject", "Teachers", "Classes", "Times per week", "Periods each", "Room", "Weeks", "Same time group", "Only days", "Only periods (-1 = last)", "Most times a day"],
}
BOLD, WRAP = Font(bold=True), Alignment(wrap_text=True, vertical="top")
HEAD = PatternFill("solid", fgColor="DCE9E3")
BOX = Border(*[Side(style="thin", color="B5C4BD")] * 4)


def _put(ws, row, col, value):
    c = ws.cell(row, col, value)
    if isinstance(value, str):
        c.data_type = "s"  # text starting with "=" must never run as a formula
    return c


def _bytes(wb):
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def data_to_xlsx(d):
    rows = {k: [] for k in SHEETS}
    rows["School"] = [["Name", d.get("name", "")], ["Days", ", ".join(d.get("days", []))]]
    rows["School"] += [[k, (d.get("preferences") or {}).get(k, v)] for k, v in PREFERENCES.items()]
    rows["School"] += [["One lab a day", "Any long lesson" if d["one_lab_a_day"] == "session" else "Yes"]] if d.get("one_lab_a_day") else []
    rows["School"] += [["Sessions may run over short breaks", "Yes"]] if d.get("sessions_cross_short_breaks") else []
    rows["School"] += [["Most periods in a row", d["max_in_a_row"]]] if d.get("max_in_a_row") else []
    rows["School"] += [[f"{k.capitalize()} can start in period", ", ".join(map(str, v))] for k, v in (d.get("block_starts") or {}).items()]
    for t in d.get("timings", []):
        for day, ps in [("", t.get("periods", [])), *(t.get("exceptions") or {}).items()]:
            rows["Timings"] += [[t["name"], day, p["start"], p["end"], "Yes" if p.get("break") else ""] for p in ps] or [[t["name"], day, "", "", ""]]
    rows["Subjects"] = [[s["name"], "Yes" if s.get("hard") else ""] for s in d.get("subjects", [])]
    rows["Teachers"] = [[t["name"], t.get("unavailable", ""), t.get("max_per_day") or ""] for t in d.get("teachers", [])]
    rows["Rooms"] = [[r["name"], r.get("type", ""), r.get("holds", 1), r.get("unavailable", "")] for r in d.get("rooms", [])]
    rows["Classes"] = [[c["name"], c.get("timing", ""), c.get("home_room", ""), " | ".join(", ".join(s) for s in c.get("splits") or []),
                        c.get("unavailable", ""), c.get("class_teacher", ""), ", ".join(c.get("class_teacher_days") or [])] for c in d.get("classes", [])]
    rows["Lessons"] = [[n.get("subject", ""), ", ".join(n.get("teachers", [])), ", ".join(n.get("groups", [])), n.get("per_week", 1),
                        n.get("length", 1), n.get("room", ""), n.get("weeks", "Every"), n.get("together", ""), ", ".join(n.get("days") or []),
                        ", ".join(map(str, n.get("periods") or [])), n.get("max_per_day") or ""] for n in d.get("lessons", [])]
    wb = Workbook()
    wb.remove(wb.active)
    for name, head in SHEETS.items():
        ws = wb.create_sheet(name)
        for r, row in enumerate([head, *rows[name]], 1):
            for c, v in enumerate(row, 1):
                _put(ws, r, c, v)
        for c in range(1, len(head) + 1):
            ws.cell(1, c).font, ws.cell(1, c).fill = BOLD, HEAD
            ws.column_dimensions[ws.cell(1, c).column_letter].width = 24
        ws.freeze_panes = "A2"
    return _bytes(wb)


def _text(v):
    if v is None:
        return ""
    if isinstance(v, (datetime.time, datetime.datetime)):
        return v.strftime("%H:%M")
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _list(text, sep=","):
    return [x.strip() for x in text.split(sep) if x.strip()]


def xlsx_to_data(content):
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception:  # openpyxl raises many different errors for a damaged or foreign file
        raise InputError(["This is not an Excel .xlsx file. Download the template and fill that in."])
    missing = [s for s in SHEETS if s not in wb.sheetnames]
    if missing:
        raise InputError([f"The workbook has no sheet called {', '.join(missing)}. Download the template and fill that in."])
    problems = []

    def rows(sheet):
        for i, row in enumerate(wb[sheet].iter_rows(min_row=2, values_only=True), 2):
            cells = [_text(v) for v in row[:len(SHEETS[sheet])]]
            cells += [""] * (len(SHEETS[sheet]) - len(cells))
            if any(cells):
                yield i, cells

    def number(sheet, i, text, column, blank=1):
        if not text:
            return blank
        if not re.fullmatch(r"\d{1,3}", text):
            problems.append(f'{sheet} row {i}: {column} "{text}" is not a whole number.')
            return 1
        return int(text)

    yes = lambda t: t.lower() in ("yes", "y", "true", "1", "x")
    settings = {k: v for _, (k, v) in rows("School")}
    d = {"name": settings.get("Name", ""), "days": _list(settings.get("Days", "")),
         "preferences": {k: settings.get(k) or v for k, v in PREFERENCES.items()}, "timings": [], "pins": []}
    if yes(settings.get("One lab a day", "")) or str(settings.get("One lab a day", "")).lower().startswith("any"):
        d["one_lab_a_day"] = "session" if str(settings.get("One lab a day", "")).lower().startswith("any") else True
    if str(settings.get("Sessions may run over short breaks", "")).lower() == "yes":
        d["sessions_cross_short_breaks"] = True
    if str(settings.get("Most periods in a row", "")).isdigit():
        d["max_in_a_row"] = int(settings["Most periods in a row"])
    for kind in ("lab", "project"):
        if starts := [int(x) for x in _list(settings.get(f"{kind.capitalize()} can start in period", "")) if x.isdigit()]:
            d.setdefault("block_starts", {})[kind] = starts
    timings = {}
    for i, (name, day, start, end, brk) in rows("Timings"):
        t = timings.setdefault(name, {"name": name, "periods": [], "exceptions": {}})
        if day and day not in d["days"]:
            problems.append(f'Timings row {i}: day "{day}" is not one of the working days on the School sheet.')
        into = t["exceptions"].setdefault(day, []) if day else t["periods"]
        if start or end:
            into.append({"start": start, "end": end, "break": yes(brk)})
    d["timings"] = list(timings.values())
    d["subjects"] = [{"name": n, "hard": yes(h)} for _, (n, h) in rows("Subjects")]
    d["teachers"] = [{"name": n, "unavailable": u, "max_per_day": number("Teachers", i, m, "Most periods a day", 0)} for i, (n, u, m) in rows("Teachers")]
    d["rooms"] = [{"name": n, "type": t, "holds": number("Rooms", i, h, "Lessons at once"), "unavailable": u} for i, (n, t, h, u) in rows("Rooms")]
    d["classes"] = [{"name": n, "timing": t, "home_room": h, "splits": [_list(x) for x in _list(s, "|")], "unavailable": u, "class_teacher": ct, "class_teacher_days": _list(cd)}
                    for _, (n, t, h, s, u, ct, cd) in rows("Classes")]
    d["lessons"] = [{"id": f"L{i}", "subject": s, "teachers": _list(t), "groups": _list(c), "per_week": number("Lessons", i, w, "Times per week"),
                     "length": number("Lessons", i, p, "Periods each"), "room": r, "weeks": k.capitalize() or "Every", "together": g, "days": _list(ds),
                     "periods": [int(x) if re.fullmatch(r"-?\d{1,3}", x) else 0 for x in _list(ps)], "max_per_day": number("Lessons", i, m, "Most times a day", 0)}
                    for i, (s, t, c, w, p, r, k, g, ds, ps, m) in rows("Lessons")]
    if problems:
        raise InputError(problems)
    return d


def timetable_to_xlsx(d, entries):
    """One sheet each for classes, teachers and rooms, with one grid per name."""
    s = School(d)
    index = {k: defaultdict(list) for k in ("Classes", "Teachers", "Rooms")}
    for e in entries:
        n = s.lessons.get(e["lesson"])
        if not n:
            continue
        rows = s.grid[n["timing"]][e["day"]][e["period"]:e["period"] + n["length"]]
        groups = ", ".join(c + (f" {p}" if p else "") for c, p in n["groups"])
        week = "" if n["weeks"] == "AB" else f"Week {n['weeks']}"
        def add(sheet, name, *parts):
            for a, b, _ in rows:
                index[sheet][name].append((e["day"], a, b, "\n".join(x for x in (n["subject"], *parts, week) if x)))
        for c, p in dict(n["groups"]).items():
            add("Classes", c, p, ", ".join(n["teachers"]), e.get("room"))
        for t in n["teachers"]:
            add("Teachers", t, groups, e.get("room"))
        if e.get("room"):
            add("Rooms", e["room"], groups, ", ".join(n["teachers"]))
    wb = Workbook()
    wb.remove(wb.active)
    for sheet, names in index.items():
        ws = wb.create_sheet(sheet)
        _put(ws, 1, 1, d.get("name") or "Timetable").font = Font(bold=True, size=14)
        r = 3
        ws.column_dimensions["A"].width = 14
        for i in range(len(s.days)):
            ws.column_dimensions[ws.cell(1, i + 2).column_letter].width = 22
        for name in sorted(names):
            _put(ws, r, 1, name).font = Font(bold=True, size=12)
            r += 1
            for c, v in enumerate(["Time", *s.days], 1):
                cell = _put(ws, r, c, v)
                cell.font, cell.fill, cell.border = BOLD, HEAD, BOX
            for a, b in sorted({(x[1], x[2]) for x in names[name]}):
                r += 1
                _put(ws, r, 1, twelve(f"{clock(a)}-{clock(b)}")).border = BOX
                for c, day in enumerate(s.days, 2):
                    cell = _put(ws, r, c, "\n\n".join(x[3] for x in names[name] if x[:3] == (day, a, b)) or None)
                    cell.alignment, cell.border = WRAP, BOX
            r += 2
        ws.page_setup.orientation = "landscape"
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToHeight = 0
    return _bytes(wb)
