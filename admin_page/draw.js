// The map, drawn by hand (D-129): a day's line, places, private places. It shows a trip as it
// was, with the zones that no visitor sees; what is saved goes into files of its own. A day that nobody
// recorded is its stops and how it went on from each (D-278): that part is in stops.js.
"use strict";

const NEAR_PX = 8;             // a press this near to a point or a line means it
const MANY = 1500;             // points of a file's line that a person may be asked to move
const HINTS = {
  way: "Press on the line to bend it there, or beside it for the next bend. Drag a bend to move it. Both ends stay at their stops. Backspace takes the last bend back, Enter saves it.",
  stop: "Press where the stop is, or type its position.",
  day: "Press along the way. Drag a point to move it, press on the line to add one between. Backspace takes the last point back, Enter saves the line.",
  place: "Press where the place is, or drag its dot.",
  private: "Press the middle of what nobody should see.",
};

const LAYERS = ["lines", "zones", "ways", "places", "stops", "draft"];

let trip = null;               // what the program said about it
let map = null;                // the map library's, null where the browser can not draw one
let draft = null;              // what is being changed: {kind: "day"|"way"|"place"|"stop"|"private", ...}
let ready = null;              // the promise of the map library

const busyDrawing = () => Boolean(draft?.dirty);
const isLine = () => draft?.kind === "day" || draft?.kind === "way";
const isEnd = (i) => draft.kind === "way" && (i === 0 || i === draft.points.length - 1);       // it stands at its stop

async function openMap(slug) {
  if (!byId("trip")) await build();
  if (!byId("trip")) return;                    // there is no trip yet, and the page says so
  if (!trip || (slug && slug !== trip.slug)) {
    if (busyDrawing()) return tell("Something on the map is not saved. Save it or leave it, then open another trip.", true);
    const want = slug || byId("trip").value;
    if (!want) return;
    await readTrip(want);
    byId("trip").value = want;
    look();
  }
  map?.resize();
}

// A trip got a map, or is new.
async function another(slug) {
  trip = draft = null;
  if (byId("trip")) {
    const { list } = await ask("trips");
    if (!list.length) return window.location.reload();
    byId("trip").replaceChildren(...list.map((t) => el("option", { value: t.slug }, t.title)));
  }
  window.location.hash = slug ? `#map/${slug}` : "#map";
  await openMap(slug);
}

async function build() {
  const { list } = await ask("trips");
  if (!list.length) {
    byId("page-map").replaceChildren(panel("There is no trip yet", [], el("p", { className: "muted" }, "A trip is a collection of streams with days. The manual says how to make one, under \"Trips\"."), fanBox(another)));
    return;
  }
  const choose = el("select", { id: "trip", onchange: () => { window.location.hash = `#map/${choose.value}`; } },
    ...list.map((t) => el("option", { value: t.slug }, t.title)));
  const tool = (kind, text, act) => button(text, act, { "data-tool": kind, ariaPressed: "false" });
  byId("page-map").replaceChildren(
    el("section", { id: "board", ariaLabel: "Draw on the map" }, el("div", { id: "sheet" }),
      el("div", { id: "tools", className: "over", role: "group", ariaLabel: "tools" },
        tool("day", "Draw a day", firstDay), tool("place", "Add a place", () => startPlace(null)), tool("private", "Private place", () => startPrivate(null))),
      el("p", { id: "zone-legend", className: "over small" }), el("p", { id: "hint", className: "over small", role: "status", hidden: true })),
    el("section", { id: "side", ariaLabel: "The trip" }, el("label", { className: "field" }, el("span", { className: "muted small" }, "Trip"), choose),
      fanBox(another), el("div", { id: "now" }), el("ol", { id: "day-list", ariaLabel: "Days" }), el("div", { id: "places" })));
  document.addEventListener("keydown", key);
  await (ready ||= library());
}

async function library() {
  const css = getComputedStyle(document.documentElement);
  for (const name of ["maplibre-gl", "pmtiles", "basemaps"]) {
    await new Promise((done, failed) => {
      document.head.append(el("script", { src: `vendor/${name}.js`, onload: done, onerror: () => failed(new Refused({ error: `The map's program ${name}.js is missing.` })) }));
    });
  }
  maplibregl.addProtocol("pmtiles", new pmtiles.Protocol().tile);
  try {
    map = new maplibregl.Map({ container: "sheet", style: { version: 8, sources: {}, layers: [] }, center: [10, 48], zoom: 3,
      renderWorldCopies: false, attributionControl: false, dragRotate: false, doubleClickZoom: false, keyboard: false });
  } catch {                                       // no WebGL
    byId("sheet").replaceChildren(el("p", { className: "muted" }, "This browser can not draw the map (it needs WebGL). Days and places can still be changed beside it, by their positions."));
    return;
  }
  byId("sheet").map = map;                        // the page's own tests look at it here
  byId("board").append(el("div", { id: "zoom", role: "group", ariaLabel: "zoom" }, button("+", () => map.zoomIn(), { ariaLabel: "Zoom in" }), button("-", () => map.zoomOut(), { ariaLabel: "Zoom out" })));
  map.addControl(new maplibregl.AttributionControl({ compact: false, customAttribution: "Map: OpenStreetMap contributors, Natural Earth" }), "bottom-right");
  map.on("click", press);
  for (const [down, move, up] of [["mousedown", "mousemove", "mouseup"], ["touchstart", "touchmove", "touchend"]]) {
    map.on(down, (e) => { if (!e.points || e.points.length === 1) grab(e, move, up); });
  }
  map.on("mousemove", (e) => { map.getCanvas().style.cursor = draft ? (nearestPoint(e.point) != null ? "grab" : "crosshair") : placeAt(e.point) != null ? "pointer" : ""; });
  light.addEventListener("change", () => { if (trip) paper(css); });
}

async function readTrip(slug = trip?.slug) {
  if (!slug) return;
  taken(await ask(`trip/${slug}`));
}

// A trip as the program sent it: map, days and places follow it.
function taken(said) {
  const other = trip?.slug !== said.slug;
  trip = said;
  if (other) [draft, openDay, chosenWay] = [null, null, null];
  drawSide();
  if (!map) return;
  if (other || !map.getSource("lines")) paper(getComputedStyle(document.documentElement));
  else fill();
}

function look() {
  if (!map) return;
  const [w, s, e, n] = trip.bbox;
  map.fitBounds([[w, s], [e, n]], { padding: { top: 90, bottom: 70, left: 50, right: 50 }, animate: false, maxZoom: 13 });
}

// --- the map's layers ------------------------------------------------------------------------

function paper(style) {
  const css = (name) => style.getPropertyValue(name).trim();
  const flavor = { ...basemaps.namedFlavor(light.matches ? "light" : "dark"), background: css("--sea"), water: css("--sea"), earth: css("--panel") };
  const sources = {}, layers = [];
  const here = new URL(".", window.location.href).href;
  if (!trip.tiles.length) {
    sources.land = { type: "geojson", data: { type: "Feature", properties: {}, geometry: { type: "MultiPolygon", coordinates: trip.land.map((r) => [r]) } } };
    layers.push({ id: "sea", type: "background", paint: { "background-color": css("--sea") } },
      { id: "land", type: "fill", source: "land", paint: { "fill-color": css("--panel"), "fill-outline-color": css("--line") } });
  }
  trip.tiles.forEach((name, i) => {
    sources[`tiles-${name}`] = { type: "vector", url: `pmtiles://${here}tiles/${name}.pmtiles` };
    layers.push(...basemaps.layers(`tiles-${name}`, flavor, { lang: "en" }).filter((l) => !i || l.type !== "background")
      .map((l) => ({ ...l, id: `${l.id}__${name}`, ...(i ? { minzoom: Math.max(l.minzoom || 0, 7) } : {}) })));
  });
  for (const id of LAYERS) sources[id] = { type: "geojson", data: shapes(id) };
  const round = { "line-cap": "round", "line-join": "round" };
  const text = { "text-color": css("--fg"), "text-halo-color": css("--sea"), "text-halo-width": 1.5 };
  const wide = ["interpolate", ["linear"], ["zoom"], 5, 2, 10, 4];
  layers.push(
    { id: "lines", type: "line", source: "lines", layout: round, paint: { "line-color": css("--trip"), "line-width": wide, "line-opacity": ["case", ["get", "still"], 0.35, 0.85] } },
    { id: "zones", type: "fill", source: "zones", paint: { "fill-pattern": "hatch" } },
    { id: "zone-edges", type: "line", source: "zones", paint: { "line-color": css("--muted"), "line-width": 1.5, "line-dasharray": [3, 2] } },
    { id: "ways", type: "line", source: "ways", filter: ["!", ["get", "drawn"]], layout: { "line-join": "round" }, paint: { "line-color": ["case", ["get", "on"], css("--accent"), css("--muted")], "line-width": ["case", ["get", "on"], 4, 1.5], "line-dasharray": [2, 2] } },
    { id: "ways-drawn", type: "line", source: "ways", filter: ["get", "drawn"], layout: round, paint: { "line-color": ["case", ["get", "on"], css("--accent"), css("--trip")], "line-width": wide } },
    { id: "places", type: "circle", source: "places", paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, 2.5, 10, 6],
      "circle-color": css("--sea"), "circle-stroke-color": ["case", ["get", "changed"], css("--good"), css("--muted")], "circle-stroke-width": 2 } },
    { id: "place-names", type: "symbol", source: "places", minzoom: 8, layout: { "text-field": ["get", "name"], "text-font": ["Noto Sans Medium"], "text-size": 12,
      "text-variable-anchor": ["left", "right", "top", "bottom"], "text-radial-offset": 0.8 }, paint: text },
    { id: "stops", type: "circle", source: "stops", paint: { "circle-radius": ["case", ["get", "on"], 11, 7], "circle-color": ["case", ["get", "on"], css("--accent"), css("--trip")], "circle-stroke-color": css("--sea"), "circle-stroke-width": 2 } },
    { id: "stop-numbers", type: "symbol", source: "stops", filter: ["get", "on"], layout: { "text-field": ["get", "n"], "text-font": ["Noto Sans Medium"], "text-size": 12, "text-allow-overlap": true }, paint: { "text-color": css("--bg") } },
    { id: "stop-names", type: "symbol", source: "stops", layout: { "text-field": ["get", "name"], "text-font": ["Noto Sans Medium"], "text-size": 13,
      "text-variable-anchor": ["left", "right", "top", "bottom"], "text-radial-offset": 1, "text-justify": "auto" }, paint: text },
    { id: "draft-line", type: "line", source: "draft", filter: ["==", ["geometry-type"], "LineString"], layout: round, paint: { "line-color": css("--accent"), "line-width": 4 } },
    { id: "draft-points", type: "circle", source: "draft", filter: ["==", ["geometry-type"], "Point"], paint: { "circle-radius": ["case", ["get", "on"], 7, 5.5],
      "circle-color": ["case", ["get", "on"], css("--fg"), css("--bg")], "circle-stroke-color": css("--accent"), "circle-stroke-width": 3 } });
  map.setStyle({ version: 8, sources, layers, glyphs: `${here}vendor/fonts/{fontstack}/{range}.pbf`, sprite: `${here}vendor/sprites/${light.matches ? "light" : "dark"}` }, { diff: false });
  map.once("style.load", () => map.addImage("hatch", hatch(css("--muted"))));
}

// A tile of slanted lines, drawn once: the pattern of what nobody sees.
function hatch(colour) {
  const c = el("canvas", { width: 12, height: 12 }), g = c.getContext("2d");
  g.strokeStyle = colour;
  g.globalAlpha = 0.6;
  for (const x of [-12, 0, 12]) {
    g.moveTo(x, 12);
    g.lineTo(x + 12, 0);
  }
  g.stroke();
  return g.getImageData(0, 0, 12, 12);
}

function shapes(id) {
  const f = (type, coordinates, properties = {}) => ({ type: "Feature", properties, geometry: { type, coordinates } });
  let features = [];
  if (id === "lines") {
    features = Object.entries(trip.lines).filter(([d]) => !(draft?.kind === "day" && draft.day === Number(d)))
      .map(([d, lines]) => f("MultiLineString", lines, { still: Boolean(draft?.kind === "day"), day: Number(d) }));
  } else if (id === "zones") {
    features = trip.zones.map((z) => f("Polygon", [circle(z.lng, z.lat, z.km)], { kind: z.kind }));
    for (const p of trip.private) features.push(f("Polygon", [circle(p.lng, p.lat, p.km)], { kind: "asked" }));
  } else if (id === "ways") {
    features = wayShapes(f);
  } else if (id === "stops") {
    features = stopShapes(f);
  } else if (id === "places") {
    features = trip.places.map((p, i) => f("Point", [p.lng, p.lat], { i, name: p.name, changed: p.changed })).filter((p) => p.properties.i !== draft?.i);
  } else if (isLine()) {
    features = draft.points.map((p, i) => f("Point", p, { on: i === draft.on })).filter((_, i) => !isEnd(i));
    if (draft.points.length > 1) features.unshift(f("LineString", draft.points));
  } else if (draft?.at) {
    features = [f("Point", draft.at, { on: true })];
    if (draft.kind === "private") features.unshift(f("LineString", circle(...draft.at, draft.km)));
  }
  return { type: "FeatureCollection", features };
}

function fill() {
  for (const id of LAYERS) map?.getSource(id)?.setData(shapes(id));
}

function circle(lng, lat, km) {
  const dy = km / 111.2, dx = dy / Math.cos(lat * Math.PI / 180);
  return Array.from({ length: 65 }, (_, i) => [lng + dx * Math.cos(i * Math.PI / 32), lat + dy * Math.sin(i * Math.PI / 32)]);
}

function kmOf(points) {
  const rad = Math.PI / 180;
  let km = 0;
  for (let i = 1; i < points.length; i++) {
    const [[x, y], [u, v]] = [points[i - 1], points[i]];
    const h = Math.sin((v - y) * rad / 2) ** 2 + Math.cos(y * rad) * Math.cos(v * rad) * Math.sin((u - x) * rad / 2) ** 2;
    km += 2 * 6371 * Math.asin(Math.sqrt(h));
  }
  return km;
}

// --- pressing and dragging -------------------------------------------------------------------

const away = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);

function nearestPoint(at) {
  if (!isLine()) return draft?.at && away(map.project(draft.at), at) <= NEAR_PX ? 0 : null;
  let best = null, near = NEAR_PX;
  draft.points.forEach((p, i) => {
    const d = away(map.project(p), at);
    if (d <= near && !isEnd(i)) [best, near] = [i, d];
  });
  return best;
}

// Behind which point a press on the line puts a new one, or null.
function onLine(at) {
  let best = null, near = NEAR_PX;
  for (let i = 1; i < draft.points.length; i++) {
    const a = map.project(draft.points[i - 1]), b = map.project(draft.points[i]);
    const long = away(a, b) ** 2, u = long ? Math.max(0, Math.min(1, ((at.x - a.x) * (b.x - a.x) + (at.y - a.y) * (b.y - a.y)) / long)) : 0;
    const d = away({ x: a.x + u * (b.x - a.x), y: a.y + u * (b.y - a.y) }, at);
    if (d <= near) [best, near] = [i, d];
  }
  return best;
}

function placeAt(at) {
  if (!map.getLayer("places")) return null;
  const hit = map.queryRenderedFeatures([[at.x - NEAR_PX, at.y - NEAR_PX], [at.x + NEAR_PX, at.y + NEAR_PX]], { layers: ["places"] })[0];
  return hit ? hit.properties.i : null;
}

function press(e) {
  const at = [e.lngLat.lng, e.lngLat.lat];
  if (!draft) {
    const way = wayAt(e.point), i = placeAt(e.point);
    if (way != null) chooseWay(way);
    else if (i != null) startPlace(i);
    return;
  }
  if (!isLine()) return change(() => { draft.at = at; });
  const i = nearestPoint(e.point);
  if (i != null) {
    draft.on = i;
    return drawn();
  }
  const to = onLine(e.point) ?? draft.points.length - (draft.kind === "way" ? 1 : 0);      // beside the line: after the last bend
  change(() => {
    draft.points.splice(to, 0, at);
    draft.on = to;
  });
}

function grab(e, move, up) {
  const i = draft ? nearestPoint(e.point) : null;
  if (i == null) return;
  e.preventDefault();                              // the map stays where it is
  const drag = (m) => change(() => {
    const at = [m.lngLat.lng, m.lngLat.lat];
    if (isLine()) [draft.points[i], draft.on] = [at, i];
    else draft.at = at;
  });
  map.on(move, drag);
  map.once(up, () => map.off(move, drag));
}

function key(e) {
  if (document.body.dataset.page !== "map" || !draft || e.isComposing || e.target.closest?.("input, select, button, a, textarea")) return;
  if (e.key === "Escape") stop();
  else if (e.key === "Enter") byId("keep")?.click();
  else if (isLine() && e.key === "Backspace") takeBack();
  else if (isLine() && e.key === "Delete" && draft.on != null) change(() => { draft.points.splice(draft.on, 1); draft.on = null; });
  else return;
  e.preventDefault();
}

function takeBack() {
  const last = draft.points.length - (draft.kind === "way" ? 2 : 1);
  if (last >= (draft.kind === "way" ? 1 : 0)) change(() => { draft.points.splice(last, 1); draft.on = null; });
}

function change(act) {
  act();
  draft.dirty = true;
  drawn();
}

function drawn() {
  fill();
  byId("measure")?.replaceChildren(measure());
  const spot = byId("spot");
  if (spot && draft.at && document.activeElement !== spot) spot.value = positionOf(draft.at);
  if (byId("keep")) byId("keep").disabled = isLine() ? draft.points.length < 2 : !draft.at;
}

const positionOf = ([x, y]) => `${y.toFixed(6)}, ${x.toFixed(6)}`;

// "50.36, 7.59" as every map program copies it: [longitude, latitude], or null
function position(text) {
  const m = /^\s*(-?\d+(?:\.\d+)?)[\s,;]+(-?\d+(?:\.\d+)?)\s*$/.exec(text);
  const at = m && [Number(m[2]), Number(m[1])];
  return at && Math.abs(at[0]) <= 180 && Math.abs(at[1]) <= 90 ? at : null;
}

// --- beside the map --------------------------------------------------------------------------

function drawSide() {
  byId("zone-legend").replaceChildren(icon(MOON, true), trip.nights ? " a night or a private place, on no page" : " nights are ON the map: that protection is off");
  byId("zone-legend").classList.toggle("bad", !trip.nights);
  byId("day-list").replaceChildren(...trip.days.map((d) => {
    if (d.stops) return stopsOfDay(d);
    const on = draft?.kind === "day" && draft.day === d.day;
    const by = on ? "being drawn" : { file: "from a file", hand: "drawn by you" }[d.by] || "no line";
    return el("li", { className: on ? "row on" : "row" }, el("b", {}, `Day ${d.day}`), el("span", { className: "text muted small" }, `${shortDay(d.date)}, ${by}`),
      on || !d.by ? null : el("span", { className: "small", title: `visitors see ${d.seen} km` }, `${Math.round(d.km)} km`),
      on ? null : button(d.by ? "Change" : "Draw", () => startDay(d.day), { ariaLabel: `${d.by ? "Change" : "Draw"} day ${d.day}` }));
  }));
  drawPlaces();
  showDraft();
  for (const b of byId("tools").children) b.setAttribute("aria-pressed", String(draft?.kind === b.dataset.tool));
  byId("hint").hidden = !draft;
  byId("hint").textContent = draft ? HINTS[draft.kind] : "";
}

function drawPlaces() {
  const box = byId("places"), was = byId("find-place")?.value || "";
  const input = el("input", { type: "search", id: "find-place", value: was, placeholder: "a place of this trip", autocomplete: "off", oninput: () => found() });
  const rows = el("ul", { className: "list" });
  const found = () => {
    const want = input.value.trim().toLowerCase();
    const have = want ? trip.places.map((p, i) => [p, i]).filter(([p]) => p.name.toLowerCase().includes(want)) : [];
    rows.replaceChildren(...have.slice(0, 12).map(([p, i]) => el("li", { className: "row" }, el("span", { className: "text" }, p.name),
      button("Open", () => { startPlace(i); map?.easeTo({ center: [p.lng, p.lat], zoom: Math.max(map.getZoom(), 11) }); }, { ariaLabel: `Open ${p.name}` }))),
    have.length > 12 ? el("li", { className: "muted small" }, `and ${have.length - 12} more`) : "", want && !have.length ? el("li", { className: "muted small" }, "no place has that in its name") : "");
  };
  const beds = trip.places.map((p, i) => [p, i]).filter(([p]) => p.bed);
  box.replaceChildren(...(trip.places.length ? [el("label", { className: "field" }, el("span", { className: "muted small" }, plural(trip.places.length, "place")), input), rows] : []),
    ...(beds.length ? [el("h3", {}, "Somebody slept here"), el("p", { className: "muted small" }, trip.nights ? "Visitors see none of these. Wrong? Open it and say so." : "\"Hide nights\" is off, so visitors see these."),
      el("ul", { className: "list", id: "beds" }, ...beds.map(([p, i]) => el("li", { className: "row" }, el("span", { className: "text" }, p.name),
        button("Open", () => { startPlace(i); map?.easeTo({ center: [p.lng, p.lat], zoom: Math.max(map.getZoom(), 11) }); }, { ariaLabel: `Open ${p.name}, where somebody slept` }))))] : []),
    ...(trip.hidden.length ? [el("h3", {}, "Hidden places"), el("ul", { className: "list" }, ...trip.hidden.map((b) => el("li", { className: "row" }, el("span", { className: "text" }, b.of),
      doing("Show it again", () => send("place", { do: "back", ref: { of: b.of, at: b.at } }, "It shows again."), { ariaLabel: `Show ${b.of} again` }))))] : []),
    ...(trip.private.length ? [el("h3", {}, "Private places, on every trip"), el("ul", { className: "list" }, ...trip.private.map((p, i) => el("li", { className: "row" },
      el("span", { className: "text" }, p.name || "without a name", el("span", { className: "muted small" }, ` ${p.km} km around it`)),
      button("Open", () => { startPrivate(i); map?.easeTo({ center: [p.lng, p.lat], zoom: Math.max(map.getZoom(), 9) }); }, { ariaLabel: `Open ${p.name || "the private place"}` }))))] : []));
  found();
}

// The box of what is being changed.
function showDraft() {
  const box = byId("now");
  if (!draft) return box.replaceChildren();
  const spot = el("input", { type: "text", id: "spot", value: draft.at ? positionOf(draft.at) : "", placeholder: "50.3569, 7.5890", autocomplete: "off", spellcheck: false });
  const where = el("label", { className: "field" }, el("span", { className: "muted small" }, isLine() ? "Or type a position" : "Position"), spot);
  const typed = () => {
    const at = position(spot.value);
    if (!at) {
      spot.setAttribute("aria-invalid", "true");
      tell("A position is two numbers, first north, then east: 50.3569, 7.5890", true);
      return false;
    }
    spot.removeAttribute("aria-invalid");
    tell("");
    change(() => {
      if (draft.kind === "day") [draft.on] = [draft.points.push(at) - 1];
      else if (draft.kind === "way") draft.points.splice(-1, 0, at);
      else draft.at = at;
    });
    if (map && !map.getBounds().contains(at)) map.easeTo({ center: at });
    return true;
  };
  const leaveIt = button("Leave it", stop, { id: "drop" });
  const add = () => { if (typed()) { spot.value = ""; spot.focus(); } };
  if (isLine()) spot.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); add(); } });
  if (draft.kind === "way") return box.replaceChildren(wayPanel(where, add, leaveIt));
  if (draft.kind === "day") {
    const names = trip.days.find((d) => d.day === draft.day)?.videos.map((v) => v.title || v.video).join(", ");
    box.replaceChildren(panel(`Day ${draft.day}`, [], names ? el("p", { className: "small" }, names) : null, el("p", { className: "muted small", id: "measure", role: "status" }, measure()),
      el("div", { className: "row" }, doing("Save the line", saveDay, { className: "go", id: "keep", disabled: draft.points.length < 2 }), button("Take a point back", takeBack), leaveIt),
      el("div", { className: "row" }, where, button("Add the point", add)),
      draft.by === "hand" ? doing("Take the drawn line away", () => send("day", { day: draft.day, line: null }, "The day is as its files have it.")) : null));
    return;
  }
  spot.addEventListener("change", typed);
  if (draft.kind === "stop") return box.replaceChildren(stopPanel(where, leaveIt));
  const name = el("input", { type: "text", id: "name", value: draft.name, maxLength: 200, autocomplete: "off", oninput: () => { draft.name = name.value; draft.dirty = true; } });
  const parts = [el("label", { className: "field" }, el("span", { className: "muted small" }, draft.kind === "private" ? "Name, for you alone" : "Place"), name), where];
  const buttons = [];
  if (draft.kind === "private") {
    const km = el("input", { type: "number", id: "km", value: draft.km, min: 0.2, max: 50, step: 0.1, oninput: () => { if (km.value > 0) change(() => { draft.km = Number(km.value); }); } });
    parts.push(el("label", { className: "field" }, el("span", { className: "muted small" }, "How many km around it"), km),
      el("p", { className: "muted small" }, "Inside the circle nothing shows, on no trip and no day. Its name and its place are on no page."));
    if (draft.ref) buttons.push(doing("Take it away", unprotect));
    else buttons.push(doing("Protect it", () => send("private", { name: draft.name, lng: draft.at[0], lat: draft.at[1], km: draft.km }, "Protected."), { className: "go", id: "keep", disabled: !draft.at }));
  } else {
    const said = (what, text) => () => send("place", { do: what, ref: draft.ref, name: draft.name, lng: draft.at[0], lat: draft.at[1] }, text);
    buttons.push(doing(draft.ref ? "Save it" : "Add it", said(draft.ref ? "save" : "add", "Saved."), { className: "go", id: "keep", disabled: !draft.at }));
    if (draft.ref && !draft.ref.own) buttons.push(doing("Hide it", said("hide", "Hidden.")));
    if (draft.ref?.own) buttons.push(doing("Take it away", said("away", "Taken away.")));
    else if (draft.changed) buttons.push(doing("As the files have it", said("back", "As it was.")));
    const p = trip.places[draft.i];
    if (p && p.bed !== false && (p.bed || !p.seen)) buttons.push(doing("Not a bed", said("awake", "Nobody slept here."), { id: "awake" }));
    if (p && p.bed !== true) buttons.push(doing("Slept here", said("slept", "Somebody slept here. It is off the site."), { id: "slept" }));
    if (p && !p.seen) parts.push(el("p", { className: "muted small", id: "unseen" }, p.bed ? `${p.told ? "You said that somebody slept here" : "Somebody seems to have slept here"}, so visitors do not see it.`
      : "Visitors do not see it: it is close to where somebody slept, or in a private place."));
    if (draft.moments) parts.push(el("p", { className: "muted small" }, `${plural(draft.moments, "moment")} of the streams ${draft.moments === 1 ? "stands" : "stand"} here and will go with it.`));
  }
  box.replaceChildren(panel(draft.kind === "private" ? "Private place" : draft.ref ? "Change a place" : "Add a place", [], ...parts, el("div", { className: "row" }, ...buttons, leaveIt)));
}

function measure() {
  const n = draft.points.length;
  if (!n) return "No point yet.";
  const km = kmOf(draft.points), seen = kmSeen(draft.points), text = (k) => k.toFixed(km < 10 ? 1 : 0);
  return `${plural(n, "point")}, ${text(km)} km.${text(seen) === text(km) ? "" : ` Visitors see about ${text(seen)} km of it, the rest lies near a night or a private place.`}${draft.note || ""}`;
}

// How much of a line lies outside every hidden zone, looked at every 100 m. The program cuts it
// exactly when it is saved.
function kmSeen(points) {
  const zones = [...trip.zones, ...trip.private].map((z) => ({ ...z, wide: Math.cos(z.lat * Math.PI / 180) }));
  let seen = 0;
  for (let i = 1; i < points.length; i++) {
    const [[x, y], [u, v]] = [points[i - 1], points[i]], km = kmOf([points[i - 1], points[i]]), parts = Math.max(1, Math.ceil(km / 0.1));
    for (let k = 0; k < parts; k++) {
      const at = (k + 0.5) / parts, lng = x + at * (u - x), lat = y + at * (v - y);
      if (!zones.some((z) => Math.hypot((lng - z.lng) * z.wide, lat - z.lat) * 111.2 < z.km)) seen += km / parts;
    }
  }
  return seen;
}

// --- starting and saving ---------------------------------------------------------------------

function start(next) {
  if (busyDrawing()) return tell("Something on the map is not saved yet. Save it or leave it first.", true);
  tell("");
  draft = { dirty: false, ...next };
  drawSide();
  fill();
  return true;
}

function firstDay() {
  const d = trip.days.find((x) => !x.by && !x.stops);
  if (!d && trip.days.some((x) => x.stops)) return tell("Open a day in the list. There you draw from one stop to the next.", true);
  if (!d) return tell("Every day of this trip has a line. \"Change\" beside a day opens it.", true);
  startDay(d.day);
}

function startDay(day) {
  const d = trip.days.find((x) => x.day === day), lines = trip.lines[day] || [];
  let points = lines.flat(), note = lines.length > 1 ? ` The files have ${lines.length} pieces; saved by hand they are one line.` : "";
  if (points.length > MANY) {
    const every = Math.ceil(points.length / MANY);
    points = points.filter((_, i) => i % every === 0 || i === points.length - 1);
    note += " The line of the file has more points than anybody moves by hand; some are left out.";
  }
  if (!start({ kind: "day", day, by: d.by, points: points.map((p) => [...p]), on: null, note })) return;
  if (points.length && map) {
    const xs = points.map((p) => p[0]), ys = points.map((p) => p[1]);
    map.fitBounds([[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]], { padding: 90, animate: false, maxZoom: 13 });
  }
  byId("now").scrollIntoView({ block: "nearest" });
}

function startPlace(i) {
  const p = trip.places[i];
  if (start({ kind: "place", i, name: p?.name || "", at: p ? [p.lng, p.lat] : null, ref: p?.ref || null, changed: p?.changed, moments: p?.moments })) byId("name").focus();
}

function startPrivate(i) {
  const p = trip.private[i];
  if (start({ kind: "private", name: p?.name || "", at: p ? [p.lng, p.lat] : null, km: p?.km || 1, ref: p?.ref || null })) byId("name").focus();
}

function stop() {
  draft = null;
  tell("");
  drawSide();
  fill();
}

async function send(name, asked, said) {
  const was = draft;
  const r = await ask(name, { trip: trip.slug, ...asked });
  if (draft === was) draft = null;
  taken(r);
  tell(r.note || said, Boolean(r.note), r.saved);
}

async function saveDay() {
  const { day, points } = draft;
  await send("day", { day, line: points }, "Saved.");
  const d = trip.days.find((x) => x.day === day);
  if (d && !byId("said").classList.contains("bad")) {
    byId("said").firstChild.data = d.seen < d.km - 0.05 ? `Day ${day} is saved, ${d.km} km. Visitors see ${d.seen} km of it, because parts of it lie near a night or a private place.`
      : `Day ${day} is saved, ${d.km} km.`;
  }
}

async function unprotect(b) {
  try {
    await send("private", { ref: draft.ref, sure: b.dataset.sure === "yes" }, "Taken away.");
  } catch (e) {
    if (e.ask === "Take the private place away") {
      b.dataset.sure = "yes";
      b.textContent = "Yes, take it away";
    }
    throw e;
  }
}
