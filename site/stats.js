// The numbers of the whole archive (data/stats.json): one strip, and boxes with bars and lists. The export
// counts, this only draws. They stand on the page of the years (year.js); an archive in which no stream has
// a day has no such page, and shows them on stats.html.
"use strict";

const AHEAD = 3;            // goals shown before "9 more"

// `placed` is data/places.json or {}. Returns {stats, strip, boxes, note}.
async function allNumbers(meta, videos, trips, counters, placed) {
  const [stats, achieved, recap] = await Promise.all([loadData("stats.json"), meta.achievements ? loadData("achievements.json") : [], meta.recap === undefined ? {} : loadData("recap.json")]);
  const hours = (n) => say("{n} h", { n: Math.round(n) }), told = placed.told || [0, 0], boxes = [];

  const strip = elem("div", "panel strip");
  const sum = (n, what, ...note) => {
    const box = elem("div"), small = elem("span", "side-meta");
    small.append(...note.filter(Boolean));
    box.append(elem("strong", "", n), " ", elem("span", "", what), small);
    strip.append(box);
  };
  const each = stats.hours / (stats.streams || 1), routed = trips.filter((t) => t.km);
  sum(fmtN(stats.streams), say("streams"), streamsNote(stats));
  sum(hours(stats.hours), say("live"), stats.hours ? say("{h} h {m} min per stream", { h: Math.floor(each), m: Math.floor(each % 1 * 60) }) : "");
  if (placed.countries) {
    sum(fmtN(meta.countries), say("countries"), iconed(pageLink("map.html?v=countries", say("on the map")), "globe"),
      told[0] < told[1] && `, ${say("{n} of {all} videos have a country so far", { n: fmtN(told[0]), all: fmtN(told[1]) })}`);
  }
  if (stats.words) sum(bigN(stats.words), say("words said"), say("{n} different ones", { n: fmtN(stats.different) }));
  if (routed.length) sum(`${fmtN(routed.reduce((all, t) => all + t.km, 0))} km`, say("on trips"), say("{n} with a route", { n: routed.length }));

  const charts = [];                                // low boxes, two in the place of one
  function chart(title, note, rows, unit, how) {
    const { box, plot } = statBox(title, note);
    bars(plot, rows, unit, how);
    charts.push(box);
  }
  const dated = stats.years.filter(([y]) => y !== "undated"), yearLink = (y) => `year.html?y=${y}`;
  // Each bar has its number. Side by side there is no room for many, so then the years and the thousands are written short.
  const yearBelow = (y) => (dated.length > 9 ? `\u2019${y.slice(2)}` : y), full = (n) => fmtN(Math.round(n));
  const inEach = (rows) => ({ every: true, full, short: rows.length > 9 ? shortN : full });
  if (dated.length > 1) {
    const rows = dated.map(([y, h, n]) => [y, h, yearLink(y), plural(n, "video"), yearBelow(y)]);
    chart(say("Hours live per year"), "", rows, word("{n} hours"), inEach(rows));
  }

  if (stats.longest.length) {
    boxes.push(recordBox(say("Longest streams"), stats.longest.filter(([id]) => videos[id]).map(([id, seconds, parts]) =>
      [videoLink(videos[id], 0, "", streamName(videos[id]).name),
        [videos[id].date && longDay(videos[id].date), parts > 1 ? plural(parts, "part") : ""].filter(Boolean).join(", "), fmtTs(seconds)])));
  }

  // A week is named after its longest stream.
  if (stats.weeks.length) {
    boxes.push(recordBox(say("Busiest weeks"), stats.weeks.map(([week, h]) => {
      const long = new Map();                    // the parts of a stream count together
      for (const v of Object.values(videos)) {
        if (!v.date || `${yearOf(v)}-${weekOf(v.date)}` !== week) continue;
        const key = `${v.date} ${streamName(v).name}`, { name, dur } = long.get(key) || { name: streamName(v).name, dur: 0 };
        long.set(key, { name, dur: dur + v.dur });
      }
      const [longest] = [...long.values()].sort((a, b) => b.dur - a.dur);
      return [pageLink(`index.html?w=${week}`, longest ? longest.name : week),
        say("from {day}", { day: longDay(weekStart(...week.split("-").map(Number))) }), hours(h)];
    })));
  }

  // What is reached leads to the stream that completed it, where that is certain (D-159); the rest shows how far it is.
  if (achieved.length) {
    const reached = achieved.filter((a) => a.have === a.of), ahead = achieved.filter((a) => a.have < a.of);
    const { box, plot } = statBox(say(ahead.length ? "Still ahead" : "Achievements"), "");
    if (reached.length) {
      const names = elem("span");
      names.append(...reached.flatMap((a, i) => [i ? ", " : "", videos[a.v] ? videoLink(videos[a.v], 0, "", say(a.name)) : say(a.name)]));
      const line = elem("p", "reached");
      line.append(...sayParts("Done: {names}", { names }));
      plot.before(line);
    }
    const lines = ahead.map((a) => partLine(say(a.name), a.have, a.of));
    plot.append(...lines.slice(0, AHEAD));
    if (lines.length > AHEAD) {
      const rest = elem("details", "togo");
      rest.append(elem("summary", "", say("{n} more", { n: lines.length - AHEAD })), ...lines.slice(AHEAD));
      plot.append(rest);
    }
    plot.className = "ahead";
    boxes.push(box);
  }

  // A year with a single hour of captions says nothing about how much was talked in it.
  if (stats.words && dated.length > 1) {
    const rows = dated.filter((r) => r[4] >= 1).map(([y, all, , words, heard]) => [y, words / heard, yearLink(y),
      say("captions for {n} of {hours}", { n: Math.round(heard), hours: hours(all) }), yearBelow(y)]);
    const without = dated.filter((r) => r[4] < 1).map(([y]) => y).join(", ");
    if (rows.length) {
      chart(say("Words per hour"), without ? say("only the hours that have captions, none for {years}", { years: without }) : say("only the hours that have captions"),
        rows, word("{n} words per hour"), inEach(rows));
    }
  }
  if (charts.length) {
    const both = elem("div", "two-charts");
    both.append(...charts);
    boxes.unshift(both);
  }

  const all = (recap[0] || {}).challenges || [], ask = suggestChallenge();
  if (all.length || ask) {
    const { box, plot } = statBox(say("Challenges"), say("of all years")), list = elem("ol", "challenges");
    list.append(...all.map((c) => challengeRow(c, videos[c.v], videos[c.v]?.date ? longDay(videos[c.v].date) : "")));
    if (all.length) plot.append(list);
    if (ask) plot.append(ask);
    boxes.unshift(box);
  }

  for (const c of counters.filter((x) => x.n && !x.trip)) {
    const words = (y) => `words.html?${new URLSearchParams({ q: c.q, ...(y && { y }) })}`, by = new Map(c.years);
    const rows = dated.length > 1 ? dated.map(([y]) => [y, by.get(y) || 0, c.every ? words(y) : `index.html?y=${y}`]) : [];
    const at = (c.at || []).filter(([v]) => videos[v]).reverse().map(([v, s]) => [videos[v], s, `${videos[v].date ? longDay(videos[v].date) : say("undated")}, ${fmtTs(s)}`]);
    boxes.push(countBox(c, c.n, rows, { at, link: c.every && pageLink(words(), say("said {n} times", { n: c.n })) }));
  }

  return { stats, strip, boxes, note: say("Counted when this site was last built.") + (stats.silent
    ? ` ${say("A video without captions counts for hours and not for words ({n} of {all}).", { n: stats.silent, all: stats.videos - (stats.absent || 0) })}` : "") + (stats.absent
    ? ` ${say("{n} streams are not on YouTube: they count for hours, too.", { n: stats.absent })}` : "") };
}

if (document.getElementById("stats")) (async function () {
  const [meta, videos, collections] = await Promise.all(["meta", "videos", "collections"].map((n) => loadData(`${n}.json`)));
  if (meta.years) return location.replace("year.html");       // an old link
  mountPage(meta, "Stats", collections);
  const [{ trips }, placed, counters] = await Promise.all([loadTrips(collections, videos), meta.countries ? loadData("places.json") : {},
    meta.counters ? loadData("counters.json") : []]);
  const { strip, boxes, note } = await allNumbers(meta, videos, trips, counters, placed);
  document.getElementById("sums").replaceWith(strip);
  document.getElementById("numbers").append(...boxes);
  document.getElementById("stats-note").textContent = note;
})();
