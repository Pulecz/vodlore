// Trips, shared by the three pages: data/trips.json, a trip button, and the small SVG map.
// No map library here; the pure helpers it uses are in wordlib.js, where they are tested.
"use strict";

const SVG_NS = "http://www.w3.org/2000/svg";

// [{cid, slug, title, bbox, facts, videos, days?, land?, km?}, ...], newest trip first, and
// the land of all trips together. An archive without a trip loads nothing.
async function loadTrips(collections, videos) {
  const none = { trips: [], land: [] };
  if (!Object.values(collections).some((c) => c.kind === "trip")) return none;
  const data = await loadData("trips.json", null);
  if (!data) return none;
  const trips = Object.entries(data.trips).map(([cid, t]) => ({
    cid: Number(cid), slug: collections[cid].slug, title: collections[cid].title,
    bbox: collections[cid].bbox, tiles: collections[cid].has_tiles === 1 && collections[cid].tiles,
    facts: tripFacts(t, videos), ...t,
  })).sort((a, b) => b.facts.last.localeCompare(a.facts.last));
  return { trips, land: data.land || [] };
}

function tripButton(trip, on, onClick) {
  const b = elem("button", "trip");
  b.type = "button";
  b.dataset.trip = trip.slug;
  b.setAttribute("aria-pressed", String(on));
  b.append(elem("span", "trip-name", trip.title), elem("span", "trip-meta", trip.facts.meta));
  b.addEventListener("click", onClick);
  return b;
}

// Whether a day's line only joins the places that somebody marked: it is dashed, and no way that
// anybody went, so it has no kilometres.
const guessed = (trip, day) => Boolean(trip.guess && trip.guess.includes(Number(day)));

// Who marked the places of a trip, and what its dashed line is; null for a trip of the operator.
function fanLine(trip) {
  if (!trip || !trip.fan) return null;
  const by = trip.fan === 1 ? say("Places marked by a fan.") : say("Places marked by {name}.", { name: trip.fan });
  return elem("p", "hint fan", trip.guess ? `${by} ${say("The dashed line joins them; nobody recorded the way between.")}` : by);
}

// What a spot on the way is called: the nearest place within NAME_KM, else how far along it is.
const NAME_KM = 2;
function spotName(trip, spot, places) {
  let best = null, km = NAME_KM;
  for (const p of places || []) {
    if (/^day *[0-9]+$/i.test(p.name)) continue;       // where the next day starts names nothing
    const d = hav([p.lng, p.lat], spot.at);
    if (p.name && d < km) [best, km] = [p, d];
  }
  return best ? best.name : guessed(trip, spot.day) ? say("on the way") : say("km {n}", { n: Math.round(spot.km) });
}

// Moments as a list, `step` at once: the second, "play here", and the words around it.
function listMoments(list, rest, rows, step, videos, title, said) {
  (function grow() {
    const from = list.children.length;
    for (const row of rows.slice(from, from + step)) {
      const li = elem("li"), v = videos[row.vid];
      li.append(videoLink(v, row.t, "at", fmtTs(row.t)), playButton(v, row.t, title), said(row));
      list.appendChild(li);
    }
    showMore(rest, rows.length - list.children.length, step, grow);
  })();
}

function svgElem(tag, attrs = {}) {
  const e = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  return e;
}

// An SVG map of `bbox`: land, then one path per trip. Returns {svg, project, path} so a page
// can draw on top. A trip drawn smaller than 14 px gets a ring, or nobody would see it.
function miniMap({ width, height, bbox, land, trips, chosen, label, onTrip, pad = 24 }) {
  const project = fitBox(bbox, width, height, pad);
  const svg = svgElem("svg", { viewBox: `0 0 ${width} ${height}`, role: "img",
    "aria-label": label, class: "minimap" });
  const path = (lines, close) => lines.map((line) =>
    `M${line.map((p) => project(p).map((n) => n.toFixed(1)).join(" ")).join("L")}` +
    (close ? "Z" : "")).join("");
  svg.appendChild(svgElem("path", { d: path(land, true), class: "land" }));
  for (const trip of trips) {
    const g = svgElem("g", { class: chosen && chosen !== trip ? "way faint" : "way" });
    g.dataset.trip = trip.slug;
    const drawn = (dashed) => path(Object.entries(trip.days).filter(([d]) => guessed(trip, d) === dashed).flatMap(([, l]) => l), false);
    g.appendChild(svgElem("path", { d: drawn(false) }));
    if (trip.guess) g.appendChild(svgElem("path", { d: drawn(true), class: "guess" }));
    const [x0, y1] = project([trip.bbox[0], trip.bbox[1]]);
    const [x1, y0] = project([trip.bbox[2], trip.bbox[3]]);
    if (Math.max(x1 - x0, y1 - y0) < 14) {
      g.appendChild(svgElem("circle", { cx: (x0 + x1) / 2, cy: (y0 + y1) / 2, r: 9 }));
    }
    if (onTrip) {                       // the line is 3 px wide, too thin to hit
      g.classList.add("pick");
      g.appendChild(svgElem("path", { d: path(Object.values(trip.days).flat(), false), class: "hit" }));
      g.appendChild(svgElem("title")).textContent = trip.title;
      g.addEventListener("click", () => onTrip(trip));
    }
    svg.appendChild(g);
  }
  return { svg, project, path };
}

// The box around several trips' boxes.
function unionBox(boxes) {
  return [Math.min(...boxes.map((b) => b[0])), Math.min(...boxes.map((b) => b[1])),
    Math.max(...boxes.map((b) => b[2])), Math.max(...boxes.map((b) => b[3]))];
}
