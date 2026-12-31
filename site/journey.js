// The journey (D-224): the streams from country to country on the globe, in the order in which they were. Where the
// streamer arrives, the picture of the stream pops up, and the globe turns when that is on its other side. The journey of one
// year is nearer, and in each country it goes from town to town (D-247).
// countries.js counts and paints; this file moves. Loaded with the first press.
"use strict";

const FIRST = 2;            // a country that is new stays twice as long
const NAME = 0.25;          // each further town at the same stop adds a quarter, up to as much again
const ROOM = 105;           // pixels that a picture needs: towns nearer than that are one stop
const CLOSER = 1.5;         // zoom steps nearer than the whole globe, for a journey with towns
const START_MS = 800;       // the globe on its way to a place that is out of sight, and the time for each km:
const KM_MS = 0.36;         // over an ocean it takes as long as a picture or two, or people see nothing but a jerk (D-247)
const OCEAN = 4000;         // km from which it goes back to the whole globe on the way
const NEAR = 4700;          // km from the middle of the globe that need no turn: turning each time makes people sick
const PICTURES = 3;         // on the globe at once: the newest large, the others smaller
const AHEAD = 10;           // pictures that are loaded before their turn
const PRESS = 260;          // milliseconds to press an arrow again: then the globe turns once, for the last press

// Off gently, then the same speed all the way, and gently in: the usual curve is twice as fast in the middle.
function glide(t) {
  const a = 0.25, v = 1 / (1 - a);
  return t < a ? v * t * t / (2 * a) : t > 1 - a ? 1 - v * (1 - t) ** 2 / (2 * a) : v * (t - a / 2);
}

// The round picture of a stream on the map; a press opens the stream. Without a stream or a picture it is a plain disc.
function visitPicture(videos, id, kind, title, onPress) {
  const el = elem("div", `visit ${kind}`.trim()), v = id == null ? null : videos[id], a = v ? videoLink(v, 0, "", "") : elem("a"), img = elem("img");
  img.alt = "";
  a.tabIndex = -1;                                    // it is gone before anybody gets there; the lists have every stream
  a.title = title;
  a.addEventListener("click", onPress);
  if (v && v.pic) {
    img.src = `data/pictures/${id}.jpg`;
    a.append(img);
  }
  el.append(a);
  return el;
}

// -> {play, pause, step, clear, hurry, again}. `pace()` is how long a picture stays, in milliseconds. `onStop(stop)` counts and paints its day, `onEnd` comes after the last one.
function journeyOf({ map, box, stops, near, year, shapes, videos, css, pace, photo, far, nameOf, onStop, onEnd }) {
  const still = matchMedia("(prefers-reduced-motion: reduce)"), spots = new Map(), marks = [], seen = new Set(), all = new Set(stops.map((s) => s.code)).size;
  const zoomed = far() + CLOSER, { clientWidth: wide, clientHeight: high } = map.getContainer();
  const kmOf = (pixels, lat) => pixels * 40075 * Math.cos(lat * Math.PI / 180) / (512 * 2 ** zoomed);        // on the globe of a journey with towns
  const steps = stops.flatMap((s) => (s.towns.length ? townGroups(s.towns, kmOf(ROOM, s.towns[0].at[1])).map((town, i) => ({ s, town, i })) : [{ s, town: null, i: 0 }])), passed = [];
  let at = 0, shown = -1, runs = false, timer = null, flight = null, began = 0, stays = 1, way = null, before = null, follows = true;

  // Where the picture stands: well inside of the largest part of the country, for the middle of Norway lies in the sea.
  function spotOf(code) {
    if (!spots.has(code)) {
      const rings = shapes.features.filter((f) => f.properties.c === code).flatMap(({ geometry: g }) => (g.type === "Polygon" ? [g.coordinates] : g.coordinates)).map((part) => part[0]);
      const size = (ring) => Math.abs(ring.reduce((sum, [x, y], i) => { const [u, v] = ring[(i + 1) % ring.length]; return sum + x * v - u * y; }, 0));
      spots.set(code, rings.length ? insideOf(rings.reduce((best, r) => (size(r) > size(best) ? r : best))) : null);
    }
    return spots.get(code);
  }

  // The line of the last way; a new style of the map has lost it.
  function drawWay(points) {
    const data = { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: points } };
    way = points;
    try {
      if (map.getSource("way")) { map.getSource("way").setData(data); return; }
      map.addSource("way", { type: "geojson", data });
      map.addLayer({ id: "way", type: "line", source: "way", layout: { "line-cap": "round" },
        paint: { "line-color": css(photo() ? "--on-space" : "--fg"), "line-width": 2.5, "line-opacity": 0.85 } });
    } catch (_) { /* the map takes a new style at this moment, and again() comes after it */ }
  }

  // The towns of the way so far, a dot each.
  function drawPassed() {
    const data = { type: "FeatureCollection", features: passed.map((p) => ({ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: p } })) };
    try {
      if (map.getSource("passed-towns")) { map.getSource("passed-towns").setData(data); return; }
      map.addSource("passed-towns", { type: "geojson", data });
      map.addLayer({ id: "passed-towns", type: "circle", source: "passed-towns",
        paint: { "circle-radius": 3.5, "circle-color": css("--trip"), "circle-stroke-width": 1, "circle-stroke-color": css(photo() ? "--on-space" : "--panel") } });
    } catch (_) { /* as above */ }
  }

  function pop({ s, town, i }, spot) {
    const el = visitPicture(videos, town ? town.v : s.v, i ? "town" : s.first ? "first" : "", [town && town.names.join(", "), nameOf(s.code), longDay(town ? town.day : s.day)].filter(Boolean).join(", "), pause);
    marks.push(new maplibregl.Marker({ element: el, opacityWhenCovered: "0" }).setLngLat(spot).addTo(map));
    while (marks.length > PICTURES) marks.shift().remove();
    marks.forEach((m, i) => { m.getElement().dataset.age = marks.length - 1 - i; });
    return el;
  }

  const barOf = () => {
    const done = elem("div", "done");
    done.append(goalBar(seen.size, all), elem("span", "", say("{n}/{all} countries", { n: fmtN(seen.size), all: fmtN(all) })));
    return done;
  };

  // The country and whether it is new, the towns and the days there stand below the picture, where people look; above is only how
  // many of the countries are done. Without pictures all of it is above.
  function tell({ s, town }, picture) {
    const last = videos[s.on.at(-1)].date, name = elem("b", "", nameOf(s.code)), what = [name];
    if (s.first) name.append(elem("span", "fresh", say("new")));
    if (town && town.names.join() !== nameOf(s.code)) what.push(elem("span", "", namesOf(town)));
    what.push(elem("span", "when", year ? dateSpan(s.day, last, false) : longDay(s.day)));
    if (picture) {
      const text = elem("div", "visit-text");
      text.append(...what);
      picture.append(text);
    }
    box.replaceChildren(...(picture ? [] : what), barOf());
    box.hidden = false;
  }

  const namesOf = ({ names }) => names.slice(0, 2).join(", ") + (names.length > 2 ? ` +${fmtN(names.length - 2)}` : "");

  // Where the globe turns for this stop, or null: only for a place that is out of sight, for turning each time makes people sick.
  function aimFor(s, spot) {
    const c = map.getCenter(), from = [c.lng, c.lat];
    if (!spot || !follows || still.matches) return null;
    if (!near) return hav(from, spot) > NEAR ? { center: [spot[0], spot[1] * 0.6] } : null;
    const sight = kmOf(Math.min(wide, high) * 0.3, spot[1]), points = s.towns.map((t) => t.at), middle = points.length ? halfWay(points[0], points.reduce((a, b) => (hav(points[0], b) > hav(points[0], a) ? b : a))) : spot;
    if (hav(from, spot) <= sight && Math.abs(map.getZoom() - zoomed) < 0.3) return null;
    return { center: points.every((p) => hav(middle, p) <= sight) ? middle : spot, zoom: zoomed };
  }

  // The globe turns, and the line grows with it. -> how long that takes, in milliseconds.
  function fly(aim, spot) {
    const c = map.getCenter(), from = [c.lng, c.lat], km = hav(from, aim.center), line = before && hav(from, before) < hav(from, spot) ? greatCircle(before, spot) : null;      // not on the way back
    const duration = (START_MS + km * KM_MS) * Math.min(1.3, Math.max(0.7, pace() / 1000));
    let drawn = 0;
    flight = () => {
      const { lng, lat } = map.getCenter(), part = Math.min(1, hav(from, [lng, lat]) / Math.max(1, km)), now = performance.now();
      if (line && now - drawn > 40) { drawWay(line.slice(0, Math.max(2, Math.ceil(part * line.length)))); drawn = now; }
    };
    map.on("move", flight);
    if (near) map.flyTo({ ...aim, duration, easing: glide, ...(km > OCEAN ? { minZoom: far() } : { curve: 1.2 }) });
    else map.easeTo({ ...aim, duration, easing: glide });
    return duration;
  }

  function landed() {
    if (flight) map.off("move", flight);
    flight = null;
  }

  function next() {
    const step = steps[at];
    began = 0;
    if (!step) { end(); return; }
    shown = at;
    const { s, town } = step, spot = town ? town.at : spotOf(s.code), aim = aimFor(s, spot);
    for (const { s: { v }, town: t } of steps.slice(at, at + 1 + AHEAD)) if (videos[t ? t.v : v].pic) new Image().src = `data/pictures/${t ? t.v : v}.jpg`;
    if (aim) timer = setTimeout(() => arrive(step, spot), fly(aim, spot));
    else arrive(step, spot);
  }

  function arrive(step, spot) {
    const { s, town, i } = step;
    landed();
    stays = (s.first && !i ? FIRST : 1) + (town ? Math.min(1, NAME * (town.names.length - 1)) : 0);
    seen.add(s.code);
    onStop({ day: town ? town.day : s.day, first: s.first && !i, arrives: !i });
    const picture = spot && !still.matches ? pop(step, spot) : null;
    if (spot) {
      if (before) drawWay(greatCircle(before, spot));
      if (town) { passed.push(...town.points); drawPassed(); }
      before = spot;
    }
    tell(step, picture);
    at++;
    began = performance.now();
    timer = runs ? setTimeout(next, pace() * stays) : null;
  }

  // Another speed holds for the picture that is there already.
  function hurry() {
    if (!runs || !began) return;
    clearTimeout(timer);
    timer = setTimeout(next, Math.max(0, pace() * stays - (performance.now() - began)));
  }

  function play() {
    halt();
    runs = follows = true;
    if (!near && map.getZoom() > far() + 0.5) map.easeTo({ zoom: far(), duration: still.matches ? 0 : START_MS });
    next();
  }

  function halt() {
    clearTimeout(timer);
    timer = null;
    began = 0;
    if (flight) map.stop();             // and it flies on from there
    landed();
  }

  function pause() {
    runs = false;
    halt();
  }

  // One stop on (1) or back (-1). What was counted, coloured and dotted is as it was then, at once; the globe follows
  // when nobody presses again.
  function step(by) {
    const to = Math.max(0, shown + by);
    halt();
    follows = true;
    if (to < steps.length) stand(to, by < 0);
    timer = setTimeout(next, to < steps.length ? PRESS : 0);
  }

  function stand(to, back) {
    const { s, town, i } = steps[to];
    if (back) for (const m of marks.splice(0)) m.remove();
    if (back && way) drawWay([]);
    seen.clear();
    passed.length = 0;
    before = null;
    for (const past of steps.slice(0, to)) {
      seen.add(past.s.code);
      if (past.town) passed.push(...past.town.points);
      before = (past.town ? past.town.at : spotOf(past.s.code)) || before;
    }
    seen.add(s.code);
    if (near) drawPassed();
    at = shown = to;
    onStop({ day: town ? town.day : s.day, first: s.first && !i, arrives: true });
    box.replaceChildren(barOf());
    box.hidden = false;
  }

  function clear() {
    pause();
    for (const m of marks.splice(0)) m.remove();
    if (map.getLayer("way")) map.removeLayer("way");
    if (map.getSource("way")) map.removeSource("way");
    if (map.getLayer("passed-towns")) map.removeLayer("passed-towns");
    if (map.getSource("passed-towns")) map.removeSource("passed-towns");
    map.off("dragstart", leave);
    box.hidden = true;
  }

  function end() {
    clear();
    const towns = new Set(stops.flatMap((s) => s.towns.map((t) => `${s.code} ${t.name}`))).size;
    box.replaceChildren(elem("b", "", plural(seen.size, "country", "countries")), elem("span", "", [towns && plural(towns, "town"), plural(stops.length, "arrival", "arrivals")].filter(Boolean).join(", ")));
    box.hidden = false;
    if (near && follows && !still.matches) map.easeTo({ zoom: far(), duration: 1500 });
    onEnd(box);
  }

  // Who moves the globe looks at something: from then on it stays where they put it.
  const leave = () => { follows = false; };
  map.on("dragstart", leave);
  return { play, pause, step, clear, hurry, again: () => { if (way) drawWay(way); if (passed.length) drawPassed(); } };
}
