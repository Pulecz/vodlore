// Counters and challenges (T-093, D-143): what the team wants to have counted, and where somebody
// has to say whether it counts. Everything is a file that a person could write, each press has
// its Undo.
"use strict";

let tally = null;          // what the program said last: {counters, trips, challenges, reading}
let looked = null;         // {id, trip, said}: the counter whose places are open
let filling = null;        // the form that is open: {changed()}

const busyCounting = () => Boolean(filling?.changed());

async function openCounters(id) {
  if (busyCounting()) return undefined;                    // somebody typed; it is still there
  tally = await ask("counters");
  looked = tally.counters.some((c) => c.id === id && !c.every) ? { id, trip: looked?.id === id ? looked.trip : "", said: null } : null;
  if (looked) looked.said = await ask(placesOf(looked));
  drawCounters();
  return follows();
}

const readCounters = () => openCounters(looked?.id);
const placesOf = ({ id, trip }) => `places?${new URLSearchParams({ id, trip })}`;

// The program reads the streams beside the page; the numbers grow until it is done.
let following = false;
async function follows() {
  if (following) return;
  following = true;
  try {
    while (tally.reading.runs && document.body.dataset.page === "counters") {
      await new Promise((done) => setTimeout(done, 700));
      const before = tally, said = await ask("counters");
      if (tally !== before) continue;                      // a press was answered meanwhile, and is newer
      const over = !said.reading.runs;
      tally = said;
      if (over && looked) looked.said = await ask(placesOf(looked));
      if (over && !busyCounting()) drawCounters();
      else if (byId("count-reading")) byId("count-reading").textContent = progress();
    }
  } catch (e) {
    if (!(e instanceof Refused)) throw e;
    tell(e.message, true);
  } finally {
    following = false;
  }
}

const progress = () => (tally.reading.failed || (tally.reading.runs ? `Reading the streams, once for new words: ${tally.reading.done.toLocaleString("en-US")} of ${tally.reading.of.toLocaleString("en-US") || "..."}` : ""));

function drawCounters() {
  filling = null;
  byId("page-counters").replaceChildren(
    panel("Counters", [button("New counter", () => counterForm(null), { id: "counter-new", className: "go" })],
      el("p", { className: "muted small" }, "How often something is said, or how often it happened. A counter is on the site only when you put it there."),
      el("p", { className: "small", id: "count-reading", role: "status" }, progress()),
      el("div", { id: "counter-form" }),
      tally.counters.length ? el("ul", { className: "list", id: "counters" }, ...tally.counters.map(counterRow)) : null),
    looked ? placesPanel() : "",
    panel("Challenges", [button("New challenge", () => challengeForm(null), { id: "challenge-new", className: "go" })],
      el("p", { className: "muted small" }, "They stand on the page of their trip. One of no trip, like 100 countries, stands on the page of all years."),
      el("div", { id: "challenge-form" }),
      tally.challenges.length ? el("ul", { className: "list", id: "challenges" }, ...tally.challenges.map(challengeRow)) : null));
}

// Send one form or press, and show what came of it.
async function counted(name, body, said) {
  let r;
  try {
    r = await ask(name, body);
  } catch (e) {
    for (const i of document.querySelectorAll("#page-counters [aria-invalid]")) i.removeAttribute("aria-invalid");
    const field = byId(e.field === "name" ? (name === "counter" ? "counter-name" : "challenge-title") : e.field || "none");
    field?.setAttribute("aria-invalid", "true");
    field?.focus();
    if (e.ask === "reload") {
      filling = null;
      await readCounters();
    }
    throw e;
  }
  filling = null;
  tally = r;
  if (looked && !tally.counters.some((c) => c.id === looked.id && !c.every)) looked = null;
  if (looked) looked.said = await ask(placesOf(looked));
  drawCounters();
  tell([r.saved ? said : "Nothing was changed.", r.note].filter(Boolean).join(" "), false, r.saved);
  byId("content").focus();
  follows();
  return undefined;
}

// --- counters ----------------------------------------------------------------------------------

function counterRow(c) {
  const change = (more, said) => counted("counter", { ref: c.ref, ...c, ...more }, said);
  const about = [c.every ? "every time it is said" : "what somebody confirms", c.trip ? `only ${c.in}` : "all streams", c.words.length ? `"${c.words.join("\", \"")}"` : "no words to look for"].join(", ");
  return el("li", { className: "row" },
    el("b", { className: "how-many" }, c.n.toLocaleString("en-US")),
    el("div", { className: "text" }, el("b", {}, c.name), el("span", { className: "muted small" }, about)),
    c.show ? el("span", { className: "kind" }, "on the site") : null,
    c.every ? null : el("a", { href: `#counters/${c.id}`, className: "small" }, c.words.length ? `Look at ${plural(c.open, "place")}` : "What was counted"),
    button("Change", () => counterForm(c), { ariaLabel: `Change ${c.name}` }),
    c.show ? doing("Take it off the site", () => change({ show: false }, `${c.name} is not on the site any more.`), { ariaLabel: `Take it off the site: ${c.name}` })
      : doing("Put it on the site", () => change({ show: true }, `${c.name} is on the site once the site is written.`), { ariaLabel: `Put it on the site: ${c.name}`, className: "go" }));
}

const tripPick = (id, value, first) => el("select", { id }, ...(first ? [el("option", { value: "" }, first)] : []), ...tally.trips.map((t) => el("option", { value: t.slug, selected: t.slug === value }, t.title)));

function counterForm(c) {
  if (busyCounting()) return tell("The open form is not saved. Save it or leave it first.", true);
  const name = el("input", { type: "text", id: "counter-name", value: c?.name || "", maxLength: 80, autocomplete: "off", placeholder: "Cats petted" });
  const words = el("input", { type: "text", id: "counter-words", value: c ? c.words.join(", ") : "", autocomplete: "off", placeholder: "meow, petting the cat" });
  const trip = tripPick("counter-trip", c?.trip, "all streams");
  const kind = (every, text, more) => el("label", { className: "choice" }, el("input", { type: "radio", name: "counter-kind", value: every, checked: Boolean(c?.every) === Boolean(every) }),
    el("span", {}, el("b", {}, text), el("span", { className: "muted small" }, more)));
  const kinds = el("div", { role: "radiogroup", ariaLabel: "What counts" },
    kind("", "Only what somebody confirms", "It happened: you look at the places where the words fall, or press +1 beside a line of a stream."),
    kind("1", "Every time it is said", "No work, but it also counts jokes and old stories."));
  const now = () => ({ name: name.value.trim(), words: words.value.split(",").map((w) => w.trim()).filter(Boolean), trip: trip.value || null, every: Boolean(kinds.querySelector("input:checked").value) });
  const was = JSON.stringify(now());
  openForm("counter-form", el("form", { className: "correct", onsubmit: (e) => e.preventDefault() },
    el("div", { className: "row end" }, field("Its name", name), field("Of", trip)),
    field("Words to look for, with commas between them", words), kinds,
    el("div", { className: "row" }, doing(c ? "Save" : "Make it", () => counted("counter", { ref: c?.ref || null, show: c?.show || false, ...now() }, c ? "Saved." : `${now().name} is made. Only you see it so far.`), { className: "go", id: "save-counter", type: "submit" }),
      button("Leave it", () => leaveForm("counter-new")), el("span", { className: "gap" }),
      c ? doing("Take it away", async (b) => {
        try {
          await counted("counter", { ref: c.ref, away: true, sure: b.dataset.sure === "1" }, `${c.name} is taken away.`);
        } catch (e) {
          if (e.ask !== "Take the counter away") throw e;
          b.dataset.sure = "1";
          b.textContent = `Yes, with ${plural(c.n, "count")}`;
          tell(e.message, true);
        }
      }, { id: "counter-away" }) : null)), () => JSON.stringify(now()) !== was);
  return name.focus();
}

function openForm(id, form, changed) {
  for (const other of ["counter-form", "challenge-form"]) byId(other).replaceChildren();
  byId(id).replaceChildren(form);
  filling = { changed };
}

function leaveForm(back) {
  filling = null;
  drawCounters();                                          // the numbers may be newer than the rows
  tell("");
  byId(back).focus();
}

// --- the places of one counter -----------------------------------------------------------------

const whereOf = (p) => el("div", { className: "row small" }, el("span", { className: "muted" }, `${p.title || p.video}, ${longDay(p.date)}`), el("a", { href: `#subtitles/${p.video}/${p.t}` }, clock(p.t)));

function placesPanel() {
  const { said, trip } = looked, c = tally.counters.find((x) => x.id === looked.id);
  const only = c.trip ? null : tripPick("places-trip", trip, "all streams");
  only?.addEventListener("change", async () => {
    looked.trip = only.value;
    looked.said = await ask(placesOf(looked));
    drawCounters();
    byId("places-trip").focus();
  });
  const answer = (p, yes) => async () => {
    const r = await ask("count", { id: c.id, video: p.video, t: p.t, yes });
    await readCounters();
    tell(yes ? "Counted." : "Does not count.", false, r.saved);
    (document.querySelector("#places .go") || byId("content")).focus();
  };
  const what = (p) => `${p.title || p.video}, ${clock(p.t)}`;
  return el("section", { className: "panel", id: "looking", ariaLabel: `Places of ${c.name}` },
    el("div", { className: "row" }, el("h2", {}, `${c.name}: ${said.of ? `${plural(said.of, "place")} to look at` : "no place to look at"}`), el("span", { className: "gap" }), only ? el("label", { className: "small muted" }, "in ", only) : null,
      el("a", { href: "#counters", className: "small" }, "Close it")),
    c.words.length ? el("p", { className: "muted small" }, "One place for each 20 minutes in which the words fall, the newest stream first.")
      : el("p", { className: "muted small" }, "It has no words to look for. Open a stream under Subtitles, choose this counter there, and press +1 beside a line."),
    el("ul", { className: "list", id: "places" }, ...said.list.map((p) => {
      const row = el("li", { className: "suggestion" });
      row.append(el("div", { className: "row" }, el("span", { className: "text" }, p.text), playHere(p, row, what(p)),
        doing("No", answer(p, false), { ariaLabel: `No: ${what(p)}` }), doing("Counts", answer(p, true), { ariaLabel: `Counts: ${what(p)}`, className: "go" })),
        whereOf(p));
      return row;
    })),
    said.n ? el("details", { id: "so-far" }, el("summary", { className: "small" }, `Counted ${plural(said.n, "time")} so far`),
      el("ul", { className: "list" }, ...said.counted.map((p) => el("li", { className: "row" }, whereOf(p), el("span", { className: "gap" }),
        doing("Take it out", async () => {
          const r = await ask("count", { id: c.id, video: p.video, t: p.t, away: true });
          await readCounters();
          byId("so-far")?.setAttribute("open", "");
          tell("Taken out.", false, r.saved);
        }, { ariaLabel: `Take it out: ${what(p)}` }))))) : null);
}

// --- challenges --------------------------------------------------------------------------------

const HOW = { done: "done", failed: "failed", open: "not finished" };

function challengeRow(c) {
  return el("li", { className: "row" },
    el("div", { className: "text" }, el("b", {}, c.title), el("span", { className: "muted small" },
      [c.in, HOW[c.status], c.of ? `${c.have} of ${c.of}${c.unit ? ` ${c.unit}` : ""}` : "", c.note || ""].filter(Boolean).join(", "))),
    c.video ? el("a", { href: `#subtitles/${c.video}/${seconds(String(c.t)) ?? 0}`, className: "small" }, `its moment, ${c.t}`) : null,
    button("Change", () => challengeForm(c), { ariaLabel: `Change ${c.title}` }),
    doing("Take it away", () => counted("challenge", { ref: c.ref, away: true }, `${c.title} is taken away.`), { ariaLabel: `Take it away: ${c.title}` }));
}

function challengeForm(c) {
  if (busyCounting()) return tell("The open form is not saved. Save it or leave it first.", true);
  const text = (id, value, props = {}) => el("input", { type: "text", id: `challenge-${id}`, value: value ?? "", autocomplete: "off", ...props });
  const title = text("title", c?.title, { maxLength: 200, placeholder: "500 km by bicycle" }), trip = tripPick("challenge-trip", c ? c.trip : tally.trips[0]?.slug, "no trip, for everything");
  const status = el("select", { id: "challenge-status" }, ...Object.entries(HOW).map(([k, v]) => el("option", { value: k, selected: k === (c?.status || "open") }, v)));
  const have = text("have", c?.have, { inputMode: "decimal" }), of = text("of", c?.of, { inputMode: "decimal" }), unit = text("unit", c?.unit, { maxLength: 40, placeholder: "km" });
  const note = text("note", c?.note, { maxLength: 300 }), link = text("link", c?.video ? `https://youtu.be/${c.video}?t=${seconds(String(c.t)) ?? 0}` : "", { placeholder: "https://youtu.be/...?t=3600" });
  const number = (i) => (i.value.trim() === "" ? null : Number.isFinite(Number(i.value.replace(",", "."))) ? Number(i.value.replace(",", ".")) : i.value);
  const now = () => ({ trip: trip.value, title: title.value.trim(), status: status.value, have: number(have), of: number(of), unit: unit.value.trim(), note: note.value.trim(), link: link.value.trim() });
  const was = JSON.stringify(now());
  openForm("challenge-form", el("form", { className: "correct", onsubmit: (e) => e.preventDefault() },
    el("div", { className: "row end" }, field("The challenge", title), field("Of the trip", trip), field("How it went", status)),
    el("details", { open: Boolean(c?.of) }, el("summary", {}, "It can be counted, for example 3 of 5 km"),
      el("div", { className: "row end" }, field("How far, as a number (may stay empty)", have), field("Out of how many", of), field("Of what (may stay empty)", unit))),
    field("A line below it (may stay empty)", note), field("Its moment: a YouTube link with a time (may stay empty)", link),
    el("div", { className: "row" }, doing(c ? "Save" : "Write it down", () => counted("challenge", { ref: c?.ref || null, ...now() }, "The challenge is saved."), { className: "go", id: "save-challenge", type: "submit" }),
      button("Leave it", () => leaveForm("challenge-new")))), () => JSON.stringify(now()) !== was);
  return title.focus();
}

