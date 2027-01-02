// One stream: its video, and beside it what was said, line by line, running along with it. The address
// is stream.html?v=<YouTube id, or the number here>&t=<second>. YouTube is asked by the first press.
// Data: data/{meta,videos,collections,places}.json, data/streams/<id>.json, data/tokens/<id>.json, data/tr/<language>/<id>.json.
"use strict";

const LINES = 60;           // lines of one block: the browser lays out only the blocks near the screen
const LEAD_S = 0.4;         // a line is the current one a little before its first word

(async function () {
  const at = (id) => document.getElementById(id);
  const [meta, videos, collections] = await Promise.all(["meta", "videos", "collections"].map((n) => loadData(`${n}.json`)));
  mountPage(meta, "", collections);
  const asked = new URLSearchParams(location.search), want = asked.get("v") || "";
  const id = videos[want] ? want : Object.keys(videos).find((k) => videos[k].yt === want), v = videos[id];
  if (!v) {
    at("stream-none").textContent = say(want ? "This stream is not in the archive." : "Choose a stream from the list.");
    at("stream-none").hidden = false;
    return;
  }
  const { name, part } = streamName(v), title = name || say("(no title)");
  document.title = `${title} \u2014 ${document.title}`;
  const own = await loadData(`streams/${id}.json`);
  const chapters = own.chapters || [], canPlay = Boolean(v.yt && !v.rm && features.play_here !== false);
  let start = Math.max(0, Math.min(Number(asked.get("t")) || 0, v.dur || Infinity));
  let lines = [], nodes = [], now = -1, follow = true, chosen = null;
  const wide = window.matchMedia("(min-width: 900px)");
  const page = at("stream-page"), box = at("stream-lines");

  // --- the video ------------------------------------------------------------------------
  const tube = canPlay && makePlayer(at("stream-video"), moved, null, title);
  let begun = false;

  function play(t) {
    begun = true;
    follow = true;
    tube.play(v.yt, t);
    page.classList.add("plays");
    runAlong(t);
  }

  function poster() {
    const b = elem(canPlay ? "button" : "div", "poster");
    if (v.pic) b.append(sizedPicture(id, v, "(min-width: 900px) 60vw, 100vw"));
    if (canPlay) {
      b.type = "button";
      const words = elem("span", "do-it", "");
      playSign(words).append(start ? say("Play from {time}", { time: fmtTs(start) }) : say("Play"));
      b.append(words);
      b.addEventListener("click", () => play(start));
    } else {
      const links = placeLinks(v, start);
      b.append(elem("p", "", links.length ? say("YouTube does not have this one. Watch it on:") : say(v.rm ? "no longer on YouTube" : "nobody kept a video of it")));
      if (links.length) b.lastChild.append(" ", ...links);
    }
    at("stream-video").replaceChildren(b);
  }

  function moved() {
    if (!begun) return;
    if (tube.silent) at("stream-hits").textContent = say("The player does not say where it is, so the lines do not run along.");
    if (tube.speaks) runAlong(tube.at);
  }

  // --- what is known about it -------------------------------------------------------------
  async function about() {
    const line = [v.date && longDay(v.date), part && say("part {n}", { n: part }), v.dur && fmtTs(v.dur)].filter(Boolean).join(" \u00b7 ");
    at("stream-title").textContent = title;
    at("stream-line").textContent = line;
    const days = Object.keys(videos).filter((k) => videos[k].date).sort((a, b) => videos[a].date.localeCompare(videos[b].date) || a - b), here = days.indexOf(id);
    for (const [k, forward, text] of [[days[here - 1], false, say("The stream before")], [days[here + 1], true, say("The next stream")]]) {
      if (here < 0 || !k) continue;
      const a = pageLink(`stream.html?v=${videos[k].yt || k}`, "");
      a.append(arrowSign(forward));
      a.setAttribute("aria-label", a.title = `${text}: ${streamName(videos[k]).name}`);
      at("stream-beside").append(a);
    }
    const facts = at("stream-facts");
    const fact = (what, parts) => { if (parts.length) facts.append(elem("dt", "", what), withCommas(parts)); };
    if (meta.countries) {
      const places = await loadData("places.json"), n = Number(id), naming = countryNamer();
      const lands = places.countries.filter((c) => c[4].includes(n)), towns = (places.towns || []).filter((t) => t[4].includes(n)), told = (own.about || []).map((i) => places.towns[i]);
      fact(say(lands.length > 1 ? "Countries" : "Country"), lands.map(([code, land]) => pageLink(`country.html?c=${encodeURIComponent(code)}`, naming(code, land))));
      fact(say(towns.length > 1 ? "Towns" : "Town"), towns.map((t) => t[1]));
      const names = new Map(lands.map(([code, land]) => [code, naming(code, land)]));
      at("stream-places").replaceChildren(...(features.guide === false ? [] : told.length ? told.map(([code, town, lat, lon]) => ({ code, name: names.get(code) || "", town, at: [lat, lon] }))
        : lands.map(([code]) => ({ code, name: names.get(code), town: "" }))).map((it) => aboutFold({ ...it, videos, stream: id })));
    }
    const trips = v.cols.map((c) => collections[c]).filter(Boolean);
    fact(say(trips.length > 1 ? "Trips" : "Trip"), trips.map((c) => (meta.recap ? pageLink(`trip.html?${new URLSearchParams({ c: c.slug, ...(v.date && { d: v.date }) })}`, c.title) : c.title)));
    const guests = meta.people ? (await loadData("people.json", [])).filter((p) => p.on.includes(Number(id))) : [];
    fact(say("With"), guests.map((p) => pageLink(`index.html?who=${encodeURIComponent(p.name)}`, p.name)));
    fact(say("Moments"), (own.moments || []).map(([t, what]) => {
      const a = jump(t, fmtTs(t));
      a.append(" ", elem("span", "", what));
      return a;
    }));
    at("stream-do").append(...[v.yt && !v.rm && signed(watchLink(v, start, "button", say("Open on YouTube")), "youtube"), ...(canPlay ? placeLinks(v, start) : []), whereButton(v, () => at("stream-about")), meta.with && v.yt && !v.rm && changeButton(say("Who else is here?"), { kind: "with", v, about: streamName(v).name }, () => at("stream-about"))].filter(Boolean));
    if (canPlay) at("stream-note").textContent = say("Plays from YouTube, which sees your visit.");
  }

  function withCommas(parts) {
    const dd = elem("dd");
    parts.forEach((p, i) => dd.append(i ? ", " : "", p));
    return dd;
  }

  // A press that goes to a second of the video; where nothing can play it is the link to it.
  function jump(t, text, className = "at") {
    if (!canPlay) return watchLink(v, t, className, text);
    const b = elem("button", `${className} link`, text);
    b.type = "button";
    b.addEventListener("click", () => play(t));
    return b;
  }

  function pictures() {
    for (const t of own.shots || []) {
      const b = jump(t, "", "shot"), img = elem("img");
      Object.assign(img, { src: `data/pictures/at/${id}_${t}.jpg`, alt: "", loading: "lazy", width: 320, height: 180 });
      b.append(img, elem("span", "clip-len", fmtTs(t)));
      b.setAttribute("aria-label", say("Play from {time}", { time: fmtTs(t) }));
      const li = elem("li");
      li.append(b);
      at("stream-shots").append(li);
    }
    at("stream-shots").hidden = !(own.shots || []).length;
  }

  function parts() {
    at("stream-chapters").hidden = !chapters.length;
    page.querySelector('[data-tab="chapters"]:not(#stream-page)').hidden = !chapters.length;
    for (const [t, what] of chapters) {
      const li = elem("li");
      li.append(jump(t, fmtTs(t)), elem("span", "", what));
      at("stream-parts").append(li);
    }
  }

  // --- the lines --------------------------------------------------------------------------
  function drawLines() {
    let block = null, next = 0, open = null;
    lines.forEach(([t, text], i) => {
      const head = next < chapters.length && chapters[next][0] <= t + 1;
      if (!block || i % LINES === 0) {
        block = elem("div", "lines");
        block.style.containIntrinsicBlockSize = `auto ${LINES * 26}px`;
        box.append(block);
        open = null;
      }
      if (head) {
        while (next + 1 < chapters.length && chapters[next + 1][0] <= t + 1) next++;
        block.append(elem("h3", "", chapters[next++][1]));
        open = null;
      }
      if (!open) block.append(open = elem("ol"));
      const li = elem("li"), time = canPlay ? elem("button", "at", fmtTs(t)) : watchLink(v, t, "at", fmtTs(t));
      if (canPlay) Object.assign(time, { type: "button", tabIndex: -1 });
      li.dataset.i = i;
      li.append(time, elem("span", "words", text));
      open.append(li);
      nodes.push(li);
    });
    if (nodes[0] && canPlay) nodes[0].firstChild.tabIndex = 0;
  }

  const lineAt = (t) => {
    let low = 0, high = lines.length;
    while (low < high) { const mid = (low + high) >> 1; if (lines[mid][0] <= t + LEAD_S) low = mid + 1; else high = mid; }
    return low - 1;
  };

  function runAlong(t) {
    const i = lineAt(t);
    if (i !== now) {
      if (nodes[now]) nodes[now].removeAttribute("aria-current");
      now = i;
      if (nodes[now]) nodes[now].setAttribute("aria-current", "true");
      if (follow && !box.querySelector(".change-form")) bring(nodes[now]);          // somebody writes: the line stays under the hand
    }
    const chapter = chapters.findLastIndex(([from]) => from <= t + LEAD_S);
    [...at("stream-parts").children].forEach((li, n) => li.toggleAttribute("aria-current", n === chapter));
    at("stream-follow").hidden = follow || !begun;
  }

  // Into the middle of what is seen: of the box beside the video, or of the page below it.
  function bring(li) {
    if (!li) return;
    if (wide.matches) box.scrollTop += li.getBoundingClientRect().top - box.getBoundingClientRect().top - box.clientHeight / 3;
    else if (page.dataset.tab === "words") window.scrollBy(0, li.getBoundingClientRect().top - at("stream-tabs").getBoundingClientRect().bottom - 90);
  }

  function letGo() {
    if (!follow) return;
    follow = false;
    at("stream-follow").hidden = !begun;
  }
  for (const kind of ["wheel", "touchmove"]) box.addEventListener(kind, letGo, { passive: true });
  at("stream-follow").addEventListener("click", () => {
    follow = true;
    at("stream-follow").hidden = true;
    bring(nodes[now]);
  });

  // What can be done with a line stands in the one that was pressed last; the pencil comes with the pointer, too.
  function choose(li) {
    if (chosen && chosen !== li) for (const x of chosen.querySelectorAll(":scope > .tools, :scope > .change-form")) x.remove();
    if (chosen) chosen.classList.remove("chosen");
    chosen = li;
    li.classList.add("chosen");
    if (li.querySelector(".tools")) return;
    const [t, text] = lines[li.dataset.i], tools = elem("span", "tools");
    tools.append(changeButton(say("Suggest a change"), { kind: "subtitle", v, t, was: text, about: title }, () => li), keepButton(v, t, text), copyButton(v, t, text, true), suggestButton(v, t, text));
    li.append(tools);
    const until = lines[Number(li.dataset.i) + 1];
    for (const [from, was, words] of (own.fixed || []).filter(([x]) => x >= t - .05 && (!until || x < until[0] - .05))) {       // a correction of the team
      const back = changeButton(say("Put it back"), { kind: "subtitle", v, t: from, was: words, now: was, about: title }, () => li);
      if (back) tools.append(elem("span", "side-meta", say("Corrected by the team. The captions had: {words}", { words: was })), back);
    }
  }

  box.addEventListener("click", (e) => {
    const li = e.target.closest("li");
    if (!li || e.target.closest(".tools, .change-form, a") || String(getSelection())) return;
    choose(li);
    turnTo(li);
    if (canPlay) play(lines[li.dataset.i][0]);
  });
  box.addEventListener("keydown", (e) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key], li = e.target.closest("li");
    if (!step || !li || !e.target.matches(".at")) return;
    e.preventDefault();
    const to = nodes[Number(li.dataset.i) + step];
    if (to) { letGo(); turnTo(to); to.firstChild.focus(); }
  });
  function turnTo(li) {
    for (const b of box.querySelectorAll('.at[tabindex="0"]')) b.tabIndex = -1;
    li.firstChild.tabIndex = 0;
  }

  // --- the search in this stream ------------------------------------------------------------
  let hits = [], hit = -1;
  function find() {
    const q = at("stream-q").value.trim(), toks = [], of = [];
    for (const li of box.querySelectorAll(".hit")) {
      li.classList.remove("hit");
      li.querySelector(".words").textContent = lines[li.dataset.i][1];
    }
    hits = [];
    hit = -1;
    if (q) {
      lines.forEach(([, text], i) => { for (const tk of tokenize(text)) { toks.push(tk); of.push(i); } });
      hits = [...new Set(slideMatchAny(toks, q).map((m) => of[m.i]))];
      for (const i of hits) {
        const said = nodes[i].querySelector(".words"), text = lines[i][1];
        nodes[i].classList.add("hit");
        let from = 0;
        said.replaceChildren();
        for (const [a, b] of markRanges(text, q)) { said.append(text.slice(from, a), elem("mark", "", text.slice(a, b))); from = b; }
        said.append(text.slice(from));
      }
    }
    for (const b of ["stream-up", "stream-down"]) at(b).hidden = hits.length < 2;
    if (hits.length) go(Math.max(0, hits.findIndex((i) => i >= now)));
    else at("stream-hits").textContent = q ? say("not said") : "";
  }
  function go(n) {
    hit = (n + hits.length) % hits.length;
    letGo();
    for (const li of box.querySelectorAll(".hit.on")) li.classList.remove("on");
    nodes[hits[hit]].classList.add("on");
    bring(nodes[hits[hit]]);
    at("stream-hits").textContent = say("{n} of {all}", { n: hit + 1, all: hits.length });
  }
  at("stream-find").addEventListener("submit", (e) => { e.preventDefault(); if (hits.length) go(hit + 1); });
  let typing = 0;
  at("stream-q").addEventListener("input", () => { clearTimeout(typing); typing = setTimeout(find, 250); });
  for (const [b, step] of [["stream-up", -1], ["stream-down", 1]]) {
    at(b).append(arrowSign(step > 0));
    at(b).addEventListener("click", () => go(hit + step));
  }

  for (const b of at("stream-tabs").children) {
    b.addEventListener("click", () => {
      page.dataset.tab = b.dataset.tab;
      for (const x of at("stream-tabs").children) x.setAttribute("aria-pressed", String(x === b));
      if (b.dataset.tab === "words" && follow) bring(nodes[now]);
    });
  }

  poster();
  parts();
  pictures();
  page.hidden = false;
  await about();
  if (own.said) lines = groupLines((await loadData(`tokens/${id}.json`)).map(([ds, raw]) => [ds / 10, raw]));
  if (lines.length) drawLines();
  else {
    at("stream-find").hidden = true;
    box.append(elem("p", "side-meta", say("This stream has no subtitles.")));
  }
  if (start && lines.length) {
    runAlong(start);
    if (nodes[now]) choose(nodes[now]);
  }
  for (const lang of lines.length && v.tr || []) {
    for (const [from, , text] of await translatedLines(id, lang)) nodes[Math.max(0, lineAt(from / 10))].append(elem("span", "tr-line", text));
    at("stream-note").textContent = [at("stream-note").textContent, say("The second line under the subtitles was translated by a program.")].filter(Boolean).join(" ");
  }
})().catch(showFailure);
