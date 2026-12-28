// The year (T-095, D-144): its moments, chosen month by month from what the program proposes, the
// words that stand on its page, and what is still missing. Each press has its Undo.
"use strict";

let year = null;           // what the program said last: {years, year, months, words, missing}
let month = null;          // {month, list, of, found}: the proposals of the month that is open, null while they are read
let opening = null;        // the month that is open, "03"

const ENOUGH = 20;         // moments of a year that make a show

const monthName = (m, how) => new Date(`2001-${m}-15T12:00`).toLocaleDateString("en-GB", { month: how });
const chosenOf = (y) => y.months.reduce((sum, m) => sum + m.chosen.length, 0);

async function openYear(which) {
  if (!year) byId("page-year").replaceChildren(panel("The year", [], el("p", { className: "muted", role: "status" }, "Reading the year, some seconds ...")));
  const [said, state] = await Promise.all([ask(`year?${new URLSearchParams(which || year?.year ? { y: which || year.year } : {})}`), ask("state")]);
  keep(state);
  if (desk.job.runs) watch();
  if (said.year !== year?.year) opening = month = null;
  year = said;
  if (!year.years.length) {
    byId("page-year").replaceChildren(panel("The year", [], el("p", {}, "No stream has a date yet.")));
    return undefined;
  }
  opening ||= (year.months.find((m) => m.streams && !m.chosen.length) || year.months.findLast((m) => m.streams)).month;
  drawYear();
  return readMonth(opening);
}

const readYear = () => openYear(year?.year);

// One month is read when it is opened: about a second for thirty streams.
async function readMonth(m) {
  opening = m;
  month = null;
  drawYear();
  const said = await ask(`month?${new URLSearchParams({ m: `${year.year}-${m}` })}`);
  if (opening !== m || said.month.slice(0, 4) !== year.year) return;      // another one was opened meanwhile
  month = said;
  drawYear();
}

function drawYear() {
  const focus = document.activeElement?.id, n = chosenOf(year);
  const pick = el("select", { id: "year-pick", ariaLabel: "Year", onchange: () => { window.location.hash = `#year/${pick.value}`; } },
    ...year.years.map((y) => el("option", { value: y, selected: y === year.year }, y)));
  byId("page-year").replaceChildren(el("div", { id: "year-pending" }),
    panel(`What the page of ${year.year} tells`, [pick], el("p", { className: "small" },
      n ? `${plural(n, "moment")} chosen. ${n < ENOUGH ? `About ${ENOUGH} make a good show.` : "That is enough for a show."}` : `No moment is chosen yet, so the page has numbers only. About ${ENOUGH} make a good show.`)),
    momentsPanel(), el("div", { className: "columns" }, el("div", { className: "wide" }, wordsPanel()), el("div", { className: "side" }, missingPanel())));
  drawPending();
  if (focus) byId(focus)?.focus();
}

const readPending = async () => keep(await ask("state"));

// --- moments ---------------------------------------------------------------------------------

function momentsPanel() {
  const m = year.months.find((x) => x.month === opening);
  return panel("Moments", [],
    el("div", { className: "row", id: "months", role: "group", ariaLabel: "Months, each with its number of chosen moments" }, ...year.months.map((x) => button(
      [monthName(x.month, "short"), " ", el("b", {}, String(x.chosen.length))], pressMonth(x.month),
      { id: `month-${x.month}`, ariaPressed: String(x.month === opening), disabled: !x.streams }))),
    el("h3", {}, `${monthName(opening, "long")}, ${plural(m.streams, "stream")}`),
    m.chosen.length ? el("ul", { className: "list", id: "year-chosen" }, ...m.chosen.map((c) => el("li", { className: "row" },
      el("div", { className: "text" }, el("b", {}, c.name), el("span", { className: "muted small" }, `${c.title || c.video}, ${longDay(c.date)}, ${clock(c.t)}`)),
      el("a", { href: `#streams/${c.video}`, className: "small", ariaLabel: `Change it: ${c.name}` }, "Change it")))) : null,
    proposals());
}

const pressMonth = (m) => async () => {
  try {
    tell("");
    await readMonth(m);
  } catch (e) {
    if (!(e instanceof Refused)) throw e;
    tell(e.message, true);
  }
};

function proposals() {
  if (!month) return el("p", { className: "muted small", role: "status" }, "Looking for unusual and loud minutes, a second or two ...");
  if (!month.list.length) {
    return el("p", { className: "muted small", role: "status" }, month.found ? "Every proposal of this month has its answer."
      : "Nothing to propose. Proposals come from the names of chapters, and the streams of this month have none that is unusual. Open a stream on the page Streams to choose a moment by hand.");
  }
  return el("div", {}, el("p", { className: "muted small" }, `Proposed: ${month.list.length} of ${month.of}. Give it a name of your own, then keep it. Nothing is on the site before you put it there.`),
    el("ul", { className: "list", id: "year-proposed" }, ...month.list.map((p) => proposal(p, answerTo(p)))));
}

const answerTo = (p) => async (keep, title) => {
  took(await ask("pick", { video: p.video, chapter: p.chapter, t: p.t, title, keep }));
  if (keep) tell(`Kept: ${title}.`, false, year.saved);
  else tell(`No to "${title || p.name}".`, false, async () => { took(await ask("pick", { video: p.video, chapter: p.chapter, again: true })); });
  (document.querySelector("#year-proposed .play") || byId(`month-${opening}`)).focus();
  await readPending();
};

function took(said) {
  const { proposed, ...rest } = said;
  year = rest;
  if (proposed.month.slice(5) === opening) month = proposed;
  drawYear();
}

// --- words -------------------------------------------------------------------------------------

function wordsPanel() {
  const put = (word, on) => async () => {
    const said = await ask("word", { year: year.year, word, on });
    year = said;
    drawYear();
    tell(said.note || (on ? `"${word}" is on the page of ${year.year}.` : `"${word}" is off the page.`), Boolean(said.note), said.saved);
    await readPending();
  };
  const own = el("input", { type: "text", id: "year-word", maxLength: 60, ariaLabel: "Another word", placeholder: "another word", autocomplete: "off" });
  return panel(`Words of ${year.year}`, [], el("p", { className: "muted small" }, "Said often, and far more often than in other years. Press those that belong on the page. The program can not tell a place from a person: leave out the names of people."),
    year.words.length ? el("div", { className: "row", id: "year-words" }, ...year.words.map((w) => doing([w.word, w.times ? el("span", { className: "small" }, ` ${w.times.toLocaleString("en-US")} times, ${w.ratio ? `${w.ratio} times as often` : "only in this year"}`) : ""],
      put(w.word, !w.on), { ariaPressed: String(w.on), id: `word-${w.word}` }))) : el("p", { className: "muted" }, "None is unusual enough."),
    el("form", { className: "row", onsubmit: (e) => e.preventDefault() }, own, doing("Put it on the page", async () => put(own.value, true)(), { type: "submit" })));
}

// --- what is missing ------------------------------------------------------------------------------

const MISSING = {
  named: (m) => [`${plural(m.n, "title")} ${m.n === 1 ? "names" : "name"} a country that nobody confirmed`, "Read them, then confirm the right ones in the terminal."],
  nowhere: (m) => [`${plural(m.n, "stream")} ${m.n === 1 ? "has" : "have"} no country`, `${m.since ? `The last one with a country is of ${longDay(m.since)}. ` : ""}Streams at home may stay so.`],
  silent: (m) => [`${plural(m.n, "stream")} ${m.n === 1 ? "has" : "have"} no words`, "Their hours count, what was said in them does not."],
  newest: (m) => [`The newest stream is of ${longDay(m.date)}`, "Later ones are not loaded yet."],
};

function missingPanel() {
  return panel("What is missing", [], el("ul", { className: "list", id: "missing" }, ...year.missing.map((m) => {
    const [head, text] = MISSING[m.key](m);
    const li = el("li", {}, el("div", { className: "text" }, el("b", {}, head), el("span", { className: "muted small" }, `${text} `), el("code", { className: "small" }, m.command)));
    if (m.list) {
      li.append(el("details", {}, el("summary", { className: "small" }, "Look at them"), el("ul", { className: "list inner" }, ...m.list.map((x) => el("li", {},
        el("div", { className: "text" }, el("span", {}, x.title || x.video), el("span", { className: "muted small" }, `${longDay(x.date)}: ${x.text}`)))))));
    }
    return li;
  })));
}
