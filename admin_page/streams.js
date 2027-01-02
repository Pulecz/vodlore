// Streams sorted by hand (T-073, D-137): a list to tick and put into trips, and one stream with
// its title, its days, its chapters and its moments beside the video.
"use strict";

const PER_PAGE = 60;

const sorting = { where: null, q: "", ticked: new Map(), n: PER_PAGE, list: null };    // the list; `ticked`: id -> title
let one = null;            // the stream that is open, as the program said it
let viewer = null;
let form = null;           // {where, about, chapters, moment}: whether each part holds something that is not saved

const busySorting = () => Boolean(one && form && Object.values(form).some((f) => f?.changed()));

let comingStream = null;        // the promise of the stream that is being opened

function openStreams(video) {
  comingStream = openOne(video);
  return comingStream;
}

async function openOne(video) {
  if (!video) {
    if (busySorting()) {
      window.history.replaceState(null, "", `#streams/${one.video}`);
      return tell(`Something about ${one.title || one.video} is not saved. Save it or leave it first.`, true);
    }
    viewer?.stop();
    one = form = viewer = null;
    if (!byId("sorted")) drawSorting();
    return readList();
  }
  if (one?.video === video) return busySorting() ? undefined : readSorted();      // "Check" may have changed it
  if (busySorting()) return tell(`Something about ${one.title || one.video} is not saved. Save it or leave it, then open another stream.`, true);
  one = await ask(`stream/${video}`);
  drawOne();
  await readEvents(video);
}

async function readSorted() {
  if (!one) return readList();
  one = await ask(`stream/${one.video}`);
  drawParts();
  return readEvents(one.video);
}

// --- the list --------------------------------------------------------------------------------

function drawSorting() {
  const find = el("input", { type: "search", id: "sort-find", placeholder: "words of the title, or a date like 2025-04", autocomplete: "off", value: sorting.q });
  find.addEventListener("input", () => {
    Object.assign(sorting, { q: find.value, n: PER_PAGE });
    readList().catch((e) => tell(e.message, true));
  });
  const where = el("select", { id: "sort-in", onchange: () => {
    Object.assign(sorting, { where: where.value, n: PER_PAGE });
    sorting.ticked.clear();
    readList().catch((e) => tell(e.message, true));
  } });
  byId("page-streams").replaceChildren(
    el("section", { className: "panel", ariaLabel: "Streams" },
      el("div", { className: "row" }, el("label", { className: "field" }, el("span", { className: "muted small" }, "Which"), where),
        el("label", { className: "field" }, el("span", { className: "muted small" }, "Find a stream"), find)),
      el("div", { className: "row" }, el("label", { className: "tick-all" }, el("input", { type: "checkbox", id: "tick-all", onchange: tickAll }), " tick all that are shown"),
        el("span", { className: "muted small", id: "sort-said", role: "status" })),
      el("div", { id: "judge", hidden: true }), el("ul", { className: "list", id: "sorted" }), button("Show more", () => {
        sorting.n += 4 * PER_PAGE;
        readList().catch((e) => tell(e.message, true));
      }, { id: "sort-more", hidden: true })),
    el("section", { className: "panel", id: "put", ariaLabel: "What to do with the ticked streams", hidden: true }));
}

let reading = 0;
async function readList() {
  const mine = ++reading;
  const said = await ask(`sort?${new URLSearchParams({ in: sorting.where || "new", q: sorting.q, n: sorting.n })}`);
  if (mine !== reading || !byId("sorted")) return undefined;
  if (sorting.where === null && !said.of && !sorting.q) {     // nothing is new: everything without a trip, else everything
    sorting.where = "none";
    return readList();
  }
  sorting.where = said.in;
  sorting.list = said;
  const where = byId("sort-in");
  where.replaceChildren(el("option", { value: "new" }, "New, in no trip yet"), el("option", { value: "none" }, "All that are in no trip"), el("option", { value: "all" }, "All streams"),
    ...[["Trips", (t) => t.kind === "trip" && !t.found], ["Found by the program, and nobody checked them", (t) => t.found && !t.found.checked], ["Found by the program, checked", (t) => t.found?.checked],
      ["Tags", (t) => t.kind === "tag"]].map(([label, of]) => [label, said.trips.filter(of)]).filter(([, l]) => l.length).map(([label, l]) =>
      el("optgroup", { label }, ...l.map((t) => el("option", { value: t.slug }, `${t.title} (${t.of})`)))));
  where.value = said.in;
  judging(said.trips.find((t) => t.slug === said.in));
  byId("sorted").replaceChildren(...said.list.map(sortedRow));
  byId("sort-said").textContent = said.of ? `${plural(said.of, "stream")}${said.of > said.list.length ? `, the first ${said.list.length} are shown` : ""}` : "No stream fits.";
  byId("sort-more").hidden = said.of <= said.list.length;
  return ticks();
}

// A trip that the program found: its name and its days, and whether it is one.
function judging(t) {
  const box = byId("judge");
  box.hidden = !t?.found;
  if (!t?.found) return box.replaceChildren();
  const title = el("input", { type: "text", value: t.title, maxLength: 120, autocomplete: "off" }), from = el("input", { type: "date", value: t.found.from }), to = el("input", { type: "date", value: t.found.to });
  const tellIt = (is) => async () => {
    const r = await ask("judge", { trip: t.slug, is, title: title.value.trim(), first: from.value, last: to.value });
    if (!is) sorting.where = "none";
    return moved(r, () => is ? `${title.value.trim() || t.title} is right.` : `${t.title} is no trip, and goes off the site with the next update.`);
  };
  return box.replaceChildren(el("p", { className: "muted small" }, t.found.checked ? "Somebody checked this trip." : "The program found this trip in the titles, dates and countries of the streams. Below are its streams."),
    el("div", { className: "row end" }, field("Its name", title), field("The first day", from), field("The last day", to),
      doing(t.found.checked ? "Save" : "It is right", tellIt(true), { className: "go", id: "trip-right" }), doing("It is no trip", tellIt(false), { id: "trip-no" })));
}

function sortedRow(s) {
  const box = el("input", { type: "checkbox", checked: sorting.ticked.has(s.video), ariaLabel: `Tick ${s.title || s.video}`, onchange: () => {
    if (box.checked) sorting.ticked.set(s.video, s.title);
    else sorting.ticked.delete(s.video);
    ticks();
  } });
  box.dataset.video = s.video;
  return el("li", { className: "row" }, box, el("a", { href: `#streams/${s.video}`, className: "text" }, s.title || s.video),
    s.hidden ? el("span", { className: "small bad" }, "kept off the site") : null,
    ...s.in.map((t) => el("span", { className: "kind" }, where(t))),
    el("span", { className: "muted small" }, `${longDay(s.date)}${s.dur ? `, ${clock(s.dur)}` : ""}`));
}

const where = (t) => `${t.title}${t.day == null ? "" : `, day ${t.day}`}${t.part ? `, part ${t.part}` : ""}`;

function tickAll() {
  const on = byId("tick-all").checked;
  for (const s of sorting.list.list) {
    if (on) sorting.ticked.set(s.video, s.title);
    else sorting.ticked.delete(s.video);
  }
  for (const box of document.querySelectorAll("#sorted input")) box.checked = on;
  ticks();
}

// The box below the list: what can be done with the ticked ones.
function ticks() {
  const n = sorting.ticked.size, box = byId("put"), { trips, follow, list } = sorting.list;
  byId("tick-all").checked = list.length > 0 && list.every((s) => sorting.ticked.has(s.video));
  box.hidden = !n;
  if (!n) return box.replaceChildren();
  const before = byId("into")?.value, called = byId("into-title")?.value || "";
  const here = trips.find((t) => t.slug === sorting.where && !t.found);
  const into = el("select", { id: "into", onchange: named }, ...trips.filter((t) => t !== here && !t.found).map((t) => el("option", { value: t.slug }, t.title)),
    el("option", { value: "+trip" }, "a new trip"), el("option", { value: "+tag" }, "a new tag"));
  into.value = before && [...into.options].some((o) => o.value === before) ? before : follow || into.options[0].value;
  const title = el("input", { type: "text", id: "into-title", maxLength: 200, value: called, autocomplete: "off" });
  const name = el("label", { className: "field" }, el("span", { className: "muted small" }, "Its name"), title);
  function named() { name.hidden = !into.value.startsWith("+"); }
  named();
  return box.replaceChildren(el("div", { className: "row" }, el("b", {}, `${plural(n, "stream")} ticked`), el("span", { className: "gap" }),
    here ? doing(`Take ${n === 1 ? "it" : "them"} out of ${here.title}`, async () => moved(await ask("out", { videos: [...sorting.ticked.keys()], from: here.slug }),
      (r) => `${plural(r.n, "stream")} taken out of ${here.title}.`), { id: "take-out" }) : null),
  el("div", { className: "row end" }, el("label", { className: "field" }, el("span", { className: "muted small" }, "Put into"), into), name,
    doing("Put them there", async () => {
      const fresh = into.value.startsWith("+"), called = fresh ? title.value.trim() : into.selectedOptions[0].textContent;
      if (fresh && !called) {
        title.focus();
        throw new Refused({ error: `Give the new ${into.value.slice(1)} a name.` }, 0);
      }
      moved(await ask("put", { videos: [...sorting.ticked.keys()], ...(fresh ? { into: null, title: called, kind: into.value.slice(1) } : { into: into.value }) }),
        (r) => r.n ? `${plural(r.n, "stream")} put into ${called}.` : `They are in ${called} already.`);
    }, { className: "go", id: "put-there" })),
  el("p", { className: "muted small" }, "Days and parts are numbered by date, the way the trip counts so far. Each can be changed on the page of its stream."));
}

async function moved(r, text) {
  sorting.ticked.clear();
  await readList();
  tell([text(r), r.note].filter(Boolean).join(" "), false, r.saved);
  byId("content").focus();
}

// --- one stream ------------------------------------------------------------------------------

function drawOne() {
  const screen = el("div", { className: "screen" }), beside = (s, text, id, key) => (s ? el("a", { href: `#streams/${s.video}`, id, className: "press", "data-key": key, title: `${text}, ${longDay(s.date)}`, ariaLabel: `${text}: ${shortDay(s.date)}` }, shortDay(s.date)) : null);
  const at = el("span", { className: "muted small", id: "one-at", role: "status" });
  byId("page-streams").replaceChildren(
    el("div", { className: "row" }, el("a", { href: "#streams", id: "one-other" }, "All streams"), el("span", { className: "gap" }), beside(one.before, "The one before", "one-before", "ArrowLeft"), beside(one.after, "The one after", "one-after", "ArrowRight")),
    el("div", {}, el("h2", { id: "one-title", className: "question" }), el("p", { className: "muted", id: "one-facts" })),
    el("div", { className: "columns" },
      el("div", { className: "wide" }, el("section", { ariaLabel: "Player" }, screen, el("div", { id: "one-strip" }),
        el("div", { className: "row" }, button("5 seconds back", () => viewer.play(one.video, viewer.at - 5), { id: "one-back", disabled: true }), at, el("span", { className: "gap" }),
          button("A chapter begins here", () => form.chapters.here(viewer.at), { id: "chapter-here", disabled: true }),
          button("This is a moment", () => form.moment.here(viewer.at), { id: "moment-here", disabled: true }),
          one.spot ? button("A new country begins here", () => { borderIn(form.where.spot, viewer.at); drawSpotRows(form.where.spot); byId("one-where").scrollIntoView({ block: "nearest" }); }, { id: "border-here", disabled: true }) : null)),
      el("div", { id: "one-chapters" }), el("div", { id: "one-moments" }), el("div", { id: "one-events" })),
      el("div", { className: "side" }, el("div", { id: "one-where" }), el("div", { id: "one-about" }), el("div", { id: "one-rides" }), el("div", { id: "one-checks" }))));
  viewer = makePlayer(screen, () => {
    if (!byId("one-at")) return;
    byId("one-at").textContent = viewer.silent ? "YouTube's player does not tell its time. Type the time below." : viewer.speaks ? `at ${clock(viewer.at)}` : "";
    for (const id of ["one-back", "chapter-here", "moment-here", "border-here"]) if (byId(id)) byId(id).disabled = !viewer.speaks;
  });
  if (one.pic) screen.append(el("img", { src: `pictures/${one.video}.jpg`, alt: "" }));
  screen.append(one.removed ? el("p", { className: "muted" }, "This stream is not on YouTube any more. It can still be sorted.")
    : button("Play here", () => viewer.play(one.video, 0), { className: "start", id: "one-start" }));
  form = {};
  drawParts();
}

// The three forms, each as the files have it now; one that somebody is typing in stays.
function drawParts(saved) {
  drawChecks();
  drawSpot();
  drawRides();
  byId("one-title").textContent = one.title || one.video;
  byId("one-facts").textContent = `${longDay(one.date)}${one.dur ? `, ${clock(one.dur)}` : ""}`;
  for (const [name, draw] of Object.entries({ about: drawAbout, chapters: drawChapters, moment: drawMoments })) {
    if (name === saved || !form[name]?.changed()) form[name] = draw(byId({ about: "one-about", chapters: "one-chapters", moment: "one-moments" }[name]));
  }
}

// --- how the streamer got around (D-287): what "Travelled by" on the map has from this stream ---

function drawRides() {
  const box = byId("one-rides"), rows = one.rides || [];
  if (!rows.length) return box.replaceChildren();
  const say = async (name, body, text) => {
    const said = await ask(name, body);
    await readSorted();
    tell(text, false, said.saved);
  };
  const choice = (r) => {
    const pick = el("select", { ariaLabel: `How it went from ${r.a} to ${r.b}`, onchange: () => say("came", { video: r.video, to: r.to, by: pick.value }, `${r.a} to ${r.b}: ${(WENT_BY[pick.value] || "nobody knows how").toLowerCase()}.`).catch((e) => tell(e.message, true)) },
      ...Object.entries({ ...WENT_BY, unknown: "Nobody knows" }).map(([by, name]) => el("option", { value: by, selected: by === r.by }, name)));
    return pick;
  };
  return box.replaceChildren(panel("Travelled by", [], el("ul", { className: "list" }, ...rows.map((r) => el("li", { className: "row" },
    button([icon(PLAY, true), clock(r.t)], () => viewer.play(one.video, Math.max(0, r.t - 5)), { className: "link", ariaLabel: `Play it at ${clock(r.t)}` }),
    el("span", { className: "text" }, r.a ? `${r.a} to ${r.b}` : `${WENT_BY[r.by]}: ${r.text}`, r.a ? el("div", { className: "muted small" }, r.text ? `"${r.text}"` : r.km ? `${r.km.toLocaleString("en-US")} km, and no chapter says it` : "somebody said so") : null),
    r.to ? choice(r) : doing("No ride", () => say("noride", { video: one.video, t: r.t, by: r.by }, `"${r.text}" is no ride.`), { ariaLabel: `No ride: ${r.text}` }))))));
}

// --- where it was: country and towns, one press for both (D-280) ---

function drawSpot() {
  const { parts } = one.where, said = parts.every(([t]) => t !== null) && parts.length > 1;
  byId("one-strip").replaceChildren(...(said && one.dur ? [strip({ length: one.dur, parts })] : []));
  ({ world } = one);
  if (form.where?.changed()) return undefined;                 // somebody is typing in it
  const q = one.spot, box = byId("one-where"), look = one.checklist.find((c) => c.point === "where");
  if (!q) return box.replaceChildren(panel("Where was it?", [], el("p", { className: "muted" }, "This stream is on no page of the site, so nobody asks where it was.")));
  const spot = makeSpot("one-", q, rowsOfOne(q), q.towns, { save: saySpot, play: (video, t) => viewer.play(video, Math.max(0, t - 5)) }), was = heldIn(spot);
  form.where = { spot, changed: () => heldIn(spot) !== was };
  spot.label = () => {
    const stays = spot.rows.filter((r) => !r.airport), open = spot.rows.some((r) => !r.code && !r.typed?.trim()), towns = stays.flatMap((r) => [...r.towns.filter((t) => t.on).map((t) => t.name), ...(r.town?.trim() ? [r.town.trim()] : [])]);
    byId("one-right").querySelector(".what").textContent = `${form.where.changed() ? "Save" : "Right"}${one.next ? ", next one" : ""}`;
    byId("one-right").querySelector(".small").textContent = open ? "Say the country first" : stays.length ? `${inWords(stays.map((r) => r.name || r.typed.trim()))}: ${inWords([...new Set(towns)]) || "no town known"}` : "no country";
    byId("one-right").disabled = open;
  };
  const right = bigButton(el("span", { className: "what" }), "R", saySpot, { className: "go", id: "one-right", says: " " });
  box.replaceChildren(panel("Where was it?", [el("span", { className: `small ${look.state === "checked" ? "muted" : "afar"}`, id: "one-looked" }, CHECKED[look.state](look))],
    el("div", { id: "one-change-rows" }),
    el("div", { className: "row" }, button("Add a country", () => { spot.rows.push(landRow("")); drawSpotRows(spot); byId(`one-land-${spot.rows.length - 1}`)?.focus(); }, { className: "link", id: "one-change-add" }), el("span", { id: "one-change-only" })),
    parts.length > 1 && !said ? el("p", { className: "muted small" }, "From when on it was the second one is not said, so the game leaves this stream out. Play it, then press \"A new country begins here\".") : null,
    q.lines.length ? el("details", { open: !parts.length }, el("summary", {}, `${plural(q.lines.length, "sentence")} about countries`), el("ul", { className: "speaks" }, ...q.lines.map((l) => el("li", {},
      button([icon(PLAY, true), clock(l.t)], () => spot.play(l.video, l.t), { className: "link", ariaLabel: `Play it at ${clock(l.t)}` }), el("span", {}, `"${l.text}"`))))) : null,
    el("div", { className: "presses" }, right, bigButton("Later", "L", laterSpot, { id: "one-later", disabled: !one.next }), undoButton("one-undo")),
    el("p", { className: "muted small" }, kept(KEYS, "yes") === "yes" ? "Keys: R right, L later, U undo, and the arrows for the stream before and after." : "The keys are switched off on \"Check\"."),
    el("datalist", { id: "one-countries" }, ...world.map(([, name]) => el("option", { value: name })))));
  drawSpotRows(spot);
  for (const r of spot.rows) if (r.code) townsFor(spot, r).catch((e) => tell(e.message, true));
  return undefined;
}

// To the next stream that waits, or stay here when there is none or when something else on this page is not saved.
async function nextSpot(from, next, text, note, back) {
  form.where = null;
  const undo = back && canUndo(async () => {
    await back();
    if (one?.video === from) await readSorted();
    else await goToStream(from);
    await readBar();
  });
  if (!next || busySorting()) await readSorted();
  else await goToStream(next);
  tell(note || (next && one.video === from ? `${text} Something else on this page is not saved, so it stays open.` : text), Boolean(note), undo);
  await readBar();
}

async function goToStream(video) {
  const there = new Promise((done) => { window.addEventListener("hashchange", done, { once: true }); });
  window.location.hash = `#streams/${video}`;
  await there;                                                 // the way to a page clears the line on top
  await comingStream;
}

async function saySpot() {
  const { video, next, date } = one, said = await spotAnswer(form.where.spot);
  if (!said) return;
  const named = [...new Set(said.body.towns.map((t) => t.name))], text = `${shortDay(date)}: ${said.text.slice(0, -1)}${named.length ? `, with ${inWords(named)}` : ""}.`;
  let r;
  try {
    r = await ask("said", { ...said.body, who: byId("check-who").value });
  } catch (e) {
    if (e.field) byId(`one-${e.field}`)?.focus();
    throw e;
  }
  await nextSpot(video, next, text, r.note, r.saved ? () => ask("undo", { ids: [r.saved], short: true }) : null);
}

async function laterSpot() {
  const { video, next } = one;
  await ask("later", { kind: "one", key: video });
  await nextSpot(video, next, "It comes again at the end.", null, () => ask("later", { kind: "one", key: video, off: true }));
}

// --- its checklist (T-115): each question with its own answer; where it was is answered above it ---

const CHECKED = { none: () => "nobody looked", checked: (c) => `${c.by}, ${longDay(c.day)}`, changed: () => "changed, look again" };

function drawChecks(next) {
  const who = el("input", { type: "text", id: "check-who", maxLength: 40, value: kept(NAME, one.who), autocomplete: "off", oninput: () => keepIt(NAME, who.value) });
  const say = async (points, off) => {
    const saved = [];
    let r = null;
    for (const c of points) {
      r = await ask("tick", { video: one.video, point: c.point, off, who: who.value });
      if (r.saved) saved.push(r.saved);
    }
    one.checklist = r.checklist;
    drawChecks(r.next && !off ? { video: r.next, page: r.page, name: points.at(-1).name } : null);
    tell(`${points.length > 1 ? "All of it" : points[0].name}: ${off ? "not checked any more" : "checked"}.`, false, saved.length ? async () => { keep(await ask("undo", { ids: saved })); await readSorted(); } : undefined);
    if (points.length === 1) byId(`check-${points[0].point}`)?.focus();
  };
  const here = one.checklist.filter((c) => c.page !== "where"), open = here.filter((c) => c.state !== "checked");
  const tick = (c) => doing([el("span", { className: `mark ${c.state}`, ariaHidden: "true" }, c.state === "checked" ? icon(TICK) : ""), el("span", { className: "text" }, c.name, el("span", { className: "muted small" }, c.now || "none"))], () => say([c], c.state === "checked"),
    { id: `check-${c.point}`, className: "check", ariaPressed: String(c.state === "checked"), title: c.state === "checked" ? "Press: not checked" : "Press: this is right" });
  byId("one-checks").replaceChildren(panel("Checked", [el("label", { className: "row small" }, "Your name", who)],
    el("ul", { className: "list", id: "checks" }, ...here.map((c) => el("li", { className: "row" }, tick(c), el("span", { className: "muted small" }, CHECKED[c.state](c))))),
    el("div", { className: "row" }, open.length ? bigButton("All of it is right", "", () => say(open, false), { className: "go", id: "check-all" }) : el("p", {}, "All of it is checked."), one.words ? el("a", { href: `#subtitles/${one.video}`, id: "to-subtitles" }, "Subtitles") : null),
    next ? el("p", {}, el("a", { href: `#${next.page}/${next.video}`, id: "check-next" }, `The next stream for: ${next.name}`)) : null));
}

const field = (text, input, props = {}) => el("label", { className: "field", ...props }, el("span", { className: "muted small" }, text), input);

// Send one form; the other two keep what is typed in them.
async function sendOne(name, body, said) {
  try {
    one = await ask(name, { video: one.video, mark: one.mark, ...body });
  } catch (e) {
    for (const i of document.querySelectorAll("#page-streams [aria-invalid]")) i.removeAttribute("aria-invalid");
    if (e.field) {
      byId(e.field)?.setAttribute("aria-invalid", "true");
      byId(e.field)?.focus();
    }
    if (e.ask === "reload") {
      one = await ask(`stream/${one.video}`);
      drawParts();
    }
    throw e;
  }
  drawParts(name);
  tell([one.saved ? said : "Nothing was changed.", one.note].filter(Boolean).join(" "), false, one.saved);
}

function drawAbout(box) {
  const title = el("input", { type: "text", id: "title-now", maxLength: 200, value: one.title || "", autocomplete: "off" });
  const date = el("input", { type: "date", id: "date", value: one.date || "" });
  const hidden = el("input", { type: "checkbox", id: "hidden", checked: one.hidden }), into = el("select", { id: "one-into" }, ...one.all_trips.map((t) => el("option", { value: t.slug }, t.title)));
  const number = (v, label, max) => el("input", { type: "number", min: max === 99 ? 1 : 0, max, value: v ?? "", ariaLabel: label });
  const trips = one.trips.map((t) => ({ t, day: number(t.day, `Day in ${t.title}`, 9999), part: number(t.part, `Part in ${t.title}`, 99) }));
  const whole = (input) => (input.value === "" ? null : Number(input.value));
  const now = () => ({ title: title.value.trim(), date: date.value || null, hidden: hidden.checked,
    trips: trips.map(({ t, day, part }) => ({ slug: t.slug, day: whole(day), part: whole(part) })) });
  const was = JSON.stringify(now());
  const theirs = [one.youtube.title && one.youtube.title !== one.title ? `YouTube says: ${one.youtube.title}` : "", one.youtube.date !== one.date ? `YouTube says: ${longDay(one.youtube.date)}` : ""];
  box.replaceChildren(panel("When, and which trip", [],
    field("Title", title), theirs[0] ? el("p", { className: "muted small" }, theirs[0]) : null,
    el("div", { className: "row end" }, field("Day it was streamed", date), el("label", { className: "tick-all" }, hidden, " keep it off the site")),
    theirs[1] ? el("p", { className: "muted small" }, theirs[1]) : null,
    ...trips.map(({ t, day, part }) => el("div", { className: "row numbers" }, el("span", { className: "text" }, t.title),
      ...(t.kind === "trip" ? [el("label", { className: "small" }, "day ", day), el("label", { className: "small" }, "part ", part)] : []),
      doing("Take it out", async () => {
        const r = await ask("out", { videos: [one.video], from: t.slug });
        one = await ask(`stream/${one.video}`);
        drawParts("about");
        tell(`Taken out of ${t.title}.`, false, r.saved);
      }, { ariaLabel: `Take it out of ${t.title}` }))),
    ...one.found.map((t) => el("p", { className: "muted small" }, `The program counts it to "${t.title}"${t.day == null ? "" : `, day ${t.day}`}. "All streams" shows that trip, and there you can correct it.`)),
    one.trips.some((t) => t.kind === "trip") || !one.all_trips.length ? null : el("div", { className: "row end" }, field(one.found.length ? "Put it into a trip of your own" : "It is in no trip. Put it into", into), doing("Put it there", async () => {
      const r = await ask("put", { videos: [one.video], into: into.value });
      one = await ask(`stream/${one.video}`);
      drawParts("about");
      tell(`Put into ${into.selectedOptions[0].textContent}.`, false, r.saved);
    }, { id: "put-one" })),
    el("div", { className: "row" }, doing("Save", () => sendOne("about", now(), "Saved."), { className: "go", id: "save-about" }))));
  return { changed: () => JSON.stringify(now()) !== was };
}

function drawChapters(box) {
  const rows = el("ol", { className: "list", id: "chapter-rows" });
  const now = () => [...rows.children].map((li) => ({ t: li.querySelector(".time").value.trim(), title: li.querySelector(".name").value.trim() }));
  const add = (c, before = null) => {
    const li = el("li", { className: "row" }), t = el("input", { className: "time", type: "text", value: c.t, ariaLabel: "Chapter begins at", placeholder: "0:12:30", autocomplete: "off" });
    const name = el("input", { className: "name", type: "text", value: c.title, ariaLabel: "Name of the chapter", maxLength: 200, autocomplete: "off" });
    li.append(t, name, button("Play", () => { if (seconds(t.value) != null) viewer.play(one.video, seconds(t.value)); }, { ariaLabel: `Play from ${c.t || "this chapter"}`, disabled: one.removed }),
      button("Remove", () => { (li.nextElementSibling || li.previousElementSibling)?.querySelector(".name").focus(); li.remove(); numbers(); }, { ariaLabel: `Remove ${c.title || "this chapter"}` }));
    rows.insertBefore(li, before);
    numbers();
    return name;
  };
  const numbers = () => [...rows.children].forEach((li, i) => {
    li.querySelector(".time").id = `chapter-${i}-t`;
    li.querySelector(".name").id = `chapter-${i}-title`;
  });
  const here = (at) => add({ t: clock(at), title: "" }, [...rows.children].find((li) => seconds(li.querySelector(".time").value) > at) || null).focus();
  for (const c of one.chapters) add({ t: clock(c.t), title: c.title });
  const was = JSON.stringify(now());
  box.replaceChildren(panel(one.chapters.length ? `${plural(one.chapters.length, "chapter")}` : "No chapters", [el("span", { className: "muted small" }, one.by_hand ? "corrected by hand" : one.chapters.length ? "from YouTube" : "")],
    rows, el("div", { className: "row" }, button("Add a chapter", () => here(viewer.speaks ? viewer.at : seconds(rows.lastElementChild?.querySelector(".time").value || "0:00:00") + 60), { id: "chapter-add" }),
      el("span", { className: "gap" }), one.by_hand ? doing("Take YouTube's again", () => sendOne("chapters", { list: null }, "YouTube's chapters are back."), { id: "chapters-back" }) : null,
      doing("Save the chapters", () => sendOne("chapters", { list: now() }, "The chapters are saved."), { className: "go", id: "save-chapters" }))));
  return { changed: () => JSON.stringify(now()) !== was, here };
}

const seconds = (text) => (/^\d+(:\d{1,2}){0,2}$/.test(text) ? text.split(":").reduce((sum, n) => sum * 60 + Number(n), 0) : null);

function drawMoments(box) {
  let editing = null;                  // {m, now, was} while the form is open
  const list = el("ul", { className: "list" }), at = el("div", { id: "moment-form" });
  function edit(m) {
    const t = el("input", { type: "text", id: "moment-t", value: m.t, autocomplete: "off" }), title = el("input", { type: "text", id: "moment-title", value: m.title, maxLength: 200, autocomplete: "off" });
    const tags = el("input", { type: "text", id: "moment-tags", value: m.tags.join(", "), autocomplete: "off" }), start = el("input", { type: "checkbox", id: "moment-start", checked: m.start });
    const now = () => ({ t: t.value.trim(), title: title.value.trim(), tags: tags.value.split(",").map((x) => x.trim()).filter(Boolean), start: start.checked });
    editing = { now, was: m.ref ? JSON.stringify(now()) : "" };
    at.replaceChildren(el("div", { className: "correct" }, el("div", { className: "row end" }, field("Begins at", t, { className: "field short" }), field("Name", title)),
      field("Tags, with commas between them", tags), el("label", { className: "tick-all" }, start, " also under Start here, for new visitors"),
      el("div", { className: "row" }, doing(m.ref ? "Save" : "Set the moment", () => sendOne("moment", { ...now(), ref: m.ref || null }, "The moment is saved."), { className: "go", id: "save-moment" }),
        button("Leave it", () => { editing = null; at.replaceChildren(); byId("moment-add").focus(); }))));
    title.focus();
  }
  list.append(...one.moments.map((m) => el("li", { className: "row" }, el("span", { className: "muted small" }, clock(m.t)), el("span", { className: "text" }, m.title),
    m.start ? el("span", { className: "kind" }, "Start here") : null, ...m.tags.map((x) => el("span", { className: "muted small" }, x)),
    button("Play", () => viewer.play(one.video, m.t), { ariaLabel: `Play ${m.title}`, disabled: one.removed }), button("Change", () => edit({ ...m, t: clock(m.t) }), { ariaLabel: `Change ${m.title}` }),
    doing("Take it away", () => sendOne("moment", { ref: m.ref, away: true }, "Taken away."), { ariaLabel: `Take away ${m.title}` }))));
  box.replaceChildren(panel(one.moments.length ? plural(one.moments.length, "chosen moment") : "No chosen moments", [button("Add one", () => edit({ t: clock(viewer.at || 0), title: "", tags: [], start: false }), { id: "moment-add" })],
    one.waits ? el("p", { className: "muted small" }, one.waits === "places" ? "This stream is new. Its moments go on the site when its places do, after the stay is over."
      : one.waits === "again" ? "A moment beside words about a hotel, or with such a word in its name, stays off the site: this is a town you came back to, or no town is written down for this stream."
      : "This stream is new. A moment beside words about a hotel, or with such a word in its name, goes on the site when the stay is over.") : null, one.moments.length ? list : null, at));
  return { changed: () => Boolean(editing && JSON.stringify(editing.now()) !== editing.was), here: (sec) => edit({ t: clock(sec), title: "", tags: [], start: false }) };
}

