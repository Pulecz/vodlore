// Subtitles beside the video (D-129): the stream line by line, one line open at a time. What is
// saved goes into data/fixes/; the caption file is never touched.
"use strict";

const BEFORE = 0.6;        // a line is played from a little before its first word
const ENDS = 120;          // seconds at both ends of a stream where "Another place" never lands
const CHECKS = 10;         // streams shown under "not checked yet"

let stream = null;         // what the program said about it: {video, title, lines, rev, ...}
let line = null;           // the open line: {i, input, was}
let hits = [];             // the lines that hold what is looked for
let tube = null;           // what plays: YouTube's player, or the sound on this computer (sound.js)
let pointed = null;        // the row that is marked: found, or running
let counting = "";         // the counter whose "+1" stands beside each line
let tens = new Map();      // number of a line -> the second of it that counts for that counter
let asleep = 0;            // when the desk last heard that somebody is here

// --- the page --------------------------------------------------------------------------------

async function openSubtitles(video, second) {
  if (!video) return stream && !byId("another") ? drawStream() : stream ? undefined : choose();
  if (stream?.video !== video) {
    if (busyWriting()) return tell(`A line of ${stream.title || stream.video} is open. Save it or leave it, then open another stream.`, true);
    line = null;
    stream = await ask(`subs/${video}`);
    drawStream();
  }
  if (second) goTo(nearest(Number(second)));
}

const busyWriting = () => Boolean(line && line.input.value.trim() !== line.was);

// Which stream? By words of its title, or by its date.
async function choose() {
  tube?.stop();
  tube = stream = line = null;
  const input = el("input", { type: "search", id: "which", placeholder: "words of the title, a date like 2025-04, or the id", autocomplete: "off" });
  const found = el("div", { id: "streams" });
  let asked = 0;
  const look = async () => {
    const mine = ++asked, r = await ask(`streams?q=${encodeURIComponent(input.value)}`);
    if (mine !== asked) return;                            // a later question has gone out
    const rows = (list) => el("ul", { className: "list" }, ...list.map((s) => el("li", { className: "row" },
      el("a", { href: `#subtitles/${s.video}`, className: "text" }, s.title || s.video), s.heard && s.sound ? el("span", { className: "kind" }, "sound is here") : "",
      el("span", { className: "muted small" }, `${longDay(s.date)}${s.dur ? `, ${clock(s.dur)}` : ""}${s.checked ? ", checked" : ""}`))));
    found.replaceChildren(...(r.check.length ? [el("div", { id: "to-check" }, el("h3", {}, `Heard by a program, not checked yet: ${r.unchecked}`), rows(r.check.slice(0, CHECKS))),
      el("h3", {}, "All streams")] : []),
    r.list.length ? rows(r.list) : el("p", { className: "muted" }, "No stream with captions has that in its title, its date or its id."),
    r.of > r.list.length ? el("p", { className: "muted small" }, `${r.of.toLocaleString("en-US")} streams, the newest ${r.list.length} are shown. Type to find the others.`) : "");
  };
  input.addEventListener("input", () => look().catch((e) => tell(e.message, true)));
  byId("page-subtitles").replaceChildren(panel("Which stream?", [], el("label", { className: "field" }, el("span", { className: "muted small" }, "Find a stream"), input), found));
  await look();
}

function drawStream() {
  const find = el("input", { type: "search", id: "find", placeholder: "find in this stream", ariaLabel: "find in this stream", oninput: mark,
    onkeydown: (e) => { if (e.key === "Enter" && hits.length) { e.preventDefault(); nextHit(e.shiftKey ? -1 : 1); } } });
  const screen = el("div", { className: "screen", id: "screen" });
  pointed = null;
  const rows = el("ol", { id: "lines", ariaLabel: "What was said", onclick: pressed });
  byId("page-subtitles").replaceChildren(
    el("div", { className: "row headline" }, el("h2", {}, stream.title || stream.video), el("span", { className: "muted small", id: "facts" }),
      stream.heard && !stream.checked ? doing("Checked", checked, { id: "checked", title: "The words are good enough. Deletes the sound on this computer." }) : "",
      el("span", { className: "gap" }), el("span", { className: "muted small", id: "find-said", role: "status" }), find,
      button("Another stream", () => {
        if (busyWriting()) return tell("A line is open. Save it or leave it first.", true);
        if (window.location.hash === "#subtitles") choose().catch((e) => tell(e.message, true));
        else {
          stream = null;
          window.location.hash = "#subtitles";
        }
      }, { id: "another" })),
    el("div", { className: "columns" }, el("div", { className: "wide" }, el("section", { className: "panel", ariaLabel: "Player" }, screen, el("div", { id: "bar" }), steer()), el("div", { id: "elsewhere" }),
      el("p", { className: "muted small" }, "The caption file keeps every word it has. Corrections stand in a file beside it, and each can be taken back.")),
    el("section", { className: "panel lines", ariaLabel: "Lines" }, rows)));
  listenTo(Boolean(stream.sound));
  drawLines();
  playerSaid();
}

// Which of the two plays. The sound is the quick one, YouTube has the picture.
function listenTo(sound, from) {
  const screen = byId("screen");
  tube?.stop();
  tube = sound ? makeSound(byId("bar"), stream.video, playerSaid, () => {
    stream.sound = false;
    listenTo(false);
    tell("The sound can not be played: it was deleted meanwhile, or this browser does not know its kind. YouTube's player takes over.", true);
  }) : makePlayer(screen, playerSaid);
  screen.replaceChildren();
  still(screen);
  tube.speed(Number(byId("speed").value));
  if (from != null && !(stream.removed && !sound)) tube.play(stream.video, from);
  playerSaid();
}

// A line of another stream ("the same mistake") is only with YouTube.
function playOf(video, t, until) {
  if (tube.local && video !== stream.video) listenTo(false);
  tube.play(video, t, until);
}

async function checked() {
  const r = await ask("checked", { video: stream.video, who: kept(NAME, null) });
  const { freed } = r;
  stream = r;
  if (tube.local) listenTo(false);
  byId("checked").remove();
  drawLines();
  playerSaid();
  tell(`Checked.${freed ? ` The sound is deleted, ${Math.round(freed / 1e6).toLocaleString("en-US")} MB are free again.` : ""}`);
}

// Before the first press: the stream's picture from the archive, nothing from outside.
function still(screen) {
  if (stream.pic) screen.append(el("img", { src: `pictures/${stream.video}.jpg`, alt: "" }));
  if (tube.local) return;
  screen.append(stream.removed ? el("p", { className: "muted" }, "This stream is not on YouTube any more. Its captions can still be corrected.")
    : button("Play here", () => playLine(line ? line.i : 0), { className: "start", id: "start" }));
}

function steer() {
  const stop = el("input", { type: "checkbox", id: "stop", checked: !stream.sound });      // who checks words lets it run
  const speed = el("select", { id: "speed", onchange: () => tube.speed(Number(speed.value)) },
    ...[0.5, 0.75, 1, 1.25, 1.5].map((v) => el("option", { value: v, selected: v === 1 }, String(v))));
  return el("div", { className: "row", id: "steer" },
    button("Play this line again", () => playLine(line ? line.i : nearest(tube.at)), { id: "again", className: "go" }),
    button("3 seconds back", () => tube.play(tube.video || stream.video, tube.at - 3), { id: "back" }),
    button("Pause", () => tube.pause(), { id: "pause" }),
    button("Another place", somewhere, { id: "somewhere", title: "Jumps to a line anywhere in the stream. A few of them tell how good the words are." }),
    stream.sound ? button("", () => listenTo(!tube.local, tube.video ? tube.at : null), { id: "other" }) : "",
    el("label", { className: "small muted" }, "Speed ", speed), el("span", { className: "gap" }),
    el("label", { className: "small muted" }, stop, " stop after each line"), countingPick(),
    el("p", { className: "muted small", id: "silent", hidden: true }, "YouTube's player does not answer this page. Lines still play from their second; stop it in the player itself."),
    stream.heard && !stream.checked && !stream.sound ? el("p", { className: "muted small", id: "no-sound" }, "A program heard these words. To check them quickly, load the sound to this computer: ",
      el("code", {}, `${stream.command} listen --sound ${stream.video.startsWith("-") ? "-- " : ""}${stream.video}`)) : "");
}

// What can be pressed depends on what the player told.
function playerSaid() {
  if (!byId("pause")) return;
  byId("pause").textContent = tube.playing || !tube.video ? "Pause" : "Go on";
  for (const id of ["pause", "speed", "stop"]) byId(id).disabled = tube.silent || (id === "pause" && !tube.speaks);
  for (const id of ["again", "back", "somewhere"]) byId(id).disabled = dumb() || (id === "back" && !tube.video);
  byId("silent").hidden = !tube.silent;
  if (byId("other")) byId("other").textContent = tube.local ? "Picture from YouTube" : "Sound from this computer";
  goAlong();
}

const dumb = () => stream.removed && !tube.local;

// The line that runs is marked, and the list goes with it as long as nobody scrolled away from it.
function goAlong() {
  if (!tube.playing || tube.video !== stream.video) return;
  const now = performance.now();
  if (now - asleep > 60_000) {                             // hours of listening ask the program for nothing else
    asleep = now;
    ask("job").catch(() => {});
  }
  const rows = byId("lines"), row = rows.children[nearest(tube.at)];
  if (!row || row === pointed) return;
  const list = rows.getBoundingClientRect(), seen = (r) => r.bottom > list.top && r.top < list.bottom;
  const along = !line && (!pointed?.isConnected || seen(pointed.getBoundingClientRect()));
  point(row);
  const r = row.getBoundingClientRect();
  if (along && (r.top < list.top || r.bottom > list.bottom)) bring(row, 0.3);
}

// The list moves, not the page: the stream's name and the player stay where they are.
function bring(row, part) {
  const rows = byId("lines");
  rows.scrollIntoView({ block: "nearest" });
  const list = rows.getBoundingClientRect();
  rows.scrollTop += row.getBoundingClientRect().top - list.top - list.height * part;
}

function point(row) {
  pointed?.classList.remove("here");
  pointed = row;
  row?.classList.add("here");
}

// Nobody listens to eight hours. A few places, taken blindly, tell how good the words are.
function somewhere() {
  const end = (stream.dur || stream.lines.at(-1)?.t || 0) - ENDS;
  const talk = stream.lines.map((l, i) => ({ l, i })).filter(({ l }) => (l.now ?? l.was).split(" ").length > 4);
  const inside = talk.filter(({ l }) => l.t > ENDS && l.t < end), from = inside.length ? inside : talk;
  if (!from.length) return tell("No line of this stream has more than four words.", true);
  const { i } = from[Math.floor(Math.random() * from.length)];
  goTo(i);
  playLine(i);
}

function playLine(i) {
  const l = stream.lines[i], after = stream.lines[i + 1];
  if (!l || dumb()) return;
  tube.play(stream.video, l.t - BEFORE, byId("stop").checked || line ? (after ? after.t + 0.2 : l.t + 8) : null);
}

function drawLines() {
  const rows = byId("lines");
  const old = rows.children;
  tens = new Map(stream.counts.filter((c) => c.id === counting).map((c) => [nearest(c.t), c.t]));
  stream.lines.forEach((l, i) => {
    const key = keyOf(l, i);
    if (old[i]?.dataset.is === key && !(line && line.i === i)) return;      // thousands of lines, few change
    const li = oneLine(l, i);
    li.dataset.is = key;
    if (old[i]) old[i].replaceWith(li);
    else rows.append(li);
  });
  while (rows.children.length > stream.lines.length) rows.lastChild.remove();
  const n = stream.fixes;
  byId("facts").textContent = `${longDay(stream.date)}, ${plural(stream.lines.length, "line")}, ${n.toLocaleString("en-US")} corrected${stream.checked ? `, checked on ${longDay(stream.checked)}` : ""}`;
  mark();
}

// What a row shows: it is drawn anew when this changes.
const keyOf = (l, i) => JSON.stringify([l.t, l.was, l.now, counting, tens.get(i)]);

function oneLine(l, i) {
  const at = button(clock(l.t), null, { className: "from", ariaLabel: `Play from ${clock(l.t)}`, disabled: dumb() });
  const text = el("span", { className: "text" });
  if (l.now == null) text.append(l.was);
  else if (!l.now) text.append(el("em", { className: "muted" }, "nobody said this"), " ", el("del", {}, l.was));
  else text.append(...changed(l.was, l.now));
  const li = el("li", { value: i + 1 }, at, text);
  if (l.now != null) li.append(el("span", { className: "fixed" }, icon(TICK), el("span", { className: "sr-only" }, "corrected")));
  const edit = button("", null, { className: "edit", ariaLabel: `Correct ${clock(l.t)}: ${l.now ?? l.was}` });
  edit.append(icon("M2 10l.6-2.4L8.2 2l1.8 1.8-5.6 5.6z"));
  if (counting) {
    const on = tens.has(i);
    li.append(button(on ? "1" : "+1", null, { className: "plus", ariaPressed: String(on), ariaLabel: `${on ? "1 counted" : "+1"} at ${clock(l.t)}: ${l.now ?? l.was}`, title: on ? "press again to take it out" : "" }));
  }
  li.append(edit);
  return li;
}

// The line as it is now, and struck through behind it the words that stood there.
function changed(was, now) {
  const a = was.split(" "), b = now.split(" ");
  let from = 0, end = 0;
  while (from < Math.min(a.length, b.length) && a[from] === b[from]) from++;
  while (end < Math.min(a.length, b.length) - from && a.at(-1 - end) === b.at(-1 - end)) end++;
  const old = a.slice(from, a.length - end).join(" ");
  return [now, " ", old ? el("del", {}, old) : ""];
}

function pressed(e) {
  const b = e.target.closest("button"), li = e.target.closest("li");
  if (!b || !li || li.classList.contains("open")) return;
  const i = [...li.parentElement.children].indexOf(li);
  if (b.classList.contains("from")) playLine(i);
  else if (b.classList.contains("plus")) plusOne(i).catch((err) => { if (!(err instanceof Refused)) throw err; tell(err.message, true); });
  else if (b.classList.contains("edit")) openLine(i);
}

// "It happened here": once more for the counter that is chosen, or once less.
async function plusOne(i) {
  const at = tens.get(i), r = await ask("count", { id: counting, video: stream.video, t: at ?? Math.floor(stream.lines[i].t), yes: true, away: at != null });
  stream.counts = r.counts;
  drawLines();
  byId("lines").children[i].querySelector(".plus")?.focus();
  tell(at == null ? "Counted." : "Taken out.", false, r.saved);
}

// Which counter: only those that a person counts, and that fit this stream.
function countingPick() {
  if (!stream.counters.some((c) => c.id === counting)) counting = "";
  if (!stream.counters.length) return "";
  const pick = el("select", { id: "counting", onchange: () => { counting = pick.value; drawLines(); } }, el("option", { value: "" }, "nothing"),
    ...stream.counters.map((c) => el("option", { value: c.id, selected: c.id === counting }, c.name)));
  return el("label", { className: "small muted" }, "Count ", pick);
}

function openLine(i) {
  if (i === line?.i) return line.input.focus();
  if (busyWriting()) {
    line.input.focus();
    return tell("Save this line or leave it first.", true);
  }
  closeLine();
  tell("");
  const l = stream.lines[i];
  if (!l) return;
  const input = el("input", { type: "text", id: "text", value: l.now ?? l.was, maxLength: 400, autocomplete: "off", spellcheck: true });
  const saveIt = doing("Save and next", () => save(input.value), { className: "go", id: "save" });
  const form = el("div", { className: "correct" },
    el("p", { className: "small" }, el("span", { className: "time" }, clock(l.t)), el("span", { className: "muted" }, `the captions say: ${l.was}`)),
    el("label", { className: "field" }, el("span", { className: "muted small" }, "What was said"), input),
    el("div", { className: "row" }, saveIt, doing("Nobody said this", () => save(""), { id: "nobody" }),
      button("Leave it", () => leave(), { id: "leave" }), el("span", { className: "gap" }), el("span", { className: "muted small" }, "Enter saves, Esc leaves it")));
  input.addEventListener("keydown", (e) => {
    if (e.isComposing) return;
    if (e.key === "Enter") {
      e.preventDefault();
      saveIt.click();
    } else if (e.key === "Escape") {
      leave();
    }
  });
  let soon = 0;
  input.addEventListener("input", () => {
    clearTimeout(soon);
    soon = setTimeout(() => lookElsewhere(i, input.value), 400);
  });
  const li = byId("lines").children[i];
  li.classList.add("open");
  li.replaceChildren(form);
  delete li.dataset.is;
  line = { i, input, was: l.now ?? l.was };
  li.scrollIntoView({ block: "nearest" });
  input.focus();
  if (tube.video) playLine(i);
}

function closeLine() {
  if (!line) return;
  const { i } = line;
  line = null;
  const li = byId("lines").children[i], fresh = oneLine(stream.lines[i], i);
  fresh.dataset.is = keyOf(stream.lines[i], i);
  li.replaceWith(fresh);
  return fresh;
}

function leave() {
  tell("");
  closeLine()?.querySelector(".edit").focus();
}

const place = (i) => ({ video: stream.video, rev: stream.rev, from: stream.lines[i].from, to: stream.lines[i].to });

async function save(text) {
  const { i } = line, l = stream.lines[i], next = l.to;
  if (text.trim() !== line.was) {
    let said;
    try {
      said = await ask("fix", { ...place(i), text });
    } catch (e) {
      if (e.ask === "reload") {                          // somebody else changed the file: show it, keep what was typed
        stream = await ask(`subs/${stream.video}`);
        line = null;
        drawLines();
        const now = stream.lines.findIndex((x) => x.from <= l.from && l.from < x.to);
        openLine(Math.max(0, now));
        line.input.value = text;
      }
      throw e;
    }
    stream = said;
    line = null;
    drawLines();
    if (said.saved) tell(text ? "Saved." : "Saved: nobody said this.", false, said.saved);
    lookElsewhere(stream.lines.findIndex((x) => x.from <= l.from && l.from < x.to), text);
  } else {
    closeLine();
  }
  const on = stream.lines.findIndex((x) => x.from >= next);
  if (on >= 0) {
    const note = byId("said"), kept = [...note.childNodes], hidden = note.hidden;
    openLine(on);                                         // it clears the note; the Undo stays reachable
    note.replaceChildren(...kept);
    note.hidden = hidden;
  }
}

// The words that this line corrects, everywhere else in the archive.
let looking = 0;
async function lookElsewhere(i, text) {
  const mine = ++looking, box = byId("elsewhere");
  if (!box || !stream.lines[i] || !text.trim()) return box?.replaceChildren();
  try {
    const { list } = await ask(`elsewhere?${new URLSearchParams({ ...place(i), text })}`);
    if (mine !== looking || !byId("elsewhere")) return;
    box.replaceChildren(...list.filter((f) => f.streams).map(sameMistake));
  } catch (e) {
    if (!(e instanceof Refused)) throw e;                  // half a word typed, or the file changed: saving says it
  }
}

function sameMistake(f) {
  if (f.times == null) {
    return panel(`"${f.was}" stands in ${plural(f.streams, "stream")}`, [], el("p", { className: "muted small" },
      "In that many it is surely right somewhere. Correct a longer piece of the line, then all of them can be changed at once."));
  }
  const rows = el("ul", { className: "list" });
  let shown = 0;
  const add = (n) => {
    for (const x of f.first.slice(shown, shown + n)) {
      rows.append(el("li", { className: "row" }, el("span", { className: "muted small" }, `${x.title || x.video}, ${clock(x.t)}`), el("span", { className: "text" }, x.text),
        button("Play here", () => playOf(x.video, x.t - 2, null), { ariaLabel: `Play here: ${x.title || x.video}, ${clock(x.t)}` })));
    }
    shown += n;
    rest.hidden = f.first.length <= shown;
    rest.textContent = `Show ${f.first.length - shown} more`;
  };
  const rest = button("", () => add(20));
  const box = panel(`"${f.was}" stands in ${plural(f.streams, "stream")}, ${plural(f.times, "time")}`,
    [doing(`Make it ${f.now} in all ${f.times.toLocaleString("en-US")}`, () => everywhere(f), { className: "go" })], rows, rest);
  add(3);
  return box;
}

async function everywhere(f) {
  const r = await ask("everywhere", { was: f.was, now: f.now });
  looking++;
  byId("elsewhere").replaceChildren();
  line = null;
  await readStream();
  if (r.times) tell(`Corrected ${plural(r.times, "time")} in ${plural(r.streams, "stream")}.`, false, r.saved);
  else tell("Nothing was left to correct: it is right everywhere already.");
}

// The stream again as the files have it now.
async function readStream() {
  if (!stream) return;
  line = null;
  stream = await ask(`subs/${stream.video}`);
  drawLines();
}

// --- finding in the stream -------------------------------------------------------------------

function mark() {
  const want = byId("find").value.trim().toLowerCase();
  hits = [];
  stream.lines.forEach((l, i) => {
    const hit = want && (l.now ?? l.was).toLowerCase().includes(want);
    if (hit) hits.push(i);
    byId("lines").children[i].classList.toggle("hit", Boolean(hit));
  });
  hits.at = -1;
  byId("find-said").textContent = want ? (hits.length ? `${plural(hits.length, "line")}, Enter goes to the next` : "not in this stream") : "";
  if (hits.length) nextHit(1);
}

function nextHit(step) {
  hits.at = (hits.at + step + hits.length) % hits.length;
  goTo(hits[hits.at]);
  if (hits.length > 1) byId("find-said").textContent = `${hits.at + 1} of ${hits.length}, Enter goes to the next`;
}

function nearest(t) {
  const i = stream.lines.findIndex((l) => l.t > t + 0.5);
  return Math.max(0, (i < 0 ? stream.lines.length : i) - 1);
}

function goTo(i) {
  const rows = byId("lines").children;
  point(rows[i]);
  if (rows[i]) bring(rows[i], 0.5);
}
