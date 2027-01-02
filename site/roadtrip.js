// The journey of one trip on the map (D-252): each day draws its own road, and the picture of its stream travels along. The map goes
// with it, near enough to see one day. Loaded with the first press; journey.js has the picture and the way the globe moves.
"use strict";

const RIDE = 1.2;           // of the pace: how long a usual day is on its road, and how long it stands at the end
const STAND = 0.9;
const RIDE_LEAST = 350;     // milliseconds, or the fastest speed shows nothing but jumps
const LONGER = 2.5;         // a long day takes longer, up to so much
const USUAL = 0.4;          // of the shorter side of the map: how large the road of a usual day is
const NO_NEARER = 10.5;       // no nearer than this zoom
const DRAWN_MS = 33;        // between two drawings of the road
const PIN = { top: 40, side: 60, bottom: 100 };         // pixels that the picture and its words need around the road

// The same handle as journeyOf. `days`: the lines at full detail; `from`: the day it begins with; `room()`: what lies on the map's edges.
function roadtripOf({ map, box, trip, days, from, towns, videos, css, pace, room, onDay, onEnd }) {
  const still = matchMedia("(prefers-reduced-motion: reduce)"), roads = roadDays(trip.videos, days, towns).map((r) => ({ ...r, box: boxAround(r.lines.flat()) }));
  const sizeOf = ({ box: [w, s, e, n] }) => hav([w, s], [e, n]), usual = roads.map(sizeOf).sort((a, b) => a - b)[Math.floor(roads.length / 2)] || 1;
  const all = roads.at(-1).before + roads.at(-1).km, whole = trip.guess ? 0 : trip.km;       // the ends of the days are cut away, so what is drawn is a little less
  // from place to place the picture goes alone: a line is what somebody recorded or drew (D-278)
  const seenOf = (r, lines = r.lines) => (guessed(trip, r.day) ? lines.filter((_, i) => ((trip.drawn || {})[r.day] || []).includes(i)) : lines);
  const marks = [];
  let at = Math.max(0, roads.findIndex((r) => String(r.day) === String(from))), part = 0, runs = false, timer = null, frame = 0, stands = 0, follows = true, pin = null, count = null;

  // --- on the map ---
  const lined = { ridden: [], riding: [] };

  function draw(id, lines) {
    const data = { type: "Feature", properties: {}, geometry: { type: "MultiLineString", coordinates: lines.map((l) => l.map(([x, y]) => [x, y])) } };
    lined[id] = lines;
    try {
      if (map.getSource(id)) { map.getSource(id).setData(data); return; }
      map.addSource(id, { type: "geojson", data });
      map.addLayer({ id, type: "line", source: id, layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": css("--trip"), "line-width": 5 } });
    } catch (_) { /* the map takes a new style at this moment, and again() comes after it */ }
  }

  // Near enough to see a usual day; a longer one is seen as a whole.
  function viewOf(r) {
    const el = map.getContainer(), lies = room(), top = lies.top + PIN.top, left = lies.left + PIN.side, right = lies.right + PIN.side, bottom = lies.bottom + PIN.bottom;
    const wide = Math.max(80, el.clientWidth - left - right), high = Math.max(80, el.clientHeight - top - bottom);
    const [a, b] = [[r.box[0], r.box[3]], [r.box[2], r.box[1]]].map((p) => maplibregl.MercatorCoordinate.fromLngLat(p));
    const lat = (r.box[1] + r.box[3]) / 2, near = Math.log2(USUAL * Math.min(wide, high) / usual * 40075 * Math.cos(lat * Math.PI / 180) / 512);
    const fits = Math.log2(Math.min(wide / 512 / Math.max(b.x - a.x, 1e-9), high / 512 / Math.max(b.y - a.y, 1e-9)));
    return { center: [(r.box[0] + r.box[2]) / 2, lat], zoom: Math.min(NO_NEARER, near, fits), padding: { top, left, right, bottom } };
  }

  function seen([lng, lat]) {
    const { x, y } = map.project([lng, lat]), el = map.getContainer(), { top, left, right, bottom } = room();
    return x > left && x < el.clientWidth - right && y > top && y < el.clientHeight - bottom;
  }

  // --- what is told ---
  function tell(r) {
    const text = [elem("b", "", say("Day {n}", { n: r.day }))], first = r.ids.length ? videos[r.ids[0]] : null, bar = elem("div", "done");
    const went = wentLine(trip, r.day);
    if (went) text.push(went);
    else if (r.towns.length) text.push(elem("span", "", r.towns.slice(0, 2).join(", ") + (r.towns.length > 2 ? ` +${fmtN(r.towns.length - 2)}` : "")));
    if (first && first.date) text.push(elem("span", "when", dateSpan(first.date, first.date, false)));
    if (pin) {
      const under = elem("div", "visit-text");
      under.append(...text);
      pin.getElement().append(under);
    }
    count = elem("span");
    bar.append(goalBar(0, 1), count);
    box.replaceChildren(...(pin ? [] : text), bar);
    box.hidden = false;
    counted(r);
  }

  function counted(r) {
    const km = whole * (r.before + r.km * part) / all;
    box.querySelector(".goal-bar").style.setProperty("--done", whole ? km / whole : (at + part) / roads.length);
    count.textContent = whole ? say("{n}/{all} km", { n: fmtN(Math.round(km / 10) * 10), all: fmtN(whole) }) : say("{n}/{all} days", { n: fmtN(at + 1), all: fmtN(roads.length) });
  }

  // --- a day ---
  function begin(r) {
    onDay(String(r.day));
    draw("ridden", roads.slice(0, at).flatMap((x) => seenOf(x)));
    if (!still.matches) {
      const id = r.ids.find((v) => videos[v].pic) || r.ids[0];
      pin = new maplibregl.Marker({ element: visitPicture(videos, id, "town", say("Day {n}", { n: r.day }), pause), opacityWhenCovered: "0" }).setLngLat(r.lines[0][0].slice(0, 2)).addTo(map);
      marks.push(pin);
      while (marks.length > PICTURES) marks.shift().remove();
      marks.forEach((m, i) => { m.getElement().dataset.age = marks.length - 1 - i; });
    }
    tell(r);
  }

  function next() {
    const r = roads[at];
    stands = 0;
    if (!r) { end(); return; }
    if (part === 0) {
      begin(r);
      for (const { ids } of roads.slice(at + 1, at + 4)) for (const id of ids) if (videos[id].pic) new Image().src = `data/pictures/${id}.jpg`;
    }
    if (still.matches) { if (follows) map.jumpTo(viewOf(r)); arrive(r); return; }
    if (follows && !seen(r.lines[0][0])) {
      const view = viewOf(r), c = map.getCenter(), km = hav([c.lng, c.lat], view.center);
      map.flyTo({ ...view, duration: Math.min(2500, START_MS + km), easing: glide, curve: 1.2 });
      timer = setTimeout(ride, Math.min(2500, START_MS + km));
    } else ride();
  }

  // The road grows, the picture rides at its end, and the map comes to the middle of the day in the same time.
  function ride() {
    const r = roads[at], start = part, began = performance.now();
    const ms = Math.max(RIDE_LEAST, RIDE * pace() * Math.min(LONGER, Math.max(1, sizeOf(r) / usual))) * (1 - start);
    let drew = 0;
    if (follows) map.easeTo({ ...viewOf(r), duration: ms, easing: glide });
    const tick = (now) => {
      const t = Math.min(1, Math.max(0, (now - began) / Math.max(1, ms)));
      part = start + (1 - start) * glide(t);
      const { lines, at: here } = roadUntil(r.lines, part);
      pin.setLngLat(here);
      if (now - drew > DRAWN_MS || t === 1) { draw("riding", seenOf(r, lines)); counted(r); drew = now; }
      if (t < 1) frame = requestAnimationFrame(tick);
      else arrive(r);
    };
    frame = requestAnimationFrame(tick);
  }

  function arrive(r) {
    part = 1;
    draw("riding", seenOf(r));
    counted(r);
    stands = performance.now();
    timer = runs ? setTimeout(onward, STAND * pace()) : null;
  }

  function onward() {
    at++;
    part = 0;
    next();
  }

  // --- the panel's buttons ---
  function halt() {
    clearTimeout(timer);
    cancelAnimationFrame(frame);
    if (!stands) map.stop();
    timer = null;
    stands = 0;
  }

  function play() {
    halt();
    runs = follows = true;
    if (part >= 1) onward(); else next();
  }

  function pause() {
    runs = false;
    halt();
  }

  // One day on (1) or back (-1): the road is as it was that morning, at once, and the day rides when nobody presses again.
  function step(by) {
    const to = Math.max(0, at + by);
    halt();
    follows = true;
    part = 0;
    at = to;
    if (by < 0) for (const m of marks.splice(0)) m.remove();
    if (at < roads.length) {
      draw("ridden", roads.slice(0, at).flatMap((x) => seenOf(x)));
      draw("riding", []);
      onDay(String(roads[at].day));
      pin = null;
      tell(roads[at]);
    }
    timer = setTimeout(next, at < roads.length ? PRESS : 0);
  }

  // Another speed holds at once.
  function hurry() {
    if (stands && runs) {
      clearTimeout(timer);
      timer = setTimeout(onward, Math.max(0, STAND * pace() - (performance.now() - stands)));
    } else if (frame && part > 0 && part < 1 && runs) {
      cancelAnimationFrame(frame);
      ride();
    }
  }

  function clear() {
    pause();
    for (const m of marks.splice(0)) m.remove();
    for (const id of ["ridden", "riding"]) {
      if (map.getLayer(id)) map.removeLayer(id);
      if (map.getSource(id)) map.removeSource(id);
    }
    map.off("dragstart", leave);
    box.hidden = true;
  }

  function end() {
    clear();
    const n = new Set(roads.flatMap((r) => r.towns)).size, long = plural(roads.length, "day"), rest = [whole ? say("in {days}", { days: long }) : "", n ? plural(n, "town") : ""].filter(Boolean).join(", ");
    box.replaceChildren(elem("b", "", whole ? say("{n} km", { n: fmtN(whole) }) : long), elem("span", "", rest));
    box.hidden = false;
    onEnd(box);
  }

  // Who moves the map looks at something: from then on it stays where they put it, until the next press.
  const leave = () => { follows = false; };
  map.on("dragstart", leave);
  return { play, pause, step, clear, hurry, again: () => { for (const id of ["ridden", "riding"]) if (lined[id].length) draw(id, lined[id]); } };
}
