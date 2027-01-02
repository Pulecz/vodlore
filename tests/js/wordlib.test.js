"use strict";
// Zero-dep unit tests for site/wordlib.js (the geo/phrase math the pages share with
// wayword). Run: `node --test tests/js/` (or `make test-js`).
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
Object.assign(globalThis, require("../../site/say.js"));       // loaded before it on every page
const L = require("../../site/wordlib.js");

test("interpAlongLine: endpoints + midpoint by arc length", () => {
  assert.deepEqual(L.interpAlongLine([[0, 0], [10, 0]], 0), [0, 0]);
  assert.deepEqual(L.interpAlongLine([[0, 0], [10, 0]], 1), [10, 0]);
  assert.deepEqual(L.interpAlongLine([[0, 0], [10, 0]], 0.5), [5, 0]); // exact 2-pt midpoint
  // L-shape at the equator: the two legs are equal length, so frac 0.5 = the corner.
  assert.deepEqual(L.interpAlongLine([[0, 0], [10, 0], [10, 10]], 0.5), [10, 0]);
});

test("tToFrac: anchors lerp -> t/duration -> rank", () => {
  const anc = [{ t: 0, frac: 0 }, { t: 100, frac: 1 }];
  assert.equal(L.tToFrac(anc, 999, 50, 0, 1), 0.5); // lerp between anchors
  assert.equal(L.tToFrac(anc, 999, -5, 0, 1), 0); // clamp to first
  assert.equal(L.tToFrac(anc, 999, 200, 0, 1), 1); // clamp to last
  assert.equal(L.tToFrac(null, 200, 50, 0, 1), 0.25); // t/duration
  assert.equal(L.tToFrac(null, 0, 50, 1, 3), 0.5); // no duration -> rank 1/(3-1)
  assert.equal(L.tToFrac(null, null, 50, 0, 1), 0); // nothing placeable
});

test("slideMatch: non-overlapping hit indices (== occurrences advance-by-n)", () => {
  assert.deepEqual(L.slideMatch(["a", "b", "a", "b"], ["a", "b"]), [0, 2]);
  assert.deepEqual(L.slideMatch(["a", "a", "a"], ["a", "a"]), [0]); // 0-1, then 2 alone
  assert.deepEqual(L.slideMatch(["x", "y", "z"], ["a"]), []);
  assert.deepEqual(L.slideMatch(["a", "b"], []), []); // empty query
});

test("slideMatchAny: |-alternation union, longest alt wins (== occurrences)", () => {
  const toks = ["shut", "up", "then", "shut", "your", "wonder", "shut"];
  assert.deepEqual(L.slideMatchAny(toks, "shut up|shut your|wonder"),
    [{ i: 0, n: 2 }, { i: 3, n: 2 }, { i: 5, n: 1 }]);
  // longest wins: the 'shut' inside 'shut up' isn't separately matched
  assert.deepEqual(L.slideMatchAny(toks, "shut up|shut"),
    [{ i: 0, n: 2 }, { i: 3, n: 1 }, { i: 6, n: 1 }]);
  // single alt == slideMatch start indices
  assert.deepEqual(L.slideMatchAny(toks, "shut").map((x) => x.i), L.slideMatch(toks, ["shut"]));
});

test("ctxWindow: +/-pad bisect joins the right raw tokens", () => {
  const entries = [[0, "a"], [1, "b"], [2, "c"], [3, "d"]];
  const starts = entries.map((e) => e[0]);
  assert.equal(L.ctxWindow(entries, starts, 1, 1.5), "a b c"); // window [-0.5, 2.5]
  assert.equal(L.ctxWindow(entries, starts, 1.5, 0.6), "b c"); // window [0.9, 2.1]
});

test("tokenize: lowercase, drop punctuation, keep apostrophes/digits (== WORD_RE)", () => {
  assert.deepEqual(L.tokenize("Bear Spray!"), ["bear", "spray"]);
  assert.deepEqual(L.tokenize("don't [censored] 12"), ["don't", "censored", "12"]);
  assert.deepEqual(L.tokenize("..."), []);
});

test("shardNames: split key first, then one-char; D-067 keys for 1-char and w words", () => {
  assert.deepEqual(L.shardNames("hello"), ["index-he", "index-h"]);
  assert.deepEqual(L.shardNames("a"), ["index-a_", "index-a"]); // slug[:2] is "a_" (D14)
  assert.deepEqual(L.shardNames("don't"), ["index-do", "index-d"]);
  assert.deepEqual(L.shardNames("안녕하세요"), ["index-w_c5", "index-w"]); // U+C548 block
  assert.deepEqual(L.shardNames("3x3"), ["index-3x", "index-3"]);
});

test("shardNames matches the shared Python fixture (export.shard_names)", () => {
  const shards = JSON.parse(
    fs.readFileSync(path.join(__dirname, "..", "fixtures", "shard_parity.json"), "utf8"));
  assert.ok(shards.cases.length >= 10);
  for (const c of shards.cases) {
    assert.deepEqual(L.shardNames(c.word), c.names, JSON.stringify(c.word));
  }
});

test("videoMatches: year (incl. undated) and collection facets", () => {
  const v = { date: "2024-03-01", cols: [2, 5] };
  assert.ok(L.videoMatches(v, null, null));
  assert.ok(L.videoMatches(v, "2024", 5));
  assert.ok(!L.videoMatches(v, "2023", null));
  assert.ok(!L.videoMatches(v, null, 3));
  assert.ok(L.videoMatches({ date: null, cols: [] }, "undated", null));
  assert.ok(!L.videoMatches({ date: null, cols: [] }, "2024", null));
  assert.ok(L.videoMatches(v, "2024-03", null) && L.videoMatches(v, "2024-03-01", null));
  assert.ok(!L.videoMatches(v, "2024-03-0", null) && !L.videoMatches(v, "2024-03-02", null));
});

test("weekHours: as the export counts them (stats.weeks_of)", () => {
  assert.deepEqual(L.weekHours([["2024-02-26", 30], ["2024-01-06", 217], ["2024-01-20", 5]]), { "2024-0": 48, "2024-2": 6, "2024-8": 30 });
  assert.deepEqual(L.weekHours([]), {});
  assert.equal(Math.max(...Object.values(L.weekHours([1, 2, 3, 4, 5, 6, 7].map((d) => [`2024-01-0${d}`, 90])))), 168);
});

test("weekOf / weekStart: seven-day weeks from January 1st, 53 columns in every year", () => {
  assert.equal(L.weekOf("2024-01-01"), 0);
  assert.equal(L.weekOf("2024-01-07"), 0);
  assert.equal(L.weekOf("2024-01-08"), 1);
  assert.equal(L.weekOf("2024-12-31"), 52); // leap year: day 366
  assert.equal(L.weekOf("2023-12-31"), 52);
  assert.equal(L.weekStart(2024, L.weekOf("2024-03-05")), "2024-03-04");
});

test("weekShader: shades are quarters of the archive's own weeks", () => {
  const shade = L.weekShader([40, 10, 30, 20]);
  assert.deepEqual([10, 20, 30, 40].map(shade), [1, 2, 3, 4]);
  assert.equal(L.weekShader([5])(5), 4); // a single week is a bright one
});

test("yearsDesc: newest first, undated last", () => {
  assert.deepEqual(L.yearsDesc({ 1: { date: "2023-01-01" }, 2: { date: null }, 3: { date: "2024-01-01" } }),
    ["2024", "2023", "undated"]);
  assert.deepEqual(L.yearsDesc({}), []);
});

test("yearToTell: the year of the newest stream, and in January the one before", () => {
  assert.deepEqual(L.yearToTell(["2024-12-31", "2025-02-01", "2025-03-04", "2025-03-04", null]), { year: "2025", days: 2 });
  assert.deepEqual(L.yearToTell(["2024-12-30", "2024-12-31", "2025-01-31"]), { year: "2024", days: 2 });
  assert.deepEqual(L.yearToTell(["2023-12-31", "2025-01-02"]), { year: "2025", days: 1 });   // no stream in 2024
  assert.deepEqual([L.yearToTell([]), L.yearToTell([null, undefined])], [null, null]);
});

test("markRanges: the searched words, by character range, whatever folding does", () => {
  const marked = (text, q) => L.markRanges(text, q).map(([a, b]) => text.slice(a, b));
  assert.deepEqual(marked("the Ferry, the ferryman", "ferry"), ["Ferry"]);
  assert.deepEqual(marked("so Hello   World again", '"hello world"'), ["Hello   World"]);
  assert.deepEqual(marked("a caf\u00e9 or tea", "cafe|tea"), ["caf\u00e9", "tea"]);
  assert.deepEqual(marked("\u2026 don\u2019t go", "don't"), ["don\u2019t"]);
  assert.deepEqual(marked("nothing here", "ferry"), []);
});

test("videoMatches: language facet; a video with no recorded language never matches one", () => {
  const v = { date: "2024-03-01", cols: [2], lang: "ko" };
  assert.ok(L.videoMatches(v, "2024", 2, "ko"));
  assert.ok(!L.videoMatches(v, null, null, "en"));
  assert.ok(!L.videoMatches({ date: null, cols: [] }, null, null, "ko"));
  assert.ok(L.videoMatches({ date: null, cols: [] }, null, null, null));
});

test("langNamer: English names, the code where none is known", () => {
  const name = L.langNamer();
  assert.equal(name("ko"), "Korean");
  assert.equal(name("en"), "English");
  assert.equal(name("zz-not-a-code!"), "zz-not-a-code!");
});

test("pickMoment: chosen ones, chapters while they are few, never a removed video", () => {
  const videos = { 1: { dur: 100 }, 2: { dur: 900 }, 3: { dur: 5000, rm: 1 } };
  const chapters = [[1, [[10, "c1"], [50, "c2"]]], [2, [[7, "far"]]], [3, [[1, "gone"]]]];
  const rolls = (...r) => () => r.shift();
  assert.deepEqual(L.pickMoment(videos, [], chapters, rolls(0.05, 0.9)), { id: 1, t: 50, title: "c2" });
  assert.deepEqual(L.pickMoment(videos, [], chapters, rolls(0.5, 0)), { id: 2, t: 7, title: "far" });
  assert.equal(L.pickMoment(videos, [], chapters, rolls(0.999999, 0)).id, 2, "the removed one has no weight");
  const chosen = [{ v: 3, t: 4, title: "gone" }, { v: 2, t: 5, title: "best" }];
  assert.deepEqual(L.pickMoment(videos, chosen, chapters, rolls(0.4, 0.9)), { id: 2, t: 5, title: "best" });
  assert.equal(L.pickMoment(videos, chosen, chapters, rolls(0.6, 0.05, 0)).title, "c1");
  const many = Array.from({ length: 20 }, (_, i) => ({ v: 1, t: i, title: `m${i}` }));
  assert.equal(L.pickMoment(videos, many, chapters, rolls(0.99)).title, "m19", "enough: chapters rest");
  assert.equal(L.pickMoment(videos, chosen, [], rolls(0)).title, "best");
  assert.equal(L.pickMoment(videos, [], []), null);
  const quiet = [[1, [[10, "a bad night", 1], [50, "c2"]]], [2, [[7, "another", 1]]]];
  for (const r of [0, 0.4, 0.99]) assert.equal(L.pickMoment(videos, [], quiet, rolls(r, r)).title, "c2");
  assert.equal(L.pickMoment(videos, [], [quiet[1]], rolls(0, 0)), null, "nothing else to draw");
});

test("countByDay: joins stems to days, drops unknown, sorted by day", () => {
  const videos = { v1: { day: 3 }, v2: { day: 1 }, v3: {} };
  const occ = [
    { video_stem: "v1" }, { video_stem: "v1" }, { video_stem: "v2" },
    { video_stem: "v3" },   // no day -> dropped
    { video_stem: "ghost" }, // unknown stem -> dropped
  ];
  assert.deepEqual(L.countByDay(occ, videos), [[1, 1], [3, 2]]);
  assert.deepEqual(L.countByDay([], videos), []);
  assert.deepEqual(L.countByDay(occ, {}), []);
});

test("kmAt and pointAt: a second of a video lands on its day's line", () => {
  const pairs = [[0, 0], [100, 10], [300, 20]];
  assert.deepEqual([-5, 0, 50, 100, 200, 300, 999].map((t) => L.kmAt(pairs, t)),
    [0, 0, 5, 10, 15, 20, 20]);
  assert.equal(L.kmAt([[0, 3], [0, 3]], 0), 3);        // a video of unknown length
  // two lines of one day (a ferry between them), the km at every vertex
  const lines = [[[0, 50, 0], [1, 50, 10]], [[2, 50, 20], [3, 50, 30]]];
  assert.deepEqual(L.pointAt(lines, 5), [0.5, 50]);
  assert.deepEqual(L.pointAt(lines, 25), [2.5, 50]);
  assert.deepEqual(L.pointAt(lines, 99), [3, 50]);
  assert.equal(L.dayKm(lines), 20);                    // the hop is not ridden
});

test("equalEarth: the published width, height and the middle of the map", () => {
  assert.deepEqual(L.equalEarth([0, 0]), [0, 0]);
  assert.ok(Math.abs(L.equalEarth([180, 0])[0] - 2.70663) < 1e-5 && Math.abs(L.equalEarth([0, 90])[1] - 1.31733) < 1e-4);
  const [x, y] = L.equalEarth([-73.6, 45.5]);          // west is left, north is up
  assert.ok(x < 0 && y > 0);
  const [west, north] = L.equalEarth([-10, 60]), [east, south] = L.equalEarth([10, 40]);
  assert.ok(west < east && north > south);
});

test("fitBox: the box fills the picture inside its border, north is up", () => {
  const at = L.fitBox([10, 40, 20, 41], 420, 240, 20);
  const [x0, y0] = at([10, 40]), [x1, y1] = at([20, 41]);
  assert.ok(Math.abs(x0 - 20) < 1e-9 && Math.abs(x1 - 400) < 1e-9);
  assert.ok(y1 < y0 && Math.abs((y0 + y1) / 2 - 120) < 1e-9);
  assert.ok(at([15, 40.5]).every(Number.isFinite) && L.fitBox([1, 1, 1, 1], 9, 9, 1)([1, 1])[0] === 4.5);
  assert.ok(at([0, -90]).every(Number.isFinite), "the pole of Antarctica's outline");
});

test("streamsNote: since when, but only when the days are known", () => {
  const years = [["2025", 9.5, 9, 100, 10], ["undated", 1, 1, 0, 0]];
  assert.equal(L.streamsNote({ videos: 10, streams: 10, first: "2025-03-01", years }), "since 1 March 2025");
  assert.equal(L.streamsNote({ videos: 10, streams: 8, first: "2025-03-01", years }), "in 10 videos since 1 March 2025");
  assert.equal(L.streamsNote({ videos: 9, streams: 9, first: "2025-03-01", years }), "1 without a day yet");
  assert.equal(L.streamsNote({ videos: 9, streams: 8, first: "2025-03-01", years }), "in 9 videos, 1 without a day yet");
  assert.equal(L.streamsNote({ videos: 1, streams: 1, first: null, years: [] }), "");
});

test("dateSpan and tripFacts: what a trip says about itself", () => {
  assert.equal(L.dateSpan("2025-04-18", "2025-04-23"), "18-23 Apr 2025");
  assert.equal(L.dateSpan("2025-04-28", "2025-05-03"), "28 Apr - 3 May 2025");
  assert.equal(L.dateSpan("2024-12-30", "2025-01-02"), "30 Dec 2024 - 2 Jan 2025");
  assert.equal(L.dateSpan("2025-04-18", "2025-04-18"), "18 Apr 2025");
  const videos = { 1: { date: "2025-04-18" }, 2: { date: "2025-04-19" }, 3: {} };
  assert.deepEqual(L.tripFacts({ videos: { 1: { day: 1 }, 2: {}, 3: {} },
    days: { 1: [], 2: [], 3: [] }, km: 1412 }, videos),
  { dates: "18-19 Apr 2025", last: "2025-04-19", meta: "2 days - 3 videos - 1,412 km" }, "days with a stream, not route days");
  assert.equal(L.tripFacts({ videos: { 3: { day: 1 }, 4: { day: 2 } } }, { 3: {}, 4: {} }).meta, "2 days - 2 videos", "no dates: the numbers");
  assert.deepEqual(L.tripFacts({ videos: { 3: {} } }, videos), { dates: "", last: "", meta: "1 video" });
});

test("placeRows and groupSpots: moments on a day's line, near ones as one spot", () => {
  const trip = { days: { 1: [[[10, 50, 0], [11, 50, 100]]] },
    videos: { 1: { day: 1, a: [[0, 0], [100, 50]] }, 2: { day: 2, a: [[0, 0]] }, 3: { day: 1 } } };
  const rows = [[1, 0], [1, 100], [1, 100], [1, 101], [2, 5], [3, 5]].map(([vid, t]) => ({ vid, t }));
  const placed = L.placeRows(trip, rows);
  assert.deepEqual(placed.map((p) => [p.day, p.km]), [[1, 0], [1, 50], [1, 50], [1, 50]]);
  assert.ok(Math.abs(placed[1].at[0] - 10.5) < 1e-9, "half way");
  const spots = L.groupSpots(placed, ([lon]) => [(lon - 10) * 100, 0], 12);
  assert.deepEqual(spots.map((s) => [s.x, s.rows.length]), [[50, 3], [0, 1]]);
  assert.equal(L.groupSpots(placed, ([lon]) => [(lon - 10) * 10, 0], 12).length, 1);
});

test("fineDays: the full lines get the kilometres of the small ones", () => {
  const days = { 1: [[[10, 50, 0], [11, 50, 70]], [[12, 50, 70], [13, 50, 140]]], 2: [[[0, 0, 0], [1, 1, 5]]] };
  const line = (day, ...coordinates) => ({ properties: { day }, geometry: { type: "MultiLineString", coordinates } });
  const fine = L.fineDays(days, [line(1, [[10, 50], [10.5, 50], [11, 50]], [[12, 50], [13, 50]]), line(2, [[0, 0], [1, 1]], [[2, 2], [3, 3]]), line(3, [[0, 0], [1, 1]])]);
  assert.deepEqual(fine[1].map((l) => l.map((p) => Math.round(p[2]))), [[0, 35, 70], [70, 140]]);
  assert.equal(fine[2], days[2], "another number of lines: the small ones stay");
  assert.equal(fine[3], undefined);
  assert.deepEqual(L.fineDays(days, [{ properties: { day: 2 }, geometry: { type: "LineString", coordinates: [[0, 0, 300], [1, 1, 310]] } }])[2][0].map((p) => p.length), [3, 3]);
});

test("foldedRange: the matched letters in the text as written", () => {
  const cut = (text, q) => {
    const r = L.foldedRange(text, L.fold(q));
    return r && text.slice(...r);
  };
  assert.equal(cut("Night MARKET walk", "market"), "MARKET");
  assert.equal(cut("Caf\u00e9 stop", "cafe"), "Caf\u00e9");
  assert.equal(cut("Cafe\u0301 stop", "cafe"), "Cafe\u0301", "an accent of its own goes along");
  assert.equal(cut("\ud83d\udea2 ferry", "ferry"), "ferry");
  assert.equal(cut("ferry", "boat"), null);
  assert.equal(L.foldedRange("ferry", ""), null);
});

test("frameJudge: a slow computer stops the globe, a tab that was away does not", () => {
  const run = (gaps) => {
    const keepsUp = L.frameJudge();
    let now = 1000;
    keepsUp(now);
    return gaps.every((g) => keepsUp(now += g));
  };
  assert.ok(run(Array(600).fill(16.7)));
  assert.ok(run(Array(600).fill(33.4)), "30 frames a second is enough");
  assert.ok(!run(Array(60).fill(50)), "20 frames a second is not");
  assert.ok(run(Array(600).fill(16.7).map((g, i) => (i % 10 ? g : 60))), "a hiccup now and then");
  assert.ok(run([...Array(59).fill(50), 60000, ...Array(59).fill(50)]), "the tab was away");
});

test("countryRows: visited, only passed through, or still to go, by the end of a year", () => {
  const videos = { 1: { date: "2019-05-02", dur: 7200 }, 2: { date: "2021-01-01", dur: 3600 },
    3: { date: null, dur: 3600 }, 4: { date: "2020-06-01", dur: 60 } };
  const list = [["KR", "South Korea", "Asia", 1, [1, 2, 3], []], ["QA", "Qatar", "Asia", 1, [], [4]],
    ["TW", "Taiwan", "Asia", 0, [9], []]];
  const say = (year) => L.countryRows(list, videos, year).map((r) => [r.is, r.n, r.hours, r.first, r.last]);
  assert.deepEqual(say(null), [["visited", 3, 4, "2019-05-02", "2021-01-01"],
    ["passed", 0, 0, "2020-06-01", "2020-06-01"], ["", 0, 0, "", ""]], "an unknown video is none");
  assert.deepEqual(say("2019"), [["visited", 1, 2, "2019-05-02", "2019-05-02"], ["", 0, 0, "", ""], ["", 0, 0, "", ""]]);
  assert.deepEqual(say("2018").map((r) => r[0]), ["", "", ""]);
  const name = L.countryNamer();
  assert.equal(name("KR", "South Korea"), "South Korea");
  assert.ok(!name("CD", "Dem. Rep. Congo").includes("Rep."));
});

test("heatOf: five steps from cold to hot, the same in every year", () => {
  assert.deepEqual([0, 1, 2, 3, 9, 10, 29, 30, 99, 100, 714].map(L.heatOf), [0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5]);
  assert.equal(L.HEAT.length, 5);
});

test("countryRows: up to a day, as the journey asks", () => {
  const videos = { 1: { date: "2024-05-02", dur: 60 }, 2: { date: "2024-05-03", dur: 60 } }, list = [["KR", "South Korea", "Asia", 1, [1, 2], []]];
  assert.deepEqual(["2024-05-01", "2024-05-02", "2024-05-03"].map((day) => L.countryRows(list, videos, day)[0].n), [0, 1, 2]);
});

test("arrivalsOf: one for each time that another country comes, in the order of the days", () => {
  const on = (...days) => Object.fromEntries(days.map((date, i) => [i + 1, { date, dur: 60 }]));
  const say = (countries, videos) => L.arrivalsOf(countries.map(([c, ids]) => [c, c, "Asia", 1, ids, []]), videos).map((s) => `${s.code}${s.first ? "*" : ""} ${s.v} ${s.day.slice(8)}`);
  assert.deepEqual(say([["KR", [1, 2, 4]], ["JP", [3]]], on("2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04")), ["KR* 1 01", "JP* 3 03", "KR 4 04"]);
  assert.deepEqual(say([["KR", [1, 3]], ["JP", [2, 4]]], on("2024-01-01", "2024-01-02", "2024-01-02", "2024-01-03")), ["KR* 1 01", "JP* 2 02"], "on the day of a flight the old country is first");
  assert.deepEqual(say([["AT", [1, 2]], ["DE", [2]]], on("2024-01-01", "2024-01-02")), ["AT* 1 01", "DE* 2 02"], "a stream over a border");
  assert.deepEqual(say([["DE", [2]], ["AT", [1, 2]]], on("2024-01-01", "2024-01-02")), ["AT* 1 01", "DE* 2 02"], "whatever stands first in the file");
  assert.deepEqual(say([["KR", [1, 2, 9]]], { 1: { date: null, dur: 60 }, 2: { date: "2024-01-01", dur: 60 } }), ["KR* 2 01"], "none without a day, and none that is not on the site");
  assert.deepEqual(say([], {}), []);
});

test("one year: what was in it, what is new in it, and nothing of the others", () => {
  const videos = { 1: { date: "2023-12-30", dur: 60 }, 2: { date: "2024-01-02", dur: 3600 }, 3: { date: "2024-05-01", dur: 60 }, 4: { date: "2025-01-01", dur: 60 }, 5: { date: null, dur: 60 } };
  const list = [["KR", "South Korea", "Asia", 1, [1, 2, 5], []], ["JP", "Japan", "Asia", 1, [3, 4], []]];
  assert.deepEqual(L.countryRows(list, videos, "2024", "2024").map((r) => [r.is, r.n, r.hours, r.first]), [["visited", 1, 1, "2024-01-02"], ["visited", 1, 1 / 60, "2024-05-01"]]);
  assert.deepEqual(L.countryRows(list, videos, "2024-01-02", "2024").map((r) => r.n), [1, 0], "up to a day of it");
  assert.deepEqual(L.countryRows(list, videos, null, "2025").map((r) => r.n), [0, 1]);
  assert.deepEqual(L.arrivalsOf(list, videos, "2024", "2024").map((s) => [s.code, s.first, s.day, s.on]), [["KR", false, "2024-01-02", [2]], ["JP", true, "2024-05-01", [3]]], "a stay over New Year begins in January");
  assert.deepEqual(L.arrivalsOf(list, videos).map((s) => [s.code, s.on]), [["KR", [1, 2]], ["JP", [3, 4]]]);
  assert.deepEqual([["2024-03-01", "2024", "2024"], ["2025-01-01", "2024", "2024"], ["2023-12-31", "2024", null], ["", null, null], [null, "2024", null]].map((a) => L.inDays(...a)), [true, false, false, false, false]);
});

test("townsOf: each town of a stay once, the nearest first where a day has several", () => {
  const videos = { 1: { date: "2024-01-01" }, 2: { date: "2024-01-02" }, 3: { date: "2024-01-03" } };
  const towns = [["KR", "Busan", 35.2, 129.1, [2]], ["KR", "Daejeon", 36.4, 127.4, [2]], ["KR", "Seoul", 37.6, 127, [1, 3]], ["JP", "Tokyo", 35.7, 139.7, [2]], ["KR", "Jeju", 33.5, 126.5, [9]]];
  assert.deepEqual(L.townsOf({ code: "KR", on: [1, 2, 3] }, towns, videos).map((x) => [x.name, x.v, x.day]), [["Seoul", 1, "2024-01-01"], ["Daejeon", 2, "2024-01-02"], ["Busan", 2, "2024-01-02"]]);
  assert.deepEqual(L.townsOf({ code: "DE", on: [1] }, towns, videos), []);
});

test("townGroups: towns that would stand on each other are one stop, at the first of them", () => {
  const towns = [["Seoul", 37.6, 127, 1], ["Suwon", 37.3, 127, 1], ["Busan", 35.2, 129.1, 2], ["Incheon", 37.5, 126.7, 3]].map(([name, lat, lon, v]) => ({ name, at: [lon, lat], v, day: `2024-01-0${v}` }));
  assert.deepEqual(L.townGroups(towns, 100).map((g) => [g.names, g.at, g.v, g.day, g.points.length]), [[["Seoul", "Suwon", "Incheon"], [127, 37.6], 1, "2024-01-01", 3], [["Busan"], [129.1, 35.2], 2, "2024-01-02", 1]]);
  assert.equal(L.townGroups(towns, 5).length, 4);
  assert.deepEqual(L.townGroups([], 100), []);
});

test("dateSpan: without the year where it stands beside it", () => {
  assert.deepEqual([["2026-03-11", "2026-03-19"], ["2026-01-25", "2026-01-25"], ["2026-01-30", "2026-02-02"]].map(([a, b]) => L.dateSpan(a, b, false)), ["11-19 Mar", "25 Jan", "30 Jan - 2 Feb"]);
});

test("ownCount: the newest own count by the end of a year, or none", () => {
  const own = [[12, "2022-05-06"], [19, "2023-07-08", 7, 65], [40, "2024-09-10", 9, 4321]];
  assert.deepEqual(L.ownCount(own), { n: 40, day: "2024-09-10", v: 9, t: 4321 });
  assert.deepEqual(L.ownCount(own, "2023"), { n: 19, day: "2023-07-08", v: 7, t: 65 });
  assert.equal(L.ownCount(own, "2022").v, undefined);
  assert.equal(L.ownCount(own, "2021"), null);
  assert.equal(L.ownCount(undefined), null);
});

test("streamName: a row says the day and the part once, and never an empty name", () => {
  const cases = JSON.parse(fs.readFileSync(path.join(__dirname, "../fixtures/titles.json"), "utf8"));
  for (const [title, date, name, part] of cases) {
    const got = L.streamName({ title, date });
    assert.equal(got.name, name, title);
    assert.equal(got.part, name === title ? 0 : part, title);
  }
  assert.deepEqual(L.streamName({ date: "2026-03-05" }), { name: "", part: 0 });
});

// --- a list and its link (T-076) ---

const LIST = { name: "Soup & 'noodles', 100 %", items: [{ y: "dQw4w9WgXcQ", t: 8049, s: 20 }, { y: "-_abcDEF012", t: 0, s: 15 }] };

test("a list comes back from its link as it was", () => {
  const link = L.listToLink(LIST);
  assert.match(link, /^#list=[^ <>]+&m=dQw4w9WgXcQ\.8049\.20,-_abcDEF012\.0\.15$/);
  assert.deepEqual(L.listFromLink(link), LIST);
  assert.deepEqual(L.listFromLink(L.listToLink({ ...LIST, name: "" })), { ...LIST, name: "" });
});

test("a link takes nothing but moments", () => {
  for (const bad of ["", "#", "#suggestions", "#list=Soup", "#list=x&m=", "#m=javascript:alert(1)", "#m=short.1.2", "#m=dQw4w9WgXcQ.1.0",
    "#m=dQw4w9WgXcQ.-1.5", "#m=dQw4w9WgXcQ.1.5.9", "#m=dQw4w9WgXcQ/../.1.5", "#m=%E0%A4%A"]) assert.equal(L.listFromLink(bad), null, bad);
  const mixed = L.listFromLink("#list=%00a%E2%80%AEb%0A%20c&m=x,dQw4w9WgXcQ.1.5,dQw4w9WgXcQ.1.9,<b>");
  assert.deepEqual(mixed, { name: "a b c", items: [{ y: "dQw4w9WgXcQ", t: 1, s: 5 }] }, "each moment once, no hidden signs");
  const many = Array.from({ length: 300 }, (_, i) => `dQw4w9WgXcQ.${i}.5`).join(",");
  assert.equal(L.listFromLink(`#m=${many}`).items.length, 100);
  assert.equal(L.listFromLink(`#list=${"\u00e9".repeat(500)}&m=dQw4w9WgXcQ.1.5`).name.length, 80);
});

test("a span of time is said as people say it", () => {
  const said = [[1, "1 second"], [45, "45 seconds"], [60, "1 minute"], [110, "1 minute 50"], [120, "2 minutes"], [3600, "1 hour"], [7320, "2 hours 2 minutes"]];
  for (const [s, text] of said) assert.equal(L.spanText(s), text);
});

// --- the game (T-108, T-148) ---

test("guessToday: the ten of the day, one of UTC, and the days again after the last", () => {
  const drawn = { from: "2026-02-01", days: [[[7, "NO"], [8, "CH", [300, 1800]]], [[9, "JP"]], [[10, "KR"]]] }, at = (t) => L.guessToday(drawn, Date.parse(t));
  assert.deepEqual(at("2026-02-01T00:00:00Z"), { day: "2026-02-01", next: Date.parse("2026-02-02T00:00:00Z"), ten: [{ id: "7", code: "NO", at: [] }, { id: "8", code: "CH", at: [300, 1800] }] });
  assert.equal(at("2026-02-01T23:59:59Z").ten[0].id, "7");
  for (const t of ["2026-02-01T00:00:00Z", "2026-02-01T23:59:59Z"]) assert.equal(L.nextGame(Date.parse(t)), Date.parse("2026-02-02T00:00:00Z"));
  assert.equal(at("2026-02-02T08:59:59+09:00").ten[0].id, "7", "in Seoul it is the next day already");
  assert.equal(at("2026-02-03T12:00:00Z").ten[0].id, "10");
  assert.deepEqual([at("2026-02-04T12:00:00Z").ten[0].id, at("2026-02-04T12:00:00Z").day], ["7", "2026-02-04"]);
  assert.equal(at("2026-01-31T12:00:00Z").ten[0].id, "10", "a clock that is behind");
});

test("fromEqualEarth: the way back from the flat map", () => {
  for (const p of [[0, 0], [180, 0], [-179, 65], [151, -33.8], [8.5, 47.3], [-70, -55], [30, 89]]) L.fromEqualEarth(L.equalEarth(p)).forEach((x, i) => assert.ok(Math.abs(x - p[i]) < 1e-6, `${p}`));
  assert.equal(L.fromEqualEarth([2.7, 1.2]), null, "the corner of the map");
  assert.equal(L.fromEqualEarth([0, 1.4]), null, "above the pole");
});

test("landGap: how far a point is from a country", () => {
  const square = [[[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]], near = (got, km, more = 0.01) => assert.ok(Math.abs(got - km) <= km * more, `${got} instead of ${km}`);
  assert.deepEqual(L.landGap([5, 5], square), { km: 0, at: [5, 5] });
  near(L.landGap([5, -1], square).km, 111.2);
  near(L.landGap([11, 5], square).km, 110.8);
  assert.ok(Math.abs(L.landGap([11, 5], square).at[0] - 10) < 1e-9, "the nearest point of a long edge, not its corner");
  near(L.landGap([13, 14], square).km, L.hav([13, 14], [10, 10]));
  const holed = [...square, [[4, 4], [6, 4], [6, 6], [4, 6], [4, 4]]];
  near(L.landGap([5, 5], holed).km, 110.8);
  assert.equal(L.landGap([2, 5], holed).km, 0);
  const east = [[[170, -10], [180, -10], [180, 0], [170, 0], [170, -10]]];
  near(L.landGap([-179, -5], east).km, 110.8);                 // over the edge of the map
  const back = [[[75, 20], [135, 20], [135, 50], [75, 50], [75, 20]]];
  assert.ok(L.landGap([-100, 40], back).km > 8000, "a country behind the globe, half of it on each side");
  near(L.landGap([95, 5], square).km, L.hav([95, 5], [10, 5]), 0.02);
});

test("greatCircle and halfWay: the shortest way over the globe", () => {
  const way = L.greatCircle([10, 50], [140, 36], 60), parts = way.slice(1).map((p, i) => L.hav(way[i], p));
  assert.equal(way.length, 61);
  assert.ok(Math.abs(parts.reduce((a, b) => a + b) - L.hav([10, 50], [140, 36])) < 1, "as long as the shortest way is");
  assert.ok(Math.max(...parts) - Math.min(...parts) < 0.01, "in even steps");
  assert.ok(Math.max(...way.map((p) => p[1])) > 60, "over the north, not along a line of the flat map");
  const over = L.greatCircle([150, 40], [-120, 40]).map((p) => p[0]);
  assert.ok(over.every((x, i) => !i || Math.abs(x - over[i - 1]) < 10) && Math.abs(over.at(-1) - 240) < 1e-9, "over the edge of the map in one line");
  const [x, y] = L.halfWay([170, 0], [-170, 0]);
  assert.ok(Math.abs(Math.abs(x) - 180) < 1e-9 && Math.abs(y) < 1e-9, `${x}`);
  assert.deepEqual(L.halfWay([7, 8], [7, 8]), [7, 8], "a pin on the place");
});

test("sharedEdges: a border is where two countries have the same corners, a coast is none", () => {
  const west = [[0, 0], [5, 0], [5, 5], [5, 10], [0, 10], [0, 0]], east = [[5, 0], [9, 0], [9, 10], [5, 10], [5, 5], [5, 0]], island = [[20, 0], [21, 0], [21, 1], [20, 0]];
  assert.deepEqual(L.sharedEdges([west, east, island]), [[[5, 10], [5, 5], [5, 0]]]);
  assert.deepEqual(L.sharedEdges([west, island]), []);
});

test("insideOf: a point well inside, also of a country that is bent", () => {
  const near = (p, q, by) => assert.ok(Math.hypot(p[0] - q[0], p[1] - q[1]) < by, `${p}`);
  near(L.insideOf([[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]), [5, 5], 0.7);
  const [x, y] = L.insideOf([[0, 0], [12, 0], [12, 12], [10, 12], [10, 2], [0, 2], [0, 0]]);
  assert.ok((y > 0 && y < 2 && x < 12) || (x > 10 && x < 12 && y < 12), "in one of the arms and not in the middle of the box");
});

test("placePoints: all of them up to 25 km from the middle of the town, fewer with the distance", () => {
  assert.deepEqual([0, 25, 26, 134, 700, 3000, 20000].map(L.placePoints), [100, 100, 96, 83, 37, 1, 0]);
});

test("guessPoints: all of them in the country, fewer with the distance", () => {
  assert.deepEqual([0, 1, 100, 1000, 5000, 20000].map(L.guessPoints), [100, 99, 95, 61, 8, 0]);
});

test("guessSign: each border has the sign of the better side", () => {
  const signs = [100, 99, 90, 89, 70, 69, 50, 49, 25, 24, 0].map(L.guessSign);
  const [best, fire, stars, smile, rain, ice] = ["\u{1F3AF}", "\u{1F525}", "\u{2728}", "\u{1F642}", "\u{1F327}\u{FE0F}", "\u{1F9CA}"];
  assert.deepEqual(signs, [best, fire, fire, stars, stars, smile, smile, rain, rain, ice, ice]);
  assert.deepEqual(L.guessLines([100, 7, 70, 25, 50, 91]), [`100${best} 7${ice} 70${stars} 25${rain} 50${smile}`, `91${fire}`]);
  assert.deepEqual(L.guessLines([]), []);
});

test("byPlace: from the date line to the west, inside a country by town, what has no place last either way", () => {
  const countries = [["AA", "A", "", 1, [1, 2, 3], []], ["BB", "B", "", 1, [4, 3], []], ["CC", "C", "", 1, [5], [1]], ["DD", "D", "", 1, [7], []]];
  const places = { countries, towns: [["AA", "Near", 0, 170, [1]], ["AA", "Far", 0, 178, [2, 1]], ["BB", "Over", 0, -170, [4]]], lon: { CC: 20 }, parts: { 3: [[0, "BB"], [900, "AA"]] } };
  const videos = { 1: { date: "2020" }, 2: { date: "2021" }, 3: { date: "2022" }, 4: { date: "2023" }, 5: { date: "2024" }, 6: {}, 7: { date: "2025" } };
  const counts = [[1, 1], [2, 2], [3, 3], [4, 4], [5, 5], [6, 6], [7, 7]], told = (back) => L.byPlace(counts, places, videos, back).map((p) => [p.code, p.n, p.ids.map(([id]) => id)]);
  assert.deepEqual(told(false), [["AA", 3, [2, 1]], ["CC", 5, [5]], ["BB", 7, [4, 3]], ["DD", 7, [7]], ["", 6, [6]]]);        // 3 began in BB and has no town there
  assert.deepEqual(told(true).map(([code]) => code), ["BB", "CC", "AA", "DD", ""]);
  assert.deepEqual(L.eastward(places).at(1), { code: "AA", town: "Far", lon: 178 });
  assert.equal(L.eastward(places).at(6), null);
});

test("groupLines: a line ends where it ends on the command line, by one shared fixture (subs.group_cues)", () => {
  const { cases } = JSON.parse(fs.readFileSync(path.join(__dirname, "../fixtures/lines_parity.json"), "utf8"));
  assert.ok(cases.length > 5);
  for (const c of cases) assert.deepEqual(L.groupLines(c.words), c.lines, c.what);
});

test("roadDays: the days in their order, each with its kilometres, its streams and its towns along the road", () => {
  const line = (...points) => { let km = 0; return points.map((p, i) => { if (i) km += L.hav(points[i - 1], p); return [...p, km]; }); };
  const days = { 10: [line([2, 0], [3, 0])], 2: [line([1, 0], [1.4, 0]), line([1.6, 0], [2, 0])], 1: [line([0, 0], [1, 0])] };
  const streams = { 7: { day: 2, part: 2 }, 5: { day: 2, part: 1 }, 9: { day: 1 }, 3: { day: null } };
  const towns = [["XX", "End", 0, 1.9, [7]], ["XX", "Start", 0, 1.1, [5]], ["XX", "Elsewhere", 0, 9, [3]]];
  const roads = L.roadDays(streams, days, towns);
  assert.deepEqual(roads.map((r) => [r.day, r.ids, r.towns]), [[1, [9], []], [2, [5, 7], ["Start", "End"]], [10, [], []]]);     // 10 is not after 1
  assert.ok(Math.abs(roads[1].before - roads[0].km) < 1e-9 && Math.abs(roads[1].km - 0.8 * roads[0].km) < 1e-6, "the gap in a day is no road");
});

test("roadUntil: a share of the day's road, over a gap, and the whole of it", () => {
  const lines = [[[0, 0, 0], [1, 0, 100]], [[5, 0, 0], [6, 0, 100]]];
  assert.deepEqual(L.roadUntil(lines, 0), { lines: [[[0, 0, 0], [0, 0]]], at: [0, 0] });
  assert.deepEqual(L.roadUntil(lines, 0.25), { lines: [[[0, 0, 0], [0.5, 0]]], at: [0.5, 0] });
  assert.deepEqual(L.roadUntil(lines, 0.75), { lines: [lines[0], [[5, 0, 0], [5.5, 0]]], at: [5.5, 0] });
  assert.deepEqual(L.roadUntil(lines, 1), { lines, at: [6, 0] });
  assert.deepEqual(L.boxAround([[1, 5], [-2, 3], [0, 9]]), [-2, 3, 1, 9]);
});

test("the days of a place are read as people say them", () => {
  assert.deepEqual([[1], [1, 2], [1, 2, 3, 6], [2, 4, 5, 7, 8, 9], []].map(L.dayRanges), ["1", "1, 2", "1-3, 6", "2, 4, 5, 7-9", ""]);
});
