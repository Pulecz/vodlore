// What happened in the open stream, read by the local model (T-116): lines from which a person makes
// moments and challenges. Nothing here is on the site; a line may be wrong, or name a hotel.
"use strict";

let events = null;         // {video, lines, read, old, words, minutes, runs, other, done, of, failed, lost}
let eventsAsked = false;   // one loop asks how far the model is

// Fill the panel of this stream; a line that somebody is typing in stays until the list is new.
async function readEvents(video) {
  const said = await ask(`happened/${video}`);
  if (one?.video !== video) return;
  events = { video, ...said };
  drawEvents();
  followEvents();
}

async function followEvents() {
  if (eventsAsked) return;
  eventsAsked = true;
  try {
    while (events?.runs && one?.video === events.video) {
      await new Promise((done) => setTimeout(done, 700));
      const { video } = events, said = await ask(`happened/${video}`);
      if (one?.video !== video || events.video !== video) break;
      const over = !said.runs;
      events = { video, ...said };
      if (over) drawEvents();
      else byId("events-said").textContent = eventsSaid();
    }
  } catch (e) {
    tell(e.message, true);
  } finally {
    eventsAsked = false;
  }
}

function eventsSaid() {
  if (events.runs) return `The model is reading: part ${events.done + 1}${events.of ? ` of ${events.of}` : ""} ...`;
  if (events.failed) return `The model did not answer: ${events.failed}`;
  if (!events.words) return "This stream has no words that could be read.";
  if (events.read === null) return `Not read yet. It takes about ${plural(events.minutes, "minute")} and keeps the graphics card busy.`;
  return [events.lines.length ? "About one line in seven is wrong: look before you keep it." : "Nothing is left to look at.", events.old ? "The captions are new since then." : "",
    events.lost ? `${plural(events.lost, "part")} had no usable answer.` : ""].filter(Boolean).join(" ");
}

function drawEvents() {
  const start = () => doing(events.read === null ? "Read this stream" : "Read it again", async () => {
    events = { video: one.video, ...await ask("letread", { video: one.video }) };
    drawEvents();
    byId("events-said").focus();
    followEvents();
  }, { id: "events-read", className: events.read === null ? "go" : "", disabled: events.other, title: events.other ? "The model reads another stream now" : "" });
  byId("one-events").replaceChildren(panel("What happened, read by the local model", events.words && !events.runs ? [start()] : [],
    el("p", { className: "muted small", id: "events-said", role: "status", tabIndex: -1 }, eventsSaid()),
    events.lines.length && !events.runs ? el("ul", { className: "list", id: "events" }, ...events.lines.map(eventRow)) : null));
}

function eventRow(e) {
  const name = el("input", { type: "text", value: e.what, maxLength: 200, ariaLabel: `Name, at ${clock(e.t)}`, autocomplete: "off" });
  const play = (t, text, more) => button(text, () => viewer.play(one.video, Math.max(0, t - 5)), { className: "small", ariaLabel: `Play at ${clock(t)}`, disabled: one.removed, ...more });
  const row = el("li", {});
  const after = (r, text) => async () => {
    const next = row.nextElementSibling || row.previousElementSibling;
    row.remove();
    events.lines.splice(events.lines.indexOf(e), 1);
    byId("events-said").textContent = eventsSaid();
    (next?.querySelector("input") || byId("events-said")).focus();
    tell(text, false, r?.saved);
  };
  const moment = async () => {
    const title = name.value.trim();
    await sendOne("moment", { t: clock(e.t), title, tags: [], start: false, ref: null }, `A moment: ${title}`);
    await after(null, "")();
    tell(`A moment: ${title}`, false, one.saved);
  };
  const no = async () => {
    await ask("noline", { video: one.video, t: e.t, kind: e.kind, what: e.what });
    await after(null, "It is not shown again.")();
  };
  const buttons = [doing("No", no, { ariaLabel: `No: ${e.what}` })];
  let how = null;
  if (e.kind === "happened") buttons.push(doing("Moment", moment, { className: "go", ariaLabel: `Make a moment: ${e.what}` }));
  else if (one.trips.length) {
    const status = el("select", { ariaLabel: "How it went" }, ...Object.entries(HOW).map(([k, v]) => el("option", { value: k, selected: k === e.status }, v)));
    const trip = one.trips.length > 1 ? el("select", { ariaLabel: "Of the trip" }, ...one.trips.map((t) => el("option", { value: t.slug }, t.title))) : null;
    how = el("div", { className: "row" }, status, trip);
    buttons.push(doing("Challenge", async () => {
      const r = await ask("challenge", { trip: trip?.value || one.trips[0].slug, title: name.value, status: status.value, link: `https://youtu.be/${one.video}?t=${e.t}` });
      await after(r, `A challenge: ${name.value.trim()}`)();
      one.checklist = (await ask(`stream/${one.video}`)).checklist;
      drawChecks();
    }, { className: "go", ariaLabel: `Make a challenge: ${e.what}` }));
  }
  const parts = [el("div", { className: "row" }, play(e.t, clock(e.t)), name, ...buttons),
    el("p", { className: "muted small" }, `${e.kind === "happened" ? "" : `Challenge, ${HOW[e.status]}. ${one.trips.length ? "" : "It belongs to a trip: put the stream into one first. "}`}"... ${e.said} ..."`),
    how, e.also.length ? el("div", { className: "row small" }, "Told again at", ...e.also.map((a) => play(a.t, clock(a.t), { title: a.what }))) : null];
  row.append(...parts.filter(Boolean));
  return row;
}
