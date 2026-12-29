// Where something was said: the exported index, asked for all streams or for some of them. The Words
// page and the big map both ask here. A single word has its moments in one file or, above COLD_MAX,
// in pages per year; a sentence takes those of its rarest word and looks at the words around each;
// tokens/<id>.json only where those do not reach.
"use strict";

const LEAD = 0.4;       // s a word takes: a sentence begins that much earlier for each word before
const COLD_MAX = 2000;  // above it a word has v.json + year pages, not one file
const T_DS = 10;        // exported timestamps are deciseconds

// What somebody typed: [["old", "bear"], ["fox"]] for "old bear|fox".
const askedWords = (text) => String(text).split("|").map(tokenize).filter((a) => a.length);

// Everywhere below: a row is {vid, t, ctx, nth?}, t in seconds; `keep(vid)` says which streams count.
function mountSaid({ meta, videos }) {
  const stop = new Set(meta.stopwords || []);
  const yearAt = (vid) => yearOf(videos[String(vid)] || {});
  const toRow = ([vid, t, ctx, nth]) => ({ vid, t: t / T_DS, ctx, nth });

  // One word: {hot, counts: [[video id, n], ...], rows(year, keep)}, null when the index has it not.
  // Of a hot word the moments are megabytes, so they come a year at a time; year null: all.
  async function wordOf(word, entry) {
    const [count, slug] = entry || await shardEntry(word) || [];
    if (!slug) return null;
    if (count > COLD_MAX) {
      const counts = await loadData(`words/${slug}/v.json`), whole = new Set(counts.map(([vid]) => yearAt(vid)));
      return { hot: true, counts, rows: async (year, keep) => (year !== null ? yearRows(slug, year, keep)
        : (await Promise.all([...whole].map((y) => yearRows(slug, y, keep)))).flat()) };
    }
    const { occ } = await loadData(`words/${slug}.json`);
    return { hot: false, counts: perVideo(occ.map(([vid]) => ({ vid }))),
      rows: async (year, keep) => occ.filter(([vid]) => (year === null || yearAt(vid) === year) && keep(vid)).map(toRow) };
  }

  // The moments of a hot word in one year, from its numbered pages.
  async function yearRows(slug, year, keep) {
    let occ = [];
    for (let i = 0; ; i++) {
      const page = await loadData(`words/${slug}/${year}-${i}.json`, null);
      if (page) occ = occ.concat(page.filter(([vid]) => keep(vid)));
      if (!page || page.length < meta.page_occ) break;      // only the last one is not full
    }
    return occ.map(toRow);
  }

  function perVideo(rows) {
    const n = new Map();
    for (const r of rows) n.set(r.vid, (n.get(r.vid) || 0) + 1);
    return [...n];
  }

  // A sentence (D-117) by its rarest word: how many moments of it each year has, and `find(year)`, which
  // reads them. `common`: one of the sentences has none but very common words, which are in no index.
  async function sentences(query, keep) {
    const { wanted, mixed } = splitAlts(askedWords(query)), plans = [], perYear = {};
    if (wanted.some((words) => words.every((t) => stop.has(t)))) return { common: true, perYear, find: null };
    for (const words of wanted) {
      const rare = [...new Set(words.filter((t) => !stop.has(t)))];
      const entries = await Promise.all(rare.map((t) => shardEntry(t)));
      if (entries.some((e) => !e)) continue;                  // one of its words was never said
      const least = entries.reduce((a, b) => (b[0] < a[0] ? b : a));
      const word = rare[entries.indexOf(least)], own = await wordOf(word, least), here = {};
      for (const [vid, n] of own.counts) if (keep(vid)) here[yearAt(vid)] = (here[yearAt(vid)] || 0) + n;
      for (const [y, n] of Object.entries(here)) perYear[y] = (perYear[y] || 0) + n;
      plans.push({ words, word, rows: (year) => (here[year] ? own.rows(year, keep) : []) });
    }
    async function find(year) {
      const each = await Promise.all(plans.map((p) => sentencesOf(p, year)));
      const seen = new Set(), both = new Set();
      for (const rows of mixed ? each : []) {
        const here = new Set(rows.map((r) => r.vid));
        for (const vid of here) (seen.has(vid) ? both : seen).add(vid);
      }
      return each.flat().filter((r) => !both.has(r.vid)).concat(await openStreams([...both], query));
    }
    return { common: false, perYear, find };
  }

  async function sentencesOf({ words, word, rows }, year) {
    const byStream = new Map();
    for (const row of await rows(year)) {
      if (!byStream.has(row.vid)) byStream.set(row.vid, []);
      byStream.get(row.vid).push(row);
    }
    const out = [], open = [];
    const lead = LEAD * words.indexOf(word);
    for (const [vid, own] of byStream) {
      const at = sentenceAt(own.map((r) => [r.t, r.ctx, r.nth]), words, word);
      if (at) for (const i of at) out.push({ ...own[i], t: Math.max(0, own[i].t - lead) });
      else open.push(vid);
    }
    return out.concat(await openStreams(open, words.join(" ")));
  }

  // Where a query stands in whole streams, read a few at the same time.
  async function openStreams(vids, query) {
    const out = [], todo = [...vids];
    await Promise.all(Array.from({ length: 6 }, async () => {
      for (let vid = todo.shift(); vid !== undefined; vid = todo.shift()) {
        const blob = await loadData(`tokens/${vid}.json`, null);
        if (!blob) continue;                                  // fetched, but not indexed yet
        const entries = blob.map(([t, raw]) => [t / T_DS, raw]);
        const starts = entries.map((e) => e[0]);
        const toks = [], tokAt = [];
        entries.forEach(([, raw], i) => {
          for (const tk of tokenize(raw)) { toks.push(tk); tokAt.push(i); }
        });
        for (const m of slideMatchAny(toks, query)) {
          const t = entries[tokAt[m.i]][0];
          out.push({ vid, t, ctx: ctxWindow(entries, starts, t, meta.ctx_pad, entries[tokAt[m.i + m.n - 1]][0]) });
        }
      }
    }));
    return out;
  }

  // Every moment of a query in the streams that `keep` lets through; null when no index can say it.
  async function everyRow(query, keep) {
    const alts = askedWords(query);
    if (!alts.length) return [];
    if (alts.length === 1 && alts[0].length === 1) {
      const word = await wordOf(alts[0][0]);
      if (!word) return stop.has(alts[0][0]) ? null : [];
      const some = new Set(word.counts.filter(([vid]) => keep(vid)).map(([vid]) => yearAt(vid)));
      return (await Promise.all([...some].map((y) => word.rows(y, keep)))).flat();
    }
    const plan = await sentences(query, keep), rows = [];
    if (plan.common) return null;
    for (const year of Object.keys(plan.perYear)) rows.push(...await plan.find(year));
    return rows;
  }

  return { stop, wordOf, sentences, openStreams, perVideo, everyRow };
}

// The words around a moment, the searched ones marked.
function saidLine({ ctx }, query) {
  const line = markedText(elem("span", "said", "\u2026 "), ctx, query);
  line.append(" \u2026");
  return line;
}

function markedText(line, text, query) {
  let at = 0;
  for (const [from, to] of markRanges(text, query)) {
    line.append(text.slice(at, from), elem("mark", "", text.slice(from, to)));
    at = to;
  }
  line.append(text.slice(at));
  return line;
}
