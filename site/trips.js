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

// A trip that the program found (D-283) has a file of its own: there are hundreds, and no other page needs their lines.
// null when there is none, or the name is that of a trip which somebody marked.
async function loadFound(collections, videos, slug) {
  const [cid, c] = Object.entries(collections).find(([, x]) => x.found && x.slug === slug) || [];
  const t = cid && await loadData(`trip/${cid}.json`, null);
  return t ? { cid: Number(cid), slug, title: c.title, bbox: c.bbox, tiles: false, found: c.found, facts: tripFacts(t, videos), ...t } : null;
}

// The found trips that have a stream among `ids`, the newest first: [{cid, slug, title, facts}].
function foundWith(collections, videos, ids) {
  const mine = new Map();
  for (const id of ids) for (const cid of (videos[id] || {}).cols || []) if (collections[cid]?.found) mine.set(cid, { videos: {} });
  for (const [id, v] of Object.entries(videos)) for (const cid of v.cols || []) if (mine.has(cid)) mine.get(cid).videos[id] = {};
  return [...mine].map(([cid, t]) => ({ cid, slug: collections[cid].slug, title: collections[cid].title, found: collections[cid].found, facts: tripFacts(t, videos), ...t }))
    .sort((a, b) => b.facts.last.localeCompare(a.facts.last));
}

// The sign of a trip that the program found and nobody checked.
function foundSign() {
  const sign = elem("span", "robot", "\u{1F916}");
  sign.title = say("found by the program");
  sign.setAttribute("role", "img");
  sign.setAttribute("aria-label", sign.title);
  return sign;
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

// Whether nobody recorded where a day went: it is its places and how it went on from each (D-278), and has no kilometres.
const guessed = (trip, day) => Boolean(trip.guess && trip.guess.includes(Number(day)));

// The lines of a day that may be drawn: all that was recorded, else the pieces that somebody drew by hand.
const dayLines = (trip, day) => (guessed(trip, day) ? ((trip.drawn || {})[day] || []).map((i) => trip.days[day][i]) : trip.days[day] || []);

const WENT = { plane: word("by plane"), train: word("by train"), bus: word("by bus"), car: word("by car"), scooter: word("by scooter"), bike: word("by bike"), boat: word("by boat"), foot: word("on foot") };
// The same within one town: a boat trip there says nothing of how somebody came.
const WITHIN = { plane: word("with a flight"), train: word("with a train ride"), bus: word("with a bus ride"), car: word("with a car ride"), scooter: word("with a scooter ride"), bike: word("with a bike ride"), boat: word("with a boat trip"), foot: word("with a walk") };

function wentIcon(kind, words = WENT) {
  const sign = elem("span", "went-by");
  sign.title = say(words[kind]);
  sign.append(elem("span", "sr-only", say(words[kind])));
  return iconed(sign, kind);
}

// "Bonn (plane) Lisbon": the towns of a day in their order, with what was between them. null where the line says it.
function wentLine(trip, day) {
  const way = (trip.ways || {})[day];
  if (!way) return null;
  const line = elem("span", "went-line");
  way.forEach(([n, by, ...inside], i) => {
    if (i) line.append(" ", by ? wentIcon(by) : "\u2013", " ");
    line.append(elem("span", "", trip.places[n][0]));
    if (inside.length) line.append(" (", ...inside.map((kind) => wentIcon(kind, WITHIN)), ")");
  });
  return line;
}

const daysText = (days) => say(days.length === 1 ? "Day {n}" : "Days {n}", { n: dayRanges(days) });

// Who marked the places of a trip, and why there is no line between them; null for a trip with a recorded way.
function fanLine(trip) {
  if (!trip || !trip.fan && !trip.guess) return null;
  const by = !trip.fan ? "" : trip.fan === 1 ? say("Places marked by a fan.") : say("Places marked by {name}.", { name: trip.fan });
  return elem("p", "hint fan", [by, trip.guess ? say("Nobody recorded the way between the places.") : ""].filter(Boolean).join(" "));
}

// What a spot on the way is called: the nearest place within NAME_KM, else how far along it is.
const NAME_KM = 2, AREA_KM = 45;
function spotName(trip, spot, places) {
  let best = null, km = NAME_KM;
  for (const p of places || []) {
    if (/^day *[0-9]+$/i.test(p.name)) continue;       // where the next day starts names nothing
    const d = hav([p.lng, p.lat], spot.at);
    if (p.name && d < km) [best, km] = [p, d];
  }
  if (best || !guessed(trip, spot.day)) return best ? best.name : say("km {n}", { n: Math.round(spot.km) });
  const town = (trip.places || []).map(([name, x, y]) => [hav([x, y], spot.at), name]).sort((a, b) => a[0] - b[0])[0];
  return town && town[0] < AREA_KM ? town[1] : say("on the way");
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

// An SVG map of `bbox`: land, then one path per trip, and a dot for each place of a trip without a recorded way.
// Returns {svg, project, path} so a page can draw on top. A trip drawn smaller than 14 px gets a ring, or nobody
// would see it. `named`: the names of the places beside their dots, where one has room.
function miniMap({ width, height, bbox, land, trips, chosen, label, onTrip, named, pad = 24 }) {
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
    const d = path(Object.keys(trip.days).flatMap((day) => dayLines(trip, day)), false);
    g.appendChild(svgElem("path", { d }));
    const [x0, y1] = project([trip.bbox[0], trip.bbox[1]]);
    const [x1, y0] = project([trip.bbox[2], trip.bbox[3]]);
    if (Math.max(x1 - x0, y1 - y0) < 14) {
      g.appendChild(svgElem("circle", { cx: (x0 + x1) / 2, cy: (y0 + y1) / 2, r: 9 }));
    }
    if (onTrip) {                       // the line is 3 px wide, too thin to hit
      g.classList.add("pick");
      g.appendChild(svgElem("path", { d, class: "hit" }));
      g.appendChild(svgElem("title")).textContent = trip.title;
      g.addEventListener("click", () => onTrip(trip));
    }
    const spots = (trip.places || []).map(([name, lon, lat, days]) => ({ name, days, at: project([lon, lat]) })), taken = spots.map(({ at: [x, y] }) => [x - 7, y - 7, x + 7, y + 7]);
    for (const { name, days, at: [x, y] } of spots) {
      const dot = svgElem("circle", { cx: x.toFixed(1), cy: y.toFixed(1), r: named ? 7 : 5, class: "stop" });
      dot.dataset.days = days.join(" ");
      g.appendChild(dot);
      if (named && !nameBeside(g, `${name} ${dayRanges(days)}`, x, y, taken, width)) nameBeside(g, name, x, y, taken, width);      // the days of two months fill the map
    }
    svg.appendChild(g);
  }
  return { svg, project, path };
}

const LETTER_PX = 7.4, NAME_PX = 17;
// Right of a dot, left of it, below or above: where nothing lies yet. Without room a name stays away.
function nameBeside(g, text, x, y, taken, width) {
  const long = text.length * LETTER_PX, hit = ([a, b, c, d]) => a < 2 || c > width - 2 || taken.some(([p, q, r, s]) => a < r && c > p && b < s && d > q);
  for (const [anchor, dx, dy, box] of [["start", 11, 5, [x + 9, y - NAME_PX / 2, x + 11 + long, y + NAME_PX / 2]], ["end", -11, 5, [x - 11 - long, y - NAME_PX / 2, x - 9, y + NAME_PX / 2]],
    ["middle", 0, 23, [x - long / 2, y + 9, x + long / 2, y + 27]], ["middle", 0, -13, [x - long / 2, y - 27, x + long / 2, y - 9]]]) {
    if (hit(box)) continue;
    taken.push(box);
    const name = svgElem("text", { x: (x + dx).toFixed(1), y: (y + dy).toFixed(1), "text-anchor": anchor, class: "stop-name" });
    name.textContent = text;
    g.appendChild(name);
    return true;
  }
  return false;
}

// The box around several trips' boxes.
function unionBox(boxes) {
  return [Math.min(...boxes.map((b) => b[0])), Math.min(...boxes.map((b) => b[1])),
    Math.max(...boxes.map((b) => b[2])), Math.max(...boxes.map((b) => b[3]))];
}
