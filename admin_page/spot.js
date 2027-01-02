// Where a stream was (D-280): its countries, from when on it was in each of them, and its towns with what speaks for
// each. The page of a stream shows this form open, "Check" shows it after "Change". Both can be in the document at once,
// so each has its own `pre` in front of its ids.
"use strict";

let world = [];            // [[code, name], ...] of all countries, from the page that was opened first
let undoLast = null;       // takes the last answer back, wherever it was given

const AFAR = 200;          // km from where the streamer was before: worth a second look
const GUESSES = 4;         // towns of a country that are only proposed
// Why a town that is taken along is on no page.
const SHUT = { word: "not on the site: its name has a blocked word", place: "not on the site: it lies in a private place" };

const nameOf = (code) => world.find(([c]) => c === code)?.[1] || code;
const inWords = (names) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`);
const secondOf = (t) => (typeof t === "number" ? t : seconds(t) ?? 0);
const partsText = (parts) => parts.map(([t, code], i) => (i ? `then ${nameOf(code)}` : parts.length > 1 && parts[1][0] !== null ? `${nameOf(code)} until ${clock(secondOf(parts[1][0]))}` : nameOf(code))).join(", ");
const townsOut = (some, videos) => some.map((t) => ({ code: t.code, name: t.name, at: t.at, videos: t.videos.filter((v) => videos.includes(v)) })).filter((t) => t.videos.length);

const landRow = (code, from = "") => ({ code, name: code ? nameOf(code) : "", from, airport: false, towns: [] });

// A form for the streams of one question. `act`: {redraw(), save(), play(video, second)}.
function makeSpot(pre, q, rows, towns, act) {
  const spot = { pre, q, rows, picked: new Set(q.streams.map((s) => s.video)), asked: new Set(), ...act };
  for (const t of towns) {
    rows.find((r) => r.code === t.code)?.towns.push({ ...t, on: t.noted || t.sure });
    spot.asked.add(t.code);
  }
  return spot;
}

// What one stream has, as rows: a country for each part of the day, and the airports.
const rowsOfOne = (q) => [...q.parts.map(([t, code]) => ({ ...landRow(code, t ? clock(t) : ""), guess: q.guess })), ...q.airports.map((c) => ({ ...landRow(c), airport: true }))];

const videosIn = (spot) => spot.q.streams.map((s) => s.video).filter((v) => spot.picked.has(v));
const heldIn = (spot) => JSON.stringify(spot.rows.map((r) => [r.code, r.typed?.trim() || "", r.from.trim(), r.airport, r.town?.trim() || "", r.towns.filter((t) => t.on).map((t) => [t.name, ...t.at])]));

// What titles, chapters and the file say about towns of a country that was only now picked.
async function townsFor(spot, r) {
  const { code } = r;
  if (spot.asked.has(code)) return;
  spot.asked.add(code);
  const said = await ask("towns", { videos: spot.q.streams.map((s) => s.video), code });
  if (r.code !== code || !spot.rows.includes(r)) return;
  r.towns = [...said.towns.map((t) => ({ ...t, on: t.noted || t.sure })), ...r.towns.filter((t) => !said.towns.some((s) => s.name === t.name && s.at.join() === t.at.join()))];
  drawSpotRows(spot);
}

// --- drawing it ----------------------------------------------------------------------------------

// A press on "Save" first ends the typing in a field, and the new rows would push the button away from under the mouse,
// so that it got no click. So they wait until the mouse is up; with the key Tab until the next field has the cursor.
let pressing = false;
document.addEventListener("pointerdown", () => { pressing = true; }, true);
for (const over of ["pointerup", "pointercancel"]) document.addEventListener(over, () => { pressing = false; }, true);
const afterPress = (act) => (pressing ? document.addEventListener("pointerup", () => setTimeout(act), { once: true }) : setTimeout(act));

// The countries anew. The button that saves stays as it is: a press on it takes the name that was typed, and a
// button that is replaced meanwhile gets no click.
function drawSpotRows(spot) {
  const box = byId(`${spot.pre}change-rows`);
  if (!box || (box.spot && box.spot !== spot)) return;          // it was closed, or another stream is shown by now
  box.spot = spot;
  const { pre, rows } = spot, n = videosIn(spot).length, stays = rows.filter((r) => !r.airport), names = [...new Map(stays.filter((r) => r.code).map((r) => [r.code, r])).values()], focus = document.activeElement?.id;
  box.replaceChildren(...rows.map((r, i) => spotRow(spot, r, i, n === 1 ? stays.indexOf(r) : -1)), rows.length ? "" : el("p", { className: "muted" }, "No country: at sea, or in the air."));
  byId(`${pre}change-only`).replaceChildren(...(names.length > 1 ? names.map((r) => doing(`Only ${r.name}`, () => { spot.rows = [{ ...r, from: "" }, ...rows.filter((x) => x.airport)]; return spot.save(); }, { className: "link" })) : []));
  if (focus) byId(focus)?.focus();
  spot.label?.();
}

// `k`: the how-manieth country of one stream it is, -1 when the answer is for several streams.
function spotRow(spot, r, i, k) {
  const { pre } = spot, name = r.name || "The next country", anew = () => drawSpotRows(spot);
  const land = el("input", { type: "text", id: `${pre}land-${i}`, placeholder: "country", ariaLabel: "Country", autocomplete: "off", value: r.typed || "", oninput: () => { r.typed = land.value; spot.label?.(); },
    onchange: () => { if (takeLand(r)) afterPress(() => { anew(); townsFor(spot, r).catch((e) => tell(e.message, true)); }); } });
  land.setAttribute("list", `${pre}countries`);
  const from = el("input", { type: "text", id: `${pre}from-${i}`, className: "time", value: r.from, placeholder: "h:mm:ss", ariaLabel: `${name}, from when on`, autocomplete: "off", oninput: () => { r.from = from.value; spot.label?.(); } });
  const airport = el("input", { type: "checkbox", id: `${pre}airport-${i}`, checked: r.airport, onchange: () => { r.airport = airport.checked; anew(); } });
  return el("div", { className: "change-row" }, r.airport ? el("span", { className: "square", ariaHidden: "true" }) : square(Math.max(0, k)), r.code ? el("b", {}, r.name) : land,
    r.airport || k < 0 || (k === 0 && spot.rows.filter((x) => !x.airport).length < 2) ? null : el("span", { className: "when" }, el("span", { className: "muted" }, "from "), k ? from : "the start"),
    el("span", { className: "gap" }), el("label", { className: "small" }, airport, "only an airport"),
    button("\u00d7", () => { spot.rows.splice(i, 1); anew(); byId(`${pre}change-save`)?.focus(); }, { className: "link", ariaLabel: `Take ${r.name || "this country"} away` }),
    r.guess && r.code ? el("p", { className: "small muted guessed" }, "Nobody said so yet: the streams around it were there, or its words say so.") : null,
    r.airport || !r.code ? null : townList(spot, r, i));
}

// The towns of a country: those that go on the site, then those that are only proposed, then a field for another one.
function townList(spot, r, i) {
  const { pre } = spot, anew = () => drawSpotRows(spot), again = () => byId(`${pre}town-${i}`)?.focus();
  const town = el("input", { type: "text", id: `${pre}town-${i}`, placeholder: "another town", ariaLabel: `Another town in ${r.name}`, autocomplete: "off", value: r.town || "", oninput: () => { r.town = town.value; spot.label?.(); } });
  town.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); takeTown(spot, r).then(() => { anew(); again(); }, (err) => tell(err.message, true)); } });
  const off = (t) => { t.on = false; t.gone = true; };
  const other = (t) => (t.same || []).map((s) => button(inhabitants(s), () => { off(t); addTown(spot, r, { ...s, code: r.code }); anew(); again(); }, { className: "maybe" }));
  return el("ul", { className: "towns" },
    ...r.towns.filter((t) => t.on).map((t) => el("li", {}, el("span", { className: "chip" }, t.name, button("\u00d7", () => { off(t); anew(); again(); }, { ariaLabel: `Take ${t.name} out` })), why(spot, t),
      t.same ? el("div", { className: "row others" }, el("span", { className: "small" }, `Or the ${t.name} with `), ...other(t)) : null)),
    ...r.towns.filter((t) => !t.on && !t.gone).slice(0, GUESSES).map((t) => el("li", {}, button(`+ ${t.name}`, () => { t.on = true; anew(); again(); }, { className: "maybe", ariaLabel: `Add ${t.name}, a guess` }), why(spot, t))),
    el("li", {}, town, r.meant ? el("div", { className: "row others" }, el("span", { className: "small" }, "Which one? "), ...r.meant.map((t) => button(`${t.name}, ${inhabitants(t)}`, () => { addTown(spot, r, t); anew(); again(); }, { className: "maybe" }))) : null));
}

const inhabitants = (t) => `${t.people.toLocaleString("en-US")} people${t.km === undefined ? "" : `, ${t.km.toLocaleString("en-US")} km away`}`;

const NEAR_WHAT = { map: "the places on the trip's map", 0: "the other stream of that day", "-1": "the day before", 1: "the day after" };
const nearWhat = (of) => NEAR_WHAT[of] || `${Math.abs(of)} days ${of < 0 ? "before" : "after"}`;

// Why a town stands here, always as text, and how far it is from where the streamer was before.
function why(spot, t) {
  const at = (w) => button([icon(PLAY, true), clock(w.t)], () => spot.play(w.video, w.t), { className: "link", ariaLabel: `Play it at ${clock(w.t)}` });
  const says = { list: () => ["VODFrogs says so"], hand: (w) => [w.who ? `${w.who} said so, ${shortDay(w.day)}` : "noted by hand"], title: () => ["in the title"],
    chapter: (w) => [`a chapter: "${w.text}" `, at(w)], said: (w) => [w.n === 1 ? "said once " : `said ${w.n.toLocaleString("en-US")} times, first `, at(w)] };
  const parts = (t.why || []).map((w) => says[w.by](w));
  if (t.shut) parts.unshift([SHUT[t.shut]]);
  if (t.far) parts.push([el("span", { className: t.far.km > AFAR ? "afar" : "" }, t.far.km ? `${t.far.km.toLocaleString("en-US")} km from ${nearWhat(t.far.of)}` : `where ${nearWhat(t.far.of)} was`)]);
  if (t.jump) parts.unshift([el("strong", { className: "afar" }, `${t.jump.toLocaleString("en-US")} km there and back within a few days. Is it the right place, or a street, a park, a hotel of that name?`)]);
  if (!parts.length) parts.push(["you added it"]);
  return el("ul", { className: "reasons small" }, ...parts.map((p) => el("li", {}, ...p)));
}

// --- what was typed ------------------------------------------------------------------------------

// The name of a country that was typed; false when it is none.
function takeLand(r) {
  const text = (r.typed || "").trim(), found = world.find(([, name]) => name.toLowerCase() === text.toLowerCase());
  if (!found) {
    if (text) tell(`"${text}" is not in the list of countries.`, true);
    return false;
  }
  tell("");
  [r.code, r.name] = found;
  r.guess = false;
  r.typed = "";
  return true;
}

function addTown(spot, r, t) {
  const same = r.towns.find((o) => o.name === t.name && o.at.join() === t.at.join()), videos = videosIn(spot);
  if (same) Object.assign(same, { on: true, gone: false, videos: [...new Set([...same.videos, ...videos])] });
  else r.towns.push({ ...t, videos, on: true });
  r.town = "";
  r.meant = null;
}

async function takeTown(spot, r) {
  if (!r.town?.trim()) return true;
  const { meant } = await ask("towns", { videos: videosIn(spot), code: r.code, name: r.town });
  tell("");
  if (meant.length > 1) {
    r.meant = meant;
    return false;
  }
  addTown(spot, r, meant[0]);
  return true;
}

// {body, text}: what "said" is asked to write, and how it is told; undefined while something has to be picked first. What
// was typed and not taken yet counts too: nobody has to press Enter first.
async function spotAnswer(spot) {
  const videos = videosIn(spot), { pre } = spot;
  spot.rows = spot.rows.filter((r) => r.code || r.typed?.trim());
  for (const r of spot.rows) {
    if (!r.code && !takeLand(r)) return byId(`${pre}land-${spot.rows.indexOf(r)}`)?.focus();
    if (!(await takeTown(spot, r))) {
      drawSpotRows(spot);
      return tell(`"${r.town}" can be several towns. Pick one.`, true);
    }
  }
  const stays = spot.rows.filter((r) => !r.airport), away = spot.rows.filter((r) => r.airport).map((r) => [r.code, true]), one = videos.length === 1 && stays.length;
  const parts = stays.map((r, i) => [i ? r.from.trim() || null : 0, r.code]), towns = stays.flatMap((r, i) => (stays.findIndex((x) => x.code === r.code) === i ? r.towns.filter((t) => t.on) : []));
  return { body: { videos, codes: one ? away : [...stays.map((r) => [r.code, false]), ...away], towns: townsOut(towns, videos), ...(one ? { parts } : {}) },
    text: one ? `${partsText(parts)}.` : `${inWords(stays.map((r) => r.name)) || "No country"}: ${plural(videos.length, "stream")}.` };
}

// The second that plays is where the next country begins.
function borderIn(spot, t) {
  const rows = spot.rows.filter((r) => !r.airport), r = rows.slice(1).find((x) => !x.from) || rows[1];
  if (r) r.from = clock(t);
  else spot.rows.push(landRow("", clock(t)));
}

// --- the last answer, taken back from either page ----------------------------------------------------

// What `tell` and the button "Undo" both do; it works once.
function canUndo(back) {
  undoLast = async () => {
    undoLast = null;
    await back();
  };
  return undoLast;
}

const undoButton = (id) => bigButton("Undo", "U", async () => { await undoLast?.(); tell("Taken back."); }, { id, disabled: !undoLast });
