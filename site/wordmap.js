// A word on the big map: where on a trip it was said. From far away a heat along the way, near by a
// dot for each stretch of it; beside the map how often on each day. Finding is said.js, putting a
// moment on the way is placeRows() of wordlib.js.
"use strict";

const STRETCH_KM = 0.5; // moments within this much of the way are one dot
const DOTS_FROM = 8;    // the zoom where the heat becomes dots
const OF_A_DOT = 20;    // moments of one dot listed at once

// `names(trip)`: its places, for what a dot is called. onDay(day): a bar was pressed. onChange(): the
// map has other things to draw. onAsk(text): somebody asked, for the address of the page.
function mountWordMap({ meta, videos, css, names, onDay, onChange, onAsk }) {
  const index = mountSaid({ meta, videos });
  const box = elem("section", "said-here"), form = elem("form"), field = elem("input"), told = elem("div");
  let trip = null, asked = "", spots = [], perDay = [], latest = 0, day = null;

  box.setAttribute("aria-label", say("A word on this trip"));
  form.setAttribute("role", "search");
  field.type = "search";
  field.placeholder = say("a word said on this trip");
  field.setAttribute("aria-label", field.placeholder);
  const go = iconed(elem("button", "", say("Show it")), "search");
  go.type = "submit";
  form.append(field, go);
  told.setAttribute("role", "status");
  box.append(form, told);
  form.addEventListener("submit", (e) => { e.preventDefault(); onAsk(field.value.trim()); });
  field.addEventListener("search", () => { if (!field.value && asked) onAsk(""); });      // the cross in the field

  // Look for `text` on `of`, whose lines may be finer than the ones of the small map.
  async function ask(of, text, fine) {
    const mine = ++latest, live = () => mine === latest;
    [trip, asked, spots, perDay] = [of, text, [], []];
    field.value = text;
    told.textContent = "";
    if (!of || !text) { onChange(); return; }
    told.append(elem("p", "hint", say("searching\u2026")));
    let rows;
    try {
      rows = await index.everyRow(text, (vid) => Boolean(of.videos[vid]));
    } catch (e) {
      if (live()) told.replaceChildren(elem("p", "hint", say("search failed: {what}", { what: e.message })));
      return;
    }
    if (!live()) return;
    if (!rows) { told.replaceChildren(elem("p", "hint", say("that word is too common for the index"))); onChange(); return; }
    count(rows);
    put(rows, fine);
    draw(rows);
    onChange();
  }

  function count(rows) {
    const n = new Map();
    for (const v of Object.values(trip.videos)) if (v.day != null) n.set(v.day, 0);
    for (const r of rows) { const d = trip.videos[r.vid].day; if (d != null) n.set(d, (n.get(d) || 0) + 1); }
    perDay = [...n].sort((a, b) => a[0] - b[0]);
  }

  function put(rows, fine) {
    const at = new Map();
    for (const p of placeRows(fine ? { ...trip, days: fine } : trip, rows)) {
      const key = `${p.day} ${Math.round(p.km / STRETCH_KM)}`;
      if (!at.has(key)) at.set(key, { day: p.day, km: p.km, at: p.at, rows: [] });
      at.get(key).rows.push(p.row);
    }
    spots = [...at.values()];
  }

  function draw(rows) {
    const onWay = spots.reduce((n, s) => n + s.rows.length, 0), some = [];
    const line = elem("p", "side-head"), all = pageLink(`words.html?${new URLSearchParams({ q: asked, c: trip.slug })}`, say("Read them all"));
    line.append(elem("b", "", say("{times} on this trip", { times: plural(rows.length, "time") })));
    if (rows.length) line.append(all);
    some.push(line);
    if (rows.length && perDay.length > 1) {
      const plot = elem("div");
      plot.id = "said-days";
      bars(plot, perDay.map(([d, n]) => [say("Day {n}", { n: d }), n, () => onDay(String(d)), "", String(d)]), word("{n} times"));
      some.push(plot);
    }
    if (rows.length > onWay) {
      some.push(elem("p", "hint", say(onWay ? "{n} more said on this trip in streams whose way is not known."
        : "{n} said on this trip in streams whose way is not known.", { n: rows.length - onWay })));
    }
    if (onWay) some.push(elem("p", "hint", say("Placed by the time it was said, between the places known for that stream. Come closer for the single places.")));
    told.replaceChildren(...some);
    mark(day);
  }

  // Which day is open: its bar is lit, and gets the keyboard back when it was the one that was pressed.
  function mark(d, focus = false) {
    day = d;
    [...told.querySelectorAll(".plot button")].forEach((b, i) => {
      const on = String(perDay[i][0]) === d;
      b.setAttribute("aria-pressed", String(on));
      if (on && focus) b.focus();
    });
  }

  const collect = () => ({ type: "FeatureCollection", features: spots.map((s, i) => ({ type: "Feature",
    properties: { said: i, n: s.rows.length, dim: day !== null && String(s.day) !== day }, geometry: { type: "Point", coordinates: s.at } })) });

  function layers() {
    const most = Math.max(1, ...spots.map((s) => s.rows.length)), heat = css("--heat");
    return [
      { id: "heat", type: "heatmap", source: "said", maxzoom: DOTS_FROM + 1.5,
        paint: { "heatmap-weight": ["sqrt", ["/", ["get", "n"], most]],
          "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 3, 0.8, 9, 2.4],
          "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 3, 10, 6, 24, 9, 46],
          "heatmap-opacity": ["interpolate", ["linear"], ["zoom"], DOTS_FROM, 0.9, DOTS_FROM + 1.5, 0],
          "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"], 0, tint(heat, 0), 0.08, tint(heat, 0.25),
            0.45, tint(heat, 0.7), 1, heat] } },
      { id: "said", type: "circle", source: "said", minzoom: DOTS_FROM,
        paint: { "circle-radius": ["interpolate", ["linear"], ["ln", ["+", 1, ["get", "n"]]], 0, 5, 4, 15],
          "circle-color": heat, "circle-opacity": ["interpolate", ["linear"], ["zoom"], DOTS_FROM, 0, DOTS_FROM + 1, ["case", ["get", "dim"], 0.35, 0.9]],
          "circle-stroke-color": css("--sea"), "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], DOTS_FROM, 0, DOTS_FROM + 1, 1.5] } },
    ];
  }

  // The map library knows no color-mix(): "#rgb" or "#rrggbb" at a share, as rgba().
  function tint(hex, share) {
    const [r, g, b] = (hex.length < 6 ? hex.slice(1, 4).replace(/./g, "$&$&") : hex.slice(1, 7)).match(/../g).map((x) => parseInt(x, 16));
    return `rgba(${r}, ${g}, ${b}, ${share})`;
  }

  // The box over a dot: what was said there, each with its second.
  function card(i) {
    const spot = spots[i], out = elem("div", "place"), list = elem("ol", "moments"), more = elem("div", "more"), called = spotName(trip, spot, names(trip));
    out.append(elem("div", "caption", say("Day {n}", { n: spot.day })), elem("div", "place-name", called),
      elem("div", "place-video", `${asked}: ${plural(spot.rows.length, "time")}`), list, more);
    listMoments(list, more, [...spot.rows].sort((a, b) => a.vid - b.vid || a.t - b.t), OF_A_DOT, videos, called, (row) => saidLine(row, asked));
    return out;
  }

  return { box, ask, mark, card, layers, collect, asked: () => asked, any: () => spots.length > 0, at: (i) => spots[i].at };
}
