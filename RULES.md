# Rules and algorithm

What the timetable maker must follow. `tests/` checks the main ones; change a rule here and in its test together.

## Steps

1. **Numbers.** Number words that count something become digits ("fifty minutes", "periods one to four"). Names such as "Lab One" stay. (`wishes.digits`)
2. **Route.** A message of 220+ characters with 4+ digits that is not a question is a set-up: it is read in parts (`digest.py`). Anything else is read with one short prompt (`chat.py`).
3. **Read.** The language model only copies what is said: hours and classes, then lessons block by block, then absences.
4. **Correct.** Code wins over the model where the words are plain (`digest.py`, `wishes.py`).
5. **Check the load.** If a teacher, class or room needs more periods than it has, say so and stop. (`core.py`)
6. **Solve.** OR-Tools CP-SAT places every lesson under all hard rules, then improves the preferences. (`solver.py`)
7. **Verify.** A separate checker re-checks every timetable. A failed check is never shown as a result. (`core.check`)
8. **If impossible,** name the rules that clash.

## Hard rules (never broken)

- A teacher, a class or batch, and a room hold one lesson at a time (a room may be set to hold more).
- Every lesson is placed exactly as often as asked.
- A block of periods (lab) never crosses a break.
- Nobody is placed when away.
- "At most N a day" for a subject or a teacher.
- A lesson stays in its allowed days and periods, such as "library only in periods 5, 6 or 7".
- "At most one lab session a day" for a class.
- Lessons chosen between (electives) run at the same time.
- A class teacher takes the 1st period on the days asked.
- A pinned lesson stays where it was put.

## Reading rules

- A block headed with one class ("Class III-B:") is about that class.
- A lesson line's limit ("Maths, faculty Ravi, at most one a day") is about the subject, not the teacher.
- "One session a week of three continuous periods" is one block of 3, not three blocks.
- "Available only in periods 1 to 4" means away in all other periods.
- A lab is a subject whose name has lab, laboratory, practical or workshop.

## Preferences (followed where possible)

Fewer free periods inside a class day, fewer teacher gaps, subjects spread over the week, hard subjects early, fair teacher load.

## Known limits

- A wish in words the code does not know can be dropped without a warning. Always read "What I understood".
- "Available only in periods" is read from long messages only, and only as a range.
- The model can misread a new wording. The solver and checker guard the rules that were read, not the reading.
