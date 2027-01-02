// Every trip and series on one page, or one of them: its days with their pictures, what happened on a day
// (data/chapters/<collection>.json), route, challenges, words and moments. ?c= (the collection's slug) and &d= (a
// date) are the permalink, ?y= a year of the page with all. A trip opens on its first day, never on the last
// one: that is when private things slip out.
"use strict";

const MONTHS_FROM = 62;      // a trip of more days than this is drawn by month
const LISTED = 5;            // challenges shown before "Show more"
const CARDS_HERE = 6;        // moments shown; the Moments page has all
const CHAPTERS = 8;          // of one part of a day before "Show more"; a day has about 20
const FEW_TILES = 12;        // trips that somebody checked; more of them are picked by year
const NAMED_BAR = 18;        // days; a shorter stay has no room for its name in the year
const CHIP = { width: 96, height: 56 };      // the small route on the picture of a trip

(async function () {
  const json = (n) => loadData(`${n}.json`);
  const [meta, videos, collections] = await Promise.all(["meta", "videos", "collections"].map(json));
  mountPage(meta, "Trips", collections);
  const byId = (id) => document.getElementById(id);
  if (!meta.recap) {                           // an old link; the tab is hidden
    byId("trip-note").textContent = say("No trips yet.");
    return;
  }
  const [recap, { trips }, moments, counters, placed] = await Promise.all([json("recap"), loadTrips(collections, videos),
    meta.moments ? json("moments") : [], meta.counters ? json("counters") : [], meta.countries ? json("places") : {}]);
  const { card, rest } = momentCards(videos, trips);
  const countryName = countryNamer();
  const firstDay = (r) => (r.days.length ? r.days[0][0] : ""), lastDay = (r) => (r.days.length ? r.days[r.days.length - 1][0] : "");
  // under 0 stand the challenges that belong to no trip (D-261): "The numbers" shows those
  const all = Object.entries(recap).filter(([cid]) => collections[cid]).map(([cid, r]) => ({ ...r, cid: Number(cid), slug: collections[cid].slug,
    title: collections[cid].title, isTrip: collections[cid].kind === "trip", found: collections[cid].found || 0,
    way: trips.find((t) => t.cid === Number(cid)) || null }))
    .sort((a, b) => b.isTrip - a.isTrip || lastDay(b).localeCompare(lastDay(a)));
  const townsOf = new Map();                   // stream -> the towns it was in
  for (const [, name, , , ids] of placed.towns || []) for (const id of ids) townsOf.set(id, [...(townsOf.get(id) || []), name]);
  const landsOf = (id) => (placed.countries || []).filter((c) => c[4].includes(id)).map(([code, name]) => countryName(code, name));
  const site = meta.site.title || say("Archive");

  let current = null;        // {t, date, chapters, row, box, drawDay} of the trip on the page

  function turn() {
    const asked = new URLSearchParams(location.search), t = all.find((x) => x.slug === asked.get("c"));
    current = null;
    if (t && t.found && !t.loaded) {            // its days and places are in a file of its own
      loadFound(collections, videos, t.slug).then((way) => { Object.assign(t, { way, loaded: true }); turn(); });
      return;
    }
    byId("trips-all").hidden = Boolean(t);
    byId("trip-one").hidden = !t;
    byId("trip-note").textContent = "";
    if (t) show(t, asked.get("d"));
    else overview(asked.get("y"));
  }

  const inTrip = (t) => (id) => videos[id].cols.includes(t.cid);

  // The stream whose picture stands for some: one with a chosen moment, else the longest.
  function faceOf(among) {
    const chosen = moments.filter((m) => videos[m.v]?.pic && among(m.v)).sort((a, b) => (b.start || 0) - (a.start || 0));
    return chosen.length ? chosen[0].v : longest(Object.keys(videos).filter(among));
  }
  const longest = (ids) => ids.filter((id) => videos[id].pic).reduce((best, id) => (best === null || videos[id].dur > videos[best].dur ? id : best), null);
  const picture = (id, sizes) => (id === null ? elem("span", "no-pic") : sizedPicture(id, videos[id], sizes));
  const kilometres = (t) => (t.way && t.way.km ? `${fmtN(t.way.km)} km` : "");

  // --- all of them -------------------------------------------------------------------

  function overview(asked) {
    const real = all.filter((t) => t.isTrip), counted = real.length ? real : all, drawn = counted.filter((t) => !t.found && t.way && t.way.days).length;
    const yearsOf = (t) => new Set(t.days.map(([d]) => d.slice(0, 4))), years = [...new Set(all.flatMap((t) => [...yearsOf(t)]))].sort().reverse();
    const year = years.includes(asked) ? asked : "", name = say(real.length ? "Trips" : "Series"), sum = (of) => counted.reduce((n, t) => n + of(t), 0);
    document.title = `${name} \u2014 ${site}`;
    byId("trips-title").textContent = real.length ? plural(counted.length, "trip") : plural(counted.length, "series", "series");
    byId("trips-sum").textContent = [`${plural(new Set(counted.flatMap((t) => t.days.map(([d]) => d))).size, "day")}, ${plural(sum((t) => t.streams), "stream")}.`,
      drawn ? say(drawn === 1 ? "One of them is on the map." : "{n} of them are on the map.", { n: drawn }) : ""].filter(Boolean).join(" ");
    // What a program found stays folded below the trips that somebody knows (D-283). Few of those need no years to pick from.
    const found = all.some((t) => t.found === 1), known = all.filter((t) => t.found !== 1), few = found && known.length <= FEW_TILES;
    const pick = few ? [] : years.filter((y) => known.some((t) => yearsOf(t).has(y)));
    byId("trips-years").replaceChildren(...(pick.length < 2 ? [] : ["", ...pick]).map((y) => {
      const b = elem("button", "pill", y ? yearName(y) : say("All"));
      b.type = "button";
      b.setAttribute("aria-pressed", String(y === year));
      b.addEventListener("click", () => {
        history.replaceState(null, "", y ? `?y=${y}` : location.pathname);
        overview(y);
        byId("trips-years").querySelector('[aria-pressed="true"]').focus({ preventScroll: true });
      });
      return b;
    }));
    byId("trips-time").hidden = byId("trips-list").hidden = !found;
    if (found) everyYear(real, years.filter((y) => real.some((t) => yearsOf(t).has(y))), year);
    const shown = known.filter((t) => few || !year || yearsOf(t).has(year)), grid = (some) => {
      const box = elem("div", "trip-grid");
      box.append(...some.map(tripCard));
      return box;
    };
    const [first, others] = [shown.filter((t) => t.isTrip), shown.filter((t) => !t.isTrip)];
    byId("trips-cards").replaceChildren(...[first.length && grid(first), others.length && real.length && elem("h3", "", say("Series")), others.length && grid(others)].filter(Boolean));
    byId("trips-hint").replaceChildren(...(drawn ? [say("Press a trip for its days."), " ",
      iconed(pageLink("map.html?v=trips", say("Open the map")), "globe")] : []));
  }

  // Every year as a bar of its days, and below the chosen one trip by trip: the overview that a few cards are not.
  function everyYear(real, years, chosen) {
    const open = years.includes(chosen) ? chosen : years[0], of = (y) => real.filter((t) => lastDay(t) >= `${y}-01-01` && firstDay(t) <= `${y}-12-31`);
    const rows = years.map((y) => {
      const b = elem("button", "year-row"), bar = elem("span", "year-bar"), from = Date.parse(`${y}-01-01`), long = Date.parse(`${Number(y) + 1}-01-01`) - from;
      const mine = of(y), share = (date, more) => Math.min(1, Math.max(0, (Date.parse(date) + more - from) / long)) * 100;
      for (const t of mine) {
        const a = share(firstDay(t), 0), z = share(lastDay(t), 864e5), one = elem("span", t.found === 1 ? "" : "marked", (z - a) * 3.65 >= NAMED_BAR ? t.title.replace(/, [^,]*$/, "") : "");
        one.style.left = `${a.toFixed(2)}%`;
        one.style.width = `${(z - a).toFixed(2)}%`;
        one.title = `${t.title}, ${dateSpan(firstDay(t), lastDay(t), false)}`;
        bar.append(one);
      }
      b.type = "button";
      b.setAttribute("aria-pressed", String(y === open));
      b.setAttribute("aria-label", `${yearName(y)}, ${plural(mine.length, "trip")}`);
      b.append(elem("b", "", yearName(y)), bar, elem("span", "side-meta", fmtN(mine.length)));
      b.addEventListener("click", () => {
        history.replaceState(null, "", `?y=${y}`);
        overview(y);
        byId("trips-time").querySelector(`[aria-pressed="true"]`).focus({ preventScroll: true });
      });
      return b;
    });
    const months = elem("div", "year-row months"), names = elem("span", "year-bar");
    names.append(...Array.from({ length: 12 }, (_, m) => elem("span", "", dayWords(`2026-${String(m + 1).padStart(2, "0")}-01`, { month: "short" }))));
    months.setAttribute("aria-hidden", "true");
    months.append(elem("b"), names, elem("span", "side-meta"));
    const fold = (id, name, more, ...inside) => {
      const box = byId(id), head = elem("summary");
      head.append(elem("h3", "", name), " ", elem("span", "side-meta", more));
      box.replaceChildren(head, ...inside);
      if (chosen) box.open = true;                    // who asks for a year asks for what is in here
    };
    const by = real.filter((t) => t.found === 1).length;
    fold("trips-time", say("Away from home, year by year"), say("{n} of {trips} found by the program", { n: fmtN(by), trips: plural(real.length, "trip") }), months, ...rows);
    const list = of(open).sort((a, b) => firstDay(b).localeCompare(firstDay(a))), groups = [];
    for (const t of list) {
      const key = (t.away || [t.slug])[0];
      if (groups.length && groups[groups.length - 1].key === key) groups[groups.length - 1].trips.push(t);
      else groups.push({ key, away: t.away, trips: [t] });
    }
    fold("trips-list", say("The trips of {year}", { year: yearName(open) }), plural(list.length, "trip"), ...groups.map(({ away, trips: some }) => {
      const box = elem("section", "journey"), ol = elem("ul");
      if (away && some.length > 1) box.append(elem("h4", "", `${dateSpan(away[0], away[1])}: ${say("{days} away from home", { days: plural(away[2], "day") })}, ${plural(away[3], "country", "countries")}`));
      ol.append(...some.map(tripLine));
      box.append(ol);
      return box;
    }), robotNote(list));
  }

  function tripLine(t) {
    const li = elem("li"), a = pageLink(`?c=${encodeURIComponent(t.slug)}`, t.title), lands = (t.countries || []).map(([code, name]) => countryName(code, name));
    a.dataset.here = "";
    li.append(elem("span", "side-meta when", t.days.length ? dateSpan(firstDay(t), lastDay(t), false) : ""), a,
      elem("span", "side-meta lands", lands.length > 1 || lands.length && !t.title.startsWith(lands[0]) ? lands.join(", ") : ""),
      elem("span", "side-meta", plural(t.days.length, "day")), ...(t.found === 1 ? [foundSign()] : []));
    return li;
  }

  function robotNote(list) {
    const p = elem("p", "hint");
    if (list.some((t) => t.found === 1)) p.append(foundSign(), " ", say("The program found these trips in the titles, dates and countries of the streams. Nobody checked them yet: open one and say what is not right."));
    return p;
  }

  function tripCard(t) {
    const box = elem("div", "door panel trip-card"), a = pageLink(`?c=${encodeURIComponent(t.slug)}`, t.title), lands = (t.countries || []).map(([code, name]) => countryName(code, name));
    a.className = "all-of-it";
    a.dataset.here = "";
    box.append(picture(faceOf(inTrip(t)), "(max-width: 640px) 40vw, (max-width: 1100px) 50vw, 400px"));
    if (t.way && t.way.days) {
      const chip = elem("span", "way-chip");
      chip.append(miniMap({ ...CHIP, pad: 7, bbox: t.way.bbox, land: [], trips: [t.way], label: say("the route of {trip}", { trip: t.title }) }).svg);
      box.append(chip);
    }
    box.append(a, elem("span", "side-meta", t.days.length ? dateSpan(firstDay(t), lastDay(t)) : ""),
      elem("span", "card-lands", lands.length > 4 ? say("{names} and {n} more", { names: lands.slice(0, 3).join(", "), n: lands.length - 3 }) : lands.join(", ")),
      elem("span", "side-meta", [[t.days.length ? plural(t.days.length, "day") : "", plural(t.streams, "stream"), kilometres(t)].filter(Boolean).join(", "), later(t)].filter(Boolean).join(". ")));
    return box;
  }

  // The newest days of a trip wait like its route does (D-107); the first page counts them at once.
  function later(t) {
    return t.later ? plural(t.later, "newer video will be counted here in some days.", "newer videos will be counted here in some days.") : "";
  }

  // --- one of them -------------------------------------------------------------------

  function show(t, date) {
    document.title = `${t.title} \u2014 ${site}`;
    byId("trip-title").textContent = t.title;
    byId("trip-when").textContent = [t.days.length ? dateSpan(firstDay(t), lastDay(t)) : "", t.countries ? countries(t.countries) : ""].filter(Boolean).join(", ");
    byId("trip-sums").replaceChildren(`${[say("{n} hours live", { n: Math.round(t.hours) }), plural(t.streams, "stream"), kilometres(t),
      t.words ? say("{n} words", { n: bigN(t.words) }) : ""].filter(Boolean).join(", ")}. `, hereLink(location.pathname, say(t.isTrip ? "All trips" : "All series"), "to-all"));
    byId("trip-note").replaceChildren(...[later(t), t.found === 1 && foundNote(t)].filter(Boolean));
    const like = all.filter((x) => x.isTrip === t.isTrip), at = like.indexOf(t);
    const many = like.length > 1;
    byId("trip-before").replaceChildren(...(many ? [neighbour(like[at + 1], false, t.isTrip)] : []));
    byId("trip-after").replaceChildren(...(many ? [neighbour(like[at - 1], true, t.isTrip)] : []));

    const byDay = t.days.length > 0 && spanOf(t) <= MONTHS_FROM, way = route(t);
    const day = byDay ? elem("section", "panel stat-box box-day") : null, row = byDay && t.days.length > 1 ? dayRow(t) : null;
    byId("trip-days").replaceChildren(...(row ? [row] : []));
    const told = [challenges(t), said(t)].filter(Boolean);
    const columns = [day || (t.days.length ? hoursByMonth(t) : null), way && way.box].filter(Boolean);
    byId("trip-cols").replaceChildren(...columns, ...(columns.length < 2 && (t.challenges || t.said) ? [told.shift()] : []));       // "None so far" is no neighbour for a day
    byId("trip-told").replaceChildren(...told, ...counted(t));
    showMoments(t);
    if (!day) return;
    day.id = "the-day";
    current = { t, box: day, row, drawDay: way && way.drawDay, chapters: {}, date: t.days.some(([d]) => d === date) ? date : t.days[0][0] };
    openTrip(current);
  }

  function foundNote(t) {
    const p = elem("span", "found-note");
    p.append(foundSign(), " ", say("The program found this trip in the titles and dates of the streams. Nobody checked it yet."), " ", meta.ask_trips === true
      ? changeButton(say("Is that right?"), { kind: "trip", trip: t.slug, title: t.title, first: firstDay(t), last: lastDay(t), about: t.title }, () => byId("trip-note")) : "");
    return p;
  }

  function hereLink(href, text, cls) {
    const a = pageLink(href, text);
    a.className = cls;
    a.dataset.here = "";
    return a;
  }

  // The trip before or after this one, with its picture; a pale box says that there is none.
  function neighbour(t, later, isTrip) {
    if (!t) return elem("span", "neighbour none", say(isTrip ? (later ? "the newest trip" : "the first trip") : later ? "the newest series" : "the first series"));
    const a = hereLink(`?c=${encodeURIComponent(t.slug)}`, "", "neighbour"), text = elem("span");
    const which = say(isTrip ? (later ? "the next trip" : "the trip before") : later ? "the next series" : "the series before");
    a.setAttribute("aria-label", `${which} ${t.title}`);              // on a phone only its arrow is seen
    text.append(elem("small", "", which), " ", elem("b", "", t.title));
    a.append(...(later ? [text, picture(faceOf(inTrip(t)), "72px"), arrowSign(true)] : [arrowSign(false), picture(faceOf(inTrip(t)), "72px"), text]));
    return a;
  }

  // "South Korea, number 2 in this archive"; "Austria, Hungary and 2 more, one of them new". The number
  // is 0 for a country seen before and -1 when nobody knows whether it was new.
  function countries(list) {
    const names = list.map(([code, name]) => countryName(code, name));
    if (list.length === 1) {
      if (list[0][2] < 0) return names[0];
      return list[0][2] ? say("{country}, number {n} in this archive", { country: names[0], n: list[0][2] })
        : say("{country}, not for the first time", { country: names[0] });
    }
    const fresh = list.filter((c) => c[2] > 0).length;
    const some = names.length > 4 ? say("{names} and {n} more", { names: names.slice(0, 3).join(", "), n: names.length - 3 }) : names.join(", ");
    return some + (fresh ? `, ${say(fresh === list.length ? "all of them new" : fresh === 1 ? "one of them new" : "{n} of them new", { n: fresh })}` : "");
  }

  // --- the row of its days ------------------------------------------------------------

  const at = (d) => new Date(`${d}T00:00:00Z`), addDays = (d, n) => new Date(+at(d) + n * 864e5).toISOString().slice(0, 10);
  const spanOf = (t) => (at(lastDay(t)) - at(firstDay(t))) / 864e5 + 1;

  // One tab a day with a stream, and one pale box for the days between two of them.
  function dayRow(t) {
    const row = elem("div", "day-row");
    row.setAttribute("role", "tablist");
    row.setAttribute("aria-label", say("the days"));
    let before = "";
    for (const [date, hours] of t.days) {
      const off = before ? (at(date) - at(before)) / 864e5 - 1 : 0;
      if (off) {
        const gap = elem("span", "day-off"), from = addDays(before, 1);
        gap.setAttribute("role", "presentation");
        gap.append(elem("i", "", off === 1 ? say("no stream") : plural(off, "day without a stream", "days without a stream")),
          elem("span", "side-meta", off === 1 ? shortDay(from) : `${shortDay(from)} - ${shortDay(addDays(date, -1))}`));
        row.append(gap);
      }
      before = date;
      row.append(dayTab(t, date, hours));
    }
    row.addEventListener("keydown", (e) => {
      const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key], to = step && t.days[t.days.findIndex(([d]) => d === current.date) + step];
      if (!to) return;
      e.preventDefault();
      press(to[0]);
      row.querySelector('[aria-selected="true"]').focus({ preventScroll: true });
    });
    return row;
  }

  function dayTab(t, date, hours) {
    const { ids, number } = dayOf(t, date), b = elem("button", "day-tab"), pic = elem("span", "day-pic");
    b.type = "button";
    b.dataset.day = date;
    b.setAttribute("role", "tab");
    b.setAttribute("aria-controls", "the-day");
    pic.append(picture(longest(ids), "220px"), elem("span", "clip-len", say("{n} h", { n: hours.toFixed(1) })));
    const name = elem("span", "day-name");
    name.append(...(number == null ? [elem("b", "", shortDay(date))] : [elem("b", "", say("Day {n}", { n: number })), ` ${shortDay(date)}`]));
    b.append(pic, name, elem("span", "side-meta", whereOf(ids)));
    b.addEventListener("click", () => press(date));
    return b;
  }

  // Its towns; where none is known, its countries.
  function whereOf(ids) {
    const of = (get) => [...new Set(ids.flatMap((id) => get(Number(id)) || []))], towns = of((id) => townsOf.get(id));
    return (towns.length ? towns : of(landsOf)).slice(0, 2).join(", ");
  }

  // --- one day -----------------------------------------------------------------------

  async function openTrip(mine) {
    mine.box.hidden = true;                       // until its chapters are here
    mine.chapters = await loadData(`chapters/${mine.t.cid}.json`, mine.chapters);
    if (mine !== current) return;                 // another trip was chosen meanwhile
    mine.box.hidden = false;
    showDay();
  }

  // The streams of a day in the order of their parts, and the number the day has in the trip.
  function dayOf(t, date) {
    const of = (id) => (t.way && t.way.videos[id]) || {};
    const ids = Object.keys(videos).filter((id) => videos[id].date === date && videos[id].cols.includes(t.cid))
      .sort((a, b) => (of(a).part || 0) - (of(b).part || 0) || a - b);
    const numbered = ids.find((id) => of(id).day != null);
    return { ids, part: (id) => of(id).part || ids.indexOf(id) + 1, number: numbered ? of(numbered).day : null };
  }

  function showDay() {
    const { t, date, box, row, drawDay, chapters } = current;
    const n = t.days.findIndex(([d]) => d === date), { ids, part, number } = dayOf(t, date);
    const lines = t.way && t.way.days && number != null && t.way.days[number];
    const text = longDay(date), name = number != null ? say("Day {n}", { n: number }) : text;
    const head = elem("div", "side-head");
    const step = (to, sign, label) => {
      const b = elem("button", "", sign);
      b.type = "button";
      b.setAttribute("aria-label", label);
      b.disabled = !t.days[to];
      b.addEventListener("click", () => {
        press(t.days[to][0]);
        const same = box.querySelector(`[aria-label="${label}"]`);        // the box is drawn anew
        (same.disabled ? box.querySelector(".steps button:enabled") : same).focus({ preventScroll: true });
      });
      return b;
    };
    const way = lines && t.way.ways && t.way.ways[number], went = way && (way.length > 1 || way[0].length > 2) ? wentLine(t.way, number) : null;      // a day in one town is said already
    head.append(elem("h2", "", name), elem("span", "side-meta", [number != null ? text : "", went ? "" : whereOf(ids), say("{n} h live", { n: t.days[n][1].toFixed(1) }),
      lines && !guessed(t.way, number) ? kmDrawn(dayKm(lines), t.way.cut) : ""].filter(Boolean).join(", ")));
    if (row) {
      const steps = elem("span", "steps");
      steps.append(step(n - 1, "<", say("the day before")), step(n + 1, ">", say("the day after")));
      head.append(steps);
    }
    const links = elem("div", "day-links");
    if (lines) links.append(iconed(pageLink(`map.html?${new URLSearchParams({ c: t.slug, d: number })}`, say("{day} on the map", { day: name })), "globe"));
    links.append(pageLink(`index.html?${new URLSearchParams({ c: t.slug, y: date })}`,
      say(ids.length === 1 ? "Its stream in the list" : "Its streams in the list")));
    box.setAttribute("aria-label", name);
    box.replaceChildren(head, ...(went ? [went] : []), ...ids.map((id) => dayPart(id, ids.length > 1 ? say("Part {n}", { n: part(id) }) : "", chapters[id] || [])), links);
    if (row) {
      box.setAttribute("role", "tabpanel");
      for (const b of row.querySelectorAll("[data-day]")) {
        const on = b.dataset.day === date;
        b.setAttribute("aria-selected", String(on));
        b.tabIndex = on ? 0 : -1;                  // the arrow keys go to the others
        if (on) row.scrollLeft = b.offsetLeft - row.offsetLeft - (row.clientWidth - b.offsetWidth) / 2;
      }
    }
    if (drawDay) drawDay(lines ? number : null);
  }

  // What happened in one part. Without chapters it says its title instead.
  function dayPart(id, name, chapters) {
    const v = videos[id], box = elem("div", "day-part"), list = elem("ul", "day-chapters"), more = elem("div", "more");
    if (name) {
      const head = elem("p", "side-meta");
      head.append(elem("b", "", name), `, ${[fmtTs(v.dur), chapters.length ? plural(chapters.length, "chapter") : say("no chapters")].join(", ")}`);
      box.append(head);
    }
    const row = (t, text) => {
      const li = elem("li");
      li.append(videoLink(v, t, "at", fmtTs(t)), elem("span", "chapter", text), playButton(v, t, text));
      list.append(li);
    };
    let shown = 0;
    const grow = (n) => {
      for (const [t, text] of chapters.slice(shown, shown + n)) row(t, text);
      shown += n;
      showMore(more, chapters.length - shown, chapters.length, () => grow(chapters.length));
    };
    const alone = byId("trip-cols").childElementCount < 2 && matchMedia("(min-width: 1100px)").matches;      // then they stand in two columns (app.css)
    if (chapters.length) grow(alone ? 2 * CHAPTERS : CHAPTERS);
    else row(0, streamName(v).name);
    box.append(list, more);
    return box;
  }

  function press(date) {
    history.replaceState(null, "", `?${new URLSearchParams({ c: current.t.slug, d: date })}`);
    current.date = date;
    showDay();
  }

  // --- route, and hours per month -----------------------------------------------------

  function route(t) {
    if (!t.way || !t.way.days) return null;
    const { box, plot } = statBox(say("Route"), iconed(pageLink(`map.html?c=${encodeURIComponent(t.slug)}`, say("Open the map")), "globe"));
    box.classList.add("box-route");
    const { svg, path } = miniMap({ width: 560, height: 400, bbox: t.way.bbox, land: t.way.land, trips: [t.way],
      label: say("the route of {trip}", { trip: t.title }), named: true });
    // the day that is open is drawn once more, bright, over the others; its places are larger
    const way = svg.querySelector(".way"), today = svg.appendChild(svgElem("path", { class: "today" }));
    const drawDay = (number) => {
      way.classList.toggle("faint", number !== null);
      today.setAttribute("d", number === null ? "" : path(dayLines(t.way, number), false));
      for (const dot of way.querySelectorAll(".stop")) dot.classList.toggle("on", dot.dataset.days.split(" ").includes(String(number)));
    };
    plot.appendChild(svg);
    if (t.way.cut) box.append(elem("p", "hint", say("The map leaves out the nights.")));
    const fan = fanLine(t.way);
    if (fan) box.append(fan);
    return { box, drawDay };
  }

  // The months of a long trip, as bars() takes them: `of` = [[date, value, streams], ...].
  function byMonth(t, of) {
    const live = new Map(), rows = [];
    for (const [d, h, n] of of) {
      const m = live.get(d.slice(0, 7)) || [0, 0];
      live.set(d.slice(0, 7), [m[0] + h, m[1] + n]);
    }
    for (let m = firstDay(t).slice(0, 7); m <= lastDay(t).slice(0, 7);) {
      const [h, n] = live.get(m) || [0, 0];
      rows.push([dayWords(`${m}-01`, { month: "long", year: "numeric" }), h, n ? `index.html?c=${encodeURIComponent(t.slug)}&y=${m}` : null, plural(n, "stream"),
        dayWords(`${m}-01`, { month: "short", year: "numeric" })]);
      const [y, k] = m.split("-").map(Number);
      m = k === 12 ? `${y + 1}-01` : `${y}-${String(k + 1).padStart(2, "0")}`;
    }
    return rows;
  }

  function hoursByMonth(t) {
    const { box, plot } = statBox(say("Hours live per month"), say("press a month for its streams"));
    bars(plot, byMonth(t, t.days), word("{n} h"), { every: true, short: (n) => (n < 1 ? n.toFixed(1) : fmtN(Math.round(n))), full: (n) => n.toFixed(1) });
    return box;
  }

  // --- challenges --------------------------------------------------------------------

  function challenge(c, t) {
    const v = videos[c.v], day = v && t.way && t.way.videos[c.v] && t.way.videos[c.v].day;
    return challengeRow(c, v, !v ? "" : day != null ? say("Day {n}.", { n: day }) : v.date ? `${longDay(v.date)}.` : "");
  }

  // "3 of 6, one failed, 2 not finished". `count_failed = false`: how many were done, and no number of the others.
  function tallied(list) {
    const n = (status) => list.filter((c) => c.status === status).length;
    const [done, failed, open] = [n("done"), n("failed"), n("open")];
    if (features.count_failed === false) return done ? say("{n} done", { n: done }) : "";
    return [say("{n} of {all}", { n: done, all: list.length }), failed ? say(failed === 1 ? "one failed" : "{n} failed", { n: failed }) : "",
      open ? say(open === 1 ? "one not finished" : "{n} not finished", { n: open }) : ""].filter(Boolean).join(", ");
  }

  function challenges(t) {
    const ask = t.isTrip ? changeButton(say("Suggest a challenge"), { kind: "challenge", trip: t.slug, about: t.title }, (b) => b.closest("section")) : "";
    if (!t.challenges && !ask) return null;
    const { box, plot } = statBox(say("Challenges"), t.challenges ? tallied(t.challenges) : "");
    if (ask) box.firstChild.append(ask);
    if (!t.challenges) {
      plot.append(elem("span", "side-meta", say("None so far.")));
      return box;
    }
    const list = elem("ol", "challenges");
    const more = elem("div", "more");
    let shown = 0;
    const add = (n) => {
      list.append(...t.challenges.slice(shown, shown + n).map((c) => challenge(c, t)));
      shown += n;
      showMore(more, t.challenges.length - shown, t.challenges.length, () => add(t.challenges.length));
    };
    add(LISTED);
    plot.append(list, more);
    return box;
  }

  // --- counters ----------------------------------------------------------------------

  function counted(t) {
    return counters.filter((c) => c.trips[t.cid]).map((c) => {
      const [n, days] = c.trips[t.cid], by = new Map(days), day = (v) => t.way && t.way.videos[v] && t.way.videos[v].day;
      const rows = t.days.length < 2 ? [] : spanOf(t) > MONTHS_FROM ? byMonth(t, t.days.map(([d, , streams]) => [d, by.get(d) || 0, streams]))
        : t.days.map(([d]) => { const { number } = dayOf(t, d); return [longDay(d), by.get(d) || 0, () => press(d), "", number != null ? String(number) : shortDay(d)]; });
      const at = (c.at || []).filter(([v]) => videos[v] && videos[v].cols.includes(t.cid)).map(([v, s]) =>
        [videos[v], s, `${day(v) != null ? say("Day {n}", { n: day(v) }) : videos[v].date ? longDay(videos[v].date) : say("undated")}, ${fmtTs(s)}`]);
      return countBox(c, n, rows, { at, link: c.every && pageLink(`words.html?${new URLSearchParams({ q: c.q, c: t.slug })}`, say("said {n} times", { n })) });
    });
  }

  // --- words, moments ----------------------------------------------------------------

  function said(t) {
    if (!t.said) return null;
    const { box, plot } = statBox(say(t.isTrip ? "The words of this trip" : "The words of this series"), say("and how often each was said"));
    plot.className = "pills";
    for (const [one, n, often] of t.said) {
      const a = pageLink(`words.html?q=${encodeURIComponent(one)}&c=${encodeURIComponent(t.slug)}`, `${one} `);
      a.className = "pill";
      a.append(elem("span", "", fmtN(n)));
      a.title = `${plural(n, "time")}, ${often ? say("{n} times as often as in other streams", { n: often }) : say("and in no other stream")}`;
      plot.appendChild(a);
    }
    return box;
  }

  function showMoments(t) {
    rest();
    const here = moments.filter((m) => videos[m.v] && videos[m.v].cols.includes(t.cid))
      .sort((a, b) => (videos[a.v].date || "").localeCompare(videos[b.v].date || "") || a.v - b.v || a.t - b.t);
    byId("trip-moments").hidden = !here.length;
    byId("trip-cards").replaceChildren(...here.slice(0, CARDS_HERE).map(card));
    const to = byId("to-moments");
    to.hidden = here.length <= CARDS_HERE || !t.isTrip;
    to.href = `moments.html?c=${encodeURIComponent(t.slug)}`;
    to.textContent = say("all {n} of this trip", { n: here.length });
  }

  staysHere(byId("trip-page"), turn);
  turn();
})();
