// Home page: week calendar + year/collection/language/title facets + video list.
// Data: data/{meta,videos,collections,timeline,titles}.json. No frameworks.
"use strict";

const ROWS = 50;        // list rows shown at once; "Show more" adds as many again
const ORDERS = [["", word("Newest first"), "old", word("Oldest first")], ["east", word("East to west"), "west", word("West to east")],
  ["long", word("Longest first"), "short", word("Shortest first")]];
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
  // c, p, l, w (a week of the calendar, 2024-9), o (the order); the title stays local)
  const params = new URLSearchParams(location.search);
  const state = { y: params.get("y") || "", c: params.get("c") || "", l: params.get("l") || "",
    p: params.get("p") || "", title: "",
    week: /^\d{4}-\d{1,2}$/.test(params.get("w") || "") ? params.get("w") : null, shown: 0, o: "" };
  const home = document.getElementById("home");
  const filtered = () => Boolean(state.y || state.c || state.p || state.l || state.title || state.week);
  // Something is asked for: the list comes up, and what greets a visitor goes.
  function setMode() {
    home.classList.toggle("asked", filtered());
    home.classList.toggle("typing", Boolean(state.title));
  }
  document.getElementById("feed").hidden = !meta.feed;
  const [stats, top, moments, yearsTold, noted, world] = await Promise.all([loadData("stats.json", null), loadData("words/top.json", null),
    meta.moments ? loadData("moments.json") : [], meta.years ? loadData("years.json") : {},
    meta.countries ? loadData("places.json") : null, meta.countries ? loadData("world.json", null) : null]);
  setMode();
  if (noted) theWay(document.getElementById("the-way"));
  if (noted && features.send === true) for (const id of ["give", "to-idea"]) document.getElementById(id).hidden = false;
  const newest = newestStream(), seen = new Set([newest]);       // no picture stands twice on the first screen
  hello();
  const { trips, land } = await loadTrips(collections, videos);

  const places = noted ? noted.countries : [];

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
  openDoors();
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
  state.o = orderButtons(document.getElementById("order"), ORDERS.filter(([o]) => o !== "east" || inPlace.size), params.get("o") || "", (o) => { state.o = o; sync(); });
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
    if (state.o) p.set("o", state.o);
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
      const open = iconed(elem("a", "", say("Open the map")), "globe");
      open.href = chosen && chosen.days ? `map.html?c=${encodeURIComponent(chosen.slug)}` : meta.countries ? "map.html?v=trips" : "map.html";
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
      weeks.set(key, w);
    }
    for (const [key, hours] of Object.entries(weekHours(Object.entries(timeline).filter(([day]) => day !== "undated").map(([day, d]) => [day, d.hours])))) weeks.get(key).hours = hours;
    const shade = weekShader([...weeks.values()].map((w) => w.hours));
    const tripNames = tripWeeks();
    document.getElementById("trip-hint").hidden = !tripNames.size;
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
          cell.title = say("week from {day}: {streams}, {hours} h", { day: longDay(weekStart(year, i)), streams: plural(w.n, "stream"), hours: w.hours.toFixed(1) });
          const names = tripNames.get(cell.dataset.week);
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
      .sort(inOrder());

    for (const f of [fy, fc, fp, fl, ft]) f.classList.toggle("on", f.value !== "");
    for (const b of document.querySelectorAll(".hm-cell[data-week]")) {
      b.setAttribute("aria-pressed", String(b.dataset.week === state.week));
    }
    for (const b of document.querySelectorAll(".hm-year")) {
      b.setAttribute("aria-pressed", String(b.textContent === state.y));
    }
    const all = Object.keys(videos).length, absent = Object.values(videos).filter((v) => !v.yt).length;
    facets.classList.toggle("filtered", filtered());
    document.getElementById("f-clear").hidden = !filtered();
    document.getElementById("f-count").textContent =
      [pat && !entries.length ? say("No title and no chapter has it.") : pat ? plural(entries.length, "video has it in the title or a chapter", "videos have it in the title or a chapter")
        : filtered() ? say("{n} of {all}", { n: entries.length, all: plural(all, absent ? "stream" : "video") })
          : absent ? say("{videos} and {streams} without one", { videos: plural(all - absent, "video"), streams: plural(absent, "stream") })
            : plural(all, "video"),
        state.week ? say("week from {day}", { day: longDay(weekStart(...state.week.split("-").map(Number))) }) : ""].filter(Boolean).join(", ");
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
    const more = document.getElementById("more"), step = oneColumn.matches ? PHONE_STEP : ROWS;
    list.textContent = more.textContent = "";
    document.getElementById("order").hidden = entries.length < 2;
    document.getElementById("order").classList.toggle("on", state.o !== "");
    if (state.o === "east" || state.o === "west") {
      partList(list, more, byPlace(entries.map(([id]) => [Number(id), 1]), noted, videos, state.o === "west").map(({ code, n, ids }) => ({
        name: code ? inPlace.get(code).name : say("place not known"), told: plural(n, "stream"), draw(own, rest) {
          let shown = 0;
          const grow = () => {
            for (const [id, , at] of ids.slice(shown, shown + step)) own.append(videoRow(String(id), videos[id], pat, at && at.town));
            shown += step;
            showMore(rest, ids.length - shown, step, grow);
          };
          grow();
        } })));
    } else for (const [id, v] of entries.slice(0, state.shown)) list.appendChild(videoRow(id, v, pat));
    const none = document.getElementById("none");
    none.hidden = entries.length > 0 || Boolean(pat);        // the line above the list says it
    none.textContent = say(all ? "No stream fits these filters." : "No streams here yet.");
    if (state.o !== "east" && state.o !== "west") showMore(more, entries.length - state.shown, step, () => { state.shown += step; render(); });
  }

  // --- beside the search: the countries that were visited, on a small map that opens the globe (T-126, D-211) ---
  function theWay(box) {
    const been = new Set(countryRows(noted.countries, videos).filter((r) => r.is === "visited").map((r) => r.code)), own = ownCount(noted.own), n = Math.max(been.size, own ? own.n : 0), { goal } = noted;
    if (!been.size) return;
    if (world) box.append(smallWorld(been));
    const line = elem("span", "way-line");
    line.append(elem("b", "", fmtN(n)), elem("span", "", goal ? say("of {n} countries visited", { n: fmtN(goal) }) : say(n === 1 ? "country visited" : "countries visited")));
    if (goal) line.append(goalBar(n, goal));
    line.append(iconed(elem("span", "go", say("Open the map")), "globe"));
    box.append(line);
    box.hidden = false;
  }

  function smallWorld(been) {
    const svg = svgElem("svg", { viewBox: `0 0 ${world.w} ${world.h}`, class: "way-map", "aria-hidden": "true" }), last = [];
    for (const [code, d] of Object.entries(world.land)) {
      const p = svgElem("path", { d, class: been.has(code) ? "been" : "" });
      if (been.has(code)) last.push(p); else svg.append(p);
    }
    for (const [code, [cx, cy]] of Object.entries(world.dots)) if (been.has(code)) last.push(svgElem("circle", { cx, cy, r: 5, class: "been" }));
    svg.append(...last);                               // their edge lies over the neighbours
    return svg;
  }

  // --- above the list: what this is and one field (D-153); beside it the doors and three moments (D-211) ---

  function hello() {
    const byId = (id) => document.getElementById(id), said = top && top.words, field = byId("f-title");
    // the site's own name is the name of the page and of nobody (D-202)
    const { streamer, streamer_page: own } = meta.site, who = elem(own ? "a" : "span", "", streamer);
    if (own) Object.assign(who, { href: own, target: "_blank", rel: "noopener noreferrer" });
    byId("what").replaceChildren(...sayParts(streamer ? (said ? "Every stream of {who}, and what was said in them" : "Every stream of {who}")
      : said ? "Every stream, and what was said in them" : "Every stream", { who }));
    byId("what").hidden = false;
    if (stats && stats.streams) {
      const undated = (stats.years.find(([y]) => y === "undated") || [])[2] || 0, n = plural(stats.streams, "stream");
      byId("how-much").textContent = [stats.first && undated * 10 <= stats.videos ? say("{streams} since {year}.", { streams: n, year: yearName(stats.first.slice(0, 4)) }) : `${n}.`,
        said ? say("Type a word and see every place where it was said.") : ""].filter(Boolean).join(" ");
      byId("how-much").hidden = false;
    }
    byId("look").hidden = !said;
    if (said) {
      field.placeholder = say("a title, or anything that was ever said");
      field.setAttribute("aria-label", field.placeholder);
      const some = (top.try || []).map((e) => e.q);
      byId("try").append(...some.map((text) => {
        const a = pageLink(saidAt(text), text);
        a.className = "pill";
        return a;
      }));
      byId("try").hidden = !some.length;
    }
    const good = moments.filter((m) => videos[m.v] && !videos[m.v].rm), of = new Map();
    for (const m of [...shuffled(good.filter((x) => x.start)), ...shuffled(good)]) if (of.size < STARTS && !of.has(m.v)) of.set(m.v, m);
    if (!of.size) return;
    const box = byId("newcomer");
    box.querySelector("h2").textContent = say(good.some((m) => m.start) ? "New here? Start with one of these" : "Moments worth a look");
    box.lastElementChild.className = `best best-${of.size}`;
    box.lastElementChild.append(...[...of.values()].map((m) => momentTile(m, videos[m.v], "(max-width: 1073px) 100vw, 35vw", videos[m.v].date ? longDay(videos[m.v].date) : "")));
    byId("it-plays").hidden = features.play_here === false;
    box.hidden = byId("to-start").hidden = false;
  }

  // The day where the visitor is, "2024-03-18".
  function dayHere() {
    const now = new Date(), two = (n) => String(n).padStart(2, "0");
    return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
  }

  // The first line of the list: the last stream of the newest day.
  function newestStream() {
    let last = null;
    for (const [id, v] of Object.entries(videos)) if (v.date && !v.rm && (last === null || v.date > videos[last].date)) last = id;
    return last;
  }

  // "Islands in winter, day 6", the way to that day of the trip.
  function onTrip(id, chosen) {
    const trip = [chosen, ...trips].find((t) => t && t.videos[id]);
    if (!trip) return [];
    const p = new URLSearchParams({ c: trip.slug }), name = elem(meta.recap ? "a" : "span", "on-trip", onDay(trip.title, trip.videos[id].day));
    if (videos[id].date) p.set("d", videos[id].date);
    if (meta.recap) name.href = `trip.html?${p}`;
    return [name];
  }

  // --- the doors: the year, the newest trip, the game, and what the operator has beside the archive ------------
  function openDoors() {
    const box = document.getElementById("doors");
    box.append(...[yearDoor(), tripDoor(), gameDoor(), ...(meta.doors || []).map((d) => door(d.href, plainPicture(d.picture), d.title, [d.text]))].filter(Boolean));
    box.hidden = !box.childElementCount;
  }

  // `facts`: texts and links in one line; what is in a list of its own is left out on a phone.
  function door(href, picture, name, facts) {
    const d = elem("div", "door panel"), a = pageLink(href, name), line = elem("span", "side-meta");
    a.className = "all-of-it";
    if (/^https:/.test(href)) Object.assign(a, { target: "_blank", rel: "noopener noreferrer" });
    for (const f of facts.filter(Boolean)) line.append(Array.isArray(f) ? elem("span", "wide", f[0]) : f);
    d.append(picture, a, line);
    return d;
  }

  function plainPicture(src) {
    const img = elem("img");
    Object.assign(img, { alt: "", loading: "lazy", src });
    img.addEventListener("error", () => img.replaceWith(nothing()), { once: true });
    return img;
  }

  // The picture of the first of `some` that nothing on top shows yet.
  function face(...some) {
    const id = [...some].find((x) => !seen.has(x)) ?? some[0];
    if (id === undefined) return null;
    seen.add(id);
    return sizedPicture(id, videos[id], "(max-width: 640px) 50vw, (max-width: 1073px) 25vw, 220px");
  }

  // Which streams of a year or of a trip have a picture: those of its best moments, then the longest.
  function faces(mine) {
    const of = (id) => videos[id] && videos[id].pic && mine(id), day = (id) => videos[id].date || "";
    const best = moments.filter((m) => of(m.v)).sort((a, b) => (b.start || 0) - (a.start || 0) || day(b.v).localeCompare(day(a.v)));
    return [...best.map((m) => String(m.v)), ...Object.keys(videos).filter(of).sort((a, b) => videos[b].pic - videos[a].pic || videos[b].dur - videos[a].dur)];
  }

  function yearDoor() {
    const newestYear = yearToTell(Object.values(videos).map((v) => v.date));
    if (!newestYear || !yearsTold[newestYear.year]) return null;
    const { year, days } = newestYear, land = (yearsTold[year].countries || []).length, picture = face(...faces((id) => (videos[id].date || "").startsWith(year)));
    const show = pageLink(`year.html?y=${year}&show=1`, say("Show it"));
    return door(`year.html?y=${year}`, picture || nothing(), yearName(year), [[`${[plural(days, "day live", "days live"), land ? plural(land, "country", "countries") : ""].filter(Boolean).join(", ")}. `], show]);
  }

  function tripDoor() {
    const trip = trips.find((t) => t.facts.last);
    if (!trip) return null;
    const picture = face(...faces((id) => trip.videos[id])) || (trip.days ? miniMap({ width: 420, height: 236, bbox: trip.bbox, land: trip.land, trips: [trip], label: say("the route of {trip}", { trip: trip.title }) }).svg : nothing());
    const at = encodeURIComponent(trip.slug);
    return door(meta.recap ? `trip.html?c=${at}` : trip.days ? `map.html?c=${at}` : `index.html?c=${at}`, picture, trip.title, [say("the newest trip"), [`, ${trip.facts.meta.replaceAll(" - ", ", ")}`]]);
  }

  function gameDoor() {
    if (features.guess === false || !meta.guess) return null;
    const left = elem("span", "next-game");
    countDown(nextGame(Date.now()), (time) => { left.textContent = say("New ones in {time}", { time }); }, () => { left.textContent = say("The next ten are here."); });
    return door("guess.html", plainPicture("globe.jpg"), say("Which country is this?"), [say("ten pictures a day"), [`, ${say(meta.satellite_tiles ? "tap the globe" : "tap the map")}`], left]);
  }

  function nothing() {
    return elem("div", "no-pic");
  }

  // By day, or by length; what has none of it stands at the end either way.
  function inOrder() {
    const of = state.o === "long" || state.o === "short" ? (v) => v.dur || 0 : (v) => v.date || "", turn = state.o === "old" || state.o === "short" ? -1 : 1;
    return ([, a], [, b]) => !of(a) - !of(b) || turn * ((of(b) > of(a)) - (of(b) < of(a))) || (b.date || "").localeCompare(a.date || "");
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
  function videoRow(id, v, pat, town = "") {
    const li = elem("li", "stream");
    const text = elem("div", "stream-text"), line = elem("div", "stream-line");
    if (meta.pictures) li.append(streamPicture(id, v));
    const { name: title, part } = streamName(v);
    text.append(videoLink(v, 0, "name", title || say("(no title)")), line);
    li.append(text);
    line.append(elem("span", "when", v.date || say("undated")));
    if (part) line.append(elem("span", "nth", say("part {n}", { n: part })));
    if (town) line.append(elem("span", "nth", town));
    if (!v.yt && !v.at) line.append(elem("span", "none", say("no video")));
    line.append(...placeLinks(v, 0));
    if (!meta.pictures && v.dur) line.append(elem("span", "", fmtTs(v.dur)));
    const chapters = chaptersOf.get(id) || [], hits = pat ? chapterHits(id, pat) : [];
    const below = elem("div", "stream-chapters");       // the matching ones, or all after a press
    if (hits.length) below.append(...chapterList(v, hits, pat));
    if (chapters.length) {
      const b = iconed(elem("button", "n-chapters", plural(chapters.length, "chapter")), "list");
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
    line.append(...onTrip(id, chosenTrip()));
    if (id === newest && !filtered()) line.append(playButton(v, 0, title || v.date, true));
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
