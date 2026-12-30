// The admin's desk (D-129): what waits, what is protected, what was done today, and the way of
// the changes to the site. The other pages are streams.js, subtitles.js, draw.js, counters.js,
// year.js, where.js, placelist.js, wishes.js, game.js and feedback.js; a page that is not looked at is hidden, not thrown away, so a line half drawn is still there.
"use strict";

const byId = (id) => document.getElementById(id);
const PAGES = { waiting: openWaiting, streams: openStreams, subtitles: openSubtitles, map: openMap, counters: openCounters, year: openYear, where: openWhere, places: openPlaces, wishes: openWishes, game: openGame, feedback: openFeedback };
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

// --- Waiting ----------------------------------------------------------------------------------

async function openWaiting() {
  desk = await ask("state");
  drawWaiting();
  if (desk.job.runs) watch();
}

function drawWaiting() {
  const focus = document.activeElement?.dataset?.key, chosenPoint = document.activeElement?.id === "far-point";
  byId("title").textContent = desk.title;
  document.title = `${desk.title}: admin's desk`;
  byId("see").hidden = !desk.site;
  if (desk.site) byId("see").href = desk.site;
  byId("page-waiting").replaceChildren(pending(), el("div", { className: "columns" },
    el("div", { className: "wide" }, ...suggested(), ...answers(), waits(), chosen()), el("div", { className: "side" }, far(), safe(), today())));
  drawPending();
  if (chosenPoint) byId("far-point")?.focus();
  if (focus) document.querySelector(`#page-${document.body.dataset.page} [data-key="${CSS.escape(focus)}"]`)?.focus();
  count();
}

function count() {
  const n = desk.waiting.length + (desk.asked?.list.length ? 1 : 0) + (desk.files || []).reduce((sum, f) => sum + f.of - f.done, 0);
  byId("count").textContent = n || "";
}

// The page of the year has the bar too: moments are chosen there, and nobody looked for them here.
function drawPending() {
  if (desk) byId("year-pending")?.replaceChildren(pending("-year"));
}

// The bar on top: how many changes the site does not show, and the button that brings them there.
function pending(page = "") {
  const { job } = desk, list = [...desk.pending, ...(desk.settings ? ["The settings"] : [])], n = list.length;
  const bar = el("section", { className: "panel pending", id: `pending${page}`, ariaLabel: "Changes not on the site yet" });
  const row = el("div", { className: "row" });
  bar.append(row);
  if (job.runs) {
    row.append(el("b", {}, "The site is being written"), el("span", { className: "muted small", role: "status" }, `${job.said}, ${job.seconds} s`));
    return bar;
  }
  row.append(el("b", {}, n ? `${plural(n, "change")} ${n === 1 ? "is" : "are"} not on the site yet` : "Every change is on the site"),
    el("span", { className: "muted small" }, n ? "They are saved. The button writes the pages of the site on this computer; if your site is on a server, upload it there afterwards."
      : "These are the pages on this computer. If your site is on a server, upload it there after each writing."),
    el("span", { className: "gap" }));
  if (n) row.append(more("pending", n === 1 ? "Look at it" : "Look at them"));
  if (n || job.failed) row.append(doing(n === 1 ? "Put it on the site" : "Put them on the site", async () => {
    desk.job = (await ask("write", {})).job;
    drawWaiting();
    watch();
  }, { className: "go", id: `write${page}` }));
  if (n && opened.has("pending")) bar.append(el("ul", { className: "list small" }, ...list.map((w) => el("li", {}, w))));
  if (job.silent) bar.append(el("p", { className: "bad", id: `silent${page}` }, "The site is written, but the server was not reached: what people sent is not here yet, and it does not know a new list of the team. It said:"), el("pre", {}, job.silent));
  if (job.failed) bar.append(el("p", { className: "bad" }, "The site was not written. The program said:"), el("pre", {}, job.failed));
  return bar;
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
      for (const said of document.querySelectorAll(".pending [role=status]")) if (desk.job.runs) said.textContent = `${desk.job.said}, ${desk.job.seconds} s`;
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
    drawWaiting();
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
      drawWaiting();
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
    ask("suggested").then((r) => { heard(r); if (r.files.length || r.answers.length) drawWaiting(); }, (e) => tell(e.message, true));
  }
  return desk.files.map((f, i) => {
    const left = f.of - f.done;
    const box = panel(`Suggestions from ${f.from}`, [i ? null : opener("Open another file")], el("ul", { className: "list" }, ...f.changes.map((c) => suggestion(c, f.from)),
      left > f.changes.length ? el("li", { className: "muted small" }, `and ${left - f.changes.length} more, after these`) : null));
    box.querySelector("h2").after(el("span", { className: "muted small" }, `${f.name}, ${plural(f.of, "change")}${f.done ? `, ${f.done} done` : ""}`));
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
      el("div", { className: "row" }, copy, doing("I sent it", async () => { heard(await ask("told", { id: a.id })); drawWaiting(); }, { ariaLabel: `I sent it to ${a.from}` })));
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
      drawWaiting();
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

function waits() {
  const rows = desk.waiting.map((w) => el("li", {},
    el("div", { className: "row" }, el("div", { className: "text" }, el("b", {}, w.head), el("span", { className: "muted small" }, w.text)),
      w.go ? el("a", { href: w.go, className: "small" }, w.button) : null, w.list?.length ? more(w.key, w.button) : null),
    opened.has(w.key) ? list(w) : null));
  if (!desk.asked) {
    ask("asked").then((a) => { desk.asked = a; drawWaiting(); }, (e) => tell(e.message, true));
  } else if (desk.asked.list.length) {
    rows.push(askedRow(desk.asked));
  }
  return panel(desk.files?.length ? "Everything else that waits" : "What waits for you", desk.files?.length ? [] : [opener("Open a file of suggestions")], rows.length ? el("ul", { className: "list" }, ...rows)
    : el("p", { className: "muted" }, desk.asked ? "Nothing. Everything is looked at." : "Looking ..."));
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
function askedRow(asked) {
  const n = asked.of;
  return el("li", {}, el("div", { className: "row" }, el("div", { className: "text" },
    el("b", {}, `In ${plural(n, "minute")} somebody asks to keep something out`),
    el("span", { className: "muted small" }, "\"Don't clip this\", \"delete the VOD\" and the like. The words are still on the site.")), more("asked", "Look at them")),
  opened.has("asked") ? el("ul", { className: "list inner" }, ...asked.list.map((a) => {
    const what = `${a.title || a.video}, ${clock(a.t)}`;
    return el("li", { className: "row" },
      el("div", { className: "text" }, el("span", {}, a.text), el("span", { className: "muted small" }, `${a.title || a.video}, ${longDay(a.date)}, ${clock(a.from)} to ${clock(a.to)}`)),
      el("a", { href: `#subtitles/${a.video}/${Math.floor(a.t)}`, className: "small" }, "Open its subtitles"),
      doing("Leave it", async () => { desk.asked = await ask("leave", { video: a.video, from: a.from }); drawWaiting(); }, { ariaLabel: `Leave it: ${what}` }),
      doing("Take it out", async () => {
        keep(await ask("cut", { video: a.video, from: a.from, to: a.to }));
        desk.asked = null;
        drawWaiting();
      }, { ariaLabel: `Take it out: ${what}`, className: "go" }));
  })) : null);
}

// A new answer of the program, with what was looked up apart from it.
function keep(state, proposed = desk?.proposed) {
  desk = { ...state, asked: desk?.asked, files: desk?.files, answers: desk?.answers, proposed };
  drawWaiting();
}

// How far one point of the checklist is, year by year (T-115), and the stream that comes next.
const POINT = "vodlore-desk-point";

function readFar(point) {
  ask(`checklist?${new URLSearchParams({ point })}`).then((r) => { desk.far = r; drawWaiting(); }, (e) => tell(e.message, true));
}

function far() {
  if (!desk.far) {
    if (document.body.dataset.page === "waiting") readFar(kept(POINT, "countries"));      // the other pages do not show it
    return panel("What is checked", [], el("p", { className: "muted", role: "status" }, "Counting ..."));
  }
  const { point, points, all, years, next, page } = desk.far;
  const pick = el("select", { id: "far-point", ariaLabel: "What to look at", onchange: () => { keepIt(POINT, pick.value); readFar(pick.value); } },
    ...points.map((p) => el("option", { value: p.point, selected: p.point === point }, `${p.name}: ${p.done.toLocaleString("en-US")}`)));
  return panel("What is checked", [pick], el("p", { className: "muted small" }, `Of ${plural(all, "stream")}. Each point has its own answer, and asks again when something changes.`),
    el("table", { id: "far" }, el("thead", {}, el("tr", {}, ...["Year", "Checked", "Of"].map((h) => el("th", { scope: "col" }, h)))),
      el("tbody", {}, ...years.map((y) => el("tr", {}, el("th", { scope: "row" }, y.year), el("td", {}, y.done.toLocaleString("en-US")), el("td", {}, y.all.toLocaleString("en-US")))))),
    next ? el("a", { href: `#${page}/${next}`, id: "far-next" }, page === "where" ? "The oldest one that nobody checked" : "The newest one that nobody checked") : el("p", {}, "All of them are checked."));
}

function safe() {
  return panel("Protected", [el("a", { href: "#", className: "small", role: "button", onclick: openSettings }, "Settings")],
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

function today() {
  const { done } = desk;
  const undo = (ids) => async () => {
    keep(await ask("undo", { ids }));
    desk.asked = desk.files = desk.proposed = null;
    drawWaiting();
    byId("content").focus();
  };
  return panel("Done today", done.length > 1 ? [doing("Undo all of it", undo(done.map((d) => d.id)))] : [], done.length
    ? el("ul", { className: "list" }, ...done.map((d) => el("li", { className: "row" }, el("span", { className: "muted small" }, d.at),
      el("span", { className: "text" }, d.what), doing("Undo", undo([d.id]), { ariaLabel: `Undo: ${d.what}` }))))
    : el("p", { className: "muted small" }, "Nothing yet. Every change will stand here, each with its Undo."));
}

// --- the pages ---------------------------------------------------------------------------

async function route() {
  if (window.location.hash === "#content") return;
  const [name, ...rest] = window.location.hash.slice(1).split("/");
  const at = name in PAGES ? name : "waiting";
  document.body.dataset.page = at;
  for (const id of Object.keys(PAGES)) byId(`page-${id}`).hidden = id !== at;
  for (const a of document.querySelectorAll("header nav a")) {
    if (a.getAttribute("href") === `#${at}`) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  tell("");
  try {
    await PAGES[at](...rest);
  } catch (e) {
    if (!(e instanceof Refused)) throw e;
    tell(e.message, true);
  }
}

// The page that is open now, drawn from what the files say.
async function again() {
  if (document.body.dataset.page === "waiting") await openWaiting();
  else await { map: readTrip, streams: readSorted, subtitles: readStream, counters: readCounters, year: readYear, where: readWhere, places: readPlaces, wishes: readWishes, game: readGame, feedback: readFeedback }[document.body.dataset.page]();
}

byId("close").addEventListener("click", async () => {
  if (busyDrawing() || busyWriting() || busySorting() || busyCounting()) return tell("Something is not saved yet. Save it or leave it, then close the desk.", true);
  try {
    await ask("close", {});
  } catch { /* it is closed already */ }
  document.body.replaceChildren(el("main", { className: "closed" }, el("h1", {}, "The desk is closed"),
    el("p", {}, "You can close this tab. ", el("code", {}, `${desk?.command || "vodlore"} admin`), " opens it again.")));
});
window.addEventListener("beforeunload", (e) => { if (busyDrawing() || busyWriting() || busySorting() || busyCounting()) e.preventDefault(); });
window.addEventListener("hashchange", route);
if (!window.location.hash || window.location.hash.startsWith("#waiting")) route();
else {
  ask("state").then((s) => { desk = s; drawWaiting(); }, (e) => tell(e.message, true));     // the name and the number in the bar
  route();
}
if (!window.location.hash.startsWith("#feedback")) countFeedback();
