// "Countries" (T-114, D-160, D-233): how far the countries are checked, the goal and the own counts, what is named
// somewhere and lies in no stay, and every stay with a way back to its question. The questions themselves stand on
// "Check" (check.js), whose names this file uses.
"use strict";

let whereNow = null;       // what the program said last: {stays, all, checked, until, who, world, count, sheets}

const STATES = { checked: "checked", clear: "looks clear", open: "not clear", aside: "left for later" };
const waitsFor = (s) => s.state === "open" || s.state === "clear";
const lacksTowns = (s) => s.state === "checked" && s.code && !s.towns;

async function openCountries(year) {
  if (/^[0-9]{4}$/.test(year || "")) return openSheet(year);
  if (!whereNow) byId("page-countries").replaceChildren(panel("Countries", [], el("p", { className: "muted", role: "status" }, "Reading titles, routes and words, some seconds ...")));
  whereNow = await ask("where");
  if (!sheetYear()) drawCountries();
  return undefined;
}

const readCountries = () => {
  whereNow = null;                             // a change elsewhere may have moved a stay
  return openCountries(sheetYear());
};

function drawCountries() {
  const focus = document.activeElement?.id;
  if (!whereNow.stays.length) {
    byId("page-countries").replaceChildren(panel("Countries", [], el("p", {}, "No stream has a date yet.")));
    return;
  }
  byId("page-countries").replaceChildren(howFar(), theCount(), allStays());
  if (focus) byId(focus)?.focus();
}

const toStay = (s) => `#check/stay/${s.video}`;

// --- how far it is ------------------------------------------------------------------------------

function howFar() {
  const { all, checked, until, undated, read, stays } = whereNow, left = stays.filter(waitsFor).length, bare = stays.filter(lacksTowns);
  const line = el("div", { id: "stretch", ariaHidden: "true" }, ...stays.map((s) => {
    const b = el("span", { className: s.state, title: `${s.name || "no country"}, ${span(s.from, s.to)}: ${STATES[s.state]}`, onclick: () => { window.location.hash = toStay(s); } });
    b.style.flexGrow = Math.max(1, Math.sqrt(s.n));
    return b;
  }));
  const proven = !checked ? "Nothing is checked yet, so the site says \"for the first time\" nowhere. The oldest stay is where it begins to be certain."
    : until === "" ? "A stream without a date may be the oldest, so \"for the first time\" stands nowhere."
    : until ? `Everything before ${longDay(until)} is checked. The site says "for the first time" up to there.`
      : "Every stream is checked. The site says \"for the first time\" everywhere.";
  return panel("Countries checked", [el("span", { className: "muted small" }, `${checked.toLocaleString("en-US")} of ${plural(all, "stream")} checked, ${plural(left, "stay")} to go`)],
    line, el("p", { className: "small" }, proven),
    whereNow.sheets?.length ? el("div", { className: "row", id: "sheets" }, el("span", { className: "small" }, el("b", {}, "Quicker: "), "all clear stays of a year on one sheet"),
      ...whereNow.sheets.toReversed().map(([y, n]) => el("a", { href: `#countries/${y}`, className: "kind", ariaLabel: `The sheet of ${y}: ${plural(n, "stay")}` }, `${y} (${n})`))) : null,
    bare.length ? el("p", { className: "small", id: "bare" }, `${plural(bare.length, "stay")} ${bare.length === 1 ? "has" : "have"} a checked country, and nobody checked the towns. `, el("a", { href: "#check/town", id: "bare-first" }, "Check them")) : null,
    whereNow.bare ? el("p", { className: "small", id: "no-town" }, `${plural(whereNow.bare, "stream")} ${whereNow.bare === 1 ? "has" : "have"} no town, so what they say about hotels stays hidden: the next stay may be in the same bed. `, el("a", { href: "#check/bare" }, "Say where it was"), ". Why, says the manual: \"Hotels: what is hidden, and why\".") : null,
    whereNow.compared ? el("p", { className: "small", id: "differs" }, "Another list knows these streams, too: ", el("a", { href: "#check/differ" }, "where it says something else"), ".") : null,
    undated ? el("p", { className: "small bad" }, `${plural(undated, "stream")} ${undated === 1 ? "has" : "have"} no date and ${undated === 1 ? "stands" : "stand"} in no stay.`) : null,
    read ? null : el("p", { className: "muted small" }, "The model on this computer has read nothing yet, so these stays are rough. In the terminal: ", el("code", {}, `${desk?.command || "vodlore"} places read`)));
}

// --- the goal, the own count, and what may be missing -------------------------------------------------

const countriesOf = (n) => `${n.toLocaleString("en-US")} ${n === 1 ? "country" : "countries"}`;

function theCount() {
  const { goal, own, found, proposed, lost, broken } = whereNow.count, last = own.at(-1);
  const who = el("input", { type: "text", id: "count-who", maxLength: 40, value: kept(NAME, whereNow.who), autocomplete: "off", oninput: () => keepIt(NAME, who.value) });
  const number = (id, value, props = {}) => el("input", { type: "number", id, min: 1, max: 1000, step: 1, value: value ?? "", className: "short", ...props });
  const want = number("goal-n", goal), n = number("own-n", ""), link = el("input", { type: "text", id: "own-link", placeholder: "https://youtu.be/...?t=3600", autocomplete: "off" });
  const whole = (i) => (i.value.trim() === "" ? null : Number(i.value));
  const said = (e) => el("li", { className: "row" }, el("b", {}, countriesOf(e.n)), el("span", { className: "text muted small" }, `said on ${e.day ? longDay(e.day) : "a stream that is not in the archive"}${e.t === null ? "" : `, ${clock(e.t)}`}`),
    e.video ? el("a", { href: `#subtitles/${e.video}/${e.t}`, className: "small" }, "look") : null,
    doing("Take it away", () => countNow("own", { ref: e.ref, away: true }, "Taken away."), { ariaLabel: `Take away: ${e.n} countries` }));
  const box = panel("How many countries", [el("span", { className: "muted small" }, `${found} on the site, ${proposed} with every stay on this page`)],
    broken ? el("p", { className: "small bad" }, broken) : null,
    el("p", { className: "small" }, last ? `By the streamer's own count it was ${last.n} on ${longDay(last.day)}. ${last.n > proposed ? `So ${countriesOf(last.n - proposed)} ${last.n - proposed === 1 ? "is" : "are"} still to be found.` : found < last.n ? "This page proposes as many; each one waits for your yes." : "All of them are on the site."}`
      : "The site can show the streamer's own number beside the one that is found here. Put in the second in which it is said."),
    own.length ? el("details", { open: opened.has("own-counts"), ontoggle: (e) => { if (e.target.open) opened.add("own-counts"); else opened.delete("own-counts"); } },
      el("summary", {}, plural(own.length, "own count")), el("ul", { className: "list", id: "own-counts" }, ...own.map(said))) : null,
    el("div", { className: "row end" }, field("The goal", want, { className: "field short" }), doing("Save", () => countNow("goal", { countries: whole(want) }, "The goal is saved."), { id: "goal-save" }), el("span", { className: "gap" }),
      field("Own count", n, { className: "field short" }), field("Where it is said: a YouTube link with a time", link), doing("Add it", () => countNow("own", { countries: whole(n), link: link.value.trim() }, "The count is saved."), { id: "own-save" })),
    neverBox(whereNow.count.never),
    lost.length ? el("p", { className: "small" }, el("b", {}, "Named somewhere, and in no stay."), " Some were an hour on a trip, some were only talked about.") : null,
    lost.length ? el("label", { className: "row small" }, "Your name stands beside each answer", who) : null,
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
    doing(names ? `Was there, and in ${names}` : "Was there", () => countNow("said", { videos: [l.video], codes, who: byId("count-who").value }, `${l.name} is noted.`), { ariaLabel: `${l.name}: was there${names ? `, and in ${names}` : ""}` }),
    el("a", { href: `#check/one/${l.video}`, className: "small", ariaLabel: `${l.name}: look at the stream` }, "Look at the stream"),
    doing("Was not there", () => countNow("nobody", { code: l.code }, `${l.name} is not asked again.`, () => ask("nobody", { code: l.code, aside: false })), { ariaLabel: `${l.name}: was not there` })));
  return row;
}

// Writes, and draws the page again where it is. `back`: how it is taken back when no file changed.
async function countNow(name, asked, text, back) {
  const said = await ask(name, asked);
  const again = (list) => { whereNow = list; drawCountries(); };
  const undo = back ? async () => again(await back()) : said.saved && (async () => {
    const state = await ask("undo", { ids: [said.saved] });
    again(await ask("where"));
    keep(state);
  });
  again(said.stays ? said : await ask("where"));
  tell(said.note || text, Boolean(said.note), undo);
  keep(await ask("state"));
}

// --- all of them ----------------------------------------------------------------------------------------

function allStays() {
  const years = [...new Set(whereNow.stays.map((s) => s.from.slice(0, 4)))];
  return panel("All stays", [], ...years.map((y) => {
    const list = whereNow.stays.filter((s) => s.from.startsWith(y)), left = list.filter(waitsFor).length, key = `stays-${y}`;
    return el("details", { open: opened.has(key), ontoggle: (e) => { if (e.target.open) opened.add(key); else opened.delete(key); } },
      el("summary", {}, `${y}: ${plural(list.length, "stay")}, ${left ? `${left} to go` : "none to go"}`),
      el("ul", { className: "list" }, ...list.map((s) => el("li", { className: "row" }, el("span", { className: `sign ${s.state}`, ariaHidden: "true" }),
        el("a", { href: toStay(s), className: "text" }, s.name || "In no country"), el("span", { className: "muted small" }, `${span(s.from, s.to)}, ${plural(s.n, "stream")}, ${STATES[s.state]}`)))));
  }));
}

