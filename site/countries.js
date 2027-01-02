// The Countries view of the map page: which countries the streams came from, all of them or those of one
// year, which are left, and the journey from one to the next. map.js owns the map and calls in here; nothing is
// loaded before the view is opened. The counting is in wordlib.js, where it is tested.
"use strict";

const NEXT = 6;           // wanted countries shown at once
const LISTED = 8;         // visited countries before "Show all"
const ORDERS = [["", word("Most streams"), "few", word("Fewest streams")], ["east", word("East to west"), "west", word("West to east")],
  ["last", word("Last visited"), "long-ago", word("Longest ago")], ["name", word("A to Z"), "name-back", word("Z to A")]];
const SEEN = [ORDERS[0], ["seen", word("Most seen"), "unseen", word("Least seen")], ...ORDERS.slice(1)];      // the orders of the list under "Really seen"
const RIDE_NAMES = { plane: word("By plane"), train: word("By train"), bus: word("By bus"), car: word("By car or taxi"), scooter: word("By scooter or motorbike"), bike: word("By bike"), boat: word("By boat") };
const AROUND_KM = 40075;
const TOLD = 3;           // streams of a town on its card
const CONTINENTS = [word("Asia"), word("Europe"), word("Africa"), word("North America"), word("South America"), word("Oceania"), word("Antarctica")];

// -> {load(), sources(), layers(photo), paint(map), click(features), tip(features), page(features), side(), short(), ...}.
// `boxes`: the page's elements this view fills. `onYear` is told when the year or the order of the list changes.
function mountCountries({ videos, meta, boxes, player, css, year, by, near: pedantic, went: wanted, order, far, onYear, onPlay }) {
  const nameOf = countryNamer();
  let data = null, shapes = null;     // places.json and countries.geojson
  let told = [0, 0], sure, goal, own, next, of;  // how many streams have a country, of how many; before which day all are checked;
                                      // the goal and the own counts; what is wanted; how many there are, and UN members
  let rows = [];                      // the countries as they stand, `is` can be "other" when one year is shown: only in other years
  let only = year;                    // the year that is shown (D-247); null: everything, streams without a date included
  let before = new Set(), other = new Set();      // of that year: the countries visited before it, and in any other year
  let towns = [];
  let lonOf = null;                   // where a country stands from east to west (D-257)
  let years = [];
  let now = "";                       // the day the journey is at (journey.js)
  let most = by === "streams";        // "Most visited": each country from cold to hot, by its number of streams
  let drawn = by === "marker";        // "Really seen": a black and white world, painted only where the streamer was (marker.js)
  let marker = null, paintLand = null;      // marker.json, and what makes the shapes
  let dotted = null, inked = null;    // which towns and which land the map shows now
  let travel = null;                  // the flights and rides (travel.js), once somebody asked for them
  let painted = null;                 // the map the states were set on last
  let ahead = false, asked = "", whole = false, numbersOpen = false;      // the pane: what is left, the field, the whole list, its numbers

  async function load() {
    if (data) return;
    const [places, outlines] = await Promise.all(["places.json", "countries.geojson"].map(
      (n) => loadData(n)));
    [data, shapes, told, sure, goal, own, next, of, towns] = [places.countries, outlines, places.told || told, places.sure, places.goal, places.own, places.next || [], places.of, places.towns || []];
    const seen = data.flatMap((c) => [...c[4], ...c[5]]).map((id) => yearOf(videos[id]))
      .filter((y) => y !== "undated").sort();
    for (let y = Number(seen[0]); y <= Number(seen[seen.length - 1]); y++) years.push(String(y));
    if (!years.includes(only)) only = null;
    if (drawn) await loadMarker();
    const first = wanted.filter((kind) => (meta.travel || {})[kind]);
    if (first.length) await loadTravel(first);
    lonOf = eastward(places).lonOf;
    boxes.passedKey.hidden = !data.some((c) => c[5].length);
    others();
    count();
    buildBar();
  }

  function count() {
    rows = countryRows(data, videos, now || only, only).map((r) => ({ ...r, name: nameOf(r.code, r.name),
      is: r.is || (only && other.has(r.code) ? "other" : ""), fresh: Boolean(only) && r.is === "visited" && !before.has(r.code) }));
  }

  function others() {
    const been = (from, to) => ((to && to < years[0]) || (from && from > years[years.length - 1]) ? [] : countryRows(data, videos, to, from).filter((r) => r.is === "visited").map((r) => r.code));
    before = new Set(only ? been(null, String(only - 1)) : []);
    other = new Set(only ? [...before, ...been(String(Number(only) + 1), null)] : []);
  }

  async function loadMarker() {
    if (marker) return;
    const [found] = await Promise.all([loadData("marker.json"), loadLater("marker.js")]);
    marker = found;
    paintLand = mountMarker(shapes);
  }

  // --- on the globe ----------------------------------------------------------------

  function sources() {
    dotted = inked = null;
    const none = () => ({ type: "geojson", data: { type: "FeatureCollection", features: [] } });
    return { countries: { type: "geojson", data: shapes }, town: none(), marker: none() };
  }

  // Over the picture the visited ones keep their colours and the others are darkened; on the
  // drawn map the visited ones are tinted.
  function layers(photo, bare) {
    const fine = drawn && !pedantic ? 0.5 : 1;            // the dots do not cover what the wide marker paints
    const on = ["==", ["feature-state", "is"], "visited"], fresh = ["==", ["feature-state", "fresh"], true];
    return [
      ...(bare ? [{ id: "sea", type: "background", paint: { "background-color": css("--sea") } },
        { id: "ground", type: "fill", source: "countries", paint: { "fill-color": css("--panel") } }] : []),
      { id: "country", type: "fill", source: "countries",
        paint: drawn ? { "fill-color": css(photo ? "--space" : "--muted"), "fill-opacity": ["case", on, 0, photo ? 0.62 : 0.3] }
          : most ? { "fill-color": ["match", ["feature-state", "heat"], ...HEAT.flatMap((_, i) => [i + 1, css(`--heat-${i + 1}`)]), css("--space")],
          "fill-opacity": ["case", on, photo ? 0.8 : 0.9, photo ? 0.55 : 0] }
          : photo ? { "fill-color": ["case", fresh, css("--trip"), css("--space")], "fill-opacity": ["case", fresh, 0.35, on, 0, 0.55] }
          : { "fill-color": css("--trip"), "fill-opacity": ["case", fresh, 0.7, on, 0.4, 0] } },
      { id: "marker", type: "fill", source: "marker", paint: { "fill-color": css("--trip"), "fill-opacity": drawn ? 0.72 : 0, "fill-antialias": false } },
      { id: "border", type: "line", source: "countries",
        paint: { "line-color": ["case", on, css(drawn ? (photo ? "--on-space" : "--fg") : most ? "--space" : "--trip"), css("--muted")],
          "line-width": ["case", on, most || drawn ? 0.8 : 1.6, 0.4] } },
      { id: "passed", type: "line", source: "countries", filter: ["in", ["get", "c"], ["literal", passed()]],
        paint: { "line-color": css(most ? (photo ? "--on-space" : "--fg") : "--trip"), "line-width": 1.4, "line-dasharray": [2, 2] } },
      // every town that somebody wrote down; from far away small, so that Europe is no heap
      { id: "town", type: "circle", source: "town", layout: { "circle-sort-key": ["get", "n"] },
        paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 1, ["*", fine, ["get", "small"]], 6, ["*", 2.4 * fine, ["get", "small"]]],
          "circle-color": css(photo ? "--on-space" : "--fg"), "circle-stroke-color": css(photo ? "--space" : "--panel"),
          "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 1, 0.6 * fine, 5, 1.6 * fine] } },
      { id: "town-name", type: "symbol", source: "town", minzoom: 3.4,
        layout: { "text-field": ["get", "name"], "text-font": ["Noto Sans Medium"], "text-size": 12, "symbol-sort-key": ["-", ["get", "n"]],
          "text-variable-anchor": ["left", "right", "top", "bottom"], "text-radial-offset": 0.8 },
        paint: { "text-color": css(photo ? "--on-space" : "--fg"), "text-halo-color": css(photo ? "--space" : "--panel"), "text-halo-width": 1.4 } },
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
  }

  function paint(map) {
    if (!map || !map.getSource("countries")) return;
    const by = new Map(rows.map((r) => [r.code, r])), way = passed().join(" ");
    if (painted !== map || !lit.size) lit.clear();
    painted = map;
    for (const f of shapes.features) {
      const r = by.get(f.properties.c), is = r ? r.is : "", fresh = Boolean(r && r.fresh), heat = r ? heatOf(r.n) : 0, state = `${is} ${fresh} ${heat}`;
      if (lit.get(f.id) === state) continue;           // the journey asks some times a second
      lit.set(f.id, state);
      map.setFeatureState({ source: "countries", id: f.id }, { is, fresh, heat });
    }
    dot(map);
    ride();
    if (lit.get("way") !== way) map.setFilter("passed", ["in", ["get", "c"], ["literal", passed()]]);
    lit.set("way", way);
  }

  // --- the towns and the marker ------------------------------------------------------

  const shows = (day) => (!only && !now) || inDays(day, only, now || only);
  const streamsIn = (town) => town[4].filter((id) => videos[id] && shows(videos[id].date || ""));

  // Both follow the year and the journey; what stands there already is not sent again.
  function dot(map) {
    const some = towns.map((t, i) => [t, i, streamsIn(t).length]).filter(([, , n]) => n), which = `${some.length} ${only} ${some.reduce((all, [, i, n]) => all + n * (i + 1), 0)}`;
    if (which !== dotted) {
      dotted = which;
      map.getSource("town").setData({ type: "FeatureCollection", features: some.map(([[, name, lat, lon], i, n]) => (
        { type: "Feature", properties: { i, n, name, small: Math.min(4.2, 1.5 + 0.9 * Math.log10(n)) }, geometry: { type: "Point", coordinates: [lon, lat] } })) });
      boxes.townKey.hidden = !some.length;
    }
    const ink = drawn && marker ? `${which} ${pedantic} ${now}` : "";
    if (ink === inked) return;
    inked = ink;
    map.getSource("marker").setData(ink ? paintLand(inkOf(some), marker.km[pedantic ? 0 : 1]) : { type: "FeatureCollection", features: [] });
  }

  // Where the marker was, by country: the towns, and generously the ways by land, too.
  function inkOf(some) {
    const out = {}, put = (code, lon, lat) => { (out[code] = out[code] || new Map()).set(`${lon} ${lat}`, [lon, lat]); };
    for (const [[code, , lat, lon]] of some) put(code, lon, lat);
    if (!pedantic) for (const [code, points] of Object.entries(marker.marks)) for (const [lon, lat, day] of points) if (shows(day)) put(code, lon, lat);
    return Object.fromEntries(Object.entries(out).map(([code, points]) => [code, [...points.values()]]));
  }

  // How much of a country was really seen, as people say it; the numbers are of all years.
  const partOf = (code) => (drawn && marker && !only && marker.seen[code] ? marker.seen[code][pedantic ? 0 : 1] : null);

  function townCard(i) {
    const [code, name] = towns[i], on = streamsIn(towns[i]).sort((a, b) => (videos[b].date || "").localeCompare(videos[a].date || "") || b - a);
    const box = elem("div", "place"), head = elem("div", "country-head"), list = elem("ul", "town-streams"), links = elem("div", "card-foot"), all = elem("a", "", say("Show its streams"));
    const land = nameOf(code, englishOf(code));
    head.append(elem("span", "place-name", name), elem("span", "side-meta", `${land}, ${plural(on.length, "stream")}`));
    list.append(...on.slice(0, TOLD).map((id) => { const li = elem("li"); li.append(videoLink(videos[id], 0, "", streamName(videos[id]).name || say("(no title)")), elem("span", "side-meta", videos[id].date || "")); return li; }));
    all.href = `index.html?${new URLSearchParams({ t: `${code}-${name}`, ...(only && { y: only }) })}`;
    links.append(iconed(all, "film"), iconed(pageLink(pageOf(code), say("All about {name}", { name: land })), "flag"));
    box.append(head, list, links);
    return box;
  }

  // The lines of a tooltip, null at sea.
  // --- "Travelled by" ---------------------------------------------------------------

  async function loadTravel(kinds) {
    if (!travel) {
      const [found] = await Promise.all([loadData("travel.json"), loadLater("travel.js")]);
      travel = mountTravel({ data: found, videos, css, photo: boxes.photo, shows });
    }
    for (const kind of kinds) if (!travel.on.delete(kind)) travel.on.add(kind);
  }

  let rode = null;                    // what the map shows of it now
  function ride() {
    if (!travel || !painted) return;
    const which = `${only} ${now} ${[...travel.on]} ${boxes.photo()} ${document.documentElement.dataset.theme}`;
    if (which === rode && painted.getSource("bows")) return;
    rode = which;
    travel.draw(painted);
  }

  // A switch for each kind, above the list of the countries; how often it was, in the chosen year, stands below them.
  function wentBox() {
    const kinds = Object.keys(meta.travel || {}), box = elem("div", "went");
    if (!kinds.length) return "";
    const draw = (told) => {
      const row = elem("div", "went-row"), name = elem("div", "side-meta", say("Travelled by")), line = elem("p", "side-meta", told || wentSaid());
      name.id = "went-name";
      row.setAttribute("role", "group");
      row.setAttribute("aria-labelledby", "went-name");
      line.setAttribute("role", "status");
      for (const kind of kinds) {
        const b = iconed(elem("button"), kind);
        b.type = "button";
        b.dataset.kind = kind;
        b.title = say(RIDE_NAMES[kind]);
        b.setAttribute("aria-label", say(RIDE_NAMES[kind]));
        b.setAttribute("aria-pressed", String(Boolean(travel && travel.on.has(kind))));
        b.addEventListener("click", async () => {
          let bad = "";
          try { await loadTravel([kind]); } catch (e) { bad = say("Not loaded: {what}", { what: e.message }); }
          draw(bad);
          ride();
          onYear(only);
          box.querySelector(`[data-kind="${kind}"]`).focus();
        });
        row.append(b);
      }
      box.replaceChildren(name, row, line);
    };
    draw();
    return box;
  }

  function wentSaid() {
    if (!travel || !travel.on.size) return "";
    const some = [...travel.on].filter((kind) => kind !== "plane").map((kind) => `${say(RIDE_NAMES[kind])}: ${plural(travel.count(kind), "stream")}`), n = travel.count("plane");
    if (travel.on.has("plane")) some.unshift(`${plural(n, "flight")}${n ? `, ${say("{n} times around the globe", { n: fmtN(Number((travel.km() / AROUND_KM).toFixed(1))) })}` : ""}`);
    return `${some.join(". ")}.`;
  }

  const rides = (map) => (travel ? travel.layers(map) : []);
  const ofTravel = (features, what) => { const f = travel && features.find((x) => x.layer.id === "bow" || x.layer.id.startsWith("ride-")); return f ? travel[what](f) : null; };

  function tip(features) {
    const ridden = ofTravel(features, "tip");
    if (ridden) return ridden;
    const at = features.find((x) => x.layer.id === "town");
    if (at) {
      const days = streamsIn(towns[at.properties.i]).map((id) => videos[id].date || "").filter(Boolean).sort();
      return [at.properties.name, nameOf(towns[at.properties.i][0], englishOf(towns[at.properties.i][0])), plural(at.properties.n, "stream"), days.length ? spanOf(days[0], days[days.length - 1]) : ""];
    }
    const f = features.find((x) => x.layer.id === "country");
    if (!f) return null;
    const r = rows.find((x) => x.code === f.properties.c);
    if (!r) return [f.properties.n];                     // nobody goes there, or it is no country
    if (!r.is) return [r.name, say("still to go")];
    if (r.is === "other") return [r.name, say("not this year")];
    if (r.is === "passed") return [r.name, say("only passed through"), plural(r.way, "stream on the way", "streams on the way")];
    const part = partOf(r.code);
    return [r.name, ...(part === null ? [] : [say("{part} of it really seen", { part: inPercent(part) })]), plural(r.n, "stream"), plural(Math.round(r.hours), "hour"), ...(r.fresh ? [say("for the first time")] : []), !r.first ? "" : only ? spanOf(r.first, r.last) : r.first === r.last ? longDay(r.first)
      : say(isFirst(r) ? "first on {first}, last on {last}" : "found so far: {first} to {last}", { first: longDay(r.first), last: longDay(r.last) })];
  }

  const spanOf = (first, last) => (first === last ? longDay(first) : dateSpan(first, last));

  const page = (features) => {
    if (features.some((x) => x.layer.id !== "country")) return "";          // a town opens its card, with the mouse, too
    const f = features.find((x) => x.layer.id === "country");
    return f && f.properties.c ? pageOf(f.properties.c) : "";
  };

  function card(code, name) {
    const r = rows.find((x) => x.code === code);
    const box = elem("div", "place");
    const head = elem("div", "country-head");
    head.append(elem("span", "place-name", r ? r.name : name), elem("span", "side-meta",
      !r ? "" : say(!r.is ? "still to go" : r.is === "other" ? "not this year" : r.is === "passed" ? "only passed through" : r.fresh ? "for the first time" : "visited")));
    box.appendChild(head);
    if (r && r.is && r.is !== "other") {
      const text = r.is === "passed" ? plural(r.way, "stream on the way", "streams on the way")
        : `${plural(r.n, "stream")}, ${plural(Math.round(r.hours), "hour")}`;
      box.appendChild(elem("div", "place-video", text));
      if (r.first) {
        box.appendChild(elem("div", "place-video",
          only ? spanOf(r.first, r.last) : r.first === r.last ? r.first : say(isFirst(r) ? "first {first}, latest {last}" : "found so far: {first} to {last}", { first: r.first, last: r.last })));
      }
    }
    const links = elem("div", "card-foot");
    if (code) links.append(iconed(pageLink(pageOf(code), say("All about {name}", { name: r ? r.name : name })), "flag"));
    if (r && r.is && r.is !== "other") links.append(iconed(streamsLink(r, say("Show its streams")), "film"));
    box.appendChild(links);
    return box;
  }

  // Whether the oldest stream found in a country is the first one: every stream before it was checked (D-159).
  const isFirst = (r) => sure === null || Boolean(sure && r.first && r.first < sure);

  // The streamer's own count where it is higher than what was found: they know better (D-163).
  function more(found) {
    const mine = only ? null : ownCount(own, now);
    return mine && mine.n > found ? mine : null;
  }

  const pageOf = (code) => `country.html?c=${encodeURIComponent(code)}`;

  function streamsLink(r, text) {
    const a = elem("a", "", text);
    a.href = `index.html?${new URLSearchParams({ p: r.code, ...(only && { y: only }) })}`;
    return a;
  }

  // -> the card for the town or the country under a click, or null at sea.
  function click(features) {
    const ridden = ofTravel(features, "card");
    if (ridden) return ridden;
    const at = features.find((x) => x.layer.id === "town");
    if (at) return townCard(at.properties.i);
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
    line.append(elem("b", "", fmtN(n)), ` ${say(n === 1 ? "country" : "countries")}${only ? "" : `, ${say("{n} to go", { n: fmtN(left) })}`}`);
    return [line];
  }

  // "11 of them new", of the year that is shown.
  function newOnes() {
    const n = rows.filter((r) => r.is === "visited").length, fresh = rows.filter((r) => r.fresh).length;
    return !fresh ? "" : say(fresh === n ? "all of them new" : fresh === 1 ? "one of them new" : "{n} of them new", { n: fresh });
  }

  // One year has one side: its countries, and the way to its page.
  function sideOfYear() {
    const n = rows.filter((r) => r.is === "visited").length, head = elem("div", "land-head"), title = elem("h2", "big-count"), list = elem("div", "lands"), rest = elem("div", "more");
    title.append(elem("b", "", fmtN(n)), elem("span", "", say(n === 1 ? "country in {year}" : "countries in {year}", { year: yearName(only) })));
    head.append(title, pageLink(`year.html?y=${only}`, say("The whole year")));
    boxes.side.replaceChildren(head, elem("div", "side-meta", newOnes()), findOne(() => fill(list, rest)), orders(list, rest), wentBox(), list, rest, elem("p", "hint", say("Press a country for its page. Drag to turn the globe.")));
    fill(list, rest);
  }

  // The pane has two sides: the visited ones, and with a press on "59 to go" what is left.
  function side() {
    if (only) { sideOfYear(); return; }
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
    box.append(findOne(() => fill(list, rest)), ...(ahead ? [] : [orders(list, rest), wentBox()]), list, rest);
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

  function orders(list, rest) {
    const box = elem("div", "orders");
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", say("Order"));
    order = orderButtons(box, drawn && !only ? SEEN : ORDERS, order || "", (o) => { order = o; fill(list, rest); onYear(only); });
    return box;
  }

  // What has no place or no day stands at the end either way.
  function inOrder(a, b) {
    const turn = ["few", "unseen", "west", "long-ago", "name-back"].includes(order) ? -1 : 1;
    const by = (x, y) => (x === null || x === "") - (y === null || y === "") || turn * ((y > x) - (y < x));
    return (order === "east" || order === "west" ? by(lonOf(a.code), lonOf(b.code)) : order === "last" || order === "long-ago" ? by(a.last, b.last)
      : order === "name" || order === "name-back" ? turn * a.name.localeCompare(b.name) : order === "seen" || order === "unseen" ? by(partOf(a.code), partOf(b.code)) : by(a.n, b.n)) || a.name.localeCompare(b.name);
  }

  function fill(list, rest) {
    const pat = fold(asked.trim()), rank = (r) => (r.is === "visited" ? 0 : r.is ? 1 : 2), new_ = () => { const b = elem("b", "key-fresh"); b.title = say("for the first time"); return b; };
    const all = rows.filter((r) => (pat ? fold(`${r.name} ${englishOf(r.code)}`).includes(pat) : (only || !ahead) && r.is === "visited"))
      .sort((a, b) => rank(a) - rank(b) || inOrder(a, b));
    const some = whole || pat ? all : all.slice(0, LISTED);
    list.replaceChildren(...some.map((r) => {
      const a = pageLink(pageOf(r.code), "");
      a.append(elem("span", "", r.name), elem("span", "side-meta", r.is === "visited" ? (partOf(r.code) === null ? plural(r.n, "stream") : inPercent(partOf(r.code))) : say(r.is === "other" ? "not this year" : r.is ? "only passed through" : "still to go")));
      if (r.fresh) a.firstChild.append(" ", new_());
      if (r.is === "visited" && only) a.title = `${plural(r.n, "stream")}, ${plural(Math.round(r.hours), "hour")}, ${spanOf(r.first, r.last)}`;
      else if (r.is === "visited") {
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
    box.append(parts, iconed(pageLink("country.html", say("All countries on one page")), "list"));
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
    return [...whereNext(n), box];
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
    const { bar, pick } = boxes;
    bar.classList.toggle("one-year", years.length < 2);
    pick.replaceChildren(...[null, ...[...years].reverse()].map((y) => new Option(y ? yearName(y) : say("All years"), y || "")));
    pick.addEventListener("change", () => {
      const y = pick.value || null;       // read first: leave() puts the field back
      player.leave();
      setYear(y);
      if (painted && painted.getZoom() > far() + 0.5) painted.easeTo({ zoom: far(), duration: matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 900 });
    });
    for (const b of boxes.stops.children) b.addEventListener("click", () => {
      localStorage.setItem("journey-stops", b.dataset.to);
      tellStops();
      if (now) { player.leave(); setYear(only); }        // the next press plays it the other way
    });
    boxes.stops.parentElement.hidden = !towns.length;
    tellStops();
    for (const b of boxes.colours.children) b.addEventListener("click", () => setColours(b.dataset.to));
    label();
    legend();
  }

  // Whether a year goes from town to town, or only from country to country.
  const byTown = () => localStorage.getItem("journey-stops") !== "countries";
  const tellStops = () => { for (const b of boxes.stops.children) b.setAttribute("aria-pressed", String((b.dataset.to === "towns") === byTown())); };

  function label() {
    boxes.pick.value = only || "";
  }

  function setYear(y) {
    only = y;
    now = "";
    others();
    count();
    paint(painted);
    side();
    label();
    legend();
    onYear(only);
  }

  // One arrival of the journey. The list beside the globe follows with each new country and each new year.
  function arrive({ day, first, arrives }) {
    const turned = day.slice(0, 4) !== now.slice(0, 4);
    now = day;
    count();
    paint(painted);
    label();
    if ((turned || first || (only && arrives)) && !boxes.side.contains(document.activeElement)) side();       // not under somebody's hands
    if (turned || first || (only && arrives)) onYear(only);
  }

  // What the panel plays while the countries are open.
  const journey = { does: word("Play the journey"), files: ["journey.js"],
    onStart() {
      onPlay();
      if (!only && !drawn) setColours("streams");            // of one year the picture of the earth tells more than the colours
    },
    make({ pace, onEnd }) {
      const near = Boolean(only) && towns.length > 0 && byTown(), stops = arrivalsOf(data, videos, only, only).map((s) => ({ ...s, towns: near ? townsOf(s, towns, videos) : [] }));
      return journeyOf({ map: painted, box: boxes.arrival, stops, near, year: only, shapes, videos, css, pace, photo: boxes.photo, far, nameOf: (code) => rows.find((r) => r.code === code).name, onStop: arrive, onEnd });
    },
    onEnd(box) { setYear(only); box.append(saveButton()); },
    onLeave: leave };

  // Off the globe with what the journey coloured: another year, or the trips.
  function leave() {
    if (!now) return;
    now = "";
    count();
    label();
  }

  // --- "Most visited" and "Really seen" ----------------------------------------------

  const colours = () => (drawn ? "marker" : most ? "streams" : "visited");
  const grey = () => (drawn ? -1 : 0);

  async function setColours(to) {
    if (to === colours()) return;
    if (to === "marker") {
      try { await loadMarker(); } catch (e) { boxes.heat.replaceChildren(elem("p", "side-meta", say("Not loaded: {what}", { what: e.message }))); return; }
    }
    most = to === "streams";
    drawn = to === "marker";
    side();
    legend();
    onYear(only);
    if (!painted || !painted.getLayer("country")) return;
    if (painted.getLayer("photo")) painted.setPaintProperty("photo", "raster-saturation", grey());
    recolour();
  }

  function recolour() {
    for (const { id, paint: paints } of layers(boxes.photo(), false)) for (const [k, v] of Object.entries(paints)) painted.setPaintProperty(id, k, v);
    dot(painted);
  }

  function setNear(on) {
    pedantic = on;
    side();
    legend();
    onYear(only);
    if (painted && painted.getLayer("marker")) recolour();
    boxes.heat.querySelector(`[data-to="${on ? 1 : 0}"]`).focus();
  }

  // How wide the marker is, what it paints, and how little that is.
  function inkLegend() {
    const n = marker.km[pedantic ? 0 : 1], box = elem("div", "switch"), [km2, of2] = marker.all[pedantic ? 0 : 1];
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", say("how wide the marker is"));
    box.append(...[[0, word("Generous")], [1, word("Pedantic")]].map(([to, text]) => {
      const b = elem("button", "", say(text));
      b.type = "button";
      b.dataset.to = to;
      b.setAttribute("aria-pressed", String(Boolean(to) === Boolean(pedantic)));
      b.addEventListener("click", () => setNear(Boolean(to)));
      return b;
    }));
    return [box, elem("p", "", say(pedantic ? "{n} km around every town." : "{n} km around every town and stop, and along the ways between them, up to {far} km. Nobody recorded where the longer ones went.", { n, far: 2 * n })),
      ...(only || !of2 ? [] : [elem("p", "", say("{km} of {all} km\u00b2 of these countries: {part}.", { km: fmtN(km2), all: fmtN(of2), part: inPercent(100 * km2 / of2) }))])];
  }

  function legend() {
    for (const b of boxes.colours.children) b.setAttribute("aria-pressed", String(b.dataset.to === colours()));
    boxes.legend.classList.toggle("by-heat", most || drawn);
    boxes.freshKey.hidden = !rows.some((r) => r.fresh);
    boxes.leftKey.lastElementChild.textContent = say(only ? "not this year" : "still to go");
    boxes.save.replaceChildren(...(most ? [saveButton()] : []));
    if (!most) { boxes.heat.replaceChildren(...(drawn ? inkLegend() : [])); return; }
    const bar = elem("div", "heat-bar");
    bar.append(...HEAT.map((from, i) => {
      const part = elem("span", "", i === HEAT.length - 1 ? `${fmtN(from)}+` : `${fmtN(from)}\u2013${fmtN(HEAT[i + 1] - 1)}`);
      part.prepend(elem("b", `heat-${i + 1}`));
      return part;
    }));
    boxes.heat.replaceChildren(elem("div", "", say("Streams in each country")), bar);
  }

  // How many streams the colours stand for: one that crossed a border counts once.
  const streamsOf = () => new Set(data.flatMap((c) => c[4]).filter((v) => videos[v] && (!only || inDays(videos[v].date, only, only)))).size;

  // The whole heatmap as a picture for a chat; what draws it is loaded with the first press.
  function saveButton() {
    const b = iconed(elem("button", "", say("Save as a picture")), "image");
    b.type = "button";
    b.addEventListener("click", async () => {
      try { await loadLater("yearpicture.js"); } catch (_) { b.textContent = say("It cannot be drawn here. Try again."); return; }
      const seen = rows.filter((r) => r.is === "visited").sort((x, y) => y.n - x.n);
      savesPicture(b, () => ({ site: document.getElementById("site-title").textContent, year: only || say("Most visited"), n: seen.length, when: only ? yearName(only) : "",
        streams: streamsOf(), top: seen.slice(0, 5), shapes, heat: new Map(seen.map((r) => [r.code, heatOf(r.n)])) }), drawMost);
      b.click();
    }, { once: true });
    return b;
  }

  return { load, sources, layers, paint: repaint, by: () => (colours() === "visited" ? "" : colours()), near: () => drawn && pedantic, grey, order: () => order || "", went: () => (travel ? [...travel.on].join(",") : ""), rides, journey, click, tip, page, side, short, middle, year: () => only };
}
