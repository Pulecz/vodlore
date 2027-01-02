// wordlib.js - framework-free helpers shared by wordmap.js + words.js, and unit-tested
// under node (tests/js/). Loaded as a plain <script> (browser globals) AND require()-able
// in node via the module.exports shim at the bottom - no bundler, stays vanilla. Holds the
// geo/phrase math that MUST mirror the Python side (project_to_polyline/occurrences/ctx_window);
// keep them in sync. No DOM / fetch / maplibre here.
"use strict";

// Tokenizer mirror of the build-side tokenizer.py (DESIGN.md "Tokenizer", rev 8) -
// shared fixture tests/fixtures/tokenizer_parity.json pins both sides.
// fold: ’->', toLowerCase (NOT casefold semantics - ß stays ß), NFKD, strip marks.
// tokenize: maximal runs of Letter/Number/apostrophe over the FOLDED string.
// (final NFC: NFKD splits Hangul into jamo - byte-different, visually identical)
const fold = (s) =>
  String(s).replace(/’/g, "'").toLowerCase().normalize("NFKD").replace(/\p{M}+/gu, "").normalize("NFC");
const TOKEN_RE = /[\p{L}\p{N}']+/gu;
const tokenize = (s) => fold(s).match(TOKEN_RE) || [];

// ---- geometry (JS twins of _haversine_km / _seg_cumdist / interpolation) -----
function hav(a, b) {
  const R = 6371, rad = Math.PI / 180;
  const dlat = (b[1] - a[1]) * rad, dlon = (b[0] - a[0]) * rad;
  const la1 = a[1] * rad, la2 = b[1] * rad;
  const h = Math.sin(dlat / 2) ** 2 + Math.cos(la1) * Math.cos(la2) * Math.sin(dlon / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
}

// cumulative km at each vertex (0 at the first)
function cumDist(coords) {
  const cum = [0];
  for (let i = 1; i < coords.length; i++) cum.push(cum[i - 1] + hav(coords[i - 1], coords[i]));
  return cum;
}

// frac in [0,1] -> [lon,lat] along coords by arc length, using a precomputed cum
function lerpAt(coords, cum, frac) {
  if (!coords.length) return null;
  const total = cum[cum.length - 1];
  if (!total || frac <= 0) return coords[0];
  if (frac >= 1) return coords[coords.length - 1];
  const target = frac * total;
  let i = 1;
  while (i < coords.length - 1 && cum[i] < target) i++;
  const u = (target - cum[i - 1]) / ((cum[i] - cum[i - 1]) || 1);
  const a = coords[i - 1], b = coords[i];
  return [a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1])];
}

// self-contained (builds its own cum) - used by tests + ad-hoc placement
function interpAlongLine(coords, frac) {
  return lerpAt(coords, cumDist(coords), frac);
}

// ---- trips (data/trips.json, written by trips.py) ------------------------------
// Which km of its day's line a second of a video is at: pairs = [[second, km], ...], the
// first and last pair being the video's own start and end.
function kmAt(pairs, t) {
  if (t <= pairs[0][0]) return pairs[0][1];
  for (let i = 1; i < pairs.length; i++) {
    const [t0, k0] = pairs[i - 1], [t1, k1] = pairs[i];
    if (t <= t1) return t1 > t0 ? k0 + (t - t0) / (t1 - t0) * (k1 - k0) : k1;
  }
  return pairs[pairs.length - 1][1];
}

// The [lon, lat] at that km of a day: its lines carry the km at every vertex.
function pointAt(lines, km) {
  const line = lines.flat();
  const cum = line.map((p) => p[2]);
  const total = cum[cum.length - 1];
  const [lon, lat] = lerpAt(line, cum, total ? km / total : 0);
  return [lon, lat];
}

// The day lines of the big map ([lon, lat] at full detail) with the km of the small ones at every
// vertex, so that what is placed by its km lies on the line as it is drawn there. A day whose
// lines do not match keeps the small ones.
function fineDays(days, features) {
  const out = { ...days };
  for (const { properties, geometry } of features) {
    const thin = days[properties.day], lines = geometry.type === "LineString" ? [geometry.coordinates] : geometry.coordinates;
    if (!thin || thin.length !== lines.length) continue;
    out[properties.day] = lines.map((line, i) => {
      const cum = cumDist(line), from = thin[i][0][2], share = (thin[i][thin[i].length - 1][2] - from) / (cum[cum.length - 1] || 1);
      return line.map(([lon, lat], k) => [lon, lat, from + cum[k] * share]);
    });
  }
  return out;
}

// Moments of a trip put on its day lines: [{vid, t, ...}] -> [{row, day, km, at: [lon, lat]}].
// Left out: a video with no way known, or a day without a line; the page counts those.
function placeRows(trip, rows) {
  const known = new Map();      // walking the line once per 100 m, not once per moment
  const out = [];
  for (const row of rows) {
    const v = trip.videos[row.vid];
    const lines = v && v.a && v.a.length ? trip.days[v.day] : null;
    if (!lines) continue;
    const km = Number(kmAt(v.a, row.t).toFixed(1));
    const key = `${v.day} ${km}`;
    if (!known.has(key)) known.set(key, pointAt(lines, km));
    out.push({ row, day: v.day, km, at: known.get(key) });
  }
  return out;
}

// Placed moments nearer than `gap` px become one spot, which sits where most were said:
// [{x, y, day, km, at, rows}], most moments first.
function groupSpots(placed, project, gap) {
  const same = new Map();
  for (const p of placed) {
    const key = p.at.join(" ");
    if (!same.has(key)) same.set(key, []);
    same.get(key).push(p);
  }
  const spots = [];
  for (const ps of [...same.values()].sort((a, b) => b.length - a.length)) {
    const [x, y] = project(ps[0].at);
    const rows = ps.map((p) => p.row);
    const near = spots.find((s) => Math.hypot(s.x - x, s.y - y) < gap);
    if (near) near.rows = near.rows.concat(rows);
    else spots.push({ x, y, day: ps[0].day, km: ps[0].km, at: ps[0].at, rows });
  }
  return spots.sort((a, b) => b.rows.length - a.rows.length);
}

// Kilometres of a day's lines, without the hop between two of them.
const dayKm = (lines) => lines.reduce((sum, l) => sum + l[l.length - 1][2] - l[0][2], 0);

// The days of a trip that have a road, in their order: [{ day, lines, km, before, ids, towns }] (D-252), `before` the kilometres until that
// morning. `days`: {day: [[[lon, lat, km], ...], ...]}; `towns` as in places.json, those of a day in the order in which its road comes near them.
function roadDays(streams, days, towns) {
  let before = 0;
  return Object.keys(days).map(Number).sort((a, b) => a - b).map((day) => {
    const lines = days[day], km = dayKm(lines), road = lines.flat();
    const ids = Object.keys(streams).map(Number).filter((id) => streams[id].day === day).sort((a, b) => (streams[a].part || 0) - (streams[b].part || 0) || a - b);
    const near = (at) => road.reduce((best, p, i) => { const d = hav(p, at); return d < best[0] ? [d, i] : best; }, [Infinity, 0])[1];
    const names = towns.filter((t) => t[4].some((id) => ids.includes(id))).map(([, name, lat, lon]) => [near([lon, lat]), name]).sort((a, b) => a[0] - b[0]);
    const out = { day, lines, km, before, ids, towns: [...new Set(names.map(([, name]) => name))] };
    before += km;
    return out;
  });
}

// The first part of a day's lines, `share` from 0 to 1 of its kilometres, and where that ends: { lines, at: [lon, lat] }.
function roadUntil(lines, share) {
  let left = dayKm(lines) * share;
  const out = [];
  for (const line of lines) {
    const from = line[0][2], i = share >= 1 ? -1 : line.findIndex((p) => p[2] - from > left);
    if (i < 0) { out.push(line); left -= line.at(-1)[2] - from; continue; }
    const [a, b] = [line[Math.max(0, i - 1)], line[i]], f = b[2] > a[2] ? (left - (a[2] - from)) / (b[2] - a[2]) : 0;
    const at = [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
    return { lines: [...out, [...line.slice(0, i), at]], at };
  }
  return { lines: out, at: out.at(-1).at(-1).slice(0, 2) };
}

// [1, 2, 3, 6] -> "1-3, 6"
function dayRanges(days) {
  const runs = [];
  for (const d of days) {
    if (runs.length && runs.at(-1)[1] === d - 1) runs.at(-1)[1] = d;
    else runs.push([d, d]);
  }
  return runs.map(([a, b]) => (a === b ? `${a}` : b === a + 1 ? `${a}, ${b}` : `${a}-${b}`)).join(", ");
}

const boxAround = (points) => points.reduce(([w, s, e, n], [x, y]) => [Math.min(w, x), Math.min(s, y), Math.max(e, x), Math.max(n, y)], [Infinity, Infinity, -Infinity, -Infinity]);

// A map fit: bbox into width x height with a border -> ([lon, lat]) => [x, y], Mercator.
function fitBox(bbox, width, height, border) {
  // past 85 degrees Mercator runs off to infinity, and Antarctica's outline reaches the pole
  const north = (lat) => Math.log(Math.tan(Math.PI / 4 +
    Math.max(-85, Math.min(85, lat)) * Math.PI / 360)) * 180 / Math.PI;
  const [w, s, e, n] = [bbox[0], north(bbox[1]), bbox[2], north(bbox[3])];
  const scale = Math.min((width - 2 * border) / Math.max(e - w, 0.001),
    (height - 2 * border) / Math.max(n - s, 0.001));
  return ([lon, lat]) => [width / 2 + (lon - (w + e) / 2) * scale,
    height / 2 - (north(lat) - (s + n) / 2) * scale];
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
// "2025-04-18" -> "18 Apr"
const shortDay = (d) => (language === "en" ? `${Number(d.slice(8))} ${MONTHS[Number(d.slice(5, 7)) - 1]}`
  : dayWords(d, { month: "short", day: "numeric" }));

// What stands under the number of streams. "since" only when nine videos in ten have a day:
// a young archive knows the days of what it has fetched, and the oldest of them is not the first.
function streamsNote({ videos, streams, first, years }) {
  const undated = (years.find(([year]) => year === "undated") || [])[2] || 0;
  const some = videos > streams ? say("in {n} videos", { n: videos }) : "";
  if (undated * 10 > videos) return [some, say("{n} without a day yet", { n: undated })].filter(Boolean).join(", ");
  if (!first) return some;
  first = longDay(first);
  return some ? say("in {n} videos since {day}", { n: videos, day: first }) : say("since {day}", { day: first });
}

// ("2025-04-18", "2025-04-23") -> "18-23 Apr 2025"; the year is said once when it can be.
function dateSpan(a, b, year = true) {
  if (language !== "en") {
    const at = (d) => new Date(`${d}T00:00:00Z`), how = { ...(year && { year: "numeric" }), month: "short", day: "numeric", timeZone: "UTC" };
    return new Intl.DateTimeFormat(LANGUAGES[language].locale, how).formatRange(at(a), at(b));
  }
  const end = year ? ` ${b.slice(0, 4)}` : "";
  if (a === b) return `${shortDay(a)}${end}`;
  if (a.slice(0, 7) === b.slice(0, 7)) return `${Number(a.slice(8))}-${shortDay(b)}${end}`;
  const y = a.slice(0, 4) === b.slice(0, 4) ? "" : ` ${a.slice(0, 4)}`;
  return `${shortDay(a)}${y} - ${shortDay(b)}${end}`;
}

// What a trip is called that the program found: as somebody named it in this language, or "Norway, August 2024".
function foundTitle(c) {
  if (language === "en") return c.title;
  if (c[language]) return c[language];
  if (!c.auto) return c.title;
  const [code, month] = c.auto.split(" "), english = c.title.replace(/, [^,]*$/, "");
  return `${countryNamer()(code, english)}, ${dayWords(`${month}-01`, { month: "long", year: "numeric" })}`;
}

// What a trip says about itself: "6 days - 11 videos - 412 km", and its dates.
function tripFacts(trip, videos) {
  const ids = Object.keys(trip.videos);
  const dates = ids.map((id) => videos[id] && videos[id].date).filter(Boolean).sort();
  // days with a stream, as the trip's own page counts them; a day may lack a number or a route
  const days = new Set(dates).size || new Set(ids.map((id) => trip.videos[id].day).filter((d) => d != null)).size;
  return {
    dates: dates.length ? dateSpan(dates[0], dates[dates.length - 1]) : "",
    last: dates[dates.length - 1] || "",
    meta: [days ? plural(days, "day") : "", plural(ids.length, "video"),
      trip.km ? `${fmtN(trip.km)} km` : ""].filter(Boolean).join(" - "),
  };
}

// ---- time -> fraction along the day segment ---------------------------------
// Prefer hand anchors ([{t,frac}]); else t/duration; else occurrence rank (i/n-1).
function tToFrac(anchors, duration, t, rank, n) {
  if (anchors && anchors.length) {
    if (anchors.length === 1 || t <= anchors[0].t) return anchors[0].frac;
    const last = anchors[anchors.length - 1];
    if (t >= last.t) return last.frac;
    for (let i = 1; i < anchors.length; i++) {
      if (t <= anchors[i].t) {
        const a = anchors[i - 1], b = anchors[i];
        return a.frac + ((t - a.t) / ((b.t - a.t) || 1)) * (b.frac - a.frac);
      }
    }
  }
  if (duration) return Math.max(0, Math.min(1, t / duration));
  return n > 1 ? rank / (n - 1) : 0;
}

// ---- phrase search (JS twins of context / occurrences) -----------------------
// The words from `pad` seconds before t to `pad` after `end` - bisect over `starts`, join.
function ctxWindow(entries, starts, t, pad = 1.5, end = t) {
  let lo = 0, hi = starts.length;
  while (lo < hi) { const m = (lo + hi) >> 1; if (starts[m] < t - pad) lo = m + 1; else hi = m; }
  let a = 0, b = starts.length;
  while (a < b) { const m = (a + b) >> 1; if (starts[m] <= end + pad) a = m + 1; else b = m; }
  return entries.slice(lo, a).map((e) => String(e[1]).trim()).join(" ").trim();
}

// The words of a stream, [[second, text], ...], as lines to read, [[second, text], ...]: a line ends at a pause, or
// where it is long enough. The rule of subs.group_cues, so a line here is a line on the admin's desk.
function groupLines(words, gap = 1.2, most = 10, letters = 84) {
  const lines = [];
  let line = null, last = 0;
  for (const [t, raw] of words) {
    for (const w of raw.split(/\s+/).filter(Boolean)) {
      if (!line || t - last > gap || line.words.length >= most || line.size >= letters) lines.push(line = { t, words: [], size: 0 });
      line.words.push(w);
      line.size += [...w].length + 1;
      last = t;
    }
  }
  return lines.map((l) => [l.t, l.words.join(" ")]);
}

// Slide qtokens over a normalized token array -> start indices (advance by n on a hit).
function slideMatch(tokens, qtokens) {
  const n = qtokens.length, out = [];
  if (!n) return out;
  for (let i = 0; i <= tokens.length - n; i++) {
    let ok = true;
    for (let j = 0; j < n; j++) if (tokens[i + j] !== qtokens[j]) { ok = false; break; }
    if (ok) { out.push(i); i += n - 1; }
  }
  return out;
}

// Match ANY of several `|`-separated alternatives over a token array -> [{i, n}] (start index +
// matched length). Longest alternative wins at a position. Mirrors occurrences() of the Python side.
function slideMatchAny(tokens, query) {
  const alts = String(query).split("|").map(tokenize).filter((a) => a.length)
    .sort((a, b) => b.length - a.length);
  const out = [];
  for (let i = 0; i < tokens.length;) {
    let hit = null;
    for (const q of alts) {
      if (i + q.length <= tokens.length && q.every((t, j) => tokens[i + j] === t)) { hit = q; break; }
    }
    if (hit) { out.push({ i, n: hit.length }); i += hit.length; } else i++;
  }
  return out;
}

// Where a sentence stands, from the moments of one of its words (D-117). `rows`: every moment
// of `word` in one stream, in order, as [t, the words around, how many equal ones stand before
// it there]. Returns the indices of the moments that belong to a match, the first one of each,
// or null when the words around end before the sentence does: the stream's own words decide then.
function sentenceAt(rows, sentence, word) {
  const a = sentence.indexOf(word), n = sentence.length, out = [];
  for (let i = 0; i < rows.length; i++) {
    const [, text, nth = 0] = rows[i];
    const around = tokenize(text);
    const at = [];
    around.forEach((w, j) => { if (w === word) at.push(j); });
    const from = at[nth] - a;
    if (sentence.some((w, k) => around[from + k] !== undefined && around[from + k] !== w)) continue;
    if (from < 0 || from + n > around.length) return null;
    out.push(i);
    for (let m = nth + 1; m < at.length && at[m] - a < from + n; m++) i++;    // used by this match
  }
  return out;
}

// The alternatives of one search, to be looked up one by one. One that holds a shorter one,
// and can share words with it in no other way, always counts as that one: it is left out.
// `mixed`: some that stay can share words ("a b|b c" in "a b c" is one match, not two), so
// where two of them were said only the stream's own words tell how many.
function splitAlts(alts) {
  const all = alts.filter((a, i) => alts.findIndex((b) => b.join(" ") === a.join(" ")) === i);
  const shared = (a, b) => {                  // every way to lay b over a so that the words agree
    const at = [];
    for (let d = 1 - b.length; d < a.length; d++) {
      if (b.every((w, k) => a[d + k] === undefined || a[d + k] === w)) at.push(d);
    }
    return at;
  };
  const inside = (a, b) => b.length < a.length && shared(a, b).every((d) => d >= 0 && d + b.length <= a.length);
  const once = (a, b) => shared(a, b).length === 1 && (inside(a, b) || inside(b, a));
  const wanted = all.filter((a) => {
    const others = all.filter((b) => b !== a && shared(a, b).length);
    return !others.some((b) => inside(a, b)) || !others.every((b) => once(a, b));
  });
  return { wanted, mixed: wanted.some((a, i) => wanted.some((b, j) => i < j && shared(a, b).length)) };
}

// ---- word-index shard resolution (mirror of export.shard_names, D-067) --------
// Shards are named by the SLUG's first char(s); the client re-derives the clean
// prefix from the folded word (slug = clean + "_" + hash - hash not needed here), so
// a one-char clean form's two-char key is clean + "_", as slug[:2] is. Every word with
// no ASCII letter or digit cleans to "w": its split key is "w_" + the hex of its first
// code point's 256-block. Returns candidate basenames, split first, then unsplit.
function shardNames(word) {
  const w = String(word);
  const clean = w.replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "") || "w";
  let two = (clean + "_").slice(0, 2);
  if (two === "w_") two += (w.codePointAt(0) >> 8).toString(16);
  return [`index-${two}`, `index-${clean[0]}`];
}

// ---- facet filter (year/collection/language) over a videos.json entry --------
// y: "2024" | "2024-03" | "2024-03-18" | "undated" | null; c: collection id (number) | null; l: "ko" | null
// (the indexed caption track's language; a video without one never matches a language).
function videoMatches(v, y, c, l) {
  if (y && (v.date ? !`${v.date}-`.startsWith(`${y}-`) : y !== "undated")) return false;
  if (c != null && !(v.cols || []).includes(c)) return false;
  if (l && v.lang !== l) return false;
  return true;
}

// Language code -> its name for the language filter ("ko" -> "Korean"); the code itself
// where the browser has no name for it.
function langNamer() {
  let names = null;
  try { names = new Intl.DisplayNames([language], { type: "language" }); } catch (_) { /* old */ }
  return (code) => {
    try { return (names && names.of(code)) || code; } catch (_) { return code; }
  };
}

// ---- years, and the week calendar of the home page ---------------------------
const yearOf = (v) => (v && v.date ? v.date.slice(0, 4) : "undated");

// The years of a videos.json map, newest first, "undated" last.
function yearsDesc(videos) {
  const ys = new Set(Object.values(videos).map(yearOf));
  const undated = ys.delete("undated");
  return [...ys].sort().reverse().concat(undated ? ["undated"] : []);
}

// The year that the first page offers, of all the dates: {year, days live}. It is the year of the
// newest stream, and through its January the one before, when people look back. null without a date.
function yearToTell(dates) {
  const days = [...new Set(dates.filter(Boolean))].sort(), newest = days[days.length - 1];
  if (!newest) return null;
  const last = String(Number(newest.slice(0, 4)) - 1);
  const year = newest.slice(5, 7) === "01" && days.some((d) => d.startsWith(last)) ? last : newest.slice(0, 4);
  return { year, days: days.filter((d) => d.startsWith(year)).length };
}

// "2024-03-05" -> 9: seven-day weeks counted from January 1st, so every year has the
// same 53 columns (the last one holds one or two days).
function weekOf(date) {
  const [y, m, d] = date.split("-").map(Number);
  return Math.floor((Date.UTC(y, m - 1, d) - Date.UTC(y, 0, 1)) / 86400e3 / 7);
}

// First day of a week column: (2024, 9) -> "2024-03-04".
function weekStart(year, week) {
  return new Date(Date.UTC(Number(year), 0, 1 + 7 * week)).toISOString().slice(0, 10);
}

// {week: hours} from [[day, hours of the streams that began on it], ...]: 24 on a day at most, the rest of
// a long stream lies on the days after it (stats.weeks_of), so no week has more than 168.
function weekHours(days) {
  const out = {}, began = new Set(days.map(([d]) => `${d.slice(0, 4)}-${weekOf(d)}`)), next = (d) => new Date(Date.parse(d) + 864e5).toISOString().slice(0, 10);
  let rest = 0, day = null;
  for (const [text, hours] of [...days].sort(([a], [b]) => a.localeCompare(b)).concat([[null, 0]])) {
    for (; rest > 0 && day !== text; day = next(day), rest -= 24) {
      const week = `${day.slice(0, 4)}-${weekOf(day)}`;
      if (began.has(week)) out[week] = (out[week] || 0) + Math.min(24, rest);
    }
    [rest, day] = [Math.max(0, rest) + hours, text];
  }
  return out;
}

// Shade 1..4 by quarter of THIS archive's own weeks: a fixed number of hours would
// paint a daily streamer's calendar in one shade. Returns hours -> shade.
function weekShader(hours) {
  const s = [...hours].sort((a, b) => a - b);
  const cuts = [0.25, 0.5, 0.75].map((q) => s[Math.floor(s.length * q)]);
  return (h) => 1 + cuts.filter((c) => h >= c).length;
}

// ---- countries ----------------------------------------------------------------
// The rows of places.json as they stood at the end of `to`, a year or a day (null: today, with the streams
// that have no date), counted from `from` on. `is`: "visited", "passed" (only a layover) or "" (still to go).
function countryRows(countries, videos, to = null, from = null) {
  const known = (ids) => ids.map((id) => videos[id])
    .filter((v) => v && (!to && !from || inDays(v.date, from, to)));
  return countries.map(([code, name, continent, un, on, way]) => {
    const here = known(on), by = known(way);
    const days = (here.length ? here : by).map((v) => v.date).filter(Boolean).sort();
    return { code, name, continent, un: un === 1, n: here.length, way: by.length,
      is: here.length ? "visited" : by.length ? "passed" : "",
      hours: here.reduce((sum, v) => sum + (v.dur || 0), 0) / 3600,
      first: days[0] || "", last: days[days.length - 1] || "" };
  });
}

// Whether a day lies between two, each a day or the beginning of one ("2024" is the whole year) or nothing.
const inDays = (day, from, to) => Boolean(day) && (!from || day.slice(0, from.length) >= from) && (!to || day.slice(0, to.length) <= to);

// Which of the five colours from cold to hot of "Most visited" a country with `n` streams has, 0 for none (D-223). Each step is
// about three times the one before: with one step for each hundred streams all but a few countries looked empty.
// A share as people say it: a whole number, and the small ones not as nothing.
const inPercent = (p) => (p > 0 && p < 0.01 ? say("under {n} %", { n: 0.01 }) : say("{n} %", { n: Number(p >= 99.5 && p < 100 ? 99 : p >= 10 ? p.toFixed(0) : p >= 1 ? p.toFixed(1) : p.toFixed(2)) }));

const HEAT = [1, 3, 10, 30, 100];
const heatOf = (n) => HEAT.filter((from) => n >= from).length;

// The streams as a journey (D-224): [{ day, v, code, first, on }], one each time that another country comes, the
// oldest first, `on` all the streams until the next one. `countries` as in places.json. A day can have several streams and a stream
// two countries: what is still in the country of before comes first, or somebody would leave and come back who did neither.
// Between two days (`from`, `to`) `first` still looks at everything before (D-247).
function arrivalsOf(countries, videos, from = null, to = null) {
  const at = new Map(), days = new Map(), seen = new Set(), out = [];
  let here = "";
  for (const [code, , , , on] of countries) {
    for (const id of on) {
      const day = videos[id] && videos[id].date;
      if (inDays(day, from, to)) at.set(id, [...(at.get(id) || []), code]);
      else if (from && day && !inDays(day, from, null)) seen.add(code);
    }
  }
  for (const id of at.keys()) days.set(videos[id].date, [...(days.get(videos[id].date) || []), id]);
  for (const day of [...days.keys()].sort()) {
    const left = days.get(day).sort((a, b) => a - b);
    while (left.length) {
      const [id] = left.splice(Math.max(0, left.findIndex((v) => at.get(v).includes(here))), 1), was = here;
      for (const code of at.get(id).sort((a, b) => (b === was) - (a === was))) {
        if (code !== here) out.push({ day, v: id, code, first: !seen.has(code), on: [] });
        seen.add(here = code);
        out.at(-1).on.push(id);
      }
    }
  }
  return out;
}

// The towns of one arrival, each once, as they were reached: [{ name, at: [lon, lat], v, day }] (D-247). `towns` as in places.json.
// Some streams have several, and nobody wrote which came first: then it is the nearest one, seen from the one before.
function townsOf({ code, on }, towns, videos) {
  const of = new Map(on.map((id) => [id, []])), out = [];
  for (const [c, name, lat, lon, ids] of towns) if (c === code) for (const id of ids) if (of.has(id)) of.get(id).push({ name, at: [lon, lat], v: id, day: videos[id].date });
  let here = null;
  for (const left of of.values()) {
    while (left.length) {
      const far = (t) => (here ? hav(here.at, t.at) : 0);
      [here] = left.splice(left.indexOf(left.reduce((a, b) => (far(b) < far(a) ? b : a))), 1);
      if (!out.some((t) => t.name === here.name)) out.push(here);
    }
  }
  return out;
}

// Towns that would stand on top of each other are one stop: [{ names, points, at, v, day }], where `km` is how near that is.
function townGroups(towns, km) {
  const out = [];
  for (const t of towns) {
    const g = out.find((o) => hav(o.at, t.at) <= km);
    if (g) { g.names.push(t.name); g.points.push(t.at); } else out.push({ names: [t.name], points: [t.at], at: t.at, v: t.v, day: t.day });
  }
  return out;
}

// How many countries it was by the streamer's own count, at the end of `year`: {n, day, v, t}, without v
// and t where nobody can hear it, or null (D-163). `own` as in places.json, the oldest first.
function ownCount(own, year = null) {
  const last = (own || []).filter(([, day]) => !year || day.slice(0, year.length) <= year).at(-1);
  return last ? { n: last[0], day: last[1], v: last[2], t: last[3] } : null;
}

// The outlines' own names are English, and short for a map ("Dem. Rep. Congo"); those, and all
// names in another language, come from the browser's list of country names.
function countryNamer() {
  let names = null;
  try { names = new Intl.DisplayNames([language], { type: "region" }); } catch (_) { /* old */ }
  return (code, name) => {
    if (language === "en" && !name.includes(".") || !names) return name;
    try { return names.of(code) || name; } catch (_) { return name; }
  };
}

// --- the game "Which country is this?" (D-155, D-197) -------------------------------------------

// The ten of today out of data/guess.json: {day, next, ten: [{id, code, at}]}, `at` the seconds of its pictures
// of the place, none where the stream's own picture is asked. `now` in milliseconds. A day is
// one of UTC, so everybody has the same ten at the same time; after the last day that was drawn the first
// one comes again.
const DAY_MS = 86400000;
const nextGame = (now) => (Math.floor(now / DAY_MS) + 1) * DAY_MS;

function guessToday(drawn, now, days = drawn.days) {
  const today = Math.floor(now / DAY_MS), n = days.length, at = (today - Date.parse(drawn.from) / DAY_MS) % n;
  return { day: new Date(today * DAY_MS).toISOString().slice(0, 10), next: nextGame(now),
    ten: days[(at + n) % n].map(([id, code, seconds, place, name]) => ({ id: String(id), code, at: seconds || [], ...(place && { place, name }) })) };
}

// Points on the shortest way over the globe from `a` to `b`, [longitude, latitude]. A longitude goes on over 180, so the
// line is one line on every map.
function greatCircle(a, b, steps = 48) {
  const rad = Math.PI / 180, on = ([x, y]) => [Math.cos(y * rad) * Math.cos(x * rad), Math.cos(y * rad) * Math.sin(x * rad), Math.sin(y * rad)];
  const p = on(a), q = on(b), w = hav(a, b) / 6371, out = [a];
  for (let i = 1; i <= steps && w > 1e-6; i++) {
    const [u, v] = [Math.sin((1 - i / steps) * w), Math.sin(i / steps * w)], [x, y, z] = [0, 1, 2].map((k) => u * p[k] + v * q[k]);
    const last = out.at(-1)[0], lon = Math.atan2(y, x) / rad;
    out.push([lon + 360 * Math.round((last - lon) / 360), Math.atan2(z, Math.hypot(x, y)) / rad]);
  }
  return out;
}

const halfWay = (a, b) => { const [x, y] = greatCircle(a, b, 2).at(1) || a; return [((x + 540) % 360) - 180, y]; };

// The edges that two countries have in common, as lines: `rings` of all of them. The outlines were drawn from one line,
// so neighbours have the same corners; a coast stands in one ring alone.
function sharedEdges(rings) {
  const seen = new Set(), out = [], key = (a, b) => `${a[0]},${a[1]},${b[0]},${b[1]}`;
  for (const ring of rings) {
    let line = null;
    for (let i = 1; i < ring.length; i++) {
      const [a, b] = [ring[i - 1], ring[i]];
      if (seen.has(key(b, a)) || seen.has(key(a, b))) {
        if (line) line.push(b);
        else out.push(line = [a, b]);
      } else {
        seen.add(key(a, b));
        line = null;
      }
    }
  }
  return out;
}

// A point well inside of a ring: of a net over it, the one that is farthest from its corners.
function insideOf(ring) {
  const net = 16, some = ring.filter((_, i) => i % Math.ceil(ring.length / 200) === 0), xs = ring.map((p) => p[0]), ys = ring.map((p) => p[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  let best = [(x0 + x1) / 2, (y0 + y1) / 2], most = -1;
  for (let i = 1; i < net; i++) {
    for (let j = 1; j < net; j++) {
      const p = [x0 + (x1 - x0) * i / net, y0 + (y1 - y0) * j / net], squeeze = Math.cos(p[1] * Math.PI / 180);
      let inside = false;
      for (let a = 0, b = ring.length - 1; a < ring.length; b = a++) {
        const [xa, ya] = ring[a], [xb, yb] = ring[b];
        if ((ya > p[1]) !== (yb > p[1]) && p[0] < (xb - xa) * (p[1] - ya) / (yb - ya) + xa) inside = !inside;
      }
      const room = inside ? Math.min(...some.map(([x, y]) => Math.hypot((x - p[0]) * squeeze, y - p[1]))) : -1;
      if (room > most) [best, most] = [p, room];
    }
  }
  return best;
}

// A point as [longitude, latitude] on the flat map of a year: Equal Earth (Savric, Patterson and
// Jenny, 2018), on which every country has its true size. x goes to 2.707 at 180 degrees east, y
// upwards to 1.317 at the pole.
function equalEarth([lon, lat]) {
  const [a, b, c, d] = [1.340264, -0.081106, 0.000893, 0.003796];
  const t = Math.asin(Math.sqrt(3) / 2 * Math.sin(lat * Math.PI / 180)), t2 = t * t, t6 = t2 ** 3;
  return [2 * Math.sqrt(3) * lon * Math.PI / 180 * Math.cos(t) / (3 * (a + 3 * b * t2 + t6 * (7 * c + 9 * d * t2))),
    t * (a + b * t2 + t6 * (c + d * t2))];
}

// The way back, [longitude, latitude]; null for a point beside the globe.
function fromEqualEarth([x, y]) {
  const [a, b, c, d] = [1.340264, -0.081106, 0.000893, 0.003796];
  let t = y / a;
  for (let i = 0; i < 12; i++) {
    const t2 = t * t, t6 = t2 ** 3;
    t -= (t * (a + b * t2 + t6 * (c + d * t2)) - y) / (a + 3 * b * t2 + t6 * (7 * c + 9 * d * t2));
  }
  const t2 = t * t, t6 = t2 ** 3, sine = 2 * Math.sin(t) / Math.sqrt(3);
  const lon = 3 * x * (a + 3 * b * t2 + t6 * (7 * c + 9 * d * t2)) / (2 * Math.sqrt(3) * Math.cos(t)) * 180 / Math.PI;
  return Math.abs(sine) > 1 || Math.abs(lon) > 180 ? null : [lon, Math.asin(sine) * 180 / Math.PI];
}

// How far `point` is from the country with these rings: {km, at}, `at` its nearest point. 0 inside; a hole
// is another country. Every edge is looked at on a map around `point`, so an edge that is near is exact. The
// rings end at 180 degrees, so what lies inside is asked on the map as it is, never on the one around `point`.
function landGap(point, rings) {
  const [lon, lat] = point, squeeze = Math.cos(lat * Math.PI / 180), aside = (x) => ((x - lon + 540) % 360) - 180;
  let inside = false, best = { km: Infinity, at: point };
  const look = (x, y) => { const at = [lon + x, y], km = hav(point, at); if (km < best.km) best = { km, at: [((at[0] + 540) % 360) - 180, y] }; };
  for (const ring of rings) {
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [x1, y1] = [aside(ring[i][0]), ring[i][1]], [x0, y0] = [aside(ring[j][0]), ring[j][1]];
      look(x1, y1);
      if ((y0 > lat) !== (y1 > lat) && lon < (ring[i][0] - ring[j][0]) * (lat - y0) / (y1 - y0) + ring[j][0]) inside = !inside;
      if (Math.abs(x1 - x0) > 180) continue;             // it crosses the back of the globe, seen from here
      const dx = (x1 - x0) * squeeze, dy = y1 - y0, long = dx * dx + dy * dy;
      const part = long ? -(x0 * squeeze * dx + (y0 - lat) * dy) / long : 0;
      if (part > 0 && part < 1) look(x0 + part * (x1 - x0), y0 + part * dy);
    }
  }
  return inside ? { km: 0, at: point } : best;
}

// The points of an answer that is `km` away from the country: 100 in it, 95 at 100 km, 61 at 1,000 km.
const guessPoints = (km) => (km ? Math.min(99, Math.round(100 * Math.exp(-km / 2000))) : 100);

// The same where the exact place is asked (D-236): a town is a point in its middle, so 100 up to 25 km from it; 83 at 134 km.
const PLACE_KM = 25;
const placePoints = (km) => (km <= PLACE_KM ? 100 : Math.min(99, Math.round(100 * Math.exp(-km / 700))));

// What the text to share has for each answer (D-201): the number, and a sign that goes with it, five in a
// line. Who changes one number has to change its sign and the sum, too.
const GUESS_SIGNS = [[100, "\u{1F3AF}"], [90, "\u{1F525}"], [70, "\u{2728}"], [50, "\u{1F642}"], [25, "\u{1F327}\u{FE0F}"], [0, "\u{1F9CA}"]];
const guessSign = (points) => GUESS_SIGNS.find(([from]) => points >= from)[1];
function guessLines(points) {
  const all = points.map((n) => `${n}${guessSign(n)}`), lines = [];
  while (all.length) lines.push(all.splice(0, 5).join(" "));
  return lines;
}

// ---- the turning globe -------------------------------------------------------
// Judges whether a computer keeps up: feed it the time of every drawn frame. It answers
// false once the middle frame of the last 60 took longer than 1000 / FPS_MIN. A pause of
// over half a second is a tab that was away, not a slow computer: counting starts again.
const FPS_MIN = 30;
function frameJudge(count = 60) {
  let last = null, took = [];
  return (now) => {
    const d = last === null ? null : now - last;
    last = now;
    if (d === null) return true;
    if (d > 500) { took = []; return true; }
    took.push(d);
    if (took.length < count) return true;
    const middle = took.sort((a, b) => a - b)[Math.floor(count / 2)];
    took = [];
    return middle <= 1000 / FPS_MIN + 1;       // a clock that rounds to 33.4 ms is still 30
  };
}

// ---- the searched words inside a context line --------------------------------
// -> [[start, end], ...] character ranges of `text` that match the query. Folding can
// change a word's length, so the match runs on tokens and maps back to raw words.
function markRanges(text, query) {
  const toks = [], from = [];
  for (const m of String(text).matchAll(/[\p{L}\p{N}\p{M}'’]+/gu)) {
    for (const t of tokenize(m[0])) { toks.push(t); from.push([m.index, m.index + m[0].length]); }
  }
  return slideMatchAny(toks, query).map(({ i, n }) => [from[i][0], from[i + n - 1][1]]);
}

// -> [start, end] of the first place in `text` whose folded form is `pat` (already
// folded), or null. Folding can drop or change letters, so each folded letter remembers
// the raw one it came from.
function foldedRange(text, pat) {
  let out = "";
  const from = [];                        // folded index -> [raw start, raw end]
  let i = 0;
  for (const ch of String(text)) {
    const f = fold(ch);
    if (!f && from.length) from[from.length - 1][1] = i + ch.length;   // a lone accent
    for (let k = 0; k < f.length; k++) from.push([i, i + ch.length]);
    out += f;
    i += ch.length;
  }
  const at = pat ? out.indexOf(pat) : -1;
  return at < 0 ? null : [from[at][0], from[at + pat.length - 1][1]];
}

// Occurrences -> [[day, count], ...] sorted by day, joining each occurrence's video_stem to
// videos.json's day. Stems with no day (or unknown stems) are dropped - the timeline charts
// the walk days only. Feeds the word-timeline sparkline on words.html.
function countByDay(occ, videos) {
  const per = new Map();
  for (const o of occ || []) {
    const v = videos && videos[o.video_stem];
    const d = v && v.day != null ? v.day : null;
    if (d == null) continue;
    per.set(d, (per.get(d) || 0) + 1);
  }
  return [...per.entries()].sort((a, b) => a[0] - b[0]);
}

// What a row calls a stream: {name, part}. Its title without the day and without "[ Part 2 ]",
// because the row says both beside it. The day goes only where a title begins or ends with it
// and only when it is the stream's own; a title that is nothing else stays whole. The part is
// PART of stats.py; tests/fixtures/titles.json pins both.
const PART = /[\[(]?\s*(?<![\p{L}\p{N}_])(?:part|pt|teil|parte|partie)(?![\p{L}\p{N}_])\.?\s*(\d+)(?:\s*\/\s*\d+)?\s*[\])]?|[\[(]\s*(\d+)\s*\/\s*\d+\s*[\])]/giu;
const EDGE = "[\\s\\-|,:\u00b7]*";
// Whether a title holds the folded text: as YouTube has it, and as the row shows it. The first page and Words count alike.
const titleHit = (v, pat) => [v.title || "", streamName(v).name, v.date || ""].some((said) => fold(said).includes(pat));

const streamNames = new WeakMap();        // a list draws the same streams again and again

function streamName(v) {
  if (!streamNames.has(v)) streamNames.set(v, cutTitle(v.title || "", v.date));
  return streamNames.get(v);
}

function cutTitle(title, date) {
  const whole = { name: title.trim(), part: 0 };
  if (!date) return whole;
  const found = [...title.matchAll(PART)][0];
  const [y, m, d] = date.split("-");
  const month = `${MONTHS[m - 1]}[a-z]*\\.?`, day = `0?${Number(d)}(?:st|nd|rd|th)?`;
  const said = `(?:${y}[ ._/-]${m}[ ._/-]${d}(?!\\d)|(?<![a-z])${month}\\s+${day},?\\s+${y}|(?<!\\d)${day}\\s+${month},?\\s+${y})`;
  const name = title.replace(PART, " ")
    .replace(new RegExp(`^\\s*[\\[(\u3010]?\\s*${said}\\s*[\\])\u3011]?`, "i"), "")
    .replace(new RegExp(`[\\[(\u3010]?\\s*${said}\\s*[\\])\u3011]?\\s*$`, "i"), "")
    .replace(new RegExp(`^${EDGE}|${EDGE}$`, "g"), "").replace(/\s+/g, " ");
  return name ? { name, part: found ? Number(found[1] || found[2]) : 0 } : whole;
}

// Pick a random VOD moment from a videos.json map ({stem:{youtube_id,title,duration,chapters?}}).
// One moment at random -> {id, t, title}, or null. From the chosen ones; while they are few,
// every second time a chapter instead, or the same ones would come up again and again. A long
// video is likelier, so each hour of the archive has the same chance. A chapter with a third
// entry is one the operator's words keep out of here (D-114). `rand` is for the tests.
const ENOUGH_MOMENTS = 20;
function pickMoment(videos, chosen, chapters, rand = Math.random) {
  const one = (list) => list[Math.floor(rand() * list.length)];
  const open = (id) => videos[id] && !videos[id].rm;
  const pool = chosen.filter((m) => open(m.v));
  const long = chapters.filter(([id]) => open(id))
    .map(([id, list]) => [id, list.filter((c) => !c[2])]).filter(([, list]) => list.length);
  if (pool.length && (!long.length || pool.length >= ENOUGH_MOMENTS || rand() < 0.5)) {
    const m = one(pool);
    return { id: m.v, t: m.t, title: m.title, ...(m.at && { at: m.at }) };
  }
  if (!long.length) return null;
  const weight = ([id]) => Math.max(60, videos[id].dur || 0);
  let roll = rand() * long.reduce((sum, c) => sum + weight(c), 0);
  const [id, list] = long.find((c) => (roll -= weight(c)) < 0) || long[long.length - 1];
  const [t, title] = one(list);
  return { id, t, title };
}

// --- a list of moments and its link (T-076) ------------------------------------------------
// moments.html#list=Soup&m=<youtube id>.<second>.<seconds>,... carries the whole list. It comes
// from anybody, so only what has this shape is taken, and no more than LIST_MOST.

const LIST_MOST = 100, LIST_NAME = 80;
const LIST_ITEM = /^([\w-]{11})\.(\d{1,6})\.(\d{1,3})$/;

function listToLink({ name, items }) {
  const q = new URLSearchParams({ list: name });
  return `#${q}&m=${items.map((i) => `${i.y}.${i.t}.${i.s}`).join(",")}`;
}

function oneLine(text, most) {
  return [...String(text).replace(/[\p{C}\p{Z}\s]+/gu, " ").trim()].slice(0, most).join("");
}

// {name, items: [{y, t, s}]}, or null for a hash that is no list.
function listFromLink(hash) {
  const q = new URLSearchParams(hash.replace(/^#/, ""));
  const items = [], seen = new Set();
  for (const one of (q.get("m") || "").split(",").slice(0, LIST_MOST)) {
    const m = LIST_ITEM.exec(one);
    if (!m || seen.has(`${m[1]}.${m[2]}`) || !(Number(m[3]) > 0)) continue;
    seen.add(`${m[1]}.${m[2]}`);
    items.push({ y: m[1], t: Number(m[2]), s: Number(m[3]) });
  }
  return items.length ? { name: oneLine(q.get("list") || "", LIST_NAME), items } : null;
}

// Where the streams were, for a list from east to west (D-257). It begins at the date line in the Pacific, where the day does, and goes by
// the place on the map and not by the time zone: China is one zone from end to end. `places` as in places.json. -> {lonOf(code), at(id)}, the
// latter {code, town, lon} or null. A country stands where half of its streams were further east; a stream over a border counts for the
// country in which it began, and one with several towns for the most eastern of them.
function eastward(places) {
  const lonOf = new Map(Object.entries(places.lon || {})), of = new Map(), town = new Map();
  for (const [code, name, , lon, ids] of places.towns || []) {
    if (!of.has(code)) of.set(code, []);
    for (const id of ids) {
      of.get(code).push(lon);
      const key = `${code} ${id}`;
      if (!(town.get(key)?.lon >= lon)) town.set(key, { town: name, lon });
    }
  }
  for (const [code, all] of of) lonOf.set(code, all.sort((a, b) => a - b)[Math.floor(all.length / 2)]);
  const began = new Map();
  for (const kind of [5, 4]) for (const row of places.countries) for (const id of row[kind]) began.set(Number(id), row[0]);        // a stay goes over a layover
  for (const [id, [[, code]]] of Object.entries(places.parts || {})) began.set(Number(id), code);
  return { lonOf: (code) => lonOf.get(code) ?? null, at(id) {
    const code = began.get(Number(id));
    return code === undefined ? null : { code, town: "", lon: null, ...town.get(`${code} ${id}`) };
  } };
}

// The streams of `counts`, [[id, n], ...], in one part for each country: [{code, n, ids: [[id, n], ...]}], from east to west or, with `back`,
// from west to east; inside a country by town, then the newest first. What has no place stands at the end either way.
function byPlace(counts, places, videos, back = false) {
  const east = eastward(places), parts = new Map(), turn = back ? -1 : 1;
  const last = (a, b) => (a === null) - (b === null) || turn * (b - a);
  for (const [id, n] of counts) {
    const at = east.at(id), code = at ? at.code : "";
    if (!parts.has(code)) parts.set(code, { code, n: 0, ids: [] });
    parts.get(code).n += n;
    parts.get(code).ids.push([id, n, at]);
  }
  const day = (id) => (videos[id] && videos[id].date) || "";
  for (const p of parts.values()) p.ids.sort((a, b) => (p.code ? last(a[2].lon, b[2].lon) : 0) || day(b[0]).localeCompare(day(a[0])) || a[0] - b[0]);
  return [...parts.values()].sort((a, b) => !a.code - !b.code || last(east.lonOf(a.code), east.lonOf(b.code)) || a.code.localeCompare(b.code));
}

// "1 minute 50", "45 seconds", "1 hour 2 minutes"
function spanText(seconds) {
  const s = Math.round(seconds), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
  if (h) return m ? `${plural(h, "hour")} ${plural(m, "minute")}` : plural(h, "hour");
  if (m) return s % 60 ? say("{minutes} {s}", { minutes: plural(m, "minute"), s: s % 60 }) : plural(m, "minute");
  return plural(s, "second");
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { eastward, byPlace, weekHours, placePoints, guessSign, guessLines, fold, tokenize, hav, cumDist, lerpAt, interpAlongLine, kmAt, pointAt, fineDays, roadDays, roadUntil, boxAround, dayRanges, placeRows, groupSpots, dayKm, fitBox, shortDay, streamsNote, dateSpan, tripFacts, tToFrac, ctxWindow, slideMatch, slideMatchAny, groupLines, sentenceAt, splitAlts, pickMoment, countByDay, shardNames, videoMatches, langNamer, yearOf, yearsDesc, yearToTell, weekOf, weekStart, weekShader, markRanges, foldedRange, frameJudge, equalEarth, fromEqualEarth, landGap, guessPoints, countryRows, HEAT, heatOf, inDays, arrivalsOf, townsOf, townGroups, ownCount, countryNamer, streamName, listToLink, listFromLink, spanText, oneLine, nextGame, guessToday, greatCircle, halfWay, sharedEdges, insideOf };
}
