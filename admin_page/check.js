// "Check" (D-233): what nobody has answered yet, one question after the other. Six kinds come from the program
// (questions.py) in one order; each press is one change with its Undo, and the next question is there at once,
// because the program was asked for it while the last one was looked at. "Change" is one panel for all of them:
// in which country, from when on, and in which towns.
"use strict";

let check = null;          // {kinds, items: [[kind, key], ...], who, sheets, world, source, first, done: {kind: n}}
let question = null;       // the open one, as the program said it
let fixing = null;         // the open panel: {rows: [{code, name, from, airport, towns}], picked: Set of videos, asked: Set of codes}
let crossing = null;       // the player below the pictures
let rereading = 0;
const ahead = new Map();   // "kind/key" -> the promise of a question that comes soon

const KEYS = "vodlore-desk-keys", NAME = "vodlore-desk-name";
const kept = (key, otherwise) => { try { return localStorage.getItem(key) ?? otherwise; } catch { return otherwise; } };
const keepIt = (key, value) => { try { localStorage.setItem(key, value); } catch { /* it is asked again next time */ } };

const AHEAD = 2, QUIET_MS = 2500, PHOTOS = 4, AWAY = 30;       // questions; before the list is read again; days between two visits, as AWAY_DAYS in geo.py
const FROM = { chapter: "a chapter", read: "chosen by the model", said: "said", title: "the title" };
// Why a town that is taken along is on no page.
const SHUT = { word: "not on the site: its name has a blocked word", place: "not on the site: it lies in a private place" };
const EXPLICIT = ["one", "stay"];                              // questions that an address can name

const span = (a, b) => (a === b ? longDay(a) : `${longDay(a)} to ${longDay(b)}`);
const nameOf = (code) => check.world.find(([c]) => c === code)?.[1] || code;
const inWords = (names) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`);
const onCheck = () => document.body.dataset.page === "check";
const kindOf = (kind) => check.kinds.find((k) => k.kind === kind);
const alone = (q) => q.kind === "border" || q.kind === "one";

async function openCheck(kind, key) {
  if (/^[0-9]{4}$/.test(kind || "")) return window.location.replace(`#countries/${kind}`);
  if (!check) byId("page-check").replaceChildren(el("p", { className: "muted", role: "status" }, "Reading titles, routes and words, some seconds ..."));
  await readQueue(kind);
  if (EXPLICIT.includes(kind) && key) check.items = [[kind, key, true], ...check.items.filter((i) => i[0] !== kind || i[1] !== key)];
  return showNext();
}

// The list anew; the kind that somebody wants first stays first.
async function readQueue(kind) {
  const said = await ask("check"), first = said.kinds.some((k) => k.kind === kind) ? kind : kind === undefined ? "" : check?.first || "";
  check = { ...said, first, done: check?.done || {}, fresh: true };
  if (first) check.items = [...check.items.filter(([k]) => k === first), ...check.items.filter(([k]) => k !== first)];
}

const readCheck = () => {
  ahead.clear();
  return openCheck(...window.location.hash.slice(1).split("/").slice(1));
};

function questionOf([kind, key]) {
  const id = `${kind}/${key}`;
  if (!ahead.has(id)) {
    const said = ask(`question/${id}`);
    said.catch(() => ahead.delete(id));
    ahead.set(id, said);
  }
  return ahead.get(id);
}

async function showNext() {
  const [item] = check.items;
  crossing?.stop();
  crossing = fixing = null;
  if (!item && !check.fresh) {                               // an answer can open a question of another kind
    await readQueue(check.first || undefined);
    return showNext();
  }
  if (!item) {
    question = null;
    return drawOver();
  }
  const q = await questionOf(item);
  if (!onCheck() || check.items[0] !== item) return undefined;
  if (q.gone || (q.kind === "stay" && q.checked && !item[2])) {                     // another answer has settled it
    check.items.shift();
    return showNext();
  }
  question = { ...q, streams: q.streams.map((s) => ({ ...s, on: true })) };
  drawCheck();
  for (const next of check.items.slice(1, 1 + AHEAD)) questionOf(next);
  return undefined;
}

// --- after a press -------------------------------------------------------------------------------

const who = () => byId("my-name")?.value || kept(NAME, check.who);

// `act` writes and gives {saved, note}; then the next question comes, and the line with its Undo.
async function answered(act, text) {
  const [item] = check.items, [kind, key] = item;
  let said;
  try {
    said = await act();
  } catch (e) {
    if (!(e instanceof Refused) || e.ask !== "reload") throw e;
    ahead.clear();
    await readQueue(check.first || undefined);
    await showNext();
    throw e;
  }
  const count = (d) => {
    const k = kindOf(kind);
    if (k) k.n -= d;
    check.done[kind] = (check.done[kind] || 0) + d;
  };
  check.fresh = false;
  ahead.delete(`${kind}/${key}`);
  if (item[2] && kind !== "one") history.replaceState(null, "", "#check");       // the address named this question, and it is answered
  if (kind === "one") {
    const there = new Promise((done) => { window.addEventListener("hashchange", done, { once: true }); });
    window.location.hash = `#streams/${key}`;
    await there;                                               // the way to a page clears the line below
    tell(said.note || text, Boolean(said.note), said.saved || undefined);
    return readBar();
  }
  check.items.shift();
  if (said.later) check.items.push(item);
  else count(1);
  await showNext();
  tell(said.note || text, Boolean(said.note), said.saved || said.later ? async () => {
    const state = said.later ? await ask("later", { kind, key, off: true }).then(() => null) : await ask("undo", { ids: [said.saved] });
    if (said.later) check.items = check.items.filter((i) => i !== item);
    else count(-1);
    ahead.delete(`${kind}/${key}`);
    check.items.unshift(item);
    await showNext();
    if (state) keep(state);
  } : undefined);
  readLater();
  return readBar();
}

// One answer can settle others or cut a stay in two: the list is read again when nobody presses for a while.
function readLater() {
  clearTimeout(rereading);
  rereading = setTimeout(async () => {
    if (!onCheck() || fixing || !question) return;
    const [now] = check.items;
    try {
      await readQueue(check.first || undefined);
    } catch (e) {
      if (!(e instanceof Refused)) throw e;
      return;
    }
    if (!now || check.items[0]?.join() === now.join()) return drawHead();
    check.items = [now, ...check.items.filter((i) => i[0] !== now[0] || i[1] !== now[1])];
    drawHead();
  }, QUIET_MS);
}

const later = () => answered(async () => ({ ...(await ask("later", { kind: question.kind, key: question.key })), later: true }), "It comes again at the end.");

// --- the page ----------------------------------------------------------------------------------------

function drawOver() {
  byId("page-check").replaceChildren(el("h2", { className: "question", id: "question", tabIndex: -1 }, "Nothing is left to check."),
    el("p", { className: "muted" }, "When new streams come, or a list says something new, it stands here again. ", el("a", { href: "#countries" }, "Countries"), " shows everything that was answered."));
}

function drawCheck() {
  const q = question, sub = subline(q);
  byId("page-check").replaceChildren(el("div", { id: "check-head" }),
    el("div", { className: "asks" }, el("h2", { className: "question", id: "question", tabIndex: -1 }, heading(q)), sub),
    ...(alone(q) ? [sides(q), strip(q)] : [photos(q)]), speaks(q), el("div", { id: "check-player" }), el("div", { id: "check-answer" }), foot());
  drawHead();
  drawAnswer();
  byId("question").focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

function drawHead() {
  const box = byId("check-head"), k = question && kindOf(question.kind);
  if (!box) return;
  if (!k) return box.replaceChildren(el("div", { className: "row" }, el("b", {}, "One stream"), el("span", { className: "gap" }), el("a", { href: `#streams/${question.key}` }, "Everything about this stream")));
  const done = check.done[k.kind] || 0, all = done + k.n, after = check.items.find(([kind]) => kind !== k.kind)?.[0], bar = el("div", { className: "so-far", ariaHidden: "true" }, el("div", {}));
  bar.firstChild.style.width = `${Math.max(2, Math.round((100 * done) / Math.max(1, all)))}%`;
  box.replaceChildren(el("div", { className: "row" }, el("b", {}, k.name), el("span", { className: "muted", id: "check-left" }, `${done + 1} of ${all}${after ? `, then ${kindOf(after).n} of another kind` : ""}`), el("span", { className: "gap" }),
    el("details", { id: "check-kinds" }, el("summary", {}, "Another kind first"), el("ul", { className: "list" }, ...check.kinds.filter((x) => x.n).map((x) => el("li", {},
      el("a", { href: `#check/${x.kind}`, ariaCurrent: x.kind === k.kind ? "true" : null }, el("b", {}, x.n.toLocaleString("en-US")), el("span", {}, x.name, el("span", { className: "muted small" }, x.about)))))))), bar);
}

const lands = (q) => q.parts.filter(([, code]) => code);
const sideNames = (r, said) => (!said ? "" : r.what === "country" ? inWords(said.split(" ").map(nameOf)) : r.what === "town" ? inWords(said.split("; ").map((t) => t.replace(/ [A-Z]{2}$/, ""))) : longDay(said));

function heading(q) {
  if (alone(q)) {
    const [[, , first], ...rest] = q.parts;
    if (q.kind === "one" && !lands(q).length) return "Where was this?";
    if (!rest.length || !rest[0][1]) return q.kind === "one" ? `${first}?` : `Only ${first}, or a second country?`;
    if (rest.some(([t]) => t === null)) return `From ${first} into ${rest.map(([, , n]) => n).join(" and ")}, but when?`;
    return `From ${first} into ${rest.map(([t, , n]) => `${n} at ${clock(t)}`).join(", then into ")}?`;
  }
  if (q.kind === "stay") return q.name ? `Was this ${q.name}?` : "In no country?";
  if (q.kind === "land") return `Was this ${inWords(q.codes.split(" ").map(nameOf))}?`;
  if (q.kind === "bare") return `Which town in ${q.name}?`;
  if (q.kind === "town") {
    const names = [...new Set(q.towns.filter((t) => t.noted || t.sure).map((t) => t.name))];
    return names.length ? `Was this ${names.length > 4 ? `${names.slice(0, 3).join(", ")} and ${names.length - 3} more towns` : inWords(names)}?` : `Which town in ${q.name}?`;
  }
  const ours = sideNames(q, q.ours), theirs = sideNames(q, q.theirs);
  return ours ? `${ours} or ${theirs}?` : `Was this ${theirs}?`;
}

function subline(q) {
  const { streams } = q, [s] = streams, n = streams.length;
  if (n > 1) return el("p", { className: "muted" }, `${plural(n, "stream")}, ${span(s.date, streams.at(-1).date)}. One press answers for all of them.`);
  const trip = q.trip ? `, ${q.trip.day ? `day ${q.trip.day} of ` : ""}${q.trip.title}` : "";
  return el("p", { className: "muted" }, `${longDay(s.date)}${trip}. ${s.title || "A stream without a title"} `, el("a", { href: `#streams/${s.video}` }, "Everything about this stream"));
}

// --- pictures and words --------------------------------------------------------------------------------

function photo(src, press, head, words) {
  const img = el("img", { src: `pictures/${src}`, alt: "", loading: "lazy" });
  return el("figure", {}, press ? button(img, press, { className: "photo", ariaLabel: `Play it: ${head} ${words}` }) : img, el("figcaption", {}, el("b", {}, head), " ", words));
}

const square = (i) => el("span", { className: `square part-${i % PHOTOS}`, ariaHidden: "true" });
const knows = (q) => q.parts.every(([t, code]) => t !== null && code);

// One stream: its pictures on both sides of the border, or in the order of the day while nobody knows the second.
function sides(q) {
  const [s] = q.streams, shots = (some) => el("div", { className: "photos" }, ...some.map((p) => photo(p.file, () => playAt(s.video, p.t), clock(p.t), p.text)));
  if (!q.pictures.length) return s.pic ? el("div", { className: "photos few" }, photo(`${s.video}.jpg`, () => playAt(s.video, 0), longDay(s.date), "no picture of a place in it")) : el("div", {});
  if (!knows(q) || q.parts.length === 1) return el("section", {}, el("h3", {}, q.parts.length === 1 && q.kind === "one" ? "In it" : "In the order of the day"), shots(q.pictures));
  return el("div", { className: "sides-of" }, ...q.parts.map(([t, code, name], i) => {
    const end = q.parts[i + 1]?.[0], there = q.towns.filter((x) => x.code === code && (x.noted || x.sure)).map((x) => x.name), when = i === 0 ? `until ${clock(end)}` : end === undefined ? `from ${clock(t)} on` : `${clock(t)} to ${clock(end)}`;
    return el("section", {}, el("div", { className: "side-head" }, square(i), el("h3", {}, name), el("span", { className: "muted" }, there.length ? `${when}, ${inWords(there)}` : when)), shots(q.pictures.filter((p) => p.part === i)));
  }));
}

// The stream as a line, each country in its colour.
function strip(q) {
  if (!q.length || !knows(q)) return el("div", {});
  const at = (t) => `${(100 * t) / q.length}%`, bar = el("div", { className: "strip-bar" }), box = el("div", { className: "strip", role: "img",
    ariaLabel: `The stream of ${clock(q.length)}: ${q.parts.map(([t, , name], i) => (i ? `from ${clock(t)} ${name}` : name)).join(", ")}` }, bar);
  q.parts.forEach(([t], i) => {
    const piece = el("div", { className: `part-${i % PHOTOS}` });
    piece.style.width = at((q.parts[i + 1]?.[0] ?? q.length) - t);
    bar.append(piece);
    if (!i) return;
    const mark = el("div", { className: "strip-mark" }), text = el("b", {}, clock(t));
    mark.style.left = text.style.left = at(t);
    box.append(mark, text);
  });
  box.append(el("span", { className: "begins" }, "0:00"), el("span", { className: "ends" }, clock(q.length)));
  return box;
}

function photos(q) {
  const have = q.streams.filter((s) => s.pic), few = have.length > PHOTOS ? Array.from({ length: PHOTOS }, (_, i) => have[Math.floor((i * (have.length - 1)) / (PHOTOS - 1))]) : have;
  if (few.length) return el("div", { className: `photos${few.length < 3 ? " few" : ""}` }, ...few.map((s) => photo(`${s.video}.jpg`, null, shortDay(s.date), s.title || s.video)));
  const some = q.streams.filter((s) => s.title).slice(0, PHOTOS);
  return some.length ? el("ul", { className: "titles" }, ...some.map((s) => el("li", {}, el("span", { className: "muted" }, `${shortDay(s.date)}: `), s.title))) : el("p", { className: "muted" }, "There is no picture and no title.");
}

function verdict(q) {
  if (q.kind === "border") return q.how === "said" ? "Somebody speaks of crossing a border. Most of the time it is only talk." : q.how === "two" ? "Two countries are noted, and nobody has said from when on it is the second one."
    : "The local model read that the streamer arrives in a second country.";
  if (q.kind === "stay") {
    const by = q.streams.find((s) => s.tick)?.tick;
    if (q.checked) return `${by ? `${by.by} checked it on ${longDay(by.day)}` : "Somebody checked it"}. Another answer here changes it.`;
    const says = q.says ? `${plural(q.says, "stream")} ${q.says === 1 ? "names" : "name"} it in the title, on the map or in clear words` : "No stream names it clearly";
    return `${says}${q.against ? `, ${q.against} ${q.against === 1 ? "names" : "name"} another one` : ""}.`;
  }
  if (q.kind === "land") return "These streams are not on YouTube. The other list says so, and until somebody here agrees they do not count for \"for the first time\".";
  if (q.kind === "town") return "Such a town is on the site already. What the stream says about hotels stays hidden until somebody says that it is right.";
  if (q.kind === "bare") return "What they say about hotels stays hidden until somebody writes down where it was. The town with the bed is the one that counts.";
  if (q.kind === "differ") {
    const where = q.spot && q.what === "country" ? `, ${q.spot.name}` : "";
    return `You have ${sideNames(q, q.ours) || "nothing"}. VODFrogs has ${sideNames(q, q.theirs)}${where}${q.far ? `, ${q.far.toLocaleString("en-US")} km away` : ""}.`;
  }
  return "";
}

function speaks(q) {
  const says = verdict(q), rows = (q.lines || []).map((l) => {
    const stream = q.streams.length > 1 ? `${shortDay(l.date)}, ` : "";
    return el("li", {}, button([icon(PLAY, true), clock(l.t)], () => playAt(l.video, l.t), { className: "link", ariaLabel: `Play it at ${clock(l.t)}` }), el("span", {}, `"${l.text}"`), el("span", { className: "muted small" }, `${stream}${FROM[l.by] || l.by}`));
  });
  return el("div", { className: "speaks" }, says ? el("p", {}, says) : null, rows.length ? el("ul", { ariaLabel: "What speaks for it" }, ...rows) : null);
}

// The minute itself, from YouTube, after a press. For one stream the second that plays can become the border.
function playAt(video, t) {
  const box = byId("check-player"), screen = el("div", { className: "screen" });
  crossing?.stop();
  box.replaceChildren(screen, el("div", { className: "row" }, alone(question) ? button("The border is here", () => borderAt(crossing.at), { id: "border-here" }) : null, button("Close the player", () => { crossing.stop(); box.replaceChildren(); })));
  crossing = makePlayer(screen, () => {});
  crossing.play(video, Math.max(0, Math.floor(t) - 5));
}

function borderAt(t) {
  if (!fixing) openChange();
  const rows = fixing.rows.filter((r) => !r.airport), r = rows.slice(1).find((x) => !x.from) || rows[1];
  if (r) r.from = clock(t);
  else fixing.rows.push({ code: "", name: "", from: clock(t), airport: false, towns: [] });
  drawAnswer();
  byId("change")?.scrollIntoView({ block: "nearest" });
}

// --- the answer -------------------------------------------------------------------------------------------

// A big button with its key; `says` is a second line in it.
function bigButton(text, key, act, props = {}) {
  const { says, ...more } = props, b = doing("", act, { "data-key": key, ...more, className: `press ${more.className || ""}` });
  b.append(el("span", {}, text, says ? el("span", { className: "small" }, says) : null), key ? el("kbd", { ariaHidden: "true" }, key) : "");
  return b;
}

function drawAnswer() {
  const focus = document.activeElement?.id, q = question;
  byId("check-answer").replaceChildren(fixing ? changePanel() : q.kind === "bare" ? bareAnswer(q) : el("div", { className: "presses" }, ...presses(q)));
  if (fixing) drawRows();
  if (focus) byId(focus)?.focus();
}

const CHANGE = () => bigButton("Change", "C", openChange, { id: "press-change" });
const LATER = () => bigButton("Later", "L", later, { id: "press-later" });
const videosOf = (q) => q.streams.map((s) => s.video);

function presses(q) {
  if (q.kind === "differ") return differPresses(q);
  if (q.kind === "land") return [bigButton("Right", "R", () => sayWhere(q.codes.split(" ").map((c) => [c, false])), { className: "go", id: "press-right" }), CHANGE(), LATER()];
  if (q.kind === "stay" || q.kind === "town") {
    const others = q.kind === "stay" ? q.others : [];
    return [bigButton("Right", "R", () => sayWhere(q.code ? [[q.code, false]] : [], q.towns.filter((t) => t.noted || t.sure)), { className: "go", id: "press-right" }),
      ...others.map((o, i) => bigButton(o.name, String(i + 1), async () => sayWhere([[o.code, false]], (await ask("towns", { videos: videosOf(q), code: o.code })).towns.filter((t) => t.noted || t.sure), o.name))), CHANGE(), LATER()];
  }
  if (q.kind === "one") return [CHANGE()];
  const [first, ...rest] = lands(q);
  if (!rest.length) return [bigButton(`Only ${first[2]}`, "R", () => sayParts([[0, first[1]]], first[2]), { className: "go", id: "press-right" }), bigButton("There is a border", "C", openChange, { id: "press-change" }), LATER()];
  if (!knows(q)) return [bigButton("Say when", "C", openChange, { className: "go", id: "press-change" }), LATER()];
  return [bigButton("Right", "R", () => sayParts(q.parts.map(([t, code]) => [t, code])), { className: "go", id: "press-right" }), CHANGE(), LATER()];
}

const secondOf = (t) => (typeof t === "number" ? t : seconds(t) ?? 0);
const partsText = (parts) => parts.map(([t, code], i) => (i ? `then ${nameOf(code)}` : parts.length > 1 && parts[1][0] !== null ? `${nameOf(code)} until ${clock(secondOf(parts[1][0]))}` : nameOf(code))).join(", ");
const townsOut = (some, videos) => some.map((t) => ({ code: t.code, name: t.name, at: t.at, videos: t.videos.filter((v) => videos.includes(v)) })).filter((t) => t.videos.length);

// These streams were in these countries, and in these towns of them.
function sayWhere(codes, towns, name) {
  const videos = videosOf(question), n = plural(videos.length, "stream");
  return answered(() => ask("said", { videos, codes, who: who(), ...(towns ? { towns: townsOut(towns, videos) } : {}) }), `${name || inWords(codes.map(([c]) => nameOf(c))) || "No country"}: ${n}.`);
}

function sayParts(parts) {
  const [video] = videosOf(question), codes = new Set(parts.map(([, c]) => c));
  return answered(() => ask("said", { videos: [video], parts, codes: question.airports.map((c) => [c, true]), who: who(), towns: townsOut(question.towns.filter((t) => codes.has(t.code) && (t.noted || t.sure)), [video]) }), `${partsText(parts)}.`);
}

function differPresses(q) {
  const videos = videosOf(q), ours = sideNames(q, q.ours), theirs = sideNames(q, q.theirs), n = plural(videos.length, "stream");
  const say = (act, text, town) => () => answered(() => ask("differ", { videos, what: q.what, theirs: q.theirs, do: act, who: who(), ...(town ? { town: { code: town.code, name: town.name, at: town.at } } : {}) }), text);
  const town = q.what === "town", unknown = town && !q.spot;
  return [bigButton(ours || (town ? "No town" : "Leave it"), "1", say("ours", "Yours stays."), { says: "yours" }),
    bigButton(theirs + (q.spot && q.what === "country" ? `, ${q.spot.name}` : ""), "2", say("theirs", `${theirs}: ${n}.`), { says: unknown ? "VODFrogs; in no list of towns" : "VODFrogs", disabled: unknown }),
    town && q.ours && q.spot ? bigButton("Both", "3", say("town", `Both: ${n}.`, q.spot), { says: "it was in both" }) : null, q.what === "day" ? null : CHANGE(), LATER()].filter(Boolean);
}

// --- a stream without a town -------------------------------------------------------------------------------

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

const townSays = (t, streams) => (t.shut ? SHUT[t.shut] : comesBack(t, streams) ? "came back here, stays hidden" : "hotel talk shows again");

function bareAnswer(q) {
  const on = () => q.streams.filter((s) => s.on), other = el("input", { type: "text", id: "bare-other", ariaLabel: "Another town", placeholder: "another town", autocomplete: "off" });
  const put = (t) => answered(() => ask("town", { videos: on().map((s) => s.video), town: { code: q.code, name: t.name, at: t.at }, who: who() }),
    `${t.name}: ${plural(on().length, "stream")}. ${t.shut || comesBack(t, q.streams) ? "What they say about hotels stays hidden." : "What they say about hotels shows after \"Put them on the site\"."}`).then(() => (q.streams.every((s) => s.on) ? undefined : readCheck()));
  const find = doing("Look it up", async () => {
    if (!other.value.trim()) return other.focus();
    const { meant } = await ask("named", { videos: videosOf(q), code: q.code, name: other.value });
    q.towns = [...meant, ...q.towns.filter((t) => !meant.some((m) => m.name === t.name && m.at.join() === t.at.join()))];
    drawAnswer();
    return byId("check-answer").querySelector(".press")?.focus();
  });
  other.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); find.click(); } });
  return el("div", {}, el("div", { className: "presses", role: "group", ariaLabel: `Towns of ${q.name}` }, ...q.towns.map((t, i) => bigButton(t.name, i < 9 ? String(i + 1) : "", () => put(t), { says: townSays(t, q.streams), disabled: !on().length, title: t.why ? `"${t.why}"` : "" })), LATER()),
    el("div", { className: "row" }, other, find), q.streams.length > 1 ? picker(q.streams.filter((s) => s.on).length, (s) => s.on, (s, yes) => { s.on = yes; }) : null);
}

// Which of the streams an answer is for.
function picker(n, has, set) {
  const { streams } = question, all = streams.length, turn = (yes) => () => { streams.forEach((s, i) => set(s, yes(i))); drawAnswer(); };
  return el("details", { className: "picker", open: opened.has("picker"), ontoggle: (e) => { if (e.target.open) opened.add("picker"); else opened.delete("picker"); } }, el("summary", {}, n === all ? `For all ${all} streams` : `For ${n} of ${all} streams`),
    el("p", { className: "muted small" }, "The others are asked for again."),
    el("div", { className: "row" }, button("All of them", turn(() => true)), button("None", turn(() => false))),
    el("ul", { className: "list" }, ...streams.map((s, i) => {
      const on = el("input", { type: "checkbox", id: `for-${s.video}`, checked: has(s), onchange: () => { set(s, on.checked); drawAnswer(); } });
      return el("li", { className: "row" }, el("label", { className: "text" }, on, el("span", { className: "muted" }, `${shortDay(s.date)}: `), s.title || s.video),
        button("Only this one", turn((k) => k === i), { ariaLabel: `Only this one: ${s.title || s.video}, ${shortDay(s.date)}` }), i && i < all - 1 ? button("Up to here", turn((k) => k <= i), { ariaLabel: `Up to here: ${s.title || s.video}, ${shortDay(s.date)}` }) : null);
    })));
}

// --- "Change" ---------------------------------------------------------------------------------------------------

function openChange() {
  const q = question, row = (code, from = "") => ({ code, name: code ? nameOf(code) : "", from, airport: false, towns: [] });
  let rows;
  if (alone(q)) rows = [...q.parts.map(([t, code]) => row(code, t ? clock(t) : "")), ...q.airports.map((c) => ({ ...row(c), airport: true }))];
  else if (q.kind === "stay" || q.kind === "town") rows = q.code ? [row(q.code)] : [];
  else if (q.kind === "land") rows = q.codes.split(" ").map((c) => row(c));
  else rows = q.what === "country" ? (q.ours || q.theirs).split(" ").map((c) => row(c)) : [row(q.theirs.slice(-2))];
  if (alone(q) && rows.filter((r) => !r.airport).length === 1 && q.kind === "border") rows.push(row(""));
  fixing = { rows, picked: new Set(videosOf(q)), asked: new Set() };
  for (const t of q.kind === "differ" ? [] : q.towns || []) {
    rows.find((r) => r.code === t.code)?.towns.push({ ...t, on: t.noted || t.sure });
    fixing.asked.add(t.code);
  }
  drawAnswer();
  byId("change").querySelector("input, button")?.focus();
  for (const r of rows) if (r.code && !fixing.asked.has(r.code)) townsFor(r).catch((e) => tell(e.message, true));
}

const forVideos = () => question.streams.map((s) => s.video).filter((v) => fixing.picked.has(v));

// What titles, chapters and the file say about towns of a country that was only now picked.
async function townsFor(r) {
  const { code } = r, open = fixing;
  if (open.asked.has(code)) return;
  open.asked.add(code);
  const said = await ask("towns", { videos: videosOf(question), code });
  if (fixing !== open || r.code !== code) return;
  r.towns = [...said.towns.map((t) => ({ ...t, on: t.noted || t.sure })), ...r.towns.filter((t) => !said.towns.some((s) => s.name === t.name && s.at.join() === t.at.join()))];
  drawRows();
}

// The countries of the panel anew. "Save" stays as it is: a press on it takes the name that was typed, and a
// button that is replaced meanwhile gets no click.
function drawRows() {
  const { rows } = fixing, n = forVideos().length, stays = rows.filter((r) => !r.airport), names = [...new Map(stays.filter((r) => r.code).map((r) => [r.code, r])).values()], focus = document.activeElement?.id;
  byId("change-rows").replaceChildren(...rows.map((r, i) => changeRow(r, i, n === 1 ? stays.indexOf(r) : -1)), rows.length ? "" : el("p", { className: "muted" }, "No country: at sea, or in the air."));
  byId("change-only").replaceChildren(...(names.length > 1 ? names.map((r) => doing(`Only ${r.name}`, () => { fixing.rows = [{ ...r, from: "" }, ...rows.filter((x) => x.airport)]; return saveChange(); }, { className: "link" })) : []));
  if (focus) byId(focus)?.focus();
}

function changePanel() {
  const { rows } = fixing, q = question, n = forVideos().length;
  const box = el("section", { id: "change" }, el("h3", {}, n === 1 ? "Where was it, and from when?" : "Where was it?"),
    el("div", { id: "change-rows" }),
    q.streams.length > 1 ? picker(n, (s) => fixing.picked.has(s.video), (s, yes) => (yes ? fixing.picked.add(s.video) : fixing.picked.delete(s.video))) : null,
    el("div", { className: "row" }, bigButton("Save, next one", "", saveChange, { className: "go", id: "change-save", disabled: !n }), bigButton("Leave it", "", () => { fixing = null; drawAnswer(); byId("press-change")?.focus(); }, { id: "change-leave" }),
      el("span", { className: "gap" }), button("Add a country", () => { rows.push({ code: "", name: "", from: "", airport: false, towns: [] }); drawAnswer(); byId(`land-${rows.length - 1}`)?.focus(); }, { className: "link", id: "change-add" }), el("span", { id: "change-only" })),
    el("datalist", { id: "countries" }, ...check.world.map(([, name]) => el("option", { value: name }))));
  box.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); byId("change-leave").click(); } });
  return box;
}

// `k`: the how-manieth country of one stream it is, -1 when the answer is for several streams.
function changeRow(r, i, k) {
  const name = r.name || "The next country", chips = r.towns.filter((t) => t.on), weak = r.towns.filter((t) => !t.on && !t.gone).slice(0, 4);
  const land = el("input", { type: "text", id: `land-${i}`, placeholder: "country", ariaLabel: "Country", autocomplete: "off", value: r.typed || "", oninput: () => { r.typed = land.value; }, onchange: () => { if (takeLand(r)) { drawRows(); townsFor(r).catch((e) => tell(e.message, true)); } } });
  land.setAttribute("list", "countries");
  const from = el("input", { type: "text", id: `from-${i}`, className: "time", value: r.from, placeholder: "h:mm:ss", ariaLabel: `${name}, from when on`, autocomplete: "off", oninput: () => { r.from = from.value; } });
  const town = el("input", { type: "text", id: `town-${i}`, placeholder: "another town", ariaLabel: `Another town in ${name}`, autocomplete: "off", value: r.town || "", oninput: () => { r.town = town.value; } });
  town.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); takeTown(r).then(() => { drawAnswer(); byId(`town-${i}`)?.focus(); }, (err) => tell(err.message, true)); } });
  const airport = el("input", { type: "checkbox", id: `airport-${i}`, checked: r.airport, onchange: () => { r.airport = airport.checked; drawAnswer(); } });
  return el("div", { className: "change-row" }, r.airport ? el("span", { className: "square", ariaHidden: "true" }) : square(Math.max(0, k)), r.code ? el("b", {}, r.name) : land,
    r.airport || k < 0 ? null : el("span", { className: "when" }, el("span", { className: "muted" }, "from "), k ? from : "the start"),
    ...(r.airport || !r.code ? [] : [...chips.map((t) => el("span", { className: "chip", title: t.shut ? SHUT[t.shut] : t.line ? `"${t.line.text}"` : "" }, t.name, button("\u00d7", () => { t.on = false; t.gone = true; drawAnswer(); }, { ariaLabel: `Take ${t.name} out` }))),
      ...weak.map((t) => button(`+ ${t.name}`, () => { t.on = true; drawAnswer(); }, { className: "maybe", title: t.line ? `"${t.line.text}"` : "", ariaLabel: `Add ${t.name}, a guess` })), town]),
    el("span", { className: "gap" }), el("label", { className: "small" }, airport, "only an airport"), button("\u00d7", () => { fixing.rows.splice(i, 1); drawAnswer(); byId("change-save")?.focus(); }, { className: "link", ariaLabel: `Take ${name} away` }),
    r.meant ? el("div", { className: "row meant" }, el("span", { className: "small" }, "Which one? "), ...r.meant.map((t) => button(`${t.name}, ${t.people.toLocaleString("en-US")} people`, () => { addTown(r, t); drawAnswer(); }, { ariaLabel: `${t.name} at ${t.at[0]}, ${t.at[1]}, ${t.people.toLocaleString("en-US")} people` }))) : null);
}

// The name of a country that was typed; false when it is none.
function takeLand(r) {
  const text = (r.typed || "").trim(), found = check.world.find(([, name]) => name.toLowerCase() === text.toLowerCase());
  if (!found) {
    if (text) tell(`"${text}" is not in the list of countries.`, true);
    return false;
  }
  tell("");
  [r.code, r.name] = found;
  r.typed = "";
  return true;
}

function addTown(r, t) {
  const same = r.towns.find((o) => o.name === t.name && o.at.join() === t.at.join()), videos = forVideos();
  if (same) Object.assign(same, { on: true, gone: false, videos: [...new Set([...same.videos, ...videos])] });
  else r.towns.push({ ...t, videos, on: true });
  r.town = "";
  r.meant = null;
}

async function takeTown(r) {
  if (!r.town?.trim()) return true;
  const { meant } = await ask("towns", { videos: forVideos(), code: r.code, name: r.town });
  tell("");
  if (meant.length > 1) {
    r.meant = meant;
    return false;
  }
  addTown(r, meant[0]);
  return true;
}

// What was typed and not taken yet counts too: nobody has to press Enter first.
async function saveChange() {
  const { rows } = fixing, videos = forVideos(), q = question;
  fixing.rows = rows.filter((r) => r.code || r.typed?.trim());
  for (const r of fixing.rows) {
    if (!r.code && !takeLand(r)) return byId(`land-${fixing.rows.indexOf(r)}`)?.focus();
    if (!(await takeTown(r))) {
      drawAnswer();
      return tell(`"${r.town}" can be several towns. Pick one.`, true);
    }
  }
  const stays = fixing.rows.filter((r) => !r.airport), away = fixing.rows.filter((r) => r.airport).map((r) => [r.code, true]), one = videos.length === 1 && stays.length;
  const parts = stays.map((r, i) => [i ? r.from.trim() || null : 0, r.code]), towns = stays.flatMap((r, i) => (stays.findIndex((x) => x.code === r.code) === i ? r.towns.filter((t) => t.on) : []));
  const some = videos.length < q.streams.length;
  await answered(() => ask("said", { videos, who: who(), codes: one ? away : [...stays.map((r) => [r.code, false]), ...away], towns: townsOut(towns, videos), ...(one ? { parts } : {}), ...(q.kind === "differ" ? { differ: [q.what, q.theirs] } : {}) }),
    one ? `${partsText(parts)}.` : `${inWords(stays.map((r) => r.name)) || "No country"}: ${plural(videos.length, "stream")}.`);
  return some ? readCheck() : undefined;                       // the rest of them is asked next
}

// --- who answers, the keys and the quicker way --------------------------------------------------------------------

function foot() {
  const name = el("input", { type: "text", id: "my-name", maxLength: 40, value: kept(NAME, check.who), autocomplete: "off", oninput: () => keepIt(NAME, name.value) });
  const keys = el("input", { type: "checkbox", id: "my-keys", checked: kept(KEYS, "yes") === "yes", onchange: () => keepIt(KEYS, keys.checked ? "yes" : "no") });
  const quick = ["stay", "town"].includes(question.kind) && check.sheets.length ? el("p", { className: "small" }, "Quicker: a whole year on one sheet. ", ...check.sheets.toReversed().flatMap(([y, n]) => [el("a", { href: `#countries/${y}`, ariaLabel: `The sheet of ${y}: ${plural(n, "stay")}` }, y), " "])) : null;
  return el("footer", { className: "check-foot muted small" }, el("label", {}, "Your name stands beside each answer ", name), el("label", {}, keys, "Keys: R right, C change, L later, U undo, and the numbers"), quick);
}

// Single keys, only on this page, never while somebody types, and they can be switched off.
document.addEventListener("keydown", (e) => {
  if (!onCheck() || !question || e.ctrlKey || e.metaKey || e.altKey || e.repeat || kept(KEYS, "yes") !== "yes") return;
  if (e.target.matches("input:not([type=checkbox]), textarea, select")) return;
  const key = e.key.toUpperCase();
  if (key === "U") document.querySelector("#said button")?.click();
  else if (/^[RCL1-9]$/.test(key)) document.querySelector(`#check-answer [data-key="${key}"]`)?.click();
});
