// Words page: word / phrase / |-alternation search over the exported index.
// Single word -> shard lookup -> cold file or v.json+year pages (precomputed
// occurrences). Phrase -> the same files of its rarest word -> sentenceAt; tokens/<id>.json
// only where the words around a moment do not reach, or for very common words alone.
// URL params (?q=&y=&c=&l=) are the permalink API - never rename them.
"use strict";

const AT_ONCE = 150000; // moments of a sentence's rarest word looked through before asking, 4 MB
const OPEN_AT_ONCE = 20; // streams opened before asking, 4 MB
const LEAD = 0.4;       // s a word takes: a sentence begins that much earlier for each word before
const COLD_MAX = 2000;  // above it a word has v.json + year pages, not one file
const T_DS = 10;        // exported timestamps are deciseconds
const ROWS = 200;       // result rows shown at once; "Show more" adds as many again
const TRIPS = 4;        // trips whose words stand on the empty page before "Show more"

(async function () {
  const [meta, videos, collections] = await Promise.all(
    ["meta", "videos", "collections"].map((n) => loadData(`${n}.json`)));
  const stop = new Set(meta.stopwords || []);
  mountPage(meta, "Words", collections);

  const byId = (id) => document.getElementById(id);
  const summary = byId("summary"), results = byId("results"), more = byId("more");
  const years = yearsDesc(videos);
  const fy = byId("f-year");
  for (const y of years) fy.appendChild(new Option(yearName(y), y));
  const fc = byId("f-col");
  const bySlug = {};
  for (const [cid, c] of Object.entries(collections)) {
    bySlug[c.slug] = Number(cid);
    fc.appendChild(new Option(c.title, c.slug));
  }
  const fl = byId("f-lang");
  const langName = langNamer();
  for (const l of [...new Set(Object.values(videos).map((v) => v.lang).filter(Boolean))]
    .sort()) {
    fl.appendChild(new Option(`${langName(l)} (${l})`, l));
  }

  const q = byId("q");
  const params = new URLSearchParams(location.search);
  q.value = params.get("q") || "";
  fy.value = params.get("y") || "";
  fc.value = params.get("c") || "";
  fl.value = params.get("l") || "";
  hideIdle(fc, 1);
  hideIdle(fl, 2);

  function submit() {
    const p = new URLSearchParams();
    if (q.value) p.set("q", q.value);
    if (fy.value) p.set("y", fy.value);
    if (fc.value) p.set("c", fc.value);
    if (fl.value) p.set("l", fl.value);
    history.replaceState(null, "", p.size ? `?${p}` : location.pathname);
    return run();
  }
  byId("search-form").addEventListener("submit", (e) => { e.preventDefault(); submit(); });
  for (const f of [fy, fc, fl]) f.addEventListener("change", submit);

  const { trips } = await loadTrips(collections, videos);
  const route = mountRoute(byId("route"), { trips, videos, said });
  let latest = 0;       // a newer search makes the running one stop drawing
  if (features.suggest_changes === true) loadChanges().then(() => mountSuggestions(byId("suggestions")));
  await run();

  // ---------------------------------------------------------------------------

  async function run() {
    const mine = ++latest;
    const live = () => mine === latest;
    results.textContent = more.textContent = summary.textContent = byId("translated").textContent = "";
    byId("per-year").hidden = byId("to-translated").hidden = true;
    route.hide();
    for (const f of [fy, fc, fl]) f.classList.toggle("on", f.value !== "");
    const alts = String(q.value).split("|").map(tokenize).filter((a) => a.length);
    document.body.classList.toggle("asking", !alts.length);
    byId("before").hidden = true;
    if (!alts.length) {
      await showBefore(live);
      return;
    }
    if (alts.every((a) => a.length === 1 && stop.has(a[0]))) {
      summary.textContent = say("every term is a too-common word — this page has no index for that; add one distinctive word");
      return;
    }
    summary.textContent = say("searching…");
    const single = alts.length === 1 && alts[0].length === 1;
    try {
      await Promise.all([single ? runWord(alts[0][0], live) : runPhrase(alts, live),
        runTranslated(alts, live)]);
    } catch (e) {
      if (live()) summary.textContent = say("search failed: {what}", { what: e.message });
    }
  }

  async function shardEntry(word, base = "words/") {
    // at most ONE of the candidate shard files exists (split xor unsplit)
    for (const name of shardNames(word)) {
      const shard = await loadData(`${base}${name}.json`, null);
      if (shard) return shard[word] || null;      // [count, slug] | [video ids] | absent
    }
    return null;
  }

  // function declarations below, not const arrows: run() above already uses them
  function videoOf(vid) {
    return videos[String(vid)] || {};
  }

  function facetPass(vid) {
    const v = videos[String(vid)];
    return v && videoMatches(v, fy.value || null, fc.value ? bySlug[fc.value] : null,
      fl.value || null);
  }

  // Newest day first, undated last; one day's streams in the home page's order.
  function byDay(a, b) {
    return (videoOf(b).date || "").localeCompare(videoOf(a).date || "") || a - b;
  }

  // ... and inside a stream the latest moment first.
  function newestFirst(rows) {
    return rows.sort((a, b) => byDay(a.vid, b.vid) || b.t - a.t);
  }

  function toRow([vid, t, ctx, nth]) {
    return { vid, t: t / T_DS, ctx, nth };
  }

  async function runWord(word, live) {
    const entry = await shardEntry(word);
    if (!live()) return;
    if (!entry) {
      summary.textContent = say(stop.has(word) ? "that word is too common for the index" : "not said (or not indexed yet)");
      return;
    }
    const [count, slug] = entry;
    if (count <= COLD_MAX) {
      const { occ } = await loadData(`words/${slug}.json`);
      if (!live()) return;
      const rows = newestFirst(occ.filter(([vid]) => facetPass(vid)).map(toRow));
      renderCounts(perVideo(rows));
      renderRows(rows, rows.length, live);
      await route.show(perVideo(rows), rows, null, fc.value);
      return;
    }
    // hot: counts come from v.json; the moments load a year at a time, newest first
    const v = (await loadData(`words/${slug}/v.json`))
      .filter(([vid]) => facetPass(vid));
    if (!live()) return;
    renderCounts(v);
    const inHits = new Set(v.map(([vid]) => yearOf(videoOf(vid))));
    const queue = years.filter((y) => inHits.has(y));
    renderRows([], v.reduce((sum, [, n]) => sum + n, 0), live, async () => {
      const year = queue.shift();
      return year ? newestFirst(await yearRows(slug, year, facetPass)) : null;
    });
    await route.show(v, null, async (trip) => {
      const here = v.filter(([vid]) => trip.videos[vid]).map(([vid]) => vid);
      const ofTrip = new Set(here);
      const rows = [];
      for (const year of new Set(here.map((vid) => yearOf(videoOf(vid))))) {
        rows.push(await yearRows(slug, year, (vid) => ofTrip.has(vid)));
      }
      return rows.flat();
    }, fc.value);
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

  // A sentence (D-117): the moments of its rarest word, a year at a time and newest first,
  // where the rest of it stands around. Only when a sentence has none but very common words
  // are the streams themselves opened, some at a time.
  async function runPhrase(alts, live) {
    const { wanted, mixed } = splitAlts(alts);
    const query = alts.map((a) => a.join(" ")).join("|");
    const plans = [];
    const common = wanted.some((words) => words.every((t) => stop.has(t)));
    for (const words of common ? [] : wanted) {
      const rare = [...new Set(words.filter((t) => !stop.has(t)))];
      const entries = await Promise.all(rare.map((t) => shardEntry(t)));
      if (entries.some((e) => !e)) continue;                  // one of its words was never said
      const least = entries.reduce((a, b) => (b[0] < a[0] ? b : a));
      plans.push(await momentsOf(words, rare[entries.indexOf(least)], least));
    }
    if (!live()) return;
    const steps = common ? portions(query) : years.filter((y) => !fy.value || y === fy.value)
      .map((year) => ({ year, cost: plans.reduce((sum, p) => sum + (p.perYear[year] || 0), 0),
        run: async () => {
          const each = await Promise.all(plans.map((p) => sentencesOf(p, year)));
          const seen = new Set(), both = new Set();
          for (const rows of mixed ? each : []) {
            const here = new Set(rows.map((r) => r.vid));
            for (const vid of here) (seen.has(vid) ? both : seen).add(vid);
          }
          return each.flat().filter((r) => !both.has(r.vid)).concat(await openStreams([...both], query));
        } }))
      .filter((s) => s.cost);

    const found = [];
    let done = 0, shown = 0, want = ROWS;
    function fill(idle) {
      for (const row of found.slice(shown, want)) results.appendChild(momentRow(row));
      shown = Math.min(found.length, want);
      showMore(more, found.length - shown, ROWS, () => { want += ROWS; fill(idle); });
      if (!idle || done === steps.length) return;
      const b = elem("button", "", common ? say("Look in {videos}", { videos: plural(steps[done].cost, "more video") })
        : say(done + 1 < steps.length ? "Look in {year} and older too" : "Look in {year} too", { year: yearName(steps[done].year) }));
      b.type = "button";
      b.addEventListener("click", () => {
        b.disabled = true;
        go().catch((e) => { if (live()) summary.textContent = say("search failed: {what}", { what: e.message }); });
      });
      more.append(" ", b);
    }
    function count() {
      const all = done === steps.length;
      const looked = steps.slice(0, done).reduce((sum, s) => sum + s.cost, 0);
      renderCounts(perVideo(found), (said) => (all ? said : common
        ? `${said} - ${say("looked in the newest {videos}: such common words are in no index", { videos: plural(looked, "video") })}`
        : say("{found} since {year}", { found: said, year: yearName(steps[Math.max(0, done - 1)].year) })), all ? [] : common ? null : steps.slice(done).map((s) => s.year));
    }
    async function go() {
      for (let spent = 0; done < steps.length && (!spent || (!common && spent + steps[done].cost <= AT_ONCE));) {
        const rows = newestFirst(await steps[done].run());
        if (!live()) return;
        spent += steps[done].cost;
        done += 1;
        for (const row of rows) found.push(row);
        count();
        fill(false);
      }
      count();
      fill(true);
      await route.show(perVideo(found), found, null, fc.value);
    }
    await go();
  }

  // The moments of one word of a sentence: how many in each year, and those of a year.
  async function momentsOf(words, word, [count, slug]) {
    const perYear = {};
    const add = (vid, n) => { if (facetPass(vid)) perYear[yearOf(videoOf(vid))] = (perYear[yearOf(videoOf(vid))] || 0) + n; };
    if (count <= COLD_MAX) {
      const { occ } = await loadData(`words/${slug}.json`);
      for (const [vid] of occ) add(vid, 1);
      const rows = occ.filter(([vid]) => facetPass(vid)).map(toRow);
      return { words, word, perYear, rows: (year) => rows.filter((r) => yearOf(videoOf(r.vid)) === year) };
    }
    for (const [vid, n] of await loadData(`words/${slug}/v.json`)) add(vid, n);
    return { words, word, perYear, rows: (year) => (perYear[year] ? yearRows(slug, year, facetPass) : []) };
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

  // The newest streams, some at a time, for a sentence no index can find.
  function portions(query) {
    const all = Object.keys(videos).map(Number).filter((vid) => videoOf(vid).lang && facetPass(vid)).sort(byDay);
    const out = [];
    for (let i = 0; i < all.length; i += OPEN_AT_ONCE) {
      const some = all.slice(i, i + OPEN_AT_ONCE);
      out.push({ cost: some.length, run: () => openStreams(some, query) });
    }
    return out;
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

  // --- in translations: what a program wrote, never counted as said -------------------
  async function runTranslated(alts, live) {
    let n = 0;
    for (const lang of meta.tr || []) {
      const ids = new Set();
      for (const alt of alts) {
        let all = null;
        for (const t of alt.filter((t) => !stop.has(t))) {
          const has = new Set(await shardEntry(t, `tr/${lang}/`) || []);
          all = all ? new Set([...all].filter((v) => has.has(v))) : has;
        }
        for (const v of all || []) ids.add(v);
      }
      const rows = [];
      for (const vid of [...ids].filter(facetPass).sort(byDay)) {
        const lines = await translatedLines(vid, lang);
        if (!live()) return;
        rows.push(...lines.filter((l) => slideMatchAny(tokenize(l[2]), q.value).length)
          .map(([a, , text, original]) => ({ vid, t: a / T_DS, text, original })).reverse());
      }
      if (rows.length) drawTranslated(lang, rows);
      n += rows.length;
    }
    // the block stands under all ordinary results, so the top line leads to it
    byId("to-translated").textContent = say("and {lines} in translations", { lines: plural(n, "line") });
    byId("to-translated").hidden = !n;
  }

  function drawTranslated(lang, rows) {
    const box = elem("section", "translated");
    box.setAttribute("aria-label", say("In translations"));
    const head = elem("div", "side-head");
    head.append(elem("h2", "", say("In translations")), elem("span", "side-meta",
      say("{lines} in {videos}, put into {language} by a program, not said",
        { lines: plural(rows.length, "line"), videos: plural(perVideo(rows).length, "video"), language: langName(lang) })));
    const list = elem("ol", "rows"), grow = elem("div");
    box.append(head, list, grow);
    let shown = 0;
    const draw = () => {
      for (const row of rows.slice(shown, shown + ROWS)) list.appendChild(translatedRow(row));
      shown = Math.min(rows.length, shown + ROWS);
      showMore(grow, rows.length - shown, ROWS, draw);
    };
    draw();
    byId("translated").appendChild(box);
  }

  function translatedRow(row) {
    const li = startRow(row);
    const v = videoOf(row.vid);
    const original = elem("span", "tr-line", row.original);
    if (v.lang) original.lang = v.lang;
    li.append(marked(elem("span", "said"), row.text), titleOf(v), original);
    return li;
  }

  function perVideo(rows) {
    const n = new Map();
    for (const r of rows) n.set(r.vid, (n.get(r.vid) || 0) + 1);
    return [...n];
  }

  // The summary line and the bars, from [[video id, count], ...] after the filters. `unseen`:
  // years not looked in yet; null = no year is known whole, so there are no bars.
  function renderCounts(counts, whole = (said) => said, unseen = []) {
    const total = counts.reduce((sum, [, n]) => sum + n, 0);
    summary.textContent = whole(say("{times} in {videos}", { times: plural(total, "time"), videos: plural(counts.length, "video") })) +
      (fl.value ? ` - ${say("{language} tracks only", { language: langName(fl.value) })}` : "");
    const per = {};
    for (const [vid, n] of counts) {
      const y = yearOf(videoOf(vid));
      per[y] = (per[y] || 0) + n;
    }
    const shown = years.filter((y) => y !== "undated").reverse();
    byId("per-year").hidden = !total || !unseen || fy.value !== "" || shown.length < 2;
    const max = Math.max(1, ...shown.map((y) => per[y] || 0));
    const bars = byId("bars");
    bars.textContent = "";
    for (const y of shown) {
      const col = document.createElement("div");
      col.appendChild(elem("span", "", unseen && unseen.includes(y) ? "?" : fmtN(per[y] || 0)));
      const bar = elem("span", "bar");
      bar.style.height = `${Math.round((per[y] || 0) / max * 48 + 2)}px`;
      col.appendChild(bar);
      col.appendChild(elem("span", "", y));
      bars.appendChild(col);
    }
  }

  // Draw the first ROWS rows and a "Show more" button. `next` loads the next batch of
  // rows (null = no more) for a word whose moments come a year at a time.
  function renderRows(rows, total, live, next = null) {
    results.textContent = more.textContent = "";
    let shown = 0;
    let loaded = rows;
    async function grow() {
      while (next && loaded.length < shown + ROWS) {
        const batch = await next();
        if (!live()) return;
        if (!batch) break;
        loaded = loaded.concat(batch);
      }
      for (const row of loaded.slice(shown, shown + ROWS)) results.appendChild(momentRow(row));
      shown = Math.min(loaded.length, shown + ROWS);
      showMore(more, total - shown, ROWS, () => grow().catch((e) => {
        if (live()) summary.textContent = say("search failed: {what}", { what: e.message });
      }));
    }
    return grow();
  }

  // The row says the day already; the part is said here, because its time counts from there.
  function titleOf(v) {
    const { name, part } = streamName(v), el = elem("span", "meta", name);
    if (part) el.append(elem("span", "nth", say("part {n}", { n: part })));
    if (v.heard) {
      const by = elem("span", "nth", say("heard by a program"));
      by.title = say("YouTube has no captions of this stream. A program wrote down what it heard, and it mishears.");
      el.append(by);
    }
    return el;
  }

  function startRow(row) {
    const v = videoOf(row.vid);
    const li = document.createElement("li");
    li.append(elem("span", "when", v.date || "undated"), videoLink(v, row.t, "at", fmtTs(row.t)),
      playButton(v, row.t, streamName(v).name || q.value));
    return li;
  }

  function momentRow(row) {
    const v = videoOf(row.vid);
    const li = startRow(row);
    li.append(said(row), titleOf(v), changeButton(say("Suggest a change"),
      { kind: "subtitle", v, t: row.t, was: row.ctx, about: tripDay(row.vid) }, () => li));
    // a row without its translation is still a row, so a failed file is not told
    if (v.tr) translatedAt(v, row.vid, row.t).then((line) => { if (line) li.append(line); }, () => {});
    return li;
  }

  function tripDay(vid) {
    const trip = trips.find((t) => t.videos[vid]);
    return trip ? onDay(trip.title, trip.videos[vid].day) : streamName(videoOf(vid)).name;
  }

  // The words around a moment, the searched ones marked.
  function said({ ctx }) {
    const line = marked(elem("span", "said", "… "), ctx);
    line.append(" …");
    return line;
  }

  function marked(line, text) {
    let at = 0;
    for (const [from, to] of markRanges(text, q.value)) {
      line.append(text.slice(at, from), elem("mark", "", text.slice(from, to)));
      at = to;
    }
    line.append(text.slice(at));
    return line;
  }

  // --- before a search: what one can ask, and what this archive is about ---------------

  async function showBefore(live) {
    const box = byId("before");
    if (!byId("offers").children.length) {
      const [top, recap] = await Promise.all([loadData("words/top.json", null), meta.recap ? loadData("recap.json") : {}]);
      if (byId("offers").children.length) return;
      if (!top || !top.words) {
        if (live()) summary.textContent = say("No words yet: no stream here has captions.");
        return;
      }
      const many = top.words < 1e6 ? fmtN(top.words) : language === "en" ? `${(top.words / 1e6).toFixed(1)} million`
        : new Intl.NumberFormat(LANGUAGES[language].locale, { notation: "compact" }).format(top.words);
      byId("how-many").textContent = say("{many} words, {n} different ones", { many, n: top.different });
      const ways = [];
      if (top.word) ways.push(way(say("a word"), top.word[0], say("{times} in {videos}", { times: plural(top.word[1], "time"), videos: plural(top.word[2], "video") })));
      if (top.sentence) ways.push(way(say("a sentence, word for word"), top.sentence, say("found wherever it was said")));
      if (top.either) ways.push(way(say("either of two"), top.either, say("a line between them")));
      byId("ways").append(...ways);
      byId("offers").append(...[saidMost(top.most), ofEachTrip(recap)].filter(Boolean));
    }
    box.hidden = !live();
  }

  function asks(a, text, slug = "") {
    a.href = `?${new URLSearchParams({ q: text, ...(slug && { c: slug }) })}`;
    a.addEventListener("click", (e) => {
      if (e.ctrlKey || e.metaKey || e.shiftKey) return;    // a new tab, as with any link
      e.preventDefault();
      q.value = text;
      if (slug) fc.value = slug;
      submit();
    });
    return a;
  }

  function way(kind, text, note) {
    const a = asks(elem("a", "way-to-ask panel"), text);
    a.append(elem("span", "side-meta", kind), elem("b", "", text), elem("span", "side-meta", note));
    return a;
  }

  function wordPill(word, n, slug) {
    const a = asks(elem("a", "pill", `${word} `), word, slug);
    a.append(elem("span", "", fmtN(n)));
    a.title = plural(n, "time");
    return a;
  }

  function offer(title, note = "") {
    const box = elem("section", "panel offer"), head = elem("div", "side-head");
    box.setAttribute("aria-label", title);
    head.append(elem("h2", "", title), elem("span", "side-meta", note));
    box.append(head);
    return box;
  }

  function saidMost(most) {
    if (!most.length) return null;
    const box = offer(say("Said most"), say("without the small words that everybody says"));
    const pills = elem("div", "pills");
    pills.append(...most.map(([word, n]) => wordPill(word, n)));
    box.append(pills);
    return box;
  }

  // Only the words that were written down for a trip: its most unusual ones are often names.
  function ofEachTrip(recap) {
    const last = (r) => (r.days.length ? r.days[r.days.length - 1][0] : "");
    const told = Object.entries(recap).filter(([, r]) => r.said)
      .sort(([a, x], [b, y]) => (collections[b].kind === "trip") - (collections[a].kind === "trip") || last(y).localeCompare(last(x)));
    if (!told.length) return null;
    const box = offer(say(collections[told[0][0]].kind === "trip" ? "The words of each trip" : "The words of each series"));
    const list = elem("div", "of-trips"), rest = elem("div", "more");
    let shown = 0;
    const grow = () => {
      for (const [cid, r] of told.slice(shown, shown + TRIPS)) {
        const c = collections[cid], one = elem("div"), pills = elem("div", "pills");
        pills.append(...r.said.map(([word, n]) => wordPill(word, n, c.slug)));
        one.append(elem("h3", "", c.title), pills);
        list.append(one);
      }
      shown += TRIPS;
      showMore(rest, told.length - shown, TRIPS, grow);
    };
    grow();
    box.append(list, rest);
    return box;
  }
})();
