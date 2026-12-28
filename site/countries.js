// The Countries view of the map page: which countries the streams came from, which are left,
// and the years played one after the other. map.js owns the map and calls in here; nothing is
// loaded before the view is opened. The counting is in wordlib.js, where it is tested.
"use strict";

const YEAR_MS = 900;      // one year of "Play the years"
const CONTINENTS = [word("Asia"), word("Europe"), word("Africa"), word("North America"), word("South America"), word("Oceania"), word("Antarctica")];

// -> {load(), sources(), layers(photo), paint(map), click(map, features, at), show(on)}.
// `boxes`: the page's elements this view fills. `onYear` is told when the year changes.
function mountCountries({ videos, boxes, css, year, onYear }) {
  const nameOf = countryNamer();
  let data = null, shapes = null;     // places.json and countries.geojson
  let rows = [];                      // the countries as they stand by the end of `upTo`
  let upTo = year;                    // null: everything, streams without a date included
  let years = [];
  let playing = null;
  let painted = null;                 // the map the states were set on last

  async function load() {
    if (data) return;
    const [places, outlines] = await Promise.all(["places.json", "countries.geojson"].map(
      (n) => loadData(n)));
    [data, shapes] = [places.countries, outlines];
    const seen = data.flatMap((c) => [...c[4], ...c[5]]).map((id) => yearOf(videos[id]))
      .filter((y) => y !== "undated").sort();
    for (let y = Number(seen[0]); y <= Number(seen[seen.length - 1]); y++) years.push(String(y));
    if (!years.includes(upTo)) upTo = null;
    boxes.passedKey.hidden = !data.some((c) => c[5].length);
    count();
    buildBar();
  }

  function count() {
    rows = countryRows(data, videos, upTo).map((r) => ({ ...r, name: nameOf(r.code, r.name) }));
  }

  // --- on the globe ----------------------------------------------------------------

  function sources() {
    return { countries: { type: "geojson", data: shapes } };
  }

  // Over the picture the visited ones keep their colours and the others are darkened; on the
  // drawn map the visited ones are tinted.
  function layers(photo, bare) {
    const on = ["==", ["feature-state", "is"], "visited"];
    return [
      ...(bare ? [{ id: "sea", type: "background", paint: { "background-color": css("--sea") } },
        { id: "ground", type: "fill", source: "countries", paint: { "fill-color": css("--panel") } }] : []),
      { id: "country", type: "fill", source: "countries",
        paint: photo ? { "fill-color": css("--space"), "fill-opacity": ["case", on, 0, 0.55] }
          : { "fill-color": css("--trip"), "fill-opacity": ["case", on, 0.4, 0] } },
      { id: "border", type: "line", source: "countries",
        paint: { "line-color": ["case", on, css("--trip"), css("--muted")],
          "line-width": ["case", on, 1.6, 0.4] } },
      { id: "passed", type: "line", source: "countries", filter: ["in", ["get", "c"], ["literal", passed()]],
        paint: { "line-color": css("--trip"), "line-width": 1.4, "line-dasharray": [2, 2] } },
    ];
  }

  const passed = () => rows.filter((r) => r.is === "passed").map((r) => r.code);

  function paint(map) {
    if (!map || !map.getSource("countries")) return;
    painted = map;
    const is = new Map(rows.map((r) => [r.code, r.is]));
    for (const f of shapes.features) {
      map.setFeatureState({ source: "countries", id: f.id }, { is: is.get(f.properties.c) || "" });
    }
    map.setFilter("passed", ["in", ["get", "c"], ["literal", passed()]]);
  }

  function card(code, name) {
    const r = rows.find((x) => x.code === code);
    const box = elem("div", "place");
    const head = elem("div", "country-head");
    head.append(elem("span", "place-name", r ? r.name : name), elem("span", "side-meta",
      say(!r || !r.is ? "still to go" : r.is === "passed" ? "only passed through" : "visited")));
    box.appendChild(head);
    if (r && r.is) {
      const text = r.is === "passed" ? plural(r.way, "stream on the way", "streams on the way")
        : `${plural(r.n, "stream")}, ${say("{n} hours", { n: Math.round(r.hours) })}`;
      box.appendChild(elem("div", "place-video", text));
      if (r.first) {
        box.appendChild(elem("div", "place-video",
          r.first === r.last ? r.first : say("first {first}, latest {last}", { first: r.first, last: r.last })));
      }
      box.appendChild(streamsLink(r, say("Show its streams")));
    }
    return box;
  }

  function streamsLink(r, text) {
    const a = elem("a", "", text);
    a.href = `index.html?p=${encodeURIComponent(r.code)}`;
    return a;
  }

  // -> the card for the country under a click, or null at sea.
  function click(features) {
    const f = features.find((x) => x.layer.id === "country");
    return f ? card(f.properties.c, f.properties.n) : null;
  }

  // --- the pane and the bar --------------------------------------------------------

  function side() {
    const box = boxes.side;
    box.textContent = "";
    box.scrollTop = 0;
    const seen = rows.filter((r) => r.is === "visited");
    const left = rows.filter((r) => !r.is);
    const head = elem("div");
    const big = elem("div", "big-count");
    big.append(elem("b", "", fmtN(seen.length)),
      elem("span", "side-meta", say("of {n} countries and territories", { n: rows.length })));
    const way = passed().length;
    head.append(elem("h2", "", say("Countries")), big, elem("div", "side-meta",
      say("{n} of the {all} UN members", { n: seen.filter((r) => r.un).length, all: rows.filter((r) => r.un).length }) +
      (way ? ` - ${say("passed through: {n}", { n: way })}` : "")));
    box.appendChild(head);
    const parts = elem("div", "continents");
    for (const c of CONTINENTS) {
      const all = rows.filter((r) => r.continent === c);
      parts.appendChild(partLine(say(c), all.filter((r) => r.is === "visited").length, all.length));
    }
    box.appendChild(parts);
    const order = elem("div", "first-visits");
    order.appendChild(elem("div", "caption", say("In order of the first visit")));
    for (const r of seen.sort((a, b) => (a.first || "9").localeCompare(b.first || "9"))) {
      const a = streamsLink(r, "");
      a.append(elem("span", "side-meta", r.first.slice(0, 4) || "-"), elem("span", "", r.name),
        elem("span", "side-meta", fmtN(r.n)));
      a.title = `${plural(r.n, "stream")}, ${r.first ? say("first {day}", { day: r.first }) : say("first without a date")}`;
      order.appendChild(a);
    }
    // a count that begins years after the archive does is not the whole truth
    const early = Object.values(videos).filter((v) => v.date && yearOf(v) < years[0]).length;
    if (early) order.appendChild(elem("p", "side-meta",
      say("No country is noted yet for the {videos} before {year}.", { videos: plural(early, "video"), year: yearName(years[0]) })));
    box.appendChild(order);
    const togo = elem("details", "togo");
    togo.appendChild(elem("summary", "", say("Show the {n} still to go", { n: left.length })));
    for (const c of CONTINENTS) {
      const names = left.filter((r) => r.continent === c).map((r) => r.name).sort();
      if (!names.length) continue;
      const p = elem("p", "side-meta");
      p.append(elem("b", "", `${say(c)} `), names.join(", "));
      togo.appendChild(p);
    }
    box.appendChild(togo);
  }

  function buildBar() {
    const { bar, play, slider, first, last } = boxes;
    bar.classList.toggle("one-year", years.length < 2);
    first.textContent = years[0] || "";
    last.textContent = years[years.length - 1] || "";
    slider.min = 0;
    slider.max = Math.max(0, years.length - 1);
    slider.addEventListener("input", () => {
      const y = years[slider.value];      // read first: stop() puts the slider back
      stop();
      setYear(y);
    });
    play.addEventListener("click", () => (playing ? stop() : start()));
    label();
  }

  function label() {
    const at = upTo || years[years.length - 1];
    const n = rows.filter((r) => r.is === "visited").length;
    boxes.slider.value = years.indexOf(at);
    boxes.slider.setAttribute("aria-valuetext", at || "");
    boxes.said.textContent = say("{countries} by the end of {year}", { countries: plural(n, "country", "countries"), year: at ? yearName(at) : "" });
    boxes.playText.textContent = say(playing ? "Stop" : "Play the years");
  }

  function setYear(y) {
    upTo = y === years[years.length - 1] ? null : y;     // the last year is everything
    count();
    paint(painted);
    side();
    label();
    onYear(upTo);
  }

  function start() {
    let i = 0;
    playing = setInterval(() => {
      if (++i >= years.length) { stop(); return; }
      setYear(years[i]);
    }, YEAR_MS);
    setYear(years[0]);
  }

  function stop() {
    clearInterval(playing);
    playing = null;
    label();
  }

  return { load, sources, layers, paint, click, side, stop, year: () => upTo };
}
