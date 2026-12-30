// Words page: word / phrase / |-alternation search over the exported index.
// Finding is said.js; here is what the filters leave of it, how much is looked in at once, and
// the drawing.
// URL params (?q=&y=&c=&l=) are the permalink API - never rename them.
"use strict";

const AT_ONCE = 150000; // moments of a sentence's rarest word looked through before asking, 4 MB
const OPEN_AT_ONCE = 20; // streams opened before asking, 4 MB
const ROWS = 200;       // result rows shown at once; "Show more" adds as many again
const TRIPS = 4;        // trips whose words stand on the empty page before "Show more"
const IN_A_ROW = 50;    // lines that play one after another, the newest ones
const EACH = 8, BEFORE = 3;     // seconds that one of them plays, and how many of these before its word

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
  const travels = Object.values(collections).some((c) => c.kind === "trip");      // as the tab says it
  byId("col-name").textContent = say(travels ? "Trip" : "Series");
  fc.options[0].textContent = say(travels ? "all trips" : "all series");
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
  byId("find").addEventListener("submit", (e) => { e.preventDefault(); submit(); });
  for (const f of [fy, fc, fl]) f.addEventListener("change", submit);

  const { trips } = await loadTrips(collections, videos);
  const route = mountRoute(byId("route"), { trips, videos, said, asked: () => q.value });
  byId("f-show").addEventListener("click", () => {         // on a phone the filters wait behind a button
    byId("f-show").setAttribute("aria-expanded", String(byId("facets").classList.toggle("open")));
  });
  const ticked = new Map();               // "video second" -> what "Keep these" puts into the list
  let inARow = [];                        // the lines that play one after another
  playSign(byId("play-them").insertBefore(elem("span"), byId("play-them").firstChild));
  byId("play-them").addEventListener("click", playThem);
  byId("keep-them").addEventListener("click", keepThem);
  let latest = 0;       // a newer search makes the running one stop drawing
  let drawnFor = null, pressed = null;       // what the bars count, and the year whose bar was just pressed
  if (features.suggest_changes === true) loadLater("suggest.js").then(() => mountSuggestions(byId("suggestions")));
  await run();

  // ---------------------------------------------------------------------------

  async function run() {
    const mine = ++latest;
    const live = () => mine === latest;
    results.textContent = more.textContent = summary.textContent = byId("translated").textContent = "";
    byId("to-translated").hidden = byId("asked-in").hidden = true;
    ticked.clear();
    offerRow([], 0);
    if (drawnFor !== q.value) byId("per-year").hidden = true;      // another year or trip of the same word: they stay
    route.hide();
    for (const f of [fy, fc, fl]) f.classList.toggle("on", f.value !== "");
    const alts = askedWords(q.value);
    document.body.classList.toggle("asking", !alts.length);
    byId("before").hidden = byId("how-many").hidden = true;
    byId("every-word").hidden = Boolean(alts.length);
    if (!alts.length) {
      await showBefore(live);
      return;
    }
    if (alts.every((a) => a.length === 1 && stop.has(a[0]))) {
      summary.textContent = say("every term is a too-common word — this page has no index for that; add one distinctive word");
      return;
    }
    summary.textContent = say("searching…");
    otherScript();
    const single = alts.length === 1 && alts[0].length === 1;
    try {
      await Promise.all([single ? runWord(alts[0][0], live) : runPhrase(alts, live),
        runTranslated(alts, live)]);
    } catch (e) {
      if (live()) summary.textContent = say("search failed: {what}", { what: e.message });
    }
  }

  // Who types Hangul into an archive that is mostly in English finds little, and nothing says why.
  function otherScript() {
    const n = new Map(), all = Object.values(videos), latin = (lang) => new Intl.Locale(lang).maximize().script === "Latn";
    for (const v of all) if (v.lang) n.set(v.lang, (n.get(v.lang) || 0) + 1);
    const [most, count] = [...n].sort((a, b) => b[1] - a[1])[0] || [];
    const told = most && /\p{L}/u.test(q.value) && latin(most) !== /[a-z]/.test(fold(q.value));
    byId("asked-in").textContent = told ? say("Most streams here are spoken in {language} ({n} of {all}): try the word in that language, too.", { language: langName(most), n: count, all: all.length }) : "";
    byId("asked-in").hidden = !told;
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

  // One line for moments that stand in each other's line: "bear" and "fox" of bear|fox a second apart, or a
  // word said twice. The numbers above count each of them.
  function linesOf(rows) {
    let last = null;
    return rows.filter((r) => {
      if (last && last.vid === r.vid && last.t - r.t <= meta.ctx_pad) return false;
      last = r;
      return true;
    });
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
      renderRows(linesOf(rows), linesOf(rows).length, live);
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

    const found = [], lines = [];
    let done = 0, shown = 0, want = ROWS;
    function fill(idle) {
      for (const row of lines.slice(shown, want)) results.appendChild(momentRow(row));
      shown = Math.min(lines.length, want);
      showMore(more, lines.length - shown, ROWS, () => { want += ROWS; fill(idle); });
      offerRow(lines, done === steps.length ? lines.length : Infinity);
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
        for (const row of linesOf(rows)) lines.push(row);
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
    }, "", y]), word("{n} times"), { every: true, short: (n) => (n === null ? "?" : fmtN(n)) });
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
        loaded = loaded.concat(linesOf(batch));
        total -= batch.length - linesOf(batch).length;
      }
      for (const row of loaded.slice(shown, shown + ROWS)) results.appendChild(momentRow(row));
      shown = Math.min(loaded.length, shown + ROWS);
      offerRow(loaded, total);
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
    li.dataset.at = keyOf(row);
    if (features.my_list !== false && v.yt && !v.rm) li.firstChild.prepend(tick(row));
    li.append(said(row), titleOf(v), v.yt ? changeButton(say("Suggest a change"),       // the words of Twitch are there for some days
      { kind: "subtitle", v, t: row.t, was: row.ctx, about: tripDay(row.vid) }, () => li) : "");
    // a row without its translation is still a row, so a failed file is not told
    if (v.tr) translatedAt(v, row.vid, row.t).then((line) => { if (line) li.append(line); }, () => {});
    return li;
  }

  // --- many lines at once (D-209): they play one after another, and those with a tick go into the list -----

  function keyOf(row) { return `${row.vid} ${row.t}`; }

  function itemOf(row) { return { y: videoOf(row.vid).yt, t: Math.max(0, Math.floor(row.t) - BEFORE), s: EACH, n: quoted(row) }; }
  const quoted = (row) => `\u2026 ${row.ctx} \u2026`;

  // `all`: how many lines there are, with those that are not loaded yet.
  function offerRow(rows, all) {
    inARow = rows.filter((r) => videoOf(r.vid).yt && !videoOf(r.vid).rm).slice(0, IN_A_ROW);
    const plays = features.play_here !== false && inARow.length > 1, keeps = features.my_list !== false && inARow.length > 0;
    const seconds = plural(EACH, "second"), minutes = plural(Math.round(inARow.length * EACH / 60), "minute");
    byId("play-row").hidden = !plays && !keeps;
    byId("play-them").hidden = byId("play-note").hidden = !plays;
    byId("picked").hidden = byId("keep-them").hidden = !keeps;
    byId("play-note").textContent = inARow.length * EACH < 60 ? say("{seconds} each", { seconds })
      : all > inARow.length ? say("the newest {n}, {seconds} each, about {minutes}", { n: inARow.length, seconds, minutes }) : say("{seconds} each, about {minutes}", { seconds, minutes });
    showTicked();
  }

  function tick(row) {
    const box = elem("input", "tick"), key = keyOf(row);
    box.type = "checkbox";
    box.checked = ticked.has(key);
    box.setAttribute("aria-label", say("Tick to keep it: {title}, {time}", { title: streamName(videoOf(row.vid)).name, time: fmtTs(row.t) }));
    box.addEventListener("change", () => {
      if (box.checked) ticked.set(key, itemOf(row));
      else ticked.delete(key);
      showTicked();
    });
    return box;
  }

  function showTicked() {
    byId("picked").textContent = ticked.size ? say("{n} ticked", { n: fmtN(ticked.size) }) : say("tick a line to keep it");
    byId("keep-them").disabled = !ticked.size;
  }

  function keepThem() {
    const list = keptList(), asked = ticked.size, n = addMoments(list, [...ticked.values()]), way = pageLink("moments.html", say("My list"));
    keep("list", list);
    byId("nav-moments").hidden = false;
    ticked.clear();
    for (const box of results.querySelectorAll(".tick")) box.checked = false;
    showTicked();
    byId("picked").replaceChildren(n < asked ? say("The list is full, {n} moments", { n: LIST_MOST }) : say("{n} kept.", { n: fmtN(n) }), " ", way);
    way.focus();                          // the button has nothing to do now
  }

  async function playThem() {
    try {
      await Promise.all(["player.js", "mylist.js"].map(loadLater));
    } catch (e) {
      byId("play-note").textContent = e.message;
      return;
    }
    playInARow(inARow.map((r) => ({ ...itemOf(r), key: keyOf(r), title: quoted(r) })), byId("play-them"), (item) => {
      for (const li of results.children) {
        if (item && li.dataset.at === item.key) li.setAttribute("aria-current", "true");
        else li.removeAttribute("aria-current");
      }
    });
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
      byId("ways").append(...(top.try || []).map(way));
      byId("offers").append(...[saidMost(top.most), ofEachTrip(recap)].filter(Boolean));
    }
    box.hidden = byId("how-many").hidden = !live();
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

  // One example: what kind it is, the search itself, and a line where it was said, whose picture plays it.
  function way({ q: text, n, in: streams, v: vid, t, text: line }) {
    const box = elem("section", "way-to-ask panel"), a = asks(elem("a", "ask-it"), text), v = videos[vid], alts = askedWords(text);
    a.append(magnifier(), elem("b", "", text));
    box.append(elem("span", "side-meta", say(alts.length > 1 ? "one or the other: a line between them" : alts[0].length > 1 ? "words in a row, exactly like this" : "one word")), a);
    if (v && line) {
      const plays = elem("div", "way-plays"), told = elem("div");
      told.append(saidLine({ ctx: line }, text), elem("span", "side-meta", [v.date && longDay(v.date), fmtTs(t)].filter(Boolean).join(", ")));
      plays.append(playPicture(vid, v, t, streamName(v).name || text), told);
      box.append(plays);
    }
    if (n) box.append(elem("span", "side-meta", say("{times} in {videos}", { times: plural(n, "time"), videos: plural(streams, "video") })));
    return box;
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
