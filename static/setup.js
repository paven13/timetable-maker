"use strict";
// The step-by-step form: one plain question a page. It fills the same data the chat fills, so the solver is unchanged.
const STEPS = ["School day", "Classes", "Subjects", "Days off", "Finish"];
let step = 0, tab = "edit", picked = "";
const open = new Set(); // which "More options" boxes are open, so a redraw keeps them

const redraw = () => { save(); render(); };
// Anything that removes work can be undone.
function risky(text, change) {
  const old = JSON.stringify(S);
  change(); redraw();
  toast(text, () => { S = JSON.parse(old); redraw(); });
}
const list = text => [...new Set(text.split(",").map(x => x.trim()).filter(Boolean))];
const field = (label, input) => h("label", { class: "f" }, h("span", {}, label), input);
const text = (value, set, props = {}) => h("input", { value: String(value ?? ""), onchange: e => { set(e.target.value.trim()); save(); }, ...props });
const number = (value, set, props = {}) => text(value || "", v => set(v === "" ? 0 : Number(v)), { type: "number", min: "1", max: "100", ...props });
const pickOne = (value, options, set, props = {}) => h("select", { onchange: e => { set(e.target.value); save(); }, ...props },
  options.map(([v, label]) => h("option", { value: v, selected: v === (value ?? "") }, label)));
const remove = (label, action) => h("button", { class: "x", type: "button", "aria-label": label, title: label, onclick: action }, "×");
const add = (label, action) => h("button", { class: "btn", type: "button", onclick: action }, label);
const table = (heads, rows) => h("div", { class: "wide" }, h("table", {}, h("thead", {}, h("tr", {}, heads.map(x => h("th", {}, x)))), h("tbody", {}, rows.map(r => h("tr", {}, r.map(c => h("td", {}, c)))))));
const cell = (label, el) => (el.setAttribute("aria-label", label), el);

// Names are the ids, so a new name has to reach every place that used the old one.
function rename(kind, item, name) {
  const old = item.name;
  if (!name || name === old) return render();
  if (S[kind].some(x => x.name === name)) { toast(`"${name}" is already in the list.`); return render(); }
  item.name = name;
  const swap = x => x === old ? name : x;
  for (const l of S.lessons) {
    if (kind === "teachers") l.teachers = (l.teachers || []).map(swap);
    if (kind === "rooms" && l.room === old) l.room = name;
    if (kind === "classes") l.groups = (l.groups || []).map(g => { const [c, part] = g.split(":"); return c === old ? name + (part ? ":" + part : "") : g; });
  }
  for (const c of S.classes) { if (kind === "teachers") c.class_teacher = swap(c.class_teacher); if (kind === "rooms") c.home_room = swap(c.home_room); if (kind === "timings") c.timing = swap(c.timing); }
  if (picked === old) picked = name;
  redraw();
}
const nameBox = (kind, item, label) => h("input", { value: item.name || "", "aria-label": label, onchange: e => rename(kind, item, e.target.value.trim()) });

// A box that is closed until someone needs it.
const more = (key, title, ...kids) => h("details", { class: "more", open: open.has(key), ontoggle: e => e.target.open ? open.add(key) : open.delete(key) }, h("summary", {}, title), h("div", {}, kids));
const time = m => `${String(Math.floor(m / 60) % 24).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;

// ---- 1. the school day -----------------------------------------------------------------------
// The answers are kept, because a half-typed break (a period but no minutes yet) leaves no mark on the day.
// Rows edited by hand, or made by the chat, are read back instead.
const BREAKS = [["restAfter", "rest", "Morning break"], ["lunchAfter", "lunch", "Lunch"], ["eveAfter", "eve", "Evening break"]];
function quick(t) {
  if (t.quick && JSON.stringify(rows(t.quick)) === JSON.stringify(t.periods)) return t.quick;
  const q = { start: "09:00", minutes: 45, count: 0, restAfter: 0, rest: 0, lunchAfter: 0, lunch: 0, eveAfter: 0, eve: 0 };
  const gaps = [];
  for (const p of t.periods) {
    const length = mins(p.end) - mins(p.start);
    if (p.break) gaps.push([q.count, length]);
    else if (!q.count++) Object.assign(q, { start: p.start, minutes: length });
  }
  const lunch = gaps.reduce((best, g) => !best || g[1] > best[1] ? g : best, null);
  if (lunch) [q.lunchAfter, q.lunch] = lunch;
  const before = gaps.find(g => g !== lunch && g[0] < q.lunchAfter), after = gaps.find(g => g !== lunch && g[0] > q.lunchAfter);
  if (before) [q.restAfter, q.rest] = before;
  if (after) [q.eveAfter, q.eve] = after;
  return q;
}
function rows(q) {
  const out = [];
  let now = mins(q.start);
  for (let p = 1; p <= q.count; p++) {
    out.push({ start: time(now), end: time(now += q.minutes) });
    const gap = BREAKS.map(([at, length]) => q[at] === p ? q[length] : 0).find(x => x);
    if (gap && p < q.count) out.push({ start: time(now), end: time(now += gap), break: true });
  }
  return out;
}
const STANDARD = { start: "09:00", minutes: 45, count: 8, restAfter: 2, rest: 15, lunchAfter: 4, lunch: 40, eveAfter: 6, eve: 10 };
const newDay = q => ({ name: "Regular", periods: rows(q), exceptions: {}, quick: { ...q } });
function ensureTiming() {
  if (!S.timings.length) { S.timings.push(newDay(STANDARD)); S.sessions_cross_short_breaks = true; }
}
function dayStep() {
  const t = S.timings[0], q = quick(t);
  const change = next => risky("The school day was changed.", () => { t.quick = next; t.periods = rows(next); });
  const ask = (label, key, max) => field(label, h("input", { type: "number", min: "0", max: String(max), value: String(q[key]), onchange: e => {
    const next = { ...q, [key]: Math.max(0, Math.min(max, +e.target.value || 0)) };
    if (!next.count || !next.minutes) return render();
    change(next);
  } }));
  let n = 0;
  return [
    field("Name of your school or college", text(S.name, v => S.name = v)),
    h("fieldset", {}, h("legend", {}, "Which days are you open?"), ALL_DAYS.map(d => h("label", { class: "day" },
      h("input", { type: "checkbox", checked: S.days.includes(d), onchange: e => { S.days = ALL_DAYS.filter(x => x === d ? e.target.checked : S.days.includes(x)); redraw(); } }), h("span", {}, d)))),
    h("div", { class: "fields" },
      field("First period starts at", h("input", { type: "time", value: q.start, onchange: e => e.target.value && change({ ...q, start: e.target.value }) })),
      ask("Minutes in one period", "minutes", 180), ask("Periods in a day", "count", 20)),
    h("div", { class: "fields two" }, BREAKS.flatMap(([at, length, label]) => [ask(`${label}: after period`, at, 20), ask(`${label}: minutes`, length, 180)])),
    h("div", { class: "preview", "aria-label": "Your school day" }, t.periods.map(p => h("div", { class: p.break ? "gap" : "" },
      h("b", {}, p.break ? "Break" : `Period ${++n}`), h("span", {}, `${clock(mins(p.start))} to ${clock(mins(p.end))}`)))),
    more("day", "More options: uneven timings, a short Saturday, a second set of timings", timingBoxes()),
  ];
}
function timingBoxes() {
  return [S.timings.map((t, i) => h("div", { class: "box" },
    h("div", { class: "row" }, field("Name of this timing", nameBox("timings", t, "Name of this timing")), h("span", { class: "grow" }),
      i ? add("Delete timing", () => risky(`${t.name} deleted.`, () => S.timings.splice(i, 1))) : ""),
    rowsEditor(t.periods),
    Object.entries(t.exceptions ||= {}).map(([d, own]) => h("div", { class: "box" }, h("div", { class: "row" }, h("h3", {}, `${d} is different`), h("span", { class: "grow" }),
      add("Remove", () => risky(`${d} uses the normal hours again.`, () => delete t.exceptions[d]))), rowsEditor(own))),
    h("div", { class: "row" }, field("Different hours on", pickOne("", [["", "Choose a day"], ...S.days.filter(d => !t.exceptions[d]).map(d => [d, d])],
      d => { if (d) { t.exceptions[d] = structuredClone(t.periods); redraw(); } }))))),
    add("Add a second set of timings", () => { let k = 2; while (S.timings.some(t => t.name === `Timing ${k}`)) k++; S.timings.push({ name: `Timing ${k}`, periods: structuredClone(S.timings[0].periods), exceptions: {} }); redraw(); })];
}

const rowsEditor = rows => [table(["From", "To", "Break?", ""], rows.map((p, i) => [
  cell("Starts", text(p.start, v => p.start = v, { type: "time" })),
  cell("Ends", text(p.end, v => p.end = v, { type: "time" })),
  h("input", { type: "checkbox", "aria-label": "This is a break", checked: !!p.break, onchange: e => { p.break = e.target.checked; save(); } }),
  remove("Delete this row", () => risky("Row deleted.", () => rows.splice(i, 1)))])),
  add("Add a row", () => { const last = rows.at(-1)?.end || "09:00"; rows.push({ start: last, end: last }); redraw(); })];

// ---- 2. staff and rooms ------------------------------------------------------------------------
const addNames = (kind, value, make) => { for (const name of list(value)) if (!S[kind].some(x => x.name === name)) S[kind].push(make(name)); };
function adder(label, example, onAdd) {
  const box = h("input", { placeholder: example, "aria-label": label });
  const go = () => { if (box.value.trim()) { onAdd(box.value); redraw(); } };
  box.addEventListener("keydown", e => e.key === "Enter" && go());
  return h("div", { class: "row" }, field(label, box), add("Add", go));
}
function staffStep() {
  const used = (kind, name) => kind === "teachers" ? S.lessons.some(l => (l.teachers || []).includes(name)) : S.lessons.some(l => l.room === name);
  const drop = (kind, i, name) => () => used(kind, name) ? toast(`${name} is used in a subject. Change that subject first.`) : risky(`${name} deleted.`, () => S[kind].splice(i, 1));
  const away = x => cell("Not available", text(x.unavailable, v => x.unavailable = v, { placeholder: "Fri 13:00-17:00; Sat" }));
  return [
    h("h3", {}, "Teachers"),
    adder("Add teachers, separated by commas", "Aravind, Balaji, Cibi", v => addNames("teachers", v, name => ({ name }))),
    S.teachers.length ? table(["Name", "Most periods a day", "Not available", ""], S.teachers.map((t, i) => [
      nameBox("teachers", t, "Teacher name"), cell("Most periods a day", number(t.max_per_day, v => t.max_per_day = v)), away(t), remove(`Delete ${t.name}`, drop("teachers", i, t.name))])) : "",
    h("h3", {}, "Rooms and labs"),
    h("p", { class: "quiet" }, "Only needed when rooms are shared or limited. Rooms with the type Classroom are used for ordinary subjects."),
    adder("Add rooms, separated by commas", "Lab One, Lab Two", v => addNames("rooms", v, name => ({ name, type: /lab/i.test(name) ? "Lab" : "Classroom" }))),
    S.rooms.length ? table(["Name", "Type", "Lessons at once", "Not available", ""], S.rooms.map((r, i) => [
      nameBox("rooms", r, "Room name"), cell("Type", text(r.type, v => r.type = v)), cell("Lessons at once", number(r.holds || 1, v => r.holds = v || 1)), away(r), remove(`Delete ${r.name}`, drop("rooms", i, r.name))])) : "",
  ];
}

// ---- 2. classes ------------------------------------------------------------------------------
function classSettings(c) {
  return h("div", { class: "box" }, h("div", { class: "fields" },
    field("Class name", nameBox("classes", c, "Class name")),
    names("timings").length > 1 ? field("Timing", pickOne(c.timing, names("timings").map(t => [t, t]), v => c.timing = v)) : "",
    field("Class teacher takes first period", pickOne(c.class_teacher, [["", "No"], ...names("teachers").map(t => [t, t])], v => { c.class_teacher = v; c.class_teacher_days = v ? [...S.days] : []; })),
    field("Own room", pickOne(c.home_room, [["", "None"], ...names("rooms").map(r => [r, r])], v => c.home_room = v)),
    field("Lab batches", text((c.splits || []).map(s => s.join(", ")).join("; "), v => { c.splits = v.split(";").map(list).filter(s => s.length); render(); }, { placeholder: "B1, B2" }))));
}
function classesStep() {
  return [
    adder("Type a class name and press Add. You can type several with commas.", "6A, 6B, 7A", v => addNames("classes", v, name => ({ name, timing: S.timings[0].name, splits: [] }))),
    h("div", { class: "pills" }, S.classes.map(c => h("span", { class: "pill" }, c.name, remove(`Delete ${c.name}`, () => risky(`${c.name} and its own subjects deleted.`, () => {
      S.lessons = S.lessons.filter(l => { l.groups = l.groups.filter(g => g.split(":")[0] !== c.name); return l.groups.length; });
      S.classes.splice(S.classes.indexOf(c), 1); }))))),
    S.classes.length ? more("classes", "More options: class teacher, own room, lab batches", S.classes.map(classSettings)) : "",
  ];
}

// ---- 3. subjects ------------------------------------------------------------------------------
const inClass = (l, name) => (l.groups || []).some(g => g.split(":")[0] === name);
const newLesson = (cls, lab) => ({ id: newId(), subject: "", teachers: [], groups: [cls], per_week: lab ? 1 : 5, length: lab ? 2 : 1, max_per_day: 1 });
function lessonCard(l, c) {
  const parts = (c.splits || []).flat(), lab = (l.length || 1) > 1;
  const mine = l.groups.find(g => g.split(":")[0] === c.name), others = l.groups.filter(g => g.split(":")[0] !== c.name);
  const words = (value, set, placeholder) => h("input", { value, placeholder, onchange: e => { set(e.target.value); save(); render(); } });
  const checked = (value, ok, set) => { const all = list(value), good = all.map(ok).filter(x => x); if (good.length < all.length) toast(`"${value}" was not fully understood. Check the box.`); set(good); };
  return h("div", { class: "card-s" },
    h("div", { class: "line" },
      field("Subject", h("input", { value: l.subject, list: "subjects-list", placeholder: lab ? "Science lab" : "Maths", onchange: e => { l.subject = e.target.value.trim(); addNames("subjects", l.subject, name => ({ name })); save(); } })),
      field("Teacher", h("input", { value: (l.teachers || []).join(", "), list: "teachers-list", placeholder: "Name", onchange: e => { l.teachers = [...new Set(list(e.target.value).map(n => names("teachers").find(x => x.toLowerCase() === n.toLowerCase()) || n))]; addNames("teachers", l.teachers.join(","), name => ({ name })); render(); save(); } })),
      field(lab ? "Times a week" : "Periods a week", number(l.per_week, v => { l.per_week = v || 1; l.max_per_day = Math.ceil(l.per_week / (S.days.length || 1)); render(); })),
      lab ? field("Periods together", number(l.length, v => { l.length = v || 2; render(); })) : "",
      remove(`Delete ${l.subject || "this subject"}`, () => risky("Subject deleted.", () => S.lessons.splice(S.lessons.indexOf(l), 1)))),
    more(l.id, "More options",
      h("div", { class: "fields" },
        field("Room", pickOne(l.room || "", [["", "Any classroom"], ...[...new Set(S.rooms.map(r => r.type || "Classroom"))].filter(t => t !== "Classroom").map(t => [t, `Any ${t}`]), ...names("rooms").map(r => [r, r])], v => l.room = v)),
        field("Most times in one day", number(l.max_per_day, v => l.max_per_day = v)),
        field("Only in periods (1, 2 or -1 for last)", words((l.periods || []).join(", "), v => checked(v, x => Number.isInteger(+x) && +x, x => l.periods = x.map(Number)), "any")),
        field("Only on days", words((l.days || []).join(", "), v => checked(v, x => ALL_DAYS.find(d => x.toLowerCase().startsWith(d.toLowerCase())), x => l.days = x), "any")),
        parts.length ? field("Batch", pickOne(mine.split(":")[1] || "", [["", "Whole class"], ...parts.map(p => [p, p])], v => l.groups = [v ? `${c.name}:${v}` : c.name, ...others])) : "",
        field("Taught together with classes", words(others.join(", "), v => l.groups = [mine, ...list(v)], "none")),
        field("Runs at the same time as (type the same word)", text(l.together, v => l.together = v)))));
}
function copyFrom(from, to) {
  // Lessons shared by several classes already reach them through "together with", so they are not copied.
  const copies = S.lessons.filter(l => inClass(l, from) && l.groups.length === 1).map(l => ({ ...structuredClone(l), id: newId(), groups: [l.groups[0].replace(from, to)] }));
  risky(`Copied ${copies.length} subjects from ${from}. Check the teacher names.`, () => {
    S.lessons.push(...copies);
    const source = S.classes.find(c => c.name === from), target = S.classes.find(c => c.name === to);
    if (!target.splits?.length) target.splits = structuredClone(source.splits || []);
  });
}
// Periods one student sits through: batches run side by side, so only the fullest part of each split counts.
function weekPeriods(c, mine) {
  const sum = group => mine.filter(l => l.groups.includes(group)).reduce((n, l) => n + (l.per_week || 1) * (l.length || 1), 0);
  return (c.splits || []).reduce((n, split) => n + Math.max(0, ...split.map(p => sum(`${c.name}:${p}`))), sum(c.name));
}
function subjectsStep() {
  if (!S.classes.length) return [h("p", {}, "Add your classes first."), add("Go to Classes", () => { step = 1; render(); })];
  if (!S.classes.some(c => c.name === picked)) picked = S.classes[0].name;
  const c = S.classes.find(x => x.name === picked), mine = S.lessons.filter(l => inClass(l, c.name));
  const total = weekPeriods(c, mine);
  const t = S.timings.find(x => x.name === c.timing), week = S.days.reduce((n, d) => n + periodsOf(t, d).length, 0);
  const others = S.classes.filter(x => x !== c && S.lessons.some(l => inClass(l, x.name)));
  return [
    h("div", { class: "pills", role: "group", "aria-label": "Class" }, S.classes.map(x => h("button", { type: "button", class: "pill", "aria-pressed": String(x === c), onclick: () => { picked = x.name; render(); } }, x.name))),
    h("p", { class: total > week ? "notice bad" : "meter", role: total > week ? "alert" : null }, total > week ? `${c.name} has ${total} periods, but the week has only ${week}. Remove ${total - week}.` : `${c.name}: ${total} of ${week} periods filled`),
    !mine.length && others.length ? h("div", { class: "box" }, h("p", {}, `Is ${c.name} the same as another class?`), h("div", { class: "row" }, others.map(x => add(`Copy from ${x.name}`, () => copyFrom(x.name, c.name))))) : "",
    mine.map(l => lessonCard(l, c)),
    h("div", { class: "row" }, add("+ Add a subject", () => { S.lessons.push(newLesson(c.name)); redraw(); }), add("+ Add a lab", () => { S.lessons.push(newLesson(c.name, true)); redraw(); })),
    teacherLoads(),
    h("datalist", { id: "subjects-list" }, names("subjects").map(n => h("option", { value: n }))),
    h("datalist", { id: "teachers-list" }, names("teachers").map(n => h("option", { value: n }))),
  ];
}

// Shows at a glance what each teacher has, across all classes.
function teacherLoads() {
  const all = names("teachers").map(name => [name, S.lessons.filter(l => (l.teachers || []).includes(name) && l.subject)]).filter(x => x[1].length);
  return all.length ? h("div", { class: "box" }, h("h3", {}, "What each teacher has"),
    all.map(([name, mine]) => h("p", {}, h("b", {}, name), `: ${mine.map(l => `${l.subject} ${l.groups.join(" ")}`).join(", ")} (${mine.reduce((n, l) => n + (l.per_week || 1) * (l.length || 1), 0)} periods a week)`))) : "";
}

// ---- 4. days off -------------------------------------------------------------------------------
let off = { teacher: "", day: "", part: "all" };
function daysOffStep() {
  if (!names("teachers").length) return [h("p", {}, "Teachers appear here after you add subjects. If nobody has a day off, press Next.")];
  if (!names("teachers").includes(off.teacher)) off.teacher = names("teachers")[0];
  if (!S.days.includes(off.day)) off.day = S.days[0];
  const set = key => v => off[key] = v, split = () => {
    const rows = S.timings[0].periods, lunch = rows.filter(p => p.break).sort((a, b) => mins(b.end) - mins(b.start) - mins(a.end) + mins(a.start))[0];
    return lunch ? lunch.start : "12:00";
  };
  const items = t => (t.unavailable || "").split(";").map(x => x.trim()).filter(Boolean);
  const say = x => x.replace(/ 00:00-(\d\d:\d\d)/, " morning").replace(/ (\d\d:\d\d)-23:59/, " afternoon");
  return [
    h("div", { class: "fields" },
      field("Teacher", pickOne(off.teacher, names("teachers").map(n => [n, n]), set("teacher"))),
      field("is not free on", pickOne(off.day, S.days.map(d => [d, d]), set("day"))),
      field("when", pickOne(off.part, [["all", "All day"], ["am", "Before lunch"], ["pm", "After lunch"]], set("part")))),
    add("+ Add", () => {
      const t = S.teachers.find(x => x.name === off.teacher), item = off.day + (off.part === "am" ? ` 00:00-${split()}` : off.part === "pm" ? ` ${split()}-23:59` : "");
      t.unavailable = [...new Set([...items(t), item])].join("; "); redraw(); }),
    h("div", { class: "pills" }, S.teachers.flatMap(t => items(t).map(x => h("span", { class: "pill" }, `${t.name}: ${say(x)}`,
      remove("Remove", () => risky("Removed.", () => t.unavailable = items(t).filter(y => y !== x).join("; "))))))),
  ];
}

// ---- 4. rules ----------------------------------------------------------------------------------
function rulesStep() {
  const levels = ["Off", "Low", "Medium", "High"].map(x => [x, x]);
  return [
    field("Most periods in a row for a teacher (blank: no limit)", number(S.max_in_a_row, v => S.max_in_a_row = v)),
    field("Long sessions for one class", pickOne(S.one_lab_a_day === "session" ? "session" : S.one_lab_a_day ? "lab" : "",
      [["", "No limit"], ["lab", "At most one lab a day"], ["session", "At most one session of 2 or more periods a day"]], v => S.one_lab_a_day = v === "lab" ? true : v)),
    h("label", { class: "tick" }, h("input", { type: "checkbox", checked: !!S.sessions_cross_short_breaks, onchange: e => { S.sessions_cross_short_breaks = e.target.checked; save(); } }), "A lab may continue across a break shorter than 30 minutes"),
    h("h3", {}, "Nice to have"),
    h("div", { class: "fields" }, [["class_gaps", "Avoid free periods for classes"], ["teacher_gaps", "Avoid gaps for teachers"], ["spread", "Spread a subject over the week"], ["hard_early", "Hard subjects early"], ["teacher_load", "Even daily load for teachers"]]
      .map(([k, label]) => field(label, pickOne(S.preferences[k], levels, v => S.preferences[k] = v)))),
  ];
}

// ---- 5. finish -------------------------------------------------------------------------------
function finishStep() {
  const n = (k, one, many) => `${k} ${k === 1 ? one : many}`;
  return [
    h("p", { class: "meter" }, `${n(S.classes.length, "class", "classes")}, ${n(S.teachers.length, "teacher", "teachers")}, ${n(S.lessons.length, "subject entry", "subject entries")}, ${n(S.days.length, "day", "days")} a week.`),
    more("staff", "More options: teacher limits and shared rooms", staffStep()),
    more("rules", "More options: rules", rulesStep()),
  ];
}
const EXAMPLE = () => {
  const subjects = [["Maths", "Ravi", 7], ["English", "Sita", 7], ["Science", "John", 6], ["Social", "Meena", 5], ["Computer", "Ravi", 4], ["Sports", "Kumar", 2], ["Science lab", "John", 1]];
  const classes = ["6A", "6B"];
  return { name: "Example School", days: ALL_DAYS.slice(0, 5), sessions_cross_short_breaks: true,
    timings: [newDay(STANDARD)],
    subjects: subjects.map(([name]) => ({ name })), teachers: [...new Set(subjects.map(x => x[1]))].map(name => ({ name })),
    rooms: [{ name: "Science room", type: "Lab" }], classes: classes.map(name => ({ name, timing: "Regular", splits: [] })),
    lessons: classes.flatMap(cls => subjects.map(([subject, teacher, per_week]) => { const lab = subject === "Science lab";
      return { id: newId(), subject, teachers: [teacher], groups: [cls], per_week, length: lab ? 2 : 1, max_per_day: Math.ceil(per_week / 5), ...(lab ? { room: "Science room" } : {}) }; })) };
};

// ---- page ------------------------------------------------------------------------------------
const PAGES = [
  ["When is your school day?", "Change the numbers until the day below looks right.", dayStep],
  ["Which classes need a timetable?", "For example 6A, 6B or CSE-A.", classesStep],
  ["Who teaches what?", "Pick a class, then add each subject. One teacher can take many subjects: use the same name again.", subjectsStep],
  ["Is any teacher not free?", "Skip this if everyone is free all week.", daysOffStep],
  ["Ready to make your timetable", "Nothing else is needed.", finishStep],
];
async function build() {
  tab = "edit"; step = 4; seconds = Math.max(seconds, 60);
  const ok = await generate();
  if (ok) tab = "table";
  render();
}
const go = to => { step = to; render(); $("setup").scrollTop = 0; };
function drawSetup() {
  const on = form(), box = $("setup");
  document.body.classList.toggle("form", on);
  document.body.classList.toggle("on-table", on && tab === "table" && !!S.timetable);
  $("mode").textContent = on ? "Use chat" : "Use the form";
  $("tab").hidden = !on || !S.timetable;
  $("tab").textContent = tab === "table" ? "Edit details" : "See timetable";
  if (!on) return box.replaceChildren();
  ensureTiming();
  const y = box.scrollTop, [title, hint, body] = PAGES[step];
  box.replaceChildren(h("div", { class: "sheet" },
    h("ol", { class: "steps" }, STEPS.map((s, i) => h("li", {}, h("button", { type: "button", "aria-current": i === step ? "step" : null, onclick: () => go(i) }, h("b", {}, String(i + 1)), h("span", {}, s))))),
    h("div", {}, h("h1", {}, title), h("p", { class: "quiet" }, hint)),
    step === 0 && !S.classes.length ? h("div", { class: "box try" }, h("p", {}, "New here? See a finished example first."), add("Try an example school", () => { replaceSchool(EXAMPLE(), "Example school loaded."); go(4); })) : "",
    body(),
    problems ? h("div", { class: "notice bad", role: "alert" }, h("strong", {}, problems.title), h("ul", {}, problems.list.map(x => h("li", {}, x)))) : "",
    busy ? h("p", { id: "wait", class: "wait", role: "status" }, waiting()) : "",
    h("div", { class: "row nav" }, step ? add("Back", () => go(step - 1)) : "", h("span", { class: "grow" }),
      step < 4 ? h("button", { class: "btn go", type: "button", onclick: () => go(step + 1) }, "Next")
        : h("button", { class: "btn go", type: "button", disabled: !!busy || !S.lessons.length, onclick: build }, "Make the timetable"))));
  box.scrollTop = y;
}
$("files").append(h("button", { id: "mode", onclick: () => { localStorage.setItem("timetable-mode", form() ? "chat" : "form"); render(); } }));
$("tab").addEventListener("click", () => { tab = tab === "table" ? "edit" : "table"; render(); });
window.afterRender = drawSetup;
render();
