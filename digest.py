"""Reads a long description in three short passes. The model only copies what is said; the working-out happens in code.

One big form in one go made the small model give subjects to the wrong class and invent times.
"""
import json
import re

from core import LAB, WEEK, clock
from wishes import CLASS_TEACHER, LIMITS, OTHERS, days_in, plain_name, short_days, unwrap

STR, INT, BOOL = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
DAY = {"type": "string", "enum": list(WEEK)}
LONG = 220     # characters from which a message is read this way
PART = 900     # characters of lessons read at a time


def _arr(x):
    return {"type": "array", "items": x}


def _obj(**p):
    return {"type": "object", "properties": p, "required": list(p)}


def _enum(*x):
    return {"type": "string", "enum": list(x)}


FRAME = _obj(school_name=STR, days=_arr(DAY),
             timings=_arr(_obj(name=STR, classes=_arr(STR), only_days=_arr(DAY), start=STR, end=STR, periods=INT, minutes=INT, breaks=_arr(_obj(after_period=INT, start=STR, end=STR, minutes=INT)))),
             classes=_arr(_obj(name=STR, batches=_arr(STR))), rooms=_arr(_obj(name=STR, how_many=INT)))
FRAME_TEXT = """Read a description of a school or college and copy its frame as JSON: the name, working days, hours, classes and rooms. Ignore subjects and teachers.
- Copy only what is written. Leave a text "" and a number 0 when it is not written. Never calculate, never guess an end time.
- days: the working days. "Mon to Sat" is all six.
- timings: normally one, named "Main". start and end of the day, periods a day, minutes of one period, each only if written. Times as HH:MM, 24-hour: 9am is 09:00, 4.30 in the afternoon is 16:30.
- breaks: lunch and every other break. after_period only if it says after which period. start and end only if clock times are written. minutes only if a length is written.
- A second timing only if some classes or some days have other hours; give its classes or only_days.
- classes: the short name of every class or section, exactly as the text uses it. "3rd year IT, sections A and B" is A and B. "9A to 9C" is 9A, 9B, 9C. batches: its lab batches, if any.
- rooms: every named lab, hall or room that lessons need."""

LESSONS = _obj(lessons=_arr(_obj(words=STR, subject=STR, teachers=_arr(STR), who=_enum("every class", "these classes, each on its own", "these classes together in one room", "each batch on its own"),
                                 classes=_arr(STR), number=INT, number_means=_enum("lessons a week", "periods in a row, one session", "not said"), sessions=INT, room=STR, days=_arr(DAY),
                                 periods=_arr(_enum(*[str(i) for i in range(1, 13)], "last", "second last")), week=_enum("Every", "A", "B"))),
               choices=_arr(_obj(classes=_arr(STR), number=INT, options=_arr(_obj(subject=STR, teacher=STR, room=STR)))))
LESSONS_TEXT = """Read a description of a school or college and copy every lesson in it as JSON. Go through the text from start to end and leave out no subject.
- words: the few words of the text about this lesson, copied.
- One entry for each subject. If a subject has different teachers in different classes, one entry for each teacher with those classes.
- A lab, practical or workshop is an own subject with its own entry, such as "Physics lab".
- who: "every class" when it is for all, for each class or each section, or when a list of subjects is given for all. "these classes, each on its own" when only some classes are named. "these classes together in one room" only when it says together, combined, common or sit together. "each batch on its own" when batches go separately.
- classes: the classes named for this lesson. Empty for every class.
- number: the number written with the subject. number_means: "lessons a week" for 4, 4 a week, 4 hours, 4 periods. "periods in a row, one session" for continuous, in a row, double period (2), a block of 3, 2-hour lab once a week, and for the hours of any lab. sessions: how many such blocks a week if it says so, otherwise 0.
- room: only if the text says where. days and periods: only when it says that this lesson must be on that day or in that period.
- choices: only when each student picks one of several named subjects ("French or German"). One subject called "elective" is a normal lesson.
- Library, sports, counselling, assembly and training are lessons too. A teacher's meeting is not a lesson."""

RULES = _obj(away=_arr(_obj(words=STR, teacher=STR, days=_arr(DAY), when=_enum("whole day", "morning", "afternoon", "before a time", "after a time", "between times", "periods"), start=STR, end=STR, periods=_arr(_enum(*[str(i) for i in range(1, 13)], "last")))),
             comes_only=_arr(_obj(words=STR, teacher=STR, days=_arr(DAY), part=_enum("whole day", "morning", "afternoon"))),
             teacher_limit=_arr(_obj(teacher=STR, periods_a_day=INT)), subject_once_a_day=BOOL, only_periods=_arr(_obj(subject=STR, periods=_arr(_enum(*[str(i) for i in range(1, 13)], "last")))), not_possible=_arr(STR))
RULES_TEXT = """Read a description of a school or college and copy only its rules as JSON. Ignore the list of subjects.
- away: times when a teacher cannot teach: not available, on leave, has a meeting. words: the words of the text. days: the days named; empty means every working day. when: the part of the day. start and end: clock times HH:MM, 24-hour, only for the "time" kinds. periods: only for "periods", such as a meeting in the 1st period.
- comes_only: a teacher who comes only on some days or only for part of the day. "Comes only in the morning" is part "morning" with days empty. "Only Monday and Tuesday" is part "whole day" with those days.
- teacher_limit: the most periods a day for a teacher; teacher "all" for everyone.
- subject_once_a_day: true if it says that a subject must not come twice on one day.
- only_periods: a subject that must always be in certain periods, such as sports in the last period. Not for one lesson on one day.
- not_possible: other wishes that are none of these and are not about hours, classes, rooms, subjects or teachers, such as the order of two subjects, exams or dates. Usually empty."""


def _shot(text, answer):
    return [{"role": "user", "content": text}, {"role": "assistant", "content": json.dumps(answer, ensure_ascii=False)}]


T1 = """Prepare timetable for 2nd year MECH, sections P and Q. Mon to Sat, 6 periods of 50 mins from 8.45am, tea break 15 min after 2nd period, lunch 12.30 to 1.10.
Subjects for each section: Thermodynamics 5 (Dr Shah), Fluid Mechanics 4 (Mohan), Maths 4 (Rekha for P, Jyoti for Q), Heat lab (Dr Shah) 2 periods continuous, sports 1.
Soft skills for both sections together, saturday first period, by Neha. There is one heat lab.
Dr Shah has a meeting on tuesday 2nd period. Rekha comes only in the afternoon. Mohan is on leave on friday. No subject should repeat on the same day. sports only in the last period."""
T2 = """Green Park School works Monday to Friday from 8:00 to 14:00 with 7 periods and a break from 10:30 to 11:00.
Classes: 6A, 6B, 7A.
Tom teaches Science to 6A and 6B, 5 times a week, and Science lab 2 hours once a week for each batch in Lab 1. 6A and 6B have batches X and Y.
Mary takes English for all classes 6 times a week. In 7A students choose French (Ana) or German (Otto), 3 a week.
Art is a double period for 7A with Lily, two times a week. Ana can't come before 9:30 on Monday. Nobody teaches more than 5 periods a day. Maths exam is on 5 March."""


def _l(words, subject, teachers, who, number, means="lessons a week", classes=(), sessions=0, room="", days=(), periods=(), week="Every"):
    return {"words": words, "subject": subject, "teachers": list(teachers), "who": who, "classes": list(classes), "number": number, "number_means": means, "sessions": sessions, "room": room,
            "days": list(days), "periods": list(periods), "week": week}


ROW = "periods in a row, one session"
T3 = """timetable for class 8B. mon-fri 6 periods of 40 min from 9 am, lunch 30 min after 4th.
8B: Maths 6 (Rosa), English 5 (Ken), Science lab 2 periods continuous (Ken), games 2"""
F_SHOTS = [*_shot(T3, {"school_name": "", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"], "timings": [{"name": "Main", "classes": [], "only_days": [], "start": "09:00", "end": "", "periods": 6, "minutes": 40,
                       "breaks": [{"after_period": 4, "start": "", "end": "", "minutes": 30}]}], "classes": [{"name": "8B", "batches": []}], "rooms": []}),
           *_shot(T1, {"school_name": "", "days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], "timings": [{"name": "Main", "classes": [], "only_days": [], "start": "08:45", "end": "", "periods": 6, "minutes": 50,
                       "breaks": [{"after_period": 2, "start": "", "end": "", "minutes": 15}, {"after_period": 0, "start": "12:30", "end": "13:10", "minutes": 0}]}],
                       "classes": [{"name": "P", "batches": []}, {"name": "Q", "batches": []}], "rooms": [{"name": "Heat lab", "how_many": 1}]}),
           *_shot(T2, {"school_name": "Green Park School", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"], "timings": [{"name": "Main", "classes": [], "only_days": [], "start": "08:00", "end": "14:00", "periods": 7, "minutes": 0,
                       "breaks": [{"after_period": 0, "start": "10:30", "end": "11:00", "minutes": 0}]}],
                       "classes": [{"name": "6A", "batches": ["X", "Y"]}, {"name": "6B", "batches": ["X", "Y"]}, {"name": "7A", "batches": []}], "rooms": [{"name": "Lab 1", "how_many": 1}]})]
L_SHOTS = [*_shot("Classes: P, Q.\n\nText:\n" + T1, {"lessons": [
    _l("Thermodynamics 5 (Dr Shah)", "Thermodynamics", ["Dr Shah"], "every class", 5), _l("Fluid Mechanics 4 (Mohan)", "Fluid Mechanics", ["Mohan"], "every class", 4),
    _l("Maths 4 (Rekha for P", "Maths", ["Rekha"], "these classes, each on its own", 4, classes=["P"]), _l("Jyoti for Q)", "Maths", ["Jyoti"], "these classes, each on its own", 4, classes=["Q"]),
    _l("Heat lab (Dr Shah) 2 periods continuous", "Heat lab", ["Dr Shah"], "every class", 2, ROW, room="Heat lab"), _l("sports 1", "Sports", [], "every class", 1),
    _l("Soft skills for both sections together, saturday first period, by Neha", "Soft skills", ["Neha"], "these classes together in one room", 0, "not said", classes=["P", "Q"], days=["Sat"], periods=["1"])], "choices": []}),
           *_shot("Classes: 6A, 6B, 7A.\n\nText:\n" + T2, {"lessons": [
    _l("Tom teaches Science to 6A and 6B, 5 times a week", "Science", ["Tom"], "these classes, each on its own", 5, classes=["6A", "6B"]),
    _l("Science lab 2 hours once a week for each batch in Lab 1", "Science lab", ["Tom"], "each batch on its own", 2, ROW, classes=["6A", "6B"], sessions=1, room="Lab 1"),
    _l("Mary takes English for all classes 6 times a week", "English", ["Mary"], "every class", 6),
    _l("Art is a double period for 7A with Lily, two times a week", "Art", ["Lily"], "these classes, each on its own", 2, ROW, classes=["7A"], sessions=2)],
    "choices": [{"classes": ["7A"], "number": 3, "options": [{"subject": "French", "teacher": "Ana", "room": ""}, {"subject": "German", "teacher": "Otto", "room": ""}]}]})]
R_SHOTS = [*_shot(T1, {"away": [{"words": "Dr Shah has a meeting on tuesday 2nd period", "teacher": "Dr Shah", "days": ["Tue"], "when": "periods", "start": "", "end": "", "periods": ["2"]},
                                {"words": "Mohan is on leave on friday", "teacher": "Mohan", "days": ["Fri"], "when": "whole day", "start": "", "end": "", "periods": []}],
                       "comes_only": [{"words": "Rekha comes only in the afternoon", "teacher": "Rekha", "days": [], "part": "afternoon"}], "teacher_limit": [], "subject_once_a_day": True,
                       "only_periods": [{"subject": "Sports", "periods": ["last"]}], "not_possible": []}),
           *_shot(T2, {"away": [{"words": "Ana can't come before 9:30 on Monday", "teacher": "Ana", "days": ["Mon"], "when": "before a time", "start": "", "end": "09:30", "periods": []}], "comes_only": [],
                       "teacher_limit": [{"teacher": "all", "periods_a_day": 5}], "subject_once_a_day": False, "only_periods": [], "not_possible": ["Maths exam is on 5 March"]})]

WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}


def _minutes(text):
    m = re.fullmatch(r"\s*(\d{1,2})(?:[:.](\d{2}))?\s*([ap])?\.?m?\.?\s*", str(text or "").lower())
    if not m or int(m[1]) > 24 or int(m[2] or 0) > 59:
        return None
    h = int(m[1]) % 12 + 12 * (m[3] == "p") if m[3] else int(m[1])
    return h * 60 + int(m[2] or 0)


def _said_times(text):
    """Every clock time that the text could mean, on a 12-hour dial."""
    return {(int(m[1]) * 60 + int(m[2] or 0)) % 720 for m in re.finditer(r"(?<!\d)(\d{1,2})(?:[:.](\d{2}))?(?!\d)", text) if int(m[1]) <= 24 and int(m[2] or 0) < 60} | ({0} if re.search(r"\bnoon\b", text, re.I) else set())


def _numbers(text):
    return {int(x) for x in re.findall(r"\d+", text)} | {WORDS[w] for w in re.findall(r"[a-z]+", text.lower()) if w in WORDS}


def _afternoon(t, start):
    """"1.10" in a school day is ten past one in the afternoon."""
    return t + 720 if t is not None and t < min(start or 420, 720) else t


def _day_size(text):
    """(periods a day, minutes each) where the text says them plainly, else None. The model mixes them up with breaks."""
    low = re.sub(r"\b(%s)\b" % "|".join(WORDS), lambda m: str(WORDS[m[1]]), text.lower())
    long = re.findall(r"(?:periods?|hours?|classes|lessons)(?: a day| per day| daily| each day)?,?\s*(?:of|each of|are|is|=|-)?\s*(\d{2,3})\s*-?\s*min(?!\w*\s*(?:\w+\s)?(?:lunch|break|tea|interval|recess))", low) + re.findall(r"(\d{2,3})\s*-?\s*min\w*\s*(?:each|per period|periods?|a period|for each)", low)
    many = [int(m[1]) for m in re.finditer(r"(\d{1,2})\s*(?:periods|hours|classes)\b(?P<rest>[^.\n]{0,14})", low) if 3 <= int(m[1]) <= 12 and not re.search(r"week|contin|row|togeth|of \w+ lab|each cont", m["rest"])
            and not re.search(r"(?:last|first|most|than|block of|only)\s*$", low[:m.start()][-12:])]
    size = {int(x) for x in long if 20 <= int(x) <= 180}
    return many[0] if many and len(set(many)) == 1 else None, size.pop() if len(size) == 1 else None


def _short_days(text, u):
    """"Monday to Friday 8 periods, Saturday only 4 periods": a second timing for the short days."""
    few, usual = short_days(text)
    if few and len(u["timings"]) > 1:  # the model may have made its own timing for the short day
        u["timings"] = [t for t in u["timings"] if not t["only_days"] or not set(t["only_days"]) <= set(few)] or u["timings"]
    if len(u["timings"]) != 1 or not few:
        return
    main = u["timings"][0]
    main["periods"] = usual or main["periods"]
    for n in sorted(set(few.values())):
        days = [d for d in WEEK if few.get(d) == n]
        u["days"] = [d for d in WEEK if d in u["days"] or d in days]
        if n != main["periods"]:
            u["timings"].append({"name": "Main", "classes": [], "only_days": days, "start": main["start"], "end": "", "periods": n, "minutes": main["minutes"],
                                 "breaks": [b for b in main["breaks"] if b["start"] or 0 < b["after_period"] < n]})


def frame(text, u):
    """Keep only times and numbers that are really in the text, and work out how long breaks are."""
    times, numbers = _said_times(text), _numbers(text)
    ok = lambda t: t is not None and t % 720 in times
    many, size = _day_size(text)
    span = re.search(r"\b(mon|tue|wed|thu|fri|sat|sun)[a-z]*\s*(?:to|till|through|-|–)\s*(mon|tue|wed|thu|fri|sat|sun)[a-z]*", text, re.I)
    if span and len(u["timings"]) == 1 and not re.search(r"\bonly\b|\bcan|\bfree\b", text[max(0, span.start() - 40):span.start()], re.I):
        a, z = (WEEK.index(span[i].title()) for i in (1, 2))
        said = list(WEEK[a:z + 1])
        if len(said) >= 4 and set(u["days"]) < set(said):
            u["days"] = said
    if len(u["timings"]) == 1:
        t = u["timings"][0]
        t["periods"] = many or t["periods"]
        rests = {b["minutes"] for b in t["breaks"]} | {int(x) for x in re.findall(r"(\d+)\s*-?\s*min\w*\s*(?:\w+\s)?(?:break|lunch|interval|recess)", text.lower())}
        told = [int(a or b) for a, b in re.findall(r"(\d+)\s*-?\s*min\w*\s*(?:\w+\s)?(?:break|lunch|interval|recess)|(?:break|lunch|interval|recess)(?: break)?\s*(?:of|for|is|:|-)?\s*(\d+)\s*-?\s*min", text.lower())]
        if len(told) == len(t["breaks"]) == 1 and not (t["breaks"][0]["start"] and t["breaks"][0]["end"]):
            t["breaks"][0]["minutes"] = told[0]
        t["minutes"] = size or (0 if t["minutes"] in rests else t["minutes"])
    span = next((m for m in re.finditer(r"\b(?:from\s+)?(\d{1,2}(?:[:.]\d{2})?\s*(?:[ap]\.?m\.?)?)\s*(?:to|till|until|-|–)\s*(\d{1,2}(?:[:.]\d{2})?\s*(?:[ap]\.?m\.?)?)", text, re.I)
                 if (a := _minutes(m[1])) is not None and (z := _afternoon(_minutes(m[2]), a)) is not None and 240 <= z - a <= 720 and a >= 360), None)
    if span and len(u["timings"]) == 1 and not size:
        t = u["timings"][0]
        t["start"], t["end"], t["minutes"] = t["start"] or span[1], t["end"] or span[2], 0 if not t["end"] else t["minutes"]
    for t in u["timings"]:
        start, end = _minutes(t["start"]), _minutes(t["end"])
        start = start if ok(start) else None
        end = _afternoon(end, start) if ok(end) else None
        t["start"], t["end"] = clock(start) if start is not None else "", clock(end) if end and end < 1440 else ""
        t["periods"], t["minutes"] = (n if n in numbers else 0 for n in (t["periods"], t["minutes"]))
        kept = []
        for b in t["breaks"]:
            a, z = (_afternoon(x, start) if ok(x) else None for x in map(_minutes, (b["start"], b["end"])))
            size = z - a if a is not None and z is not None and 0 < z - a <= 180 else b["minutes"] if b["minutes"] in numbers else 60 if re.search(r"\b(?:one|an|1) ?(?:hour|hr)\b", text, re.I) else 0
            if t["end"] and a is not None and clock(a) == t["end"]:
                continue
            after = 0 if a is not None and size and z is not None else b["after_period"] if b["after_period"] in numbers or re.search(r"\bafter\b", text, re.I) else 0
            if after or a is not None or size:
                kept.append({"after_period": after, "start": clock(a) if a is not None else "", "minutes": size or 40})
        t["breaks"] = kept
    u["timings"] = [t for t in u["timings"] if t["start"] or t["end"] or t["periods"] or t["minutes"] or t["breaks"]]
    if len(u["timings"]) == 1:
        u["timings"][0].update(name="Main", classes=[], only_days=[])
    _short_days(text, u)
    # "Maths 6 (Rosa)" is a subject, not a class
    u["classes"] = [c for c in u["classes"] if c["name"].strip() and not re.search(re.escape(c["name"].strip()) + r"\s*-?\s*\d+\s*(?:\(|-\s)", text)]
    # "IT 2A and IT 2B" read as IT
    for c in list(u["classes"]):
        name = c["name"].strip()
        longer = re.findall(rf"(?<!\w){re.escape(name)}[ -]\d+[A-Za-z]?\b", text)
        if re.fullmatch(r"[A-Z]{2,}", name) and longer and len(longer) == len(re.findall(rf"(?<!\w){re.escape(name)}(?!\w)", text)):
            have = {x["name"] for x in u["classes"]}
            u["classes"].remove(c)
            u["classes"] += [{**c, "name": x} for x in dict.fromkeys(longer) if x not in have]
    # "sections IT 2A and IT 3A" read as 2A and 3A
    found = [re.search(rf"\b((?:[IVX]+ )?[A-Z]{{2,}}(?: [IVX]+)?)[ -]{re.escape(c['name'])}(?!\w)", text) for c in u["classes"]]
    if found and all(found) and all(re.search(rf"(?<!\w){re.escape(c['name'])}(?!\w)", text).start() == m.start(1) + len(m[1]) + 1 for c, m in zip(u["classes"], found)):
        for c, m in zip(u["classes"], found):
            c["name"] = m[0]
    u["rooms"] = [{"name": r["name"], "type": r["name"], "lessons_at_once": r["how_many"] if r["how_many"] > 1 and any(str(WORDS.get(m[1].lower()) or m[1]) == str(r["how_many"]) and (not m[2] or m[2].split()[-1].lower() in r["name"].lower()) for m in
                   re.finditer(r"\b(\d+|two|three|four|five|six)\s+((?:[a-z]+\s+){0,2})(?:labs|laboratories|rooms|halls|workshops|grounds)\b", text, re.I)) else 0} for r in u["rooms"] if r["name"].strip()]
    return u


PRESENT = r"\b(?:comes?|coming|there|available|free|works?|teach(?:es)?|present|here|in)\b[^.]{0,12}\bonly\b|\bonly (?:comes?|available|free|works?|teaches|present)\b"
TOGETHER = r"\b(?:together|combined|common|jointly|joint|clubbed?|merged?|one (?:hall|room|class|lecture)|same (?:hall|room|time))\b"
ORDINAL = r"\d(?:st|nd|rd|th)\b|\b(?:first|second|third|fourth|fifth|sixth|seventh|eighth|last)\b|\bperiods? \d"
def _placed(text, subject):
    """Whether some sentence about the subject names a period, such as "library in the 3rd period"."""
    return any(re.search(ORDINAL, s) and subject.lower() in s for s in re.split(r"[.;](?:\s|$)|\n", text.lower()))


AT = {"last": -1, "second last": -2}


def _at(periods):
    return [AT.get(p) or int(p) for p in periods]


EVERY = r"\b(?:each|every|all|both)(?: the)? (?:section|class|classes|sections|branch|branches|batch|one|of them|year|years)s?\b"


def _named(text, classes):
    """The classes that a piece of text names, longest names first, so that "IT 2A" is not also "A"."""
    hit = []
    for c in sorted(classes, key=len, reverse=True):
        # A one-letter class must be a capital: "a week" is not section A.
        name = r"[\s-]*".join(map(re.escape, re.findall(r"[A-Za-z]+|\d+", c)))
        if c.isdigit():  # a class called "2" must be introduced as a class: "2 periods" is a count
            name = rf"(?:(?<=class )|(?<=classes )|(?<=grade )|(?<=std )|(?<=classes \d and )|(?<=classes \d, )|(?<=\d, \d and )){name}"
        text, n = re.subn(rf"(?<![\w-]){name}(?!\w)", " ", text, flags=0 if len(c) == 1 else re.I)
        if n:
            hit.append(c)
    return [c for c in classes if c in hit]


def _scope(whole, words, classes):
    """The classes that the heading above some words is about: a list of names, "all", or None if there is no heading."""
    at = whole.lower().find(words.lower().strip()[:40])
    if at < 0:
        return None
    for line in reversed(whole[:at].split("\n")):
        head = re.match(r"\s*(.{1,80}?)\s*(?::|-\s*$|$)", line)
        if head and (":" in line or len(line) < 40 and not line.rstrip().endswith(".")):
            if re.search(EVERY, head[1], re.I):
                return "all"
            found = _named(head[1], classes)
            if found and len(re.sub(r"\W", "", head[1])) < 40:
                return found
    return None


WEEKLY = r"(\d{1,2}|once|twice|thrice|one|two|three|four|five|six|seven|eight)\s*(?:periods?|hours?|hrs?|times|lessons|classes)?\s*(?:(?:a|per|each|every|in a)\s*week|/\s*(?:week|wk)|weekly)"


def _more(whole, n, subjects):
    """The quoted words up to the end of their sentence, but not into the next subject."""
    words = n["words"].strip()
    at = whole.lower().find(words.lower()[:60])
    if at < 0 or not words:
        return words.lower()
    same = next((i for i, (a, b) in enumerate(zip(words.lower(), whole[at:].lower())) if a != b), min(len(words), len(whole) - at))  # the quote may have words added at its end
    rest = re.split(r"[.;](?:\s|$)|\n", whole[at + same:], maxsplit=1)[0]
    cut = min((i for s in subjects if s.lower() != n["subject"].lower() and s.lower() not in n["subject"].lower() and (i := rest.lower().find(s.lower())) >= 0), default=len(rest))
    return (words + rest[:cut]).lower()


def _split_teachers(u, whole, classes):
    """"Maths 4 (Rekha for P, Jyoti for Q)" read as one lesson with two teachers."""
    out = []
    for n in u["lessons"]:
        text = _more(n.get("part", whole), n, [x["subject"] for x in u["lessons"]])
        if len(n["teachers"]) > 1:  # the quoted words are not always word for word: add the sentence that names them all
            text += " ".join(s for s in re.split(r"[.;](?:\s|$)|\n", n.get("part", whole).lower()) if all(w in s for w in [n["subject"].lower(), *(t.lower().strip() for t in n["teachers"])]))
        found = []
        for t in n["teachers"]:
            for c in sorted(classes, key=len, reverse=True):
                if t.strip() and re.search(rf"{re.escape(t.strip().lower())}\W{{0,2}}(?:for|in|to|takes|-|\()\s*(?:section |class )?{re.escape(c.lower())}(?!\w)", text):
                    found.append((t, c))
        if len(n["teachers"]) > 1 and len({t for t, _ in found}) == len(n["teachers"]):
            out += [{**n, "teachers": [t], "who": "these classes, each on its own", "classes": [c for x, c in found if x == t], "words": f"{n['words']} {t} for {' '.join(c for x, c in found if x == t)}"} for t in n["teachers"]]
        else:
            out.append(n)
    u["lessons"] = out


ITEM = re.compile(r"(?:^|(?<=[,:\n]))[ \t]*([A-Za-z][A-Za-z&+/ ]{1,40}?)[ \t]*[-–]?[ \t]*(\d{1,2})[ \t]*(?:\(([A-Z][\w. ]{1,30})\))?[ \t]*(?=[,.\n]|$)")


def _left_out(part, lessons, classes):
    """Items such as "Club 1" or "Maths 4 (Ravi)" in a list of subjects that the model skipped: a subject must not vanish silently."""
    have = {n["subject"].lower().strip() for n in lessons}
    listed = [m for m in ITEM.finditer(part) if 0 < int(m[2]) <= 12 and m[0].strip().strip(".") not in classes
              and not re.search(r"\b(?:periods?|hours?|lunch|break|class|classes|sections?|grade|year|sem|semester|batch|batches|std|to|after|from|or|and|for|is|at|in|on|days?|max\w*|room|starts?|ends?|interval|recess|mins?|minutes?)\b", m[1], re.I)]
    told = []
    for m in re.finditer(r"([A-Z][\w. ]{1,25}?) (?:teaches|takes|handles) ([A-Z][A-Za-z& ]{1,40}?) (?:to|for|\() ?([^.\n]{1,60}?)\)?,? (\d{1,2}) ?(?:times|periods?|hrs?|hours?) (?:a|per) week", part):
        if m[2].lower() not in have:
            who = _named(m[3], classes)
            told.append({"words": m[0], "subject": m[2], "teachers": [m[1]], "who": "these classes, each on its own" if who else "every class", "classes": who, "number": int(m[4]), "number_means": "lessons a week",
                         "sessions": 0, "room": "", "days": [], "periods": [], "week": "Every", "part": part})
    if sum(m[1].lower().strip() in have for m in listed) < 2:
        return told
    return told + [{"words": m[0].strip(), "subject": m[1].strip()[0].upper() + m[1].strip()[1:], "teachers": [m[3]] if m[3] else [], "who": "every class", "classes": [], "number": int(m[2]), "number_means": "lessons a week",
             "sessions": 0, "room": "", "days": [], "periods": [], "week": "Every", "part": part} for m in listed if m[1].lower().strip() not in have]


def _choices(u, whole, classes):
    """"students choose French or German" read as two lessons: that is one choice."""
    for s in re.split(r"[.;](?:\s|$)|\n", whole):
        if re.search(r"\b(?:choose|chooses|pick|picks|select|either|opt)\b.*\bor\b", s, re.I):
            two = [n for n in u["lessons"] if n["subject"].strip() and re.search(rf"\b{re.escape(n['subject'])}\b", s, re.I) and n["words"].lower().strip()[:30] in s.lower()]
            names = list(dict.fromkeys(n["subject"].lower() for n in two))
            if len(names) > 1 and not any(o["subject"].lower() in names for c in u["choices"] for o in c["options"]):
                first = [next(n for n in two if n["subject"].lower() == x) for x in names]
                u["choices"].append({"classes": _named(s, classes), "number": first[0]["number"], "options": [{"subject": n["subject"], "teacher": next(iter(n["teachers"]), ""), "room": n["room"]} for n in first]})
                u["lessons"] = [n for n in u["lessons"] if n not in two]


def _shared_out(u, whole, classes):
    """"counselling is monday last period, Suresh takes A and Anitha takes B": the small model drops who takes which class."""
    pair = r"([A-Z][\w.]*(?: [A-Z][\w.]*)?)(?: sir| mam| madam| maam)? (?:takes|handles|for|will take|does) (?:section |class )?(%s)(?!\w)" % "|".join(map(re.escape, sorted(classes, key=len, reverse=True)))
    for m in re.finditer(rf"{pair}(?:,| and|, and|;) {pair}", whole) if classes else []:
        before = whole[:m.start()].lower()
        near = max(u["lessons"], key=lambda n: before.rfind(n["subject"].lower()), default=None)
        if near and before.rfind(near["subject"].lower()) >= max(0, len(before) - 120) and not near["teachers"]:
            for t, c in ((m[1], m[2]), (m[3], m[4])):
                u["lessons"].append({**near, "words": m[0], "teachers": [t], "who": "these classes, each on its own", "classes": [c]})


def lessons(u, classes, batches, rooms, whole=""):
    """From what was said about each lesson to how often, how long, and for whom."""
    out, labs = [], [r["name"] for r in rooms if LAB.search(r["name"])]
    by_name = {c.lower(): c for c in classes}
    known = lambda xs: [by_name.get(x.lower().strip(), x) for x in xs if x.strip()]
    room_names = [r["name"].lower() for r in rooms]
    u["lessons"] = [n for n in u["lessons"] if n["subject"].strip() and not (n["number"] <= 1 and not n["days"] and re.search(r"\bthere (?:is|are)\b|\bonly (?:one|1)\b|\b(?:lab|room|hall|ground)s? (?:is|are) there\W*$", n["words"].lower()))
                    and not (n["subject"].lower() in room_names and not any(n["teachers"]) and not n["number"])]
    # "Ravi comes only on Friday" and "Ravi has a meeting" are about a teacher, not lessons
    u["lessons"] = [n for n in u["lessons"] if not re.search(PRESENT + r"|\bhas (?:an? |the )?(?:\w+ )?(?:meeting|office work|duty)\b|\bon leave\b|\b(?:can't|cannot|can not|is not|isn't|not) (?:come|available|free|teach|there)\b", n["words"].lower())
                    or n["subject"].lower() in n["words"].lower() and not re.search(r"\b(?:meeting|office work|duty|leave)\b", n["subject"].lower())]
    # a lab that is only ever named as a place, "in the Science lab", is not a lesson
    u["lessons"] = [n for n in u["lessons"] if not LAB.search(n["subject"]) or not (spots := [m.start() for m in re.finditer(re.escape(n["subject"].lower()), whole.lower())])
                    or not all(re.search(r"\b(?:in|in the|at the|use the|is one|only one|only|there is one|a|one)\s*$", whole[max(0, i - 14):i].lower()) for i in spots)]
    u["lessons"] = [n for n in u["lessons"] if not re.search(CLASS_TEACHER, n["subject"] + " " + n["words"], re.I) and not re.fullmatch(OTHERS, n["subject"].strip(), re.I)]
    # "Biology at most twice a day" is a limit on Biology, not more Biology
    limit = lambda n: any(re.search(p, n["words"], re.I) for p, _ in LIMITS) and not re.search(r"\bweek", n["words"], re.I)
    u["lessons"] = [n for n in u["lessons"] if not (limit(n) and any(x["subject"].lower() == n["subject"].lower() and not limit(x) for x in u["lessons"]))]
    for n in u["lessons"]:
        # "Seminar on thursday last 2 periods" read as one more Yoga: the words name the subject
        m = re.match(r"([A-Z][A-Za-z&]+(?: [a-z&]+)?)\s+(?:on|is|will|should|must)\b", n["words"])
        if m and n["subject"].lower() not in n["words"].lower() and any(x is not n and x["subject"].lower() == n["subject"].lower() for x in u["lessons"]):
            n["subject"] = m[1]
    subjects = [n["subject"] for n in u["lessons"]]
    _choices(u, whole, classes)
    _split_teachers(u, whole, classes)
    _shared_out(u, whole, classes)
    for n in u["lessons"]:
        if n["who"] == "each batch on its own" and not batches and not re.search(r"\bbatch|\bgroup", n["words"], re.I):
            n["who"] = "these classes, each on its own"
        # one subject, other teachers in other classes: the heading "every class" must not undo that
        shared = bool(n["classes"]) and any(x["subject"].lower() == n["subject"].lower() and x["teachers"] != n["teachers"] and not set(x["classes"]) & set(n["classes"]) for x in u["lessons"])
        if n["who"] == "these classes, each on its own" and not _named(n["words"], classes) and re.search(EVERY, n["words"], re.I) and not shared:
            n["who"], n["classes"] = "every class", []
        elif n["who"] == "these classes, each on its own" and not _named(n["words"], classes) and not shared:
            scope = _scope(n.get("part", whole), n["words"], classes)
            if scope:
                n["who"], n["classes"] = ("every class", []) if scope == "all" else (n["who"], scope)
        elif n["who"] == "every class" and classes:
            scope = _named(n["words"], classes) or _scope(n.get("part", whole), n["words"], classes)
            if isinstance(scope, list) and len(scope) < len(classes) and not re.search(EVERY + r"|\ball\b", n["words"], re.I):
                n["who"], n["classes"] = "these classes, each on its own", scope
        lab = bool(LAB.search(n["subject"]))
        words, number, sessions = _more(n.get("part", whole), n, subjects), max(0, n["number"]), max(0, n["sessions"])
        weekly = re.search(WEEKLY, words)
        if weekly and not LAB.search(n["subject"]) and not re.search(r"\bdouble\b|contin|in a row", words):
            number, n["number_means"] = {"once": 1, "twice": 2, "thrice": 3}.get(weekly[1]) or WORDS.get(weekly[1]) or int(weekly[1]), "lessons a week"
        if lab and (m := re.search(r"(\d|one|once) (?:lab )?(?:sessions?|time)? ?a week of (\d) (?:continuous|consecutive) periods", words)) and not n["days"]:
            number, sessions, n["number_means"] = int(m[2]), WORDS.get(m[1]) or (1 if m[1] == "once" else int(m[1])), ROW
        elif lab and (m := re.search(r"(\d)\s*(?:periods?|hours?|hrs?)\s*once a week|(\d)\s*-?\s*(?:periods?|hours?|hrs?)\s*(?:each|continuous)", words)) and not n["days"]:
            number, sessions, n["number_means"] = int(m[1] or m[2]), sessions if sessions and not m[1] else 1, ROW
        elif lab and not number:  # "Physics lab (Ravi) and Chemistry lab (Sita) 2 periods each continuous"
            line = n.get("part", whole)
            at_ = line.lower().find(n["words"].lower().strip()[:40])
            if at_ >= 0 and (m := re.match(r"[^\n.;]*?\band\b[^\n.;,]*?(\d)\s*(?:periods?|hours?|hrs?)\s*each", line[at_:])):
                number, sessions, n["number_means"] = int(m[1]), 1, ROW
        named = known(n["classes"])
        parts = {b.lower() for bs in batches.values() for b in bs}
        if named and all(x.lower() in parts for x in named):  # "for B1 and B2" are batches, not classes
            named, n["who"] = [], "each batch on its own"
        row = n["number_means"] == ROW
        double = re.search(r"\bdouble\b", words)
        at = _at(n["periods"]) if re.search(ORDINAL, words) or _placed(whole, n["subject"]) else []
        block = re.search(r"\b(?:first|last)\s+(\d|two|three|four)\b", words)
        if re.search(r"continuous|in a row|together at a stretch|consecutive|back to back|\bblock\b", words):
            row = True
        elif not lab and re.search(r"\b(?:a|per|each|every|/) ?week|weekly|times\b", words) and not re.search(r"\bonce\b", words):
            row = False
        elif not lab and not re.search(r"contin|row|double|block|once|session|straight|stretch|consecutive|back to back|\d\s*-\s*(?:hour|period)", words):
            row = False
        if block and (n["periods"] or n["days"]) and not re.search(r"\bonly\b", words) and re.search(r"\b(?:first|last)\s+(?:\d|two|three|four)\s*(?:periods?|hours?|hrs?)", words):  # "friday last 2 periods" is one block at the end of the day
            size = WORDS.get(block[1]) or int(block[1])
            each, often, at = size, 1, [-1] if "last" in block[0] else [1]
        elif double:
            each, often = 2, sessions or (number if number not in (0, 2) else 1)
        elif row or lab and number > 1 and not sessions:
            each, often = max(1, number), sessions or 1
        else:
            each, often = 1, number or sessions or (1 if n["days"] or at else 0)
        together = n["who"] == "these classes together in one room" and any(
            re.search(TOGETHER, s, re.I) for s in [words, *(s for s in re.split(r"[.;](?:\s|$)|\n", whole) if n["subject"].lower() in s.lower() and len(s) < 250)])
        everyone = n["who"] == "every class" or not named or set(named) >= set(classes) and classes
        room = n["room"].strip()
        if not room and lab and labs:
            room = next((r for r in labs if r.lower() == n["subject"].lower()), "") or (labs[0] if len(labs) == 1 else "")
        base = {"subject": n["subject"], "teachers": [t for t in n["teachers"] if t.strip()], "combined": together, "times_per_week": often, "periods_each": each, "room": room,
                "only_days": n["days"], "only_periods": at, "week": n["week"]}
        target = list(classes) if everyone and classes else named or ["all"]
        if n["who"] == "each batch on its own" or lab and re.search(r"\bbatch", words):
            for c in target:
                out.append({**base, "classes": [c], "batches": batches.get(c) or next(iter(batches.values()), [])})
        else:
            out.append({**base, "classes": target, "batches": []})
    # The same lesson told twice, once in the list and once in a rule: join them.
    joined = []
    for n in out:
        same = next((x for x in joined if x["subject"].lower() == n["subject"].lower() and x["week"] == n["week"] and x["batches"] == n["batches"]
                     and (set(x["classes"]) & set(n["classes"])) and (not x["teachers"] or not n["teachers"] or x["teachers"] == n["teachers"])), None)
        if not same:
            joined.append(n)
        elif set(n["classes"]) < set(same["classes"]) and n["teachers"] and not same["teachers"]:  # "counselling 1 ... Suresh takes A and Anitha takes B"
            same["classes"] = [c for c in same["classes"] if c not in n["classes"]]
            joined.append({**same, **{k: v for k, v in n.items() if v}, "times_per_week": same["times_per_week"] or n["times_per_week"], "combined": False})
        else:
            for k in ("teachers", "room", "only_days", "only_periods"):
                same[k] = same[k] or n[k]
            same["combined"] = same["combined"] or n["combined"]
            same["times_per_week"] = same["times_per_week"] or n["times_per_week"]
            same["periods_each"] = max(same["periods_each"], n["periods_each"])
            same["classes"] = list(dict.fromkeys(same["classes"] + n["classes"]))
    electives = [{"classes": known(c["classes"]) or list(classes), "times_per_week": c["number"], "periods_each": 1, "choices": c["options"]} for c in u["choices"] if len(c["options"]) > 1]
    for e in electives:
        near = [s for s in re.split(r"[.;](?:\s|$)|\n", whole.lower()) if any(o["subject"].lower() in s for o in e["choices"])]
        weekly = next((m for s in near if (m := re.search(WEEKLY, s))), None)
        if any(re.search(EVERY, s) for s in near):
            e["classes"] = list(classes)
        if weekly:
            e["times_per_week"] = {"once": 1, "twice": 2, "thrice": 3}.get(weekly[1]) or WORDS.get(weekly[1]) or int(weekly[1])
    options = {o["subject"].lower() for e in electives for o in e["choices"]}
    # "Elective: French or German" is the choice itself, unless an elective of its own is also taught
    names = {t.lower() for e in electives for o in e["choices"] for t in [o["teacher"]] if t}
    whole_choice = lambda n: re.fullmatch(r"(?:open )?electives?|options?|optional", n["subject"].lower()) and {t.lower() for t in n["teachers"]} <= names
    joined = [n for n in joined if not (len(n["teachers"]) > 1 and {t.lower() for t in n["teachers"]} <= names)]
    return [n for n in joined if n["classes"] and not {x.strip() for x in [n["subject"].lower(), *re.split(r"/|,|\bor\b", n["subject"].lower())][1:]} <= options and n["subject"].lower() not in options and not (electives and whole_choice(n))], electives


SAYS = r"(?:^|(?<=[.;] ))[\s\-*•]*(?P<name>(?-i:(?:(?:Dr|Mr|Mrs|Ms|Prof)\.? )?[A-Z]\w*(?: [A-Z]\w*)?))"
ONLY_PERIODS = (SAYS + r"\s+(?:(?:is|comes?|can|only)\s+)*(?:available|free|present|teach(?:es)?|come)?\s*(?:only\s+)?(?:in|during)\s+(?:the\s+)?"
                r"periods?\s+(?P<a>\d{1,2})\s*(?:to|-)\s*(?P<z>\d{1,2})[^.\n]*")


LEAVES = (SAYS + r"\s+(?:leaves|goes home|goes)\s+(?:early\s+)?after\s+(?:the\s+)?"
          r"(?:period\s+(?P<a>\d{1,2})|(?P<b>\d{1,2}(?=st|nd|rd|th)|first|second|third|fourth|fifth|sixth|seventh|eighth)(?:st|nd|rd|th)?\s+period)[^.\n]*")
NTH = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth".split(), 1)}


def rules(u, days, rows, text):
    """Absences as clock times. rows: the teaching periods of a normal day as (start, end)."""
    away, limits, times = {}, {}, _said_times(text)
    def put(name, day, a, b):
        if name.strip() and a < b:
            away.setdefault(name.strip(), []).append({"day": day, "start": clock(a), "end": clock(min(b, 1439))})
    start = rows[0][0] if rows else 480
    only = {x["teacher"].strip().lower() for x in u["comes_only"]}
    # morning ends and afternoon begins at lunch, the longest break; without one, at 12 noon
    lunch = max((r for r in zip(rows, rows[1:]) if 690 <= r[0][1] <= 870 and r[1][0] - r[0][1] >= 20), key=lambda r: r[1][0] - r[0][1], default=None)  # not a mid-morning tea break
    noon = (lunch[0][1], lunch[1][0]) if lunch else (720, 720)
    for m in re.finditer(ONLY_PERIODS, text, re.I | re.M):
        if re.search(r"\bonly\b", m[0], re.I) and not re.search(r"\bnot\b|n't\b", m[0], re.I):
            name, a, z = plain_name(m["name"].strip()), int(m["a"]), int(m["z"])
            other = lambda x: x["teacher"].strip().lower() != name.lower()
            u["comes_only"] = [x for x in u["comes_only"] if other(x)]
            u["away"] = [x for x in u["away"] if other(x) or re.search(r"\bnot\b|n't\b|\bleave\b|meeting", x["words"], re.I)]
            u["away"].append({"words": "", "teacher": name, "days": days_in(m[0]), "when": "periods", "start": "", "end": "",
                              "periods": [str(p) for p in range(1, len(rows) + 1) if not a <= p <= z]})
    said = []
    for m in re.finditer(SAYS + r"\s+(?:cannot|can't|does not|doesn't|will not|never)\s+(?:takes?|teach(?:es)?)\s+(?:the\s+)?(?P<end>first|last)\s+(?:(?P<many>\d)\s+)?(?:period|hour)s?(?P<rest>[^.\n]*)", text, re.I | re.M):
        many = int(m["many"] or 1)
        ps = range(1, many + 1) if m["end"].lower() == "first" else range(len(rows) - many + 1, len(rows) + 1)
        said.append((plain_name(m["name"].strip()), days_in(m["rest"]), "periods", [str(p) for p in ps]))
    for m in re.finditer(SAYS + r"\s+(?:does not|doesn't|will not|cannot|can't)\s+(?:come|attend)\s+(?:in\s+)?on\s+(?P<rest>[^.\n]*)", text, re.I | re.M):
        said.append((plain_name(m["name"].strip()), days_in(m["rest"]), "whole day", []))
    for name, on, when, ps in said:
        if on or when == "periods":
            u["away"] = [x for x in u["away"] if not (x["teacher"].strip().lower() == name.lower() and set(x["days"]) == set(on))]
            u["away"].append({"words": "", "teacher": name, "days": on, "when": when, "start": "", "end": "", "periods": ps})
    for m in re.finditer(LEAVES, text, re.I | re.M):
        name, last = plain_name(m["name"].strip()), m["a"] or m["b"]
        last = NTH.get(last.lower()) or int(last)
        u["away"] = [x for x in u["away"] if x["teacher"].strip().lower() != name.lower() or not re.search(r"\bleaves\b|\bgoes\b", x["words"], re.I)]
        u["away"].append({"words": "", "teacher": name, "days": days_in(m[0]), "when": "periods", "start": "", "end": "", "periods": [str(p) for p in range(last + 1, len(rows) + 1)]})
    for s in re.split(r"(?<!\bDr)(?<!\bMr)(?<!\bMs)(?<!Mrs)[.;](?:\s|$)|\n", text):
        m = re.search(r"\b(first|last) (\d|two|three|four) periods?\b", s, re.I)
        if m and re.search(r"meeting|not available|unavailable|busy|cannot|can'?t|leave|away|not free", s, re.I) and not re.search(r"\bonly\b", s, re.I):
            who = [x for x in u["away"] if x["teacher"].split() and re.search(rf"\b{re.escape(x['teacher'].split()[-1])}\b", s, re.I)]
            many = WORDS.get(m[2].lower()) or int(m[2])
            for x in who[:1]:
                x["when"] = "periods"
                x["periods"] = [str(p) for p in (range(1, many + 1) if m[1].lower() == "first" else range(len(rows) - many + 1, len(rows) + 1))]
    for x in u["away"]:
        words = x["words"].lower()
        if re.search(WEEKLY, words) and not re.search(r"\b(?:not|only|leave|meeting|away|absent|off|busy|before|after|until|work)\b|n't\b", words):
            continue  # "David takes Maths, 5 periods a week" is a lesson
        if re.search(PRESENT, words) and not re.search(r"\bnot\b|n't\b", words):
            named = [d for d in WEEK if re.search(rf"\b{d.lower()}", words)]
            part = next((p for p in ("morning", "afternoon") if p in words), "whole day")
            if (named or part != "whole day") and x["teacher"].strip().lower() not in only:
                only.add(x["teacher"].strip().lower())
                u["comes_only"].append({"teacher": x["teacher"], "days": named, "part": part})
            if named or part != "whole day":
                continue
        if x["when"] == "whole day" and x["periods"] and re.search(ORDINAL, words):  # "has office work friday 3rd period"
            x["when"] = "periods"
        a, b = (_afternoon(_minutes(t), start) for t in (x["start"], x["end"]))
        gap = max(zip(rows, rows[1:]), key=lambda r: r[1][0] - r[0][1], default=None)  # lunch: the longest break
        if gap and (m := re.search(r"\b(after|before|at|by) (?:the )?lunch", words)) and not re.search(r"\bonly\b|\bcomes? after\b", words):
            x["when"], a, b = ("before a time", None, gap[1][0]) if m[1] == "before" else ("after a time", gap[0][1], None)
        for day in x["days"] or days:
            if x["when"] == "periods":
                for p in _at(x["periods"]):
                    if rows and -len(rows) <= p <= len(rows) and p:
                        r = rows[p - 1 if p > 0 else p]
                        put(x["teacher"], day, *r)
            elif x["when"] == "morning":
                put(x["teacher"], day, 0, noon[0])
            elif x["when"] == "afternoon":
                put(x["teacher"], day, noon[1], 1439)
            elif x["when"] == "before a time" and (b or a):
                put(x["teacher"], day, 0, b or a)
            elif x["when"] == "after a time" and (a or b):
                put(x["teacher"], day, a or b, 1439)
            elif x["when"] == "between times" and a is not None and b:
                put(x["teacher"], day, a, b)
            elif x["when"] == "whole day" and x["days"] and set(x["days"]) < set(days):  # away all week is a misreading
                put(x["teacher"], day, 0, 1439)
    for x in u["comes_only"]:
        for day in days:
            if x["days"] and day not in x["days"]:
                put(x["teacher"], day, 0, 1439)
            elif x["part"] == "morning":
                put(x["teacher"], day, noon[1], 1439)
            elif x["part"] == "afternoon":
                put(x["teacher"], day, 0, noon[0])
    for x in u["teacher_limit"]:
        everyone = x["teacher"].strip().lower() in ("", "all")
        if everyone and not re.search(r"\b(?:teachers?|staff|facult\w+|lecturers?|professors?)\b[^.\n]*\bday|\b(?:nobody|no one|everyone|everybody)\b", text, re.I):
            continue
        if x["periods_a_day"] in _numbers(text):
            limits[x["teacher"].strip() or "all"] = x["periods_a_day"]
    return [{"name": n, "unavailable": away.get(n, []), "max_periods_per_day": limits.get(n, 0)} for n in dict.fromkeys([*away, *limits])]


HEAD = r"\s*(.{1,40}?)\s*(?::|\s[-–]\s)|\s*(?:class|section)\s+([\w-]{1,10})\s*$"


def _parts(text, classes=()):
    """The text in parts of a readable size, cut at line ends. "9A: ..., 9B: ..." is cut per class, or the model reads only the first."""
    lines = text.split("\n")
    heads = [i for i, x in enumerate(lines) if (h := re.match(HEAD, x, re.I)) and _named(h[1] or f"class {h[2]}", classes) and not re.search(EVERY, h[1] or "", re.I)]
    if len(heads) > 1:
        blank = next((i for i in range(heads[-1] + 1, len(lines)) if not lines[i].strip()), len(lines))
        cuts = [0, *heads, blank, len(lines)]
        return [p for a, b in zip(cuts, cuts[1:]) if len(p := "\n".join(lines[a:b]).strip()) > 3]
    parts, now = [], ""
    for line in re.split(r"\n+|(?<=[.])\s+(?=[A-Z])" if len(max(text.split("\n"), key=len)) > PART else r"\n+", text):
        if now and len(now) + len(line) > PART:
            parts.append(now)
            now = ""
        now += line + "\n"
    return [*parts, now]


def real_names(found, text):
    """Keep only subjects and teachers that the message really names. Returns (lessons, what was left out)."""
    words = set(re.findall(r"[a-z0-9]+", text.lower()))
    there = lambda name: any(w in words or len(w) >= 4 and any(x.startswith(w[:4]) for x in words) for w in re.findall(r"[a-z0-9]+", name.lower()))
    kept, out = [], []
    for n in found:
        subject = n["subject"].strip()
        unknown = [t for t in n["teachers"] if t.strip() and not there(t)]
        out += unknown
        n["teachers"] = [t for t in n["teachers"] if t not in unknown]
        # "the Information Technology department" is not a subject
        department = subject and not n["teachers"] and len(re.findall(rf"{re.escape(subject)}", text, re.I)) == len(re.findall(rf"{re.escape(subject)}\s+(?:department|dept)\b", text, re.I)) > 0
        if subject and (department or not there(subject)):
            out.append(subject)
        else:
            kept.append(n)
    return kept, list(dict.fromkeys(out))


ONCE = {"once": 1, "1": 1, "twice": 2, "2": 2, "3": 3}


def listed_blocks(text, classes, rooms):
    """"Labs, each held once a week for 3 periods in a row:" and below it "III-A: Signal Lab by Anand, VLSI Lab by Jothi."
    The heading says how often and how long; every line under it gives a class its subjects."""
    out, head = [], None
    name = "|".join(map(re.escape, sorted(classes, key=len, reverse=True))) or "(?!)"
    year = {}  # "Lab Circuit for third year": the labs of III go there
    for r in rooms:
        if m := re.search(rf"{re.escape(r['name'])} for (first|second|third|fourth) year", text, re.I):
            year[{"first": "I", "second": "II", "third": "III", "fourth": "IV"}[m[1].lower()]] = r["name"]
    for line in text.split("\n"):
        if line.rstrip().endswith(":"):
            often = re.search(r"\b(once|twice|1|2|3)\s*(?:times )?a week\b", line, re.I)
            long = re.search(r"\b([2-9])\s*(?:periods?|hours?) in a row\b|\b([2-9]) (?:continuous|consecutive) (?:periods|hours)\b", line, re.I)
            head = (ONCE[often[1].lower()], int(long[1] or long[2])) if often and long else None
            continue
        parts = re.split(rf"(?<![\w-])({name})\s*:", line)
        if not head or parts[0].strip() or len(parts) < 3:
            head = None if not line.strip() else head
            continue
        for cls, items in zip(parts[1::2], parts[2::2]):
            for item in re.split(r",|\band\b", items.strip().rstrip(".")):
                if m := re.fullmatch(r"\s*(.+?)\s+by\s+(.+?)\.?\s*", item):
                    subject, numeral = m[1], re.match(r"(IV|III|II|I)\b", cls)
                    room = year.get(numeral[1], "") if numeral and LAB.search(subject) else ""
                    out.append({"subject": subject, "teachers": [plain_name(m[2])], "combined": False, "times_per_week": head[0], "periods_each": head[1], "room": room,
                                "only_days": [], "only_periods": [], "week": "Every", "classes": [cls], "batches": []})
    return out


def read_long(text, call, data, first_step):
    """call(system, shots, text, schema) -> dict; first_step(facts) -> the data with hours and classes in it."""
    text = unwrap(text)
    u = frame(text, call(FRAME_TEXT, F_SHOTS, text, FRAME))
    now = first_step({**u})
    classes = [c["name"] for c in now["classes"]]
    batches = {c["name"]: c["splits"][0] for c in now["classes"] if c.get("splits")}
    main = now["timings"][0] if now["timings"] else None
    rows = [(_minutes(p["start"]), _minutes(p["end"])) for p in main["periods"] if not p["break"]] if main else []
    days = now["days"] or WEEK[:5]
    head, got = f"Classes: {', '.join(classes) or 'not said'}.\n\n", {"lessons": [], "choices": []}
    # "Class teachers take 1st period: Ravi for A" says nothing about when Ravi comes, nor who teaches what. The model gets that wrong; wishes.py reads it.
    text = re.sub(rf"(?m)[^.\n]*{CLASS_TEACHER}[^.\n]*", lambda m: m[0] if re.search(r"\bweek|\bteach(?:es)?\b|\bhandles?\b|\bsubject", m[0], re.I) else "", text, flags=re.I)
    parts = _parts(text, classes)
    for i, part in enumerate(parts):
        ask = head + "Text:\n" + part if len(parts) == 1 else head + (f"What was said before, only to understand the next part:\n{parts[i - 1][-300:]}\n\n" if i and len(parts[i - 1]) > PART // 2 and not _named(part[:40], classes) and not _named(parts[i - 1][:40], classes) else "") + "Text:\n" + part
        x = call(LESSONS_TEXT, L_SHOTS, ask, LESSONS)
        for n in x["lessons"]:
            n["teachers"] = [plain_name(t) for t in n["teachers"]]
        # a block headed "Class III-B:" is about III-B, whatever the model says (it has read it as II-B)
        head_line = re.match(r"\s*(?:class|section)?\s*([^\n:]{1,20}?)\s*(?::|$)", part.split("\n")[0], re.I)
        own = _named(head_line[1], classes) if head_line else []
        if len(own) == 1 and len(parts) > 1:
            for n in x["lessons"]:
                if n["who"] != "these classes together in one room":
                    n["classes"], n["who"] = own, "these classes, each on its own" if n["who"] != "each batch on its own" else n["who"]
        # what stands only in the part before was read there already
        got["lessons"] += [{**n, "part": part} for n in x["lessons"] if not i or n["words"].lower()[:40] in part.lower() or n["words"].lower()[:40] not in parts[i - 1].lower()]
        got["lessons"] += _left_out(part, x["lessons"] + [{"subject": o["subject"]} for c in x["choices"] for o in c["options"]], classes)
        got["choices"] += x["choices"]
    r = call(RULES_TEXT, R_SHOTS, text, RULES)
    for x in r["away"] + r["comes_only"] + r["teacher_limit"]:
        x["teacher"] = plain_name(x["teacher"])
    # "Physics can be maximum 2 periods a day" is about a subject: a teacher's limit names the teacher
    # a lesson line, "Maths, faculty Ravi, at most one a day", limits the subject and never the teacher
    listed = "|".join(re.escape(n["subject"].strip()) for n in got["lessons"] if n["subject"].strip()) or "(?!)"
    own = re.sub(rf"(?im)^[\s\-*•\d.)]*(?:{listed})\s*[,:(].*$", "", text)
    r["teacher_limit"] = [x for x in r["teacher_limit"] if x["teacher"].lower() == "all" or any(
        x["teacher"].split()[-1].lower() in s.lower() and re.search(r"\bday\b|daily", s, re.I) for s in re.split(r"[.;](?:\s|$)|\n", own) if x["teacher"].strip())]
    subjects = {n["subject"].lower().strip() for n in got["lessons"]}  # "Max 2 Maths a day" can come back as a limit of a teacher called Maths
    for k in ("away", "comes_only", "teacher_limit"):
        r[k] = [x for x in r[k] if x["teacher"].lower().strip() not in subjects]
    for k in ("away", "comes_only"):
        r[k] = [x for x in r[k] if not re.search(CLASS_TEACHER, x["words"], re.I)]
    for x in list(r["comes_only"]):  # "can't come before 10 on Friday" is an absence
        m = re.search(r"\b(?:can'?t|cannot|not|never)\b[^.]*\b(before|after) (\d{1,2}(?:[:.]\d\d)?\s*(?:[ap]\.?m)?)", x["words"], re.I)
        if m:
            r["comes_only"].remove(x)
            r["away"].append({"words": x["words"], "teacher": x["teacher"], "days": x["days"], "when": f"{m[1].lower()} a time", "start": m[2] if m[1].lower() == "after" else "", "end": m[2] if m[1].lower() == "before" else "", "periods": []})
    got["lessons"] = [n for n in got["lessons"] if n["teachers"] or n["subject"].lower().strip() not in {c.lower() for c in classes}]
    listed = listed_blocks(text, classes, u["rooms"])
    if listed:  # these are known for certain; "Lab" and "Projects" are headings, not subjects
        skip = {n["subject"].lower() for n in listed} | {"lab", "labs", "project", "projects"}
        got["lessons"] = [n for n in got["lessons"] if n["subject"].lower().strip() not in skip]
    got["lessons"], invented = real_names(got["lessons"], text)
    taught, electives = lessons(got, classes, batches, u["rooms"], text)
    taught += listed
    here = [(x["teacher"].strip().lower(), set(x["days"])) for x in r["away"] + r["comes_only"] if x["days"]]
    names = list(dict.fromkeys(t for n in taught for t in n["teachers"]))
    for x in r["away"] + r["comes_only"]:
        said = [t for t in names if re.search(rf"\b{re.escape(t.split()[-1])}\b", x["words"], re.I)]
        if len(said) == 1 and x["teacher"].split()[-1:] != said[0].split()[-1:] and not re.search(rf"\b{re.escape((x['teacher'].split() or ['?'])[-1])}\b", x["words"], re.I):
            x["teacher"] = said[0]
    for t in names:  # "Ravi can take at most 4 periods a day" is plain enough to read here
        m = re.search(rf"\b{re.escape(t.split()[-1])}\b[^.\n]{{0,40}}\b(?:at most|max\w*|not more than|no more than|only up to|up to)\s*(?:of )?(\d{{1,2}})\s*(?:periods?|hours?|hrs?|classes|lessons)?\s*(?:a|per|in a|each|every)\s*day", own, re.I)
        if m and not any(x["teacher"].split()[-1:] == t.split()[-1:] for x in r["teacher_limit"]):
            r["teacher_limit"].append({"teacher": t, "periods_a_day": int(m[1])})
    teachers = rules(r, days, rows, text)
    for n in taught:
        # the days on which its teacher comes are the teacher's, not a wish about the lesson
        told = any(n["subject"].lower() in s.lower() and set(n["only_days"]) <= set(days_in(s)) for s in re.split(r"[.;](?:\s|$)|\n", text))
        if n["only_days"] and not told and any((t.strip().lower(), set(n["only_days"])) in here for t in n["teachers"]):
            n["only_days"] = []
        n["only_periods"] = [-1 if rows and p > len(rows) else p for p in n["only_periods"]]
    for x in r["only_periods"]:
        if not _placed(text, x["subject"]):
            continue
        for n in taught:
            if n["subject"].lower() == x["subject"].lower() and not n["only_periods"]:
                n["only_periods"] = _at(x["periods"])
    if r["subject_once_a_day"]:
        for n in taught:
            if n["periods_each"] == 1:
                n["max_per_day"] = 1
    full = bool(u["timings"] and u["classes"] and taught)  # everything is here: this is a new timetable, not an addition
    return {"kind": "change", "start_over": full, "school_name": u["school_name"], "days": u["days"], "timings": u["timings"], "classes": u["classes"], "rooms": u["rooms"], "teachers": teachers,
            "lessons": taught, "electives": electives, "replace": [], "remove": [], "show": [], "not_supported": [x for x in r["not_possible"] if x.strip()], "left_out": invented}
