// Every year on one page with the numbers of the whole archive (stats.js), or one year (D-144, D-208): its
// numbers (data/years.json), its days as squares, the world with its countries in the order of the visits, then
// month by month. ?y= is the permalink of a year. &show=1 opens its show at once, for a streaming program's
// browser; without a year that of the newest.
"use strict";

const MOMENTS_HERE = 2;      // of one month before "Show more"
const BEST = 5;              // moments at the top
const PLAY_MS = 700;         // one country of "Play the year"
const RUN = 3;               // fewer days in a row are not worth a word
const WORLD_NEAR = 240;      // units of the map: it never shows less than this width

(async function () {
  const json = (n) => loadData(`${n}.json`);
  const [meta, videos, collections, timeline] = await Promise.all(["meta", "videos", "collections", "timeline"].map(json));
  mountPage(meta, "Year", collections);
  const byId = (id) => document.getElementById(id);
  const years = meta.years ? await json("years") : {}, all = Object.keys(years).sort().reverse();
  if (!all.length) {
    byId("year-note").textContent = say("No stream here has a day yet.");
    return;
  }
  const [{ trips }, moments, counters, placed] = await Promise.all([loadTrips(collections, videos), meta.moments ? json("moments") : [],
    meta.counters ? json("counters") : [], meta.countries ? json("places") : {}]), places = placed.countries || [];
  const countryName = countryNamer();
  const two = (n) => String(n).padStart(2, "0"), dayMonth = (d) => dayWords(d, { day: "numeric", month: "long" });
  const shortSpan = (a, b) => (language === "en" && a.slice(0, 7) === b.slice(0, 7) ? `${Number(a.slice(8))}-${shortDay(b)}` : `${shortDay(a)} - ${shortDay(b)}`);
  const monthName = (m, how = "long") => dayWords(`2024-${two(m)}-01`, { month: how });
  const runDays = (o) => new Intl.ListFormat(LANGUAGES[language].locale, { type: "conjunction" }).format(o.runs[1].map(([a, b]) => shortSpan(a, b)));
  const byDate = {};                                 // "2024-03" -> its streams, the oldest first
  for (const [id, v] of Object.entries(videos)) if (v.date) (byDate[v.date.slice(0, 7)] = byDate[v.date.slice(0, 7)] || []).push(id);
  for (const ids of Object.values(byDate)) ids.sort((a, b) => videos[a].date.localeCompare(videos[b].date) || a - b);

  let stop = () => {}, now = null;                   // ends what runs or waits for the year on the page; that year
  savesPicture(byId("save-picture"), () => now);
  byId("show-it").addEventListener("click", (e) => openShow(now, e.currentTarget, true));

  function turn() {
    const asked = new URLSearchParams(location.search), y = all.includes(asked.get("y")) ? asked.get("y") : asked.get("show") ? all[0] : "";
    stop();
    byId("years-all").hidden = Boolean(y);
    byId("year-one").hidden = !y;
    byId("year-note").textContent = "";
    if (y) draw(y);
    else overview();
  }

  // --- every year ------------------------------------------------------------------------------

  let numbers = null;                                // drawn once
  async function overview() {
    document.title = `${say("Years")} \u2014 ${meta.site.title || say("Archive")}`;
    if (numbers) return void (byId("year-note").textContent = numbers.note);
    byId("years-title").textContent = plural(all.length, "year");
    byId("years-since").textContent = say("since {day}. Press a year for its page, or let it play.", { day: longDay(years[all[all.length - 1]].first) });
    const large = all.length % 4 < 3 ? all.length % 4 : 0;       // so many are drawn large in lines of four (app.css)
    byId("year-cards").replaceChildren(...all.map((y, i) => yearCard(y, all.length > 4 && i < large)));
    numbers = await allNumbers(meta, videos, trips, counters, placed);
    byId("years-sums").replaceChildren(numbers.strip);
    byId("years-life").replaceChildren(numbers.stats.life ? lifeBox(numbers.stats, videos, meta.site.title || say("Archive")) : "");
    byId("years-numbers").replaceChildren(...numbers.boxes);
    if (location.hash === "#years-numbers") byId("years-numbers").scrollIntoView();      // they came after the browser had looked for them
    if (!byId("years-all").hidden) byId("year-note").textContent = numbers.note;
  }

  // The stream whose picture stands for a year: that of its best moment, else its longest.
  function faceOf(y) {
    const [top] = best(y);
    return top ? top.v : y.months.flatMap((m) => m.ids).filter((id) => videos[id].pic).reduce((long, id) => (long === null || videos[id].dur > videos[long].dur ? id : long), null);
  }

  function yearCard(year, large) {
    const y = gather(year), box = elem("div", "year-card"), words = elem("div", "on-pic"), text = elem("div"), face = faceOf(y), show = elem("button", "do-it");
    const lands = y.countries.length, began = y.o.first.slice(5, 7) !== "01" && year === all[all.length - 1];
    if (face !== null) box.append(sizedPicture(face, videos[face], `(max-width: 640px) 100vw, (max-width: 1100px) 50vw, ${large ? "(min-width: 1500px) 50vw, " : ""}33vw`));
    text.append(hereLink(year, y.name, "all-of-it"), elem("span", "", [plural(y.o.days, "day live", "days live"), lands ? plural(lands, "country", "countries") : "",
      y.runs ? say("so far") : "", began ? say("from {day}", { day: dayMonth(y.o.first) }) : ""].filter(Boolean).join(", ")));
    show.type = "button";
    playSign(show).append(elem("span", "", say("Show it")));
    show.setAttribute("aria-label", `${say("Show it")}: ${y.name}`);
    show.addEventListener("click", () => openShow(y, show, true));
    words.append(text, show);
    box.append(words);
    return box;
  }

  function hereLink(year, text, cls) {
    const a = pageLink(year ? `?y=${year}` : location.pathname, text);
    a.className = cls;
    a.dataset.here = "";
    return a;
  }

  // --- one year --------------------------------------------------------------------------------

  // The years with their pictures, the oldest first, between an arrow to the one before and one to the one after.
  function yearRow(year) {
    const row = elem("div", "years-row"), oldest = [...all].reverse(), at = oldest.indexOf(year);
    const arrow = (to, forward) => {
      if (!to) return elem("span", "step none");
      const a = hereLink(to, "", "step");
      a.setAttribute("aria-label", say(forward ? "the year after" : "the year before"));
      a.append(arrowSign(forward));
      return a;
    };
    for (const y of oldest) {
      const a = hereLink(y, "", "year-tile"), face = faceOf(gather(y));
      if (face !== null) a.append(sizedPicture(face, videos[face], "200px"));
      a.append(elem("b", "", yearName(y)));
      if (y === year) a.setAttribute("aria-current", "true");
      row.append(a);
    }
    byId("year-row").replaceChildren(arrow(oldest[at - 1], false), row, arrow(oldest[at + 1], true));
    byId("year-row").hidden = all.length < 2;
    const on = row.children[at];
    row.scrollLeft = on.offsetLeft - row.offsetLeft - (row.clientWidth - on.offsetWidth) / 2;
  }

  function draw(year) {
    now = gather(year);
    yearRow(year);
    document.title = `${now.name} \u2014 ${now.site}`;
    byId("year-title").textContent = now.name;
    byId("save-picture").textContent = say("Save as a picture");
    iconed(byId("save-picture"), "image");
    byId("year-when").textContent = now.when;
    byId("year-sums").textContent = sums(now);
    byId("all-years").replaceChildren(iconed(hereLink("", say("All years"), ""), "calendar"));
    byId("year-best").replaceChildren(...bestBox(now));
    const days = statBox(say("Every day of the year"), say("press a day for its streams"));
    days.plot.className = "day-grid-box";
    days.plot.append(now.days());
    if (now.months.length > 1) {
      const box = elem("section", "year-hours"), plot = elem("div");
      box.setAttribute("aria-label", say("Hours live per month"));
      box.append(elem("h3", "", say("Hours live per month")), plot);
      bars(plot, Array.from({ length: 12 }, (_, i) => now.months.find((m) => m.n === i + 1) || { n: i + 1, hours: 0 })
        .map((m) => [monthName(m.n), m.hours, m.hours ? m.link : null, m.hours ? plural(m.days, "day") : "", monthName(m.n, "short").slice(0, 3)]),
      word("{n} h"), { none: "" });
      days.box.append(box);
    }
    if (now.records) days.box.append(elem("p", "side-meta", now.records));
    byId("year-top").replaceChildren(...(now.countries.length ? [where(now)] : []), days.box);
    const seen = new Set(best(now).map((m) => String(m.v)));      // no picture stands on the page twice
    const cards = now.months.map((m) => month(m, seen));
    byId("year-months").replaceChildren(...(matchMedia("(max-width: 640px)").matches && now.runs ? cards.reverse() : cards));
    byId("year-rest").replaceChildren(...rest(now));
    byId("year-note").textContent = say("Counted when this site was last built.") + (now.o.silent
      ? ` ${say("A video without captions counts for hours and not for words ({n} of {all}).", { n: now.o.silent, all: now.o.videos - (now.o.absent || 0) })}` : "") + (now.o.absent
      ? ` ${say("{n} streams are not on YouTube: they count for hours, too.", { n: now.o.absent })}` : "");
  }

  // --- everything that the page and the show tell of a year ---------------------------------

  function gather(year) {
    const o = years[year], list = o.countries || [], runs = new Date().getFullYear() === Number(year);
    const names = new Map(list.map(([code, name]) => [code, countryName(code, name)]));
    const months = o.months.map(([hours, days], i) => {
      const n = i + 1, key = `${year}-${two(n)}`;
      return { n, key, name: monthName(n), hours, days, link: `index.html?y=${key}`, ids: byDate[key] || [],
        countries: list.filter((c) => c[4].includes(n)).map(([code]) => names.get(code)),
        moments: moments.filter((m) => (videos[m.v]?.date || "").startsWith(key))
          .sort((a, b) => videos[a.v].date.localeCompare(videos[b.v].date) || a.v - b.v || a.t - b.t) };
    }).filter((m) => m.days);
    return { o, year, months, name: yearName(year), site: meta.site.title || say("Archive"),
      when: runs ? say("so far, until {day}", { day: dayMonth(o.last) }) : dateSpan(o.first, o.last), runs,
      inARow: o.runs[0] >= RUN ? say("{n} of them in a row, {when}", { n: o.runs[0], when: runDays(o) }) : "",
      records: [o.runs[0] >= RUN ? say("{n} days in a row: {when}.", { n: o.runs[0], when: runDays(o) }) : "",
        o.longest.length && videos[o.longest[0][0]] ? say("The longest stream: {long}, on {day}.", { long: spanText(Math.floor(o.longest[0][1] / 60) * 60), day: dayMonth(videos[o.longest[0][0]].date) }) : ""].filter(Boolean).join(" "),
      nonstop: o.hours >= 48 ? say("{n} days without a pause", { n: Math.round(o.hours / 24) }) : "",
      countries: list.map(([code, , number, first, , v, n, hours, last]) => ({ code, name: names.get(code), fresh: number > 0, open: number < 0, first, last, v, n, hours })),
      days: () => dayGrid(year, o), world: (of) => worldMap(of), videos, features,
      trips: trips.filter((t) => Object.keys(t.videos).some((id) => (videos[id]?.date || "").startsWith(year)))
        .sort((a, b) => a.facts.last.localeCompare(b.facts.last)),
      challenges: o.challenges || [], said: o.said || [], wordLink: (w) => `words.html?${new URLSearchParams({ q: w, y: year })}`,
      counters: counters.map((c) => ({ c, n: (c.years.find(([y]) => y === year) || [])[1] })).filter((x) => x.n),
      longest: o.longest.filter(([id]) => videos[id]), pictures: (month, most, by) => pictures(month, most, by) };
  }

  // The longest stream with a picture of each week (or day) of a month, at most `most` of them.
  function pictures(m, most, by = weekOf) {
    const best = new Map();
    for (const id of m.ids) {
      const v = videos[id], at = by(v.date);
      if (v.pic && !(best.has(at) && videos[best.get(at)].dur >= v.dur)) best.set(at, id);
    }
    const kept = new Set([...best.values()].sort((a, b) => videos[b].dur - videos[a].dur).slice(0, most));
    return m.ids.filter((id) => kept.has(id));
  }

  function sums({ o, countries, trips: went }) {
    const fresh = countries.filter((c) => c.fresh).length, km = went.reduce((n, t) => n + (t.km || 0), 0);
    return [plural(o.days, "day live", "days live"), say("{n} hours", { n: fmtN(Math.round(o.hours)) }), countries.length ? plural(countries.length, "country", "countries") : "",
      fresh ? say(fresh === countries.length ? "all of them new" : fresh === 1 ? "one of them new" : "{n} of them new", { n: fresh }) : "",
      plural(o.streams, "stream"), o.words ? say("{n} words", { n: bigN(o.words) }) : "", km ? say("{n} km on trips", { n: fmtN(km) }) : ""].filter(Boolean).join(", ");
  }

  // --- its best moments ------------------------------------------------------------------------

  // Five chosen moments with a picture, of five streams: those for a new viewer first, then the newest.
  function best(y) {
    const all = y.months.flatMap((m) => m.moments).filter((m) => videos[m.v].pic).reverse(), of = new Map();
    for (const m of [...all.filter((x) => x.start), ...all]) if (of.size < BEST && !of.has(m.v)) of.set(m.v, m);
    return [...of.values()];
  }

  function bestBox(y) {
    const found = best(y);
    if (!found.length) return [];
    const box = elem("div", `best best-${found.length}`), title = elem("h2", "", say("The best of {year}", { year: y.name }));
    box.append(...found.map((m, n) => momentTile(m, videos[m.v], n ? "(max-width: 640px) 50vw, 25vw" : "(max-width: 640px) 100vw, 50vw",
      [shortDay(videos[m.v].date), ...countriesOf(m.v)].join(", "))));
    return [title, box];
  }

  // In which countries a stream was: none while it waits (D-107).
  function countriesOf(id) {
    return places.filter((c) => c[4].includes(Number(id))).map(([code, name]) => countryName(code, name));
  }

  // --- its days ------------------------------------------------------------------------------

  // Twelve rows of days, darker with more hours. A day off is a pale square and says nothing; a
  // day that has not come yet is none. The keyboard goes by months: their names are links.
  function dayGrid(year, o) {
    const grid = elem("div", "day-grid"), live = Object.entries(timeline).filter(([d]) => d.startsWith(`${year}-`));
    const shade = weekShader(live.map(([, d]) => d.hours));
    for (let m = 1; m <= 12; m++) {
      const row = elem("div"), long = new Date(Date.UTC(Number(year), m, 0)).getUTCDate(), name = monthName(m, "short").slice(0, 3);
      row.append(o.months[m - 1][1] ? pageLink(`index.html?y=${year}-${two(m)}`, name) : elem("span", "", name));
      for (let d = 1; d <= long; d++) {
        const date = `${year}-${two(m)}-${two(d)}`, on = timeline[date];
        const box = on ? pageLink(`index.html?y=${date}`, "") : elem(date > o.last ? "span" : "i");
        if (on) {
          box.dataset.level = shade(on.hours);
          box.title = `${dayMonth(date)}: ${say("{n} h live", { n: on.hours.toFixed(1) })}`;
          box.setAttribute("aria-label", box.title);
          box.tabIndex = -1;
        }
        row.append(box);
      }
      grid.append(row);
    }
    return grid;
  }

  // --- the world -----------------------------------------------------------------------------

  function where({ countries, o, year }) {
    const { box, plot } = statBox(say("Where it went"), iconed(pageLink(`map.html?${new URLSearchParams({ v: "countries", y: year })}`, say("on the map")), "globe"));
    const key = elem("div", "world-key"), part = (name, text) => {
      const s = elem("span", "", text);
      s.prepend(elem("b", name));
      return s;
    };
    const play = iconed(elem("button", "", say("Play the year")), "play"), told = elem("span", "world-now");
    play.type = "button";
    play.disabled = true;
    told.setAttribute("role", "status");
    if (countries.some((c) => c.fresh)) key.append(part("key-new", say("for the first time")));
    if (countries.some((c) => !c.fresh) && !countries.some((c) => c.open)) key.append(part("key-been", say("been there before")));
    const copy = iconed(elem("button", "", say("Copy the list")), "list");
    copy.type = "button";
    copy.title = say("one country in a line, with its flag, in the order of the visits");
    copy.addEventListener("click", () => copyLine(copy, countries.map((c) => `${c.name} ${flagOf(c.code)}`).join("\n"), say("Copied"), say("copy this list")));
    key.append(told, countries.length > 1 ? copy : "", play);
    plot.className = "world-box";
    const pills = elem("div", "pills");
    for (const c of countries) {
      const a = pageLink(`index.html?${new URLSearchParams({ y: year, p: c.code })}`, c.name);
      a.className = "pill";
      a.prepend(drawnFlag(c.code));
      if (c.fresh) a.prepend(elem("b", "key-new"));
      a.title = dayMonth(c.first);
      pills.append(a);
    }
    box.append(key, pills);
    if (o.later) box.append(elem("p", "side-meta", plural(o.later.length, "newer video tells its place in some days.", "newer videos tell their places in some days.")));
    // The outlines are the largest file of the page: only for whoever comes this far.
    let map = null, timer = 0;
    const seen = new IntersectionObserver(async (entries) => {
      if (!entries.some((e) => e.isIntersecting)) return;
      seen.disconnect();
      map = await worldMap(countries);
      plot.replaceChildren(map.svg);
      const tip = mapTip(plot), hours = (c) => (c.hours === undefined ? "" : plural(c.hours, "hour"));
      for (const [path, code, name] of map.lands) {
        const c = countries.find((x) => x.code === code);
        tip.on(path, c ? [c.name, c.n ? plural(c.n, "stream") : "", hours(c), !c.last || c.last === c.first ? dayMonth(c.first) : `${dayMonth(c.first)} \u2013 ${dayMonth(c.last)}`,
          c.fresh ? say("for the first time") : ""] : [countryName(code, name), say("not this year")],
        `country.html?c=${encodeURIComponent(code)}`, say("All about {name}", { name: c ? c.name : countryName(code, name) }));
      }
      zoomable(map.svg, plot);
      play.disabled = false;
    }, { rootMargin: "200px" });
    seen.observe(plot);
    const end = () => {
      clearInterval(timer);
      timer = 0;
      map.light(countries.length);
      told.textContent = "";
      play.textContent = say("Play the year");
    };
    play.addEventListener("click", () => {
      if (timer) return end();
      let n = 0;
      const next = () => {
        if (n === countries.length) return end();
        map.light(++n);
        told.textContent = `${countries[n - 1].name}, ${shortDay(countries[n - 1].first)}`;
      };
      timer = setInterval(next, PLAY_MS);
      play.textContent = say("Stop");
      next();
    });
    stop = () => { seen.disconnect(); clearInterval(timer); };
    return box;
  }

  // The world cut to where `countries` lie: {svg, light(n), lands: [[shape, code, name]]}, `n` of them lit in
  // their order. A country too small to see gets a ring.
  async function worldMap(countries) {
    const land = await landShapes(), svg = svgElem("svg", { class: "world", role: "img",
      "aria-label": say("the countries on a map: {names}", { names: countries.map((c) => c.name).join(", ") }) });
    const boxes = countries.map((c) => land.get(c.code)?.box).filter(Boolean);
    let [x0, y0, x1, y1] = boxes.length ? unionBox(boxes) : [0, 0, WORLD.w, WORLD.h];
    const width = Math.min(WORLD.w, Math.max(WORLD_NEAR, (x1 - x0) * 1.15, (y1 - y0) * 1.15 * WORLD.w / WORLD.h)), height = width * WORLD.h / WORLD.w;
    const inside = (at, size, whole) => Math.max(0, Math.min(whole - size, at));
    [x0, y0] = [inside((x0 + x1 - width) / 2, width, WORLD.w), inside((y0 + y1 - height) / 2, height, WORLD.h)];
    svg.setAttribute("viewBox", [x0, y0, width, height].map((n) => n.toFixed(1)).join(" "));
    const order = new Map(countries.map((c, i) => [c.code, i])), drawn = countries.map(() => []);
    const above = [], lands = [];                    // rings lie over the neighbours
    for (const [code, { d, box, name }] of land) {
      const i = order.get(code), path = svgElem("path", { d });
      svg.append(path);
      lands.push([path, code, name]);
      if (i === undefined) continue;
      path.dataset.name = countries[i].name;
      drawn[i].push(path);
      if (Math.max(box[2] - box[0], box[3] - box[1]) < width / 110) {
        above.push(svgElem("circle", { cx: (box[0] + box[2]) / 2, cy: (box[1] + box[3]) / 2, r: width / 170 }));
        drawn[i].push(above[above.length - 1]);
        lands.push([above[above.length - 1], code, name]);
      }
    }
    svg.append(...above);
    const light = (n) => drawn.forEach((parts, i) => {
      for (const p of parts) p.setAttribute("class", i >= n ? "dim" : countries[i].fresh ? "new" : "been");
    });
    light(countries.length);
    return { svg, light, lands };
  }

  // --- month by month ------------------------------------------------------------------------

  // Every month is as tall as the next: a picture, one line of countries, two lines and a foot. Two moments
  // as they happened; where there are fewer, the longest streams, pale and without a sign to play.
  function month(m, seen) {
    const box = elem("section", "panel month"), head = pageLink(m.link, ""), words = elem("span", "on-pic");
    const byLength = m.ids.filter((id) => streamName(videos[id]).part < 2).sort((a, b) => videos[b].dur - videos[a].dur);
    const face = byLength.find((id) => videos[id].pic && !seen.has(id)) || byLength.find((id) => videos[id].pic);
    box.setAttribute("aria-label", m.name);
    head.className = "month-head";
    head.tabIndex = -1;                              // its foot has the same link
    words.append(elem("h3", "", m.name), elem("span", "", hoursOnDays(m)));
    if (face) head.append(sizedPicture(face, videos[face], "(max-width: 640px) 100vw, 25vw"));
    head.append(words);
    const land = elem("div", "side-meta month-land", m.countries.join(", ") || "\u00a0"), list = elem("ul", "day-chapters"), foot = elem("div", "month-foot"), more = elem("span", "more");
    land.title = m.countries.join(", ");
    const row = (id, t, title, sign, cls) => {
      const li = elem("li", cls), link = videoLink(videos[id], t, "at", shortDay(videos[id].date)), name = elem("span", "chapter", title);
      link.title = say("Open at {time}", { time: fmtTs(t) });
      name.title = title;
      li.append(link, name, sign);
      list.append(li);
    };
    let shown = 0;
    const grow = (n) => {
      for (const { v: id, t, title } of m.moments.slice(shown, shown + n)) row(id, t, title, playButton(videos[id], t, title), "");
      shown += n;
      showMore(more, m.moments.length - shown, m.moments.length, () => {
        box.classList.add("grown");
        grow(m.moments.length);
      });
    };
    grow(MOMENTS_HERE);
    const used = new Set(m.moments.map((x) => String(x.v))), rest = byLength.filter((id) => !used.has(id));
    for (let n = m.moments.length; n < MOMENTS_HERE && rest.length; n++) {
      const id = rest.shift(), { name } = streamName(videos[id]);
      row(id, 0, n === m.moments.length ? say("The longest: {title}", { title: name }) : name, "", "pale");
    }
    foot.append(pageLink(m.link, say("Its streams")), more);
    box.append(head, ...(now.countries.length ? [land] : []), list, foot);
    return box;
  }

  // --- the rest ------------------------------------------------------------------------------

  function rest({ o, longest, trips: went, challenges, said, wordLink, counters: counts, year }) {
    const out = [];
    if (longest.length) {
      const rows = longest.map(([id, seconds, parts]) => [videoLink(videos[id], 0, "", streamName(videos[id]).name),
        [dayMonth(videos[id].date), parts > 1 ? plural(parts, "part") : ""].filter(Boolean).join(", "), fmtTs(seconds)]);
      out.push(recordBox(say("Longest streams"), rows));
    }
    if (o.week && o.days > 7 && out.length) {
      const day = dayMonth(weekStart(...o.week[0].split("-").map(Number)));
      out[0].append(pageLink(`index.html?w=${o.week[0]}`, say("The busiest week: {n} h, from {day}", { n: Math.round(o.week[1]), day })));
    }
    if (went.length) {
      out.push(recordBox(say("Trips"), went.map((t) => {
        const facts = t.facts.meta.split(" - ");
        return [pageLink(`trip.html?c=${encodeURIComponent(t.slug)}`, t.title), facts.slice(0, -1).join(", "), facts[facts.length - 1]];
      })));
    }
    if (challenges.length) {
      const { box, plot } = statBox(say("Challenges"), ""), list = elem("ol", "challenges");
      list.append(...challenges.map((c) => challengeRow(c, videos[c.v], [collections[c.c]?.title, videos[c.v]?.date && dayMonth(videos[c.v].date)].filter(Boolean).join(", ") + (c.note ? "." : ""))));
      plot.append(list, suggestChallenge());
      out.push(box);
    }
    if (said.length) {
      const { box, plot } = statBox(say("The words of this year"), say("and how often each was said"));
      plot.className = "pills";
      plot.append(...said.map(([one, n]) => {
        const a = pageLink(wordLink(one), `${one} `);
        a.className = "pill";
        a.append(elem("span", "", fmtN(n)));
        return a;
      }));
      out.push(box);
    }
    for (const { c, n } of counts) {
      const at = (c.at || []).filter(([v]) => (videos[v]?.date || "").startsWith(year)).map(([v, s]) => [videos[v], s, `${shortDay(videos[v].date)}, ${fmtTs(s)}`]);
      out.push(countBox(c, n, [], { at, link: c.every && pageLink(wordLink(c.q), say("said {n} times", { n })) }));
    }
    return out;
  }

  staysHere(byId("year-page"), turn);
  turn();
  if (new URLSearchParams(location.search).get("show")) openShow(now, byId("show-it"), false);
})();

// "227 h on 24 days"
const hoursOnDays = (m) => say("{hours} h on {days}", { hours: Math.round(m.hours), days: plural(m.days, "day") });
