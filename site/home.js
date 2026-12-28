// Home page: week calendar + year/collection/language/title facets + video list.
// Data: data/{meta,videos,collections,timeline,titles}.json. No frameworks.
"use strict";

const ROWS = 200;       // list rows shown at once; "Show more" adds as many again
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
  document.getElementById("new-here").hidden = !meta.moments;
  const newest = yearToTell(Object.values(videos).map((v) => v.date));
  if (newest) {
    const line = document.getElementById("this-year"), link = elem("a", "", say("{year} on one page", { year: yearName(newest.year) }));
    link.href = `year.html?y=${newest.year}`;
    line.append(link, " ", elem("span", "", new Date().getFullYear() === Number(newest.year)
      ? plural(newest.days, "day live so far", "days live so far") : plural(newest.days, "day live", "days live")));
    line.hidden = false;
  }
  document.getElementById("begin").hidden = !newest && !meta.moments;
  document.getElementById("feed").hidden = !meta.feed;
  const { trips, land } = await loadTrips(collections, videos);

  const places = meta.countries ? (await loadData("places.json")).countries : [];

  // --- facet state (URL params are the permalink API: y (a year, a month as 2024-03 or a day),
  // c, p, l, w (a week of the calendar, 2024-9); the title stays local)
  const params = new URLSearchParams(location.search);
  const state = { y: params.get("y") || "", c: params.get("c") || "", l: params.get("l") || "",
    p: params.get("p") || "", title: "",
    week: /^\d{4}-\d{1,2}$/.test(params.get("w") || "") ? params.get("w") : null, shown: 0 };
  const phone = window.matchMedia("(max-width: 640px)");
  const oneColumn = window.matchMedia("(max-width: 1073px)");       // as in app.css
  const filtered = () => Boolean(state.y || state.c || state.p || state.l || state.title || state.week);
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

  const fp = document.getElementById("f-place");
  const inPlace = new Map();       // country code -> ids of its streams, layovers included
  const countryName = countryNamer();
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
    history.replaceState(null, "", p.size ? `?${p}` : location.pathname);
    state.shown = firstRows();
    render();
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
    const now = new Date(), year = String(now.getFullYear());
    const day = `-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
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
    thisDay.hidden = !onThisDay || filtered();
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
    ft.placeholder = phone.matches ? say("filter {n} titles and their chapters", { n: all }) : say("filter titles and chapters");
    const hits = pat ? entries.reduce((n, [id]) => n + chapterHits(id, pat).length, 0) : 0;
    document.getElementById("f-count").textContent =
      [entries.length === all ? plural(all, "video") : say("{n} of {all}", { n: entries.length, all: plural(all, "video") }),
        hits ? plural(hits, "chapter matches", "chapters match") : "",
        state.week ? say("week from {day}", { day: weekStart(...state.week.split("-").map(Number)) }) : ""].filter(Boolean).join(", ");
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
    none.hidden = entries.length > 0;
    none.textContent = say(all ? "No stream fits these filters." : "No streams here yet.");
    const step = oneColumn.matches ? PHONE_STEP : ROWS;
    showMore(document.getElementById("more"), entries.length - state.shown, step,
      () => { state.shown += step; render(); });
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
