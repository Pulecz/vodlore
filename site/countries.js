// The Countries view of the map page: which countries the streams came from, which are left,
// and the years played one after the other. map.js owns the map and calls in here; nothing is
// loaded before the view is opened. The counting is in wordlib.js, where it is tested.
"use strict";

const YEAR_MS = 900;      // one year of "Play the years"
const NEXT = 6;           // wanted countries shown at once
const CONTINENTS = [word("Asia"), word("Europe"), word("Africa"), word("North America"), word("South America"), word("Oceania"), word("Antarctica")];

// -> {load(), sources(), layers(photo), paint(map), click(features), tip(features), page(features), side(), ...}.
// `boxes`: the page's elements this view fills. `onYear` is told when the year changes.
function mountCountries({ videos, boxes, css, year, onYear }) {
  const nameOf = countryNamer(), longDay = (d) => dayWords(d, { day: "numeric", month: "long", year: "numeric" });
  let data = null, shapes = null;     // places.json and countries.geojson
  let told = [0, 0], sure, goal, own, next, of;  // how many streams have a country, of how many; before which day all are checked;
                                      // the goal and the own counts; what is wanted; how many there are, and UN members
  let rows = [];                      // the countries as they stand by the end of `upTo`
  let upTo = year;                    // null: everything, streams without a date included
  let years = [];
  let playing = null;
  let painted = null;                 // the map the states were set on last

  async function load() {
    if (data) return;
    const [places, outlines] = await Promise.all(["places.json", "countries.geojson"].map(
      (n) => loadData(n)));
    [data, shapes, told, sure, goal, own, next, of] = [places.countries, outlines, places.told || told, places.sure, places.goal, places.own, places.next || [], places.of];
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

  // The lines of a tooltip, null at sea.
  function tip(features) {
    const f = features.find((x) => x.layer.id === "country");
    if (!f) return null;
    const r = rows.find((x) => x.code === f.properties.c);
    if (!r) return [f.properties.n];                     // nobody goes there, or it is no country
    if (!r.is) return [r.name, say("still to go")];
    if (r.is === "passed") return [r.name, say("only passed through"), plural(r.way, "stream on the way", "streams on the way")];
    return [r.name, plural(r.n, "stream"), plural(Math.round(r.hours), "hour"), !r.first ? "" : r.first === r.last ? longDay(r.first)
      : say(isFirst(r) ? "first on {first}, last on {last}" : "found so far: {first} to {last}", { first: longDay(r.first), last: longDay(r.last) })];
  }

  const page = (features) => {
    const f = features.find((x) => x.layer.id === "country");
    return f && f.properties.c ? pageOf(f.properties.c) : "";
  };

  function card(code, name) {
    const r = rows.find((x) => x.code === code);
    const box = elem("div", "place");
    const head = elem("div", "country-head");
    head.append(elem("span", "place-name", r ? r.name : name), elem("span", "side-meta",
      !r ? "" : say(!r.is ? "still to go" : r.is === "passed" ? "only passed through" : "visited")));
    box.appendChild(head);
    if (r && r.is) {
      const text = r.is === "passed" ? plural(r.way, "stream on the way", "streams on the way")
        : `${plural(r.n, "stream")}, ${plural(Math.round(r.hours), "hour")}`;
      box.appendChild(elem("div", "place-video", text));
      if (r.first) {
        box.appendChild(elem("div", "place-video",
          r.first === r.last ? r.first : say(isFirst(r) ? "first {first}, latest {last}" : "found so far: {first} to {last}", { first: r.first, last: r.last })));
      }
    }
    const links = elem("div", "card-foot");
    if (code) links.append(pageLink(pageOf(code), say("All about {name}", { name: r ? r.name : name })));
    if (r && r.is) links.append(streamsLink(r, say("Show its streams")));
    box.appendChild(links);
    return box;
  }

  // Whether the oldest stream found in a country is the first one: every stream before it was checked (D-159).
  const isFirst = (r) => sure === null || Boolean(sure && r.first && r.first < sure);

  // The streamer's own count where it is higher than what was found: they know better (D-163).
  function more(found) {
    const mine = ownCount(own, upTo);
    return mine && mine.n > found ? mine : null;
  }

  const pageOf = (code) => `country.html?c=${encodeURIComponent(code)}`;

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
    const big = elem("div", "big-count"), mine = more(seen.length);
    big.append(elem("b", "", fmtN(mine ? mine.n : seen.length)), elem("span", "side-meta", goal ? say("of {n} countries, the goal", { n: fmtN(goal) }) : say("of {n} countries and territories", { n: of[0] })));
    const way = passed().length;
    const title = elem("div", "side-head");
    title.append(elem("h2", "", say("Countries")), pageLink("country.html", say("Find a country")));
    head.append(title, big);
    if (goal) head.append(goalBar(mine ? mine.n : seen.length, goal));
    if (mine) {
      const line = elem("div", "side-meta"), text = say("the streamer's own count, {day}", { day: mine.day });
      line.append(mine.v ? videoLink(videos[mine.v], mine.t, "", text) : text);
      head.append(line, elem("div", "side-meta", say("{n} of them are found in the streams so far", { n: fmtN(seen.length) })));
    }
    head.append(elem("div", "side-meta",
      say("{n} of the {all} UN members", { n: seen.filter((r) => r.un).length, all: of[1] }) +
      (way ? ` - ${say("passed through: {n}", { n: way })}` : "")));
    if (told[0] < told[1]) head.append(elem("div", "side-meta", say("{n} of {all} videos have a country so far", { n: fmtN(told[0]), all: fmtN(told[1]) })));
    box.appendChild(head);
    if (!upTo) box.append(...whereNext(goal ? goal - (mine ? mine.n : seen.length) : 0));
    const parts = elem("div", "continents");
    for (const c of CONTINENTS) {
      const all = rows.filter((r) => r.continent === c);
      parts.appendChild(partLine(say(c), all.filter((r) => r.is === "visited").length, all.length));
    }
    box.appendChild(parts);
    const order = elem("div", "first-visits");
    order.appendChild(elem("div", "caption", say(seen.every(isFirst) ? "In order of the first visit" : "In order of the oldest stream found so far")));
    for (const r of seen.sort((a, b) => (a.first || "9").localeCompare(b.first || "9"))) {
      const a = pageLink(pageOf(r.code), "");
      a.append(elem("span", "side-meta", r.first.slice(0, 4) || "-"), elem("span", "", r.name),
        elem("span", "side-meta", fmtN(r.n)));
      a.title = `${plural(r.n, "stream")}, ${r.first ? say(isFirst(r) ? "first {day}" : "found so far from {day}", { day: r.first }) : say("first without a date")}`;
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
      const names = left.filter((r) => r.continent === c).sort((a, b) => a.name.localeCompare(b.name));
      if (!names.length) continue;
      const p = elem("p", "side-meta");
      p.append(elem("b", "", `${say(c)} `), ...names.flatMap((r, n) => [n ? ", " : "", pageLink(pageOf(r.code), r.name)]));
      togo.appendChild(p);
    }
    box.appendChild(togo);
  }

  // What is left of the way to the goal, the most wanted first; nothing where there is neither (T-126).
  function whereNext(left) {
    const wanted = next.map((w) => [w, rows.find((r) => r.code === w.c)]).filter(([, r]) => r);
    if (left <= 0 && !wanted.length) return [];
    const box = elem("section", "where-next"), head = elem("div", "side-head"), list = elem("ul"), more = elem("div");
    head.append(elem("h2", "", say("Where next?")), elem("span", "side-meta", [left > 0 ? say("{n} to go", { n: fmtN(left) }) : "", wanted.length ? say("the most wanted first") : ""].filter(Boolean).join(", ")));
    box.append(head);
    const show = (n) => {
      list.replaceChildren(...wanted.slice(0, n).map(([w, r]) => {
        const li = elem("li");
        li.append(pageLink(pageOf(r.code), r.name), elem("span", "side-meta", wantedWords(w)));
        return li;
      }));
      showMore(more, wanted.length - n, NEXT, () => show(n + NEXT));
    };
    if (wanted.length) {
      show(NEXT);
      box.append(list, more);
    }
    return [box];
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
    boxes.said.textContent = say(more(n) ? "{countries} found by the end of {year}" : "{countries} by the end of {year}", { countries: plural(n, "country", "countries"), year: at ? yearName(at) : "" });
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

  return { load, sources, layers, paint, click, tip, page, side, stop, year: () => upTo };
}
