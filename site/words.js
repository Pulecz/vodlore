// Words page: word / phrase / |-alternation search over the exported index.
// Finding is said.js; here is what the filters leave of it, how much is looked in at once, and
// the drawing.
// URL params (?q=&y=&c=&l=) are the permalink API - never rename them.
"use strict";

const AT_ONCE = 150000; // moments of a sentence's rarest word looked through before asking, 4 MB
const OPEN_AT_ONCE = 20; // streams opened before asking, 4 MB
const ROWS = 200;       // result rows shown at once; "Show more" adds as many again
const TRIPS = 4;        // trips whose words stand on the empty page before "Show more"

(async function () {
  const [meta, videos, collections] = await Promise.all(
    ["meta", "videos", "collections"].map((n) => loadData(`${n}.json`)));
  mountPage(meta, "Words", collections);
  const index = mountSaid({ meta, videos }), { stop, perVideo, openStreams } = index;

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
  const route = mountRoute(byId("route"), { trips, videos, said, asked: () => q.value });
  let latest = 0;       // a newer search makes the running one stop drawing
  let drawnFor = null, pressed = null;       // what the bars count, and the year whose bar was just pressed
  if (features.suggest_changes === true) loadLater("suggest.js").then(() => mountSuggestions(byId("suggestions")));
  await run();

  // ---------------------------------------------------------------------------

  async function run() {
    const mine = ++latest;
    const live = () => mine === latest;
    results.textContent = more.textContent = summary.textContent = byId("translated").textContent = "";
    byId("to-translated").hidden = true;
    if (drawnFor !== q.value) byId("per-year").hidden = true;      // another year or trip of the same word: they stay
    route.hide();
    for (const f of [fy, fc, fl]) f.classList.toggle("on", f.value !== "");
    const alts = askedWords(q.value);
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

  // function declarations below, not const arrows: run() above already uses them
  function videoOf(vid) {
    return videos[String(vid)] || {};
  }

  function facetPass(vid) {
    return anyYear(vid) && (!fy.value || yearOf(videoOf(vid)) === fy.value);
  }

  // The filters without the year: the bars count every year, whichever is chosen.
  function anyYear(vid) {
    const v = videos[String(vid)];
    return v && videoMatches(v, null, fc.value ? bySlug[fc.value] : null, fl.value || null);
  }

  // Newest day first, undated last; one day's streams in the home page's order.
  function byDay(a, b) {
    return (videoOf(b).date || "").localeCompare(videoOf(a).date || "") || a - b;
  }

  // ... and inside a stream the latest moment first.
  function newestFirst(rows) {
    return rows.sort((a, b) => byDay(a.vid, b.vid) || b.t - a.t);
  }

  async function runWord(word, live) {
    const found = await index.wordOf(word);
    if (!live()) return;
    if (!found) {
      byId("per-year").hidden = true;
      summary.textContent = say(stop.has(word) ? "that word is too common for the index" : "not said (or not indexed yet)");
      return;
    }
    const all = found.counts.filter(([vid]) => anyYear(vid)), v = all.filter(([vid]) => facetPass(vid));
    if (!found.hot) {
      const rows = newestFirst(await found.rows(null, facetPass));
      if (!live()) return;
      renderCounts(v, { all });
      renderRows(rows, rows.length, live);
      await route.show(v, rows, null, fc.value);
      return;
    }
    // hot: the moments load a year at a time, newest first
    renderCounts(v, { all });
    const inHits = new Set(v.map(([vid]) => yearOf(videoOf(vid))));
    const queue = years.filter((y) => inHits.has(y));
    renderRows([], v.reduce((sum, [, n]) => sum + n, 0), live, async () => {
      const year = queue.shift();
      return year ? newestFirst(await found.rows(year, facetPass)) : null;
    });
    await route.show(v, null, async (trip) => {
      const ofTrip = new Set(v.filter(([vid]) => trip.videos[vid]).map(([vid]) => vid));
      const some = [...new Set([...ofTrip].map((vid) => yearOf(videoOf(vid))))];
      return (await Promise.all(some.map((year) => found.rows(year, (vid) => ofTrip.has(vid))))).flat();
    }, fc.value);
  }

  // A sentence (D-117): the moments of its rarest word, a year at a time and newest first,
  // where the rest of it stands around. Only when a sentence has none but very common words
  // are the streams themselves opened, some at a time.
  async function runPhrase(alts, live) {
    const query = alts.map((a) => a.join(" ")).join("|");
    const { common, perYear, find } = await index.sentences(query, facetPass);
    if (!live()) return;
    const steps = (common ? portions(query) : years.filter((y) => !fy.value || y === fy.value)
      .map((year) => ({ year, cost: perYear[year] || 0, run: () => find(year) })))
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
      renderCounts(perVideo(found), { whole: (said) => (all ? said : common
        ? `${said} - ${say("looked in the newest {videos}: such common words are in no index", { videos: plural(looked, "video") })}`
        : say("{found} since {year}", { found: said, year: yearName(steps[Math.max(0, done - 1)].year) })),
      unseen: [...(all ? [] : common ? years : steps.slice(done).map((s) => s.year)), ...(fy.value ? years.filter((y) => y !== fy.value) : [])] });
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
    li.append(markedText(elem("span", "said"), row.text, q.value), titleOf(v), original);
    return li;
  }

  // The summary line, from [[video id, count], ...] after the filters, and the bars: `all` counts the
  // years that are not chosen, too. `unseen`: years not looked in yet; every year = no bars.
  function renderCounts(counts, { whole = (said) => said, unseen = [], all = counts } = {}) {
    const total = counts.reduce((sum, [, n]) => sum + n, 0);
    summary.textContent = whole(say("{times} in {videos}", { times: plural(total, "time"), videos: plural(counts.length, "video") })) +
      (fl.value ? ` - ${say("{language} tracks only", { language: langName(fl.value) })}` : "");
    const per = {};
    for (const [vid, n] of all) {
      const y = yearOf(videoOf(vid));
      per[y] = (per[y] || 0) + n;
    }
    const shown = years.filter((y) => y !== "undated").reverse(), known = shown.filter((y) => !unseen.includes(y));
    byId("per-year").hidden = !known.some((y) => per[y]) || shown.length < 2;
    drawnFor = q.value;
    if (byId("per-year").hidden) return;
    bars(byId("bars"), shown.map((y) => [yearName(y), known.includes(y) ? per[y] || 0 : null, () => {
      fy.value = fy.value === y ? "" : y;
      pressed = y;
      submit();
    }]), word("{n} times"), { every: true, short: (n) => (n === null ? "?" : fmtN(n)) });
    [...byId("bars").querySelectorAll("button")].forEach((b, i) => {
      b.setAttribute("aria-pressed", String(shown[i] === fy.value));
      if (shown[i] === pressed) b.focus();
    });
    pressed = null;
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
    const { name, part } = streamName(v), el = elem("span", "meta"), title = elem("span", "stream-name", name);
    title.title = name;                    // a narrow row cuts it
    el.append(title);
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

  function said(row) {
    return saidLine(row, q.value);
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
      byId("how-many").textContent = say("{many} words, {n} different ones", { many: inWords(top.words), n: top.different });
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
