// Words page: word / phrase / |-alternation search over the exported index.
// Finding is said.js; here is what the filters leave of it, how much is looked in at once, and
// the drawing.
// URL params (?q=&y=&c=&l=&o=) are the permalink API - never rename them.
"use strict";

const AT_ONCE = 150000; // moments of a sentence's rarest word looked through before asking, 4 MB
const OPEN_AT_ONCE = 20; // streams opened before asking, 4 MB
const ROWS = 200;       // result rows shown at once; "Show more" adds as many again
const TRIPS = 4;        // trips whose words stand on the empty page before "Show more"
const IN_A_ROW = 50;    // lines that play one after another, the newest ones
const ORDERS = [["", word("Newest first"), "old", word("Oldest first")], ["east", word("East to west"), "west", word("West to east")],
  ["most", word("Most said first"), "least", word("Least said first")]];
const EACH = 8, BEFORE = 3;     // seconds that one of them plays, and how many of these before its word
const MOST_WAYS = 50;         // ways to write one phrase

(async function () {
  const [meta, videos, collections] = await Promise.all(
    ["meta", "videos", "collections"].map((n) => loadData(`${n}.json`)));
  mountPage(meta, "Words", collections);
  const index = mountSaid({ meta, videos }), { stop, perVideo, openStreams } = index;

  const byId = (id) => document.getElementById(id);
  const summary = byId("summary"), results = byId("results"), more = byId("more");
  const years = yearsDesc(videos);
  const langName = langNamer();
  const [people, placesNoted, spellings] = await Promise.all([meta.people ? loadData("people.json", []) : [], meta.countries ? loadData("places.json") : null,
    meta.spellings ? loadData("spellings.json", []) : []]);
  const q = byId("q");
  const params = new URLSearchParams(location.search);
  q.value = params.get("q") || "";
  const find = mountFind({ form: byId("find"), field: q, row: byId("fits"), door: byId("f-show"), params, videos, collections, places: placesNoted, people, onPick: () => submit() });
  let order = orderButtons(byId("order"), ORDERS.filter(([o]) => o !== "east" || meta.countries), params.get("o") || "", (o) => { order = o; submit(); });

  function submit() {
    const p = new URLSearchParams();
    if (q.value) p.set("q", q.value);
    find.write(p);
    if (order) p.set("o", order);
    history.replaceState(null, "", p.size ? `?${p}` : location.pathname);
    return run();
  }
  byId("find").addEventListener("submit", (e) => { e.preventDefault(); submit(); });

  const { trips } = await loadTrips(collections, videos);
  const route = mountRoute(byId("route"), { trips, videos, said, asked: () => sought });
  const ticked = new Map();               // "video second" -> what "Keep these" puts into the list
  let inARow = [];                        // the lines that play one after another
  playSign(byId("play-them").insertBefore(elem("span"), byId("play-them").firstChild));
  byId("play-them").addEventListener("click", playThem);
  byId("keep-them").addEventListener("click", keepThem);
  let latest = 0;       // a newer search makes the running one stop drawing
  let sought = "";                           // what is looked for: the text in the field, or what it means
  let drawnFor = null, pressed = null;       // what the bars count, and the year whose bar was just pressed
  if (features.suggest_changes === true) loadLater("suggest.js").then(() => mountSuggestions(byId("suggestions")));
  await run();

  // ---------------------------------------------------------------------------

  async function run() {
    const mine = ++latest;
    const live = () => mine === latest;
    results.textContent = more.textContent = summary.textContent = byId("translated").textContent = "";
    byId("to-translated").hidden = byId("asked-in").hidden = byId("spelled").hidden = byId("in-titles").hidden = byId("order").hidden = true;
    ticked.clear();
    offerRow([], 0);
    if (drawnFor !== q.value) byId("per-year").hidden = true;      // another year or trip of the same word: they stay
    route.hide();
    const { alts, never, found } = asMeant(askedWords(q.value));
    sought = never.length ? alts.map((a) => a.join(" ")).join("|") : q.value;
    document.body.classList.toggle("asking", !alts.length);
    byId("before").hidden = byId("how-many").hidden = true;
    byId("every-word").hidden = Boolean(alts.length);
    if (!alts.length) {
      if (find.any()) {
        summary.replaceChildren(say("Now a word: it is looked for in {streams}.", { streams: plural(Object.keys(videos).filter(facetPass).length, "stream") }), " ",
          pageLink(`index.html?${find.write(new URLSearchParams())}`, say("Show the streams")));
      }
      await showBefore(live);
      return;
    }
    if (alts.every((a) => a.length === 1 && stop.has(a[0]))) {
      summary.textContent = say("every term is a too-common word — this page has no index for that; add one distinctive word");
      return;
    }
    summary.textContent = say("searching…");
    otherScript();
    const titles = inTitles(live).catch((e) => {          // what was said is found without it, and its line says what is missing
      if (!live()) return;
      byId("in-titles").textContent = say("In titles and chapters: {streams}", { streams: e.message });
      byId("in-titles").hidden = false;
    });
    if (never.length) {
      byId("spelled").textContent = say("No caption writes {names}. These are the places with {others}.", { names: never.join(", "), others: found.join(", ") });
      byId("spelled").hidden = false;
    } else otherSpellings(alts);
    const single = alts.length === 1 && alts[0].length === 1;
    try {
      await Promise.all([single ? runWord(alts[0][0], live) : runPhrase(alts, live),
        runTranslated(alts, live), titles]);
    } catch (e) {
      if (live()) summary.textContent = say("search failed: {what}", { what: e.message });
    }
  }

  // A third of an archive can have no captions, and a place that was never said aloud can stand in a title. Said with
  // the number that the first page finds, and only for one word or phrase, because that page knows no "|".
  async function inTitles(live) {
    const pat = fold(q.value).trim(), box = byId("in-titles");
    if (pat.length < 2 || pat.includes("|")) return;
    const chapters = new Map(meta.chapters ? (await loadData("titles.json", [])).map(([id, list]) => [String(id), list]) : []);
    const n = Object.entries(videos).filter(([id, v]) => facetPass(id) && (titleHit(v, pat) || (chapters.get(id) || []).some(([, name]) => fold(name).includes(pat)))).length;
    if (!n || !live()) return;
    box.replaceChildren(pageLink(`index.html?${find.write(new URLSearchParams({ q: q.value.trim() }))}`, say("In titles and chapters: {streams}", { streams: plural(n, "stream") })));
    box.hidden = false;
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

  // A spelling that no caption has would find nothing, so the others are looked for at once (D-275). `never`: such words, `found`:
  // what stands in their place. A phrase with many of them keeps the rest as it is, or a few words would make thousands of ways.
  function asMeant(asked) {
    const never = new Set(), found = new Set(), ways = new Map();
    for (const words of asked) {
      let all = [words];
      words.forEach((w, i) => {
        const name = spellings.find((s) => s.not.includes(w));
        if (!name || all.length * name.said.length > MOST_WAYS) return;
        never.add(w);
        for (const x of name.said) found.add(x);
        all = all.flatMap((way) => name.said.map((x) => way.map((y, j) => (j === i ? x : y))));
      });
      for (const way of all) ways.set(way.join(" "), way);
    }
    return { alts: [...ways.values()], never: [...never], found: [...found] };
  }

  // The captions spell a name in many ways, and a search finds the one that was typed (D-275).
  function otherSpellings(alts) {
    const asked = new Set(alts.map((a) => a.join(" "))), all = new Set(asked), more = new Set(), box = byId("spelled");
    for (const words of alts) {
      words.forEach((w, i) => {
        for (const other of (spellings.find((s) => s.said.includes(w) || s.not.includes(w)) || { said: [] }).said.filter((x) => x !== w)) {
          const way = words.map((x, j) => (j === i ? other : x)).join(" ");
          if (all.has(way)) continue;
          all.add(way);
          more.add(other);
        }
      });
    }
    box.hidden = !more.size;
    if (!more.size) return;
    const b = elem("button", "pill", say("Search for all"));
    b.type = "button";
    b.addEventListener("click", () => {
      q.value = [...all].join("|");
      submit();
    });
    box.replaceChildren(say("The captions also write {names}.", { names: [...more].join(", ") }), b);
  }

  // function declarations below, not const arrows: run() above already uses them
  function videoOf(vid) {
    return videos[String(vid)] || {};
  }

  function facetPass(vid) {
    return String(vid) in videos && find.passes(vid);
  }

  // The filters without the year: the bars count every year, whichever is chosen.
  function anyYear(vid) {
    return String(vid) in videos && find.passes(vid, "y");
  }

  // Newest day first, undated last; one day's streams in the home page's order.
  function byDay(a, b) {
    return (videoOf(b).date || "").localeCompare(videoOf(a).date || "") || a - b;
  }

  // ... and inside a stream the latest moment first. The other way round all of it is turned, but what has no day stays last.
  function inOrder(rows) {
    if (order !== "old") return rows.sort((a, b) => byDay(a.vid, b.vid) || b.t - a.t);
    return rows.sort((a, b) => !videoOf(a.vid).date - !videoOf(b.vid).date || byDay(b.vid, a.vid) || a.t - b.t);
  }
  function yearsInOrder() {
    return order === "old" ? [...years.filter((y) => y !== "undated").reverse(), ...years.filter((y) => y === "undated")] : years;
  }

  function parted() {
    return order !== "" && order !== "old";
  }

  // By place or by how often: a heading for each country or stream, and its lines when it is opened. `counts`: [[video id, n], ...],
  // `rowsOf(ids)` reads the moments of some streams.
  async function drawParts(counts, rowsOf, live, after) {
    let parts;
    if (order === "east" || order === "west") {
      const nameOf = countryNamer(), names = new Map(placesNoted.countries.map(([code, name]) => [code, name]));
      parts = byPlace(counts, placesNoted, videos, order === "west").map((p) => ({ ...p, name: p.code ? nameOf(p.code, names.get(p.code)) : say("place not known") }));
    } else {
      const turn = order === "most" ? 1 : -1;
      parts = [...counts].sort((a, b) => turn * (b[1] - a[1]) || byDay(a[0], b[0])).map(([id, n]) => ({ n, ids: [[id, n]],
        name: [videoOf(id).date, streamName(videoOf(id)).name].filter(Boolean).join("  ") }));
    }
    if (!live()) return;
    const drawn = parts.map(() => []), total = counts.reduce((sum, [, n]) => sum + n, 0);
    await partList(results, more, parts.map((p, i) => ({ name: p.name, told: plural(p.n, "time"), async draw(list, rest) {
      const queue = [...p.ids], lines = [];
      list.classList.toggle("same", order === "most" || order === "least");      // its heading is the title of all of them
      let shown = 0;
      async function grow() {
        while (queue.length && lines.length < shown + ROWS) {
          const some = new Map();
          for (let n = 0; queue.length && n < ROWS;) {
            const [id, count, at] = queue.shift();
            some.set(id, { rank: some.size, town: at && at.town });
            n += count;
          }
          const rows = await rowsOf(some);
          if (!live()) return;
          lines.push(...linesOf(rows.sort((a, b) => some.get(a.vid).rank - some.get(b.vid).rank || a.t - b.t)).map((r) => ({ ...r, town: some.get(r.vid).town })));
        }
        for (const row of lines.slice(shown, shown + ROWS)) list.append(momentRow(row));
        shown = Math.min(lines.length, shown + ROWS);
        showMore(rest, lines.length - shown + queue.reduce((sum, [, n]) => sum + n, 0), ROWS, grow);
        drawn[i] = lines.slice(0, shown);
        offerRow(drawn.flat(), total);
      }
      await grow();
    } })), after);
  }

  // One line for moments that stand in each other's line: "bear" and "fox" of bear|fox a second apart, or a
  // word said twice. The numbers above count each of them.
  function linesOf(rows) {
    let last = null;
    return rows.filter((r) => {
      if (last && last.vid === r.vid && Math.abs(last.t - r.t) <= meta.ctx_pad) return false;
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
      const rows = inOrder(await found.rows(null, facetPass));
      if (!live()) return;
      renderCounts(v, { all });
      if (parted()) await drawParts(v, (ids) => rows.filter((r) => ids.has(r.vid)), live);
      else renderRows(linesOf(rows), linesOf(rows).length, live);
      if (!live()) return;
      await route.show(v, rows, null, find.one("c"));
      return;
    }
    // hot: the moments load a year at a time, in the order of the list
    renderCounts(v, { all });
    const yearsOf = (ids) => [...new Set([...ids].map((vid) => yearOf(videoOf(vid))))];
    const inHits = new Set(yearsOf(v.map(([vid]) => vid)));
    const queue = yearsInOrder().filter((y) => inHits.has(y));
    if (parted()) await drawParts(v, async (ids) => (await Promise.all(yearsOf(ids.keys()).map((y) => found.rows(y, (vid) => ids.has(vid))))).flat(), live);
    else renderRows([], v.reduce((sum, [, n]) => sum + n, 0), live, async () => {
      const year = queue.shift();
      return year ? inOrder(await found.rows(year, facetPass)) : null;
    });
    if (!live()) return;
    await route.show(v, null, async (trip) => {
      const ofTrip = new Set(v.filter(([vid]) => trip.videos[vid]).map(([vid]) => vid));
      const some = [...new Set([...ofTrip].map((vid) => yearOf(videoOf(vid))))];
      return (await Promise.all(some.map((year) => found.rows(year, (vid) => ofTrip.has(vid))))).flat();
    }, find.one("c"));
  }

  // A sentence (D-117): the moments of its rarest word, a year at a time and newest first,
  // where the rest of it stands around. Only when a sentence has none but very common words
  // are the streams themselves opened, some at a time.
  async function runPhrase(alts, live) {
    const query = alts.map((a) => a.join(" ")).join("|");
    const { common, perYear, find: ofYear } = await index.sentences(query, facetPass);
    if (!live()) return;
    const wanted = new Set(Object.keys(videos).filter(facetPass).map((vid) => yearOf(videoOf(vid)))), left = find.one("y") || find.one("w") ? years.filter((y) => !wanted.has(y)) : [];
    const steps = (common ? portions(query) : yearsInOrder().filter((y) => wanted.has(y))
      .map((year) => ({ year, cost: perYear[year] || 0, run: () => ofYear(year) })))
      .filter((s) => s.cost);

    const found = [], lines = [];
    let done = 0, shown = 0, want = ROWS;
    async function fill(idle) {
      if (parted()) {                        // all of it stands in another order with every year that comes
        if (idle) await drawParts(perVideo(found), (ids) => found.filter((r) => ids.has(r.vid)), live, () => further(idle));
        return;
      }
      for (const row of lines.slice(shown, want)) results.appendChild(momentRow(row));
      shown = Math.min(lines.length, want);
      showMore(more, lines.length - shown, ROWS, () => { want += ROWS; fill(idle); });
      offerRow(lines, done === steps.length ? lines.length : Infinity);
      further(idle);
    }
    function further(idle) {
      if (!idle || done === steps.length) return;
      const b = elem("button", "", common ? say("Look in {videos}", { videos: plural(steps[done].cost, "more video") })
        : say(done + 1 === steps.length ? "Look in {year} too" : order === "old" ? "Look in {year} and newer too" : "Look in {year} and older too", { year: yearName(steps[done].year) }));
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
        ? `${said} - ${say(order === "old" ? "looked in the oldest {videos}: such common words are in no index" : "looked in the newest {videos}: such common words are in no index", { videos: plural(looked, "video") })}`
        : say(order === "old" ? "{found} until {year}" : "{found} since {year}", { found: said, year: yearName(steps[Math.max(0, done - 1)].year) })),
      unseen: [...(all ? [] : common ? years : steps.slice(done).map((s) => s.year)), ...left] });
    }
    async function go() {
      for (let spent = 0; done < steps.length && (!spent || (!common && spent + steps[done].cost <= AT_ONCE));) {
        const rows = inOrder(await steps[done].run());
        if (!live()) return;
        spent += steps[done].cost;
        done += 1;
        for (const row of rows) found.push(row);
        for (const row of linesOf(rows)) lines.push(row);
        count();
        await fill(false);
      }
      count();
      await fill(true);
      if (!live()) return;
      await route.show(perVideo(found), found, null, find.one("c"));
    }
    await go();
  }

  // The newest streams, some at a time, for a sentence no index can find.
  function portions(query) {
    const all = Object.keys(videos).map(Number).filter((vid) => videoOf(vid).lang && facetPass(vid)).sort((a, b) => (order === "old" ? byDay(b, a) : byDay(a, b)));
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
        rows.push(...lines.filter((l) => slideMatchAny(tokenize(l[2]), sought).length)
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
    li.append(markedText(elem("span", "said"), row.text, sought), titleOf(v), original);
    return li;
  }

  // The summary line, from [[video id, count], ...] after the filters, and the bars: `all` counts the
  // years that are not chosen, too. `unseen`: years not looked in yet; every year = no bars.
  function renderCounts(counts, { whole = (said) => said, unseen = [], all = counts } = {}) {
    const total = counts.reduce((sum, [, n]) => sum + n, 0);
    byId("order").hidden = total < 2;
    summary.textContent = whole(say("{times} in {videos}", { times: plural(total, "time"), videos: plural(counts.length, "video") })) +
      (find.one("l") ? ` - ${say("{language} tracks only", { language: langName(find.one("l")) })}` : "");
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
      find.set("y", find.one("y") === y ? "" : y);
      pressed = y;
      submit();
    }, "", y]), word("{n} times"), { every: true, short: (n) => (n === null ? "?" : fmtN(n)) });
    [...byId("bars").querySelectorAll("button")].forEach((b, i) => {
      b.setAttribute("aria-pressed", String(shown[i] === find.one("y")));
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
  function titleOf(v, town = "") {
    const { name, part } = streamName(v), el = elem("span", "meta"), title = elem("span", "stream-name", name);
    title.title = name;                    // a narrow row cuts it
    el.append(title);
    if (part) el.append(elem("span", "nth", say("part {n}", { n: part })));
    if (town) el.append(elem("span", "nth", town));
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
    li.append(said(row), titleOf(v, row.town), v.yt ? changeButton(say("Suggest a change"),       // the words of Twitch are there for some days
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
      : all > inARow.length ? say(order ? "the first {n}, {seconds} each, about {minutes}" : "the newest {n}, {seconds} each, about {minutes}", { n: inARow.length, seconds, minutes }) : say("{seconds} each, about {minutes}", { seconds, minutes });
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
      for (const li of results.querySelectorAll("[data-at]")) {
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
    return saidLine(row, sought);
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
      if (slug) find.set("c", slug);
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
