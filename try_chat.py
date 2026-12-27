"""Checks the language model on real messages: python try_chat.py [case number]"""
import json
import sys
import time

import chat

STARTER = """We are open Monday to Friday, 8:30 to 3:30, 7 periods a day with lunch from 12:00 to 12:40.
Classes are 9A, 9B and 10A.
Ravi teaches Maths 6 times a week to all classes. Sita teaches English 5 times a week to all classes.
John teaches Physics 4 times a week to 9A, 9B and 10A, plus a 2-period Physics lab once a week in the Physics lab.
Meena teaches History 3 times a week to all classes. Omar teaches Sports once a week to all classes, last period only.
Ravi is not free on Friday afternoon."""
CASES = [
    ("starter", None, STARTER),
    ("follow-ups", STARTER, "Ravi can't come on mondays before 10, and no teacher should have more than 5 periods a day. make saturday a half day till 12"),
    ("swap", STARTER, "replace Meena with Anita for history and show me 9B"),
    ("messy", None, "hi i want time table for my college 9am to 5pm mon-sat 8 periods lunch 1 hr after 4th. sections CSE-A CSE-B. subjects DBMS by Dr Kumar 4 hrs, OS by Lakshmi 4 hrs, Maths by Prof Rao 5 hrs. "
                    "DBMS lab 3 hours for each batch, 2 batches B1 B2 per section, in computer lab. dr kumar not available wednesday"),
    ("hello", None, "hello what can you do?"),
    ("odd", STARTER, "Maths must never be right after Sports, and exams start in March"),
    ("edit", STARTER, "Sita only comes mon to thu. English 4 per week for 10A only. add a new class 10B with the same maths and english"),
    ("time", STARTER, "start school at 9 instead and give a 10 minute break after 2nd period also"),
]
def try_file(path):
    from reader import read
    from solver import generate
    d = {}
    for p in read(open(path, "rb").read())["parts"]:
        t = time.time()
        r = chat.chat(p.get("text") or "See the picture.", d, document=True, image=p.get("image"))
        d = r["data"]
        print(f"\n=== {path} ({time.time() - t:.0f} s)", d["name"], *r["understood"], *r["assumed"], *r["problems"], r["unsupported"], sep="\n  ", flush=True)
    print(generate(d, 5)["status"], flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["file"]:
        for p in sys.argv[2:]:
            try_file(p)
        sys.exit()
    pick = [CASES[int(a)] for a in sys.argv[1:]] or CASES
    base = None
    for name, before, text in pick:
        if before and base is None:
            base = chat.chat(before, {})["data"]
        t = time.time()
        u = chat.ask_model(text, base if before else chat.blank())
        print(f"\n=== {name} ({time.time() - t:.0f} s)\n{json.dumps({k: v for k, v in u.items() if v})}")
        d, notes = chat.apply(base if before else {}, u)
        print(*[f"  {k}: {x}" for k, v in notes.items() for x in v], sep="\n")
        if not before and name == "starter":
            base = d
