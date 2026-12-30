// The Countries view of the map page: which countries the streams came from, which are left,
// and the years played one after the other. map.js owns the map and calls in here; nothing is
// loaded before the view is opened. The counting is in wordlib.js, where it is tested.
"use strict";

const SLOW = 3000, FAST = 200;       // milliseconds that a picture of the journey is the newest, at both ends of the slider
const SPEED = 40;         // where it stands at first: one second
const NEXT = 6;           // wanted countries shown at once
const LISTED = 8;         // visited countries before "Show all"
const CONTINENTS = [word("Asia"), word("Europe"), word("Africa"), word("North America"), word("South America"), word("Oceania"), word("Antarctica")];

// -> {load(), sources(), layers(photo), paint(map), click(features), tip(features), page(features), side(), short(), ...}.
// `boxes`: the page's elements this view fills. `onYear` is told when the year changes.
function mountCountries({ videos, boxes, css, year, most: shaded, far, onYear, onPlay }) {
  const nameOf = countryNamer();
  let data = null, shapes = null;     // places.json and countries.geojson
  let told = [0, 0], sure, goal, own, next, of;  // how many streams have a country, of how many; before which day all are checked;
                                      // the goal and the own counts; what is wanted; how many there are, and UN members
  let rows = [];                      // the countries as they stand by the end of `upTo`
  let upTo = year;                    // null: everything, streams without a date included
  let years = [];
  let playing = false, film = null, now = "";       // the journey (journey.js), and the day it is at
  let most = shaded;                  // "Most visited": each country from cold to hot, by its number of streams
  let painted = null;                 // the map the states were set on last
  let ahead = false, asked = "", whole = false, numbersOpen = false;      // the pane: what is left, the field, the whole list, its numbers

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
    rows = countryRows(data, videos, now || upTo).map((r) => ({ ...r, name: nameOf(r.code, r.name) }));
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
        paint: most ? { "fill-color": ["match", ["feature-state", "heat"], ...HEAT.flatMap((_, i) => [i + 1, css(`--heat-${i + 1}`)]), css("--space")],
          "fill-opacity": ["case", on, photo ? 0.8 : 0.9, photo ? 0.55 : 0] }
          : photo ? { "fill-color": css("--space"), "fill-opacity": ["case", on, 0, 0.55] }
          : { "fill-color": css("--trip"), "fill-opacity": ["case", on, 0.4, 0] } },
      { id: "border", type: "line", source: "countries",
        paint: { "line-color": ["case", on, css(most ? "--space" : "--trip"), css("--muted")],
          "line-width": ["case", on, most ? 0.8 : 1.6, 0.4] } },
      { id: "passed", type: "line", source: "countries", filter: ["in", ["get", "c"], ["literal", passed()]],
        paint: { "line-color": css(most ? (photo ? "--on-space" : "--fg") : "--trip"), "line-width": 1.4, "line-dasharray": [2, 2] } },
    ];
  }

  // Where most of the visited countries are: the globe begins there.
  function middle() {
    const seen = new Set(rows.filter((r) => r.is === "visited").map((r) => r.code)), sum = [0, 0];
    for (const f of shapes.features) {
      if (!seen.has(f.properties.c)) continue;
      const lng = f.geometry.coordinates.flat(3)[0] * Math.PI / 180;
      sum[0] += Math.cos(lng);
      sum[1] += Math.sin(lng);
    }
    return [Math.atan2(sum[1], sum[0]) * 180 / Math.PI || 20, 25];
  }

  const passed = () => rows.filter((r) => r.is === "passed").map((r) => r.code);

  const lit = new Map();              // what `painted` knows already: an outline -> its state

  // A new style has forgotten all of it.
  function repaint(map) {
    lit.clear();
    paint(map);
    if (film) film.again();
  }

  function paint(map) {
    if (!map || !map.getSource("countries")) return;
    const by = new Map(rows.map((r) => [r.code, r])), way = passed().join(" ");
    if (painted !== map || !lit.size) lit.clear();
    painted = map;
    for (const f of shapes.features) {
      const r = by.get(f.properties.c), is = r ? r.is : "", heat = r ? heatOf(r.n) : 0, state = `${is} ${heat}`;
      if (lit.get(f.id) === state) continue;           // the journey asks some times a second
      lit.set(f.id, state);
      map.setFeatureState({ source: "countries", id: f.id }, { is, heat });
    }
    if (lit.get("way") !== way) map.setFilter("passed", ["in", ["get", "c"], ["literal", passed()]]);
    lit.set("way", way);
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
    const mine = ownCount(own, now || upTo);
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

  // How many countries, and how many are left: of the goal, else of all there are.
  function counted() {
    const seen = rows.filter((r) => r.is === "visited"), mine = more(seen.length), n = mine ? mine.n : seen.length;
    return { seen, mine, n, left: goal > n ? goal - n : rows.filter((r) => !r.is).length };
  }

  // "41 countries, 59 to go", what a phone shows of the pane while the map has the screen.
  function short() {
    const { n, left } = counted(), line = elem("span");
    line.append(elem("b", "", fmtN(n)), ` ${say(n === 1 ? "country" : "countries")}, ${say("{n} to go", { n: fmtN(left) })}`);
    return [line];
  }

  // The pane has two sides: the visited ones, and with a press on "59 to go" what is left.
  function side() {
    const box = boxes.side, { seen, mine, n, left } = counted();
    const head = elem("div", "land-head"), title = elem("h2", "big-count"), turn = elem("button", "link", ahead ? say("the visited ones") : say("{n} to go", { n: fmtN(left) }));
    title.append(elem("b", "", fmtN(n)), elem("span", "", say(n === 1 ? "country" : "countries")));
    turn.type = "button";
    turn.id = "ahead";
    turn.addEventListener("click", () => { ahead = !ahead; side(); document.getElementById("ahead").focus(); });
    head.append(title, turn);
    box.replaceChildren(head);
    if (mine) {
      const line = elem("div", "side-meta"), text = say("the streamer's own count, {day}", { day: longDay(mine.day) });
      line.append(mine.v ? videoLink(videos[mine.v], mine.t, "", text) : text);
      box.append(line, elem("div", "side-meta", say("{n} of them are found in the streams so far", { n: fmtN(seen.length) })));
    }
    const list = elem("div", "lands"), rest = elem("div", "more");
    box.append(findOne(() => fill(list, rest)), list, rest);
    fill(list, rest);
    if (ahead) box.append(...toGo(goal ? goal - n : 0));
    else box.append(elem("p", "hint", say("Press a country for its page. Drag to turn the globe.")), numbers(seen, n));
  }

  // The field finds a country among all of them, visited or not.
  function findOne(onInput) {
    const label = elem("label", "find-one"), field = elem("input");
    field.type = "search";
    field.placeholder = say("a country");
    field.value = asked;
    field.addEventListener("input", () => { asked = field.value; onInput(); });
    field.addEventListener("keydown", (e) => {
      const first = e.key === "Enter" && !e.isComposing && asked.trim() && boxes.side.querySelector(".lands a");
      if (first) location.href = first.href;
    });
    label.append(elem("span", "", say("Find one")), field);
    return label;
  }

  function fill(list, rest) {
    const pat = fold(asked.trim()), rank = (r) => (r.is === "visited" ? 0 : r.is ? 1 : 2);
    const all = rows.filter((r) => (pat ? fold(`${r.name} ${englishOf(r.code)}`).includes(pat) : !ahead && r.is === "visited"))
      .sort((a, b) => rank(a) - rank(b) || b.n - a.n || a.name.localeCompare(b.name));
    const some = whole || pat ? all : all.slice(0, LISTED);
    list.replaceChildren(...some.map((r) => {
      const a = pageLink(pageOf(r.code), "");
      a.append(elem("span", "", r.name), elem("span", "side-meta", r.is === "visited" ? plural(r.n, "stream") : say(r.is ? "only passed through" : "still to go")));
      if (r.is === "visited") {
        a.title = `${plural(r.n, "stream")}, ${r.first ? say(isFirst(r) ? "first {day}" : "found so far from {day}", { day: longDay(r.first) }) : say("first without a date")}`;
      }
      return a;
    }));
    if (pat && !all.length) list.append(elem("p", "side-meta", say("no country with that name")));
    showMore(rest, all.length - some.length, all.length, () => { whole = true; fill(list, rest); }, say("Show all {n}", { n: fmtN(all.length) }));
  }

  const englishOf = (code) => (data.find((c) => c[0] === code) || [])[1] || "";

  // What else can be counted, closed until somebody asks.
  function numbers(seen, n) {
    const box = elem("details", "numbers"), way = passed().length;
    box.open = numbersOpen;
    box.addEventListener("toggle", () => { numbersOpen = box.open; });
    box.append(elem("summary", "", say("In numbers")));
    if (goal) box.append(elem("div", "side-meta", say("{n} of {goal} countries, the goal", { n: fmtN(n), goal: fmtN(goal) })), goalBar(n, goal));
    box.append(elem("div", "side-meta",
      say("{n} of the {all} UN members", { n: seen.filter((r) => r.un).length, all: of[1] }) +
      (way ? ` - ${say("passed through: {n}", { n: way })}` : "")));
    if (told[0] < told[1]) box.append(elem("div", "side-meta", say("{n} of {all} videos have a country so far", { n: fmtN(told[0]), all: fmtN(told[1]) })));
    // a count that begins years after the archive does is not the whole truth
    const early = Object.values(videos).filter((v) => v.date && yearOf(v) < years[0]).length;
    if (early) box.append(elem("p", "side-meta",
      say("No country is noted yet for the {videos} before {year}.", { videos: plural(early, "video"), year: yearName(years[0]) })));
    const parts = elem("div", "continents");
    for (const c of CONTINENTS) {
      const all = rows.filter((r) => r.continent === c);
      parts.append(partLine(say(c), all.filter((r) => r.is === "visited").length, all.length));
    }
    box.append(parts, pageLink("country.html", say("All countries on one page")));
    return box;
  }

  function toGo(n) {
    const box = elem("div", "togo");
    for (const c of CONTINENTS) {
      const names = rows.filter((r) => !r.is && r.continent === c).sort((a, b) => a.name.localeCompare(b.name));
      if (!names.length) continue;
      const p = elem("p", "side-meta");
      p.append(elem("b", "", `${say(c)} `), ...names.flatMap((r, i) => [i ? ", " : "", pageLink(pageOf(r.code), r.name)]));
      box.append(p);
    }
    return [...(upTo ? [] : whereNext(n)), box];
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
    const { bar, play, slider, speed } = boxes;
    bar.classList.toggle("one-year", years.length < 2);
    slider.min = 0;
    slider.max = Math.max(0, years.length - 1);
    slider.addEventListener("input", () => {
      const y = years[slider.value];      // read first: stop() puts the slider back
      leave();
      setYear(y);
    });
    play.addEventListener("click", () => (playing ? stop() : start()));
    speed.value = localStorage.getItem("journey-speed") || SPEED;
    speed.addEventListener("input", () => {
      localStorage.setItem("journey-speed", speed.value);
      tellSpeed();
      if (film) film.hurry();
    });
    tellSpeed();
    boxes.most.addEventListener("click", () => setMost(!most));
    label();
    legend();
  }

  // The slider goes from SLOW to FAST in equal shares: half of it is not half of the time, or all of the slow
  // speeds would lie in its first third.
  const pace = () => SLOW * (FAST / SLOW) ** (boxes.speed.value / 100);
  const tellSpeed = () => boxes.speed.setAttribute("aria-valuetext", say("{n} seconds a picture", { n: (pace() / 1000).toFixed(1) }));

  function label() {
    const at = now.slice(0, 4) || upTo || years[years.length - 1], seen = rows.filter((r) => r.is === "visited"), n = seen.length;
    boxes.slider.value = years.indexOf(at);
    boxes.slider.setAttribute("aria-valuetext", at || "");
    boxes.at.textContent = at ? yearName(at) : "";
    boxes.bar.classList.toggle("journey", Boolean(playing || now));
    boxes.said.textContent = playing || now ? "" : upTo                       // the card on the map says it
      ? say(more(n) ? "{countries} found by the end of {year}" : "{countries} by the end of {year}", { countries: plural(n, "country", "countries"), year: at ? yearName(at) : "" })
      : say("from country to country, in the order of the streams");
    boxes.play.setAttribute("aria-label", say(playing ? "Stop" : "Play the journey"));
    boxes.play.querySelector("path").setAttribute("d", playing ? "M1.5 1.5h7v7h-7z" : "M2 1l7 4-7 4z");
  }

  function setYear(y) {
    upTo = y === years[years.length - 1] ? null : y;     // the last year is everything
    now = "";
    count();
    paint(painted);
    side();
    label();
    onYear(upTo);
  }

  // One arrival of the journey. The list beside the globe follows with each new country and each new year.
  function arrive({ day, first }) {
    const turned = day.slice(0, 4) !== now.slice(0, 4);
    now = day;
    count();
    paint(painted);
    label();
    if ((turned || first) && !boxes.side.contains(document.activeElement)) side();       // not under somebody's hands
    if (turned || first) onYear(upTo);
  }

  async function start() {
    onPlay();
    playing = true;
    setMost(true);
    label();
    try {
      await loadLater("journey.js");
    } catch (_) { stop(); return; }
    if (!playing) return;                // pressed again before it was there
    if (!film) {
      const stops = arrivalsOf(data, videos), from = upTo ? stops.findIndex((s) => s.day.slice(0, 4) >= upTo) : 0;
      film = journeyOf({ map: painted, box: boxes.arrival, stops, from, shapes, videos, css, pace, photo: boxes.photo, far, nameOf: (code) => rows.find((r) => r.code === code).name,
        onStop: arrive, onEnd: (box) => { playing = false; film = null; setYear(years[years.length - 1]); box.append(saveButton()); } });
    }
    film.play();
  }

  function stop() {
    playing = false;
    if (film) film.pause();
    label();
  }

  // Off the globe with its pictures: another year, or the trips.
  function leave() {
    stop();
    if (film) film.clear();
    film = null;
    boxes.arrival.hidden = true;
    if (!now) return;
    now = "";
    count();
    label();
  }

  // --- "Most visited" --------------------------------------------------------------

  function setMost(on) {
    if (on === most) return;
    most = on;
    legend();
    onYear(upTo);
    if (!painted || !painted.getLayer("country")) return;
    for (const { id, paint: paints } of layers(boxes.photo(), false)) for (const [k, v] of Object.entries(paints)) painted.setPaintProperty(id, k, v);
  }

  function legend() {
    boxes.most.setAttribute("aria-pressed", String(most));
    boxes.legend.classList.toggle("by-heat", most);
    boxes.save.replaceChildren(...(most ? [saveButton()] : []));
    if (!most) { boxes.heat.replaceChildren(); return; }
    const bar = elem("div", "heat-bar");
    bar.append(...HEAT.map((from, i) => {
      const part = elem("span", "", i === HEAT.length - 1 ? `${fmtN(from)}+` : `${fmtN(from)}\u2013${fmtN(HEAT[i + 1] - 1)}`);
      part.prepend(elem("b", `heat-${i + 1}`));
      return part;
    }));
    boxes.heat.replaceChildren(elem("div", "", say("Streams in each country")), bar);
  }

  // How many streams the colours stand for: one that crossed a border counts once.
  const streamsOf = () => new Set(data.flatMap((c) => c[4]).filter((v) => videos[v] && (!upTo || (videos[v].date || "9").slice(0, 4) <= upTo))).size;

  // The whole heatmap as a picture for a chat; what draws it is loaded with the first press.
  function saveButton() {
    const b = elem("button", "", say("Save as a picture"));
    b.type = "button";
    b.addEventListener("click", async () => {
      try { await loadLater("yearpicture.js"); } catch (_) { b.textContent = say("It cannot be drawn here. Try again."); return; }
      const seen = rows.filter((r) => r.is === "visited").sort((x, y) => y.n - x.n);
      savesPicture(b, () => ({ site: document.getElementById("site-title").textContent, year: now.slice(0, 4) || upTo || say("Most visited"), n: seen.length, when: upTo ? yearName(upTo) : "",
        streams: streamsOf(), top: seen.slice(0, 5), shapes, heat: new Map(seen.map((r) => [r.code, heatOf(r.n)])) }), drawMost);
      b.click();
    }, { once: true });
    return b;
  }

  return { load, sources, layers, paint: repaint, most: () => most, setMost, leave, click, tip, page, side, short, middle, stop, year: () => upTo };
}
