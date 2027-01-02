// The admin's desk (D-129, D-233): the five parts of its menu, the start page with what comes next, and the way of the
// changes to the site. Each page has a file of its own; a page that is not looked at is hidden, not thrown away, so a
// line half drawn is still there.
"use strict";

const byId = (id) => document.getElementById(id);
const PAGES = { start: openStart, check: openCheck, streams: openStreams, subtitles: openSubtitles, map: openMap, year: openYear, countries: openCountries, places: openPlaces,
  counters: openCounters, game: openGame, news: openNews, feedback: openFeedback, wishes: openWishes, guests: (name) => openGuests(name && decodeURIComponent(name)), team: openTeam };
const READ = { start: openStart, check: readCheck, streams: readSorted, subtitles: readStream, map: readTrip, year: readYear, countries: readCountries, places: readPlaces,
  counters: readCounters, game: readGame, news: openNews, feedback: readFeedback, wishes: readWishes, guests: readGuests, team: openTeam };
// the words of the menu that hold more than one page
const PARTS_OF = { streams: { streams: "All streams", subtitles: "Subtitles", map: "Map" },
  site: { year: "Year", countries: "Countries", places: "Places", counters: "Counters", game: "Game", news: "What's new" }, people: { feedback: "Feedback", wishes: "Ideas", guests: "Guests", team: "The team" } };
const PLAY = "M2 1l7 4-7 4z", TICK = "M2 6l3 3 6-7", DASH = "M2 6h8";
const MOON = "M9.5 8.2A4.6 4.6 0 1 1 5.3 1.6a3.7 3.7 0 0 0 4.2 6.6z";

let desk = null;           // what the program said last
const opened = new Set();  // the rows whose list is open

// --- small parts, for all pages ---------------------------------------------------------

function icon(path, filled) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg"), p = document.createElementNS(ns, "path");
  for (const [k, v] of Object.entries({ width: 12, height: 12, viewBox: "0 0 12 12", "aria-hidden": "true" })) svg.setAttribute(k, v);
  for (const [k, v] of Object.entries({ d: path, fill: filled ? "currentColor" : "none", stroke: filled ? "none" : "currentColor",
    "stroke-width": 1.6 })) p.setAttribute(k, v);
  svg.append(p);
  return svg;
}

function button(text, onclick, props = {}) {
  return el("button", { type: "button", onclick, ...props }, ...[text].flat());
}

// A press that asks the program: the button waits, and a refusal is said where everybody looks.
function doing(text, act, props = {}) {
  const b = button(text, async () => {
    b.disabled = true;
    try {
      tell("");
      await act(b);
    } catch (e) {
      if (!(e instanceof Refused)) throw e;
      tell(e.message, true);
    } finally {
      b.disabled = false;
    }
  }, props);
  return b;
}

// One line on top of the page; `undo` = the number of the change it speaks of, or what takes it back.
function tell(text, bad, undo) {
  const said = byId("said");
  said.className = bad ? "bad" : "";
  said.replaceChildren(text, ...(undo ? [" ", doing("Undo", async () => {
    if (typeof undo === "function") await undo();
    else {
      desk = await ask("undo", { ids: [undo] });
      await again();
    }
    tell("Taken back.");
  })] : []));
  said.hidden = !text;
}

function clock(t) {
  const s = Math.floor(t), two = (n) => String(n).padStart(2, "0");
  return `${Math.floor(s / 3600)}:${two(Math.floor(s / 60) % 60)}:${two(s % 60)}`;
}

function shortDay(iso) {
  return iso ? new Date(`${iso}T12:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "undated";
}

function longDay(iso) {
  return iso ? new Date(`${iso}T12:00`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }) : "undated";
}

function panel(head, more, ...kids) {
  const h = el("h2", {}, head);
  return el("section", { className: "panel" }, el("div", { className: "row" }, h, el("span", { className: "gap" }), ...more), ...kids.filter((k) => k != null));
}

// --- the bar: what the site does not show yet ------------------------------------------------------

const changes = () => [...desk.pending, ...(desk.settings ? ["The settings"] : [])];

function drawBar() {
  const { job } = desk, n = changes().length;
  byId("title").textContent = desk.title;
  document.title = `${desk.title}: admin's desk`;
  byId("pending").replaceChildren(job.runs ? `The site is being written: ${job.said}, ${job.seconds} s` : job.failed ? el("a", { href: "#start", className: "bad" }, "The site was not written")
    : n ? el("a", { href: "#start" }, `${plural(n, "change")} ${n === 1 ? "is" : "are"} not on the site yet`) : "Every change is on the site");
  byId("write").hidden = job.runs || !(n || job.failed);
  byId("write").textContent = n === 1 ? "Put it on the site" : "Put them on the site";
}

// After an answer on "Check" only the bar has to know: the rest is read when somebody goes there.
async function readBar() {
  Object.assign(desk, await ask("pending"));
  drawBar();
}

byId("write").addEventListener("click", async () => {
  byId("write").disabled = true;
  try {
    tell("");
    desk.job = (await ask("write", {})).job;
    drawBar();
    watch();
  } catch (e) {
    if (!(e instanceof Refused)) throw e;
    tell(e.message, true);
  } finally {
    byId("write").disabled = false;
  }
});

// --- Start -----------------------------------------------------------------------------------------------

let coming = null;         // the kinds of "Check" with their counts

async function openStart() {
  desk = { ...await ask("state"), asked: desk?.asked, files: desk?.files, answers: desk?.answers, proposed: desk?.proposed, far: desk?.far };
  readFar(kept(POINT, "countries"));
  drawStart();
  if (desk.job.runs) watch();
  coming = await ask("check");
  drawStart();
}

function drawStart() {
  drawBar();
  if (document.body.dataset.page !== "start") return;
  const focus = document.activeElement?.dataset?.key, chosenPoint = document.activeElement?.id === "far-point";
  byId("page-start").replaceChildren(el("div", { className: "columns" }, el("div", { className: "wide" }, wentWrong(), ...suggested(), ...answers(), first(), waits(), chosen()),
    el("div", { className: "side" }, far(), people(), notYet(), today(), safe(), ends())));
  if (chosenPoint) byId("far-point")?.focus();
  if (focus) document.querySelector(`#page-start [data-key="${CSS.escape(focus)}"]`)?.focus();
}

// What the head of the page says for each kind of question, for one and for several.
const FIRST = { border: (n) => `${plural(n, "border day")} ${n === 1 ? "comes" : "come"} first`,
  way: (n) => `${plural(n, "long way")} of which nobody knows how`,
  doubt: (n) => `${plural(n, "checked stream")} whose title names another country`, stay: (n) => `${plural(n, "stay")} whose country nobody checked`,
  differ: (n) => `${n === 1 ? "Once" : `${n.toLocaleString("en-US")} times`} another list says something else`, land: (n) => `${plural(n, "stay")} without a video`,
  town: (n) => `${plural(n, "stay")} whose towns nobody checked`, bare: (n) => `${plural(n, "stay")} without a town` };
const isNext = (k) => k.n > k.later;

function first() {
  if (!coming) return el("section", { className: "first" }, el("p", { className: "muted", role: "status" }, "Looking for what comes next, some seconds ..."));
  const next = coming.kinds.find(isNext);
  if (!next) return el("section", { className: "first" }, el("div", {}, el("h2", { className: "question" }, "Nothing is left to check"), el("p", { className: "muted" }, "When new streams come, or a list says something new, it stands here.")));
  const img = next.pic ? el("img", { src: `pictures/${next.pic}.jpg`, alt: "" }) : null;
  return el("section", { className: "first" }, img, el("div", {}, el("h2", { className: "question" }, FIRST[next.kind](next.n)), el("p", { className: "muted" }, next.about), el("a", { href: `#check/${next.kind}`, className: "press go", id: "check-them" }, "Check them")));
}

// The site was not written, or the server was not reached.
function wentWrong() {
  const { job } = desk;
  if (!job.failed && !job.silent) return null;
  return panel(job.failed ? "The site was not written" : "The server was not reached", [], job.silent ? el("p", { className: "bad", id: "silent" }, "The site is written, but the server gave no answer: what people sent is not here yet, and it does not know a new list of the team. It said:") : null,
    job.failed ? el("p", { className: "bad" }, "The program said:") : null, el("pre", {}, job.failed || job.silent));
}

function notYet() {
  const some = changes();
  return panel("Not on the site yet", [], some.length ? el("details", { id: "pending-list" }, el("summary", {}, plural(some.length, "change")), el("ul", { className: "list small" }, ...some.map((w) => el("li", {}, w)))) : null,
    el("p", { className: "muted small" }, some.length ? "They are saved. The button on top writes the pages of the site on this computer; if your site is on a server, upload it there afterwards."
      : "Nothing: every change is there. These are the pages on this computer. If your site is on a server, upload it there after each writing."));
}

// What people sent, as far as the server was asked.
function people() {
  const n = feedbackList.ready ? feedbackList.rows.length + feedbackList.left : 0, m = crew.ready ? crew.waiting : 0;
  return panel("People", [], n || m ? el("ul", { className: "list" }, n ? el("li", {}, el("a", { href: "#feedback" }, `${plural(n, "text")} of feedback`)) : null, m ? el("li", {}, el("a", { href: "#team" }, `${plural(m, "thing")} ${m === 1 ? "waits" : "wait"} for a yes of the team`)) : null)
    : el("p", { className: "muted small" }, feedbackList.ready || crew.ready ? "Nothing new since your last answer." : "The site takes nothing from people. The manual says how to switch that on: \"The team and what people send\"."));
}

function ends() {
  return el("div", { className: "row small" }, desk.site ? el("a", { href: desk.site, id: "see", target: "_blank" }, "See the site") : null, el("a", { href: "#", role: "button", id: "desk-settings", onclick: openSettings }, "Settings"), button("Close the desk", closeDesk, { id: "close" }),
    el("span", { className: "muted" }, "Open only on this computer."));
}

// Look at the job until it is over. One of these runs at a time.
let watching = false;
async function watch() {
  if (watching) return;
  watching = true;
  try {
    while (desk.job.runs) {
      await new Promise((done) => setTimeout(done, 500));
      desk.job = await ask("job");
      drawBar();
    }
    keep(await ask("state"));
  } catch (e) {
    tell(e.message, true);
  } finally {
    watching = false;
  }
}

// A button that opens and closes the list below its row.
function more(key, text) {
  const open = opened.has(key);
  return button(open ? "Close it" : text, () => {
    if (!opened.delete(key)) opened.add(key);
    drawStart();
  }, { ariaExpanded: String(open), "data-key": key });
}

// --- what helpers send (T-075) ---

const MOST_BYTES = 256 * 1024;       // suggestions.py refuses more

// A button that lets the operator choose a file. The program reads it, this page only passes it on.
function opener(text) {
  const input = el("input", { type: "file", accept: ".json,application/json", hidden: true, id: "suggestions-file" });
  input.addEventListener("change", async () => {
    const [file] = input.files;
    if (!file) return;
    input.value = "";
    try {
      if (file.size > MOST_BYTES) throw new Refused({ error: `${file.name} was not opened: it is larger than ${MOST_BYTES / 1024} KB; the site never writes such a file. Nothing was changed.` }, 0);
      const r = await ask("open", { name: file.name, text: await file.text() });
      heard(r);
      tell(r.said);
      drawStart();
    } catch (e) {
      if (!(e instanceof Refused)) throw e;
      tell(e.message, true);
    }
  });
  return el("span", {}, button(text, () => input.click(), { "data-key": "open-file" }), input);
}

function suggested() {
  if (!desk.files) {
    desk.files = [];
    ask("suggested").then((r) => { heard(r); if (r.files.length || r.answers.length) drawStart(); }, (e) => tell(e.message, true));
  }
  return desk.files.map((f, i) => {
    const left = f.of - f.done;
    const box = panel(`Suggestions from ${f.from}`, [i ? null : opener("Open another file")], el("ul", { className: "list" }, ...f.changes.map((c) => suggestion(c, f.from)),
      left > f.changes.length ? el("li", { className: "muted small" }, `and ${left - f.changes.length} more, after these`) : null));
    box.querySelector("h2").after(el("span", { className: "muted small" }, `${f.name}, ${plural(f.of, "change")}${f.done ? `, ${f.done} done` : ""}${f.voice ? `. ${f.voice.name} of your team said yes${f.voice.trusted ? "" : "; you did not mark them as trusted, so it waits for you"}` : ""}`));
    return box;
  });
}

// Every change of a file has its answer: a text for the helper, to copy into the chat (T-089).
function answers() {
  return (desk.answers || []).map((a) => {
    const text = el("textarea", { readOnly: true, rows: a.text.split("\n").length + 1, value: a.text, ariaLabel: `Answer to ${a.from}` });
    const copy = button("Copy the answer", async () => {
      try {
        await navigator.clipboard.writeText(a.text);
        copy.textContent = "Copied";
      } catch {
        text.select();                          // the browser does not let a page copy
        copy.textContent = "Marked: press Ctrl+C";
      }
    }, { className: "go" });
    return panel(`Tell ${a.from} what became of it`, [el("span", { className: "muted small" }, a.name)], text,
      el("p", { className: "muted small" }, "It never says why something was not taken: that can give away where somebody slept."),
      el("div", { className: "row" }, copy, doing("I sent it", async () => { heard(await ask("told", { id: a.id })); drawStart(); }, { ariaLabel: `I sent it to ${a.from}` })));
  });
}

function heard(r) {
  Object.assign(desk, { files: r.files, answers: r.answers });
}

// Moments that somebody may want to choose (T-079).
function chosen() {
  if (!desk.proposed) {
    return panel("Moments to choose from", [doing("Look for some", async (b) => {
      b.textContent = "Reading, some seconds ...";
      desk.proposed = await ask("proposed");
      drawStart();
    }, { id: "propose" })], el("p", { className: "muted small" }, "From the names of the chapters, the minutes in which it gets loud, and the clips of viewers if you had them looked for (vodlore twitch). Nothing is on the site before you keep it."));
  }
  const { list, of } = desk.proposed;
  return panel("Moments to choose from", [el("span", { className: "muted small" }, of > list.length ? `${list.length} of ${of}` : "")], list.length ? el("ul", { className: "list", id: "proposed" }, ...list.map((p) => proposal(p, async (yes, title) => {
    const said = await ask("propose", { video: p.video, chapter: p.chapter, t: p.t, title, keep: yes });
    keep(said, said.proposed);
    byId("content").focus();
  })))
    : el("p", { className: "muted" }, "No more proposals."));
}

// `answer(kept or not, the name that was typed)`; the page of the year has the same rows.
function proposal(p, answer) {
  const called = p.name || p.clip.title || "a clip";
  const name = el("input", { type: "text", value: p.name, maxLength: 200, ariaLabel: `Name of the moment: ${called}`, placeholder: "a name of your own", autocomplete: "off" });
  const row = el("li", { className: "suggestion" });
  row.append(el("div", { className: "row" }, name, playHere(p, row, called), doing("No", () => answer(false, name.value), { ariaLabel: `No: ${called}` }), doing("Keep", () => answer(true, name.value), { ariaLabel: `Keep: ${called}`, className: "go" })),
    p.pin ? el("p", { className: "small" }, "Marked on a map by a fan") : "",
    p.clip ? el("p", { className: "small" }, `Clipped by a viewer as "${p.clip.title}", seen ${p.clip.views.toLocaleString("en")} times`) : "",
    el("p", { className: "muted small" }, `${p.title || p.video}, ${longDay(p.date)}, ${clock(p.t)}`));
  return row;
}

function suggestion(c, from) {
  const words = (parts, mark) => el("div", { className: "said" }, ...parts.map(([text, other], i) => [i && !/^[,.]/.test(text) ? " " : "", other ? el(mark, {}, text) : text]).flat());
  const name = `${c.tag}, ${c.where}`;
  const answer = (how) => async () => {
    heard(await ask(how, { key: c.key }));
    keep(await ask("state"));
    byId("content").focus();
  };
  const row = el("li", { className: "suggestion" });
  row.append(el("div", { className: "row" }, el("span", { className: "kind" }, c.tag), el("span", {}, c.where),
    c.t == null || !c.video ? null : el("a", { href: `#subtitles/${c.video}/${Math.floor(c.t)}` }, clock(c.t)),
    c.video && !c.why ? playHere(c, row, name) : null, el("span", { className: "gap" }),
    el("span", { className: "answers" }, doing("Refuse", answer("refuse"), { ariaLabel: `Refuse: ${name}` }),
    c.why ? null : doing("Accept", answer("accept"), { ariaLabel: `Accept: ${name}`, className: "go" }))),
  el("div", { className: "sides" }, el("div", {}, el("span", { className: "muted small" }, "now on the site"), words(c.before, "del")),
    el("div", {}, el("span", { className: "muted small" }, "suggested"), words(c.after, "ins"))));
  if (c.note) row.append(el("p", { className: "muted small" }, `${from} writes: ${c.note}`));
  if (c.doubt) row.append(el("p", { className: "small doubt" }, `It waits for you: ${c.doubt}`));
  if (c.why) row.append(el("p", { className: "why" }, icon(MOON), c.why));
  return row;
}

// The minute itself, from YouTube, after a press; one player for all rows.
let preview = null;
function playHere(c, row, name) {
  return button([icon(PLAY, true), "Play here"], () => {
    preview?.stop();
    document.querySelector(".suggestion .screen")?.remove();
    const screen = el("div", { className: "screen" });
    row.append(screen);
    preview = makePlayer(screen, () => {});
    preview.play(c.video, Math.max(0, Math.floor(c.t) - 3), Math.floor(c.t) + 20, true);
  }, { className: "play", ariaLabel: `Play here: ${name}` });
}

// Everything else that waits: the other kinds of questions, and what the program found.
function waits() {
  const next = coming?.kinds.find(isNext), sign = () => icon("M4 2l4 4-4 4");
  const row = (n, text, more, key, open, props) => el("li", {}, open ? button([el("b", { className: "how-many" }, n), el("span", { className: "text" }, text, more ? el("span", { className: "muted small" }, more) : null), sign()], open, { className: "waits", "data-key": key, ariaExpanded: String(opened.has(key)) })
    : el("a", { className: "waits", "data-key": key, ...props }, el("b", { className: "how-many" }, n), el("span", { className: "text" }, text, more ? el("span", { className: "muted small" }, more) : null), sign()));
  const rows = (coming?.kinds || []).filter((k) => k.n && k !== next).map((k) => row(k.n.toLocaleString("en-US"), k.name, k.about + (k.later ? ` ${k.later} left for later.` : ""), `kind-${k.kind}`, null, { href: `#check/${k.kind}` }));
  const toggle = (key) => () => { if (!opened.delete(key)) opened.add(key); drawStart(); };
  for (const w of desk.waiting) {
    const [, n, text] = /^([\d,]+) (.*)$/.exec(w.head) || [null, "!", w.head], li = row(n, text[0].toUpperCase() + text.slice(1), w.text, w.key, w.list?.length ? toggle(w.key) : null, w.go ? { href: w.go } : {});
    if (opened.has(w.key) && w.list?.length) li.append(list(w));
    rows.push(li);
  }
  if (!desk.asked) {
    ask("asked").then((a) => { desk.asked = a; drawStart(); }, (e) => tell(e.message, true));
  } else if (desk.asked.list.length) {
    const li = row(desk.asked.of.toLocaleString("en-US"), `${desk.asked.of === 1 ? "minute" : "minutes"} in which somebody asks to keep something out`, "\"Don't clip this\", \"delete the VOD\" and the like. The words are still on the site.", "asked", toggle("asked"));
    if (opened.has("asked")) li.append(askedList(desk.asked));
    rows.push(li);
  }
  return el("section", { id: "after-that" }, el("div", { className: "row" }, el("h2", {}, "After that"), el("span", { className: "gap" }), desk.files?.length ? null : opener("Open a file of suggestions")),
    rows.length ? el("ul", { className: "list" }, ...rows) : el("p", { className: "muted" }, desk.asked && coming ? "Nothing else waits." : "Looking ..."));
}

function list(w) {
  const items = w.list.map((x) => el("li", { className: "row" },
    el("div", { className: "text" }, el("span", {}, x.title || x.video), el("span", { className: "muted small" }, x.text ? `${x.meta}: ${x.text}` : x.meta)),
    x.forget || w.key === "held" ? el("a", { href: `#subtitles/${x.video}/${Math.floor(x.t)}`, className: "small" }, "Open its subtitles") : null,
    x.forget ? doing("Forget it", async () => { keep(await ask("forget", { video: x.video, ...x.forget })); },
      { ariaLabel: `Forget the correction of ${x.forget.was}` }) : null));
  const hidden = (w.of || 0) - w.list.length;
  return el("ul", { className: "list inner" }, ...items, hidden > 0 ? el("li", { className: "muted small" }, `and ${hidden.toLocaleString("en-US")} more`) : null);
}

// Minutes in which somebody asks to keep something out of the recording.
function askedList(asked) {
  return el("ul", { className: "list inner" }, ...asked.list.map((a) => {
    const what = `${a.title || a.video}, ${clock(a.t)}`;
    return el("li", { className: "row" },
      el("div", { className: "text" }, el("span", {}, a.text), el("span", { className: "muted small" }, `${a.title || a.video}, ${longDay(a.date)}, ${clock(a.from)} to ${clock(a.to)}`)),
      el("a", { href: `#subtitles/${a.video}/${Math.floor(a.t)}`, className: "small" }, "Open its subtitles"),
      doing("Leave it", async () => { desk.asked = await ask("leave", { video: a.video, from: a.from }); drawStart(); }, { ariaLabel: `Leave it: ${what}` }),
      doing("Take it out", async () => {
        keep(await ask("cut", { video: a.video, from: a.from, to: a.to }));
        desk.asked = null;
        drawStart();
      }, { ariaLabel: `Take it out: ${what}`, className: "go" }));
  }));
}

// A new answer of the program, with what was looked up apart from it.
function keep(state, proposed = desk?.proposed) {
  desk = { ...state, asked: desk?.asked, files: desk?.files, answers: desk?.answers, far: desk?.far, proposed };
  drawStart();
}

// How far one point of the checklist is, year by year (T-115), and the stream that comes next.
const POINT = "vodlore-desk-point";

function readFar(point) {
  ask(`checklist?${new URLSearchParams({ point })}`).then((r) => { desk.far = r; drawStart(); }, (e) => tell(e.message, true));
}

function far() {
  if (!desk.far) return panel("Checked", [], el("p", { className: "muted", role: "status" }, "Counting ..."));
  const { point, points, all, years, next, page } = desk.far, done = years.reduce((n, y) => n + y.done, 0), most = Math.max(1, ...years.map((y) => y.all));
  const pick = el("select", { id: "far-point", ariaLabel: "What to look at", onchange: () => { keepIt(POINT, pick.value); readFar(pick.value); } },
    ...points.map((p) => el("option", { value: p.point, selected: p.point === point }, p.name)));
  const bars = el("ol", { id: "far" }, ...years.map((y) => {
    const bar = el("span", { className: "bar" }, el("span", {})), li = el("li", { title: `${y.year}: ${y.done.toLocaleString("en-US")} of ${y.all.toLocaleString("en-US")}` }, bar, el("span", { ariaHidden: "true" }, y.year.slice(2)), el("span", { className: "only-read" }, `${y.year}: ${y.done} of ${y.all}`));
    bar.style.height = `${Math.max(3, Math.round((130 * y.all) / most))}px`;
    bar.firstChild.style.height = `${(100 * y.done) / y.all}%`;
    return li;
  }));
  return panel("Checked", [pick], el("p", { className: "muted" }, el("b", { className: "big", id: "far-done" }, done.toLocaleString("en-US")), ` of ${plural(all, "stream")}`), bars,
    next ? el("a", { href: page === "where" ? `#check/stay/${next}` : `#${page}/${next}`, id: "far-next" }, page === "where" ? "The oldest one that nobody checked" : "The newest one that nobody checked") : el("p", {}, "All of them are checked."));
}

function safe() {
  return panel("Protected", [],
    el("ul", { className: "list signs" }, ...desk.protected.map((p) => el("li", { className: p.on ? "" : p.none ? "none" : "off" },
      icon(p.on ? TICK : DASH), el("div", { className: "text" }, el("span", {}, p.name), el("span", { className: "small" }, p.text))))),
    el("p", { className: "muted small", id: "why-hotels" }, "\"Hotel\" in the search box would find tonight's bed, and the one of the next visit. So these minutes are hidden, with random ones beside them. More in the manual: \"Hotels: what is hidden, and why\"."));
}

async function openSettings(e) {
  e.preventDefault();
  try {
    const { address } = await ask("settings", {});
    if (!window.open(address, "_blank")) window.location.assign(address);      // a browser that blocks new tabs
  } catch (err) {
    tell(err.message, true);
  }
}

const TODAY = 6;           // changes of today that are always shown

function today() {
  const { done } = desk;
  const undo = (ids) => async () => {
    keep(await ask("undo", { ids }));
    desk.asked = desk.files = desk.proposed = null;
    readFar(kept(POINT, "countries"));
    ask("check").then((said) => { coming = said; drawStart(); }, (e) => tell(e.message, true));
    drawStart();
    byId("content").focus();
  };
  const rows = done.map((d) => el("li", { className: "row" }, el("span", { className: "muted small" }, d.at), el("span", { className: "text" }, d.what), doing("Undo", undo([d.id]), { ariaLabel: `Undo: ${d.what}` })));
  return panel("Done today", done.length > 1 ? [doing("Undo all of it", undo(done.map((d) => d.id)))] : [], done.length
    ? el("div", {}, el("ul", { className: "list" }, ...rows.slice(0, TODAY)), rows.length > TODAY ? el("details", { open: opened.has("today"), ontoggle: (e) => { if (e.target.open) opened.add("today"); else opened.delete("today"); } },
      el("summary", {}, `All ${done.length} of them`), el("ul", { className: "list" }, ...rows.slice(TODAY))) : null)
    : el("p", { className: "muted small" }, "Nothing yet. Every change will stand here, each with its Undo."));
}

// --- the pages ---------------------------------------------------------------------------

// What an address of before leads to now.
function leadsTo(name, rest) {
  if (name === "waiting") return "#start";
  if (name !== "where") return null;
  const [to] = rest;
  return !to ? "#check" : to === "towns" ? "#check/bare" : to === "vodfrogs" ? "#check/differ" : /^[0-9]{4}$/.test(to) ? `#countries/${to}` : `#check/stay/${to}`;
}

const lastOf = {};         // part -> the page of it that was open last

function drawMenu(at) {
  const part = Object.keys(PARTS_OF).find((p) => at in PARTS_OF[p]) || at, pages = PARTS_OF[part];
  lastOf[part] = at;
  for (const a of byId("parts").querySelectorAll("a")) {
    const own = a.dataset.part;
    a.href = `#${lastOf[own] || Object.keys(PARTS_OF[own] || { [own]: 0 })[0]}`;
    if (own === part) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  byId("pages").hidden = !pages;
  byId("pages").replaceChildren(...Object.entries(pages || {}).map(([page, name]) => el("a", { href: `#${page}`, ariaCurrent: page === at ? "page" : null }, name)));
}

async function route() {
  if (window.location.hash === "#content") return;
  const [name, ...rest] = window.location.hash.slice(1).split("/"), to = leadsTo(name, rest);
  if (to) return window.location.replace(to);
  const at = name in PAGES ? name : "start";
  document.body.dataset.page = at;
  for (const id of Object.keys(PAGES)) byId(`page-${id}`).hidden = id !== at;
  drawMenu(at);
  tell("");
  try {
    await PAGES[at](...rest);
  } catch (e) {
    if (!(e instanceof Refused)) throw e;
    tell(e.message, true);
  }
  return undefined;
}

// The page that is open now, drawn from what the files say.
const again = () => READ[document.body.dataset.page]();

const busy = () => busyDrawing() || busyWriting() || busySorting() || busyCounting();

// --- "Refresh", in the head of every page (D-270) ------------------------------------------------------

const typed = new Set();   // the fields somebody wrote into: a page with one of them is not drawn anew
byId("content").addEventListener("input", (e) => { if (e.target.matches("textarea, input:not([type=search], [type=checkbox], [type=radio])")) typed.add(e.target); });

function halfWritten() {
  for (const field of typed) if (!field.isConnected) typed.delete(field);
  return busy() || [...typed].some((field) => field.value.trim() && field.checkVisibility());
}

// Whatever is new, from the server and from the files, on the page that is open. A silent server costs only its part.
async function refresh() {
  tell("Looking for what is new ...");
  const left = (r) => r.files.reduce((n, f) => n + f.of - f.done, 0), texts = () => (feedbackList.ready ? feedbackList.rows.length + feedbackList.left : 0);
  const had = left(await ask("suggested")), read = texts();
  let done = {}, silent = "";
  await readTeam();
  const heardOf = (e) => { if (!(e instanceof Refused)) throw e; silent = e.message; };
  await Promise.all([crew.ready && ask("ask-server", {}).then((r) => { ({ done, ...crew } = r); }).catch(heardOf), ask("feedback").then((r) => { feedbackList = r; }).catch(heardOf)]);
  const [state, now] = await Promise.all([ask("state"), ask("suggested")]);
  desk = { ...state, asked: desk?.asked, proposed: desk?.proposed, far: desk?.far, files: now.files, answers: now.answers };
  drawBar();
  drawPeopleCount();
  const half = halfWritten();
  if (!half) await again();
  const line = (n, one, more, href) => (n > 0 ? el("a", { href }, `${plural(n, one, more)} ${n === 1 ? "is" : "are"} new`) : null);
  const came = [line(left(now) - had, "suggestion", "suggestions", "#start"), line(done.ideas, "idea", "ideas", "#wishes"), line(texts() - read, "text of feedback", "texts of feedback", "#feedback"),
    done.picks ? el("a", { href: "#wishes" }, `${plural(done.picks, "idea")} ${done.picks === 1 ? "has" : "have"} an answer of the streamer`) : null,
    done.counted ? el("a", { href: "#start" }, `${plural(done.counted, "correction")} of your team ${done.counted === 1 ? "counts" : "count"} already`) : null,
    done.gone ? el("a", { href: "#wishes" }, `the team took ${plural(done.gone, "idea")} away`) : null,
    crew.ready && crew.waiting ? el("a", { href: `${crew.site}team.html`, target: "_blank", rel: "noopener noreferrer" }, `${plural(crew.waiting, "thing")} ${crew.waiting === 1 ? "waits" : "wait"} for a yes of the team`) : null].filter(Boolean);
  tell(el("span", {}, ...(silent ? [`${silent} What is on this computer was read again. `] : []), ...came.flatMap((a, i) => [i ? ", " : "", a]), came.length ? ". " : silent ? "" : "Nothing new. ",
    half ? "Something on this page is half written, so it stays as it is. Save it, then press \"Refresh\" again." : ""), Boolean(silent));
}

async function closeDesk() {
  if (busy()) return tell("Something is not saved yet. Save it or leave it, then close the desk.", true);
  try {
    await ask("close", {});
  } catch { /* it is closed already */ }
  document.body.replaceChildren(el("main", { className: "closed" }, el("h1", {}, "The desk is closed"),
    el("p", {}, "You can close this tab. ", el("code", {}, `${desk?.command || "vodlore"} admin`), " opens it again.")));
  return undefined;
}

window.addEventListener("beforeunload", (e) => { if (busy()) e.preventDefault(); });
byId("pending").before(doing("Refresh", refresh, { id: "refresh" }));
window.addEventListener("hashchange", route);
if (!window.location.hash || /^#(waiting|start)/.test(window.location.hash)) route();
else {
  ask("state").then((s) => { desk = s; drawBar(); }, (e) => tell(e.message, true));     // the name and the bar
  route();
}
countPeople();
