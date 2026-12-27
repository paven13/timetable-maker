"""Turns an attached file into text the language model can read.

A timetable grid is counted here ("Maths / Ravi": 6 a week), because a small model miscounts grids.
"""
import base64
import io
import re
from collections import Counter

import pdfplumber
from openpyxl import load_workbook

from core import WEEK, InputError, clock
from excel import SHEETS, _text, xlsx_to_data

PART = 5000  # characters the model reads well in one go
MAX_PARTS = 40
BREAK = re.compile(r"\b(lunch|break|recess|interval|assembly|prayer)\b", re.I)
RANGE = re.compile(r"(\d{1,2})[:.](\d{2})\s*(?:[ap]\.?m\.?)?\s*(?:-|–|—|to)\s*(\d{1,2})[:.](\d{2})", re.I)


def _day(text):
    m = re.match(r"\s*(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?\s*$", text, re.I)
    return m and m[1].capitalize()


def _clocks(labels):
    """'8:30-9:15' labels as minutes, with afternoon hours such as 1:15 moved past noon."""
    out, last = [], 0
    for text in labels:
        m = RANGE.search(text)
        if not m:
            return []
        pair = []
        for h, mm in ((m[1], m[2]), (m[3], m[4])):
            t = int(h) * 60 + int(mm)
            if t < last:
                t += 720
            last = t
            pair.append(t)
        out.append(pair)
    return out


def _day_line(labels, pauses):
    """The daily schedule in words, from the time labels of a grid. Pauses are the labels that are breaks."""
    known = [x for x in labels if RANGE.search(x)]
    times = _clocks(known)
    teach = [t for t, x in zip(times, known) if x not in pauses]
    if len(teach) < 3 or any(b <= a or b > 1439 for a, b in times):
        return ""
    gaps = [f"break from {clock(b)} for {c - b} minutes" for (_, b), (c, _) in zip(teach, teach[1:]) if c > b]
    return f"The day: {clock(teach[0][0])} to {clock(teach[-1][1])}, {len(teach)} periods" + "".join(f", {g}" for g in gaps) + ".\n"


def _grid(rows):
    """Count the lessons of a day-by-period grid. Cells are (text, id); a merged cell keeps one id. None if it is no grid."""
    head = next((i for i, r in enumerate(rows[:6]) if len({_day(t) for t, _ in r} - {None}) >= 3), None)
    if head is None:
        rows = [list(r) for r in zip(*rows)]  # days down the side: turn the table round
        head = next((i for i, r in enumerate(rows[:3]) if len({_day(t) for t, _ in r} - {None}) >= 3), None)
        if head is None:
            return None
    cols = [i for i, (t, _) in enumerate(rows[head]) if _day(t)]
    side = [i for i in range(cols[0])]
    body = rows[head + 1:]
    label = lambda r: " ".join(dict.fromkeys(r[i][0] for i in side if r[i][0]))
    said = lambda r: {r[c][0] for c in cols} - {""}
    breaks = [r for r in body if BREAK.search(label(r)) or said(r) and all(BREAK.search(t) for t in said(r))]
    count = Counter()
    for c in cols:
        seen = Counter((r[c][1], r[c][0]) for r in body if r not in breaks and r[c][0] and not BREAK.search(r[c][0]))
        for (_, text), length in seen.items():
            count[re.sub(r"\s*\n\s*", " / ", text), length] += 1
    if not count:
        return None
    title = " ".join(dict.fromkeys(t for r in rows[:head] for t, _ in r if t and not _day(t) and not RANGE.search(t)))
    days = [_day(rows[head][c][0]) for c in cols]
    return (f"Timetable grid{' of ' + title if title else ''}. Days: {', '.join(w for w in WEEK if w in days)}. {_day_line([label(r) for r in body], [label(r) for r in breaks])}"
            + "\n".join(f'- "{t}": {n} times a week, {k} period{"s" * (k > 1)} each' for (t, k), n in count.items()))


def _table(rows):
    rows = [r for r in rows if any(t for t, _ in r)]
    if not rows:
        return ""
    return _grid(rows) or "\n".join(" | ".join(re.sub(r"\s*\n\s*", " / ", t) for t, _ in r) for r in rows)


def copied(text):
    """A page the model copied from a picture: its markdown tables are counted like any other table."""
    out, rows = [], []
    for i, line in enumerate([*text.replace("```", "").split("\n"), ""]):
        if line.strip().startswith("|"):
            cells = [re.sub(r"\s*<br\s*/?>\s*", "\n", c).strip(" *") for c in line.strip().strip("|").split("|")]
            if not all(re.fullmatch(r"\s*:?-+:?\s*", c) for c in cells):
                rows.append([(c, (i, k)) for k, c in enumerate(cells)])
            continue
        if rows:
            wide = max(map(len, rows))
            out.append(_table([r + [("", None)] * (wide - len(r)) for r in rows]))
            rows = []
        out.append(line.strip("#* "))
    return "\n".join(x for x in out if x)


def _xlsx(content):
    try:
        wb = load_workbook(io.BytesIO(content), data_only=True)
    except Exception:  # openpyxl raises many different errors for a damaged or foreign file
        raise InputError(["I could not open this Excel file. Save it again as .xlsx and attach it once more."])
    if all(s in wb.sheetnames for s in SHEETS):
        return {"data": xlsx_to_data(content)}
    blocks = []
    for ws in wb.worksheets:
        if ws.sheet_state != "visible" or ws.max_row * ws.max_column > 200_000:
            continue
        merged = {(r, c): (m.min_row, m.min_col) for m in ws.merged_cells.ranges for r in range(m.min_row, m.max_row + 1) for c in range(m.min_col, m.max_col + 1)}
        rows = []
        for r in range(1, ws.max_row + 2):  # one extra empty row closes the last block
            line = []
            for c in range(1, ws.max_column + 1):
                at = merged.get((r, c), (r, c))
                line.append((_text(ws.cell(*at).value), at))
            if any(t for t, _ in line):
                rows.append(line)
            elif rows:
                # A lone title line belongs to the table below it.
                if len(rows) == 1 and len({t for t, _ in rows[0] if t}) == 1:
                    continue
                blocks.append(f"Sheet {ws.title}\n{_table(rows)}")
                rows = []
        if rows:
            blocks.append(f"Sheet {ws.title}\n{_table(rows)}")
    return blocks


def _pdf_table(page, table):
    """The table as a full grid: a merged cell fills every place it covers."""
    cells = [c for c in table.cells if c]
    xs, ys = sorted({round(x) for c in cells for x in (c[0], c[2])}), sorted({round(y) for c in cells for y in (c[1], c[3])})
    texts = [(page.crop(c).extract_text() or "").strip() for c in cells]
    rows = []
    for a, b in zip(ys, ys[1:]):
        line = []
        for l, r in zip(xs, xs[1:]):
            i = next((i for i, c in enumerate(cells) if c[0] <= (l + r) / 2 <= c[2] and c[1] <= (a + b) / 2 <= c[3]), None)
            line.append(("", None) if i is None else (texts[i], i))
        rows.append(line)
    return _table(rows)


def _pdf(content):
    blocks = []
    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            if len(pdf.pages) > MAX_PARTS:
                raise InputError([f"This PDF has {len(pdf.pages)} pages. Attach at most {MAX_PARTS} pages at a time."])
            for page in pdf.pages:
                if len((page.extract_text() or "").strip()) < 20:  # a scan: the model looks at the picture
                    if page.images:
                        out = io.BytesIO()
                        page.to_image(resolution=130).original.convert("RGB").save(out, "JPEG", quality=85)
                        blocks.append({"image": base64.b64encode(out.getvalue()).decode()})
                    continue
                tables = page.find_tables()
                inside = lambda o: any(t.bbox[0] <= (o["x0"] + o["x1"]) / 2 <= t.bbox[2] and t.bbox[1] <= (o["top"] + o["bottom"]) / 2 <= t.bbox[3] for t in tables)
                loose = page.filter(lambda o: o["object_type"] != "char" or not inside(o)).extract_text() or ""
                blocks.append("\n".join(x for x in (loose, *(_pdf_table(page, t) for t in tables)) if x))
    except InputError:
        raise
    except Exception:  # damaged and password-protected files fail in many ways
        raise InputError(["I could not open this PDF. If it has a password, save a copy without one."])
    return blocks


def read(content):
    """{'data': school} for this program's own workbook, else {'parts': [{'text'} or {'image'}]}."""
    if content[:5] == b"%PDF-":
        blocks = _pdf(content)
    elif content[:2] == b"PK":
        blocks = _xlsx(content)
        if isinstance(blocks, dict):
            return blocks
    elif content[:3] == b"\xff\xd8\xff" or content[:8] == b"\x89PNG\r\n\x1a\n":
        blocks = [{"image": base64.b64encode(content).decode()}]
    elif content[:4] == b"\xd0\xcf\x11\xe0":
        raise InputError(["This is an old Office file. Open it, save it as .xlsx or PDF, and attach that."])
    else:
        try:
            blocks = [content.decode("utf-8-sig")]
        except UnicodeDecodeError:
            raise InputError(["I can read Excel (.xlsx), PDF, text and photo files. This file is something else."])
    parts, text = [], ""
    for b in [*blocks, None]:
        if isinstance(b, str):
            head = b.split("\n", 1)[0]
            pieces, now = [], ""
            for line in b.split("\n"):
                line = line[:PART]
                if len(now) + len(line) > PART:
                    pieces, now = [*pieces, now], head + "\n"
                now += line + "\n"
            for p in [*pieces, now]:
                if text and len(text) + len(p) > PART:
                    parts, text = [*parts, {"text": text}], ""
                text += p + "\n" if p.strip() else ""
            continue
        if text:
            parts, text = [*parts, {"text": text}], ""
        if b:
            parts.append(b)
    if not parts:
        raise InputError(["I found nothing to read in this file."])
    if len(parts) > MAX_PARTS:
        raise InputError(["This file is too long to read in one go. Attach a smaller part of it."])
    return {"parts": parts}
