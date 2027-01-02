// A day that nobody recorded, on the page "Map" (D-278): its stops, how it went on from each, and a line between two of
// them for whoever wants to draw one. The stops are the places of a fan's map or the towns that somebody confirmed.
"use strict";

const WAYS = { foot: "on foot", bike: "by bike", scooter: "on a scooter", car: "by car", bus: "by bus", train: "by train", boat: "by boat", plane: "by plane" };
const ASK_FROM = 15;           // km: from here on the page asks when nobody knows how it went on
const ONE_STEP = 1;            // km: below that two places are beside each other, and nothing is asked

let openDay = null;            // the day whose stops are shown
let chosenWay = null;          // which of its ways is lit on the map
const asking = new Set();      // "day/way" whose kinds are open although one is known

const dayNow = () => trip.days.find((d) => d.day === openDay && d.stops);
const kmText = (km) => `${km < 10 ? km.toFixed(1) : Math.round(km).toLocaleString("en-US")} km`;

function wayIcon(kind) {
  return iconed(el("span", { className: "way-icon" }), kind).firstChild;
}

// --- the list ------------------------------------------------------------------------------------

// "Bonn [plane] Lisbon": the towns of a day with what was between them.
function wentLine(d) {
  const out = [];
  for (const [name, by, ...inside] of d.went) {
    if (out.length) out.push(by ? wayIcon(by) : el("span", { className: "muted", ariaHidden: "true" }, "\u2013"), by ? el("span", { className: "only-read" }, ` ${WAYS[by]} to `) : el("span", { className: "only-read" }, " then "));
    out.push(el("span", {}, name), ...inside.map(wayIcon));
  }
  return el("span", { className: "went" }, ...out);
}

function stopsOfDay(d) {
  const open = d.day === openDay, unknown = d.legs.filter((w) => !w.by && w.km >= ASK_FROM).length;
  const head = el("div", { className: "row" }, el("b", {}, `Day ${d.day}`), el("span", { className: "text small" }, wentLine(d), el("span", { className: "muted" }, ` ${shortDay(d.date)}`)),
    unknown && !open ? el("span", { className: "small afar", title: "how it went on is not known" }, `${unknown} ?`) : null,
    button(open ? "Close" : "Open", () => showDay(open ? null : d.day), { ariaLabel: `${open ? "Close" : "Open"} day ${d.day}`, ariaExpanded: String(open) }));
  return el("li", { className: open ? "stops-open" : "" }, head, ...(open ? [stopList(d)] : []));
}

function showDay(day) {
  if (busyDrawing()) return tell("Something on the map is not saved yet. Save it or leave it first.", true);
  [openDay, chosenWay, draft] = [day, null, null];
  drawSide();
  fill();
  const d = dayNow();
  if (!d || !map) return;
  lookAt(d.stops.map((s) => s.at));
}

function lookAt(points) {
  const xs = points.map((p) => p[0]), ys = points.map((p) => p[1]);
  map.fitBounds([[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]], { padding: 90, animate: false, maxZoom: 12 });
}

function stopList(d) {
  const rows = [];
  d.stops.forEach((s, i) => {
    if (i) rows.push(wayRow(d, i - 1));
    rows.push(stopRow(d, s, i));
  });
  const lost = d.lost.map((w) => el("li", { className: "way" }, el("p", { className: "small afar" }, `${w.line ? "A line" : `"${WAYS[w.by] || "unknown"}"`} from before fits between no two stops any more.`),
    doing("Take it away", () => send("way", { day: d.day, from: w.from, to: w.to, forget: true }, "Taken away."))));
  return el("div", {}, el("ol", { className: "stops", ariaLabel: `Stops of day ${d.day}` }, ...rows, ...lost),
    el("div", { className: "row" }, button("Add a stop", () => startStop(d)), d.own ? doing("The stops as they were", () => send("stops", { day: d.day, stops: null }, "As the program has them."), { ariaLabel: `The stops of day ${d.day} as they were` }) : null));
}

function stopRow(d, s, i) {
  const own = d.stops.filter((x) => !x.before), at = own.indexOf(s), video = d.videos.find((v) => v.video === s.v);
  const moved = (act) => () => {
    const next = own.map(({ name, at: where, v, t, from }) => ({ name, at: where, v, t, from }));
    act(next);
    return send("stops", { day: d.day, stops: next }, "Saved.");
  };
  const swap = (a, b) => moved((n) => { [n[a], n[b]] = [n[b], n[a]]; });
  return el("li", { className: "stop" }, button(String(i + 1), () => map?.easeTo({ center: s.at, zoom: Math.max(map.getZoom(), s.from === "town" ? 9 : 13) }), { className: "stop-number", ariaLabel: `${i + 1}: show ${s.name} on the map` }),
    el("span", { className: "text" }, s.name, el("span", { className: "muted small" }, s.before ? " where the day before ended" : s.t == null ? "" : ` ${clock(s.t)}${d.videos.length > 1 && video ? `, part ${d.videos.indexOf(video) + 1}` : ""}`),
      s.bed ? el("span", { className: "muted small" }, " ", icon(MOON, true), " on no page") : null),
    s.before || own.length < 2 ? null : el("span", { className: "order" }, doing("\u2191", swap(at - 1, at), { ariaLabel: `${s.name} earlier`, disabled: at === 0 }), doing("\u2193", swap(at, at + 1), { ariaLabel: `${s.name} later`, disabled: at === own.length - 1 }),
      doing("\u00d7", moved((n) => n.splice(at, 1)), { ariaLabel: `Take ${s.name} out` })));
}

// How it went on from one stop to the next. What is not known is asked when it is far; what is known has a "Change".
function wayRow(d, n) {
  const w = d.legs[n], [a, b] = [d.stops[n], d.stops[n + 1]], key = `${d.day}/${n}`, ends = { day: d.day, from: a.at, to: b.at };
  if (w.km < ONE_STEP && !w.by && !w.line) return el("li", { className: "way near", ariaHidden: "true" });
  const ask_ = asking.has(key) || !w.by && w.km >= ASK_FROM && !(w.said && !w.line);
  const why = { names: () => "both names say so", chapter: () => `a chapter: "${w.why.text}"`, far: () => "too far for anything else", hand: () => "you said so" };
  const say = (by) => async () => { asking.delete(key); await send("way", { ...ends, by }, "Saved."); };
  const kinds = el("div", { className: "kinds", role: "group", ariaLabel: `How from ${a.name} to ${b.name}?` }, ...Object.entries(WAYS).map(([kind, text]) =>
    doing([wayIcon(kind)], say(kind === w.by ? "" : kind), { ariaLabel: text, title: text, ariaPressed: String(kind === w.by) })));
  const more = () => { if (!asking.delete(key)) asking.add(key); drawSide(); };
  return el("li", { className: chosenWay === n ? "way on" : "way" },
    el("div", { className: "row small" }, w.by ? wayIcon(w.by) : null, el("span", { className: "text" }, w.by ? `${WAYS[w.by]}, ` : ask_ ? "How did it go on? " : "", kmText(w.km), w.line ? ", drawn" : "",
      w.why && !ask_ ? el("span", { className: "muted" }, ` ${why[w.why.by]()}`) : null),
    w.by || !ask_ ? button(ask_ ? "Close" : "Change", more, { ariaLabel: `${ask_ ? "Close" : "Change"}: how from ${a.name} to ${b.name}` }) : null,
    w.by === "plane" && !w.line ? null : button(w.line ? "Change the line" : "Draw it", () => startWay(d, n), { ariaLabel: `${w.line ? "Change the line" : "Draw the way"} from ${a.name} to ${b.name}` })),
    ask_ ? kinds : null);
}

// --- on the map ----------------------------------------------------------------------------------

function stopShapes(f) {
  const d = dayNow();
  if (d) return d.stops.map((s, i) => f("Point", s.at, { name: s.name, n: String(i + 1), on: true }));
  const seen = new Map();                                 // no day is open: each town once. The places of a fan's map are dots already
  for (const x of trip.days) for (const s of x.stops || []) if (s.from === "town") seen.set(s.name + s.at, f("Point", s.at, { name: s.name, n: "", on: false }));
  return [...seen.values()];
}

function wayShapes(f) {
  const d = dayNow(), drawn = (w) => f("LineString", w.line, { drawn: true, on: false });
  if (!d) return trip.days.flatMap((x) => (x.legs || []).filter((w) => w.line).map(drawn));
  return d.legs.map((w, i) => ({ w, i })).filter(({ w, i }) => !(draft?.kind === "way" && draft.n === i) && (w.line || w.by !== "plane" || i === chosenWay))
    .map(({ w, i }) => f("LineString", w.line || [d.stops[i].at, d.stops[i + 1].at], { i, drawn: Boolean(w.line), on: i === chosenWay }));
}

function wayAt(at) {
  if (!dayNow() || !map.getLayer("ways")) return null;
  const hit = map.queryRenderedFeatures([[at.x - NEAR_PX, at.y - NEAR_PX], [at.x + NEAR_PX, at.y + NEAR_PX]], { layers: ["ways", "ways-drawn"] })[0];
  return hit ? hit.properties.i : null;
}

// A press on a piece of way, on the map: it is lit, and its row comes into sight.
function chooseWay(n) {
  chosenWay = n;
  asking.add(`${openDay}/${n}`);
  drawSide();
  fill();
  document.querySelector(".stops .way.on")?.scrollIntoView({ block: "center" });
}

// --- drawing one, and a new stop -----------------------------------------------------------------

function startWay(d, n) {
  const w = d.legs[n], points = (w.line || [d.stops[n].at, d.stops[n + 1].at]).map((p) => [...p]);
  if (!start({ kind: "way", day: d.day, n, points, on: null, has: Boolean(w.line), by: w.by, ends: { day: d.day, from: d.stops[n].at, to: d.stops[n + 1].at }, name: `${d.stops[n].name} to ${d.stops[n + 1].name}` })) return;
  chosenWay = n;
  if (map) lookAt(points);
  byId("now").scrollIntoView({ block: "nearest" });
}

function wayPanel(where, add, leaveIt) {
  return panel(draft.name, [], el("p", { className: "muted small", id: "measure", role: "status" }, measure()),
    el("div", { className: "row" }, doing("Save the line", saveWay, { className: "go", id: "keep" }), button("Take a bend back", takeBack), leaveIt),
    el("div", { className: "row" }, where, button("Add the point", add)),
    draft.has ? doing("Take the line away", () => send("way", { ...draft.ends, line: null }, "The line is gone. The stops stay.")) : null);
}

async function saveWay() {
  const { ends, points, n } = draft;
  await send("way", { ...ends, line: points }, "Saved.");
  const w = trip.days.find((d) => d.day === ends.day)?.legs?.[n];
  if (w?.line && !byId("said").classList.contains("bad")) byId("said").firstChild.data = `Saved, ${kmText(w.km)}.`;
}

function startStop(d) {
  if (start({ kind: "stop", day: d.day, name: "", at: null, v: d.videos[0].video, t: "" })) byId("name").focus();
}

// "1:23:45" or "12:30" in seconds, null for an empty field, false for anything else.
function typedSecond(text) {
  if (!text.trim()) return null;
  const m = /^\s*(?:(\d+):)?(\d{1,2}):(\d{2})\s*$/.exec(text);
  return m ? Number(m[1] || 0) * 3600 + Number(m[2]) * 60 + Number(m[3]) : false;
}

function stopPanel(where, leaveIt) {
  const d = trip.days.find((x) => x.day === draft.day);
  const field = (text, input) => el("label", { className: "field" }, el("span", { className: "muted small" }, text), input);
  const name = el("input", { type: "text", id: "name", value: draft.name, maxLength: 200, autocomplete: "off", oninput: () => { draft.name = name.value; draft.dirty = true; } });
  const when = el("input", { type: "text", id: "when", value: draft.t, placeholder: "1:23:45", autocomplete: "off", oninput: () => { draft.t = when.value; } });
  const which = el("select", { id: "which-part", onchange: () => { draft.v = which.value; } }, ...d.videos.map((v, i) => el("option", { value: v.video, selected: v.video === draft.v }, `${i + 1}: ${v.title || v.video}`)));
  const save = () => {
    const t = typedSecond(draft.t);
    if (t === false) throw new Refused({ error: "The time in the stream is like 1:23:45, or leave it empty." });
    const own = d.stops.filter((x) => !x.before).map(({ name: n, at, v, t: s, from }) => ({ name: n, at, v, t: s, from }));
    const order = (s) => d.videos.findIndex((v) => v.video === s.v), next = { name: draft.name, at: draft.at, v: draft.v, t, from: "hand" };
    const before = t == null ? own.length : own.findIndex((s) => order(s) > order(next) || order(s) === order(next) && s.t != null && s.t > t);
    own.splice(before < 0 ? own.length : before, 0, next);
    return send("stops", { day: d.day, stops: own }, "The stop is there.");
  };
  return panel(`A stop more on day ${draft.day}`, [], field("Place", name), where, d.videos.length > 1 ? field("In which stream", which) : null, field("When in the stream, if you know it", when),
    el("div", { className: "row" }, doing("Add it", save, { className: "go", id: "keep", disabled: !draft.at }), leaveIt));
}
