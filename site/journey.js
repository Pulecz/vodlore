// The journey (D-224): the streams from country to country on the globe, in the order in which they were. Where the
// streamer arrives, the picture of the stream pops up, and the globe turns when that is on its other side.
// countries.js counts and paints; this file moves. Loaded with the first press.
"use strict";

const FIRST = 2;            // a country that is new stays twice as long
const TURN_MS = 650;        // the globe on its way to a country on its edge or behind it
const NEAR = 4700;          // km from the middle of the globe that need no turn: turning each time makes people sick
const PICTURES = 3;         // on the globe at once: the newest large, the others smaller
const AHEAD = 10;           // pictures that are loaded before their turn

// -> {play, pause, clear, hurry, again}. `pace()` is how long a picture stays, in milliseconds. `onStop(stop)` counts and paints its day, `onEnd` comes after the last one.
function journeyOf({ map, box, stops, from, shapes, videos, css, pace, photo, far, nameOf, onStop, onEnd }) {
  const still = matchMedia("(prefers-reduced-motion: reduce)"), spots = new Map(), marks = [], seen = new Set(stops.slice(0, from).map((s) => s.code));
  let at = Math.max(0, from), timer = null, began = 0, stays = 1, way = null, before = at ? spotOf(stops[at - 1].code) : null, follows = true;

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

  function pop(s, spot) {
    const el = elem("div", s.first ? "visit first" : "visit"), v = videos[s.v], a = videoLink(v, 0, "", ""), img = elem("img");
    img.alt = "";
    a.tabIndex = -1;                                  // it is gone before anybody gets there; the lists have every stream
    a.title = `${nameOf(s.code)}, ${longDay(s.day)}`;
    a.addEventListener("click", pause);
    if (v.pic) {
      img.src = `data/pictures/${s.v}.jpg`;
      a.append(img);
    }
    el.append(a);
    marks.push(new maplibregl.Marker({ element: el, opacityWhenCovered: "0" }).setLngLat(spot).addTo(map));
    while (marks.length > PICTURES) marks.shift().remove();
    marks.forEach((m, i) => { m.getElement().dataset.age = marks.length - 1 - i; });
  }

  function tell(s) {
    const fresh = s.first ? elem("span", "fresh", say("new, country {n}", { n: fmtN(seen.size) })) : elem("span", "", plural(seen.size, "country", "countries"));
    box.replaceChildren(elem("b", "", nameOf(s.code)), elem("span", "", longDay(s.day)), fresh);
    box.hidden = false;
  }

  function next() {
    const s = stops[at];
    if (!s) { end(); return; }
    const spot = spotOf(s.code);
    stays = s.first ? FIRST : 1;
    for (const { v } of stops.slice(at + 1, at + 1 + AHEAD)) if (videos[v].pic) new Image().src = `data/pictures/${v}.jpg`;
    seen.add(s.code);
    onStop(s);
    tell(s);
    if (spot) {
      const c = map.getCenter();
      if (follows && !still.matches && hav([c.lng, c.lat], spot) > NEAR) {
        map.easeTo({ center: [spot[0], spot[1] * 0.6], duration: TURN_MS });
      }
      if (before) drawWay(greatCircle(before, spot));
      if (!still.matches) pop(s, spot);
      before = spot;
    }
    at++;
    began = performance.now();
    timer = setTimeout(next, pace() * stays);
  }

  // Another speed holds for the picture that is there already.
  function hurry() {
    if (timer === null) return;
    clearTimeout(timer);
    timer = setTimeout(next, Math.max(0, pace() * stays - (performance.now() - began)));
  }

  function play() {
    follows = true;
    if (map.getZoom() > far() + 0.5) map.easeTo({ zoom: far(), duration: still.matches ? 0 : TURN_MS });
    next();
  }

  function pause() {
    clearTimeout(timer);
    timer = null;
  }

  function clear() {
    pause();
    for (const m of marks.splice(0)) m.remove();
    if (map.getLayer("way")) map.removeLayer("way");
    if (map.getSource("way")) map.removeSource("way");
    map.off("dragstart", leave);
    box.hidden = true;
  }

  function end() {
    clear();
    box.replaceChildren(elem("b", "", plural(seen.size, "country", "countries")), elem("span", "", plural(stops.length, "arrival", "arrivals")));
    box.hidden = false;
    onEnd(box);
  }

  // Who moves the globe looks at something: from then on it stays where they put it.
  const leave = () => { follows = false; };
  map.on("dragstart", leave);
  return { play, pause, clear, hurry, again: () => { if (way) drawWay(way); } };
}
