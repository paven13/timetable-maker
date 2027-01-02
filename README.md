# Timetable generator

Makes clash-free timetables for any school or college from its own timings, teachers, rooms and rules.

**Start:** double-click `start.bat`, or run `.venv\Scripts\python app.py`, then open http://127.0.0.1:8000.
Fill in the four steps (timings, staff and rooms, classes and subjects, rules) and press Make the timetable. This needs no language model.
To type in your own words instead, press Use chat. Type the hours, classes, teachers, subjects and rules in the chat to get a timetable. Then type changes, or ask questions such as "who can cover for Sita on Monday first period?".
Hide panel hides the timetable while you chat; Show timetable brings it back. Times are shown in 12-hour form.
Attach an Excel file, PDF or photo with the paper clip or by dropping it on the page: a list of lessons or a finished timetable both work. Attach a picture and write "logo" to print it on every page.
To edit all rules in a sheet, use Print or save, Save all rules as Excel, and attach the changed file again.

Works for schools and colleges: sections, lab batches, electives that run at the same time, and combined lectures.

**Needs:** Python, and [Ollama](https://ollama.com/download) for the chat. `start.bat` downloads the language model (Qwen3.5 4B, about 3.4 GB) once. The first reply after a restart of the PC can take a few minutes while the model loads.
To use another model, set `TIMETABLE_MODEL`.

- `core.py`: input checks, and a separate checker that re-verifies every timetable
- `solver.py`: builds timetables with OR-Tools CP-SAT and explains clashing rules
- `chat.py`: the language model only reads the message and words the answers; merging, counting and "who is free" are plain code
- `digest.py`: reads a long description in short steps and works out hours, lessons and absences from it
- `wishes.py`: reads plain rules from the words without the model: daily limits, before lunch, last periods, who takes which class, class teachers
- `practice.py`: makes up descriptions whose right answer is known and scores the reading. `practice.py 20` for a short run, `practice.py --night 8` for a slow safe night run, `practice.py --again` to score the saved answers again after a code change. Create `practice/stop.txt` to stop a night run
- `try_chat.py`: checks the real model, `try_chat.py` for rules, `try_chat.py file <path>` for a file
- `facts.py`: looks up and counts the exact facts for each question
- `exam.py`: about 100 questions with checked answers for the real model, `exam.py cover free` runs only those groups
- `reader.py`: turns Excel, PDF and photo files into text, and counts the lessons in a timetable grid
- `excel.py`, `app.py`, `static/`: Excel files, local server, web pages (`static/setup.js` is the step-by-step form)
- `bench.py`: speed test with 150 teachers and 60 classes

**Tests:** `.venv\Scripts\python -m pytest tests`

School data stays in the browser and in saved files. The server stores nothing.
Before public hosting, add a request queue, upload limits and time limits.
