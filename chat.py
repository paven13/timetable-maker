"""Turns a typed message into changes to the school data.

The language model only picks facts out of the message. Merging, arithmetic, defaults and
wording happen here in plain code, so the same facts always give the same result.
"""
import copy
import json
import os
import re
import urllib.error
import urllib.request
import uuid
from collections import defaultdict

from digest import LONG, read_long
from wishes import apply_wishes, digits, plain_name, unapplied
from facts import NEEDED, fact_sheet, mentioned, parse_now
from core import CLASSROOM, PREFERENCES, WEEK, InputError, School, clock, periods_text, twelve

URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434") + "/api/chat"
MODEL = os.environ.get("TIMETABLE_MODEL", "qwen3.5:4b")


class ChatError(Exception):
    pass


def _obj(required, **props):
    return {"type": "object", "properties": props, "required": required}


def _arr(item):
    return {"type": "array", "items": item}


STR, INT, BOOL = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
DAY = {"type": "string", "enum": list(WEEK)}
SCHEMA = _obj(
    ["kind", "school_name", "days", "timings", "classes", "rooms", "teachers", "lessons", "electives", "replace", "remove", "show", "not_supported"],
    kind={"type": "string", "enum": ["change", "show", "question", "chat"]},
    school_name=STR,
    start_over=BOOL,
    fill_empty=BOOL,
    fill_with=STR,
    days=_arr(DAY),
    timings=_arr(_obj(["name", "only_days", "start", "end", "periods", "minutes", "breaks"], name=STR, classes=_arr(STR), only_days=_arr(DAY), start=STR, end=STR,
                      periods=INT, minutes=INT, breaks=_arr(_obj(["after_period", "start", "minutes"], after_period=INT, start=STR, minutes=INT)))),
    classes=_arr(_obj(["name", "batches"], name=STR, batches=_arr(STR), home_room=STR)),
    rooms=_arr(_obj(["name", "type"], name=STR, type=STR, lessons_at_once=INT)),
    teachers=_arr(_obj(["name", "unavailable"], name=STR, max_periods_per_day=INT, unavailable=_arr(_obj(["day", "start", "end"], day=DAY, start=STR, end=STR)))),
    lessons=_arr(_obj(["subject", "classes", "combined", "batches", "teachers", "times_per_week", "periods_each"], subject=STR, classes=_arr(STR), combined=BOOL, batches=_arr(STR), teachers=_arr(STR),
                      times_per_week=INT, periods_each=INT, room=STR, only_days=_arr(DAY), only_periods=_arr(INT), max_per_day=INT,
                      week={"type": "string", "enum": ["Every", "A", "B"]}, hard=BOOL)),
    electives=_arr(_obj(["classes", "times_per_week", "periods_each", "choices"], classes=_arr(STR), times_per_week=INT, periods_each=INT,
                        choices=_arr(_obj(["subject", "teacher"], subject=STR, teacher=STR, room=STR)))),
    replace=_arr(_obj(["old", "new"], old=STR, new=STR, subject=STR)),
    remove=_arr(_obj(["kind", "name"], kind={"type": "string", "enum": ["class", "teacher", "room", "subject", "absences"]}, name=STR)),
    preferences=_arr(_obj(["name", "level"], name={"type": "string", "enum": list(PREFERENCES)}, level={"type": "string", "enum": ["Off", "Low", "Medium", "High"]})),
    show=_arr(STR),
    not_supported=_arr(STR),
)

SYSTEM = """You read messages about a school or college timetable and extract the facts as JSON. You never build the timetable yourself; another program does.

Rules:
- kind: "question" when the message asks for information, such as who, when, where, how many, how, why, what about, what if, is it possible, or is it good. Asking whether a change is possible is a question; telling you to make it is a change. "show" when it only asks to see a timetable. "chat" for greetings and anything else that is not about changing the timetable. Otherwise "change", also for polite requests such as "can you give Tom Friday off?". For "question" and "chat" leave every list empty.
- Extract only what the newest message says. Never invent teachers, subjects, rooms or numbers. Leave a list empty, a number 0 and a text "" when it is not said.
- Times are 24-hour HH:MM. "8 to 4" for a day is 08:00 to 16:00. Morning is 00:00-12:00, afternoon is 12:00-23:59.
- school_name: the name of the school or college, only if it is said.
- days: the working days, only if the message states them.
- timings: the daily schedule. periods is how many teaching periods a day, minutes is the length of one. Do not calculate missing values. Put lunch and other breaks in breaks: if a clock time is given, put it in start and leave after_period 0; otherwise use after_period. Use only_days when a schedule is just for some days, such as a short Saturday. Give two timings different names and list their classes when classes follow different schedules; otherwise name it "Main".
- In a college, a section, branch, year or semester group is a class, faculty and lecturers are teachers, and an hour of a subject is a period.
- classes: list every class. "9A to 9C" means 9A, 9B, 9C. batches are its lab batches or language groups.
- rooms: named rooms and labs. type groups rooms that can replace each other, such as "Physics lab". An ordinary room has type "Classroom".
- teachers: absences go in unavailable. "Only comes Monday and Tuesday" means unavailable on the other working days. Use 00:00-23:59 for a whole day. "Comes after 10" and "can't come before 10" are both 00:00-10:00; "leaves at 2" is 14:00-23:59. Use the name "all" for a rule about every teacher.
- lessons: one entry for each subject and teacher. classes lists the classes that each get this lesson separately; use ["all"] for every class. times_per_week is for one class. A lab session is its own subject, such as "Physics lab", with periods_each 2 or more and a room: "lab 3 hours" and "3 hours once a week" are times_per_week 1 and periods_each 3. List batches when batches go separately.
- combined: true only when several classes sit together in one lesson, such as a common lecture. Otherwise false.
- electives: subjects that run at the same time because each student chooses one of them, such as "French or German" or "elective: AI or Cloud". Do not repeat them in lessons.
- only_periods: period numbers a lesson must be in, 1 is the first and -1 is the last. max_per_day: most times a day for one class. hard: true for a difficult subject that should be early.
- replace: one teacher takes over the lessons of another.
- remove: things the message says to delete. kind "absences" clears a teacher's absences.
- show: names of the classes, teachers or rooms whose timetable the message asks to see.
- start_over: true only if the message asks to start a new timetable from nothing.
- "You just said" is your last message. Use it only to understand short replies such as "yes", "ok do it" or "the second one".
- fill_empty: true only if the message tells you to fill the empty or free periods. fill_with: the subject to put there, if one is named.
- not_supported: quote only the requests that fit none of these fields, such as the order of two subjects, exams or dates. Never quote something you already put in a field."""



DOCUMENT = "The user attached a file. Take every class, teacher, subject, room and time from this part of it:\n"


def _example(known, message, said="", **facts):
    empty = {k: [] for k in ("days", "timings", "classes", "rooms", "teachers", "lessons", "electives", "replace", "remove", "show", "not_supported")}
    for k, need in (("timings", "only_days"), ("classes", "batches"), ("teachers", "unavailable"), ("lessons", "batches")):
        for i, x in enumerate(facts.get(k, [])):  # every field the schema requires is shown in the examples
            first = next(iter(x))
            facts[k][i] = {first: x[first], **({"classes": x["classes"]} if "classes" in x else {}), need: [], **({"combined": False} if k == "lessons" else {}), **x}
    return [{"role": "user", "content": f"Known so far: {known}.\n\n{said}Message: {message}"},
            {"role": "assistant", "content": json.dumps({"kind": facts.pop("kind", "change"), "school_name": facts.pop("school_name", ""), **empty, **facts})}]


_KNOWN = "days Mon, Tue, Wed, Thu, Fri; classes 7A, 7B; teachers Tom, Lena; rooms Chem lab; subjects Maths (Tom), Chemistry (Lena); timings Main"
EXAMPLE = [
    *_example("nothing", "This is Hill Top School. Mon to Fri, 8:30 start, 6 periods of 50 min, lunch after 3rd for 40 min. Classes 7A and 7B. Tom teaches maths 5 times a week to both, first two periods only. "
              "Lena does chemistry 3 a week in 7A, plus a double chemistry lab once a week in the chem lab. Tom is away Tuesday afternoon. Give every kid a certificate. Chemistry must not come right before maths.",
              school_name="Hill Top School", days=["Mon", "Tue", "Wed", "Thu", "Fri"],
              timings=[{"name": "Main", "start": "08:30", "end": "", "periods": 6, "minutes": 50, "breaks": [{"after_period": 3, "start": "", "minutes": 40}]}],
              classes=[{"name": "7A"}, {"name": "7B"}],
              rooms=[{"name": "Chem lab", "type": "Chem lab"}],
              teachers=[{"name": "Tom", "unavailable": [{"day": "Tue", "start": "12:00", "end": "23:59"}]}, {"name": "Lena"}],
              lessons=[{"subject": "Maths", "classes": ["7A", "7B"], "teachers": ["Tom"], "times_per_week": 5, "periods_each": 1, "only_periods": [1, 2]},
                       {"subject": "Chemistry", "classes": ["7A"], "teachers": ["Lena"], "times_per_week": 3, "periods_each": 1},
                       {"subject": "Chemistry lab", "classes": ["7A"], "teachers": ["Lena"], "times_per_week": 1, "periods_each": 2, "room": "Chem lab"}],
              not_supported=["Give every kid a certificate", "Chemistry must not come right before maths"]),
    *_example("nothing", "college timings 10am to 4pm, 6 periods, break 30 min after 3rd. sections ME-1, ME-2 with batches P and Q. Thermo by Dr Shah 3 hrs, thermo lab 3 hours for each batch in heat lab. dr shah not available friday",
              timings=[{"name": "Main", "start": "10:00", "end": "16:00", "periods": 6, "minutes": 0, "breaks": [{"after_period": 3, "start": "", "minutes": 30}]}],
              classes=[{"name": "ME-1", "batches": ["P", "Q"]}, {"name": "ME-2", "batches": ["P", "Q"]}],
              rooms=[{"name": "Heat lab", "type": "Heat lab"}],
              teachers=[{"name": "Dr Shah", "unavailable": [{"day": "Fri", "start": "00:00", "end": "23:59"}]}],
              lessons=[{"subject": "Thermo", "classes": ["ME-1", "ME-2"], "teachers": ["Dr Shah"], "times_per_week": 3, "periods_each": 1},
                       {"subject": "Thermo lab", "classes": ["ME-1", "ME-2"], "batches": ["P", "Q"], "teachers": ["Dr Shah"], "times_per_week": 1, "periods_each": 3, "room": "Heat lab"}]),
    *_example("nothing", DOCUMENT + "Timetable grid of Class 5C. Days: Mon, Tue, Wed, Thu, Fri. The day: 08:00 to 13:00, 6 periods, break from 10:15 for 15 minutes.\n"
              '- "Art / Mr Lee": 2 times a week, 1 period each\n- "Computer / Ms Noor / Lab 2": 1 times a week, 2 periods each', days=["Mon", "Tue", "Wed", "Thu", "Fri"],
              timings=[{"name": "Main", "start": "08:00", "end": "13:00", "periods": 6, "minutes": 0, "breaks": [{"after_period": 0, "start": "10:15", "minutes": 15}]}],
              classes=[{"name": "5C"}], rooms=[{"name": "Lab 2", "type": "Computer lab"}], teachers=[{"name": "Mr Lee"}, {"name": "Ms Noor"}],
              lessons=[{"subject": "Art", "classes": ["5C"], "teachers": ["Mr Lee"], "times_per_week": 2, "periods_each": 1},
                       {"subject": "Computer", "classes": ["5C"], "teachers": ["Ms Noor"], "times_per_week": 1, "periods_each": 2, "room": "Lab 2"}]),
    *_example("nothing", "Branches CIVIL-1 and CIVIL-2. All of them attend Ethics together with Dr Bose, 2 hours. Open elective 3 hours: GIS by Mr Das or Survey by Ms Roy in the survey room",
              classes=[{"name": "CIVIL-1"}, {"name": "CIVIL-2"}], rooms=[{"name": "Survey room", "type": "Classroom"}], teachers=[{"name": "Dr Bose"}, {"name": "Mr Das"}, {"name": "Ms Roy"}],
              lessons=[{"subject": "Ethics", "classes": ["CIVIL-1", "CIVIL-2"], "combined": True, "teachers": ["Dr Bose"], "times_per_week": 2, "periods_each": 1}],
              electives=[{"classes": ["CIVIL-1", "CIVIL-2"], "times_per_week": 3, "periods_each": 1,
                          "choices": [{"subject": "GIS", "teacher": "Mr Das", "room": ""}, {"subject": "Survey", "teacher": "Ms Roy", "room": "Survey room"}]}]),
    *_example(_KNOWN, "when is Tom free?", kind="question"),
    *_example(_KNOWN, "Lena comes after 11 on thursdays, Tom can't come before 9:30 on wed and must leave by 2 on fridays, nobody should teach more than 4 periods a day, and on saturday we work only till 1",
              timings=[{"name": "Main", "only_days": ["Sat"], "start": "", "end": "13:00", "periods": 0, "minutes": 0, "breaks": []}],
              teachers=[{"name": "Lena", "unavailable": [{"day": "Thu", "start": "00:00", "end": "11:00"}]},
                        {"name": "Tom", "unavailable": [{"day": "Wed", "start": "00:00", "end": "09:30"}, {"day": "Fri", "start": "14:00", "end": "23:59"}]}, {"name": "all", "max_periods_per_day": 4}]),
    *_example(_KNOWN, "Tom is leaving, Nina will take his maths. make chemistry 4 a week and show 7A", replace=[{"old": "Tom", "new": "Nina", "subject": "Maths"}],
              lessons=[{"subject": "Chemistry", "classes": ["all"], "teachers": [], "times_per_week": 4, "periods_each": 0}], show=["7A"]),
    *_example(_KNOWN, "fill the free periods with Reading", fill_empty=True, fill_with="Reading"),
    *_example(_KNOWN, "one more class 7C, same maths and chemistry as the others", classes=[{"name": "7C"}],
              lessons=[{"subject": "Maths", "classes": ["7C"], "teachers": ["Tom"], "times_per_week": 0, "periods_each": 0},
                       {"subject": "Chemistry", "classes": ["7C"], "teachers": ["Lena"], "times_per_week": 0, "periods_each": 0}]),
    *_example(_KNOWN, "yes please", said="You just said: Each class has 6 empty periods a week. Shall I fill them?\n\n", fill_empty=True),
    *_example(_KNOWN, "if Tom is absent on monday who can take those classes", kind="question"),
    *_example(_KNOWN, "can we fit one more maths class for 7A on friday?", kind="question"),
    *_example(_KNOWN, "show me Lena", kind="show", show=["Lena"]),
    *_example(_KNOWN, "good morning, who are you", kind="chat"),
]


def known(d):
    """What the model needs to match names: a short list, never the whole data."""
    if not d.get("lessons") and not d.get("classes"):
        return "nothing"
    subjects = defaultdict(set)
    for n in d["lessons"]:
        subjects[n["subject"]].update(n["teachers"])
    return "; ".join([
        "days " + ", ".join(d["days"]),
        "classes " + ", ".join(c["name"] for c in d["classes"]),
        "teachers " + ", ".join(t["name"] for t in d["teachers"]),
        "rooms " + ", ".join(r["name"] for r in d["rooms"]),
        "subjects " + ", ".join(f"{s} ({', '.join(sorted(t)) or 'no teacher'})" for s, t in subjects.items()),
        "timings " + ", ".join(t["name"] for t in d["timings"])])


def _call(messages, **extra):
    body = {"model": MODEL, "stream": False, "think": False, "keep_alive": "30m", **extra,
            "options": {"temperature": 0, "num_ctx": 16384, "num_predict": 8192},
            "messages": messages}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            out = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise ChatError(f"The language model {MODEL} is not downloaded yet. Run: ollama pull {MODEL}")
        raise ChatError(f"The language model stopped with error {e.code}. Try again, or send a shorter message.")
    except OSError:
        raise ChatError("The language model is not running. Open Ollama from the Start menu, then send the message again.")
    if out.get("done_reason") == "length":
        raise ChatError("That message is too long to read in one go. Send it in parts, for example a few classes at a time.")
    return (out.get("message") or {}).get("content") or ""


def read_picture(image):
    from reader import copied
    return copied(_call([{"role": "user", "images": [image], "content": "Copy all text on this page exactly. Write every table as a markdown table with one row per line, the same number of cells in each row, "
                          "and <br> between lines inside a cell. Leave an empty cell empty. If one cell covers several columns, repeat its text in each of them. Write headings above the table. Add nothing else."}]))


def _long(message, data):
    def call(system, shots, text, schema):
        try:
            return json.loads(_call([{"role": "system", "content": system}, *shots, {"role": "user", "content": text}], format=schema))
        except ValueError:
            raise ChatError("The language model gave an answer I could not read. Send the message again, or in two parts.")
    empty = {"start_over": False, "teachers": [], "lessons": [], "electives": [], "replace": [], "remove": [], "show": [], "not_supported": []}
    return read_long(message, call, data, lambda u: apply({} if u["timings"] and u["classes"] else data, {**empty, **u})[0])


def describes(message):
    """A long text with numbers in it that sets up a timetable, not a question or one change."""
    return len(message) >= LONG and len(re.findall(r"\d", message)) >= 4 and not message.rstrip().endswith("?")


def ask_model(message, data, said=""):
    if not message.startswith(DOCUMENT) and describes(message):
        return _long(message, data)
    said = f"You just said: {said[-300:]}\n\n" if said else ""
    text = _call([{"role": "system", "content": SYSTEM}, *EXAMPLE,
                  {"role": "user", "content": f"Known so far: {known(data)}.\n\n{said}Message: {message}"}], format=SCHEMA)
    try:
        return json.loads(text)
    except ValueError:
        raise ChatError("The language model gave an answer I could not read. Say it again in different words.")


# ---- merging ---------------------------------------------------------------------------------

def _key(name):
    return re.sub(r"^(mr|mrs|ms|miss|dr|prof|professor|class|grade)\b\.?\s*", "", name.strip().lower()).replace(" ", "") or name.strip().lower()


def _find(items, name):
    return next((x for x in items if _key(x["name"]) == _key(name)), None)


def _tidy(name):
    return re.sub(r"[,:|;]+", " ", str(name)).strip()


def _time(text):
    """'8', '8:30', '1:15 pm' -> minutes, or None."""
    m = re.fullmatch(r"\s*(\d{1,2})(?:[:.](\d{2}))?\s*([ap])?\.?m?\.?\s*", str(text or "").lower())
    if not m or int(m[1]) > 24 or int(m[2] or 0) > 59:
        return None
    hour = int(m[1]) % 12 + (12 if m[3] == "p" else 0) if m[3] else int(m[1])
    return min(hour * 60 + int(m[2] or 0), 1439)


def _around_breaks(start, end, count, breaks):
    """Keep every stated clock time exact by letting periods before and after a break differ by a few minutes."""
    inner = {b["after"]: b["minutes"] for b in breaks if not b["start"] and 0 < b["after"] < count}
    if len(inner) < sum(not b["start"] for b in breaks):
        return None
    breaks = sorted((b for b in breaks if b["start"]), key=lambda b: b["start"])
    edges = [start, *[x for b in breaks for x in (b["start"], b["start"] + b["minutes"])], end]
    if not breaks or edges != sorted(edges) or count < len(breaks) + 1:
        return None
    parts = list(zip(edges[::2], edges[1::2]))
    share = [1] * len(parts)
    for _ in range(count - len(parts)):  # give each next period to the part whose periods are longest
        i = max(range(len(parts)), key=lambda i: (parts[i][1] - parts[i][0]) / share[i])
        share[i] += 1
    rows = []
    for (a, b), n, pause in zip(parts, share, [*breaks, None]):
        done = sum(not r["break"] for r in rows)
        rests = [inner.get(done + i + 1, 0) for i in range(n - 1)] + [0]
        if n < 1 or inner.get(done + n) and pause or (b - a - sum(rests)) // n < 5:
            return None
        cuts = [(b - a - sum(rests)) * i // n for i in range(n + 1)]
        t = a
        for x, y, gap in zip(cuts, cuts[1:], rests):
            rows.append({"start": clock(t), "end": clock(t + y - x), "break": False})
            t += y - x
            if gap:
                rows.append({"start": clock(t), "end": clock(t + gap), "break": True})
                t += gap
        if pause:
            rows.append({"start": clock(b), "end": clock(b + pause["minutes"]), "break": True})
    return rows


def lay_out(spec, base=None):
    """Turn what was said about a day into exact periods. Returns (rows, sentence or None)."""
    start, end = spec.get("start"), spec.get("end")
    count, minutes, breaks, note = spec.get("periods"), spec.get("minutes"), spec.get("breaks") or [], None
    start = 9 * 60 if start is None else start
    fixed = _around_breaks(start, end, count, breaks) if end and count and not minutes else None
    if fixed:
        return fixed, None
    rest = sum(b["minutes"] for b in breaks)
    if not minutes and end and count:
        minutes = (end - start - rest) // count
    if not minutes:
        minutes = base or 45
    if not count:
        count = max(1, (end - start - rest) // minutes) if end else 7
    spare = (end - start - rest) - minutes * count if end and not spec.get("minutes") else 0  # odd minutes go to the first periods
    spare = spare if 0 < spare < count else 0
    minutes, count = max(5, min(minutes, 300)), max(1, min(count, 30))
    # A break given by the clock goes after the period that ends nearest to it.
    after, passed, asked = defaultdict(int), 0, {}
    for b in sorted(breaks, key=lambda b: (b["start"] or 0, b["after"] or 0)):
        n = b["after"] or (round((b["start"] - start - passed) / minutes) if b["start"] else count // 2)
        if 1 <= n < count:
            after[n] += b["minutes"]
            asked[n] = b["start"]
        passed += b["minutes"]
    rows, t = [], start
    for i in range(1, count + 1):
        rows.append({"start": clock(t), "end": clock(t + minutes + (i <= spare)), "break": False})
        t += minutes + (i <= spare)
        if after[i]:
            if asked[i] and asked[i] != t:
                note = f"With {minutes}-minute periods the break falls at {clock(t)}, not {clock(asked[i])}. Give the day's end time instead of the period length to keep it exact."
            rows.append({"start": clock(t), "end": clock(t + after[i]), "break": True})
            t += after[i]
    if t > 1439:
        return None, f"{count} periods of {minutes} minutes from {clock(start)} run past midnight, so I kept the old timing."
    if end and spec.get("minutes") and spec.get("periods") and t != end:
        note = f"{count} periods of {minutes} minutes with those breaks end at {clock(t)}, not {clock(end)}. I used {clock(t)}."
    return rows, note


def blank():
    return {"name": "", "logo": "", "days": [], "timings": [], "subjects": [], "teachers": [], "rooms": [], "classes": [], "lessons": [],
            "preferences": dict(PREFERENCES), "pins": []}


def apply(data, u, entries=None, text=""):
    """Merge extracted facts into the data. Returns (data, notes) with notes = {understood, assumed, problems}."""
    d = blank() if u.get("start_over") else {**blank(), **copy.deepcopy(data)}
    said, assumed, problems = [], [], []

    def lst(o, k):
        return [x for x in (o.get(k) or []) if x]

    def ensure(kind, name, **extra):
        name = _tidy(name)
        item = _find(d[kind], name)
        if not item and name:
            item = {"name": name, **extra}
            d[kind].append(item)
        return item

    def new_class(name):
        return ensure("classes", name, timing="", home_room="", splits=[], unavailable="")

    def new_teacher(name):
        return ensure("teachers", plain_name(name), unavailable="", max_per_day=0)

    for r in lst(u, "remove"):
        kind = {"class": "classes", "teacher": "teachers", "room": "rooms", "subject": "subjects", "absences": "teachers"}[r["kind"]]
        item = _find(d[kind], plain_name(r["name"]) if kind == "teachers" else r["name"])
        if not item:
            problems.append(f'I found no {r["kind"]} called "{r["name"]}" to remove.')
            continue
        name = item["name"]
        if r["kind"] == "absences":
            item["unavailable"] = ""
            said.append(f"{name} has no absences now.")
            continue
        d[kind].remove(item)
        said.append(f"Removed {r['kind']} {name}.")
        if kind == "classes":
            for n in d["lessons"]:
                n["groups"] = [g for g in n["groups"] if g.split(":")[0] != name]
            d["lessons"] = [n for n in d["lessons"] if n["groups"]]
        elif kind == "teachers":
            hit = [n for n in d["lessons"] if name in n["teachers"]]
            for n in hit:
                n["teachers"].remove(name)
            for c in d["classes"]:
                if c.get("class_teacher") == name:
                    c["class_teacher"], c["class_teacher_days"] = "", []
        elif kind == "subjects":
            d["lessons"] = [n for n in d["lessons"] if n["subject"] != name]
        else:
            for c in d["classes"]:
                c["home_room"] = "" if c.get("home_room") == name else c.get("home_room", "")
            left = {r["name"] for r in d["rooms"]} | {r.get("type") for r in d["rooms"]}
            for n in d["lessons"]:
                n["room"] = n["room"] if n.get("room") in left else ""

    if _tidy(u.get("school_name") or ""):
        d["name"] = _tidy(u["school_name"])[:80]
        said.append(f"Name: {d['name']}.")

    if lst(u, "days") and d["days"] and not set(u["days"]) & set(d["days"]):
        u = {**u, "days": d["days"] + u["days"]}  # "make Saturday a half day" adds a day, it does not end the week
    if lst(u, "days") and set(u["days"]) != set(d["days"]):
        d["days"] = [w for w in WEEK if w in u["days"]]
        said.append("Working days: " + ", ".join(d["days"]) + ".")

    for c in lst(u, "classes"):
        item = new_class(c["name"])
        if not item:
            continue
        batches = [_tidy(b) for b in lst(c, "batches") if _tidy(b)]
        have = {p for s in item["splits"] for p in s}
        if batches and not have & set(batches):
            item["splits"].append(batches)
        elif batches:
            item["splits"] = [list(dict.fromkeys(s + batches)) if set(s) & set(batches) else s for s in item["splits"]]
        if c.get("home_room"):
            item["home_room"] = ensure("rooms", c["home_room"], type=CLASSROOM, holds=1, unavailable="")["name"]
    if lst(u, "classes"):
        said.append("Classes: " + ", ".join(c["name"] + (f" ({', '.join(p for s in c['splits'] for p in s)})" if c["splits"] else "") for c in d["classes"]) + ".")

    for r in lst(u, "rooms"):
        if _key(r.get("type") or CLASSROOM) == _key(CLASSROOM):
            # A lab named again without its kind stays a lab: as a classroom, every ordinary lesson would want it.
            old = _find(d["rooms"], r["name"])
            r = {**r, "type": old["type"] if old else _tidy(r["name"]) if re.search(r"\b(?:lab|labs|laboratory|workshop)\b", r["name"], re.I) else CLASSROOM}
        item = ensure("rooms", r["name"], type=_tidy(r.get("type") or "") or CLASSROOM, holds=1, unavailable="")
        if item:
            if r.get("type"):
                item["type"] = _tidy(r["type"])
            if (r.get("lessons_at_once") or 0) > 0:
                item["holds"] = min(r["lessons_at_once"], 100)
    if lst(u, "rooms"):
        said.append("Rooms: " + ", ".join(r["name"] + (f" (holds {r['holds']})" if r.get("holds", 1) > 1 else "") for r in d["rooms"]) + ".")

    for t in lst(u, "timings"):
        name = _tidy(t.get("name") or "") or "Main"
        item = _find(d["timings"], name) or (d["timings"][0] if len(d["timings"]) == 1 and len(u["timings"]) == 1 and not lst(t, "classes") else None)
        if not item:
            item = {"name": name, "periods": [], "exceptions": {}, "said": {}}
            d["timings"].append(item)
        new = {"start": _time(t.get("start")), "end": _time(t.get("end")), "periods": max(0, t.get("periods") or 0), "minutes": max(0, t.get("minutes") or 0)}
        if new["start"] is not None and new["end"] and new["end"] <= new["start"] and new["end"] < 720:
            new["end"] += 720  # "8 to 4" read as 04:00
        new = {k: v for k, v in new.items() if v}
        breaks = [{"after": max(0, b.get("after_period") or 0), "start": _time(b.get("start")) or 0, "minutes": min(b.get("minutes") or 30, 300)} for b in lst(t, "breaks")]
        base = item.setdefault("said", {})
        if breaks:  # a new short break does not replace lunch, and the other way round
            sizes = {b["minutes"] > 20 for b in breaks}
            new["breaks"] = [b for b in base.get("breaks", []) if (b["minutes"] > 20) not in sizes] + breaks
        size = next((_time(p["end"]) - _time(p["start"]) for p in item["periods"] if not p["break"]), None)
        days = lst(t, "only_days")
        if item["periods"] and not new and not lst(t, "classes"):
            continue
        if days and item["periods"]:
            rows, note = lay_out({"start": base.get("start"), "breaks": [], **({} if new.get("end") else {"periods": base.get("periods")}), **new}, size)
            if rows:
                for day in days:
                    item["exceptions"][day] = rows
                d["days"] = [w for w in WEEK if w in d["days"] or w in days]
        else:
            # The newest of "ends at" and "minutes each" wins when both cannot hold.
            if "end" in new and "minutes" not in new:
                base.pop("minutes", None)
            if "minutes" in new and "end" not in new:
                base.pop("end", None)
            merged = {**base, **new}
            rows, note = lay_out(merged)
            if rows:
                item["said"], item["periods"] = merged, rows
                if days:
                    d["days"] = d["days"] or [w for w in WEEK if w in days]
        if note:
            problems.append(note)
        if rows:
            teach = [p for p in rows if not p["break"]]
            pauses = ", ".join(f"{p['start']}-{p['end']}" for p in rows if p["break"])
            said.append(f"{item['name']} timing{' on ' + ', '.join(days) if days else ''}: {len(teach)} periods, {teach[0]['start']} to {teach[-1]['end']}"
                        + (f", break {pauses}." if pauses else ", no break."))
        for name in lst(t, "classes"):
            if name.lower() == "all":
                for c in d["classes"]:
                    c["timing"] = item["name"]
            elif _tidy(name):
                new_class(name)["timing"] = item["name"]

    for r in lst(u, "replace"):
        old = _find(d["teachers"], plain_name(r["old"]))
        hit = [n for n in d["lessons"] if old and old["name"] in n["teachers"] and (not r.get("subject") or _key(r["subject"]) in _key(n["subject"]))]
        new = new_teacher(r["new"]) if hit else None
        if not new:
            problems.append(f'I found no lessons of "{r["old"]}" to hand over.')
            continue
        for n in hit:
            n["teachers"] = list(dict.fromkeys(new["name"] if t == old["name"] else t for t in n["teachers"]))
        for c in d["classes"]:
            if c.get("class_teacher") == old["name"] and any(c["name"] == g.split(":")[0] for n in hit for g in n["groups"]):
                c["class_teacher"] = new["name"]
        said.append(f"{new['name']} takes over {', '.join(sorted({n['subject'] for n in hit}))} from {old['name']}.")

    everyone = [t for t in lst(u, "teachers") if t["name"].lower() == "all"]
    for t in [x for x in lst(u, "teachers") if x not in everyone] + [{**t, "name": x["name"], "every": True} for t in everyone for x in d["teachers"]]:
        item = new_teacher(t["name"])
        if not item:
            continue
        if (t.get("max_periods_per_day") or 0) > 0:
            item["max_per_day"] = min(t["max_periods_per_day"], 100)
            line = f"{'Every teacher' if t.get('every') else item['name']}: at most {item['max_per_day']} periods a day."
            if line not in said:
                said.append(line)
        away = [x.strip() for x in item.get("unavailable", "").split(";") if x.strip()]
        fresh = []
        for a in lst(t, "unavailable"):
            s, e = _time(a.get("start")), _time(a.get("end"))
            whole = not s and (not e or e >= 1425)
            if not whole and (s is None or not e or e <= s):
                problems.append(f"I could not read the time {item['name']} is away on {a['day']}.")
                continue
            fresh.append(a["day"] if whole else f"{a['day']} {clock(s)}-{clock(e)}")
        fresh = [x for x in dict.fromkeys(fresh) if x not in away]
        if fresh:
            item["unavailable"] = "; ".join(away + fresh)
            said.append(f"{item['name']} is away: {', '.join(fresh)}.")

    counts = []

    def joint(sub, groups, teachers, n, room, week="Every", together=""):
        """One lesson for several classes, or for the students who chose this subject."""
        item = next((x for x in d["lessons"] if x["subject"] == sub and x["groups"] == groups and x["weeks"] == week), None)
        if not item:
            item = {"id": "L" + uuid.uuid4().hex[:12], "subject": sub, "teachers": [], "groups": groups, "per_week": 1, "length": 1, "room": "",
                    "weeks": week, "together": together, "days": [], "periods": [], "max_per_day": 0, "auto": False}
            d["lessons"].append(item)
        item.update({k: v for k, v in (("teachers", teachers), ("room", room), ("days", lst(n, "only_days")), ("periods", lst(n, "only_periods")),
                                       ("per_week", min(max(0, n.get("times_per_week") or 0), 100)), ("length", min(max(0, n.get("periods_each") or 0), 20)),
                                       ("max_per_day", max(0, n.get("max_per_day") or 0)), ("together", together)) if v})
        return item

    for e in lst(u, "electives"):
        choices = [c for c in lst(e, "choices") if _tidy(c.get("subject") or "")]
        now = [n for n in d["lessons"] if n["together"] and (not lst(e, "classes") or {g.split(":")[0] for g in n["groups"]} & set(e["classes"]) or e["classes"] == ["all"])]
        if len(choices) == 1 and len({n["together"] for n in now}) == 1:  # one more choice for the elective there is
            e = {"times_per_week": now[0]["per_week"], "periods_each": now[0]["length"], "classes": [g.split(":")[0] for g in now[0]["groups"]]}
            choices = [{"subject": n["subject"]} for n in now if _key(n["subject"]) != _key(choices[0]["subject"])] + choices
        wanted = [c["name"] for c in d["classes"]] if not lst(e, "classes") or any(c.lower() == "all" for c in e["classes"]) else lst(e, "classes")
        classes = [c for c in map(new_class, dict.fromkeys(wanted)) if c]
        if len(choices) < 2 or not classes:
            problems.append("An elective needs at least two subjects to choose from, and the classes that choose.")
            continue
        subjects = [ensure("subjects", c["subject"], hard=False)["name"] for c in choices]
        for c in classes:
            c["splits"] = [s for s in c["splits"] if not set(s) & set(subjects)] + [subjects]
        d["lessons"] = [n for n in d["lessons"] if n["together"] or n["subject"] not in subjects]
        for c, sub in zip(choices, subjects):
            room = _tidy(c.get("room") or "")
            teacher = new_teacher(c.get("teacher") or "")
            counts.append(joint(sub, [f"{x['name']}:{sub}" for x in classes], [teacher["name"]] if teacher else [], e,
                                ensure("rooms", room, type=CLASSROOM, holds=1, unavailable="")["name"] if room else "", together=" or ".join(subjects)))
    for n in lst(u, "lessons"):
        subject = ensure("subjects", n["subject"], hard=False)
        if not subject:
            continue
        if n.get("hard"):
            subject["hard"] = True
        sub = subject["name"]
        room = _tidy(n.get("room") or "")
        if room:
            by_type = next((r["type"] for r in d["rooms"] if r.get("type") and _key(r["type"]) == _key(room)), None)
            if not by_type and not _find(d["rooms"], room):
                d["rooms"].append({"name": room, "type": room, "holds": 1, "unavailable": ""})
                assumed.append(f"There is one {room}, holding one lesson at a time.")
            room = by_type or _find(d["rooms"], room)["name"]
        wanted = lst(n, "classes")
        existing = [x for x in d["lessons"] if x["subject"] == sub]
        chosen = [x for x in existing if x["together"]]
        if chosen:  # an elective: the model may list it here too, or this changes how often it runs
            if not lst(u, "electives"):
                for x in d["lessons"]:
                    if x["together"] == chosen[0]["together"]:
                        x["per_week"], x["length"] = n.get("times_per_week") or x["per_week"], max(x["length"], n.get("periods_each") or 1)
                for x in chosen:
                    x["teachers"] = [t["name"] for t in map(new_teacher, lst(n, "teachers")) if t] or x["teachers"]
                    x["room"] = room or x["room"]
                counts.extend(chosen)
            continue
        if any(c.lower() == "all" for c in wanted) or (not wanted and not existing):
            wanted = [c["name"] for c in d["classes"]]
        elif not wanted:
            wanted = list(dict.fromkeys(x["groups"][0].split(":")[0] for x in existing))
        teachers = [t["name"] for t in map(new_teacher, lst(n, "teachers")) if t]
        week = n.get("week") or "Every"
        if n.get("combined") and len(wanted) > 1:
            groups = [c["name"] for c in map(new_class, dict.fromkeys(wanted)) if c]
            d["lessons"] = [x for x in d["lessons"] if not (x["subject"] == sub and x["weeks"] == week and x["groups"] != groups and set(x["groups"]) <= set(groups))]
            counts.append(joint(sub, groups, teachers, n, room, week))
            continue
        for name in wanted:
            cls = new_class(name.split(":")[0])
            if not cls:
                continue
            batches = [_tidy(b) for b in lst(n, "batches") if _tidy(b)]
            missing = [b for b in batches if not any(b in s for s in cls["splits"])]
            if missing:
                cls["splits"].append(missing)
            groups = [f"{cls['name']}:{b}" for b in batches]
            if not groups:  # a change to a batch lesson that does not name the batches again
                groups = [x["groups"][0] for x in existing if x["groups"][0].startswith(cls["name"] + ":")] or [cls["name"]]
            for g in groups:
                item = next((x for x in d["lessons"] if x["subject"] == sub and x["groups"] == [g] and x["weeks"] == week), None)
                if not item:
                    item = {"id": "L" + uuid.uuid4().hex[:12], "subject": sub, "teachers": [], "groups": [g], "per_week": 1, "length": 1, "room": "",
                            "weeks": week, "together": "", "days": [], "periods": [], "max_per_day": 0, "auto": True}
                    like = next((x for x in existing if x["weeks"] == week and (":" in x["groups"][0]) == (":" in g)), None)
                    if like:
                        item.update({k: copy.copy(like[k]) for k in ("teachers", "per_week", "length", "room", "days", "periods", "max_per_day", "auto")})
                    d["lessons"].append(item)
                if teachers:
                    item["teachers"] = teachers
                if (n.get("times_per_week") or 0) > 0:
                    item["per_week"], item["auto"] = min(n["times_per_week"], 100), False
                if (n.get("periods_each") or 0) > 1:  # 1 is also what the model writes when nothing was said
                    item["length"] = min(n["periods_each"], 20)
                if room:
                    item["room"] = room
                if lst(n, "only_days"):
                    item["days"] = lst(n, "only_days")
                if lst(n, "only_periods"):
                    item["periods"] = lst(n, "only_periods")
                if (n.get("max_per_day") or 0) > 0:
                    item["max_per_day"] = min(n["max_per_day"], 100)
                counts.append(item)

    for p in lst(u, "preferences"):
        d["preferences"][p["name"]] = p["level"]
        said.append(f"Preference {p['name'].replace('_', ' ')}: {p['level']}.")

    # Whatever the timetable needs but nobody said.
    if d["lessons"] or d["classes"]:
        if not d["days"]:
            d["days"] = list(WEEK[:5])
            assumed.append("Working days are Monday to Friday.")
        if not d["timings"]:
            rows, _ = lay_out({"breaks": [{"after": 4, "start": 0, "minutes": 40}]})
            d["timings"].append({"name": "Main", "periods": rows, "exceptions": {}, "said": {}})
            assumed.append("7 periods of 45 minutes from 09:00, with a 40-minute break after the 4th.")
        for c in d["classes"]:
            if not _find(d["timings"], c.get("timing") or "-"):
                c["timing"] = d["timings"][0]["name"]
    assumed += _fill_counts(d)
    if u.get("fill_empty"):
        _fill_empty(d, _tidy(u.get("fill_with") or ""), said, problems, entries)
    d["pins"] = [p for p in d.get("pins", []) if any(n["id"] == p["lesson"] for n in d["lessons"])]
    touched, wished, guessed, open_points, used = apply_wishes(text, d)
    used = [_key(s) for s in used]
    u["not_supported"] = [x for x in u.get("not_supported") or [] if not any(_key(x) in s or s in _key(x) for s in used)]
    counts = list({id(n): n for n in [*counts, *touched] if n in d["lessons"]}.values())
    said, assumed, problems = said + wished, assumed + guessed, problems + open_points
    problems += [f'I did not count "{x}" as a subject or teacher.' for x in u.get("left_out") or []]
    if len(text) >= LONG:
        shown = [_key(x) for x in u.get("not_supported") or []]
        problems += [f'I may not have applied this rule, please check it: "{s}"' for s in unapplied(text, d, apply_wishes(text, copy.deepcopy(d))[4])
                     if not any(k and (k in _key(s) or _key(s) in k) for k in shown)]
    lines = {}
    for n in counts:
        who = ", ".join(n["teachers"]) or "no teacher"
        extra = [f"{n['length']} periods together" if n["length"] > 1 else "", n["room"], f"week {n['weeks']}" if n["weeks"] != "Every" else "",
                 "only " + ", ".join(n["days"]) if n["days"] else "",
                 "only in " + periods_text(n["periods"]) if n["periods"] else "",
                 f"at most {n['max_per_day']} a day" if n["max_per_day"] else "",
                 f"at the same time as the other choices ({n['together']})" if n["together"] else "", "one combined lesson" if len(n["groups"]) > 1 and not n["together"] else ""]
        text = f"{n['subject']}, {who}, {n['per_week']} a week" + "".join(f", {x}" for x in extra if x)
        lines.setdefault(text, dict()).update({(g.split(":")[0] if n["together"] else g.replace(":", " ")): 1 for g in n["groups"]})
    said += [f"{text}: {', '.join(g)}." for text, g in lines.items()]
    lonely = sorted({n["subject"] for n in counts if not n["teachers"]})
    if lonely:
        problems.append(f"No teacher was given for {', '.join(lonely)}, so I could not check that teacher for overlaps.")
    return d, {k: [twelve(x) for x in v] for k, v in (("understood", said), ("assumed", assumed), ("problems", problems))}


def _once(lessons):
    """Electives that run at the same time take up the time of one lesson."""
    return list({n.get("together") or id(n): n for n in lessons}.values())


def _fill_counts(d):
    """Share the free periods evenly between lessons whose weekly count was never said."""
    open_ = [n for n in d["lessons"] if n.get("auto")]
    if not open_:
        return []
    size = {}
    for t in d["timings"]:
        size[t["name"]] = sum(sum(not p["break"] for p in t["exceptions"].get(day, t["periods"])) for day in d["days"])
    timing = {c["name"]: c["timing"] for c in d["classes"]}
    cls = lambda n: n["groups"][0].split(":")[0]
    def share(lessons, total):
        fixed = sum(n["per_week"] * n["length"] for n in _once(lessons) if not n.get("auto"))
        return max(0, total - fixed) // max(1, sum(n["length"] for n in lessons if n.get("auto")))
    for n in open_:
        whole = size[timing[cls(n)]]
        limits = [share([x for x in d["lessons"] if cls(x) == cls(n)], whole), 2 * len(d["days"])]
        limits += [share([x for x in d["lessons"] if t in x["teachers"]], int(whole * .8)) for t in n["teachers"]]
        if n["length"] > 1:
            limits.append(1)
        n["per_week"] = max(1, min(limits))
    by = defaultdict(set)
    for n in open_:
        by[n["subject"]].add(n["per_week"])
    return ["You did not say how often these happen, so I chose: " + ", ".join(f"{s} {'/'.join(map(str, sorted(c)))} a week" for s, c in by.items()) + "."]


def _free(school, entries=None):
    """Periods a week with no lesson, per class and per teacher (outside absences).

    Counted from the finished timetable if there is one. Before that, batches are assumed to take turns.
    """
    s, classes, teachers = school, {}, {}
    def left(kind, name, timing, lessons):
        size = sum(not s.is_away(kind, name, day, a, b) for day, rows in s.grid[timing].items() for a, b, _ in rows)
        return size - max(sum(n["per_week"] * n["length"] for n in _once(lessons) if w in n["weeks"]) for w in "AB")
    for cls, c in s.classes.items():
        ls = [n for n in s.lessons.values() if any(g == cls for g, _ in n["groups"])]
        if entries and ls:
            busy = {(e["day"], i) for e in entries for n in ls if n["id"] == e["lesson"] for i in range(e["period"], e["period"] + n["length"])}
            classes[cls] = sum((day, i) not in busy and not s.is_away("class", cls, day, a, b)
                               for day, rows in s.grid[c["timing"]].items() for i, (a, b, _) in enumerate(rows))
        else:
            classes[cls] = left("class", cls, c["timing"], ls)
    for t in s.teachers:
        ls = [n for n in s.lessons.values() if t in n["teachers"]]
        if ls:
            teachers[t] = left("teacher", t, ls[0]["timing"], ls)
    return classes, teachers


def _fill_empty(d, subject, said, problems, entries):
    try:
        classes, teachers = _free(School(d), entries)
    except InputError:
        problems.append("I could not fill the empty periods until the other problems are fixed.")
        return
    if subject:
        if not _find(d["subjects"], subject):
            d["subjects"].append({"name": subject, "hard": False})
        subject = _find(d["subjects"], subject)["name"]
    most = 2 * len(d["days"])
    for cls, free in classes.items():
        added = defaultdict(int)
        mine = [n for n in d["lessons"] if n["groups"] == [cls] and n["length"] == 1 and n["weeks"] == "Every" and not n["days"] and not n["periods"]]
        if subject:
            mine = [n for n in mine if n["subject"] == subject]
            if not mine and free > 0:
                n = {"id": "L" + uuid.uuid4().hex[:12], "subject": subject, "teachers": [], "groups": [cls], "per_week": 0, "length": 1, "room": "",
                     "weeks": "Every", "together": "", "days": [], "periods": [], "max_per_day": 0, "auto": False}
                d["lessons"].append(n)
                mine = [n]
        while free > 0:
            # Leave each teacher two spare periods, so a clash-free timetable stays possible.
            can = [n for n in mine if (subject or n["per_week"] < min(most, (n["max_per_day"] or 9) * len(d["days"]))) and all(teachers.get(t, 99) > 2 for t in n["teachers"])]
            if not can:
                break
            n = min(can, key=lambda n: (added[n["subject"]], n["per_week"]))
            n["per_week"] += 1
            n["auto"] = False
            free -= 1
            added[n["subject"]] += 1
            for t in n["teachers"]:
                teachers[t] -= 1
        if added:
            said.append(f"{cls}: filled empty periods with " + ", ".join(f"{k} +{v}" for k, v in added.items()) + ".")
        if free > 0:
            problems.append(f"{cls} still has {free} empty periods a week, because its teachers have no more time. Add a teacher, or say for example: fill the empty periods with Library.")


ANSWER = """You are the timetable assistant of a school or college. You are talking with a teacher, student or office worker who knows nothing about computers. Be warm, clear and brief, like a helpful colleague.

How to answer:
- First the direct answer to exactly what was asked, in one sentence. Begin with Yes or No only when the question can be answered with yes or no; never begin with them for who, what, when, how many, or a few loose words. Then only details that help. For several items, or a whole day, use a short list with "- " lines, in time order. Plain text only.
- The section "Most useful for this question" was looked up for this question: read it first. It is exact. Copy names, days, periods, times and numbers from it. Never count or guess yourself, and never leave out a name or time that belongs to the answer.
- If the answer is not there, say you do not know it and what the user could tell you. If a name is not in the lists, say there is nobody or no class with that name and give the closest ones.
- Say "you" and "your timetable". Write numbers as digits. Never say facts, data, provided, summary, section, system, command or listed. Do not say where you read something.
- Do not end with an offer, unless the user asks about empty periods, options or improvements.
- Never write he, she, his or her for a teacher: repeat the name.
- Answer in the language and script of the user's message.

Which facts answer what:
- For a mere greeting, greet and ask how you can help with the timetable.
- "Can cover", "is available" and "is free" mean the same. For an absent teacher, go lesson by lesson and name the best free teacher for each.
- Why something is so: the special rules, who is not available, who is busy at that time, or that the lessons asked for need fewer periods than the week has. If none of these explains it, say that this is one of several timetables that keep all rules, and the time can be changed.
- Is there an overlap or clash: use the overlap check.
- Is the timetable good: say there are no overlaps if so, then name the real weak points from the numbers: many gaps, the same subject more than once a day, uneven work, empty periods.
- Too much work: give the periods a week and the busiest day, and say that they decide what is too much. Do not judge it yourself, and never call a load normal or high.
- Can a lesson be added or moved: use the times when both are free. If there are none, say so.
- Empty periods: give the weekly number for each class, not the clock times. The choices are, as a short list: more lessons of the subjects there are; one activity in all of them, such as Library, Sports or Study hour; a new subject with its own teacher; a shorter day; or leave them free at the end of the day so students can go home early.
- General questions about planning, such as how many Maths periods are usual: give short, common advice and say that schools differ.

What you can do when the user tells you in this chat, so never say you cannot:
- Make the timetable again after any change: hours, breaks, classes, sections, teachers, days off, subjects, how often a week, labs, batches, electives, combined lectures, rooms, a daily limit for teachers, replacing a teacher. It takes under a minute for a small school.
- Fill empty periods, with a named activity or with more lessons of the current subjects.
- Show the timetable of a class, teacher or room.
How the screen works, for "how do I" questions:
- Print, PDF or Excel: "Print or save" above the timetable. For a PDF choose "Save as PDF" in the print window.
- Move a lesson: drag it to another time, or click it and choose the day, time or room. It then stays there. "Unpin all" lets such lessons move again.
- Undo: "Undo this change" under the last answer. Fewer gaps: "Improve" above the timetable.
- Attach an Excel, PDF or photo: the paper clip next to the message box. Logo: attach the picture and write "this is our logo".
- Keep or share your work: "Save" at the top makes a file, "Open" opens it again, also on another computer. "New" starts an empty timetable. The work is also kept in this browser.
- It is free, needs no login, and everything stays on this computer.
What you cannot do: exam timetables, holidays and dates, attendance, marks, sending messages to teachers, or rules about the order of two subjects. Say so in one sentence and offer the nearest thing you can do.
If the message has nothing to do with the school, the college or the timetable, say kindly in one sentence that you only help with timetables."""


OTHER = re.compile(r"[^\W\d_a-zA-Z]|\b(?:eppo|eppodhu|enna|yaar|yaaru|iruk\w*|kab|kaun|kya|kitn[aei]|hai|evaru|enthu|quien|cuando|cuantos|combien|quand|quel|wer|wann|quanti|quando)\b", re.I)
START = re.compile(r"\b(?:details?|information|inputs?|requirements?|need|required|start|begin)\b|\b(?:make|create|generate|build|prepare|want|give)\b.*\btime ?-?tables?\b", re.I)
YES_NO = re.compile(r"\b(?:is|are|am|was|can|could|do|does|did|will|would|should|has|have|may|any|possible)\b", re.I)


STEPS = (  # what is asked for, in this order, until there is a timetable
    ("timings", "Which days do you work, from when to when, how many periods a day, and when are the breaks?\nFor example: Monday to Friday, 9:00 AM to 4:00 PM, 7 periods, lunch 12:30 to 1:15."),
    ("classes", "What are your classes or sections, and do any of them split into lab batches?\nFor example: IT 2A, IT 2B, IT 3A and IT 3B, each with lab batches B1 and B2."),
    ("lessons", "Who teaches which subject to which class, and how many periods a week? Send one class or one year at a time if there is a lot, or attach your Excel, PDF or photo.\nFor example: Dr Kumar teaches DBMS to IT 2A and IT 2B, 4 a week. DBMS lab is 2 periods together, once a week for each batch, in Lab 1."))
INTAKE = """You are the timetable assistant of a school or college, talking with someone who has just started. There is no timetable yet.
Reply to the user's last message only, in one or two short friendly sentences, in the user's language. Answer it if it is a question. If it tells you something, say what that means for their timetable, using their own numbers and words. If it is a greeting, greet.
Do not ask for anything and do not list what is needed: the next question is added after your reply. Never repeat an earlier reply. Never write he or she.
True about this program: it handles schools and colleges of any kind, tested with 60 classes and 150 teachers. One teacher can have many subjects, classes and labs, and is never booked twice; the same holds for classes, rooms and labs. It can do lab batches, electives, combined lectures, days off and daily limits. Numbers alone are not enough: it needs the names. Large data can be sent in parts, or as an Excel, PDF or photo. It is free, needs no login, and everything stays on this computer. It does not do exam timetables, attendance or marks. If the message has nothing to do with a school, college or timetable, say kindly that you only help with timetables."""


def next_step(data, history=()):
    key, text = next(((k, t) for k, t in STEPS if not data.get(k)), STEPS[-1])
    if any(m.get("role") == "bot" and text.split("\n")[0] in str(m.get("text")) for m in history):
        return {"timings": "When you are ready, start with your working days, hours and breaks.", "classes": "Next, please send me the names of your classes or sections.",
                "lessons": "Next, please send me the subjects with their teachers, classes and periods a week."}[key]
    return ("Let us start. " if key == "timings" else "") + text


def start(question, data, history):
    if not OTHER.search(question) and START.search(question) and len(question.split()) < 20:
        return NEEDED
    past = [{"role": "user" if m["role"] == "you" else "assistant", "content": str(m["text"]).split("\n\n")[0][:300]} for m in history[-4:]]
    how = [x for x in fact_sheet(data, None, question).split(NEEDED)[-1].splitlines() if x]
    text = _call([{"role": "system", "content": INTAKE + ("\nFor this message: " + " ".join(how) if how else "")}, *past, {"role": "user", "content": question}])
    # The small model asks for everything again although it is told not to: one question at a time is enough.
    kept = [x for x in re.split(r"(?<=[.!?;])\s+", text.replace("**", "").strip()) if not re.search(r"\bplease\b|\b(?:send|provide|give|share|tell) (?:me|us|your|the|their)\b|\bI(?:'ll| will) need\b", x, re.I)]
    said = re.sub(r";$", ".", " ".join(kept)) or "All right."
    return said + "\n\n" + next_step(data, history)


def answer(question, data, entries, history=(), now=None):
    if not entries and not data.get("lessons"):
        return start(question, data, history)
    english = question
    if OTHER.search(question):  # the lookups know English words only
        english = _call([{"role": "system", "content": "Translate the message about a school timetable into simple English. Write names of people, subjects and classes in Latin letters, as in this list if they are there: "
                          + ", ".join(x["name"] for k in ("classes", "teachers", "subjects", "rooms") for x in data.get(k, [])) + ". Reply with the translation only."}, {"role": "user", "content": question}]).strip()
    past = [{"role": "user" if m["role"] == "you" else "assistant", "content": str(m["text"])[:600]} for m in history[-4:]]
    asked = [str(m["text"])[:300] for m in history if m["role"] == "you"]
    again = bool(asked) and len(question.split()) < 7 and re.match(r"\s*(?:and|what about|how about)\b", question, re.I)
    if again:  # with the earlier answer in view, the small model repeats it
        past = []
    text = _call([{"role": "system", "content": ANSWER}, *past,
                  {"role": "user", "content": f"{fact_sheet(data, entries, english, history, parse_now(now))}\n\n---\n{question}" + (f"\n(This means: {english} Write the whole answer in the language of this message: {question})" if english != question else "") + (f"\n(The user asked before: {asked[-1]} Now they ask the same for this instead.)" if again else "")}]).replace("**", "").strip()
    text = re.sub(r"(?<![\d:])(?:0\d|1[3-9]|2[0-3]):[0-5]\d(?!\s*[ap]\.?m)", lambda m: twelve(m[0]), text, flags=re.I)
    if english == question and not YES_NO.search(question):
        text = re.sub(r"^(?:yes|no), (\w)(?!here)", lambda m: m[1].upper(), text, flags=re.I)
    # The model guesses he or she from a name. Where one person is meant, the name can stand there instead.
    people = [t["name"] for t in data.get("teachers", [])]
    about = mentioned(people, question)
    if len(about) != 1:
        about = [] if about else mentioned(people, text)[:2]
    if len(about) == 1 or not about and not mentioned(people, question):
        name = about[0] if about else "that teacher"
        text = re.sub(r"\b(?:he|she)\b", name, text, flags=re.I)
        text = re.sub(r"\b(?:his|her)\b", name + "'s", text, flags=re.I)
    return text


ASKS = re.compile(r"\?\s*$|^\s*(?:how|what|when|who|whom|whose|where|which|why|can|could|is|are|do|does|did|will|compare|explain|tell me|list|write|sing|give me|show)\b|\btimetable (?:of|for)\b", re.I)


def chat(message, data, entries=None, history=(), document=False, image=None, now=None):
    if image:
        message = read_picture(image)[:20000]
    if document:
        message = DOCUMENT + message
    else:
        message = digits(message)
    said = next((str(m["text"]) for m in reversed(history) if m["role"] == "bot"), "") if history and not document else ""
    u = ask_model(message, data, said)
    u["not_supported"] = [x for x in u.get("not_supported") or [] if not said or _key(x) not in _key(said)]  # its own last question
    if entries and not document and not image and u.get("lessons") and not re.search(r"\d|\b(?:once|twice|thrice|daily|one|two|three|four|five|six|seven|eight|nine|ten|first|last|all)\b", message, re.I):
        # "each teacher has many subjects" names nothing: the model then fills in lessons that nobody asked for
        text = message + " " + " ".join(str(m["text"]) for m in history[-2:] if m["role"] == "you")
        if not OTHER.search(message) and not any(mentioned([y for y in [n.get("subject") or "", *(n.get("teachers") or []), *(n.get("classes") or [])] if y], text) for n in u["lessons"]):
            u["lessons"], u["teachers"], u["kind"], u["not_supported"] = [], [], "question", []
    # A rule wrongly read as a question still has to be reported, but a question that is merely quoted back is a question.
    rules = [x for x in u.get("not_supported") or [] if "?" not in message or _key(x) != _key(message)]
    if u.get("kind") in ("question", "chat") and not rules and not document:
        return {"data": data, "changed": False, "show": [], "unsupported": [], "reply": answer(message, data, entries, history, now), "understood": [], "assumed": [], "problems": []}
    before = json.dumps({k: v for k, v in data.items() if k != "logo"}, sort_keys=True)
    d, notes = apply(data, u, entries, "" if document else message)
    if image:
        notes["problems"].append("I read this from a picture, so please check the names and numbers under What I understood.")
    names = {_key(x["name"]): (kind, x["name"]) for kind, k in (("Room", "rooms"), ("Teacher", "teachers"), ("Class", "classes")) for x in d[k]}
    show = [names[_key(s)] for s in u.get("show") or [] if _key(s) in names]
    changed = json.dumps({k: v for k, v in d.items() if k != "logo"}, sort_keys=True) != before
    if changed and not document and not image and ASKS.search(message) and not re.search(r"\b(?:add|make|create|new|include|generate|build)\b", message, re.I):
        # "timetable of 12C": asking for a class that is not there must not add it
        rest = lambda x: {k: v for k, v in x.items() if k not in ("logo", "classes", "teachers", "rooms", "subjects")}
        if json.dumps(rest(d), sort_keys=True) == json.dumps(rest(data), sort_keys=True) and all(any(y["name"] == x["name"] and x == y or y["name"] != x["name"] and len(d[k]) > len(data.get(k) or []) for y in data.get(k) or []) for k in ("classes", "teachers", "rooms") for x in d[k]):
            changed, show = False, []
    empty = not (d["classes"] or d["lessons"] or notes["understood"] or notes["problems"])  # "make a timetable" and nothing else
    if not show and not document and not image and (empty or not changed and (ASKS.search(message) or entries and not notes["problems"] and not u["not_supported"])):  # "how do I share this" is no rule
        return {"data": data, "changed": False, "show": [], "unsupported": [], "reply": answer(message, data, entries, history, now), "understood": [], "assumed": [], "problems": []}
    if changed and not d["lessons"] and not document:
        return {"data": d, "changed": True, "show": show, "unsupported": [x for x in u.get("not_supported") or [] if x.strip()], "reply": "Noted.\n\n" + next_step(d), **notes}
    return {"data": d, "changed": changed, "show": show, "unsupported": [x for x in u.get("not_supported") or [] if x.strip()],
            "reply": "", **notes}
