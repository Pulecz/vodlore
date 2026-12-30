// Where the streamer was (T-114, D-160): one stay after the other, the oldest first, because "for the
// first time" is only true when everything before it is known. A person says right, picks another
// country, or cuts the stay; each answer is one change with its Undo.
"use strict";

let whereNow = null;         // what the program said last: {stays, all, checked, until, who, world}
let stay = null;           // the stay that is open: {video, code, streams, lines, ...}
let part = null;           // [first, last] of its streams that the answer is for
let picked = [];           // [{code, name, airport}] of the answer
let there = [];            // the towns of the answer: {name, code, at, videos, on, ...}, in the order of the visits
let asked = new Set();     // the countries whose towns were read for this stay
let wanted = { text: "", said: null, only: "" };      // the search on top; `only`: the stream that was picked there

const STATES = { checked: "checked", clear: "looks clear", open: "not clear", aside: "left for later" };
const KEYS = "vodlore-desk-keys", NAME = "vodlore-desk-name";
const kept = (key, otherwise) => { try { return localStorage.getItem(key) ?? otherwise; } catch { return otherwise; } };
const keepIt = (key, value) => { try { localStorage.setItem(key, value); } catch { /* it is asked again next time */ } };

const at = () => whereNow.stays.findIndex((s) => s.video === stay?.first);
const waitsFor = (s) => s.state === "open" || s.state === "clear";
const lacksTowns = (s) => s.state === "checked" && s.code && !s.towns;
const span = (a, b) => (a === b ? longDay(a) : `${longDay(a)} to ${longDay(b)}`);

async function openWhere(video) {
  if (/^[0-9]{4}$/.test(video || "")) return openSheet(video);
  if (video === "towns") return openTownless();
  if (!whereNow) byId("page-where").replaceChildren(panel("Where", [], el("p", { className: "muted", role: "status" }, "Reading titles, routes and words, some seconds ...")));
  whereNow = await ask("where");
  const next = whereNow.stays.find(waitsFor) || whereNow.stays.find(lacksTowns) || whereNow.stays.at(-1);
  if (!next) {
    byId("page-where").replaceChildren(panel("Where", [], el("p", {}, "No stream has a date yet.")));
    return undefined;
  }
  return readStay(video || next.video);
}

const readWhere = () => {
  if (sheetYear()) whereNow = null;            // a change elsewhere may have moved a stay
  return openWhere(onTownless() ? "towns" : sheetYear() || stay?.video);
};

// Nothing of a stay is half written: it is read when it is opened and written by one press.
async function readStay(video) {
  const said = await ask(`stay/${video}`);
  stay = { ...said, first: said.streams[0].video };
  const one = stay.streams.findIndex((s) => s.video === wanted.only);      // who looked for one stream means that one
  wanted.only = "";
  part = one < 0 ? [0, stay.streams.length - 1] : [one, one];
  picked = stay.code ? [{ code: stay.code, name: stay.name, airport: false }] : [];
  there = stay.towns.map((t) => ({ ...t, on: t.noted || t.sure }));
  asked = new Set([stay.code, ...there.map((t) => t.code)]);
  drawWhere();
}

const go = (video) => {
  if (window.location.hash === `#where/${video}`) return readStay(video);
  window.location.hash = `#where/${video}`;
  return undefined;
};

// Another stay without a new page: what was said about the last one stays readable.
async function show(video) {
  window.history.pushState(null, "", `#where/${video}`);
  await readStay(video);
}

function drawWhere() {
  const focus = document.activeElement?.id;
  byId("page-where").replaceChildren(finder(), howFar(), stayPanel(), theCount(), allStays());
  if (focus) byId(focus)?.focus();
}

// --- one stream ----------------------------------------------------------------------------------

const countriesOf = (noted) => noted.split(" ").filter(Boolean).map((c) => nameOf(c.replace("*", "")) + (c.endsWith("*") ? " (airport)" : "")).join(" and ");

// A stream by its title, its date, its id or its link. A press opens its stay with only this stream picked.
function finder() {
  const find = el("input", { type: "search", id: "where-find", value: wanted.text, placeholder: "words of the title, a date like 2025-04, the id or the link", autocomplete: "off" });
  const list = el("div", { id: "where-found", role: "status" });
  const open = async (s) => {
    try {
      wanted.only = s.video;
      if (window.location.hash === `#where/${s.video}`) await readStay(s.video);
      else await show(s.video);
      byId("stay").scrollIntoView();
      byId("stay-country").focus({ preventScroll: true });
    } catch (e) {
      tell(e.message, true);
    }
  };
  const draw = () => {
    const r = wanted.said;
    list.replaceChildren(...(!r || !wanted.text.trim() ? [] : !r.list.length ? [el("p", { className: "muted small" }, "No stream with a date has that in its title, its date or its id.")]
      : [el("ul", { className: "list" }, ...r.list.map((s) => el("li", { className: "row" },
        el("a", { href: `#where/${s.video}`, className: "text", onclick: (e) => { e.preventDefault(); open(s); } }, s.title || s.video),
        el("span", { className: "muted small" }, `${longDay(s.date)}, ${countriesOf(s.noted) || "no country yet"}${s.checked ? ", checked" : ""}`)))),
      ...(r.of > r.list.length ? [el("p", { className: "muted small" }, `${plural(r.of, "stream")}, the newest ${r.list.length} are shown. Type more to find the others.`)] : [])]));
  };
  find.addEventListener("input", async () => {
    const text = wanted.text = find.value;
    try {
      const said = text.trim() ? await ask(`find?q=${encodeURIComponent(text)}`) : null;
      if (text !== wanted.text) return;                    // a later question has gone out
      wanted.said = said;
      draw();
    } catch (e) {
      tell(e.message, true);
    }
  });
  find.addEventListener("keydown", (e) => { if (e.key === "Enter" && wanted.said?.list.length) { e.preventDefault(); open(wanted.said.list[0]); } });
  draw();
  return panel("One stream", [], el("label", { className: "field" }, el("span", { className: "muted small" }, "Find a stream to say where it was"), find), list);
}

// --- how far it is ------------------------------------------------------------------------------

function howFar() {
  const { all, checked, until, undated, read, stays } = whereNow, left = stays.filter(waitsFor).length, bare = stays.filter(lacksTowns);
  const line = el("div", { id: "stretch", ariaHidden: "true" }, ...stays.map((s) => {
    const b = el("span", { className: s.state + (s.video === stay.first ? " here" : ""), title: `${s.name || "no country"}, ${span(s.from, s.to)}: ${STATES[s.state]}`, onclick: () => go(s.video) });
    b.style.flexGrow = Math.max(1, Math.sqrt(s.n));
    return b;
  }));
  const proven = !checked ? "Nothing is checked yet, so the site says \"for the first time\" nowhere. The oldest stay comes first: that is where it begins to be certain."
    : until === "" ? "A stream without a date may be the oldest, so \"for the first time\" stands nowhere."
    : until ? `Everything before ${longDay(until)} is checked. The site says "for the first time" up to there.`
      : "Every stream is checked. The site says \"for the first time\" everywhere.";
  return panel("Where the streamer was", [el("span", { className: "muted small" }, `${checked.toLocaleString("en-US")} of ${plural(all, "stream")} checked, ${plural(left, "stay")} to go`)],
    line, el("p", { className: "small" }, proven),
    whereNow.sheets?.length ? el("div", { className: "row", id: "sheets" }, el("span", { className: "small" }, el("b", {}, "Quicker: "), "all clear stays of a year on one sheet"),
      ...whereNow.sheets.toReversed().map(([y, n]) => el("a", { href: `#where/${y}`, className: "kind", ariaLabel: `The sheet of ${y}: ${plural(n, "stay")}` }, `${y} (${n})`))) : null,
    bare.length ? el("p", { className: "small", id: "bare" }, `${plural(bare.length, "stay")} ${bare.length === 1 ? "has" : "have"} a checked country, and nobody checked the towns. `, button("Go to the first one", () => go(bare[0].video), { id: "bare-first" })) : null,
    whereNow.bare ? el("p", { className: "small", id: "no-town" }, `${plural(whereNow.bare, "stream")} ${whereNow.bare === 1 ? "has" : "have"} no town, so what they say about hotels stays hidden: the next stay may be in the same bed. `, el("a", { href: "#where/towns" }, "No town yet"), ". Why, says the manual: \"Hotels: what is hidden, and why\".") : null,
    undated ? el("p", { className: "small bad" }, `${plural(undated, "stream")} ${undated === 1 ? "has" : "have"} no date and ${undated === 1 ? "stands" : "stand"} in no stay.`) : null,
    read ? null : el("p", { className: "muted small" }, "The model on this computer has read nothing yet, so these stays are rough. In the terminal: ", el("code", {}, `${desk?.command || "vodlore"} places read`)));
}

// --- the goal, the own count, and what may be missing -------------------------------------------------

const lands = (n) => `${n.toLocaleString("en-US")} ${n === 1 ? "country" : "countries"}`;

function theCount() {
  const { goal, own, found, proposed, lost, broken } = whereNow.count, last = own.at(-1);
  const number = (id, value, props = {}) => el("input", { type: "number", id, min: 1, max: 1000, step: 1, value: value ?? "", className: "short", ...props });
  const want = number("goal-n", goal), n = number("own-n", ""), link = el("input", { type: "text", id: "own-link", placeholder: "https://youtu.be/...?t=3600", autocomplete: "off" });
  const whole = (i) => (i.value.trim() === "" ? null : Number(i.value));
  const said = (e) => el("li", { className: "row" }, el("b", {}, lands(e.n)), el("span", { className: "text muted small" }, `said on ${e.day ? longDay(e.day) : "a stream that is not in the archive"}${e.t === null ? "" : `, ${clock(e.t)}`}`),
    e.video ? el("a", { href: `#subtitles/${e.video}/${e.t}`, className: "small" }, "look") : null,
    doing("Take it away", () => countNow("own", { ref: e.ref, away: true }, "Taken away."), { ariaLabel: `Take away: ${e.n} countries` }));
  const box = panel("How many countries", [el("span", { className: "muted small" }, `${found} on the site, ${proposed} with every stay on this page`)],
    broken ? el("p", { className: "small bad" }, broken) : null,
    el("p", { className: "small" }, last ? `By the streamer's own count it was ${last.n} on ${longDay(last.day)}. ${last.n > proposed ? `So ${lands(last.n - proposed)} ${last.n - proposed === 1 ? "is" : "are"} still to be found.` : found < last.n ? "This page proposes as many; each one waits for your yes." : "All of them are on the site."}`
      : "The site can show the streamer's own number beside the one that is found here. Put in the second in which it is said."),
    own.length ? el("details", { open: opened.has("own-counts"), ontoggle: (e) => { if (e.target.open) opened.add("own-counts"); else opened.delete("own-counts"); } },
      el("summary", {}, plural(own.length, "own count")), el("ul", { className: "list", id: "own-counts" }, ...own.map(said))) : null,
    el("div", { className: "row end" }, field("The goal", want, { className: "field short" }), doing("Save", () => countNow("goal", { countries: whole(want) }, "The goal is saved."), { id: "goal-save" }), el("span", { className: "gap" }),
      field("Own count", n, { className: "field short" }), field("Where it is said: a YouTube link with a time", link), doing("Add it", () => countNow("own", { countries: whole(n), link: link.value.trim() }, "The count is saved."), { id: "own-save" })),
    neverBox(whereNow.count.never),
    lost.length ? el("p", { className: "small" }, el("b", {}, "Named somewhere, and in no stay."), " Some were an hour on a trip, some were only talked about.") : null,
    lost.length ? el("ul", { className: "list", id: "lost" }, ...lost.map(lostRow)) : null);
  box.id = "how-many";
  return box;
}

// Where nobody will go: in no list of what is left, without wishes and ideas. The site does not say why.
function neverBox(never) {
  const land = el("input", { type: "text", id: "never-country", list: "never-lands", autocomplete: "off" });
  const code = () => whereNow.world.find(([, name]) => name.toLowerCase() === land.value.trim().toLowerCase())?.[0] || "";
  return el("div", { id: "never" }, el("p", { className: "small" }, el("b", {}, "Not going there."), " Such a country is not among those that are left, and nobody can send an idea for it. The site does not say why."),
    never.length ? el("ul", { className: "list" }, ...never.map((c) => el("li", { className: "row" }, el("span", { className: "text" }, c.name, c.been ? el("span", { className: "muted small" }, " a stream was there, so it stays on the site") : ""),
      doing("Take it off", () => countNow("never", { code: c.code, away: true }, `${c.name} is among the others again.`), { ariaLabel: `Take off the list: ${c.name}` })))) : null,
    el("div", { className: "row end" }, field("A country", land), el("datalist", { id: "never-lands" }, ...whereNow.world.map(([, name]) => el("option", { value: name }))),
      doing("Not going there", () => countNow("never", { code: code() }, "Saved."), { id: "never-save" })));
}

function lostRow(l) {
  const row = el("li", { className: "suggestion" }), kind = { read: "chosen by the model", chapter: "the name of a chapter", title: "the title" }[l.by];
  const codes = [...l.with.map((c) => [c.code, false]), [l.code, false]], names = l.with.map((c) => c.name).join(" and ");
  row.append(el("div", { className: "row" }, el("span", { className: "kind" }, l.name),
    el("div", { className: "text" }, el("span", {}, `"${l.text}"`), el("span", { className: "muted small" }, `${kind}; ${l.by === "title" ? "" : `${l.title || l.video}, `}${longDay(l.date)}${l.t === null ? "" : `, ${clock(l.t)}`}${l.more ? `; and ${plural(l.more, "other stream")}` : ""}`)),
    l.t === null ? null : playHere(l, row, l.name),
    doing(names ? `Was there, and in ${names}` : "Was there", () => countNow("right", { videos: [l.video], codes, who: byId("stay-who").value }, `${l.name} is noted.`), { ariaLabel: `${l.name}: was there${names ? `, and in ${names}` : ""}` }),
    button("Look at the stay", () => go(l.video), { ariaLabel: `${l.name}: look at the stay` }),
    doing("Was not there", () => countNow("nobody", { code: l.code }, `${l.name} is not asked again.`, () => ask("nobody", { code: l.code, aside: false })), { ariaLabel: `${l.name}: was not there` })));
  return row;
}

// Writes, and draws the page again where it is. `back`: how it is taken back when no file changed.
async function countNow(name, asked, text, back) {
  const { first } = stay, said = await ask(name, asked);
  const again = async (list) => { whereNow = list; await readStay(first); };
  const undo = back ? async () => again(await back()) : said.saved && (async () => {
    const state = await ask("undo", { ids: [said.saved] });
    await again(await ask("where"));
    keep(state);
  });
  await again(said);
  tell(said.note || text, Boolean(said.note), undo);
  keep(await ask("state"));
}

// --- one stay --------------------------------------------------------------------------------------

function stayPanel() {
  const { streams } = stay, [a, b] = part, here = streams.slice(a, b + 1), n = whereNow.stays.length, i = at();
  const whole = here.length === streams.length;
  const step = (d, text, id) => button(text, () => go(whereNow.stays[i + d].video), { id, disabled: !whereNow.stays[i + d] });
  const box = panel(stay.name || "In no country", [step(-1, "Before", "stay-before"), el("span", { className: "muted small" }, `${i + 1} of ${n}`), step(1, "After", "stay-after")],
    el("p", {}, el("b", {}, span(here[0].date, here.at(-1).date)), `, ${plural(here.length, "stream")}`, whole ? "" : ` of ${streams.length} `,
      whole ? null : button("Take all of them", () => { part = [0, streams.length - 1]; drawWhere(); }, { id: "stay-whole" })),
    el("p", { className: "small" }, verdict()),
    pictures(here), speaks(), answer(here), theStreams());
  box.id = "stay";
  return box;
}

function verdict() {
  const { checked, clear, says, against, others, streams } = stay;
  if (checked) {
    const [t] = streams.map((s) => s.tick).filter(Boolean);
    return `Checked by ${t.by} on ${longDay(t.day)}.`;
  }
  const again = streams.filter((s) => s.tick && !s.tick.holds).length;
  const more = again ? ` ${plural(again, "stream")} ${again === 1 ? "was" : "were"} checked before, and the country changed since.` : "";
  const names = `${plural(says, "stream")} ${says === 1 ? "names" : "name"} it in the title, on the map, or in clear words`;
  if (clear) return `${names}, and none names another country.${more}`;
  return `${says ? names : "No stream names it clearly"}${against ? `, ${against} ${against === 1 ? "names" : "name"} another one` : ""}.${others.length ? ` It could be ${others.map((o) => o.name).join(" or ")}, too.` : ""}${more}`;
}

function pictures(here) {
  const have = here.filter((s) => s.pic), few = have.length > 6 ? [0, 1, 2, 3, 4, 5].map((i) => have[Math.floor((i * (have.length - 1)) / 5)]) : have;
  return few.length ? el("div", { id: "stay-pictures" }, ...few.map((s) => el("img", { src: `pictures/${s.video}.jpg`, alt: "", title: `${shortDay(s.date)}: ${s.title || s.video}`, loading: "lazy" }))) : null;
}

function speaks() {
  if (!stay.lines.length) return el("p", { className: "muted small" }, "No words speak for it. The titles below may.");
  return el("ul", { className: "list", id: "stay-lines", ariaLabel: "What was said about it" }, ...stay.lines.map((l) => {
    const row = el("li", { className: "suggestion" }), name = `${shortDay(l.date)}, ${clock(l.t)}`;
    row.append(el("div", { className: "row" }, el("span", { className: "kind" }, l.name), el("div", { className: "text" }, el("span", {}, `"${l.text}"`),
      el("span", { className: "muted small" }, `${l.title || l.video}, ${longDay(l.date)}, ${clock(l.t)}${{ read: ", chosen by the model", chapter: ", the name of a chapter" }[l.by] || ""}`)), playHere(l, row, name)));
    return row;
  }));
}

// The answer: the countries that are picked, and who says so.
function answer(here) {
  const has = (code) => picked.some((p) => p.code === code);
  const offers = [{ code: stay.code, name: stay.name }, ...stay.others].filter((o) => o.code && !has(o.code));
  const known = new Map(whereNow.world.map(([code, name]) => [name.toLowerCase(), { code, name }]));
  const other = el("input", { type: "text", id: "stay-country", list: "countries", placeholder: "another country", ariaLabel: "Another country", autocomplete: "off" });
  other.setAttribute("list", "countries");
  const add = (country, instead) => {
    picked = [...(instead ? [] : picked), { ...country, airport: false }];
    drawWhere();
    return readTowns(country.code);
  };
  const typed = (instead) => () => {
    const found = known.get(other.value.trim().toLowerCase());
    if (!found) {
      tell(other.value.trim() ? `"${other.value.trim()}" is not in the list of countries.` : "Write the name of a country first.", true);
      other.focus();
      return undefined;
    }
    tell("");
    return has(found.code) ? undefined : add(found, instead);
  };
  other.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); typed(true)(); } });
  const who = el("input", { type: "text", id: "stay-who", maxLength: 40, value: kept(NAME, whereNow.who), autocomplete: "off", oninput: () => keepIt(NAME, who.value) });
  const keys = el("input", { type: "checkbox", id: "stay-keys", checked: kept(KEYS, "yes") === "yes", onchange: () => keepIt(KEYS, keys.checked ? "yes" : "no") });
  const label = picked.length ? picked.map((p) => p.name + (p.airport ? " (airport)" : "")).join(" and ") : "In no country";
  const same = picked.length === 1 && picked[0].code === stay.code && !picked[0].airport;
  return el("div", { id: "stay-answer" },
    el("div", { className: "row", role: "group", ariaLabel: "The countries of these streams" },
      ...picked.map((p, i) => el("span", { className: "picked" }, el("b", {}, p.name),
        el("label", { className: "small" }, el("input", { type: "checkbox", id: `airport-${p.code}`, checked: p.airport, onchange: () => { p.airport = !p.airport; drawWhere(); } }), "only an airport"),
        button("\u00d7", () => { picked.splice(i, 1); drawWhere(); }, { ariaLabel: `Take ${p.name} away` }))),
      picked.length ? null : el("span", { className: "muted" }, "No country: at sea, or in the air")),
    el("div", { className: "row" }, ...offers.map((o, i) => doing(o.name, () => add(o, true), { id: `offer-${i + 1}`, title: `Key ${i + 1}`, ariaLabel: `It was ${o.name}` })),
      other, el("datalist", { id: "countries" }, ...whereNow.world.map(([, name]) => el("option", { value: name }))),
      doing("Take it", typed(true), { id: "stay-instead" }), doing("Add it as a second one", typed(false), { id: "stay-second" })),
    theTowns(here),
    el("div", { className: "row" }, doing(same ? "Right" : `It was: ${label}`, () => right(here), { className: "go", id: "stay-right" }),
      doing("I do not know", aside, { id: "stay-aside" }), el("span", { className: "gap" }),
      el("label", { className: "row small" }, "Your name", who), el("label", { className: "tick-all" }, keys, "Keys: R right, 1 to 3 another, D do not know, U undo")));
}

// Why a town that is taken along is on no page.
const SHUT = { word: "not on the site: its name has a blocked word", place: "not on the site: it lies in a private place" };

// The towns of the answer: those of the countries that are picked, in the streams the answer is for.
const townsOf = (here) => {
  const codes = picked.filter((p) => !p.airport).map((p) => p.code), videos = new Set(here.map((s) => s.video));
  return there.filter((t) => codes.includes(t.code) && t.videos.some((v) => videos.has(v)));
};

// Another country has other towns: they are looked for when it is picked.
async function readTowns(code) {
  const { first } = stay;
  if (asked.has(code)) return;
  asked.add(code);
  const said = await ask("towns", { videos: stay.streams.map((s) => s.video), code });
  if (stay.first !== first) return;
  there = [...there, ...said.towns.map((t) => ({ ...t, on: t.noted || t.sure }))];
  drawWhere();
}

function theTowns(here) {
  const lands = picked.filter((p) => !p.airport), list = townsOf(here), videos = new Set(here.map((s) => s.video));
  if (!lands.length) return null;
  const rows = list.map((t, i) => {
    const n = t.videos.filter((v) => videos.has(v)).length, name = t.name + (lands.length > 1 ? `, ${t.country}` : "");
    const tick = el("input", { type: "checkbox", id: `town-${i}`, checked: t.on, onchange: () => { t.on = tick.checked; } });
    const row = el("li", { className: "suggestion" }), l = t.line;
    row.append(el("div", { className: "row" }, el("label", { className: "kind" }, tick, name),
      el("div", { className: "text" }, l ? el("span", {}, `"${l.text}"`) : null,
        el("span", { className: "muted small" }, [l && (l.by === "chapter" ? `the name of a chapter, ${shortDay(l.date)}, ${clock(l.t)}` : `the title, ${shortDay(l.date)}`), t.noted ? "noted" : l && !t.sure && "weak", SHUT[t.shut], here.length > 1 && plural(n, "stream")].filter(Boolean).join("; "))),
      l && l.t !== null ? playHere(l, row, t.name) : null));
    return row;
  });
  const name = el("input", { type: "text", id: "town-name", autocomplete: "off", placeholder: "another town", ariaLabel: "Another town" });
  const land = el("select", { id: "town-land", ariaLabel: "Its country" }, ...lands.map((p) => el("option", { value: p.code }, p.name)));
  const where = el("select", { id: "town-where", ariaLabel: "In which stream" }, el("option", { value: "" }, `in all ${here.length} streams`), ...here.map((s) => el("option", { value: s.video }, `${shortDay(s.date)}: ${(s.title || s.video).slice(0, 60)}`)));
  const meant = el("div", { className: "row", id: "town-meant" });
  const take = (t, streams) => {
    const same = there.find((o) => o.code === t.code && o.name === t.name && o.at[0] === t.at[0] && o.at[1] === t.at[1]);
    if (same) Object.assign(same, { on: true, videos: [...new Set([...same.videos, ...streams])] });
    else there.push({ ...t, videos: streams, on: true });
    drawWhere();
    byId("town-name").focus();
  };
  const find = async () => {
    const code = lands.length > 1 ? land.value : lands[0].code, streams = where.value ? [where.value] : [...videos];
    const said = await ask("towns", { videos: streams, code, name: name.value });
    tell("");
    if (said.meant.length === 1) take(said.meant[0], streams);
    else meant.replaceChildren(el("span", { className: "small" }, "Which one? "), ...said.meant.map((t) => button(`${t.name}, ${t.people.toLocaleString("en-US")} people`, () => take(t, streams),
      { title: `${t.at[0]}, ${t.at[1]}`, ariaLabel: `${t.name} at ${t.at[0]}, ${t.at[1]}, ${t.people.toLocaleString("en-US")} people` })));
  };
  const add = doing("Add the town", find, { id: "town-add" });
  name.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); add.click(); } });
  return el("div", { id: "stay-towns", role: "group", ariaLabel: "The towns of these streams" },
    el("p", { className: "small" }, el("b", {}, "Towns. "), rows.length ? "Those with a tick are taken along. A weak one is right every second time." : "No title and no chapter names one."),
    rows.length ? el("ul", { className: "list" }, ...rows) : null,
    el("div", { className: "row" }, name, lands.length > 1 ? land : null, here.length > 1 ? where : null, add), meant);
}

async function right(here) {
  const who = byId("stay-who").value, videos = new Set(here.map((s) => s.video));
  const towns = townsOf(here).filter((t) => t.on).map((t) => ({ code: t.code, name: t.name, at: t.at, videos: t.videos.filter((v) => videos.has(v)) }));
  const { video } = here[0], said = await ask("right", { videos: [...videos], codes: picked.map((p) => [p.code, p.airport]), towns, who });
  await wroteStay(said, `${picked.map((p) => p.name).join(" and ") || "No country"}: ${plural(here.length, "stream")}${towns.length ? `, ${plural(new Set(towns.map((t) => t.code + t.name)).size, "town")}` : ""}.`,
    said.saved && (async () => {
      const state = await ask("undo", { ids: [said.saved] });
      whereNow = await ask("where");
      await show(video);
      keep(state);
    }));
}

async function aside() {
  const { first } = stay;
  await wroteStay(await ask("aside", { video: first }), "Left for later. It stands in the list below.", async () => {
    whereNow = await ask("aside", { video: first, aside: false });
    await show(first);
  });
}

// Next comes what waits from here on, so first of all what was cut off; at the end it begins anew.
async function wroteStay(said, text, undo) {
  const { from } = stay;
  whereNow = said;
  tell(said.note || text, Boolean(said.note), undo);
  const waiting = whereNow.stays.filter(waitsFor), next = waiting.length ? waiting : whereNow.stays.filter(lacksTowns), to = (next.find((s) => s.from >= from) || next[0] || whereNow.stays.at(-1)).video;
  await show(to);
  byId("stay-right")?.focus();
  keep(await ask("state"));
}

// --- its streams --------------------------------------------------------------------------------------

function theStreams() {
  const { streams } = stay, [a, b] = part;
  const noted = (s) => countriesOf(s.noted);
  const rows = streams.map((s, i) => {
    const says = [noted(s) && `noted: ${noted(s)}`, s.chapters && `chapters: ${s.chapters.map((c) => `${c.name} ${c.n === 1 ? "once" : `${c.n} times`}`).join(", ")}`, s.read && `the model: ${s.read.name}, ${{ sure: "sure", likely: "likely", guess: "a guess" }[s.read.how]}`].filter(Boolean).join("; ");
    const odd = !stay.checked && stay.code && ((s.noted && !s.noted.split(" ").includes(stay.code)) || (s.title_says.length && !s.title_says.includes(stay.code)) || (s.read?.how === "sure" && s.read.code !== stay.code));
    return el("li", { className: `row${i < a || i > b ? " outside" : ""}${odd ? " odd" : ""}` },
      el("div", { className: "text" }, el("span", {}, s.title || s.video), el("span", { className: "muted small" }, `${longDay(s.date)}${says ? `; ${says}` : ""}`)),
      i ? button("Cut here", () => { part = i > a && i <= b ? [a, i - 1] : [0, i - 1]; drawWhere(); byId("stay-right").focus(); }, { id: `cut-${s.video}`, ariaLabel: `Cut here: only what was before ${s.title || s.video}, ${shortDay(s.date)}` }) : null,
      button("Only this one", () => { part = [i, i]; drawWhere(); byId("stay-right").focus(); }, { id: `only-${s.video}`, ariaLabel: `Only this one: ${s.title || s.video}, ${shortDay(s.date)}` }));
  });
  return el("details", { open: opened.has("stay-streams") || streams.length <= 12, ontoggle: (e) => { if (e.target.open) opened.add("stay-streams"); else opened.delete("stay-streams"); } },
    el("summary", {}, streams.length === 1 ? "The stream" : `The ${streams.length} streams`), el("p", { className: "muted small" }, "\"Cut here\" keeps what was before that stream; the rest is asked next. A stream with a mark says something else."),
    el("ul", { className: "list", id: "stay-streams" }, ...rows));
}

const nameOf = (code) => whereNow.world.find(([c]) => c === code)?.[1] || code;

function allStays() {
  const years = [...new Set(whereNow.stays.map((s) => s.from.slice(0, 4)))];
  return panel("All stays", [], ...years.map((y) => {
    const list = whereNow.stays.filter((s) => s.from.startsWith(y)), left = list.filter(waitsFor).length, key = `stays-${y}`;
    return el("details", { open: opened.has(key), ontoggle: (e) => { if (e.target.open) opened.add(key); else opened.delete(key); } },
      el("summary", {}, `${y}: ${plural(list.length, "stay")}, ${left ? `${left} to go` : "none to go"}`),
      el("ul", { className: "list" }, ...list.map((s) => el("li", { className: "row" }, el("span", { className: `sign ${s.state}`, ariaHidden: "true" }),
        el("a", { href: `#where/${s.video}`, className: "text" }, s.name || "In no country"), el("span", { className: "muted small" }, `${span(s.from, s.to)}, ${plural(s.n, "stream")}, ${STATES[s.state]}`)))));
  }));
}

// Single keys, only on this page, never while somebody types, and they can be switched off.
document.addEventListener("keydown", (e) => {
  if (document.body.dataset.page !== "where" || !stay || e.ctrlKey || e.metaKey || e.altKey || e.repeat || kept(KEYS, "yes") !== "yes") return;
  if (e.target.matches("input:not([type=checkbox]), textarea, select")) return;
  const press = { r: "stay-right", d: "stay-aside", 1: "offer-1", 2: "offer-2", 3: "offer-3" }[e.key.toLowerCase()];
  if (press) byId(press)?.click();
  else if (e.key.toLowerCase() === "u") document.querySelector("#said button")?.click();
});
