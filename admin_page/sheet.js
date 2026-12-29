// The sheet of a year (T-132, D-168): all stays that look clear, one row each. A person takes the tick
// away where it is wrong, or picks another country, and one press answers the rest. Each row is a
// change of its own, so one can be taken back alone. Loaded after where.js, whose names it uses.
"use strict";

let sheet = null;          // {year, titles, rows: [{video, videos, code, name, towns, on, ...}], done: [{id, name, from, to}]}

const sheetYear = () => /^#where\/([0-9]{4})$/.exec(window.location.hash)?.[1];

async function openSheet(year) {
  stay = null;               // the keys of a single stay do nothing here
  if (sheet?.year !== year) {
    sheet = { year, titles: 3, rows: [], done: [] };
    byId("page-where").replaceChildren(panel(`The clear stays of ${year}`, [], el("p", { className: "muted", role: "status" }, "Reading titles, chapters and towns, some seconds ...")));
  }
  whereNow = whereNow || await ask("where");
  await readSheet();
}

// What somebody took away or changed on a row stays, also when the rows are read again.
async function readSheet() {
  const { year, rows } = sheet, said = await ask(`sheet/${year}`), old = new Map(rows.map((r) => [r.videos.join(), r]));
  if (sheetYear() !== year) return;
  sheet.titles = said.titles;
  sheet.rows = said.rows.map((r) => old.get(r.videos.join()) || { ...r, on: true, was: r.code, towns: r.towns.map((t) => ({ ...t, on: t.noted || t.sure })) });
  drawSheet();
}

function drawSheet() {
  const focus = document.activeElement?.id, { year, rows, done } = sheet;
  const open = whereNow.stays.filter((s) => s.from.startsWith(year) && (s.state === "open" || s.state === "aside"));
  const all = el("input", { type: "checkbox", id: "sheet-all", onchange: () => { for (const r of rows) r.on = all.checked; drawSheet(); } });
  const who = el("input", { type: "text", id: "sheet-who", maxLength: 40, value: kept(NAME, whereNow.who), autocomplete: "off", oninput: () => keepIt(NAME, who.value) });
  byId("page-where").replaceChildren(
    panel(`The clear stays of ${year}`, [el("a", { href: "#where", className: "small" }, "One stay after the other")],
      el("p", { className: "small" }, rows.length ? "In each of these nothing speaks for another country. Take the tick away where one is wrong, or write another country. Towns without a tick are guesses. Then one press confirms all that have a tick."
        : done.length ? `That was all of them for ${year}.` : `No clear stay of ${year} waits for you.`),
      rows.length ? el("label", { className: "tick-all" }, all, "All of them") : null,
      el("datalist", { id: "countries" }, ...whereNow.world.map(([, name]) => el("option", { value: name }))),
      rows.length ? el("ul", { className: "list", id: "sheet-rows" }, ...rows.map(sheetRow)) : null),
    ...(rows.length ? [el("div", { className: "panel", id: "sheet-put" }, el("div", { className: "row" }, el("span", { id: "sheet-count", className: "text", role: "status" }),
      el("label", { className: "row small" }, "Your name", who), doing("These are right", confirmSheet, { className: "go", id: "sheet-right" })))] : []),
    ...(done.length ? [sheetDone()] : []),
    ...(open.length ? [panel(`Not clear in ${year}`, [], el("p", { className: "muted small" }, "These need a closer look, one by one."),
      el("ul", { className: "list" }, ...open.map((s) => el("li", { className: "row" }, el("span", { className: `sign ${s.state}`, ariaHidden: "true" }), el("a", { href: `#where/${s.video}`, className: "text" }, s.name || "In no country"),
        el("span", { className: "muted small" }, `${span(s.from, s.to)}, ${plural(s.n, "stream")}, ${STATES[s.state]}`)))))] : []));
  countSheet();
  if (focus) byId(focus)?.focus();
}

function countSheet() {
  const on = sheet.rows.filter((r) => r.on), all = byId("sheet-all"), n = on.reduce((sum, r) => sum + r.n, 0);
  if (!all) return;
  all.checked = on.length === sheet.rows.length;
  all.indeterminate = on.length > 0 && !all.checked;
  byId("sheet-count").textContent = `${on.length} of ${plural(sheet.rows.length, "stay")}, ${plural(n, "stream")}`;
  byId("sheet-right").disabled = !on.length;
}

function sheetRow(r) {
  const when = span(r.from, r.to), row = el("li", { className: r.on ? "" : "outside", id: `row-${r.video}` });
  const again = () => { row.replaceWith(sheetRow(r)); countSheet(); };
  const tick = el("input", { type: "checkbox", id: `on-${r.video}`, checked: r.on, ariaLabel: `${r.name}, ${when}: right`, onchange: () => { r.on = tick.checked; row.classList.toggle("outside", !r.on); countSheet(); } });
  const title = (s) => el("li", {}, el("span", { className: "muted" }, `${shortDay(s.date)}: `), s.title || s.video);
  const few = r.streams.length <= sheet.titles ? r.streams : Array.from({ length: sheet.titles }, (_, i) => r.streams[Math.floor((i * (r.streams.length - 1)) / (sheet.titles - 1))]);
  const land = el("input", { type: "text", id: `land-${r.video}`, value: r.name, ariaLabel: `The country, ${when}`, autocomplete: "off", onchange: () => pickLand(r, land, again) });
  land.setAttribute("list", "countries");
  row.append(tick, r.pic ? el("img", { src: `pictures/${r.pic}.jpg`, alt: "", loading: "lazy" }) : el("span", { className: "no-picture" }),
    el("div", { className: "about" },
      el("div", { className: "row" }, land, el("b", {}, when), el("span", { className: "muted small" }, `${plural(r.n, "stream")}${r.state === "checked" ? "; the country is checked, the towns are not" : r.code === r.was ? `, ${r.says} of them ${r.says === 1 ? "names" : "name"} it` : ""}`),
        el("a", { href: `#where/${r.video}`, className: "small push", ariaLabel: `Look closer: ${r.name}, ${when}` }, "Look closer")),
      el("ul", { className: "titles small" }, ...few.map(title)),
      r.streams.length > few.length ? el("details", { className: "small", ontoggle: (e) => { if (e.target.open && e.target.children.length === 1) e.target.append(el("ul", { className: "titles" }, ...r.streams.map(title))); } }, el("summary", {}, `All ${r.streams.length} titles`)) : null,
      r.towns.length ? el("div", { className: "row towns", role: "group", ariaLabel: `Towns, ${r.name}, ${when}` }, ...r.towns.map((t, i) => {
        const on = el("input", { type: "checkbox", id: `t${i}-${r.video}`, checked: t.on, onchange: () => { t.on = on.checked; } });
        return el("label", { className: "kind", title: t.line ? `"${t.line.text}"` : "noted" }, on, t.name, t.shut ? el("span", { className: "muted" }, ` (${SHUT[t.shut]})`) : null);
      })) : el("span", { className: "muted small" }, "No title and no chapter names a town.")));
  return row;
}

// Another country has other towns. A name that is in no list leaves the row as it was.
async function pickLand(r, land, again) {
  const found = whereNow.world.find(([, name]) => name.toLowerCase() === land.value.trim().toLowerCase());
  if (!found) {
    tell(`"${land.value.trim()}" is not in the list of countries.`, true);
    land.setAttribute("aria-invalid", "true");
    return;
  }
  tell("");
  land.removeAttribute("aria-invalid");
  if (found[0] === r.code) return;
  [r.code, r.name] = found;
  r.on = true;
  r.towns = [];
  again();
  try {
    const said = await ask("towns", { videos: r.videos, code: r.code });
    if (r.code !== found[0]) return;
    r.towns = said.towns.map((t) => ({ ...t, on: t.noted || t.sure }));
    byId(`row-${r.video}`)?.replaceWith(sheetRow(r));
  } catch (e) {
    if (!(e instanceof Refused)) throw e;
    tell(e.message, true);
  }
}

async function confirmSheet() {
  const { year } = sheet, wrong = document.querySelector("#sheet-rows [aria-invalid]");
  if (wrong) {
    wrong.focus();
    return tell(`"${wrong.value.trim()}" is not in the list of countries.`, true);
  }
  const rows = sheet.rows.filter((r) => r.on);
  const said = await ask("rights", { who: byId("sheet-who").value, rows: rows.map((r) => ({ videos: r.videos, codes: [[r.code, false]],
    towns: r.towns.filter((t) => t.on).map((t) => ({ code: t.code, name: t.name, at: t.at, videos: t.videos })) })) });
  whereNow = said;
  sheet.done = [...rows.map((r, i) => ({ id: said.each[i], name: r.name, from: r.from, to: r.to })).filter((d) => d.id), ...sheet.done];
  await readSheet();
  tell(said.note || `${plural(rows.length, "stay")} of ${year} confirmed.`, Boolean(said.note), said.saved?.length ? () => backFrom(said.saved) : undefined);
  keep(await ask("state"));
  return undefined;
}

async function backFrom(ids) {
  const state = await ask("undo", { ids });
  sheet.done = sheet.done.filter((d) => !ids.includes(d.id));
  whereNow = await ask("where");
  await readSheet();
  keep(state);
}

function sheetDone() {
  const { done } = sheet;
  return panel("Confirmed just now", [el("span", { className: "muted small" }, "Not on the site yet: \"Waiting\", then \"Put them on the site\".")],
    el("ul", { className: "list", id: "sheet-done" }, ...done.map((d) => el("li", { className: "row" }, el("span", { className: "text" }, el("b", {}, d.name), el("span", { className: "muted small" }, span(d.from, d.to))),
      doing("Take it back", () => backFrom([d.id]), { ariaLabel: `Take it back: ${d.name}, ${span(d.from, d.to)}` })))));
}

