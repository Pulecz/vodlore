// "Cut and order" (D-279): one's own list of moments as a row of pieces that are put in order and cut to
// length. For people of the team; mylist.js loads it with the press. The row and the two ends are
// vendor/clipparts.js, which knows nothing of this site: here it gets its words, pictures and player.
"use strict";

// `own`: the list as it is kept; `about`: a moment's name and stream; `save(items)` writes it.
async function mountCut(own, about, videos, save) {
  const { ClipList, mountStrip, mountTrim } = await import("./vendor/clipparts.js");
  if (!document.getElementById("cut-sheet")) {
    const sheet = elem("link");
    sheet.id = "cut-sheet";
    sheet.rel = "stylesheet";
    sheet.href = "vendor/clipparts.css";
    document.head.append(sheet);
  }
  const byYt = new Map(Object.entries(videos).map(([id, v]) => [v.yt, { id, ...v }]));
  const piece = (i) => {
    const a = about(i);
    return { source: i.y, start: i.t, end: i.t + i.s, title: a.title, where: a.where, n: i.n };
  };
  const list = new ClipList(own.items.map(piece), { step: 1, shortest: 1, longest: 120, most: LIST_MOST, length: (y) => byYt.get(y)?.dur || 0 });

  // --- the words of a stream, each with its second ---
  const spoken = new Map();
  function wordsOf(y) {
    const v = byYt.get(y);
    if (!spoken.has(y)) spoken.set(y, (v ? loadData(`tokens/${v.id}.json`, []) : Promise.resolve([])).then((l) => l.map(([ds, raw]) => [ds / 10, raw])));
    return spoken.get(y);
  }
  async function marks(y, from, to) {
    const all = (await wordsOf(y)).map(([t]) => t), a = Math.max(all.findLastIndex((t) => t <= from), 0), b = all.findIndex((t) => t >= to);
    return all.slice(a, b < 0 ? undefined : b + 1);
  }

  // --- what is on the page ---
  const node = elem("div", "cut"), desk = elem("div", "cut-desk"), screen = elem("div", "cut-screen"), title = elem("h3", "cut-title"), where = elem("p", "side-meta");
  const words = elem("p", "cut-words"), bar = elem("div", "cut-bar"), times = elem("p", "cut-times"), tools = elem("div", "cut-tools"), order = elem("div", "cut-order"), tiles = elem("ol");
  times.setAttribute("role", "status");

  const heard = [];
  const tube = makePlayer(screen, () => { for (const f of heard) f(); buttons(); }, undefined, say("Player"));
  const player = {
    play: (y, from, to) => { tube.play(y, from, to); buttons(); },
    playing: () => Boolean(tube.video) && tube.playing,
    stop: () => { if (tube.playing) tube.pause(); },
    time: (y) => (tube.video === y && tube.speaks ? tube.at : null),
    watch: (f) => heard.push(f),
  };
  let extra = "";
  // `loose`: an end stays at the second where it was put. Held at the words, it jumped over a silence of 7 s.
  const trim = mountTrim(bar, list, {
    start: say("Start of the piece"), end: say("End of the piece"), time: fmtTs, player, marks, loose: () => true, tied: () => true, room: 8, step: 1,
    told: (news) => {
      if (news.what !== "split" || !news.why) return;
      extra = { early: say("Too close to the start to cut it there."), late: say("Too close to the end to cut it there."), full: say("The list is full, {n} moments", { n: LIST_MOST }) }[news.why];
      clock();
    },
  });
  const strip = mountStrip(tiles, list, {
    label: say("Pieces in their order"), up: say("Move up"), down: say("Move down"),
    // the spaces keep the parts of the picture apart as words: a name that is spoken has to hold what is seen
    tile: (c, n) => ({ title: ` ${c.title}`, length: ` ${spanText(c.end - c.start)}`, line: ` ${c.where}`, about: [n, spanText(c.end - c.start), c.title, c.where].filter(Boolean).join(" ") }),
    picture: (c) => { const v = byYt.get(c.source); return v && v.pic ? `data/pictures/${v.id}.jpg` : null; },
    open: () => { trim.play(true); if (innerWidth < 900) node.scrollIntoView({ block: "start" }); },
  });

  const go = listButton(say("Play this piece"), () => trim.play(true), "go");
  const here = [listButton(say("Starts here"), () => trim.here("start")), listButton(say("Ends here"), () => trim.here("end")), listButton(say("Cut in two"), () => trim.split())];
  const away = listButton(say("Take out"), () => list.picked && list.take(list.picked.key)), undo = listButton(say("Undo"), () => list.undo());
  tools.append(go, ...here, away, undo);
  const day = (c) => `${byYt.get(c.source)?.date || "9"} ${String(c.start).padStart(6, "0")}`;
  order.append(elem("span", "side-meta", say("Put in order:")), listButton(say("by day"), () => list.order({ of: day })),
    listButton(say("by length"), () => list.order({ of: (c) => c.end - c.start })), listButton(say("by chance"), () => list.shuffle()));
  const top = elem("div", "cut-top"), text = elem("div", "cut-text"), side = elem("div", "cut-side");
  text.append(title, where, words, elem("p", "side-meta", say("Press a word, and the piece begins or ends there. Or pull one of its two ends.")));
  top.append(screen, text);
  desk.append(top, bar, times, tools);
  side.append(order, tiles);
  node.append(desk, side);

  function buttons() {
    const c = list.picked, stands = c ? player.time(c.source) : null;
    go.textContent = player.playing() ? say("Stop") : say("Play this piece");
    for (const b of here) b.disabled = stands === null;
    for (const b of [go, away]) b.disabled = !c;
    undo.disabled = !list.canUndo;
  }
  function clock() {
    const c = list.picked;
    times.textContent = c ? [say("Piece {n} of {all}: {length}, from {start} to {end}.", { n: list.at(c.key) + 1, all: list.items.length, length: spanText(c.end - c.start), start: fmtTs(c.start), end: fmtTs(c.end) }), extra].filter(Boolean).join(" ") : "";
  }

  let drawn = 0;
  async function said() {
    const c = list.picked, mine = ++drawn;
    if (!c) return words.replaceChildren();
    const near = (await wordsOf(c.source)).filter(([t]) => t >= c.start - 8 && t <= c.end + 8);
    if (mine !== drawn) return;
    words.replaceChildren(...near.flatMap(([t, raw]) => {
      const w = elem("span", t >= c.start && t < c.end ? "in" : "", raw);
      w.dataset.t = t;
      return [w, " "];
    }));
    if (!near.length) words.textContent = say("Nothing was said here. Pull the two ends.");
  }
  words.addEventListener("click", (e) => {
    const c = list.picked, w = e.target.closest("span[data-t]");
    if (!c || !w) return;
    const t = Number(w.dataset.t), next = w.nextElementSibling;
    if (t < c.start || (t < c.end && t - c.start <= c.end - t)) trim.put("start", t);
    else trim.put("end", next ? Number(next.dataset.t) : t + 1);      // the word itself stays in
  });

  let shown = 0;
  function poster() {
    const c = list.picked;
    if ((c ? c.key : 0) === shown) return;
    shown = c ? c.key : 0;
    tube.stop();
    title.textContent = c ? c.title : "";
    where.textContent = c ? c.where : "";
    if (!c) return;
    const v = byYt.get(c.source), b = listButton("", () => trim.play(true), "cut-poster");
    b.setAttribute("aria-label", say("Play this piece"));
    if (v && v.pic) b.append(sizedPicture(v.id, v, "700px"));
    b.append(elem("span", "cut-play", "\u25b6"));
    screen.append(b);
  }
  function all() { poster(); clock(); said(); buttons(); }

  const items = () => list.items.map((c) => ({ y: c.source, t: c.start, s: c.end - c.start, ...(c.n && { n: c.n }) }));
  list.changed((why) => { extra = ""; all(); if (why !== "pick") save(items()); });
  const key = (e) => {
    if (!node.isConnected || document.querySelector(".player")) return;
    if (strip.key(e) || trim.key(e)) return e.preventDefault();
    if (e.key === "Delete" && !e.target.closest("input, select, textarea") && list.picked) { e.preventDefault(); list.take(list.picked.key); }
  };
  document.addEventListener("keydown", key);
  requestAnimationFrame(() => { trim.draw(); all(); });
  return {
    node, items,
    // what was kept below the list while it was open goes to its end
    add(more) { list.add(more.map(piece)); },
    close() { document.removeEventListener("keydown", key); tube.stop(); },
  };
}
