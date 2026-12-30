// "No town yet" (T-147, D-196): stays with a country and without a town. What such a stream says about
// hotels stays hidden, so each town says before the press what follows from it. A press is one change with
// its Undo. Loaded after where.js, whose names it uses.
"use strict";

let bare = null;           // {rows: [{code, name, from, to, once, towns, streams: [{video, title, date, on}], ...}], streams, who, land, shown}

const ROWS_AT_ONCE = 30, AWAY = 30;      // rows; days between two visits, as AWAY_DAYS in geo.py
const onTownless = () => window.location.hash === "#where/towns";

async function openTownless() {
  stay = null;               // the keys of a single stay do nothing here
  if (!bare) byId("page-where").replaceChildren(panel("No town yet", [], el("p", { className: "muted", role: "status" }, "Reading the stays, some seconds ...")));
  const said = await ask("townless");
  if (!onTownless()) return;
  bare = { land: "", shown: ROWS_AT_ONCE, ...bare, ...said };
  for (const r of bare.rows) for (const s of r.streams) s.on = true;
  drawTownless();
}

// Whether the streams that are picked make `t` a town with two visits. One visit has no gap inside, so its first and last day speak for all of it.
function comesBack(t, streams) {
  if (t.back) return true;
  const day = (d) => Date.parse(d) / 86400000, away = t.away.map(day), stays = streams.filter((s) => s.on).map((s) => [day(s.date), day(s.date)]);
  if (t.days) stays.push(t.days.map(day));
  stays.sort((a, b) => a[0] - b[0]);
  let last = Infinity;
  for (const [from, to] of stays) {
    if (from - last > AWAY || away.some((d) => last < d && d < from)) return true;
    last = last === Infinity ? to : Math.max(last, to);
  }
  return false;
}

const townSays = (t, r) => (t.shut ? SHUT[t.shut] : comesBack(t, r.streams) ? "came back here, stays hidden" : "hotel talk shows again");

function drawTownless() {
  const focus = document.activeElement?.id, { rows, land, shown } = bare;
  const lands = new Map();
  for (const r of rows) lands.set(r.code, [r.name, (lands.get(r.code)?.[1] || 0) + 1]);
  if (land && !lands.has(land)) bare.land = "";
  const mine = bare.land ? rows.filter((r) => r.code === bare.land) : rows, streams = rows.reduce((n, r) => n + r.streams.length, 0);
  const pick = el("select", { id: "bare-land", onchange: () => { bare.land = pick.value; bare.shown = ROWS_AT_ONCE; drawTownless(); } }, el("option", { value: "" }, `every country (${rows.length})`),
    ...[...lands].sort((a, b) => b[1][1] - a[1][1]).map(([code, [name, n]]) => el("option", { value: code, selected: code === bare.land }, `${name} (${n})`)));
  const who = el("input", { type: "text", id: "bare-who", maxLength: 40, value: kept(NAME, bare.who), autocomplete: "off", oninput: () => keepIt(NAME, who.value) });
  byId("page-where").replaceChildren(panel("No town yet", [el("a", { href: "#where", className: "small" }, "One stay after the other")],
    rows.length ? el("p", { className: "small" }, el("b", {}, `${plural(streams, "stream")} in ${plural(rows.length, "stay")}. `),
      "What they say about hotels stays hidden until somebody writes down where it was. The town with the bed is the one that counts. In a town the streamer came back to it stays hidden, too. A country seen once comes first: there most towns open their streams.")
      : el("p", {}, "Every stream with a country has a town."),
    rows.length ? el("div", { className: "row end" }, el("label", { className: "row small" }, "Show", pick), el("label", { className: "row small" }, "Your name", who)) : null,
    rows.length ? el("ul", { className: "list", id: "bare-rows" }, ...mine.slice(0, shown).map(bareRow)) : null,
    mine.length > shown ? button(`Show ${Math.min(ROWS_AT_ONCE, mine.length - shown)} more`, () => { bare.shown += ROWS_AT_ONCE; drawTownless(); }, { id: "bare-more" }) : null));
  if (focus) byId(focus)?.focus();
}

function bareRow(r) {
  const id = r.streams[0].video, when = span(r.streams[0].date, r.streams.at(-1).date), row = el("li", { id: `bare-${id}` });
  const n = () => r.streams.filter((s) => s.on).length, count = el("span", { className: "muted small", role: "status" }), towns = el("div", { className: "row towns", role: "group", ariaLabel: `Towns, ${r.name}, ${when}` });
  const few = r.streams.length <= 3 ? r.streams : [0, 1, 2].map((i) => r.streams[Math.floor((i * (r.streams.length - 1)) / 2)]);
  const other = el("input", { type: "text", id: `other-${id}`, ariaLabel: `Another town, ${r.name}, ${when}`, placeholder: "another town", autocomplete: "off" });
  const draw = () => {
    count.textContent = (n() === r.streams.length ? plural(n(), "stream") : `${n()} of ${plural(r.streams.length, "stream")}`) + (r.of > r.streams.length ? `; ${r.of - r.streams.length} more of this stay have a town` : "");
    towns.replaceChildren(...r.towns.map((t) => {
      const says = townSays(t, r), b = doing("", () => putTown(r, t), { className: "town", disabled: !n(), title: t.why ? `"${t.why}"` : "", ariaLabel: `${t.name}: ${says}` });
      b.append(el("span", {}, t.name), el("span", { className: "muted small" }, says));
      return b;
    }));
  };
  const look = async () => {
    if (!other.value.trim()) return other.focus();
    const { meant } = await ask("named", { videos: r.streams.map((s) => s.video), code: r.code, name: other.value });
    r.towns = [...meant, ...r.towns.filter((t) => !meant.some((m) => m.name === t.name && m.at.join() === t.at.join()))];
    draw();
    return towns.querySelector("button")?.focus();
  };
  const find = doing("Look it up", look);
  other.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); find.click(); } });
  const pickOne = (s) => {
    const on = el("input", { type: "checkbox", checked: s.on, onchange: () => { s.on = on.checked; draw(); } });
    return el("li", {}, el("label", { className: "tick-all" }, on, el("span", { className: "muted" }, `${shortDay(s.date)}: `), s.title || s.video));
  };
  row.append(r.pic ? el("img", { src: `pictures/${r.pic}.jpg`, alt: "", loading: "lazy" }) : el("span", { className: "no-picture" }), el("div", { className: "about" },
    el("div", { className: "row" }, el("b", {}, r.name), el("b", {}, when), count, r.once ? el("span", { className: "kind" }, "a country seen once") : null,
      el("a", { href: `#where/${id}`, className: "small push", ariaLabel: `Look closer: ${r.name}, ${when}` }, "Look closer")),
    r.streams.length > 1 ? null : el("p", { className: "small" }, r.streams[0].title || id),
    r.streams.length > 1 ? el("ul", { className: "titles small" }, ...few.map((s) => el("li", {}, el("span", { className: "muted" }, `${shortDay(s.date)}: `), s.title || s.video))) : null,
    r.streams.length > 1 ? el("details", { className: "small", ontoggle: (e) => { if (e.target.open && e.target.children.length === 1) e.target.append(
      el("div", { className: "row" }, ...[["All", true], ["None", false]].map(([text, on]) => button(text, () => { for (const s of r.streams) s.on = on; e.target.querySelectorAll("input").forEach((i) => { i.checked = on; }); draw(); }))),
      el("ul", { className: "titles" }, ...r.streams.map(pickOne))); } }, el("summary", {}, "Only some of them")) : null,
    towns, el("div", { className: "row" }, other, find)));
  draw();
  return row;
}

async function putTown(r, t) {
  const picked = r.streams.filter((s) => s.on), back = comesBack(t, r.streams), next = byId("bare-rows").querySelector(`#bare-${CSS.escape(r.streams[0].video)}`)?.nextElementSibling?.id;
  const said = await ask("town", { videos: picked.map((s) => s.video), town: { code: r.code, name: t.name, at: t.at }, who: byId("bare-who").value });
  r.streams = r.streams.filter((s) => !s.on);
  for (const s of r.streams) s.on = true;
  if (!r.streams.length) bare.rows = bare.rows.filter((x) => x !== r);
  whereNow = null;                       // its counts are from before
  // One stream in a town can make another town one that somebody came back to, so every town is asked for again. The rows stay where they are.
  const was = new Map(bare.rows.flatMap((x, i) => x.streams.map((s) => [s.video, [i, s.on]]))), now = await ask("townless");
  if (!onTownless()) return;
  for (const x of now.rows) for (const s of x.streams) s.on = was.get(s.video)?.[1] ?? true;
  const at = (x) => was.get(x.streams[0].video)?.[0] ?? bare.rows.length;
  bare = { ...bare, ...now, rows: now.rows.sort((a, b) => at(a) - at(b)) };
  drawTownless();
  byId(r.streams.length ? `bare-${r.streams[0].video}` : next)?.querySelector(".town")?.focus();
  tell(said.note || `${t.name}: ${plural(picked.length, "stream")}. ${t.shut || back ? "What they say about hotels stays hidden." : "What they say about hotels shows after \"Put them on the site\"."}`, Boolean(said.note), said.saved ? async () => {
    const state = await ask("undo", { ids: [said.saved] });
    await openTownless();
    keep(state);
  } : undefined);
  keep(await ask("state"));
}
