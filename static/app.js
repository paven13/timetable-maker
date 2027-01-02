"use strict";
const KEY = "timetable-school";
const ALL_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const COLOURS = ["#cfe3f7", "#fbdcc4", "#d3edc8", "#f7d3da", "#c9e6ee", "#fbeaa6", "#c5ebe0", "#ead9c6", "#d9e0e6", "#f5d0c9", "#dcebaa", "#c8dcd2"];
const blank = () => ({ name: "", logo: "", days: ALL_DAYS.slice(0, 5), timings: [], subjects: [], teachers: [], rooms: [], classes: [], lessons: [],
  chat: [], preferences: { class_gaps: "High", teacher_gaps: "Medium", spread: "Medium", hard_early: "Medium", teacher_load: "Medium" }, pins: [], timetable: null, stale: false });

let S = load();
let view = { kind: "Class", name: "" }, chosen = null, issues = [], problems = null, busy = null, seconds = 10;

// ---- helpers -------------------------------------------------------------------------------
function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "style") e.style.cssText = v;
    else if (k in e && typeof v !== "string") e[k] = v;
    else if (v != null) e.setAttribute(k, v);
  }
  e.append(...kids.flat(Infinity).filter(k => k != null && k !== false));
  return e;
}
const $ = id => document.getElementById(id);
const names = key => S[key].map(x => x.name).filter(Boolean);
const mins = t => { const m = /^(\d{1,2}):(\d{2})/.exec(t || ""); return m ? m[1] * 60 + +m[2] : 0; };
const clock = m => `${Math.floor(m / 60) % 12 || 12}:${String(m % 60).padStart(2, "0")} ${m < 720 ? "AM" : "PM"}`; // for people; the data stays 24-hour
const newId = () => "L" + crypto.randomUUID().slice(0, 12);

function clean(d) {
  const out = Object.assign(blank(), d && typeof d === "object" ? d : {});
  for (const k of ["days", "timings", "subjects", "teachers", "rooms", "classes", "lessons", "pins", "chat"]) if (!Array.isArray(out[k])) out[k] = [];
  if (!/^data:image\/(png|jpeg|gif|webp);/.test(out.logo || "")) out.logo = "";
  return out;
}
function load() {
  try { return clean(JSON.parse(localStorage.getItem(KEY))); } catch { return blank(); }
}
function save(changed = true) {
  if (changed && S.timetable) S.stale = true;
  try { localStorage.setItem(KEY, JSON.stringify(S)); }
  catch { toast("This browser's storage is full. Use Save file now to keep your work."); }
}
let toastTimer;
function toast(text, undo) {
  $("toast").replaceChildren(h("span", {}, text), undo ? h("button", { onclick: () => { undo(); toast("Undone."); } }, "Undo") : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").replaceChildren(), undo ? 10000 : 5000);
}
// The last ten timetables, so that New and Open lose nothing.
const RECENTS = "timetable-recents";
const recents = () => { try { return JSON.parse(localStorage.getItem(RECENTS)) || []; } catch { return []; } };
function setRecents(list) {
  try { localStorage.setItem(RECENTS, JSON.stringify(list.slice(0, 10))); }
  catch { toast("This browser's storage is full, so the older timetable was not kept. Use Save."); }
}
const title = d => d.name || d.chat?.find(m => m.role === "you")?.text?.slice(0, 60) || "Timetable";
function replaceSchool(d, text, from = -1) {
  if (thinking || busy) return toast("Wait until this reply is finished.");
  const old = JSON.stringify(S), before = recents(), list = before.filter((_, i) => i !== from);
  setRecents(S.lessons.length || S.chat.length ? [S, ...list] : list);
  S = clean(d); problems = null; chosen = null; issues = []; undoChat = null; view.name = "";
  save(false); render(); bottom();
  toast(text, () => { S = JSON.parse(old); setRecents(before); save(false); render(); });
}
async function post(url, body) {
  const r = await fetch(url, { method: "POST", body: body instanceof Blob ? body : JSON.stringify(body),
    headers: body instanceof Blob ? {} : { "Content-Type": "application/json" } });
  if (!r.ok) {
    let why = `The server answered with error ${r.status}.`;
    try { const j = await r.json(); if (typeof j.detail === "string") why = j.detail; } catch { /* not JSON: keep the status text */ }
    throw new Error(why);
  }
  return r;
}
function download(blob, name) {
  const a = h("a", { href: URL.createObjectURL(blob), download: name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}
const fileName = end => (S.name || "my").replace(/[^\p{L}\p{N} _-]/gu, "") + end;
function chooseFile(accept, then) {
  const i = h("input", { type: "file", accept, onchange: () => i.files[0] && then(i.files[0]) });
  i.click();
}
// The server only needs the rules, not the logo or the old timetable.
const payload = () => { const { logo, timetable, stale, chat, ...d } = S; return d; };

// ---- page ----------------------------------------------------------------------------------
const icon = d => { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); s.setAttribute("viewBox", "0 0 20 20"); s.setAttribute("aria-hidden", "true");
  const p = document.createElementNS("http://www.w3.org/2000/svg", "path"); p.setAttribute("d", d); s.append(p); return s; };
$("files").append(
  h("button", { id: "unfold", hidden: true, onclick: () => fold(false) }, "Show timetable"),
  h("button", { id: "new", onclick: () => { attached = null; drawFile(); replaceSchool({}, "Started a new timetable."); $("message").focus(); } }, "+ New"),
  h("button", { onclick: () => chooseFile(".json", async f => {
    try { const d = JSON.parse(await f.text()); if (!Array.isArray(d.lessons)) throw 0; replaceSchool(d, `Opened ${f.name}.`); }
    catch { toast("That file was not saved here. To use an Excel or PDF file, attach it next to the message box."); }
  }) }, "Open"),
  h("button", { onclick: () => download(new Blob([JSON.stringify(S)], { type: "application/json" }), fileName(".json")) }, "Save"),
);
function sideBar(open) {
  document.body.classList.toggle("no-side", !open);
  $("sidebar").setAttribute("aria-expanded", String(open));
  localStorage.setItem("timetable-sidebar", open ? "1" : "0");
}
$("sidebar").append(icon("M5 4h10a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM8 4v12"));
$("sidebar").addEventListener("click", () => sideBar(document.body.classList.contains("no-side")));
sideBar(localStorage.getItem("timetable-sidebar") !== "0");
function render() {
  const main = $("main"), y = main.scrollTop, x = main.querySelector(".scroll")?.scrollLeft || 0, chatY = $("chat").scrollTop;
  const shown = !!S.timetable && (form() || !(folded && matchMedia("(min-width: 901px)").matches));
  document.body.classList.toggle("has-table", shown);
  $("unfold").hidden = !S.timetable || shown;
  document.body.classList.toggle("empty", !S.timetable && !S.chat.length);
  document.body.classList.toggle("see-table", pane === "table" && !!S.timetable);
  document.querySelectorAll("#panes button").forEach(b => b.setAttribute("aria-pressed", String(b.value === pane)));
  $("school").textContent = S.name || "Timetable";
  $("logo").hidden = !S.logo;
  if (S.logo) $("logo").src = S.logo;
  $("chat").replaceChildren(...chatPage());
  main.replaceChildren(...(shown ? timetablePage() : []));
  const past = recents();
  $("recents").replaceChildren(past.length ? h("p", { class: "quiet" }, "Recents") : "", ...past.map((d, i) =>
    h("button", { title: title(d), onclick: () => replaceSchool(d, "Opened the earlier timetable.", i) }, title(d))));
  main.scrollTop = y; $("chat").scrollTop = chatY;
  const sc = main.querySelector(".scroll"); if (sc) sc.scrollLeft = x;
  window.afterRender?.(); // the form, in setup.js
}
const form = () => localStorage.getItem("timetable-mode") !== "chat"; // the form is the normal screen
let folded = localStorage.getItem("timetable-folded") === "1"; // the timetable panel is hidden, the chat has the whole screen
function fold(on) { folded = on; localStorage.setItem("timetable-folded", on ? "1" : "0"); render(); bottom(); (on ? $("unfold") : document.querySelector(".fold"))?.focus(); }
matchMedia("(min-width: 901px)").addEventListener("change", () => render());
let pane = "chat"; // on a phone the chat and the timetable take turns
$("panes").addEventListener("click", e => { if (e.target.value) { pane = e.target.value; render(); } });
const notice = (title, list = [], bad = false) =>
  h("div", { class: "notice" + (bad ? " bad" : ""), role: bad ? "alert" : null }, h("strong", {}, title), list.length ? h("ul", {}, list.map(x => h("li", {}, x))) : "");

// ---- timetable -----------------------------------------------------------------------------
const lessonOf = id => S.lessons.find(l => l.id === id);
const timingOf = l => S.timings.find(t => t.name === S.classes.find(c => c.name === (l.groups?.[0] || "").split(":")[0])?.timing);
const periodsOf = (t, day) => t ? (t.exceptions?.[day] || t.periods).filter(p => !p.break).map(p => ({ a: mins(p.start), b: mins(p.end) })) : [];
const pinAt = e => S.pins.findIndex(p => p.lesson === e.lesson && p.day === e.day && p.period === e.period);
const belongs = (l, e, v) => v.kind === "Class" ? (l.groups || []).some(g => g.split(":")[0] === v.name) : v.kind === "Teacher" ? (l.teachers || []).includes(v.name) : e.room === v.name;
const namesOf = kind => names({ Class: "classes", Teacher: "teachers", Room: "rooms" }[kind]);

function grid(v, live) {
  const items = [];
  (S.timetable || []).forEach((e, i) => {
    const l = lessonOf(e.lesson); if (!l || !belongs(l, e, v)) return;
    const ps = periodsOf(timingOf(l), e.day), first = ps[e.period], last = ps[e.period + (l.length || 1) - 1];
    if (first && last) items.push({ e, i, l, a: first.a, b: last.b });
  });
  const used = v.kind === "Class" ? [S.timings.find(t => t.name === S.classes.find(c => c.name === v.name)?.timing)] : [...new Set(items.map(x => timingOf(x.l)))];
  const slots = Object.fromEntries(S.days.map(d => [d, used.flatMap(t => periodsOf(t, d))]));
  const all = Object.values(slots).flat();
  if (!all.length) return h("p", { class: "quiet" }, `${v.name} has no lessons.`);
  const from = Math.min(...all.map(p => p.a)), to = Math.max(...all.map(p => p.b));
  const scale = live ? Math.max(1.25, 46 / Math.min(...all.map(p => p.b - p.a))) : Math.min(1.6, 600 / (to - from));
  const y = m => Math.round((m - from) * scale);
  const marks = []; // leave out a start time that would print on top of the one before it
  [...new Set(all.map(p => p.a))].sort((a, b) => a - b).forEach(m => { if (!marks.length || y(m) - y(marks.at(-1)) > 13) marks.push(m); });
  return h("div", { class: "tt", style: `--days:${S.days.length};--h:${y(to) + 1}px` },
    h("div", { class: "dayname" }), S.days.map(d => h("div", { class: "dayname" }, d)),
    h("div", { class: "col times" }, marks.map(m => h("span", { style: `top:${y(m) + 3}px` }, clock(m)))),
    S.days.map(d => {
      const col = h("div", { class: "col" }, slots[d].map(p => h("div", { class: "slot", style: `top:${y(p.a)}px;height:${y(p.b) - y(p.a)}px` })));
      const mine = items.filter(x => x.e.day === d).sort((p, q) => p.a - q.a || p.i - q.i);
      // Lessons sharing a moment (batches, week A and B) sit side by side.
      let cluster = [], end = -1;
      const flush = () => { const n = Math.max(0, ...cluster.map(x => x.lane)) + 1; cluster.forEach(x => col.append(card(x, n, y, v, live))); cluster = []; };
      for (const x of mine) {
        if (x.a >= end) { flush(); end = -1; }
        x.lane = 0; while (cluster.some(o => o.lane === x.lane && o.b > x.a)) x.lane++;
        cluster.push(x); end = Math.max(end, x.b);
      }
      flush();
      if (live) {
        col.addEventListener("dragover", ev => { ev.preventDefault(); col.classList.add("over"); });
        col.addEventListener("dragleave", () => col.classList.remove("over"));
        col.addEventListener("drop", ev => {
          ev.preventDefault(); col.classList.remove("over");
          const i = +ev.dataTransfer.getData("text/plain"), e = S.timetable[i]; if (!e) return;
          const m = from + (ev.clientY - col.getBoundingClientRect().top) / scale;
          const ps = periodsOf(timingOf(lessonOf(e.lesson)), d);
          const p = ps.findIndex(q => m < q.b);
          if (p >= 0) move(i, d, p, e.room);
        });
      }
      return col;
    }));
}
function card({ e, i, l, a, b, lane }, lanes, y, v, live) {
  const colour = COLOURS[Math.max(0, S.subjects.findIndex(s => s.name === l.subject)) % COLOURS.length];
  const group = (l.groups || []).map(g => v.kind === "Class" ? (g.startsWith(v.name + ":") ? g.split(":")[1] : "") : g.replace(":" + l.subject, "").replace(":", " ")).filter(g => g && g !== l.subject).join(", ");
  const lines = [group, v.kind !== "Teacher" && (l.teachers || []).join(", "), v.kind !== "Room" && e.room, l.weeks && l.weeks !== "Every" && `Week ${l.weeks}`].filter(Boolean);
  const cls = ["card", pinAt(e) >= 0 && live && "pinned", live && issues.some(x => x.entries.includes(i)) && "bad", live && chosen === i && "on"].filter(Boolean).join(" ");
  return h(live ? "button" : "div", { class: cls, title: [l.subject, ...lines].join("\n"),
    style: `--c:${colour};top:${y(a) + 1}px;height:${y(b) - y(a) - 2}px;left:calc(${100 * lane / lanes}% + 1px);width:calc(${100 / lanes}% - 2px)`,
    ...(live ? { draggable: true, onclick: () => { chosen = chosen === i ? null : i; render(); $("chosen")?.querySelector("select").focus(); },
      ondragstart: ev => ev.dataTransfer.setData("text/plain", String(i)) } : {}) },
    h("b", {}, l.subject), lines.join(", "));
}
function setPin(e, on) {
  const at = pinAt(e);
  if (at >= 0) S.pins.splice(at, 1);
  if (on) S.pins.push({ lesson: e.lesson, day: e.day, period: e.period, room: e.room });
}
// A moved lesson is pinned, otherwise the next Generate would lose the move.
async function move(i, day, period, room) {
  const e = S.timetable[i], l = lessonOf(e.lesson), old = JSON.stringify([S.timetable, S.pins]);
  const same = x => x.day === e.day && x.period === e.period;
  const partners = l.together && (day !== e.day || period !== e.period) ? S.timetable.filter(x => x !== e && same(x) && lessonOf(x.lesson)?.together === l.together) : [];
  for (const x of [e, ...partners]) { setPin(x, false); x.day = day; x.period = period; if (x === e) x.room = room; setPin(x, true); }
  chosen = i; save(false); await recheck(); render();
  toast(issues.length ? "Moved and pinned, but it now breaks a rule." : "Moved and pinned.", async () => { [S.timetable, S.pins] = JSON.parse(old); chosen = null; save(false); await recheck(); render(); });
}
async function recheck() {
  if (!S.timetable) { issues = []; return; }
  try { issues = (await (await post("/api/check", { data: { ...payload(), pins: [] }, entries: S.timetable })).json()).issues; }
  catch { issues = [{ message: "The timetable could not be checked. Is the program still running?", entries: [] }]; }
}
async function generate() {
  let took = 0;
  problems = null; chosen = null; busy = Date.now();
  const tick = setInterval(() => { const b = $("wait"); if (b) b.textContent = waiting(); }, 1000);
  const sent = JSON.stringify(payload());
  render();
  try {
    const r = await (await post("/api/generate", { data: JSON.parse(sent), seconds })).json();
    if (r.status === "ok") {
      S.timetable = r.entries; S.stale = JSON.stringify(payload()) !== sent; issues = [];
      if (S.stale) await recheck();
      save(false);
      took = Math.max(1, Math.round(r.seconds));
    } else if (r.status === "input") problems = { title: "Please tell me about these first", list: r.problems };
    else if (r.status === "impossible") problems = { title: "These rules cannot all be true together. Change one of them:", list: r.rules.length ? r.rules : ["The exact cause was not found in time. Try removing absences, pins or same-time groups one by one."] };
    else problems = { title: "No timetable was found in the time allowed", list: ["This does not prove it is impossible. Let me search longer, or give a teacher fewer days off."] };
  } catch (e) { problems = { title: "The timetable was not generated", list: [e instanceof TypeError ? "The program is not responding. Start it again." : e.message] }; }
  clearInterval(tick); busy = null; render();
  return took;
}
const lasted = n => n < 60 ? `${n}sec` : `${Math.floor(n / 60)}min ${n % 60}sec`;
const waiting = () => `Making your timetable, ${lasted(Math.round((Date.now() - busy) / 1000))}`;

const KINDS = { Class: "classes", Teacher: "teachers", Room: "rooms" };
function timetablePage() {
  const list = viewList(), working = !!(busy || thinking);
  const menu = h("details", { class: "menu" }, h("summary", {}, "Print or save"), h("div", {},
    h("button", { onclick: () => printViews([view]) }, `Print ${view.name}`),
    h("button", { onclick: () => printViews(list.map(name => ({ kind: view.kind, name }))) }, `Print all ${KINDS[view.kind]}`),
    h("button", { onclick: exportTimetable }, "Save timetable as Excel"),
    h("button", { onclick: exportRules }, "Save all rules as Excel")));
  menu.addEventListener("click", e => { if (e.target.closest("div")) menu.open = false; });
  const out = [h("div", { class: "tools" },
    h("div", { class: "seg", role: "group", "aria-label": "Show timetables of" }, Object.keys(KINDS).filter(k => namesOf(k).length).map(k =>
      h("button", { "aria-pressed": String(k === view.kind), onclick: () => { view = { kind: k, name: "" }; chosen = null; render(); } }, k === "Class" ? "Classes" : k + "s"))),
    h("select", { "aria-label": view.kind, onchange: e => { view.name = e.target.value; chosen = null; render(); } }, list.map(n => h("option", { selected: n === view.name }, n))),
    h("span", { class: "grow" }),
    S.pins.length ? h("button", { class: "btn", onclick: () => { const old = S.pins; S.pins = []; save(false); render(); toast("All lessons can move again.", () => { S.pins = old; save(false); render(); }); } }, `Unpin all (${S.pins.length})`) : "",
    h("button", { class: "btn", disabled: working, onclick: again, title: "Search longer for fewer gaps and a better spread" }, "Improve"),
    menu,
    h("button", { class: "btn fold", onclick: () => fold(true) }, "Hide panel"))];
  if (S.stale && !working) out.push(h("div", { class: "notice row" }, h("span", {}, "Your last change is not in this timetable yet."), h("button", { class: "btn", onclick: () => answer([]) }, "Make it again")));
  if (issues.length) out.push(notice("This timetable now breaks a rule", issues.map(x => x.message), true));
  const e = S.timetable[chosen], l = e && lessonOf(e.lesson);
  if (l) {
    const t = timingOf(l), home = S.classes.find(c => c.name === l.groups[0])?.home_room, type = r => r.type || "Classroom";
    const rooms = !l.room ? [...new Set([home, e.room, ...(home ? [] : S.rooms.filter(r => type(r) === "Classroom").map(r => r.name))])].filter(Boolean)
      : names("rooms").includes(l.room) ? [l.room] : S.rooms.filter(r => type(r) === l.room).map(r => r.name);
    out.push(h("div", { class: "notice row", id: "chosen" }, h("strong", {}, `${l.subject}, ${l.groups.join(", ")}`),
      h("label", {}, "Day", h("select", { onchange: ev => move(chosen, ev.target.value, Math.min(e.period, periodsOf(t, ev.target.value).length - 1), e.room) }, S.days.filter(d => periodsOf(t, d).length).map(d => h("option", { selected: d === e.day }, d)))),
      h("label", {}, "Starts", h("select", { onchange: ev => move(chosen, e.day, +ev.target.value, e.room) }, periodsOf(t, e.day).map((p, i) => h("option", { value: String(i), selected: i === e.period }, clock(p.a))))),
      rooms.length ? h("label", {}, "Room", h("select", { onchange: ev => move(chosen, e.day, e.period, ev.target.value) }, rooms.map(r => h("option", { selected: r === e.room }, r)))) : "",
      h("button", { class: "btn", onclick: () => { setPin(e, pinAt(e) < 0); save(false); render(); } }, pinAt(e) >= 0 ? "Unpin" : "Keep here")));
  }
  if (view.name) out.push(h("div", { class: "scroll" }, grid(view, true)));
  out.push(h("p", { class: "quiet" }, "Drag a lesson to move it. It then stays there when the timetable is made again."));
  return out;
}
async function exportRules() {
  try { download(await (await post("/api/export", { data: payload() })).blob(), fileName(" rules.xlsx")); } catch (e) { toast(e.message.split("\n")[0]); }
}
async function exportTimetable() {
  try { download(await (await post("/api/export", { data: { ...payload(), pins: [] }, entries: S.timetable })).blob(), fileName(" timetable.xlsx")); }
  catch (e) { toast(e.message.split("\n")[0]); }
}
function printViews(views) {
  $("print").replaceChildren(...views.map(v => h("div", { class: "page" },
    h("header", {}, S.logo ? h("img", { src: S.logo, alt: "" }) : "", h("div", {}, h("h1", {}, v.name), S.name)), grid(v, false))));
  setTimeout(() => window.print(), 100);
}

// ---- chat ----------------------------------------------------------------------------------
const STARTER = `We are open Monday to Friday, 8:30 to 3:30, 7 periods a day with lunch from 12:00 to 12:40.
Classes are 9A, 9B and 10A.
Ravi teaches Maths 6 times a week to all classes. Sita teaches English 5 times a week to all classes.
John teaches Physics 4 times a week to 9A, 9B and 10A, plus a 2-period Physics lab once a week in the Physics lab.
Meena teaches History 3 times a week to all classes. Omar teaches Sports once a week to all classes, last period only.
Ravi is not free on Friday afternoon.`;
const COLLEGE = `We are an engineering college, open Monday to Friday, 9:00 to 4:00, 6 periods a day with lunch from 12:00 to 1:00.
Sections are CSE-A and CSE-B, each with lab batches B1 and B2.
Dr Kumar teaches DBMS, Prof Lakshmi teaches Operating Systems and Dr Rao teaches Maths, each 4 hours a week to both sections.
DBMS lab is 2 hours once a week for each batch with Dr Kumar, in the Computer lab. OS lab is 2 hours once a week for each batch with Prof Lakshmi, in the Systems lab.
Elective, 3 hours a week: students of both sections choose AI with Dr Meera or Cloud with Mr John.
Placement training is one combined lecture for both sections, once a week, with Ms Priya.
Dr Kumar is not available on Wednesday.`;
let thinking = null, undoChat = null, attached = null, readingPart = "";

// Free periods a week for each class, from the finished timetable.
function empties() {
  return S.classes.map(c => {
    const t = S.timings.find(x => x.name === c.timing), used = new Set();
    for (const e of S.timetable || []) {
      const l = lessonOf(e.lesson);
      if (l?.groups.some(g => g.split(":")[0] === c.name)) for (let i = 0; i < (l.length || 1); i++) used.add(e.day + (e.period + i));
    }
    return S.days.reduce((n, d) => n + periodsOf(t, d).length, 0) - used.size;
  });
}
function readyText() {
  const free = empties(), low = Math.min(...free), high = Math.max(...free), n = (k, one, many) => `${k} ${k === 1 ? one : many}`;
  return `Your timetable is ready: ${n(S.classes.length, "class", "classes")}, ${n(S.teachers.length, "teacher", "teachers")}, and nobody is booked twice.`
    + (high > 0 ? `\n${free.length === 1 ? "The class has" : "Each class has"} ${low === high ? high : `${low} to ${high}`} empty ${high === 1 ? "period" : "periods"} a week. Shall I fill them?` : "\nEvery period is filled.");
}
// Replies the user can send with one tap.
function chips(m) {
  if (!S.timetable || S.stale || !Math.max(0, ...empties())) return [];
  if (!m.table && !/empty|free period|fill|option/i.test(m.text + (S.chat.at(-2)?.text || ""))) return [];
  return ["Fill the empty periods", "Fill the empty periods with Library", "What else can I do with the empty periods?"].filter(t => t !== S.chat.at(-2)?.text);
}
// Paragraphs, and lines that start with "- " as a real list.
function prose(text) {
  const out = [];
  for (const line of text.split("\n")) {
    const item = /^\s*[-•]\s+(.*)/.exec(line), last = out.at(-1);
    if (item) (last?.tagName === "UL" ? last : out[out.push(h("ul", {})) - 1]).append(h("li", {}, item[1]));
    else if (line.trim()) out.push(h("p", {}, line));
  }
  return out;
}
const greeting = () => { const t = new Date().getHours(); return t < 12 ? "Good morning" : t < 17 ? "Good afternoon" : "Good evening"; };
function chatPage() {
  const out = S.chat.map((m, i) => {
    const last = i === S.chat.length - 1 && !busy && !thinking;
    return h("div", { class: "msg " + m.role }, m.file && h("p", { class: "file" }, m.file), m.text && (m.role === "you" ? h("p", {}, m.text) : prose(m.text)),
      (m.parts || []).map(p => h(p.open ? "div" : "details", { class: "part" }, h(p.open ? "strong" : "summary", {}, p.title), h("ul", {}, p.list.map(x => h("li", {}, x))))),
      m.took && h("p", { class: "stamp" }, stamp(m)),
      m.table && S.timetable && h("button", { class: "btn phone", onclick: () => { pane = "table"; folded ? fold(false) : render(); } }, "See the timetable"),
      last && m.role === "bot" && h("div", { class: "chips" }, chips(m).map(t => h("button", { class: "btn", onclick: () => send(t) }, t)),
        undoChat && h("button", { class: "btn", onclick: () => { S = undoChat; undoChat = null; issues = []; chosen = null; save(false); render(); toast("Your last message was undone."); } }, "Undo this change")));
  });
  if (!S.chat.length && !S.timetable) out.push(h("div", { class: "hello" }, h("h1", {}, h("span", { "aria-hidden": "true" }, "✻ "), greeting()),
    h("p", {}, "Make a timetable for your school or college. Write your hours, classes or sections, teachers and subjects in your own words. Or attach an Excel, PDF or photo you already have."),
    h("div", { class: "chips" }, [["School example", STARTER], ["College example", COLLEGE]].map(([t, text]) => h("button", { class: "btn", onclick: () => { $("message").value = text; grow(); $("message").focus(); } }, t)),
      h("button", { class: "btn", onclick: pick }, "Attach a file"))));
  else if (!S.chat.length) out.push(h("div", { class: "msg bot" }, h("p", {}, "Tell me what to change, or ask me anything about this timetable.")));
  if (thinking || busy) out.push(h("div", { class: "msg bot", role: "status" }, h("p", { id: "wait", class: "wait" }, thinking ? reading() : waiting())));
  $("send").disabled = !!(thinking || busy);
  return out;
}
const localNow = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };
const reading = () => `${readingPart || "Reading your message"}, ${lasted(Math.round((Date.now() - thinking) / 1000))}`;
function viewList() { const l = namesOf(view.kind); if (!l.includes(view.name)) view.name = l[0] || ""; return l; }
const bottom = () => { $("chat").scrollTop = $("chat").scrollHeight; };
let started = null; // when the work on the current reply began
const stamp = m => `✻ Worked for ${lasted(m.took)} · done ${new Date(m.at).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" })}`;
function say(m) {
  if (m.role === "bot" && started) { m.at = Date.now(); m.took = Math.max(1, Math.round((m.at - started) / 1000)); started = null; }
  S.chat.push(m); save(false); render(); bottom();
}

async function send(text, file = null) {
  const before = structuredClone(S);
  undoChat = null;
  S.chat.push({ role: "you", text, ...(file ? { file: file.name } : {}) });
  started = thinking = Date.now(); readingPart = ""; render(); bottom();
  const tick = setInterval(() => { if (thinking && $("wait")) $("wait").textContent = reading(); }, 1000);
  const history = before.chat.filter(m => !m.failed).slice(-6).map(({ role, text }) => ({ role, text: text || "" }));
  const r = { changed: false, show: [], reply: "", unsupported: [], problems: [], assumed: [], understood: [] };
  let done = false;
  const ask = async body => {
    const x = await (await post("/api/chat", { data: payload(), entries: S.timetable, history, now: localNow(), ...body })).json();
    for (const k of ["unsupported", "problems", "assumed", "understood"]) r[k] = [...new Set([...r[k], ...x[k]])];
    r.changed ||= x.changed; r.show = x.show.length ? x.show : r.show; r.reply = x.reply;
    if (x.changed) Object.assign(S, x.data);
  };
  try {
    if (file && /^image\//.test(file.type) && /\blogo\b/i.test(text)) {
      if (file.size > 500000) throw new Error("This logo is too large. Choose a picture smaller than 500 KB.");
      S.logo = await new Promise((ok, no) => { const f = new FileReader(); f.onload = () => ok(f.result); f.onerror = no; f.readAsDataURL(file); });
      r.reply = "Your logo is added. It appears here and on every printed page.";
    } else {
      if (file) {
        readingPart = `Opening ${file.name}`;
        const f = await (await post("/api/read", file)).json();
        if (f.data) { Object.assign(S, clean({ ...f.data, logo: S.logo, chat: S.chat })); S.timetable = null; r.changed = true; r.understood.push(`Took everything from ${file.name}.`); }
        for (const [i, p] of (f.parts || []).entries()) {
          readingPart = `Reading ${file.name}${f.parts.length > 1 ? `, part ${i + 1} of ${f.parts.length}` : ""}`;
          await ask({ message: p.text || "See the picture.", image: p.image || null, document: true });
        }
        readingPart = "";
      }
      if (text) await ask({ message: text });
    }
    done = true;
  } catch (e) {
    S = before; $("message").value = text; attached = file; drawFile(); grow(); // nothing was changed, and the message is not lost
    S.chat = S.chat.filter(m => !m.failed);
    S.chat.push({ role: "bot", failed: true, text: e instanceof TypeError ? "The program is not running. Start it again, then send your message once more." : e.message });
    save(false);
  } finally { clearInterval(tick); thinking = null; if (!done) { render(); bottom(); } }
  if (!done) return;
  const parts = [
    r.unsupported.length && { title: "I cannot do this yet", list: r.unsupported, open: true },
    r.problems.length && { title: "Please check", list: r.problems, open: true },
    r.assumed.length && { title: "You did not say, so I chose", list: r.assumed, open: true },
    r.understood.length && { title: "What I understood", list: r.understood }].filter(Boolean);
  if (r.show.length) { [view.kind, view.name] = r.show[0]; if (S.timetable) folded = false; }
  if (!r.changed) {
    const table = !!(r.show.length && S.timetable);
    return say({ role: "bot", text: r.reply || (table ? `Here is the timetable of ${view.name}.` : r.show.length ? "There is no timetable to show yet." : parts.length ? "I changed nothing."
      : file ? "I found no classes, teachers or subjects in this file." : "I did not find a timetable rule in that. Tell me your hours, classes, teachers or subjects."), parts, table });
  }
  S.stale = !!S.timetable;
  undoChat = before;
  if (!S.lessons.length) return say({ role: "bot", text: r.reply || "Noted. Now tell me who teaches which subject to which class, and how many times a week.", parts });
  await answer(parts);
}
async function answer(parts) {
  if (form()) return build();
  seconds = Math.max(seconds, S.lessons.length > 300 ? 180 : 10);
  render(); bottom();
  if (await generate()) say({ role: "bot", text: readyText(), parts, table: true });
  else {
    parts.unshift({ title: problems.title, list: problems.list, open: true }); problems = null;
    say({ role: "bot", text: S.timetable ? "I could not make the new timetable. You still see the earlier one, without this change." : "I could not make the timetable yet.", parts });
  }
}
async function again() { started = Date.now(); undoChat = null; seconds = Math.min(600, Math.max(60, seconds * 2)); await answer([]); }

// ---- message box ---------------------------------------------------------------------------
const pick = () => chooseFile(".xlsx,.pdf,.csv,.txt,.png,.jpg,.jpeg", attach);
function attach(f) {
  if (f.size > 20e6) return toast("This file is larger than 20 MB. Attach a smaller one.");
  attached = f; drawFile(); $("message").focus();
}
function drawFile() {
  $("file").replaceChildren(attached ? h("span", {}, attached.name) : "", attached ? h("button", { type: "button", "aria-label": `Remove ${attached.name}`, onclick: () => { attached = null; drawFile(); } }, "Remove") : "");
}
$("attach").append(icon("M15.5 9.2 9.4 15.3a3.6 3.6 0 0 1-5.1-5.1l6.6-6.6a2.4 2.4 0 0 1 3.4 3.4l-6.5 6.5a1.2 1.2 0 0 1-1.7-1.7l5.7-5.7"));
$("attach").addEventListener("click", pick);
addEventListener("dragover", e => { if (e.dataTransfer?.types.includes("Files")) e.preventDefault(); });
addEventListener("drop", e => { if (e.dataTransfer?.files.length) { e.preventDefault(); attach(e.dataTransfer.files[0]); } });
addEventListener("click", e => document.querySelectorAll("details.menu[open]").forEach(d => d.contains(e.target) || (d.open = false)));
addEventListener("keydown", e => e.key === "Escape" && document.querySelectorAll("details.menu[open]").forEach(d => { d.open = false; d.firstChild.focus(); }));
function grow() { const t = $("message"); t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 220) + "px"; }
$("message").addEventListener("input", grow);
$("message").addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("ask").requestSubmit(); } });
$("ask").addEventListener("submit", e => {
  e.preventDefault();
  const text = $("message").value.trim();
  const file = attached;
  if ((!text && !file) || thinking || busy) return;
  $("message").value = ""; attached = null; drawFile(); grow(); send(text, file);
});

render();
bottom();
if (S.timetable) recheck().then(() => { if (issues.length) render(); });
