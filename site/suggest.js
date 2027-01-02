// "Suggest a change" (T-074, D-124): a helper corrects a subtitle, a moment or a place, counts
// something once more, writes down a challenge (D-143) or says where a stream was (D-235), and saves
// the changes as one small file for the streamer's team, who see each of them on the admin's desk.
// On a site with `[features] send = true` one press sends it, after a login with Discord (D-269); many can be
// collected first, and without that switch they are saved as a file. Loaded by the first press, on a site with
// `[features] suggest_changes = true`.
"use strict";

const MOST = 200;              // changes in one file; suggestions.py refuses more
const TEXT = 400, NOTE = 300;  // letters, as there
const MANY = ["subtitle", "moment", "place", "count"];      // a helper corrects many of these, and a day has room for 20 presses (receive.py)
const LANDS = 6, TOWNS = 12;   // countries and towns of one stream, as there
const SPOT = /^\s*(-?\d{1,2}(?:\.\d+)?)\s*[,;\s]\s*(-?\d{1,3}(?:\.\d+)?)\s*$/;

const suggestions = () => {
  const have = kept("changes", {});
  return { from: String(have.from || ""), list: Array.isArray(have.list) ? have.list : [] };
};
const dayMade = () => { const day = new Date(); return [day.getFullYear(), day.getMonth() + 1, day.getDate()].map((n) => String(n).padStart(2, "0")).join("-"); };
const thing = (c) => [c.kind, c.video || c.trip, c.t, c.kind === "challenge" ? c.title : c.kind === "with" ? c.name : c.was || c.of || c.counter, c.at].join(" ");
const same = (a, b) => thing(a) === thing(b);
const fileOf = (from, list) => ({ file: "suggestions", version: 1, from, made: dayMade(), changes: list.map((c) => { const { about: _, words: __, ...rest } = c; return rest; }) });
const nameOfChange = (c) => c.words ?? c.now ?? c.title ?? c.name ?? (c.counter && say("Once more: {name}", { name: counterName(c.counter) }));

// Into the list of this browser; false when it is full.
function put(entry) {
  const now = suggestions(), at = now.list.findIndex((c) => same(c, entry));
  if (at < 0 && now.list.length >= MOST) return false;
  if (at < 0) now.list.push(entry);
  else now.list[at] = entry;
  keep("changes", now);
  return true;
}

function drop(entry) {
  const now = suggestions(), left = now.list.filter((c) => !same(c, entry));
  if (left.length < now.list.length) keep("changes", { ...now, list: left });
}

// One of them to the team, and out of the list if it was there. Throws NotNow (send.js).
async function sendOne(entry) {
  await askTeam("send", { file: JSON.stringify(fileOf("", [entry])) });
  drop(entry);
}

// What somebody reads after the press: what it was, and who sees it now.
function sentLine(who, entry) {
  const line = elem("p", "change-sent"), name = nameOfChange(entry), counts = ["where", "subtitle", "trip"].includes(entry.kind);
  line.setAttribute("role", "status");
  line.append(...(name ? [elem("b", "", name), " "] : []), who && who.is === "team" ? `${say("Sent.")} ${counts ? say("It counts when the site is written the next time. Whoever runs the site looks at it first when you are new on the team, or when something in the archive says something else.")
    : say("It waits for whoever runs the site.")}` : say("Sent, thank you! A moderator reads it first."));
  return line;
}

const listLink = () => { const n = suggestions().list.length; return pageLink("words.html#suggestions", plural(n, "suggestion, look at them", "suggestions, look at them")); };
const notSent = (why) => [`${why} ${say("It is not sent, and it is in your list:")} `, listLink()];

// Back from the login that a press on "send it" asked for: it is sent now, once. `which` is thing() of it.
async function sendAfterLogin(which) {
  const entry = suggestions().list.find((c) => thing(c) === which);
  if (!entry) return;
  try {
    const who = await askWho();
    await sendOne(entry);
    const line = sentLine(who, entry);
    line.classList.add("panel");
    underHeader(line);
  } catch (e) {
    if (!(e instanceof NotNow)) throw e;
    const line = elem("p", "panel login-failed");
    line.setAttribute("role", "alert");
    line.append(...notSent(e.message));
    underHeader(line);
  }
}

// `what` as changeButton got it -> the part of the change that the helper does not type.
function fixedPart(what) {
  if (what.kind === "place") return { kind: "place", trip: what.trip, of: what.of, at: what.at };
  if (what.kind === "challenge") return { kind: "challenge", trip: what.trip, video: what.v ? what.v.yt : null, t: what.v ? Math.floor(what.t) : null };
  if (what.kind === "where") return { kind: "where", video: what.v.yt, was: [...new Set(what.now.parts.map(([, code]) => code))].sort() };
  if (what.kind === "with") return { kind: "with", video: what.v.yt };
  if (what.kind === "trip") return { kind: "trip", trip: what.trip };
  if (what.kind === "count") return { kind: "count", video: what.v.yt, t: Math.floor(what.t), counter: what.counter };
  const t = Math.round(what.t * 10) / 10;
  return what.kind === "subtitle" ? { kind: "subtitle", video: what.v.yt, t, was: oneLine(what.was, TEXT) } : { kind: "moment", video: what.v.yt, t: Math.floor(what.t) };
}

// What a new moment can be besides a moment: once more for a counter of this site, or a
// challenge, of the trip it belongs to or of none. `value` is only for the list.
function choices(what) {
  if (what.kind !== "moment" || what.title) return [what];
  const { meta, collections } = known, { v, t } = what;
  return [what,
    ...(meta.counters || []).filter(([, , trip]) => trip == null || v.cols.includes(trip)).map(([counter, name]) => ({ kind: "count", v, t, counter, about: what.about, label: say("Once more: {name}", { name }) })),
    ...(meta.recap ? v.cols : []).map((id) => collections[id]).filter((c) => c && c.kind === "trip")
      .map((c) => ({ kind: "challenge", trip: c.slug, v, t, about: c.title, label: say("A challenge of {trip}", { trip: c.title }) })),
    { kind: "challenge", trip: "0", v, t, about: say("for everything"), label: say("A challenge of no trip") }];
}

// What the site says today about where a stream was: `parts` [[second or null, code], ...], `towns` {code: [names]}, `names`
// code -> name in the language of the page, `codes` a name that somebody types -> code.
async function knowWhere(what) {
  const [places, videos] = await Promise.all([loadData("places.json"), loadData("videos.json")]), naming = countryNamer();
  const id = Object.keys(videos).find((k) => videos[k].yt === what.v.yt), n = Number(id), names = new Map(), codes = new Map(), towns = {};
  for (const [code, name] of places.countries) {
    names.set(code, naming(code, name));
    for (const x of [name, naming(code, name)]) codes.set(x.toLowerCase(), code);
  }
  for (const [code, name, , , vids] of places.towns || []) if (vids.includes(n)) (towns[code] = towns[code] || []).push(name);
  what.now = { parts: (places.parts || {})[id] || places.countries.filter((c) => c[4].includes(n)).map(([code], i) => [i ? null : 0, code]), towns, names, codes };
}

// "France, from 2:09:18 on Italy (Sanremo)"
function whereWords(parts, towns, names) {
  return parts.map(([t, code], i) => {
    const land = [names.get(code) || code, towns[code] && towns[code].length ? `(${towns[code].join(", ")})` : ""].filter(Boolean).join(" ");
    return !i ? land : t === null ? say("then {land}", { land }) : say("from {time} on {land}", { time: fmtTs(t), land });
  }).join(", ");
}

// "2:09:18" or "9:18" -> seconds, null for an empty field, NaN for anything else.
function secondOf(text) {
  const m = /^(?:(\d{1,2}):)?(\d{1,2}):(\d{2})$/.exec(text.trim());
  return m ? Number(m[1] || 0) * 3600 + Number(m[2]) * 60 + Number(m[3]) : text.trim() ? NaN : null;
}

const counterName = (id) => ((known.meta.counters || []).find(([x]) => x === id) || [id, id])[1];
const amount = (text) => (text.trim() ? Number(text.trim().replace(",", ".")) : null);

let guests = [];               // the names of the people that the site knows, for "with"

const FIELDS = {
  where: (what, had) => {
    const { names } = what.now, parts = had ? had.parts : what.now.parts, towns = {};
    for (const [code, name] of (had && had.towns) || []) (towns[code] = towns[code] || []).push(name);
    const lies = (code) => ((had && had.towns ? towns : what.now.towns)[code] || []).join(", ");
    return Array.from({ length: Math.min(LANDS, Math.max(2, parts.length)) }, (_, i) => {
      const [t, code] = parts[i] || [null, ""];
      return [...(i ? [{ name: `from${i}`, label: say("From when on, for example 2:09:18"), value: t === null ? "" : fmtTs(t), most: 8 }] : []),
        { name: `land${i}`, label: i ? say("The other country (may stay empty)") : say("Country"), value: code ? names.get(code) : "", most: 60, needed: !i, list: [...names.values()] },
        { name: `towns${i}`, label: say("Towns there, with commas between them (may stay empty)"), value: code ? lies(code) : "", most: 200 }].map((f) => (i ? { ...f, fold: say("It was in another country later") } : f));
    }).flat();
  },
  count: () => [],
  trip: (what, had) => [
    { name: "is", label: say("What is it?"), value: had && !had.is ? "no" : "yes", options: [["yes", say("A trip, as it stands here")], ["no", say("No trip")]] },
    { name: "title", label: say("Its name"), value: (had && had.title) || what.title, most: 120 },
    { name: "first", label: say("The first day"), value: had ? had.first : what.first, type: "date" },
    { name: "last", label: say("The last day"), value: had ? had.last : what.last, type: "date" },
  ],
  with: () => [{ name: "name", label: say("Who is here?"), value: "", most: 60, needed: true, list: guests },
    { name: "link", label: say("Their channel, when the name is not in the list"), value: "", most: 200 }],
  challenge: () => [
    { name: "title", label: say("The challenge"), value: "", most: 120, needed: true },
    { name: "status", label: say("How it went"), value: "done", options: [["done", say("done")], ["failed", say("failed")], ["open", say("not finished")]] },
    ...[{ name: "have", label: say("How far, as a number (may stay empty)"), value: "", most: 12, digits: true },
      { name: "of", label: say("Out of how many"), value: "", most: 12, digits: true },
      { name: "unit", label: say("Of what, for example km (may stay empty)"), value: "", most: 40 }].map((f) => ({ ...f, fold: say("It can be counted, for example 3 of 5 km") })),
  ],
  subtitle: (what, had) => [{ name: "now", label: say("What was said"), value: had ? had.now : what.now ?? what.was, most: TEXT }],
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
  if (what.kind === "where") {
    const { parts: was, towns: lay, codes } = what.now, parts = [], towns = [];
    for (let i = 0; `land${i}` in typed; i++) {
      const land = said(`land${i}`, 60), code = codes.get(land.toLowerCase()), t = i ? secondOf(typed[`from${i}`]) : 0;
      if (!land && i && !typed[`from${i}`].trim() && !typed[`towns${i}`].trim()) continue;
      if (!code) return { wrong: land ? say("There is no such country in the list.") : say("Write the country."), field: `land${i}` };
      if (Number.isNaN(t)) return { wrong: say("A time looks like 2:09:18."), field: `from${i}` };
      const before = parts.map(([s]) => s).filter((s) => s !== null).pop();
      if (i && t !== null && t <= before) return { wrong: say("Each country begins later than the one before it."), field: `from${i}` };
      if (parts.length && parts[parts.length - 1][1] === code) return { wrong: say("This country stands there twice."), field: `land${i}` };
      parts.push([t, code]);
      for (const name of new Set(typed[`towns${i}`].split(",").map((x) => oneLine(x, 80)).filter(Boolean))) if (!towns.some(([a, b]) => a === code && b === name)) towns.push([code, name]);
    }
    if (towns.length > TOWNS) return { wrong: say("At most {n} towns.", { n: TOWNS }), field: "towns0" };
    const old = Object.entries(lay).flatMap(([code, some]) => some.map((name) => `${code} ${name}`)).sort().join(), now = towns.map((x) => x.join(" ")).sort().join();
    if (JSON.stringify(parts) === JSON.stringify(was) && now === old) return { wrong: say("Nothing is changed yet."), field: "land0" };
    Object.assign(c, { parts, towns: now === old ? null : towns });
  } else if (what.kind === "trip") {             // sent as it stands it says that it is right
    Object.assign(c, { is: typed.is === "yes", title: said("title", 120), first: typed.first, last: typed.last });
    if (c.title === what.title) c.title = "";
    for (const k of ["first", "last"]) if (!/^\d{4}-\d\d-\d\d$/.test(c[k])) return { wrong: say("Which day?"), field: k };
    if (c.last < c.first) return { wrong: say("It ends before it begins."), field: "last" };
  } else if (what.kind === "with") {
    c.name = said("name", 60);
    if (!c.name) return { wrong: say("Write who it is."), field: "name" };
    if (!guests.some((x) => x.toLowerCase() === c.name.toLowerCase()) && !/^https:\/\/\S+\.\S+$/.test(said("link", 200))) return { wrong: say("Only people with a public channel can be on the list. Paste the address of it."), field: "link" };
    c.link = said("link", 200);
  } else if (what.kind === "challenge") {
    Object.assign(c, { title: said("title", 120), status: typed.status, have: amount(typed.have), of: amount(typed.of), unit: said("unit", 40) });
    if (!c.title) return { wrong: say("A challenge needs a name."), field: "title" };
    for (const k of ["have", "of"]) if (c[k] !== null && !(c[k] >= 0 && c[k] < 1e11)) return { wrong: say("That is no number."), field: k };
    if (c.of === 0) return { wrong: say("\"Out of how many\" is more than 0."), field: "of" };
    if (c.of === null && (c.have !== null || c.unit)) return { wrong: say("Out of how many? Or leave all three empty."), field: "of" };
    if (c.of !== null && c.have === null) c.have = c.status === "done" ? c.of : 0;           // whoever says only how many is not asked for the rest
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

async function openChange(asked, opener, host) {
  if (asked.kind === "with") guests = (await loadData("people.json", [])).map((p) => p.name);
  const open = host.querySelector(":scope > .change-form");
  if (open) open.leave();
  if (open && open.opener === opener) return;
  for (const line of host.querySelectorAll(":scope > .change-sent")) line.remove();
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
    later.hidden = !sends || !MANY.includes(what.kind);
    inputs = {};
    fields.replaceChildren();
    let folded = null;                                    // seldom needed: the small player has little room
    for (const f of [...FIELDS[what.kind](what, old), { name: "note", label: say("Something the team should know (may stay empty)"), value: old ? old.note || "" : "", most: NOTE }]) {
      const label = elem("label", "", f.label), input = elem(f.options ? "select" : "input");
      if (f.options) input.append(...f.options.map(([value, text]) => new Option(text, value, false, value === f.value)));
      else Object.assign(input, { type: f.type || "text", value: f.value, maxLength: f.most, autocomplete: "off" });
      if (f.digits) input.inputMode = "decimal";
      if (f.list) {
        input.setAttribute("list", "change-names");
        if (!fields.querySelector("datalist")) {              // one for all of them, and in no label: it would be read out with it
          const list = elem("datalist");
          list.id = "change-names";
          list.append(...f.list.map((x) => new Option(x, x)));
          fields.append(list);
        }
      }
      input.addEventListener("input", () => { input.removeAttribute("aria-invalid"); hush(); });
      inputs[f.name] = input;
      label.append(input);
      if (f.fold && !folded) {
        folded = elem("details");
        folded.append(elem("summary", "", f.fold));
        fields.append(folded);
      }
      if (f.fold && f.value) folded.open = true;
      (f.fold ? folded : fields).append(label);
    }
  }
  // Who sends it: undefined until the program said so, null without a login. It is asked when the form opens.
  const sends = features.send === true, one = ["subtitle", "place", "where", "trip"].includes(asked.kind) || Boolean(asked.title);
  let who;
  const quiet = () => [asked.kind === "trip" && say("If all of it is right, just send it."), asked.kind === "where" && say("Today it says: {where}.", { where: whereWords(asked.now.parts, asked.now.towns, asked.now.names) || say("nothing") }),
    !sends ? say("Nothing is sent. It stays in this browser until you save it.")
      : who === null ? say("You log in with Discord. This site learns your name and your number there and since when you are on the server, nothing else. The team reads what you send before anybody else does.")
        : who && say("You are {name}.", { name: who.name })].filter(Boolean).join(" ");
  const told = elem("span", "side-meta"), row = elem("div", "change-row"), hush = () => { told.textContent = quiet(); };
  told.setAttribute("role", "status");
  const yes = iconed(elem("button", "go", sends ? say("Send it") : say("Put it in my list")), sends ? "send" : "mark"), no = elem("button", "", say("Leave it")), later = elem("button", "", say("Collect it, send later"));
  const asks = !sends ? null : needSend().then(() => askWho()).then((w) => {
    who = w;
    yes.lastChild.textContent = who ? say("Send it") : say("Log in with Discord and send it");
    if (!form.querySelector("[aria-invalid]")) hush();
  }, () => {});                                          // no answer: the press says it
  no.type = "button";
  row.append(yes, later, no, told);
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
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const typed = Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.value]));
    const { change, wrong, field } = changeOf(what, typed);
    if (wrong) {
      told.textContent = wrong;
      inputs[field].setAttribute("aria-invalid", "true");
      if (inputs[field].closest("details")) inputs[field].closest("details").open = true;
      return inputs[field].focus();
    }
    const entry = { ...change, about: what.about || "", ...(change.kind === "trip" && { words: change.is ? change.title || what.title : say("No trip") }), ...(change.parts ? { words: whereWords(change.parts, Object.fromEntries(change.parts.map(([, code]) => [code, (change.towns || []).filter(([x]) => x === code).map(([, name]) => name)])), what.now.names) } : {}) };
    const full = () => { told.textContent = say("One file holds {n} suggestions. Save it, empty the list, then go on.", { n: MOST }); };
    if (sends && e.submitter !== later) {
      yes.disabled = later.disabled = true;
      try {
        await asks;
        if (who === null) {                               // the list holds it over the way to Discord and back
          if (!put(entry)) return full();
          return toLogin({ send: thing(entry) });
        }
        await sendOne(entry);
        return left(say("Sent"), sentLine(who, entry));
      } catch (err) {
        if (!(err instanceof NotNow)) throw err;
        if (err.status === 401) who = null;               // the login ended while the form was open
        if (who === null) yes.lastChild.textContent = say("Log in with Discord and send it");
        if (!put(entry)) return full();
        return told.replaceChildren(...notSent(err.message));
      } finally {
        yes.disabled = later.disabled = false;
      }
    }
    if (!put(entry)) return full();
    const line = elem("p", "change-sent");
    line.setAttribute("role", "status");
    line.append(`${say("It is in your list, and not sent yet:")} `, listLink());
    return left(say("Suggested"), document.getElementById("suggestions") ? null : line);
  });
  // The form goes, and what became of it stands in its place. Only a button for one thing says so itself: beside "Suggest a
  // challenge" the next one is typed.
  function left(word_, line) {
    form.leave();
    if (one) {
      opener.classList.add("done");
      opener.lastChild.textContent = word_;
    }
    if (line) host.append(line);
  }
  draw();
  opener.setAttribute("aria-expanded", "true");
  host.append(form);
  const first = Object.values(inputs)[0];
  first.focus();
  form.scrollIntoView({ block: "nearest" });
  if (first.type === "text") first.setSelectionRange(first.value.length, first.value.length);
}

const KIND = { subtitle: word("Subtitle"), moment: word("Moment"), place: word("Place"), count: word("Counter"), challenge: word("Challenge"), where: word("Where it was"), with: word("Who else is there"), trip: word("Trip") };

// The box beside the lists of the Words page.
function mountSuggestions(host) {
  let saved = "", quiet = false, team = null;             // team: the button that sends them (send.js)
  const file = () => { const now = suggestions(); return fileOf(now.from, now.list); };
  const draw = () => {
    const { from, list } = suggestions(), focus = document.activeElement && document.activeElement.id;
    const head = elem("div", "side-head");
    head.append(elem("h2", "", say("My suggestions")), elem("span", "side-meta", list.length ? say("{n}, only in this browser", { n: list.length }) : ""));
    host.replaceChildren(head);
    host.hidden = !list.length && !(team && team.told.textContent);      // an empty box says nothing that the button beside a line does not
    if (!list.length) {
      saved = "";
      if (team) host.append(team.told);
      return;
    }
    const ul = elem("ul", "change-rows");
    for (const c of list) {
      const li = elem("li"), text = elem("div", "list-text"), b = elem("button", "sign", "\u00d7");
      const what = nameOfChange(c), name = what || say("nobody said \"{words}\"", { words: c.was });
      text.append(elem("b", "", name), elem("span", "side-meta", [say(KIND[c.kind]), c.about, c.t == null ? "" : fmtTs(c.t)].filter(Boolean).join(", ")));
      b.type = "button";
      b.setAttribute("aria-label", say("Take back: {name}", { name }));
      b.addEventListener("click", () => {
        const now = suggestions();
        keep("changes", { ...now, list: now.list.filter((x) => !same(x, c)) });
        (host.querySelector(".sign") || document.getElementById("q")).focus();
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
  if (features.send === true) needSend().then(() => { team = mountSendFile(file, () => keep("changes", { ...suggestions(), list: [] })); draw(); });
  if (location.hash === "#suggestions") host.scrollIntoView({ block: "center" });
}
