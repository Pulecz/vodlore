// Home page: week calendar + year/collection/language/title facets + video list.
// Data: data/{meta,videos,collections,timeline,titles}.json. No frameworks.
"use strict";

const ROWS = 50;        // list rows shown at once; "Show more" adds as many again
const STARTS = 3;       // moments for somebody new
const TYPING_MS = 250;  // a pause in typing before the index is asked
const HITS = 5;         // matching chapters shown per stream before "Show more"
const ON_PHONE = 6;     // there, and on a tablet, the trips and the calendar stand below the list
const PHONE_STEP = 30;
const THIS_DAY = 4;     // streams of today's day in other years, one of a year

(async function () {
  const [meta, videos, collections, timeline, titlesArr] = await Promise.all(
    ["meta", "videos", "collections", "timeline", "titles"].map(
      (n) => loadData(`${n}.json`)));
  const chaptersOf = new Map(titlesArr.map(([id, chs]) => [String(id), chs]));
  mountPage(meta, "", collections);
  // --- facet state (URL params are the permalink API: y (a year, a month as 2024-03 or a day),
  // c, p, l, w (a week of the calendar, 2024-9); the title stays local)
  const params = new URLSearchParams(location.search);
  const state = { y: params.get("y") || "", c: params.get("c") || "", l: params.get("l") || "",
    p: params.get("p") || "", title: "",
    week: /^\d{4}-\d{1,2}$/.test(params.get("w") || "") ? params.get("w") : null, shown: 0 };
  const home = document.getElementById("home");
  const filtered = () => Boolean(state.y || state.c || state.p || state.l || state.title || state.week);
  // Something is asked for: the list comes up, and what greets a visitor goes.
  function setMode() {
    home.classList.toggle("asked", filtered());
    home.classList.toggle("typing", Boolean(state.title));
  }
  document.getElementById("feed").hidden = !meta.feed;
  const [stats, top, moments, yearsTold, noted, world, game] = await Promise.all([loadData("stats.json", null), loadData("words/top.json", null),
    meta.moments ? loadData("moments.json") : [], meta.years ? loadData("years.json") : {},
    meta.countries ? loadData("places.json") : null, meta.countries ? loadData("world.json", null) : null,
    meta.guess ? loadData("guess.json", null) : null]);
  setMode();
  if (noted) theWay(document.getElementById("the-way"));
  hello();
  const { trips, land } = await loadTrips(collections, videos);

  const places = noted ? noted.countries : [];
  if (features.guess !== false && game) gameCard(guessToday(game, Date.now()).ten[0].id);

  const phone = window.matchMedia("(max-width: 640px)");
  const oneColumn = window.matchMedia("(max-width: 1073px)");       // as in app.css
  const firstRows = () => (!oneColumn.matches ? ROWS : filtered() ? PHONE_STEP : ON_PHONE);

  const years = yearsDesc(videos);
  const fy = document.getElementById("f-year");
  for (const y of years) fy.appendChild(new Option(yearName(y), y));
  if (/^\d{4}-\d\d(-\d\d)?$/.test(state.y)) {       // a month from the stats page, a day of a trip
    const whole = state.y.length > 7, name = dayWords(whole ? state.y : `${state.y}-01`,
      { day: whole ? "numeric" : undefined, month: "long", year: "numeric" });
    fy.appendChild(new Option(name, state.y));
  }
  fy.value = state.y;

  const fc = document.getElementById("f-col");
  const bySlug = {};
  for (const [cid, c] of Object.entries(collections)) {
    bySlug[c.slug] = Number(cid);
    fc.appendChild(new Option(c.title, c.slug));
  }
  fc.value = state.c;
  if (!trips.length) fc.options[0].textContent = fc.previousElementSibling.textContent = say("Series");

  const fp = document.getElementById("f-place");
  const inPlace = new Map();       // country code -> ids of its streams, layovers included
  const countryName = countryNamer();
  worthALook();
  inNumbers();
  for (const [code, name, , , on, way] of places) {
    if (on.length + way.length) inPlace.set(code, { name: countryName(code, name), ids: new Set([...on, ...way]) });
  }
  document.getElementById("f-place-box").hidden = !inPlace.size;
  for (const [code, { name }] of [...inPlace].sort((a, b) => a[1].name.localeCompare(b[1].name))) {
    fp.appendChild(new Option(name, code));
  }
  fp.value = state.p;

  const fl = document.getElementById("f-lang");
  const langName = langNamer();
  for (const l of [...new Set(Object.values(videos).map((v) => v.lang).filter(Boolean))].sort()) {
    fl.appendChild(new Option(`${langName(l)} (${l})`, l));
  }
  fl.value = state.l;
  hideIdle(fc, 1);
  hideIdle(fl, 2);

  const ft = document.getElementById("f-title");
  fy.addEventListener("change", () => { state.y = fy.value; state.week = null; sync(); });
  fc.addEventListener("change", () => { state.c = fc.value; sync(); });
  fp.addEventListener("change", () => { state.p = fp.value; sync(); });
  fl.addEventListener("change", () => { state.l = fl.value; sync(); });
  ft.addEventListener("input", () => { state.title = ft.value; sync(); });
  document.getElementById("find").addEventListener("submit", (e) => {      // Enter asks for what was said
    e.preventDefault();
    if (top && top.words && ft.value.trim()) location.href = saidAt(ft.value.trim());
  });
  document.getElementById("f-clear").addEventListener("click", () => {
    Object.assign(state, { y: "", c: "", p: "", l: "", title: "", week: null });
    fy.value = fc.value = fp.value = fl.value = ft.value = "";
    sync();
  });

  function sync() {
    const p = new URLSearchParams();
    if (state.y) p.set("y", state.y);
    if (state.c) p.set("c", state.c);
    if (state.p) p.set("p", state.p);
    if (state.l) p.set("l", state.l);
    if (state.week) p.set("w", state.week);
    history.replaceState(null, "", p.size ? `?${p}` : location.pathname + (document.documentElement.dataset.first ? "#home" : ""));
    state.shown = firstRows();
    const before = home.classList.contains("asked");
    render();
    if (!before && filtered() && !phone.matches) scrollTo(0, 0);      // what stood above the list has gone
  }

  // On a phone what was pressed stands below the list that it changes.
  function toList() {
    if (phone.matches) facets.scrollIntoView();
  }

  const facets = document.getElementById("facets"), showFacets = document.getElementById("f-show");
  function openFacets(open) {
    facets.classList.toggle("open", open);
    showFacets.setAttribute("aria-expanded", String(open));
  }
  showFacets.addEventListener("click", () => openFacets(!facets.classList.contains("open")));
  openFacets(Boolean(state.y || state.c || state.p || state.l));
  for (const size of [phone, oneColumn]) size.addEventListener("change", () => { state.shown = firstRows(); render(); });

  // --- trips: a small map and one button per trip; a press filters the list by it ---
  const chosenTrip = () => trips.find((t) => t.slug === state.c) || null;
  let drawn;            // the trip the panel shows; redrawn only when that changes

  function pickTrip(trip) {
    fc.value = state.c = state.c === trip.slug ? "" : trip.slug;
    sync();
    toList();
  }

  function renderTrips() {
    const chosen = chosenTrip();
    if (!trips.length || drawn === chosen) return;
    drawn = chosen;
    const box = document.getElementById("trips");
    document.getElementById("to-trips").hidden = false;
    const focused = box.contains(document.activeElement) && document.activeElement.dataset.trip;
    box.hidden = false;
    box.textContent = "";
    const routed = trips.filter((t) => t.days);
    const head = elem("div", "side-head");
    head.append(elem("h2", "", say("Trips")), elem("span", "hint", routed.length
      ? say("{n} on the map - click one to filter the list", { n: routed.length }) : say("click one to filter the list")));
    box.appendChild(head);
    if (routed.length) {
      const open = elem("a", "", say("Open the map"));
      open.href = chosen && chosen.days ? `map.html?c=${encodeURIComponent(chosen.slug)}` : "map.html";
      head.appendChild(open);
      const near = chosen && chosen.days;
      box.appendChild(miniMap({ width: 420, height: 240, chosen: near ? chosen : null, trips: routed,
        bbox: near ? chosen.bbox : unionBox(routed.map((t) => t.bbox)),
        land: near ? chosen.land : land, onTrip: pickTrip,
        label: near ? say("the route of {trip}", { trip: chosen.title }) : say("the routes of {trips}", { trips: plural(routed.length, "trip") }) }).svg);
    }
    const fan = fanLine(chosen);
    if (fan) box.append(fan);
    for (const t of trips) box.appendChild(tripButton(t, t === chosen, () => pickTrip(t)));
    if (routed.length && routed.length < trips.length) {
      box.appendChild(elem("p", "hint", say("Trips without a route still filter the list; they are not drawn.")));
    }
    if (focused) box.querySelector(`[data-trip="${CSS.escape(focused)}"].trip`).focus();
  }

  // "2024-9" -> titles of the trips that streamed in that week
  function tripWeeks() {
    const weeks = new Map();
    for (const t of trips) {
      for (const id of Object.keys(t.videos)) {
        const v = videos[id];
        if (!v || !v.date) continue;
        const key = `${yearOf(v)}-${weekOf(v.date)}`;
        weeks.set(key, (weeks.get(key) || new Set()).add(t.title));
      }
    }
    return weeks;
  }

  // --- calendar: one row per year, one square per week, shade by hours live ---
  const grid = [];      // the lit squares, one array per year row, for the arrow keys

  function renderCalendar() {
    const weeks = new Map();                       // "2024-9" -> {n, hours}
    for (const [day, d] of Object.entries(timeline)) {
      if (day === "undated") continue;
      const key = `${day.slice(0, 4)}-${weekOf(day)}`;
      const w = weeks.get(key) || { n: 0, hours: 0 };
      w.n += d.n;
      w.hours += d.hours;
      weeks.set(key, w);
    }
    const shade = weekShader([...weeks.values()].map((w) => w.hours));
    const onTrip = tripWeeks();
    document.getElementById("trip-hint").hidden = !onTrip.size;
    const el = document.getElementById("heatmap");
    const dated = years.filter((y) => y !== "undated").map(Number);
    for (let y = Math.min(...dated); y <= Math.max(...dated); y++) {
      const year = String(y);
      const row = elem("div", "hm-row");
      const label = elem("button", "hm-year", year);
      label.type = "button";
      label.title = say("only {year}", { year: yearName(year) });
      label.addEventListener("click", () => {
        fy.value = state.y = state.y === year && !state.week ? "" : year;
        state.week = null;
        sync();
        toList();
      });
      row.appendChild(label);
      const strip = elem("div", "hm-strip");
      const lit = [];
      for (let i = 0; i < 53; i++) {
        const w = weeks.get(`${year}-${i}`);
        const cell = elem(w ? "button" : "span", "hm-cell");
        if (w) {
          cell.type = "button";
          cell.dataset.level = String(shade(w.hours));
          cell.dataset.week = `${year}-${i}`;
          cell.title = say("week from {day}: {streams}, {hours} h", { day: weekStart(year, i), streams: plural(w.n, "stream"), hours: w.hours.toFixed(1) });
          const names = onTrip.get(cell.dataset.week);
          if (names) {
            cell.classList.add("trip-week");
            cell.title += ` - ${[...names].join(", ")}`;
          }
          cell.setAttribute("aria-label", cell.title);
          cell.tabIndex = -1;                      // one Tab stop; arrows move inside
          cell.addEventListener("click", () => {
            const same = state.week === cell.dataset.week;
            state.week = same ? null : cell.dataset.week;
            fy.value = state.y = year;
            ft.value = state.title = "";
            sync();
            toList();
          });
          lit.push(cell);
        }
        strip.appendChild(cell);
      }
      row.appendChild(strip);
      el.appendChild(row);
      if (lit.length) grid.push(lit);
    }
    if (grid.length) grid[grid.length - 1][grid[grid.length - 1].length - 1].tabIndex = 0;
    el.addEventListener("keydown", moveInCalendar);
  }

  function moveInCalendar(e) {
    const r = grid.findIndex((lit) => lit.includes(e.target));
    if (r < 0) return;
    const c = grid[r].indexOf(e.target);
    const col = Number(e.target.dataset.week.split("-")[1]);
    const nearest = (lit) => lit && lit.reduce((a, b) =>
      Math.abs(b.dataset.week.split("-")[1] - col) < Math.abs(a.dataset.week.split("-")[1] - col)
        ? b : a);
    const to = { ArrowLeft: grid[r][c - 1], ArrowRight: grid[r][c + 1],
      ArrowUp: nearest(grid[r - 1]), ArrowDown: nearest(grid[r + 1]) }[e.key];
    if (!to) return;
    e.preventDefault();
    e.target.tabIndex = -1;
    to.tabIndex = 0;
    to.focus();
  }

  // --- on this day: one stream of each other year that had one on today's day and month ---
  const thisDay = document.getElementById("this-day");
  function streamsOfThisDay() {
    if (features.on_this_day === false) return 0;
    const year = dayHere().slice(0, 4), day = dayHere().slice(4);
    const of = new Map();                            // year -> its first stream of that day
    for (const [id, v] of Object.entries(videos)) {
      const y = yearOf(v);
      if ((v.date || "").endsWith(day) && y !== year && !v.rm && (!of.has(y) || Number(id) < Number(of.get(y)[0]))) of.set(y, [id, v]);
    }
    const found = [...of].sort((a, b) => b[0].localeCompare(a[0])).slice(0, THIS_DAY), list = elem("ul");
    for (const [y, [, v]] of found) {
      const li = elem("li");
      li.append(elem("span", "when", y), videoLink(v, 0, "", streamName(v).name || v.date));
      list.append(li);
    }
    thisDay.append(list);
    return found.length;
  }
  const onThisDay = streamsOfThisDay();

  function render() {
    setMode();
    thisDay.hidden = !onThisDay || filtered();
    countSaid();
    const cid = state.c ? bySlug[state.c] : null;
    const pat = fold(state.title);
    const entries = Object.entries(videos)
      .filter(([, v]) => videoMatches(v, state.y || null, cid, state.l || null))
      .filter(([id]) => !state.p || (inPlace.has(state.p) && inPlace.get(state.p).ids.has(Number(id))))
      .filter(([, v]) => !state.week ||
        (v.date && `${yearOf(v)}-${weekOf(v.date)}` === state.week))
      .filter(([id, v]) => !pat || titleHit(v, pat) ||
        chapterHits(id, pat).length)
      .sort(([, a], [, b]) => (b.date || "").localeCompare(a.date || ""));

    for (const f of [fy, fc, fp, fl, ft]) f.classList.toggle("on", f.value !== "");
    for (const b of document.querySelectorAll(".hm-cell[data-week]")) {
      b.setAttribute("aria-pressed", String(b.dataset.week === state.week));
    }
    for (const b of document.querySelectorAll(".hm-year")) {
      b.setAttribute("aria-pressed", String(b.textContent === state.y));
    }
    const all = Object.keys(videos).length;
    facets.classList.toggle("filtered", filtered());
    document.getElementById("f-clear").hidden = !filtered();
    document.getElementById("f-count").textContent =
      [pat && !entries.length ? say("No title and no chapter has it.") : pat ? plural(entries.length, "video has it in the title or a chapter", "videos have it in the title or a chapter")
        : filtered() ? say("{n} of {all}", { n: entries.length, all: plural(all, "video") }) : plural(all, "video, the newest first", "videos, the newest first"),
        state.week ? say("week from {day}", { day: weekStart(...state.week.split("-").map(Number)) }) : ""].filter(Boolean).join(", ");
    const land = document.getElementById("to-country");
    land.hidden = !state.p;
    if (state.p) {
      land.href = `country.html?c=${encodeURIComponent(state.p)}`;
      land.textContent = say("All about {name}", { name: fp.selectedOptions[0].textContent });
    }
    const whole = document.getElementById("to-year");     // the chosen year on a page of its own
    whole.hidden = !/^\d{4}$/.test(state.y);
    if (!whole.hidden) {
      whole.href = `year.html?y=${state.y}`;
      whole.textContent = say("{year} on one page", { year: yearName(state.y) });
    }

    renderTrips();
    const list = document.getElementById("videos");
    list.textContent = "";
    for (const [id, v] of entries.slice(0, state.shown)) list.appendChild(videoRow(id, v, pat));
    const none = document.getElementById("none");
    none.hidden = entries.length > 0 || Boolean(pat);        // the line above the list says it
    none.textContent = say(all ? "No stream fits these filters." : "No streams here yet.");
    const step = oneColumn.matches ? PHONE_STEP : ROWS;
    showMore(document.getElementById("more"), entries.length - state.shown, step,
      () => { state.shown += step; render(); });
  }

  // --- above it all: how far the way to the goal is, with a small map that opens the globe (T-126) --------

  function theWay(box) {
    const nameOf = countryNamer(), globe = "map.html?v=countries", rows = countryRows(noted.countries, videos), seen = rows.filter((r) => r.is === "visited");
    if (!seen.length) return;
    const own = ownCount(noted.own), n = own && own.n > seen.length ? own.n : seen.length, { goal, sure } = noted;
    const head = elem("div", "way-head"), big = elem("p", "big-count"), text = elem("div", "way-text"), told = elem("p", "way-told");
    big.append(elem("b", "", fmtN(n)), goal ? say("of {n} countries", { n: fmtN(goal) }) : say(n === 1 ? "country" : "countries"));
    head.append(big, pageLink(globe, say("Open the globe")));
    text.append(head);
    if (goal) text.append(goalBar(n, goal));
    const line = (what, code, name, rest) => {
      const s = elem("span");
      s.append(`${what} `, pageLink(`country.html?c=${encodeURIComponent(code)}`, nameOf(code, name)), rest);
      told.append(s);
    };
    // "New" is a word about every stream before it, so it waits until they are checked (D-159).
    const fresh = seen.filter((r) => r.first).sort((a, b) => b.first.localeCompare(a.first))[0];
    if (fresh && (sure === null || sure && fresh.first < sure)) line(say("The last new one:"), fresh.code, fresh.name, `, ${dayWords(fresh.first, { day: "numeric", month: "long", year: "numeric" })}`);
    const want = (noted.next || [])[0], land = want && rows.find((r) => r.code === want.c);
    if (land) line(say("Most wanted:"), land.code, land.name, `, ${wantedWords(want)}`);
    if (told.childElementCount) text.append(told);
    if (world) {
      const map = pageLink(globe, ""), svg = svgElem("svg", { viewBox: `0 0 ${world.w} ${world.h}`, "aria-hidden": "true" }), been = new Set(seen.map((r) => r.code)), last = [];
      for (const [code, d] of Object.entries(world.land)) {
        const p = svgElem("path", { d, class: been.has(code) ? "been" : "" });
        if (been.has(code)) last.push(p); else svg.append(p);
      }
      for (const [code, [cx, cy]] of Object.entries(world.dots)) if (been.has(code)) last.push(svgElem("circle", { cx, cy, r: 5, class: "been" }));
      svg.append(...last);                               // their edge lies over the neighbours
      map.className = "way-map";
      map.setAttribute("aria-label", say("Open the globe"));
      map.tabIndex = -1;                                 // the words beside it have the same link
      map.append(svg);
      box.append(map);
    }
    box.append(text);
    box.hidden = false;
  }

  // --- above the list: what this is, one field, the year, three moments (D-153) ---------------------

  function hello() {
    const byId = (id) => document.getElementById(id), said = top && top.words, field = byId("f-title");
    byId("what").textContent = say(said ? "Every stream of {who}, and every word said in them" : "Every stream of {who}", { who: meta.site.title || say("Archive") });
    byId("what").hidden = false;
    if (stats && stats.streams) {
      const undated = (stats.years.find(([y]) => y === "undated") || [])[2] || 0, n = plural(stats.streams, "stream");
      byId("how-much").textContent = [stats.first && undated * 10 <= stats.videos ? say("{streams} since {year}.", { streams: n, year: yearName(stats.first.slice(0, 4)) }) : `${n}.`,
        said ? say("{many} words, and each opens the video at its second.", { many: inWords(top.words) }) : ""].filter(Boolean).join(" ");
      byId("how-much").hidden = false;
    }
    byId("look").hidden = !said;
    if (said) {
      field.placeholder = say("a title, or anything that was ever said");
      field.setAttribute("aria-label", field.placeholder);
      const some = [top.word && top.word[0], top.sentence, (top.most.find(([w]) => !top.word || w !== top.word[0]) || [])[0]].filter(Boolean);
      byId("try").append(...some.map((text) => {
        const a = pageLink(saidAt(text), text);
        a.className = "pill";
        return a;
      }));
      byId("try").hidden = !some.length;
    }
    tellYear(byId("this-year"));
    const good = moments.filter((m) => videos[m.v] && !videos[m.v].rm), of = new Map();
    const newestFirst = [...good].sort((a, b) => (videos[b.v].date || "").localeCompare(videos[a.v].date || ""));
    for (const m of [...good.filter((x) => x.start), ...newestFirst]) if (of.size < STARTS && !of.has(m.v)) of.set(m.v, m);
    if (!of.size) return;
    const box = byId("newcomer");
    box.querySelector("h2").textContent = say(good.some((m) => m.start) ? "New here? Start with one of these" : "Moments worth a look");
    box.lastElementChild.className = `best best-${of.size}`;
    box.lastElementChild.append(...[...of.values()].map((m) => momentTile(m, videos[m.v], "(max-width: 1073px) 100vw, 35vw", videos[m.v].date || "")));
    box.hidden = byId("to-start").hidden = false;
  }

  // The day where the visitor is, "2024-03-18".
  function dayHere() {
    const now = new Date(), two = (n) => String(n).padStart(2, "0");
    return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
  }

  // The way to the game, with its first picture of today.
  function gameCard(id) {
    if (videos[id]?.pic) fillCard("guess-card", null, sizedPicture(id, videos[id], "(max-width: 640px) 120px, 20vw"));
  }

  function fillCard(id, href, picture, strong, meta) {
    const card = document.getElementById(id);
    if (href) {
      const words = elem("span");
      words.append(elem("strong", "", strong), elem("span", "side-meta", meta));
      card.append(words);
      card.href = href;
    }
    if (picture) card.prepend(picture);
    card.hidden = document.getElementById("shown").hidden = false;
  }

  // Beside the game: the newest trip that somebody drew the way of, and the country of the newest stream.
  // A trip of which only the places are marked has no way to show.
  function worthALook() {
    const trip = trips.find((t) => t.days && Object.keys(t.days).some((d) => !guessed(t, d)));
    if (trip) {
      fillCard("trip-card", `map.html?c=${encodeURIComponent(trip.slug)}`, miniMap({ width: 420, height: 240, bbox: trip.bbox, land: trip.land, trips: [trip],
        label: say("the route of {trip}", { trip: trip.title }) }).svg, trip.title, trip.facts.meta);
      document.getElementById("trip-card").lastElementChild.append(elem("span", "go", say("Follow it on the map")));
    }
    const day = (id) => (videos[id] && videos[id].date) || "";
    let last = null;
    for (const [code, name, , , on] of places) {
      for (const id of on) if (day(id) && (!last || day(id) > day(last.id))) last = { code, name, id, n: on.length };
    }
    if (last) {
      fillCard("lately-card", `country.html?c=${encodeURIComponent(last.code)}`, videos[last.id].pic ? sizedPicture(last.id, videos[last.id], "(max-width: 640px) 120px, 20vw") : null,
        countryName(last.code, last.name), say("latest stop, {streams}", { streams: plural(last.n, "stream") }));
    }
  }

  // Four numbers that nothing above says, each the way to what it counts.
  function inNumbers() {
    if (!stats) return;
    const box = document.getElementById("in-numbers"), long = stats.longest.find(([id]) => videos[id]), week = stats.weeks[0];
    const hours = (n) => say("{n} h", { n: Math.round(n) }), on = (date) => dayWords(date, { day: "numeric", month: "long", year: "numeric" });
    const tile = (href, name, number, note) => {
      const a = pageLink(href, "");
      a.className = "stat-tile panel";
      a.append(elem("span", "side-meta", name), elem("b", "", number), elem("span", "side-meta", note));
      box.append(a);
    };
    if (long) tile(videos[long[0]].date ? `index.html?y=${videos[long[0]].date}` : "stats.html", say("Longest stream"), hours(long[1] / 3600), streamName(videos[long[0]]).name);
    if (stats.hours >= 1) tile("stats.html", say("Live"), hours(stats.hours), say("{h} h {m} min per stream", { h: Math.floor(stats.hours / stats.streams), m: Math.round(stats.hours / stats.streams % 1 * 60) }));
    if (week) tile(`index.html?w=${week[0]}`, say("Busiest week"), hours(week[1]), on(weekStart(...week[0].split("-").map(Number))));
    const drawn = trips.filter((t) => t.km);
    if (drawn.length) tile("map.html", say("Travelled on trips"), `${fmtN(drawn.reduce((sum, t) => sum + t.km, 0))} km`, plural(drawn.length, "trip with a route", "trips with a route"));
  }

  // The year of the newest stream as one picture: of its best moment, else of its longest stream.
  function tellYear(box) {
    const newest = yearToTell(Object.values(videos).map((v) => v.date));
    if (!newest || !yearsTold[newest.year]) return;
    const { year } = newest, land = (yearsTold[year].countries || []).length, runs = new Date().getFullYear() === Number(year);
    const of = (id) => videos[id] && videos[id].pic && (videos[id].date || "").startsWith(year), best = moments.filter((m) => of(m.v));
    best.sort((a, b) => (b.start || 0) - (a.start || 0) || videos[b.v].date.localeCompare(videos[a.v].date));
    const ids = Object.keys(videos).filter(of).sort((a, b) => videos[b].pic - videos[a].pic || videos[b].dur - videos[a].dur), face = best.length ? best[0].v : ids[0];
    const words = elem("div", "on-pic"), name = pageLink(`year.html?y=${year}`, yearName(year)), show = pageLink(`year.html?y=${year}&show=1`, ""), open = pageLink(`year.html?y=${year}`, say("Open the year"));
    const text = elem("div"), row = elem("div", "year-row");
    name.className = "all-of-it";                    // the whole picture is this link
    show.className = "do-it";
    playSign(show);
    show.append(say("Show it"));
    text.append(name, elem("span", "", [plural(newest.days, "day live", "days live"), land ? plural(land, "country", "countries") : "", runs ? say("so far") : ""].filter(Boolean).join(", ")));
    row.append(show, open);
    words.append(text, row);
    if (face !== undefined) box.append(sizedPicture(face, videos[face], "(max-width: 640px) 100vw, 40vw"));
    box.append(words);
    box.setAttribute("aria-label", yearName(year));
    box.hidden = false;
  }

  // Where the Words page lists every place of a text, with the filters that are on.
  function saidAt(text) {
    const p = new URLSearchParams({ q: text });
    for (const [k, v] of [["y", state.y], ["c", state.c], ["l", state.l]]) if (v) p.set(k, v);
    return `words.html?${p}`;
  }

  // How often the typed word was said. A sentence has no count here; the Words page looks for it.
  let asked = 0, typing = 0;
  function countSaid() {
    const mine = ++asked, text = state.title.trim(), box = document.getElementById("how-often"), list = tokenize(text);
    clearTimeout(typing);
    box.hidden = !list.length || !(top && top.words);
    if (box.hidden) return;
    const strong = (s) => elem("strong", "", s), one = list.length === 1 && !text.includes("|") ? list[0] : "";
    const tell = (parts, open = true) => {
      const line = elem("span"), go = pageLink(saidAt(text), say("Show every place"));
      line.append(...parts);
      go.className = "do-it";
      box.replaceChildren(line, ...(open ? [go, elem("span", "hint", say("or press Enter"))] : []));
    };
    if (!one) return tell(sayParts("Look for {words} in everything that was said", { words: strong(text) }));
    if ((meta.stopwords || []).includes(one)) return tell([say("that word is too common for the index")], false);
    tell(sayParts("Look for {words} in everything that was said", { words: strong(text) }));
    typing = setTimeout(async () => {
      const found = await shardEntry(one).catch(() => undefined);
      if (mine !== asked || found === undefined) return;
      if (!found) tell(sayParts("{word} was not said", { word: strong(one) }), false);
      else tell(sayParts("{word} was said {times} in {videos}", { word: strong(one), times: strong(plural(found[0], "time")), videos: plural(found[2], "video") }));
    }, TYPING_MS);
  }

  // As YouTube has the title, and as the row shows it.
  const titleHit = (v, pat) =>
    [v.title || "", streamName(v).name, v.date || ""].some((said) => fold(said).includes(pat));

  // The chapters of one stream whose name holds the folded text.
  function chapterHits(id, pat) {
    return (chaptersOf.get(id) || []).filter(([, name]) => fold(name).includes(pat));
  }

  // Picture, title, then the day, the chapters and the trip in one line.
  function videoRow(id, v, pat) {
    const li = elem("li", "stream");
    const text = elem("div", "stream-text"), line = elem("div", "stream-line");
    if (meta.pictures) li.append(streamPicture(id, v));
    const { name: title, part } = streamName(v);
    text.append(videoLink(v, 0, "name", title || say("(no title)")), line);
    li.append(text);
    line.append(elem("span", "when", v.date || say("undated")));
    if (part) line.append(elem("span", "nth", say("part {n}", { n: part })));
    if (!meta.pictures && v.dur) line.append(elem("span", "", fmtTs(v.dur)));
    const chapters = chaptersOf.get(id) || [], hits = pat ? chapterHits(id, pat) : [];
    const below = elem("div", "stream-chapters");       // the matching ones, or all after a press
    if (hits.length) below.append(...chapterList(v, hits, pat));
    if (chapters.length) {
      const b = elem("button", "n-chapters", plural(chapters.length, "chapter"));
      b.type = "button";
      b.setAttribute("aria-expanded", "false");
      b.addEventListener("click", () => {
        const open = b.getAttribute("aria-expanded") !== "true";
        b.setAttribute("aria-expanded", String(open));
        below.replaceChildren(...(open ? chapterList(v, chapters, pat, chapters.length)
          : hits.length ? chapterList(v, hits, pat) : []));
      });
      line.append(b);
    }
    const chosen = chosenTrip(), trip = [chosen, ...trips].find((t) => t && t.videos[id]);
    if (trip) {
      const day = trip.videos[id].day;
      const name = elem(meta.recap ? "a" : "span", "on-trip", onDay(trip.title, day));
      const p = new URLSearchParams({ c: trip.slug });
      if (v.date) p.set("d", v.date);
      if (meta.recap) name.href = `trip.html?${p}`;
      line.append(name);
    }
    li.append(below);
    return li;
  }

  // Time, name and "Play here" per chapter; the text that was filtered for is marked.
  function chapterList(v, chapters, pat, step = HITS) {
    const ul = elem("ul", "chapters");
    const more = elem("div", "more");
    function grow() {
      const from = ul.children.length;
      for (const [t, name] of chapters.slice(from, from + step)) {
        const li = elem("li");
        const text = elem("span", "chapter");
        const [a, b] = (pat && foldedRange(name, pat)) || [0, 0];
        text.append(name.slice(0, a), ...(b ? [elem("mark", "", name.slice(a, b))] : []), name.slice(b));
        li.append(videoLink(v, t, "at", fmtTs(t)), text, playButton(v, t, name, true));
        ul.appendChild(li);
      }
      showMore(more, chapters.length - ul.children.length, step, grow);
    }
    grow();
    return [ul, more];
  }

  renderCalendar();
  state.shown = firstRows();
  render();
})();
