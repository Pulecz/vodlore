// "Suggest a change" (T-074, D-124): a helper corrects a subtitle, a moment or a place, counts
// something once more or writes down a challenge (D-143), and saves
// the changes as one small file for the streamer's team, who see each of them on the admin's desk.
// This page sends nothing: until it is saved, everything stays in this browser. Loaded by the
// first press, on a site with `[features] suggest_changes = true`.
"use strict";

const MOST = 200;              // changes in one file; suggestions.py refuses more
const TEXT = 400, NOTE = 300;  // letters, as there
const SPOT = /^\s*(-?\d{1,2}(?:\.\d+)?)\s*[,;\s]\s*(-?\d{1,3}(?:\.\d+)?)\s*$/;

const suggestions = () => {
  const have = kept("changes", {});
  return { from: String(have.from || ""), list: Array.isArray(have.list) ? have.list : [] };
};
const thing = (c) => [c.kind, c.video || c.trip, c.t, c.kind === "challenge" ? c.title : c.was || c.of || c.counter, c.at].join(" ");
const same = (a, b) => thing(a) === thing(b);

// `what` as changeButton got it -> the part of the change that the helper does not type.
function fixedPart(what) {
  if (what.kind === "place") return { kind: "place", trip: what.trip, of: what.of, at: what.at };
  if (what.kind === "challenge") return { kind: "challenge", trip: what.trip, video: what.v ? what.v.yt : null, t: what.v ? Math.floor(what.t) : null };
  if (what.kind === "count") return { kind: "count", video: what.v.yt, t: Math.floor(what.t), counter: what.counter };
  const t = Math.round(what.t * 10) / 10;
  return what.kind === "subtitle" ? { kind: "subtitle", video: what.v.yt, t, was: oneLine(what.was, TEXT) } : { kind: "moment", video: what.v.yt, t: Math.floor(what.t) };
}

// What a new moment can be besides a moment: once more for a counter of this site, or a
// challenge of the trip it belongs to. `value` is only for the list.
function choices(what) {
  if (what.kind !== "moment" || what.title) return [what];
  const { meta, collections } = known, { v, t } = what;
  return [what,
    ...(meta.counters || []).filter(([, , trip]) => trip == null || v.cols.includes(trip)).map(([counter, name]) => ({ kind: "count", v, t, counter, about: what.about, label: say("Once more: {name}", { name }) })),
    ...(meta.recap ? v.cols : []).map((id) => collections[id]).filter((c) => c && c.kind === "trip")
      .map((c) => ({ kind: "challenge", trip: c.slug, v, t, about: c.title, label: say("A challenge of {trip}", { trip: c.title }) }))];
}

const counterName = (id) => ((known.meta.counters || []).find(([x]) => x === id) || [id, id])[1];
const amount = (text) => (text.trim() ? Number(text.trim().replace(",", ".")) : null);

const FIELDS = {
  count: () => [],
  challenge: () => [
    { name: "title", label: say("The challenge"), value: "", most: 120, needed: true },
    { name: "status", label: say("How it went"), value: "done", options: [["done", say("done")], ["failed", say("failed")], ["open", say("not finished")]] },
    { name: "have", label: say("How far, as a number (may stay empty)"), value: "", most: 12, digits: true },
    { name: "of", label: say("Out of how many"), value: "", most: 12, digits: true },
    { name: "unit", label: say("Of what, for example km"), value: "", most: 40 },
  ],
  subtitle: (what, had) => [{ name: "now", label: say("What was said"), value: had ? had.now : what.was, most: TEXT }],
  moment: (what, had) => [
    { name: "title", label: say("What happens here"), value: had ? had.title : what.title, most: 120, needed: true },
    { name: "tags", label: say("Tags, with commas between them (may stay empty)"), value: (had ? had.tags : what.tags || []).join(", "), most: 120 },
    { name: "seconds", label: say("How long, in seconds"), value: String(had ? had.seconds : what.seconds || LIST_SECONDS), most: 2, digits: true },
  ],
  place: (what, had) => [
    { name: "name", label: say("Name of the place"), value: had ? had.name : what.of, most: 120, needed: true },
    { name: "spot", label: say("Where it is: latitude, longitude"), value: had ? `${had.lat}, ${had.lng}` : what.at.join(", "), most: 60, needed: true },
  ],
};

// The typed values -> the change, or the words of what is wrong and the field it is in.
function changeOf(what, typed) {
  const c = fixedPart(what), said = (k, most) => oneLine(typed[k] || "", most);
  if (what.kind === "challenge") {
    Object.assign(c, { title: said("title", 120), status: typed.status, have: amount(typed.have), of: amount(typed.of), unit: said("unit", 40) });
    if (!c.title) return { wrong: say("A challenge needs a name."), field: "title" };
    for (const k of ["have", "of"]) if (c[k] !== null && !(c[k] >= 0 && c[k] < 1e11)) return { wrong: say("That is no number."), field: k };
    if ((c.have === null) !== (c.of === null) || c.of === 0) return { wrong: say("Give both numbers, or none."), field: c.have === null ? "have" : "of" };
  } else if (what.kind === "subtitle") {
    c.now = said("now", TEXT);
    if (c.now === c.was) return { wrong: say("Nothing is changed yet."), field: "now" };
  } else if (what.kind === "moment") {
    c.title = said("title", 120);
    c.seconds = Number(typed.seconds);
    c.tags = [...new Set(typed.tags.split(",").map((x) => oneLine(x, 40)).filter(Boolean))].slice(0, 8);
    if (!c.title) return { wrong: say("A moment needs a name."), field: "title" };
    if (!(Number.isInteger(c.seconds) && c.seconds >= 1 && c.seconds <= 60)) return { wrong: say("From 1 to 60 seconds."), field: "seconds" };
    if (c.title === what.title && c.tags.join() === (what.tags || []).join() && c.seconds === (what.seconds || LIST_SECONDS)) {
      return { wrong: say("Nothing is changed yet."), field: "title" };
    }
  } else if (what.kind === "place") {
    const m = SPOT.exec(typed.spot);
    c.name = said("name", 120);
    if (!c.name) return { wrong: say("A place needs a name."), field: "name" };
    if (!m || Math.abs(m[1]) > 90 || Math.abs(m[2]) > 180) return { wrong: say("A position looks like 50.3569, 7.5890."), field: "spot" };
    [c.lat, c.lng] = [Number(m[1]), Number(m[2])];
    if (c.name === c.of && c.lat === c.at[0] && c.lng === c.at[1]) return { wrong: say("Nothing is changed yet."), field: "name" };
  }
  const note = said("note", NOTE);
  return note ? { change: { ...c, note } } : { change: c };
}

function openChange(asked, opener, host) {
  const open = host.querySelector(":scope > .change-form");
  if (open) open.leave();
  if (open && open.opener === opener) return;
  const form = elem("form", "change-form"), ways = choices(asked), fields = elem("div", "change-fields");
  let what = asked, inputs = {};
  if (ways.length > 1) {
    const label = elem("label", "", say("What is it?")), pick = elem("select");
    ways.forEach((w, i) => pick.append(new Option(w.label || say("A moment"), i)));
    pick.addEventListener("change", () => { what = ways[pick.value]; draw(); });
    label.append(pick);
    form.append(label);
  }
  form.append(fields);
  function draw() {
    const old = suggestions().list.find((c) => same(c, fixedPart(what)));
    inputs = {};
    fields.replaceChildren();
    for (const f of [...FIELDS[what.kind](what, old), { name: "note", label: say("Something the team should know (may stay empty)"), value: old ? old.note || "" : "", most: NOTE }]) {
      const label = elem("label", "", f.label), input = elem(f.options ? "select" : "input");
      if (f.options) input.append(...f.options.map(([value, text]) => new Option(text, value)));
      else Object.assign(input, { type: "text", value: f.value, maxLength: f.most, autocomplete: "off" });
      if (f.digits) input.inputMode = "decimal";
      input.addEventListener("input", () => { input.removeAttribute("aria-invalid"); told.textContent = QUIET; });
      inputs[f.name] = input;
      label.append(input);
      fields.append(label);
    }
  }
  const QUIET = features.send === true ? say("Nothing is sent yet. It stays in this browser until you send it.") : say("Nothing is sent. It stays in this browser until you save it.");
  const told = elem("span", "side-meta", QUIET), row = elem("div", "change-row");
  told.setAttribute("role", "status");
  const yes = elem("button", "go", say("Keep this suggestion")), no = elem("button", "", say("Leave it"));
  no.type = "button";
  row.append(yes, no, told);
  form.append(row);
  form.opener = opener;
  form.leave = () => {
    form.remove();
    opener.setAttribute("aria-expanded", "false");
    if (!opener.isConnected) host.tabIndex = -1;         // the box of the place was closed meanwhile
    (opener.isConnected ? opener : host).focus();
  };
  no.addEventListener("click", form.leave);
  form.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); form.leave(); } });
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const typed = Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.value]));
    const { change, wrong, field } = changeOf(what, typed);
    if (wrong) {
      told.textContent = wrong;
      inputs[field].setAttribute("aria-invalid", "true");
      return inputs[field].focus();
    }
    const now = suggestions(), at = now.list.findIndex((c) => same(c, change));
    if (at < 0 && now.list.length >= MOST) {
      told.textContent = say("One file holds {n} suggestions. Save it, empty the list, then go on.", { n: MOST });
      return;
    }
    const entry = { ...change, about: what.about || "" };
    if (at < 0) now.list.push(entry);
    else now.list[at] = entry;
    keep("changes", now);
    form.leave();
    opener.classList.add("done");
    opener.lastChild.textContent = say("Suggested");
    if (!document.getElementById("suggestions")) offerBox(opener, host, now.list.length);
  });
  draw();
  opener.setAttribute("aria-expanded", "true");
  host.append(form);
  const first = Object.values(inputs)[0];
  first.focus();
  first.setSelectionRange(first.value.length, first.value.length);
}

// On a page without the box: where the suggestions are.
function offerBox(opener, host, n) {
  const near = opener.isConnected ? opener.parentElement : host;
  const a = near.querySelector(":scope > .change-list") || elem("a", "change-list");
  a.href = "words.html#suggestions";
  a.textContent = plural(n, "suggestion, look at them", "suggestions, look at them");
  if (opener.isConnected) opener.after(a);
  else host.append(a);
}

const KIND = { subtitle: word("Subtitle"), moment: word("Moment"), place: word("Place"), count: word("Counter"), challenge: word("Challenge") };

// The box beside the lists of the Words page.
function mountSuggestions(host) {
  let saved = "", quiet = false, team = null;             // team: the button that sends them (send.js)
  const made = () => { const day = new Date(); return [day.getFullYear(), day.getMonth() + 1, day.getDate()].map((n) => String(n).padStart(2, "0")).join("-"); };
  const file = () => { const now = suggestions(); return { file: "suggestions", version: 1, from: now.from, made: made(), changes: now.list.map((c) => { const { about: _, ...rest } = c; return rest; }) }; };
  const draw = () => {
    const { from, list } = suggestions(), focus = document.activeElement && document.activeElement.id;
    const head = elem("div", "side-head");
    head.append(elem("h2", "", say("My suggestions")), elem("span", "side-meta", list.length ? say("{n}, only in this browser", { n: list.length }) : ""));
    host.replaceChildren(head);
    host.hidden = false;
    if (!list.length) {
      saved = "";
      if (team && team.told.textContent) host.append(team.told);
      return host.append(elem("p", "side-meta", say("Something was heard wrong? Press \"Suggest a change\" beside it. Moments and places on the map have the same button. The team sees every change before it counts.")));
    }
    const ul = elem("ul", "change-rows");
    for (const c of list) {
      const li = elem("li"), text = elem("div", "list-text"), b = elem("button", "sign", "\u00d7");
      const what = c.now ?? c.title ?? c.name ?? (c.counter && say("Once more: {name}", { name: counterName(c.counter) })), name = what || say("nobody said \"{words}\"", { words: c.was });
      text.append(elem("b", "", name), elem("span", "side-meta", [say(KIND[c.kind]), c.about, c.t == null ? "" : fmtTs(c.t)].filter(Boolean).join(", ")));
      b.type = "button";
      b.setAttribute("aria-label", say("Take back: {name}", { name }));
      b.addEventListener("click", () => {
        const now = suggestions();
        keep("changes", { ...now, list: now.list.filter((x) => !same(x, c)) });
        (host.querySelector(".sign") || host).focus();
      });
      li.append(text, b);
      ul.append(li);
    }
    const label = elem("label", "", say("Your name, so that the team knows who it was")), input = elem("input");
    Object.assign(input, { type: "text", id: "suggest-from", value: from, maxLength: 60, autocomplete: "off" });
    input.addEventListener("change", () => {      // in the middle of a press on the button below: nothing is drawn anew
      quiet = true;
      keep("changes", { ...suggestions(), from: oneLine(input.value, 60) });
      quiet = false;
    });
    label.append(input);
    const save = elem("button", "go", say("Save them as a file"));
    save.type = "button";
    save.id = "suggest-save";
    save.addEventListener("click", () => {
      const what = file();
      saved = saveFile(`${what.from || "suggestions"} ${what.made}`, what);
      draw();
    });
    host.append(ul, ...(team ? [team.box, team.told] : []), label, save);
    const told = elem("p", "side-meta", saved ? `${say("Saved as {file}. Send the file to the team in the way you always write to each other.", { file: saved })} `
      : say("Send the file to the team in the way you always write to each other. They see each change before it counts."));
    if (saved) {
      const empty = elem("button", "link", say("Empty this list"));
      empty.type = "button";
      empty.addEventListener("click", () => keep("changes", { ...suggestions(), list: [] }));
      told.append(empty);
    }
    told.setAttribute("role", "status");
    host.append(told);
    if (keepsNothing()) host.append(elem("p", "side-meta", say("This browser keeps nothing for a page: save the file before you leave.")));
    if (focus && document.getElementById(focus)) document.getElementById(focus).focus();
  };
  document.addEventListener("kept-changes", () => { if (!quiet) draw(); });
  window.addEventListener("storage", draw);
  draw();
  if (features.send === true) loadLater("send.js").then(() => { team = mountSendFile(file, () => keep("changes", { ...suggestions(), list: [] })); draw(); });
  if (location.hash === "#suggestions") host.scrollIntoView({ block: "center" });
}
