// The one box for everything that can be asked (D-272). Who types "jap" is offered Japan below the box, beside what the
// page finds for the text itself; what is picked stays in the box and is taken off alone. Every name is a set of
// streams, and a stream is shown when all that was picked have it. Nothing here asks the server while somebody types.
"use strict";

const FITS = 8, FITS_MORE = 40;       // names below the box at first, and with each press on "more"
const FIND_KINDS = [["who", word("Streamer"), "people"], ["p", word("Country"), "globe"], ["t", word("Town"), "flag"], ["c", word("Trip"), "route"],
  ["y", word("Year"), "calendar"], ["l", word("Language"), "speech"]];

// `form` holds `field`; `row` is the box below them, and `door` the button that opens it on a phone. `params`: the address,
// whose words are an API: y (a year, 2024-03 or a day), w (a week of the calendar, 2024-9), c, p, t (a town: its country, a dash, its name), l,
// and who, which may stand there several times. `onPick` is told of every change.
function mountFind({ form, field, row, door, params, videos, collections, places, people, onPick }) {
  const known = [], picked = [];
  let kind = null, most = FITS;          // the kind whose names are listed, and how many of them
  let looking = true;                    // the kinds stand there, also beside a text; while somebody types, what fits it does

  // --- the names, each with its streams ---
  const add = (of, value, name, ids, also = []) => {
    if (ids.length) known.push({ kind: of, value, name, ids: new Set(ids), names: [...new Set([name, ...also].map(fold))] });
  };
  const by = { y: new Map(), c: new Map(), l: new Map() }, put = (of, key, id) => by[of].set(key, [...(by[of].get(key) || []), id]);
  const dated = Object.entries(videos).map(([id, v]) => [Number(id), v]);
  const years = new Map(yearsDesc(videos).map((y) => [y, []]));
  for (const [id, v] of dated) {
    years.get(yearOf(v)).push(id);
    for (const c of v.cols || []) put("c", c, id);
    if (v.lang) put("l", v.lang, id);
  }
  const country = countryNamer(), lang = langNamer(), land = new Map();
  for (const p of people || []) add("who", p.name, p.name, p.on, p.aka);
  for (const [code, name, , , on, way] of (places && places.countries) || []) {
    land.set(code, country(code, name));
    add("p", code, land.get(code), [...on, ...way], [name]);
  }
  const towns = new Map();                     // the same town may stand there with several places in it
  for (const [code, town, , , on] of (places && places.towns) || []) towns.set(`${code}-${town}`, [town, [...((towns.get(`${code}-${town}`) || [])[1] || []), ...on]]);
  for (const [at, [town, on]] of towns) add("t", at, town, on);
  for (const [id, c] of Object.entries(collections)) add("c", c.slug, c.title, by.c.get(Number(id)) || []);
  for (const [y, ids] of years) add("y", y, yearName(y), ids);
  if (by.l.size > 1) for (const [code, ids] of by.l) add("l", code, lang(code), ids, [code]);
  const kinds = FIND_KINDS.filter(([k]) => known.some((e) => e.kind === k));
  const trips = Object.values(collections).some((c) => c.kind === "trip");       // as the tab says it
  const kindName = (k) => (k === "c" && !trips ? say("Series") : say(FIND_KINDS.find(([one]) => one === k)[1]));

  // What the address asks for; a name that nobody has any more is a name without streams, and it can be taken off.
  function named(of, value) {
    const e = known.find((one) => one.kind === of && one.value === value);
    if (e) return e;
    const some = (name, is) => ({ kind: of, value, name, names: [], ids: new Set(dated.filter(([, v]) => is(v)).map(([id]) => id)) });
    if (of === "y" && /^\d{4}-\d\d(-\d\d)?$/.test(value)) {
      const day = value.length > 7;
      return some(dayWords(day ? value : `${value}-01`, { day: day ? "numeric" : undefined, month: "long", year: "numeric" }), (v) => videoMatches(v, value, null, null));
    }
    if (of === "w") return some(say("week from {day}", { day: longDay(weekStart(...value.split("-").map(Number))) }), (v) => v.date && `${yearOf(v)}-${weekOf(v.date)}` === value);
    return some(value, () => false);
  }
  const place = (of) => (of === "w" ? "y" : of);           // a week and a year are both a time: one takes the place of the other
  function take(of, value) {
    if (of !== "who") for (const old of picked.filter((e) => place(e.kind) === place(of))) picked.splice(picked.indexOf(old), 1);
    if (value && !picked.some((e) => e.kind === of && e.value === value)) picked.push(named(of, value));
  }
  for (const of of ["who", "p", "t", "c", "y", "l"]) for (const value of params.getAll(of)) take(of, value);
  if (/^\d{4}-\d{1,2}$/.test(params.get("w") || "")) take("w", params.get("w"));

  // `but`: a kind that is left out, for the bars that count every year.
  const passes = (id, but = null) => picked.every((e) => place(e.kind) === but || e.ids.has(Number(id)));

  // --- what fits the text ---
  // Its longest end that begins a name: "good morning jap" offers Japan, and the pick leaves "good morning".
  function fitting(text) {
    for (const { index: from } of text.matchAll(/\S+/g)) {
      let end = fold(text.slice(from)).trim();
      const only = end.startsWith("@");                    // "@" lists the streamers
      if (only) end = end.slice(1);
      if (!only && end.length < 2 && /[\p{Script=Latin}\d]/u.test(end)) continue;
      const rank = (name) => (name === end ? 0 : name.startsWith(end) ? 1 : ` ${name}`.includes(` ${end}`) ? 2 : !from && end.length > 2 && name.includes(end) ? 3 : 9);
      const found = counted(known.filter((e) => !only || e.kind === "who")).map((e) => ({ ...e, at: Math.min(...e.names.map(rank)) })).filter((e) => e.at < 9);
      if (found.length) return { from, found: found.sort((a, b) => !a.n - !b.n || a.at - b.at || b.n - a.n) };
    }
    return { from: 0, found: [] };
  }

  // Each with its number of streams beside what is picked already.
  function counted(some) {
    const beside = new Map();
    const all = (e) => {
      const key = e.kind === "who" ? "" : place(e.kind);
      if (!beside.has(key)) beside.set(key, picked.filter((p) => !key || place(p.kind) !== key));
      const others = beside.get(key);
      if (!others.length) return e.ids.size;
      let n = 0;
      for (const id of e.ids) if (others.every((p) => p.ids.has(id))) n++;
      return n;
    };
    return some.filter((e) => !picked.some((p) => p.kind === e.kind && p.value === e.value)).map((e) => ({ ...e, n: all(e) }));
  }

  // --- drawing ---
  function pill(name, icon, onPress) {
    const b = iconed(elem("button", "pill", name), icon);
    b.type = "button";
    b.addEventListener("click", (e) => onPress(e.pointerType === "touch"));
    return b;
  }
  const iconOf = (of) => (of === "w" ? "calendar" : FIND_KINDS.find(([k]) => k === of)[2]);

  function drawRow() {
    const text = !looking && field.value.trim(), { from, found } = text ? fitting(field.value) : { from: field.value.length, found: kind ? counted(known.filter((e) => e.kind === kind)).filter((e) => e.n) : [] };
    if (!text && kind && kind !== "y") found.sort((a, b) => b.n - a.n);
    const names = elem("div", "pills"), list = elem("div", "pills kinds");
    names.append(...found.slice(0, most).map((e) => {
      const b = pill(e.name, iconOf(e.kind), (touch) => pick(e, from, touch)), told = [e.kind === "t" && land.get(e.value.slice(0, 2)), text && kindName(e.kind), fmtN(e.n)].filter(Boolean);
      b.append(" ", elem("span", "", told.join(", ")));
      b.disabled = !e.n;                    // it is known, and beside what was picked there is no such stream
      return b;
    }));
    if (found.length > most) {
      const b = elem("button", "pill more-names", say("{n} more", { n: fmtN(found.length - most) }));
      b.type = "button";
      b.addEventListener("click", () => {
        const at = most;
        most += FITS_MORE;
        drawRow();
        row.querySelectorAll(".pills:not(.kinds) > button")[at].focus({ preventScroll: true });
      });
      names.append(b);
    }
    if (!text) list.append(...kinds.map(([k, , icon]) => {
      const b = pill(kindName(k), icon, () => {
        kind = kind === k ? null : k;
        most = FITS;
        drawRow();
        row.querySelectorAll(".kinds > button")[kinds.findIndex(([one]) => one === k)].focus({ preventScroll: true });
      });
      b.setAttribute("aria-pressed", String(kind === k));
      return b;
    }));
    row.replaceChildren(...[list, names].filter((box) => box.childElementCount));
    show(row.childElementCount > 0);
  }
  function show(open) {
    row.hidden = !open;
    door.setAttribute("aria-expanded", String(open));
  }

  function drawPicked() {
    for (const old of form.querySelectorAll(".picked")) old.remove();
    field.before(...picked.map((e) => {
      const b = iconed(elem("button", "picked", e.name), iconOf(e.kind));
      b.type = "button";
      b.append(elem("span", "", "\u00d7"));
      b.setAttribute("aria-label", say("Take away: {name}", { name: e.name }));
      b.addEventListener("click", (event) => {
        picked.splice(picked.indexOf(e), 1);
        changed(event.pointerType === "touch");
      });
      return b;
    }));
  }

  // On a phone the field stays without focus, whose keyboard would lie over what was just asked for, and the names go.
  function changed(touch, tell = true) {
    drawPicked();
    if (touch) show(false);
    else {
      if (!row.hidden) drawRow();
      field.focus({ preventScroll: true });
    }
    if (tell) onPick();
  }

  function pick(e, from, touch) {
    field.value = field.value.slice(0, from).trimEnd();
    take(e.kind, e.value);
    kind = null;
    most = FITS;
    looking = true;
    changed(touch);
  }

  // --- the keys: down into the names and back; Enter in the box always asks for the text ---
  field.addEventListener("input", () => { most = FITS; looking = !field.value.trim(); drawRow(); });
  // A page opens with the cursor in the field. A slow browser puts it there after this has run, and the names would spring open by themselves.
  let used = false;
  for (const how of ["pointerdown", "keydown"]) document.addEventListener(how, () => { used = true; }, { capture: true, once: true });
  for (const how of ["focus", "click"]) field.addEventListener(how, () => {
    if (!row.hidden || how === "focus" && !used) return;
    looking = !field.value.trim() || !fitting(field.value).found.length;
    drawRow();
  });
  field.addEventListener("keydown", (e) => {
    if (e.isComposing) return;
    if (e.key === "ArrowDown" && !row.hidden) {
      e.preventDefault();
      (row.querySelector("button:enabled") || field).focus();
    } else if (e.key === "Escape" && !row.hidden) {
      e.preventDefault();
      show(false);
    } else if (e.key === "Backspace" && !field.value && picked.length) {
      picked.pop();
      changed(false);
    }
  });
  row.addEventListener("keydown", (e) => {
    const all = [...row.querySelectorAll("button:enabled")], at = all.indexOf(e.target), step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
    if (e.key === "Escape") {
      field.focus({ preventScroll: true });
      show(false);                       // the focus opens it
    } else if (step && at >= 0) (all[at + step] || (step < 0 ? field : all[at])).focus();
    else return;
    e.preventDefault();
  });
  door.addEventListener("click", () => {
    looking = true;
    if (row.hidden) drawRow(); else show(false);
  });
  drawPicked();
  if (document.activeElement === field && !field.value) drawRow();

  const quiet = (work) => { work(); drawPicked(); if (!row.hidden) drawRow(); };       // the page asks, and draws by itself
  return {
    passes,
    any: () => picked.length > 0,
    one: (of) => (picked.find((e) => e.kind === of) || { value: "" }).value,
    nameOf: (of) => (picked.find((e) => e.kind === of) || { name: "" }).name,
    set: (of, value) => quiet(() => take(of, value)),
    clear: () => quiet(() => { picked.length = 0; kind = null; }),
    text: () => field.value.replace(/(^|\s)@\S*$/, "").trim(),         // what is looked for as a text: an "@" asks for a name alone
    write: (p) => { for (const e of picked) p.append(e.kind, e.value); return p; },
  };
}
