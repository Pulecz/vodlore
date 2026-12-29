// Stats page: the numbers of data/stats.json as tiles, bars and records. The export counts,
// this page only draws; every bar and every record links to its streams.
"use strict";

(async function () {
  const json = (n) => loadData(`${n}.json`);
  const [meta, videos, collections, stats] = await Promise.all(
    ["meta", "videos", "collections", "stats"].map(json));
  mountPage(meta, "Stats", collections);
  const { trips, land } = await loadTrips(collections, videos);
  const placed = meta.countries ? await json("places") : {}, places = placed.countries, told = placed.told || [0, 0];
  const achieved = meta.achievements ? await json("achievements") : [];

  const byId = (id) => document.getElementById(id);
  const hours = (n) => say("{n} h", { n: Math.round(n) });

  // --- tiles -----------------------------------------------------------------------

  const tile = (...parts) => byId("tiles").appendChild(statTile(...parts));
  const each = stats.hours / (stats.streams || 1);
  tile(say("Live"), hours(stats.hours), say("{h} h {m} min per stream", { h: Math.floor(each), m: Math.round(each % 1 * 60) }));
  tile(say("Streams"), fmtN(stats.streams), streamsNote(stats));
  if (stats.words) tile(say("Words said"), bigN(stats.words), say("{n} different ones", { n: stats.different }));
  if (places) {
    tile(say("Countries"), fmtN(meta.countries), `${say("of {all}", { all: places.length })} - `,
      pageLink("map.html?v=countries", say("on the globe")),
      ...(told[0] < told[1] ? [elem("br"), say("{n} of {all} videos have a country so far", { n: fmtN(told[0]), all: fmtN(told[1]) })] : []));
  }
  const routed = trips.filter((t) => t.km);
  if (routed.length) {
    tile(say("Travelled on trips"), `${fmtN(routed.reduce((sum, t) => sum + t.km, 0))} km`,
      plural(routed.length, "trip with a route", "trips with a route"));
  }

  // --- bars ------------------------------------------------------------------------

  function chart(title, note) {
    const { box, plot } = statBox(title, note);
    byId("charts").appendChild(box);
    return plot;
  }

  const dated = stats.years.filter(([y]) => y !== "undated");
  const yearLink = (y) => `index.html?y=${y}`;
  if (dated.length > 1) {
    bars(chart(say("Hours live per year"), say("press a bar for that year's streams")),
      dated.map(([y, h, n]) => [y, h, yearLink(y), plural(n, "video")]), word("{n} hours"));
  }
  if (dated.length) {
    const pick = elem("select");
    pick.id = "month-year";
    pick.setAttribute("aria-label", say("year of the months"));
    for (const [y] of [...dated].reverse()) pick.appendChild(new Option(y, y));
    const beside = elem("span", "beside-pick"), whole = pageLink("", "");      // the year on a page of its own
    beside.append(whole, pick);
    const plot = chart(say("Hours live per month"), beside);
    const months = [...Array(12).keys()].map((m) => dayWords(`2024-${String(m + 1).padStart(2, "0")}-01`, { month: "short" }).slice(0, 3));
    const draw = () => {
      whole.href = `year.html?y=${pick.value}`;
      whole.textContent = say("{year} on one page", { year: yearName(pick.value) });
      bars(plot, stats.months[pick.value].map((h, m) =>
        [months[m], h, `index.html?y=${pick.value}-${String(m + 1).padStart(2, "0")}`]), word("{n} hours"));
    };
    pick.addEventListener("change", draw);
    draw();
  }
  // A year with a single hour of captions says nothing about how much was talked in it.
  if (stats.words && dated.length > 1) {
    bars(chart(say("Words per hour"), say("only the hours that have captions")), dated.map(([y, all, , words, heard]) =>
      [y, heard >= 1 ? Math.round(words / heard) : 0, heard >= 1 ? yearLink(y) : null,
        say("captions for {n} of {hours}", { n: Math.round(heard), hours: hours(all) })]), word("{n} words per hour"), { short: fmtN, none: say("no captions") });
  }

  // --- counters --------------------------------------------------------------------

  for (const c of (meta.counters ? await json("counters") : []).filter((x) => x.n && !x.trip)) {
    const words = (y) => `words.html?${new URLSearchParams({ q: c.q, ...(y && { y }) })}`, by = new Map(c.years);
    const rows = dated.length > 1 ? dated.map(([y]) => [y, by.get(y) || 0, c.every ? words(y) : yearLink(y)]) : [];
    const at = (c.at || []).filter(([v]) => videos[v]).reverse().map(([v, s]) => [videos[v], s, `${videos[v].date || say("undated")}, ${fmtTs(s)}`]);
    byId("charts").appendChild(countBox(c, c.n, rows, { at, link: c.every && pageLink(words(), say("said {n} times", { n: c.n })) }));
  }

  // --- records ---------------------------------------------------------------------

  // `rows`: [[link element, when, number], ...]
  function record(title, note, rows, where = "records") {
    if (!rows.length) return;
    const head = elem("div", "side-head");
    head.append(elem("h2", "", title), elem("span", "side-meta", note));
    const box = elem("section", "panel stat-box");
    box.setAttribute("aria-label", title);
    const list = elem("ol", "records");
    for (const [a, when, value] of rows) {
      const li = elem("li");
      li.append(a, elem("span", "side-meta", when), elem("span", "record-number", value));
      list.appendChild(li);
    }
    box.append(head, list);
    byId(where).appendChild(box);
  }

  // Reached ones link to the stream that completed them, where that is certain (D-159); the others show how far it is.
  const reached = achieved.filter((a) => a.have === a.of), linked = reached.some((a) => videos[a.v]);
  record(say("Achievements"), linked ? say("each opens the stream that completed it") : "", reached.map((a) =>
    [videos[a.v] ? videoLink(videos[a.v], 0, "", say(a.name)) : elem("span", "", say(a.name)), videos[a.v]?.date || "", say("{n} of {all}", { n: a.have, all: a.of })]), "achievements");
  const ahead = achieved.filter((a) => a.have < a.of);
  if (ahead.length) {
    const box = elem("section", "panel stat-box");
    box.setAttribute("aria-label", say("Still ahead"));
    const head = elem("div", "side-head");
    head.append(elem("h2", "", say("Still ahead")), elem("span", "side-meta", say("the nearest first")));
    const lines = ahead.map((a) => partLine(say(a.name), a.have, a.of));
    const near = Math.max(3, reached.length);        // as long as the list beside it
    box.append(head, ...lines.slice(0, near));
    if (lines.length > near) {
      const rest = elem("details", "togo");
      rest.append(elem("summary", "", say("{n} more", { n: lines.length - near })), ...lines.slice(near));
      box.append(rest);
    }
    byId("achievements").appendChild(box);
  }

  record(say("Longest streams"), "", stats.longest.filter(([id]) => videos[id]).map(([id, seconds, parts]) =>
    [videoLink(videos[id], 0, "", streamName(videos[id]).name),
      [videos[id].date, parts > 1 ? plural(parts, "part") : ""].filter(Boolean).join(", "), fmtTs(seconds)]));

  // A week is named after its longest stream.
  record(say("Busiest weeks"), say("hours of the streams that began in it"), stats.weeks.map(([week, h]) => {
    const long = new Map();                    // the parts of a stream count together
    for (const v of Object.values(videos)) {
      if (!v.date || `${yearOf(v)}-${weekOf(v.date)}` !== week) continue;
      const key = `${v.date} ${streamName(v).name}`, { name, dur } = long.get(key) || { name: streamName(v).name, dur: 0 };
      long.set(key, { name, dur: dur + v.dur });
    }
    const [longest] = [...long.values()].sort((a, b) => b.dur - a.dur);
    return [pageLink(`index.html?w=${week}`, longest ? longest.name : week),
      weekStart(...week.split("-").map(Number)), hours(h)];
  }));

  record(say("Trips"), "", [...routed].sort((a, b) => b.km - a.km).map((t) => {
    const parts = tripFacts(t, videos).meta.split(" - ");
    return [pageLink(`trip.html?c=${encodeURIComponent(t.slug)}`, t.title), parts.slice(0, -1).join(", "),
      parts[parts.length - 1]];
  }));
  if (routed.length) {
    const box = byId("records").lastElementChild;
    box.classList.add("with-map");
    box.append(miniMap({ width: 420, height: 200, trips: routed, bbox: unionBox(routed.map((t) => t.bbox)), land,
      onTrip: (t) => location.assign(`trip.html?c=${encodeURIComponent(t.slug)}`),
      label: say("the routes of {trips}", { trips: plural(routed.length, "trip") }) }).svg);
  }

  byId("stats-note").textContent = say("Counted when this site was last built.") + (stats.silent
    ? ` ${say("A video without captions counts for hours and not for words ({n} of {all}).", { n: stats.silent, all: stats.videos })}`
    : "");
})();
