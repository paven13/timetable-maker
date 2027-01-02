"""Rules that are plain enough to read without the language model: daily limits, before lunch, last periods, who takes which class, class teachers.

The small model mixes these up when a message holds many of them. They are read here from the words themselves and win over what the model said.
"""
import math
import re

from core import WEEK

NUMBER = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten".split())} | {"once": 1, "twice": 2, "thrice": 3, "single": 1}
N = r"(\d{1,2}|once|twice|thrice|one|two|three|four|five|six)"
A_DAY = r"(?:in )?(?:a|per|each|every|one|the same|same|any|on one|on a)\s*day"
LIMITS = (  # (pattern, what the number means)
    (rf"\b(?:not|no|never|don'?t|cannot|can'?t)\b[^.;]{{0,60}}?\bmore than {N}\b[^.,;]{{0,60}}?{A_DAY}", 0),
    (rf"\b(?:not|no|never|don'?t|cannot|can'?t|shouldn'?t)\b[^.;]{{0,60}}?\b(twice|two times|2 times|repeat\w*)\b[^.,;]{{0,20}}?(?:{A_DAY}|on (?:one|a|the same) day)", 1),
    (rf"\b(?:max(?:imum)?\.?(?: of)?|at ?most|up ?to|only|limit(?:ed)?(?: to)?|not over)\s+{N}\b[^.,;]{{0,60}}?{A_DAY}", 0),
    (rf"\b{N}(?: times?| periods?| hours?)?\s*{A_DAY}\s*(?:max(?:imum)?|at most|only)\b", 0),
    (rf"\b(once)\s+{A_DAY}", 0))
OTHERS = r"\b(?:(?:all |the )*(?:other|remaining|rest of the|rest|same|every|each|all|any|no|a|one)(?: \w+)? (?:subject|lesson)s?|(?:all |the )?others|everything else|the rest)\b"
PEOPLE = r"\b(?:teachers?|staff|faculty|nobody|no one|everyone|everybody|sir|mam|madam|class(?:es)?|sections?|students?)\b"
ONE_LAB = r"\b(?:at most|only|max\w*(?: of)?|not? more than)\s+(?:1|one)\s+(?:lab(?:oratory)?|(?:2|3)[ -]periods? session)\b[^.]{0,30}\bday\b|\bno two labs?\b[^.]{0,30}\bday\b"
DAYS = r"(mon|tue|wed|thu|fri|sat|sun)[a-z]*"
CLASS_TEACHER = r"\b(?:class|home ?room|form)[ -]?(?:teacher|in-?charge|advis[eo]r|tutor)s?\b"
NOT = r"\b(?:not|no|never|avoid|don'?t|cannot|can'?t|shouldn'?t|without)\b"
MUST = r"\b(?:only|must|always|should|can be|has to|have to|needs? to|either)\b"


_ONES = "one two three four five six seven eight nine".split()
_WORDS = {w: i for i, w in enumerate(_ONES + "ten eleven twelve".split(), 1)}
for _t, _v in zip("twenty thirty forty fifty sixty".split(), range(20, 70, 10)):
    _WORDS.update({_t: _v, **{f"{_t}-{o}": _v + i for i, o in enumerate(_ONES, 1)}, **{f"{_t} {o}": _v + i for i, o in enumerate(_ONES, 1)}})
_W = r"(?<!\blab )(?<!\broom )\b(?:%s)\b" % "|".join(sorted(_WORDS, key=len, reverse=True))
_COUNTED = (rf"{_W}(?=[\s-]+(?:minutes?|mins?|periods?|hours?|sessions?|times|continuous|consecutive|in\s+a\s+row|lab sessions?|in the (?:morning|afternoon)|o'?clock)\b)"
            rf"|\bperiods?\s+(?:(?:can|must) be\s+|(?:are|is)\s+)?(?:(?:{_W}|\d+)(?:\s*(?:,\s*or|,\s*and|,|or|and|to|-)\s*)?)+")


def digits(text):
    """"fifty minutes" and "periods one to four" with digits, which the rest of the code can read."""
    text = re.sub(r"\b(at|from|by|starting|starts|begins)\s+(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)[ -](thirty|fifteen|forty[ -]five)\b",
                  lambda m: f"{m[1]} {_WORDS[m[2].lower()]}:{_WORDS[m[3].lower().replace('-', ' ')]}", text, flags=re.I)
    text = re.sub(r"\b(?:one|an|1)[ -]hour(?= each\b)|(?<=periods of )(?:one|an|1) hour\b", "60 minutes", text, flags=re.I)
    text = re.sub(rf"\b((?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day (?:has|have) only) ({_W}|\d+)(?=\s*(?:[.;,]|$))",
                  lambda m: f"{m[1]} {_WORDS.get(m[2].lower(), m[2])} periods", text, flags=re.I)
    number = lambda m: re.sub(_W, lambda w: str(_WORDS[w[0].lower()]), m[0], flags=re.I)
    return re.sub(_COUNTED, number, text, flags=re.I)


def unwrap(text):
    """Text copied from a page breaks lines in the middle of a sentence."""
    out = []
    for line in text.split("\n"):
        last = out[-1].rstrip() if out else ""
        follows = re.match(r"\s*[a-z(\d]", line) and not re.match(r"\s*[\w -]{1,20}\s*(?::|\s[-–]\s)", line)
        if last and line.strip() and (last.endswith(",") and not re.match(r"\s*[\w -]{1,20}:", line) or len(last) >= 45 and not re.search(r"[.:;!?]$", last) and follows or re.search(r"\b(?:only|and|or|for|to|the|of|with|on|in|at|by|from|is|are|has)$", last)):
            out[-1] = last + " " + line.strip()
        else:
            out.append(line)
    return "\n".join(out)


def plain_name(name):
    """"Hari sir" is Hari."""
    return re.sub(r"(?<=\w)\W+(?:sir|mam|ma'?am|madam|miss)\.?\s*$", "", str(name), flags=re.I)


def sentences(text):
    return [s.strip() for s in re.split(r"[.;!](?:\s|$)|\n", unwrap(text)) if s.strip()]


def days_in(text):
    """"Monday to Friday" and "Tuesday and Thursday", in the order of the week."""
    out = set()
    def span(m):
        a, z = (WEEK.index(m[i][:3].title()) for i in (1, 2))
        out.update(WEEK[a:z + 1])
        return " "
    rest = re.sub(rf"\b{DAYS}\s*(?:to|till|through|-|–)\s*{DAYS}\b", span, text, flags=re.I)
    out.update(m[1][:3].title() for m in re.finditer(rf"\b{DAYS}\b", rest, re.I))
    return [d for d in WEEK if d in out]


def short_days(text):
    """{"Sat": 4} from "Monday to Friday 8 periods, Saturday only 4 periods", and the periods of the other days."""
    found = []
    day = rf"(?:{DAYS}(?:\s*(?:to|-|–|and|,|&)\s*{DAYS})*)"
    for s in sentences(text):
        for m in re.finditer(rf"\b(?P<d>{day})\b[^.,;\d]{{0,25}}?(?P<n>\d{{1,2}})\s*periods?\b(?!\s*(?:continuous|in a row|of \w+ lab))|\b(?P<n2>\d{{1,2}})\s*periods?\s*(?:a day\s*)?(?:on|from|for)\s*(?P<d2>{day})\b", s, re.I):
            ds, n = days_in(m["d"] or m["d2"]), int(m["n"] or m["n2"])
            if 1 <= n <= 14 and not re.search(r"\b(?:last|first|max\w*|most|teach\w*|take\w*)\b", m[0], re.I):
                found.append((ds, n))
    if len(found) < 2 or len({n for _, n in found}) < 2:
        only = [(ds, n) for ds, n in found if len(ds) <= 2 and re.search(r"\b(?:only|half)\b", text, re.I)]
        return {d: n for ds, n in only for d in ds}, None
    usual = max(found, key=lambda x: len(x[0]))
    return {d: n for ds, n in found if n != usual[1] for d in ds}, usual[1]


def _spots(names, text, kind):
    """[(start, end, kind, name)] of known names; the longest names win, so "Computer lab" is not "Computer"."""
    out = []
    for name in sorted(names, key=len, reverse=True):
        for m in re.finditer(rf"(?<!\w){re.escape(name)}(?!\w)", text, 0 if len(name) == 1 else re.I):
            if not any(a < m.end() and m.start() < b for a, b, *_ in out):
                out.append((m.start(), m.end(), kind, name))
    return out


def _nearest(spots, start, end, text):
    """What a rule is about: named inside it, else just before it, else just after it."""
    inside = [s for s in spots if s[0] >= start and s[1] <= end]
    before = [s for s in spots if s[1] <= start]
    after = [s for s in spots if s[0] >= end]
    first = inside or before[-1:] or after[:1]
    if first and first[0][2] == "subject":  # "Maths and Science only before lunch"
        chain = [first[0]]
        for s in reversed(before if first == before[-1:] else []):
            if s[2] == "subject" and s[1] <= chain[-1][0] and chain[-1][3] != s[3] and re.fullmatch(r"\s*(?:,|and|&|or|, and)?\s*", text[s[1]:chain[-1][0]]):
                chain.append(s)
        return chain + [s for s in inside[1:] if s[2] == "subject"]
    return first[:1]


RULE = r"\b(?:not|no|never|only|must|cannot|can'?t|don'?t|avoid|at most|at least|max(?:imum)?|min(?:imum)?|in a row|consecutive|back to back|leaves|before|after)\b"
ALWAYS = r"\bonly (?:1|one) (?:class|lesson|subject|teacher)\b|\b(?:one|1) (?:class|lesson) (?:at a time|in any period)\b|\b(?:never|not|cannot) cross\w*\b"
AWAY = r"\b(?:available|free|leave[sd]?|meeting|comes?|goes|away|absent|busy|off|take|teach)\b"


def unapplied(text, d, used):
    """Rule sentences that I cannot show were applied. A false warning is better than a rule lost in silence."""
    subjects = {n["subject"] for n in d["lessons"]}
    starts = "|".join(map(re.escape, subjects)) or "(?!)"
    out = []
    for s in sentences(text):
        s, whole = s.strip(" -*•\t"), s
        if whole in used or s in used or s.endswith(("?", ":")) or not re.search(RULE, s, re.I) or re.search(ALWAYS, s, re.I) or re.search(CLASS_TEACHER, s, re.I):
            continue
        if re.match(rf"(?:\d+[.)]\s*)?(?:{starts})\s*[,:(]", s, re.I) or re.search(r"\b(?:periods?|hours?) a week\b|\b(?:break|lunch) (?:is|of|\d+)\b|\beach period\b|\bperiods? of \d+|\bstarts? at\b|\bsaturday only \d+ periods\b|\bhas only \d+ periods\b", s, re.I):
            continue  # a line of the lesson list, or the timings
        if re.match(r"only [^:]{1,30}:", s, re.I):
            continue  # "Only 12 Biology: Botany 4, ..." heads a list
        if not re.search(r"\bin a row\b|consecutive|back to back", s, re.I):
            who = [t for t in d["teachers"] if re.search(rf"(?<!\w){re.escape(re.sub(r'^(?:mr|mrs|ms|dr|prof)\b\.?\s*', '', t['name'], flags=re.I))}(?!\w)", s)]
            if who and all(t.get("unavailable") and re.search(AWAY, s, re.I) or t.get("max_per_day") and re.search(r"\bday\b|daily", s, re.I) for t in who):
                continue
            named = [n for n in d["lessons"] if re.search(rf"(?<!\w){re.escape(n['subject'])}(?!\w)", s, re.I)]
            if not who and named and any(n["periods"] or n["days"] or n["max_per_day"] for n in named):
                continue
        out.append(s)
    return list(dict.fromkeys(out))


ROW = re.compile(r"^\W*(period\s*\w+|break|lunch|interval|recess)\b[^\d\n]{0,12}?(\d{1,2})[.:](\d{2})\s*(?:to|-|\u2013)\s*(\d{1,2})[.:](\d{2})\W*$", re.I | re.M)


def listed_timings(text, d):
    """"Period one 8.45 to 9.35", one row to a line: the day is exactly these rows, whatever the model made of them."""
    found = list(ROW.finditer(text))
    rows = []
    for m in found:
        a, b = (f"{int(h) + 12 if int(h) < 7 else int(h):02}:{mm}" for h, mm in (m.group(2, 3), m.group(4, 5)))  # 1.25 is 13:25
        rows.append({"start": a, "end": b, "break": not m[1].lower().startswith("period")})
    lessons = sum(not r["break"] for r in rows)
    if lessons < 3 or len(d["timings"]) != 1 or [r["start"] for r in rows] != sorted({r["start"] for r in rows}):
        return []  # a second list (another day or another set of classes) is left to the reader
    t = d["timings"][0]
    t["periods"] = rows
    for day, short in (t.get("exceptions") or {}).items():
        keep = sum(not r["break"] for r in short)
        t["exceptions"][day] = [r for i, r in enumerate(rows) if sum(not x["break"] for x in rows[:i + 1]) <= keep]
    # "a session is in periods 1 to 3" may run over a tea break; lunch still stops it
    number = [i for i, r in enumerate(rows) if not r["break"]]
    for s in re.split(r"[.\n]", text):
        if re.search(r"\b(?:labs?|sessions?|projects?|blocks?)\b", s, re.I):
            for a, z in re.findall(r"\b(\d)\s*(?:to|-)\s*(\d)\b", s):
                if 0 < int(a) < int(z) <= len(number):
                    inside = rows[number[int(a) - 1]:number[int(z) - 1]]
                    if any(r["break"] and _minutes(r["end"]) - _minutes(r["start"]) < 30 for r in inside):
                        d["sessions_cross_short_breaks"] = True
    return [m[0] for m in found]


def _minutes(clock):
    h, m = clock.split(":")
    return int(h) * 60 + int(m)


def apply_wishes(text, d):
    """Changes d. Returns (touched lessons, sentences understood, assumptions, problems, the user's own sentences that were used)."""
    touched, said, assumed, problems, used = [], [], [], [], []
    if not d["lessons"] or not text:
        return touched, said, assumed, problems, used
    if listed_timings(text, d):
        said.append("The periods and breaks are exactly the ones you listed.")
    subjects = {n["subject"] for n in d["lessons"]}
    classes = [c["name"] for c in d["classes"]]
    called = {}  # how a teacher may be written -> the name in the data
    for t in d["teachers"]:
        called[t["name"]] = t["name"]
        short = re.sub(r"^(?:mr|mrs|ms|miss|dr|prof|professor)\b\.?\s*", "", t["name"], flags=re.I)
        called.setdefault(short, t["name"])
    of = lambda s: [n for n in d["lessons"] if n["subject"] == s]
    explicit, general, chosen, first_days, leaders, sole = {}, None, {}, None, {}, {}
    times = d["timings"][0] if d["timings"] else {"periods": []}
    rows = times["periods"]
    rests = [(i, p) for i, p in enumerate(rows) if p["break"]]
    size = lambda p: int(p["end"][:2]) * 60 + int(p["end"][3:]) - int(p["start"][:2]) * 60 - int(p["start"][3:])
    lunch = max(rests, key=lambda x: size(x[1]))[0] if rests else None
    morning = sum(not p["break"] for p in rows[:lunch]) if lunch is not None else None
    total = sum(not p["break"] for p in rows)
    klass = "|".join((re.escape(c) if len(c) == 1 else f"(?i:{re.escape(c)})") for c in sorted(classes, key=len, reverse=True)) or "(?!)"
    group = rf"(?:(?i:class|section|classes|sections|both|only)\s+)*(?:{klass})(?!\w)(?:\s*(?:,|&|/|(?i:and))\s*(?:(?i:and|section|class)\s+)?(?:{klass})(?!\w))*"

    for s in sentences(text):
        if s.endswith("?"):
            continue
        named = _spots(classes, s, "class")  # "11 Science" is a class, not Science
        outside = lambda xs: [x for x in xs if not any(a <= x[0] and x[1] <= b for a, b, *_ in named)]
        people = sorted(_spots(called, s, "teacher"))
        spots = sorted(outside(_spots(subjects, s, "subject")) + people + [(m.start(), m.end(), "others", "") for m in re.finditer(OTHERS, s, re.I)]
                       + [(m.start(), m.end(), "people", "") for m in re.finditer(PEOPLE, s, re.I)])
        spots = [x for x in spots if not any(y is not x and y[0] <= x[0] and x[1] <= y[1] and y[1] - y[0] > x[1] - x[0] for y in spots)]
        leading = re.search(CLASS_TEACHER, s, re.I)
        # "A faculty member teaches at most 5 a day", not the lesson line "Maths, faculty Ravi, at most 1 a day"
        everyone = re.search(r"^\W*(?:(?:a|no|each|every|all)\s+)?(?:faculty|teacher|staff|lecturer)s?(?:\s+members?)?\s+(?:teach(?:es)?|can|takes?|should|must|may|has|have|will)\b|\b(?:nobody|no one)\b", s, re.I)
        if everyone and (m := re.search(r"\b(?:at most|max(?:imum)?(?: of)?|(?:not|never) more than)\s+(\d{1,2})\s*(?:periods?|hours?|classes)?\s*(?:a|per|each) day\b", s, re.I)):
            for t in d["teachers"]:
                t["max_per_day"] = int(m[1])
            said.append(f"Every teacher: at most {m[1]} periods a day.")
            used.append(s)
        if m := re.search(r"\b(?:never|not|no)\b[^.;]{0,20}?\bmore than (\d)\b[^.;]{0,15}?\bin a row\b|\b(?:at most|max(?:imum)?(?: of)?) (\d)\b[^.;]{0,15}?\bin a row\b", s, re.I):
            d["max_in_a_row"] = int(m[1] or m[2])
            said.append(f"No teacher has more than {d['max_in_a_row']} periods in a row.")
            used.append(s)
        if m := re.match(r"\W*(lab|project)s?\b(?: sessions?)?(?: periods?)? (?:can be|is|are|must be)\b(?: in)?(?: periods?)?", s, re.I):
            pairs_of = [(int(a), int(z)) for a, z in re.findall(r"\b(\d)\s*(?:and|to|-)\s*(\d)\b", s[m.end():])]
            if len(pairs_of) > 1 and all(a < z for a, z in pairs_of):
                d.setdefault("block_starts", {})[m[1].lower()] = sorted(a for a, _ in pairs_of)
                said.append(f"A {m[1].lower()} can start only in period {', '.join(str(a) for a, _ in sorted(pairs_of))}.")
                used.append(s)
        if (m := re.search(r"\b(labs?|projects?)(?: and (labs?|projects?))? (?:are |is )?(?:never|not) (?:held )?on\b(.*)", s, re.I)) and days_in(m[3]):
            kinds = [k.lower().rstrip("s") for k in (m[1], m[2]) if k]
            for n in d["lessons"]:
                if n["length"] > 1 and any(k in n["subject"].lower() for k in kinds):
                    n["days"] = [x for x in d["days"] if x not in days_in(m[3])]
                    touched.append(n)
            said.append(f"No {' or '.join(kinds)} on {', '.join(days_in(m[3]))}.")
            used.append(s)
        if (m := re.search(r"\bperiods? (\d) and (\d)\b", s, re.I)) and int(m[2]) == int(m[1]) + 1 and (on := days_in(s)) and not re.search(r"\bonly\b|\bor\b|" + NOT, s[:m.end()], re.I):  # "..., no faculty" comes after
            for x in spots:
                for n in of(x[3]) if x[2] == "subject" else []:
                    n.update(per_week=len(on), length=2, periods=[int(m[1]), int(m[2])], days=on)
                    touched.append(n)
                    used.append(s)
        if re.search(ONE_LAB, s, re.I):
            d["one_lab_a_day"] = "session" if re.search(r"periods? session", s, re.I) else True
            said.append("A class has at most 1 lab or long session a day.")
            used.append(s)

        # who takes which class
        pairs = []
        for k, (a, b, _, name) in enumerate(people):
            stop = people[k + 1][0] if k + 1 < len(people) else len(s)
            m = re.match(rf"\W{{0,3}}(?:(?i:sir|mam|maam|madam)\b\W*)?(?P<gap>[^,.]{{0,40}}?)\b(?:(?i:for|to|in|of|takes|teaches|handles)) (?P<who>{group})", s[b:stop])
            if m and not re.search(r"\b(?:not|never|except|free|leave|away)\b|\band\s*$", m["gap"], re.I):
                pairs.append((a, b + m.end(), called[name], [c for c in classes if re.search(rf"(?<!\w)(?:{re.escape(c) if len(c) == 1 else '(?i:' + re.escape(c) + ')'})(?!\w)", m["who"])]))
        if leading:
            given = _spots(classes, s, "class")
            if not pairs and people and len(people) == len(given):  # "9A class teacher - Mary", "class teacher of 9B is Selvam"
                pairs = [(0, 0, called[p[3]], [c[3]]) for p, c in zip(people, sorted(given))]
            for _, _, t, cs in pairs:
                leaders.update({c: t for c in cs})
            if re.search(r"\b(?:first|1st)\s*(?:period|hour)\b|\bperiod (?:1|one)\b", s, re.I):
                first_days = days_in(s) or list(d["days"])
                used.append(s)
            continue
        for a, b, kind, name in spots:
            if kind == "subject" and (m := re.match(r"\s+by\s+(?!(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday)\b)((?:(?:Dr|Mr|Mrs|Ms|Prof)\.? )?[A-Z]\w+)(?!\s+(?:for|in|to)\b)(?!\w)", s[b:])):
                sole.setdefault(name, set()).add(called.get(m[1], m[1]))
        for a, b, t, cs in pairs:
            about = [x for x in spots if x[2] == "subject" and x[0] < b] or [x for x in spots if x[2] == "subject"][:1]
            if about:
                for c in cs:
                    chosen.setdefault((about[-1][3], c), []).append(t)

        # how often a day
        for i, (pattern, fixed) in enumerate(LIMITS):
            for m in re.finditer(pattern, s, re.I):
                number = fixed or NUMBER.get(m[1].lower()) or int(m[1])
                about = _nearest(spots, m.start() if i not in (0, 1) else m.end(1), m.end(), s) if i not in (0, 1) else [x for x in spots if m.start() - 40 <= x[0] < m.end() and x[2] in ("subject", "others", "teacher")][:1] or _nearest(spots, m.start(), m.end(), s)
                if not any(x[2] in ("subject", "others") for x in about):  # a list line starts with its subject
                    about = [x for x in spots if x[2] == "subject" and re.fullmatch(r"[\s\-*•\d.)]*", s[:x[0]]) and re.match(r"\s*[,:(]", s[x[1]:])] or about
                for _, _, kind, name in about:
                    if kind in ("subject", "others"):
                        used.append(s)
                    if kind == "subject":
                        explicit.setdefault(name, number)
                    elif kind == "others":
                        general = number

        # which periods
        halves, spot = [], None
        for m in re.finditer(r"\b(?:before|after)\s+(?:the\s+)?(?:lunch|noon)\b|\bin (?:the )?(mornings?|afternoons?)\b|\b(mornings?|afternoons?) only\b", s, re.I):
            early = bool(re.search(r"before|morning", m[0], re.I)) != bool(re.search(NOT, s[:m.start()], re.I))
            if morning and morning < total:
                halves.append((m, list(range(1, morning + 1)) if early else [p - total for p in range(morning, total)]))
        if m := re.search(rf"\b(first|last)\s+{N}\s*(?:periods?|hours?)\b", s, re.I):
            many = NUMBER.get(m[2].lower()) or int(m[2])
            if re.search(MUST, s, re.I) and not re.search(NOT, s, re.I) and many < max(total, 2):
                spot = (m, list(range(1, many + 1)) if m[1].lower() == "first" else list(range(-many, 0)))
        if m := re.search(r"\bperiods?\s+\d{1,2}(?:\s*(?:,\s*or|,\s*and|,|or|and|/|to|-)\s*(?:periods?\s+)?\d{1,2})+\b|\b\d{1,2}(?:st|nd|rd|th)\s*(?:,|or|and|/|to|-)\s*\d{1,2}(?:st|nd|rd|th)\s+periods?\b", s, re.I):
            found = [int(x) for x in re.findall(r"\d+", m[0])]
            if found == sorted(set(found)) and found[-1] <= max(total, 1) and not re.search(NOT, s, re.I):
                spot = (m, list(range(found[0], found[1] + 1)) if len(found) == 2 and re.search(r"\bto\b|-", m[0]) else found)
        # "History should not be in the first period" allows every period but that one
        if total > 1 and (m := re.search(r"\b(?:not|never|no)\b[^.;,]{0,25}?\b(first|last)\s+(?:(\d)\s+)?(?:period|hour)s?\b", s, re.I)):
            many = int(m[2] or 1)
            if many < total:
                spot = (m, list(range(many + 1, total + 1)) if m[1].lower() == "first" else list(range(1, total - many + 1)))
        for spot in [spot] if spot else halves:
            on = days_in(s)
            things = [x for x in spots if x[2] != "people"]  # "PT for each class, only after lunch" is about PT
            for _, _, kind, name in _nearest(things, spot[0].start(), spot[0].end(), s):
                for n in of(name) if kind == "subject" else []:
                    if n["length"] <= len(spot[1]) and not (n["length"] > 1 and n["days"]):
                        n["periods"] = spot[1]
                        n["days"] = on if on and set(on) < set(d["days"]) else n["days"]
                        touched.append(n)
                        used.append(s)

    for n in d["lessons"]:
        cls = {g.split(":")[0] for g in n["groups"]}
        who = [t for c in cls for t in chosen.get((n["subject"], c), [])]
        if who and not n["together"]:
            n["teachers"] = list(dict.fromkeys(who))
            touched.append(n)
        one = sole.get(n["subject"], set())
        if len(one) == 1 and not n["together"] and n["teachers"] != list(one) and not any(k[0] == n["subject"] for k in chosen):
            n["teachers"] = list(one)
            if not any(t["name"] in one for t in d["teachers"]):
                d["teachers"].append({"name": next(iter(one)), "unavailable": "", "max_per_day": 0})
            touched.append(n)
        limit = explicit.get(n["subject"]) or (general if n["length"] == 1 and not n["together"] else None)
        if limit:
            n["max_per_day"] = limit
            touched.append(n)
        on = len(n["days"] or d["days"])
        if n["max_per_day"] and n["max_per_day"] * on < n["per_week"] and n["subject"] not in explicit:
            n["max_per_day"] = math.ceil(n["per_week"] / on)
            touched.append(n)
            line = f"{n['subject']} is {n['per_week']} times a week on {on} days, so it may come {n['max_per_day']} times on a day."
            if line not in assumed:
                assumed.append(line)

    for c in d["classes"]:
        if c["name"] in leaders:
            c["class_teacher"] = leaders[c["name"]]
        t = c.get("class_teacher")
        if t and first_days is not None:
            c["class_teacher_days"] = [x for x in first_days if x in d["days"]]
        if t and (c["name"] in leaders or first_days is not None):
            on = c.get("class_teacher_days") or []
            said.append(f"Class teacher of {c['name']}: {t}" + (f", takes the 1st period on {', '.join(on)}." if on else "."))
            have = sum(n["per_week"] for n in d["lessons"] if t in n["teachers"] and any(g.split(":")[0] == c["name"] for g in n["groups"]))
            if have < len(on):
                c["class_teacher_days"] = on[:have]
                problems.append(f"{t} teaches {c['name']} only {have} times a week, so {t} cannot take the 1st period on {len(on)} days. I used {have} days." if have else
                                f"{t} is the class teacher of {c['name']} but has no subject there. Which subject does {t} teach in {c['name']}?")
    return touched, said, assumed, problems, list(dict.fromkeys(used))
