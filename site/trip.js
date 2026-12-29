// The page of one trip or series: its numbers (data/recap.json), what happened on a day
// (data/chapters/<collection>.json), route, challenges, words and moments. ?c= (the
// collection's slug) and &d= (a date) are the permalink; without them the newest trip opens on
// its first day, never on the last one: that is when private things slip out.
"use strict";

const MONTHS_FROM = 62;      // a trip of more days than this is drawn by month
const LISTED = 5;            // challenges shown before "Show more"
const CARDS_HERE = 6;        // moments shown; the Moments page has all
const CHAPTERS = 8;          // of one part of a day before "Show more"; a day has about 20
const TILES_ON_PHONE = 2;    // the others stand at the end there

(async function () {
  const json = (n) => loadData(`${n}.json`);
  const [meta, videos, collections] = await Promise.all(["meta", "videos", "collections"].map(json));
  mountPage(meta, "Trips", collections);
  const byId = (id) => document.getElementById(id);
  if (!meta.recap) {                           // an old link; the tab is hidden
    byId("trip-note").textContent = say("No trips yet.");
    return;
  }
  const [recap, { trips }, moments, counters] = await Promise.all([json("recap"), loadTrips(collections, videos),
    meta.moments ? json("moments") : [], meta.counters ? json("counters") : []]);
  const { card, rest } = momentCards(videos, trips);
  const countryName = countryNamer();
  const lastDay = (r) => (r.days.length ? r.days[r.days.length - 1][0] : "");
  const all = Object.entries(recap).map(([cid, r]) => ({ ...r, cid: Number(cid), slug: collections[cid].slug,
    title: collections[cid].title, isTrip: collections[cid].kind === "trip",
    way: trips.find((t) => t.cid === Number(cid)) || null }))
    .sort((a, b) => b.isTrip - a.isTrip || lastDay(b).localeCompare(lastDay(a)));

  const pick = byId("f-trip");
  for (const t of all) pick.appendChild(new Option(t.title, t.slug));
  byId("f-trip-box").firstChild.textContent = `${say(all[0].isTrip ? "Another trip" : "Another series")} `;
  byId("f-trip-box").hidden = all.length < 2;
  const asked = new URLSearchParams(location.search);
  pick.value = all.some((t) => t.slug === asked.get("c")) ? asked.get("c") : all[0].slug;
  pick.addEventListener("change", () => {
    history.replaceState(null, "", `?c=${encodeURIComponent(pick.value)}`);
    show();
  });
  let current = null;        // {t, date, chapters, bars, box, drawDay} of the trip on the page

  // Somebody on a phone came for the moments: there they stand above the numbers.
  const phone = window.matchMedia("(max-width: 640px)");
  const order = () => {
    if (phone.matches) byId("tiles").before(byId("trip-moments"));
    else byId("trip-counted").after(byId("trip-moments"));
    const boxes = [...byId("tiles").children, ...byId("tiles-rest").children];
    byId("tiles").append(...boxes.slice(0, phone.matches ? TILES_ON_PHONE : boxes.length));
    byId("tiles-rest").append(...(phone.matches ? boxes.slice(TILES_ON_PHONE) : []));
  };
  phone.addEventListener("change", order);
  show(asked.get("d"));

  function show(date = null) {
    const t = all.find((x) => x.slug === pick.value);
    const span = t.days.length ? [t.days[0][0], lastDay(t)] : null;
    document.title = `${t.title} \u2014 ${meta.site.title || say("Archive")}`;
    byId("trip-title").textContent = t.title;
    byId("trip-when").textContent = span ? dateSpan(...span) : "";
    byId("trip-note").textContent = t.later
      ? plural(t.later, "newer video will be counted here in some days.", "newer videos will be counted here in some days.") : "";
    byId("tiles-rest").replaceChildren();
    byId("tiles").replaceChildren(...tiles(t));
    order();
    const days = span && hoursLive(t), way = route(t);
    const day = days && days.byDay ? elem("section", "panel stat-box box-day") : null;
    const told = [day, challenges(t), said(t)].filter(Boolean), live = days && days.box;
    const beside = way && !told.length;           // nothing else beside the map: it would fill the page
    byId("left").replaceChildren(...[!beside && live, way && way.box].filter(Boolean));
    byId("right").replaceChildren(...[beside && live, ...told].filter(Boolean));
    byId("trip-counted").replaceChildren(...counted(t));
    if (day) {
      current = { t, box: day, bars: live, drawDay: way && way.drawDay, chapters: {},
        date: t.days.some(([d]) => d === date) ? date : t.days[0][0] };
      openTrip(current);
    }
    showMoments(t);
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
    const { t, date, box, bars: chart, drawDay, chapters } = current;
    const at = t.days.findIndex(([d]) => d === date), { ids, part, number } = dayOf(t, date);
    const lines = t.way && t.way.days && number != null && t.way.days[number];
    const text = dateSpan(date, date), name = number != null ? say("Day {n}", { n: number }) : text;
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
    const steps = elem("span", "steps");
    steps.append(step(at - 1, "<", say("the day before")), step(at + 1, ">", say("the day after")));
    head.append(elem("h2", "", name), elem("span", "side-meta", [number != null ? text : "", say("{n} h live", { n: t.days[at][1].toFixed(1) }),
      lines && !guessed(t.way, number) ? kmDrawn(dayKm(lines), t.way.cut) : ""].filter(Boolean).join(" - ")));
    if (chart) head.append(steps);
    const links = elem("div", "day-links");
    if (lines) links.append(pageLink(`map.html?${new URLSearchParams({ c: t.slug, d: number })}`, say("{day} on the map", { day: name })));
    links.append(pageLink(`index.html?${new URLSearchParams({ c: t.slug, y: date })}`,
      say(ids.length === 1 ? "Its stream in the list" : "Its streams in the list")));
    box.setAttribute("aria-label", name);
    box.replaceChildren(head, ...ids.map((id) => dayPart(id, ids.length > 1 ? say("Part {n}", { n: part(id) }) : "", chapters[id] || [])), links);
    for (const b of chart ? chart.querySelectorAll("[data-day]") : []) {
      const on = b.dataset.day === date;
      if (b.localName === "button") {
        b.setAttribute("aria-pressed", String(on));
        const wide = b.closest(".dense");              // two months are wider than a phone
        if (!wide) b.firstChild.textContent = on ? say("{n} h", { n: b.dataset.hours }) : "";
        if (on && wide) wide.scrollLeft = b.offsetLeft - wide.offsetLeft - wide.clientWidth / 2;
      } else b.classList.toggle("on", on);
    }
    if (drawDay) drawDay(lines, guessed(t.way, number));
  }

  // Its picture beside what happened in it. A part without chapters says its title instead.
  function dayPart(id, name, chapters) {
    const v = videos[id], box = elem("div", "day-part"), side = elem("div", "day-side");
    if (meta.pictures) side.append(streamPicture(id, v));
    const caption = elem("span", "side-meta");
    caption.append(...[name && elem("b", "", name), chapters.length ? plural(chapters.length, "chapter") : say("no chapters")].filter(Boolean));
    side.append(caption);
    const what = elem("div", "day-what"), list = elem("ul", "day-chapters"), more = elem("div", "more");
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
    if (chapters.length) grow(CHAPTERS);
    else row(0, streamName(v).name);
    what.append(list, more);
    box.append(side, what);
    return box;
  }

  function press(date) {
    history.replaceState(null, "", `?${new URLSearchParams({ c: current.t.slug, d: date })}`);
    current.date = date;
    showDay();
  }

  // --- the numbers -------------------------------------------------------------------

  function tiles(t) {
    const out = [statTile(say("Live"), say("{n} h", { n: Math.round(t.hours) }),
      [t.days.length ? plural(t.days.length, "day") : "", plural(t.streams, "stream")].filter(Boolean).join(", "))];
    if (t.way && t.way.km) out.push(statTile(say("Travelled"), `${fmtN(t.way.km)} km`,
      say(t.way.cut ? "the map leaves out the nights" : "the length of the route")));
    if (t.countries) out.push(statTile(say(t.countries.length === 1 ? "Country" : "Countries"),
      fmtN(t.countries.length), countries(t.countries)));
    if (t.words) out.push(statTile(say("Words said"), bigN(t.words), say("{n} different ones", { n: t.different })));
    const tally = t.challenges && tallied(t.challenges);
    if (tally) out.push(statTile(say("Challenges"), ...tally));
    return out;
  }

  // "Austria, number 31 in this archive"; "Austria, Hungary and 2 more, one of them new". The number
  // is 0 for a country seen before and -1 when nobody knows whether it was new.
  function countries(list) {
    const names = list.map(([code, name]) => countryName(code, name));
    if (list.length === 1) {
      if (list[0][2] < 0) return names[0];
      return list[0][2] ? say("{country}, number {n} in this archive", { country: names[0], n: list[0][2] })
        : say("{country}, not for the first time", { country: names[0] });
    }
    const fresh = list.filter((c) => c[2] > 0).length;
    const some = names.length > 3 ? say("{names} and {n} more", { names: names.slice(0, 2).join(", "), n: names.length - 2 }) : names.join(", ");
    return some + (fresh ? `, ${say(fresh === list.length ? "all of them new" : fresh === 1 ? "one of them new" : "{n} of them new", { n: fresh })}` : "");
  }

  // What the tile says. `count_failed = false`: how many were done, and no number of the others.
  function tallied(list) {
    const n = (status) => list.filter((c) => c.status === status).length;
    const [done, failed, open] = [n("done"), n("failed"), n("open")];
    if (features.count_failed === false) return done ? [say("{n} done", { n: done })] : null;
    return [say("{n} of {all}", { n: done, all: list.length }), [failed ? say(failed === 1 ? "one failed" : "{n} failed", { n: failed }) : "",
      open ? say(open === 1 ? "one not finished" : "{n} not finished", { n: open }) : ""].filter(Boolean).join(", ") || say("all done")];
  }

  // --- route, and hours per day ------------------------------------------------------

  function route(t) {
    if (!t.way || !t.way.days) return null;
    const { box, plot } = statBox(say("Route"), pageLink(`map.html?c=${encodeURIComponent(t.slug)}`, say("Open the map")));
    box.classList.add("box-route");
    const { svg, path } = miniMap({ width: 420, height: 250, bbox: t.way.bbox, land: t.way.land, trips: [t.way],
      label: say("the route of {trip}", { trip: t.title }) });
    // the day that is open is drawn once more, bright, over the others
    const way = svg.querySelector(".way"), today = svg.appendChild(svgElem("path", { class: "today" }));
    const drawDay = (lines, dashed) => {
      way.classList.toggle("faint", Boolean(lines));
      today.classList.toggle("guess", dashed);
      today.setAttribute("d", lines ? path(lines, false) : "");
    };
    plot.appendChild(svg);
    const fan = fanLine(t.way);
    if (fan) box.append(fan);
    return { box, drawDay };
  }

  // The bars of a trip, one a day or one a month: `of` = [[date, value, streams], ...].
  function calendar(t, of) {
    const [first, last] = [t.days[0][0], lastDay(t)], at = (d) => new Date(`${d}T00:00:00Z`);
    const address = (d) => `index.html?c=${encodeURIComponent(t.slug)}&y=${d}`;
    const rows = [], span = (at(last) - at(first)) / 864e5 + 1, byDay = span <= MONTHS_FROM;
    if (byDay) {
      const live = new Map(of.map(([d, h, n]) => [d, [h, n]]));
      for (let d = first; d <= last; d = new Date(+at(d) + 864e5).toISOString().slice(0, 10)) {
        const [h, n] = live.get(d) || [0, 0];
        const { number } = n ? dayOf(t, d) : {};
        rows.push([dayWords(d, { weekday: "short", day: "numeric", month: "long", year: "numeric" }), h, n ? () => press(d) : null,
          plural(n, "stream"), number != null ? say("Day {n}", { n: number }) : shortDay(d), d]);
      }
    } else {
      const live = new Map();
      for (const [d, h, n] of of) {
        const m = live.get(d.slice(0, 7)) || [0, 0];
        live.set(d.slice(0, 7), [m[0] + h, m[1] + n]);
      }
      for (let m = first.slice(0, 7); m <= last.slice(0, 7);) {
        const [h, n] = live.get(m) || [0, 0];
        rows.push([dayWords(`${m}-01`, { month: "long", year: "numeric" }), h, n ? address(m) : null, plural(n, "stream"),
          dayWords(`${m}-01`, { month: "short", year: "numeric" })]);
        const [y, k] = m.split("-").map(Number);
        m = k === 12 ? `${y + 1}-01` : `${y}-${String(k + 1).padStart(2, "0")}`;
      }
    }
    return { rows, byDay };
  }

  function hoursLive(t) {
    if (t.days.length < 2) return { byDay: true };        // one bar says nothing, its day does
    const hours = { every: true, short: (n) => (n < 1 ? n.toFixed(1) : fmtN(Math.round(n))), full: (n) => n.toFixed(1) };
    const { rows, byDay } = calendar(t, t.days);
    const { box, plot } = statBox(say(byDay ? "Hours live per day" : "Hours live per month"),
      say(byDay ? "press a day to see what happened" : "press a month for its streams"));
    box.classList.add("box-hours");
    bars(plot, rows, word("{n} h"), hours);
    if (byDay) {                                  // showDay finds the bar and the name of its day
      const [drawn, names] = plot.children;
      rows.forEach(([, h, , , , d], i) => {
        drawn.children[i].dataset.day = names.children[i].dataset.day = d;
        drawn.children[i].dataset.hours = h.toFixed(1);
      });
    }
    return { box, byDay };
  }

  // --- challenges --------------------------------------------------------------------

  function challenge(c, t) {
    const v = videos[c.v], day = v && t.way && t.way.videos[c.v] && t.way.videos[c.v].day;
    return challengeRow(c, v, !v ? "" : day != null ? say("Day {n}.", { n: day }) : v.date ? `${v.date}.` : "");
  }

  function challenges(t) {
    const ask = t.isTrip ? changeButton(say("Suggest a challenge"), { kind: "challenge", trip: t.slug, about: t.title }, (b) => b.closest("section")) : "";
    if (!t.challenges && !ask) return null;
    const { box, plot } = statBox(say("Challenges"), ask);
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
      const { rows } = t.days.length > 1 ? calendar(t, t.days.map(([d, , streams]) => [d, by.get(d) || 0, streams])) : { rows: [] };
      const at = (c.at || []).filter(([v]) => videos[v] && videos[v].cols.includes(t.cid)).map(([v, s]) =>
        [videos[v], s, `${day(v) != null ? say("Day {n}", { n: day(v) }) : videos[v].date || say("undated")}, ${fmtTs(s)}`]);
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
})();
