// Shared page helpers - loaded by every page. Keep deps zero; plain globals
// (no modules) so the pages stay build-free. White-label: no product names here.
"use strict";

// The operator may let another page open first; this one stays where it is for every link with something behind it.
if (document.documentElement.dataset.first && !location.search && !location.hash) location.replace(document.documentElement.dataset.first);

// The single deep-link helper. Swap this one line for a self-hosted player later.
function ytLink(id, t) {
  return `https://youtu.be/${id}?t=${Math.floor(t || 0)}`;
}

function fmtTs(s) {
  s = Math.floor(s || 0);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  const mm = String(m).padStart(2, "0"), ss = String(sec).padStart(2, "0");
  return `${h}:${mm}:${ss}`;  // always with hours: a column of times lines up
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// --- theme: auto (follow OS) | dark | light, persisted; shared by both pages -----
const THEME_KEY = "theme";
const THEME_CYCLE = ["auto", "dark", "light"];

function getTheme() {
  const t = localStorage.getItem(THEME_KEY);
  return THEME_CYCLE.includes(t) ? t : "auto";
}

function prefersDark() {
  return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
}

// The concrete light|dark after resolving "auto" against the OS.
function resolvedTheme() {
  const t = getTheme();
  return t === "auto" ? (prefersDark() ? "dark" : "light") : t;
}

function applyTheme() {
  const r = resolvedTheme();
  document.documentElement.dataset.theme = r;
  document.dispatchEvent(new CustomEvent("themechange", { detail: { theme: r } }));
}

function cycleTheme() {
  const next = THEME_CYCLE[(THEME_CYCLE.indexOf(getTheme()) + 1) % THEME_CYCLE.length];
  localStorage.setItem(THEME_KEY, next);
  applyTheme();
  return next;
}

// Add a toggle button; its label and tooltip name the *chosen* mode (auto/dark/light).
function mountThemeToggle(el) {
  const names = { auto: word("theme: auto (click to change)"), dark: word("theme: dark (click to change)"), light: word("theme: light (click to change)") };
  function paint() {
    el.title = say(names[getTheme()]);
    el.setAttribute("aria-label", el.title);
  }
  el.addEventListener("click", () => { cycleTheme(); paint(); });
  if (window.matchMedia) {
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
      if (getTheme() === "auto") applyTheme();
    });
  }
  paint();
}

applyTheme(); // set data-theme ASAP (before first paint of the rest)

// --- the queue for the site's data files ----------------------------------------

// Whatever a page reads goes through here. At most FILES_AT_ONCE files are under way, the rest waits in
// the order it was asked for. 429: too many visitors, so the whole page pauses and then asks
// again, the oldest question first. 503 with a Retry-After: the site was closed by hand.
// 502, 504 or no answer at all: the server is away, for a new start or for longer, and the page waits in the same
// way (D-262). Only for what is read: a change that is sent twice could arrive twice.
const FILES_AT_ONCE = 6;
const LONG_AWAY_S = 600;
const queue = { asked: 0, jobs: [], running: 0, refused: 0, since: 0, until: 0, closed: false };

// Seconds until the page asks again: `been` is how long it has waited so far, `said` what the
// server asked for, `dice` 0 to 1. Who has waited longer asks more often.
function queuePause(been, said, dice) {
  const most = been < 6 ? 60 : been < 15 ? 2 : 1;
  return Math.min(said > 0 ? said : 3, most) * (0.8 + 0.4 * dice);
}

// Like fetch, answered when the last byte is there. `timeout`: milliseconds for one try, without
// the waiting. `accept(r)` sees the answer before its body is read and may throw.
// `patient`: wait for a server that is away; the site's own data always does.
function askData(url, { signal, timeout, accept, patient = url.startsWith("data/"), ...options } = {}) {
  return new Promise((done, fail) => {
    const job = { n: queue.asked++, url, signal, timeout, accept, patient, options, done, fail, refused: false };
    if (signal) {
      signal.addEventListener("abort", () => {              // nobody waits for it any more
        const at = queue.jobs.indexOf(job);
        if (at < 0) return;
        queue.jobs.splice(at, 1);
        answered(job);
        fail(signal.reason);
      });
    }
    queue.jobs.push(job);
    askNext();
  });
}

function askNext() {
  if (queue.closed) for (const job of queue.jobs.splice(0)) job.fail(new Error(closedText()));
  while (!queue.until && queue.running < FILES_AT_ONCE && queue.jobs.length) {
    queue.running++;
    askOne(queue.jobs.shift()).finally(() => {
      queue.running--;
      askNext();
    });
  }
}

async function askOne(job) {
  let r, answer;
  try {
    r = await fetch(job.url, { ...job.options, signal: job.timeout ? AbortSignal.timeout(job.timeout) : job.signal });
    if (r.status === 429) return waitInLine(job, Number(r.headers.get("Retry-After")));
    if (job.patient && (r.status === 502 || r.status === 504)) return waitInLine(job, 0, true);
    if (r.status === 503 && r.headers.has("Retry-After")) {
      queue.closed = true;
      sayQueue(closedText());
      throw new Error(closedText());
    }
    if (job.accept) job.accept(r);
    answer = new Response(await r.arrayBuffer(), { status: r.status, headers: r.headers });
  } catch (e) {
    if (r && r.body && !r.bodyUsed) r.body.cancel().catch(() => {});       // the rest is not wanted
    if (!r && job.patient && e instanceof TypeError && location.protocol !== "file:") return waitInLine(job, 0, true);
    answered(job);
    job.fail(r && r.ok && !job.accept ? new CutOff() : e);
    return;
  }
  answered(job);
  job.done(answer);
}

class CutOff extends Error {}        // the answer began and its end never came

function waitInLine(job, said, away = false) {
  if (!job.refused) queue.refused++;
  job.refused = true;
  queue.jobs.push(job);
  queue.jobs.sort((a, b) => a.n - b.n);
  if (queue.until || queue.closed) return;                  // asked before this pause began
  const now = performance.now() / 1000;
  queue.since = queue.since || now;
  const been = now - queue.since;
  // away: the longer it takes, the less often, for everybody comes back at the same moment
  queue.until = now + (away ? Math.min(3 + been / 20, 20) * (0.7 + 0.6 * Math.random()) : queuePause(been, said, Math.random()));
  const go = () => {
    clearTimeout(next);
    queue.until = 0;
    askNext();
  };
  const next = setTimeout(go, (queue.until - now) * 1000);
  document.documentElement.classList.remove("waiting");     // say.js hides the page until it has its words
  if (typeof say !== "function") return sayQueue("Quick maintenance, brb in a few. No need to reload.");      // say.js itself is what did not come
  if (!away) return sayQueue(say("Many people are here right now. You are in the queue, this page goes on by itself."));
  if (navigator.onLine === false) return sayQueue(say("Looks like your internet is gone. No need to reload once it is back."));
  if (been < LONG_AWAY_S) return sayQueue(say("Quick maintenance, brb in a few. No need to reload."));
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = say("Try now");
  b.addEventListener("click", go, { once: true });
  sayQueue(say("Still not back, sorry! No need to reload, or come by later."), b);
}

// The answer for a script or a style sheet that did not come: true once the server has it. It waits for a server that is away.
async function serverHas(file) {
  try {
    return (await askData(file, { patient: true, cache: "no-store" })).ok;
  } catch (_) {
    return false;
  }
}

// A page without one of its files did not begin, so nothing is lost when it loads itself again. Once a minute at
// most: a file that comes and still does not run would go on for ever.
const missed = new Set();            // while one is waited for, what fails without it is no news
async function beginAgain(file) {
  if (missed.has(file)) return;
  missed.add(file);
  const last = "vods-again", now = Date.now(), giveUp = () => {
    missed.delete(file);
    showFailure(`${file.split("/").pop()}: not there`);
  };
  if (!(await serverHas(file))) return giveUp();
  let before = now;
  try {
    before = Number(sessionStorage.getItem(last));
    sessionStorage.setItem(last, String(Date.now()));
  } catch (_) { /* no storage: it says so instead */ }
  if (now - before < 60_000) return giveUp();
  location.reload();
}

function answered(job) {
  if (!job.refused) return;
  job.refused = false;
  if (--queue.refused) return;
  queue.since = 0;
  if (!queue.closed) sayQueue("");
}

const closedText = () => say("Closed for the moment. Please come back later.");

// The one line of the queue under the header; no text takes it away.
function sayQueue(text, ...more) {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => (queue.refused || queue.closed) && sayQueue(text, ...more), { once: true });
    return;
  }
  let box = document.getElementById("queue");
  if (!text) return box && box.remove();
  if (!box) {
    box = document.createElement("div");
    box.id = "queue";
    box.setAttribute("role", "status");
    underHeader(box);
  }
  box.replaceChildren(text, ...more.flatMap((e) => [" ", e]));
}

// --- the site's data files ------------------------------------------------------

// One file of data/, read. `none` is what a file means that is not there; without it a missing
// file is an error, and every error says in words what happened.
async function loadData(path, none) {
  await wordsReady;                 // so nothing is said before the page knows its language
  let r;
  try {
    r = await askData(`data/${path}`);
  } catch (e) {
    if (queue.closed) throw e;
    if (e instanceof CutOff) throw new Error(say("{file}: broken or cut off", { file: path }));
    throw new Error(location.protocol === "file:" ? say("this page needs a web server; a browser reads no data from a folder")
      : say("no connection ({file})", { file: path }));
  }
  if (r.status === 404 && none !== undefined) return none;
  if (!r.ok) throw new Error(r.status === 404 ? say("{file}: not there", { file: path }) : `${path}: ${r.status}`);
  try {
    const said = await r.json();
    if (path === "videos.json") for (const [id, v] of Object.entries(said)) Object.defineProperty(v, "id", { value: id });        // for videoLink
    return said;
  } catch (_) {
    throw new Error(say("{file}: broken or cut off", { file: path }));
  }
}

// A line of the page about itself.
function underHeader(box) {
  document.querySelector("header").after(box);
}

// Whatever a page did not expect: it says so above its content instead of staying empty.
function showFailure(what) {
  if (document.getElementById("failure") || queue.closed || missed.size) return;            // the first one is the cause
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => showFailure(what));
    return;
  }
  const box = document.createElement("div"), again = document.createElement("button");
  box.id = "failure";
  box.setAttribute("role", "alert");
  // say.js itself may be what did not load
  const words = typeof say === "function" ? [say("A part of this page did not load: {what}.", { what }), say("Try again")]
    : [`A part of this page did not load: ${what}.`, "Try again"];
  box.append(`${words[0]} `, again);
  again.type = "button";
  again.textContent = words[1];
  again.addEventListener("click", () => location.reload());
  underHeader(box);
}
window.addEventListener("unhandledrejection", (e) => showFailure(e.reason instanceof Error ? e.reason.message : String(e.reason)));
// Our own scripts only: a browser's extensions fail on every page. `true`: a script or a style
// sheet that is not there tells only itself, not the window.
window.addEventListener("error", (e) => {
  const file = e.target.src || (e.target.rel === "stylesheet" && e.target.href);
  if (e.target.tagName === "SCRIPT" || (e.target.tagName === "LINK" && file)) { if (!e.target.dataset.later) beginAgain(file); }
  else if (e.error && (e.filename || "").startsWith(location.origin)) showFailure(e.message);
}, true);

// The style sheet stands before this script, so its failure is over before anybody listens: it is empty then.
document.addEventListener("DOMContentLoaded", () => {
  const link = document.querySelector('link[href="app.css"]');
  if (link && !(link.sheet && link.sheet.cssRules.length)) beginAgain(link.href);
}, { once: true });

// --- page furniture shared by the pages ----------------------------------------

let features = {};      // meta.json's switches; one that is not there is on
let known = { meta: {}, collections: {} };      // for what is loaded later: suggest.js

// Title, footer and theme button; `page` names the page in the browser tab. The Map tab
// shows only when some trip has a route to draw or a country is known.
function mountPage(meta, page, collections) {
  features = meta.features || {};
  for (const el of document.querySelectorAll("[data-icon]")) iconed(el, el.dataset.icon);
  for (const c of Object.values(collections)) if (c.found) c.title = foundTitle(c);
  known = { meta, collections };
  document.getElementById("nav-moments").hidden = !meta.moments && !keptList().items.length;
  const tab = document.getElementById("nav-trips");
  tab.hidden = !meta.recap;                        // "Series" for a channel that does not travel
  tab.lastChild.data = say(Object.values(collections).some((c) => c.kind === "trip") ? "Trips" : "Series");
  document.getElementById("nav-years").hidden = !meta.years;
  document.getElementById("nav-ideas").hidden = features.ideas !== true;
  if (features.send === true && kept("team", false)) {                     // who was here as one of the team once, in this browser: send.js
    const team = iconed(pageLink("team.html", say("Team")), "people");
    if (document.getElementById("team-page")) team.setAttribute("aria-current", "page");
    document.querySelector("header nav").append(" ", team);
  }
  document.getElementById("nav-stats").hidden = Boolean(meta.years);       // the page of the years has its numbers
  document.getElementById("nav-map").hidden =
    !meta.countries && !Object.values(collections).some((c) => c.has_geo);
  const title = meta.site.title || say("Archive");
  document.title = page ? `${say(page)} — ${title}` : title;
  document.getElementById("site-title").textContent = title;      // the export wrote it there already; this one is in the visitor's language
  document.documentElement.dataset.ready = "";                    // the settings are read: the tests wait for it
  mountFooter(meta, collections);
  mountThemeToggle(document.getElementById("theme-toggle"));
  if (features.random !== false && (meta.moments || meta.chapters)) mountRandom(meta);
  if (features.feedback === true) mountFeedback();
  document.getElementById("theme-toggle").before(languageButton());
  if (meta.live) loadLater("live.js").then(() => mountLive(meta.live));
  if (features.send === true && new URLSearchParams(location.search).has("login")) needSend().then(() => loginFailed());
  else if (features.send === true) sendWhatWaited();
}

const needSend = () => (typeof askTeam === "function" ? Promise.resolve() : loadLater("send.js"));      // some pages have it from the start

// Back from Discord after a press on "Log in with Discord and send it" (suggest.js). What the login was for is taken out
// first, so that a reload sends nothing twice, and before another part of the page reads it (afterLogin).
function sendWhatWaited() {
  let which = null;
  try {
    which = (JSON.parse(sessionStorage.getItem(here("login"))) || {}).send;
    if (which) sessionStorage.removeItem(here("login"));
  } catch (_) { /* a browser that keeps nothing: the page says it at "My suggestions" */ }
  if (which) Promise.all([loadLater("suggest.js"), needSend()]).then(() => sendAfterLogin(which));
}

// The map fills its page and has none.
function mountFooter(meta, collections) {
  const footer = document.getElementById("site-footer"), who = meta.site.made_by, own = document.getElementById("elsewhere");
  if (!footer) return;
  const theirs = (meta.from || []).map(([name, href]) => Object.assign(elem("a", "", name), { href, target: "_blank", rel: "noopener" }));
  const thanks = elem("p");
  if (theirs.length) thanks.append(...sayParts("Streams that YouTube does not have, and many towns: from {name}. Thank you!", { name: theirs[0] }));
  const fan = elem("p", "", who && say("Unofficial, made by a fan. Should something go away? Tell {name}.", { name: who }));
  if (who && features.feedback === true) fan.append(" ", awayButton());
  footer.replaceChildren(siteMap(meta, collections, own ? [...own.children] : []), ...(theirs.length ? [thanks] : []),
    ...(meta.site.footer ? [elem("p", "", meta.site.footer)] : []), ...(who ? [fan] : []), ...(meta.site.made_with ? [madeWith(meta.site.made_with)] : []));
  footer.hidden = false;
}

// "Made with NAME", and the sign of each place that has its code (D-254); only where the operator wrote it into the settings.
function madeWith({ name, ...at }) {
  const line = elem("p", "", say("Made with {name}", { name }));
  line.id = "made-with";
  for (const place of ["github", "zabagit"].filter((p) => at[p])) {        // GitHub first: people report faults there
    const href = at[place], a = Object.assign(elem("a"), { href, target: "_blank", rel: "noopener noreferrer", title: say("{name} on {place}", { name, place: place === "github" ? "GitHub" : new URL(href).host }) });
    a.setAttribute("aria-label", a.title);
    a.append(signOf(place));
    line.append(a);
  }
  return line;
}

// The bottom of every page: what this archive has, in groups, and how it works (D-212). `own`: the operator's links.
// The list of streams has the address of its tab, which is another one where the globe opens first.
function siteMap(meta, collections, own) {
  const some = Object.values(collections), nav = elem("nav", "site-map"), help = [["help.html", say("How this site works")], meta.news && ["news.html", say("What's new")], features.send === true && meta.countries && ["country.html?idea", say("Send an idea")], meta.feed && [meta.feed, say("New streams as a feed")], features.send === true && ["team.html", say("For the team")]];
  const groups = [
    [say("Find"), [[document.querySelector("header nav a").getAttribute("href"), say("Streams")], ["words.html", say("Words")], meta.moments && ["moments.html", say("Moments")]]],
    [say("Places"), [meta.countries && ["map.html?v=countries", say("The countries")], some.some((c) => c.has_geo) && ["map.html?v=trips", say("Trips on the map")],
      meta.recap && ["trip.html", say(some.some((c) => c.kind === "trip") ? "Trips" : "Series")]]],
    [say("Numbers"), meta.years ? [["year.html", say("Years")], ["year.html#years-numbers", say("Numbers of all years")]] : [["stats.html", say("Stats")]]],
    [say("To play"), [meta.guess && features.guess !== false && ["guess.html", say("Which country is this?")], ...(meta.doors || []).map((d) => [d.href, d.title])]],
    [say("This site"), help]];
  nav.setAttribute("aria-label", say("all pages"));
  for (const [title, links] of groups) {
    const box = elem("div"), all = links.filter(Boolean).map(([href, text]) => Object.assign(pageLink(href, text), /^https:/.test(href) ? { target: "_blank", rel: "noopener noreferrer" } : {}));
    if (links === help) all.push(...own);
    if (title) box.append(elem("b", "", title));
    box.append(...all);
    if (all.length) nav.append(box);
  }
  return nav;
}

// Names the next language in that language, so whoever needs it can read it.
function languageButton() {
  const codes = Object.keys(LANGUAGES), next = codes[(codes.indexOf(language) + 1) % codes.length];
  const b = elem("button", "", LANGUAGES[next].name);
  b.id = "language";
  b.type = "button";
  b.lang = next;
  b.addEventListener("click", () => {
    localStorage.setItem("language", next);
    location.reload();
  });
  return b;
}

// The box of "Feedback", which asks what should go away when `away`; false when it does not load.
async function askInBox(button, draft, away) {
  try {
    if (typeof askTeam !== "function") await loadLater("send.js");
    await loadLater("feedback.js");
  } catch (_) {
    return false;
  }
  openFeedback(button, draft, away);
  return true;
}

// Behind the name at the bottom: whoever is in a stream need not look for a way to that person (D-276).
function awayButton() {
  const b = elem("button", "pill", say("Say what should go"));
  b.id = "should-go";
  b.type = "button";
  b.setAttribute("aria-expanded", "false");
  b.addEventListener("click", async () => {
    if (!await askInBox(b, undefined, true)) b.textContent = say("There is no answer now. Try again later.");
  });
  return b;
}

// "Feedback" in the header, which stays in sight on every page, so it covers nothing (T-185). Who went to Discord from its
// box finds the box as it was.
function mountFeedback() {
  const b = elem("button");
  b.id = "feedback";
  b.type = "button";
  b.setAttribute("aria-label", say("Feedback"));
  b.setAttribute("aria-expanded", "false");
  b.title = say("Feedback");
  b.innerHTML = '<svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true"><path d="M2 2.5h12v8.5H7.5L4 14v-3H2z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"></path></svg>';
  b.append(elem("span", "", say("Feedback")));
  document.getElementById("theme-toggle").before(b);
  const open = async (draft) => {
    if (!await askInBox(b, draft, Boolean(draft && draft.away))) b.title = say("There is no answer now. Try again later.");
  };
  b.addEventListener("click", () => open());
  try {
    const draft = JSON.parse(sessionStorage.getItem(here("feedback")));
    sessionStorage.removeItem(here("feedback"));
    if (draft) open(draft);
  } catch (_) { /* a browser that keeps nothing */ }
}

// How much of the goal is done, a piece for each country.
function goalBar(n, goal) {
  const bar = elem("div", "goal-bar");
  bar.setAttribute("aria-hidden", "true");                // the numbers beside it say the same
  bar.style.setProperty("--done", Math.min(1, n / goal));
  bar.style.setProperty("--of", Math.min(100, goal));
  return bar;
}

// Why somebody wants to see a country: "4 ideas, said on stream once".
function wantedWords(w) {
  return [w.ideas ? plural(w.ideas, "idea") : "", w.said === 1 ? say("said on stream once") : w.said ? say("said on stream {n} times", { n: fmtN(w.said) }) : ""].filter(Boolean).join(", ");
}

function elem(tag, className, text) {
  const e = document.createElement(tag);
  if (className) e.className = className;
  if (text != null) e.textContent = text;
  return e;
}

// The translated lines of a stream, [[from, to, translated, original], ...] in tenths of a
// second (D-093); a file is asked for once.
const trFiles = new Map();
function translatedLines(vid, lang) {
  const url = `tr/${lang}/${vid}.json`;
  if (!trFiles.has(url)) {
    trFiles.set(url, loadData(url, []).catch((e) => {
      trFiles.delete(url);
      throw e;
    }));
  }
  return trFiles.get(url);
}

// What a program made of the talk between two seconds, for a stream that has it, else null.
async function translatedAt(v, vid, from, to = from) {
  const texts = [];
  for (const lang of v.tr || []) {
    const lines = (await translatedLines(vid, lang))
      .filter(([a, b]) => a <= Math.round(to * 10) && b > Math.round(from * 10));
    texts.push(...lines.map((l) => l[2]));
  }
  return texts.length ? elem("span", "tr-line", say("Translated by a program: {text}", { text: texts.join(" ") })) : null;
}

// "Europe  28 of 50" with a bar under it.
function partLine(name, have, all) {
  const line = elem("div", "continent");
  const bar = elem("div", "part-bar");
  const fill = elem("div");
  fill.style.width = `${(have / all * 100).toFixed(1)}%`;
  bar.appendChild(fill);
  line.append(elem("span", "", name), elem("span", "side-meta", say("{n} of {all}", { n: have, all })), bar);
  return line;
}

function pageLink(href, text) {
  const a = elem("a", "", text);
  a.href = href;
  return a;
}

// The links with `data-here` inside `host` stay on the page: `turn` draws what the address says now, and the
// browser's own arrows work. Keyboard and screen reader go on at the new heading.
function staysHere(host, turn) {
  let at = location.search;
  const go = () => {
    at = location.search;
    turn();
  };
  host.addEventListener("click", (e) => {
    const a = e.target.closest("a[data-here]");
    if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;        // a tab of its own
    e.preventDefault();
    history.pushState(null, "", a.href);
    go();
    scrollTo(0, 0);
    const head = [...host.querySelectorAll("h2")].find((h) => h.checkVisibility());
    if (head) head.tabIndex = -1, head.focus({ preventScroll: true });
  });
  addEventListener("popstate", () => { if (location.search !== at) go(); });      // a link inside the page says so, too
}

// "<" or ">" as a drawing.
function arrowSign(forward) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  for (const [k, x] of Object.entries({ width: 16, height: 16, viewBox: "0 0 16 16", "aria-hidden": "true" })) s.setAttribute(k, x);
  s.innerHTML = `<path d="${forward ? "M5.5 2.5 11 8l-5.5 5.5" : "M10.5 2.5 5 8l5.5 5.5"}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"></path>`;
  return s;
}

// Where a stream lies beside YouTube, at the same second. `v.at`: {twitch: [its number, [[from, plus], ...]]}: from
// our second `from` on, a second of the video is `plus` later there. Kick opens its recordings at their beginning.
function placeLink(v, place, t = 0) {
  if (!v.at || !v.at[place]) return "";
  const [id, shifts] = v.at[place];
  if (place === "kick") return known.meta.kick ? `https://kick.com/${known.meta.kick}/videos/${id}` : `https://kick.com/video/${id}`;
  const at = shifts.filter(([from]) => from <= (t || 0)).at(-1);
  if (!at) return `https://www.twitch.tv/videos/${id}`;                // the video was cut: nobody knows which second it is
  const s = Math.max(0, Math.floor(t || 0) + at[1]);
  return `https://www.twitch.tv/videos/${id}?t=${Math.floor(s / 3600)}h${Math.floor(s / 60) % 60}m${s % 60}s`;
}

// "Twitch" and "Kick (subscribers)" as links, for the line below a title and for the player.
function placeLinks(v, t) {
  return [["twitch", say("Twitch")], ["kick", v.at && v.at.kick && v.at.kick[2] ? say("Kick (subscribers)") : say("Kick")]].filter(([place]) => v.at && v.at[place]).map(([place, name]) => {
    const a = elem("a", "at-place", name);
    Object.assign(a, { href: placeLink(v, place, t), target: "_blank", rel: "noopener" });
    return signed(a, place);
  });
}

// A link to the page of a stream at a second (D-241): its video, and what was said. The way to YouTube is there.
function videoLink(v, t, className, text) {
  const s = Math.max(0, Math.floor(t || 0)), a = pageLink(`stream.html?v=${v.yt || v.id}${s ? `&t=${s}` : ""}`, text);
  a.className = v.rm && !v.at ? `${className} dead` : className;
  if (v.rm) a.title = say("no longer on YouTube");
  else if (!v.yt && !v.at) a.title = say("nobody kept a video of it");
  return a;
}

// A link into the video itself. It opens its own tab, so the page keeps its place. A stream that YouTube does
// not have leads to Twitch or Kick; one that nobody kept is a text.
function watchLink(v, t, className, text) {
  const other = v.yt && !v.rm ? "" : placeLink(v, "twitch", t) || placeLink(v, "kick", t);
  if (!v.yt && !other) {
    const none = elem("span", `${className} no-video`, text);
    none.title = say("nobody kept a video of it");
    return none;
  }
  const a = elem("a", v.rm && !other ? `${className} dead` : className, text);
  a.href = other || ytLink(v.yt, t);
  if (other) {
    Object.assign(a, { target: "_blank", rel: "noopener" });
    return a;
  }
  a.target = "_blank";
  a.rel = "noopener";
  if (v.rm) a.title = say("no longer on YouTube");
  return a;
}

// YouTube's own small picture of a stream (D-119), its length on it. The browser asks for it
// when it comes near the screen; a stream without one keeps the place empty. `own`: the site has
// a picture of second t (D-172).
function streamPicture(id, v, { t = 0, length = true, own = false } = {}) {
  const a = videoLink(v, t, "pic", "");
  a.tabIndex = -1;                        // the title beside it is the same link
  a.setAttribute("aria-hidden", "true");
  if (v.pic || own) {
    const img = elem("img");
    img.alt = "";
    img.loading = "lazy";
    img.width = 320;
    img.height = 180;
    img.src = own ? `data/pictures/at/${id}_${t}.jpg` : `data/pictures/${id}.jpg`;
    a.append(img);
  }
  if (length && v.dur) a.append(elem("span", "clip-len", fmtTs(v.dur)));
  return a;
}

// The picture of a stream in a place of its own size: the browser takes the large one (D-150) where the
// small one would be drawn too large. `sizes` says how wide the place is.
function sizedPicture(id, v, sizes) {
  const img = elem("img"), small = `data/pictures/${id}.jpg`;
  img.alt = "";
  img.loading = "lazy";
  if (v.pic === 2) {
    img.sizes = sizes;
    img.srcset = `${small} 320w, data/pictures/large/${id}.jpg 1280w`;
    img.addEventListener("error", () => img.removeAttribute("srcset"), { once: true });
  }
  img.src = small;
  return img;
}

// The picture of one second, 320 x 180: there is no larger one.
function pictureAt(id, t) {
  const img = elem("img");
  img.alt = "";
  img.loading = "lazy";
  img.src = `data/pictures/at/${id}_${Math.floor(t)}.jpg`;
  return img;
}

// A chosen moment as a picture with its name on it. A press plays it here, or opens the page of the stream where
// "Play here" is off. `own`: the picture of that second, small as it is, in the place of the stream's.
function momentTile({ v: id, t, title, clip }, v, sizes, more, own = false) {
  const plays = Boolean(clip || playButton(v, t, title)), tile = plays ? elem("button", "best-one") : videoLink(v, t, "best-one", "");
  const words = elem("span", "on-pic"), what = elem("strong");
  if (plays) {
    tile.type = "button";
    tile.title = say("Play here: {title}, {time}", { title, time: fmtTs(t) });      // its name is what it shows
    tile.addEventListener("click", () => (clip ? openClip(v, t, title, `data/clips/${clip}.mp4`, tile) : openPlayer(v, t, title, tile)));
    playSign(what);
  }
  what.append(elem("span", "", title));
  words.append(what, elem("span", "", more));
  if (own) tile.append(pictureAt(id, t));
  else if (v.pic) tile.append(sizedPicture(id, v, sizes));
  tile.append(words);
  return tile;
}

function magnifier() {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  for (const [k, x] of Object.entries({ width: 16, height: 16, viewBox: "0 0 16 16", "aria-hidden": "true" })) s.setAttribute(k, x);
  s.innerHTML = '<circle cx="6.8" cy="6.8" r="5" fill="none" stroke="currentColor" stroke-width="1.6"></circle><path d="M10.6 10.6l4 4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"></path>';
  return s;
}

// A picture that plays its moment in this page, with a round sign on it; a link to the page of the
// stream where nothing can play here. `own`: the site has a picture of that second; `sizes`: how wide it is drawn; the rest is for openPlayer.
function playPicture(id, v, t, title, { own = false, sizes = "128px", ...more } = {}) {
  const plays = playButton(v, t, title, false, more), b = plays || videoLink(v, t, "", ""), sign = playSign(elem("span", "play-round"));
  b.className = "play-pic";
  if (!plays) b.setAttribute("aria-label", say("Open at {time}", { time: fmtTs(t) }));
  b.replaceChildren(sign);
  if (own) b.prepend(pictureAt(id, t));
  else if (v.pic) b.prepend(sizedPicture(id, v, sizes));
  return b;
}

// What the index knows of a word: [count, slug, number of videos] | [video ids] | null. At most ONE
// of the candidate files exists (split xor unsplit), and meta.json says which; the last one stays for the
// next letter typed.
const shardFiles = new Map();
async function shardEntry(word, base = "words/") {
  const there = known.meta.index?.[base];        // the letters that have a file; a meta.json from before 0.6.0 does not say
  for (const name of shardNames(word)) {
    if (there && !there.includes(name.slice("index-".length))) continue;
    const url = `${base}${name}.json`;
    if (!shardFiles.has(url)) {
      if (shardFiles.size > 7) shardFiles.delete(shardFiles.keys().next().value);
      shardFiles.set(url, loadData(url, null).catch((e) => {
        shardFiles.delete(url);
        throw e;
      }));
    }
    const shard = await shardFiles.get(url);
    if (shard) return Object.hasOwn(shard, word) ? shard[word] : null;
  }
  return null;
}

// --- one box at the lower right for the whole page: the player, or a random moment ---

// A clip in it lets go of its file first, or the browser keeps the connection open.
function emptyBox(box) {
  box.dispatchEvent(new Event("closed"));
  for (const v of box.querySelectorAll("video")) stopVideo(v);
  box.remove();
}

function stopVideo(v) {
  v.pause();
  v.removeAttribute("src");
  v.load();
}

// The size button of a player: big over the page for this one time. Only a class changes; a
// frame that is moved in the document would load again and start from the beginning.
function sizeButton(box) {
  const b = elem("button", "size");
  b.type = "button";
  const show = (big) => {
    box.classList.toggle("big", big);
    b.setAttribute("aria-label", say(big ? "Make the player small" : "Make the player big"));
    b.title = say(big ? "small again" : "bigger");
    b.innerHTML = '<svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path fill="none" ' +
      `stroke="currentColor" stroke-width="1.5" d="${big ? "M6 2v4H2M8 12V8h4" : "M2 6V2h4M12 8v4H8"}"></path></svg>`;
  };
  b.addEventListener("click", () => show(!box.classList.contains("big")));
  show(false);
  return b;
}

// An empty box with a title and a close button. Opening another one replaces it. `label` is
// "Player" or "Random moment".
function openBox(label, title, opener) {
  if (player) emptyBox(player.box);
  const box = elem("section", "player panel");
  box.setAttribute("aria-label", say(label));
  const head = elem("div", "player-head");
  const close = elem("button", "", "\u00d7");
  close.type = "button";
  close.setAttribute("aria-label", say(label === "Player" ? "Close the player" : "Close the random moment"));
  close.addEventListener("click", closePlayer);
  head.append(elem("span", "player-title", title), label === "Player" ? sizeButton(box) : "", close);
  box.appendChild(head);
  document.body.appendChild(box);
  document.body.classList.add("playing");
  player = { box, opener };
  close.focus({ preventScroll: true });
  return box;
}

// `line` goes to the clipboard and `b` says so. Without the clipboard (a site that is not on https)
// the line stands in the place of the button, marked for copying.
async function copyLine(b, line, told, label, cls = "suggest") {
  try {
    await navigator.clipboard.writeText(line);
    b.textContent = told;
  } catch (_) {
    const field = elem(line.includes("\n") ? "textarea" : "input", cls);
    field.readOnly = true;
    field.value = line;
    field.setAttribute("aria-label", label);
    b.replaceWith(field);
    field.focus();
    field.select();
  }
}

// "Suggest this moment" copies one line, a link and a name, to send to the streamer by hand:
// no account, and this page sends nothing.
function suggestButton(v, t, title) {
  if (v.rm) return "";
  if (features.suggest_changes === true) return changeButton(say("Suggest this moment"), { kind: "moment", v, t, title: "", about: streamName(v).name },
    (b) => b.closest(".player"));
  if (features.suggest === false) return "";
  const b = elem("button", "suggest", say("Suggest this moment"));
  b.type = "button";
  b.title = say("copies a line that you can send to the streamer");
  b.addEventListener("click", () => copyLine(b, `${ytLink(v.yt, t)} ${title}`, say("Copied. Send it to the streamer."), say("copy this line and send it to the streamer")));
  return b;
}

// "Copy" takes the title and the link with its second, to paste into a chat; many play it there. Only the
// last one pressed says "Copied", because only that one is in the clipboard. `label` writes the word.
let copied = null;
// The flag of a country, from the two letters of its code (D-260). `drawnFlag` shows it also where the system has none,
// as Chrome on Windows: the font is known from the first flag on, and asked for only by a letter it has.
function flagOf(code) {
  return String.fromCodePoint(...[...code].map((c) => 0x1F1E6 + c.charCodeAt(0) - 65));
}

let flagFont = null;
function drawnFlag(code) {
  if (!flagFont) document.fonts.add(flagFont = new FontFace("Flags", 'url("vendor/flags.woff2") format("woff2")', { unicodeRange: "U+1F1E6-1F1FF", display: "swap" }));
  return elem("span", "land-flag", flagOf(code));
}

// An article of the free travel guide.
const guideLink = (name) => `https://en.wikivoyage.org/wiki/${encodeURIComponent(name.replace(/ /g, "_")).replace(/%2F/g, "/")}`;

// "About TOWN", closed (D-259). What is in it is asked for by the first press.
function aboutFold(it) {
  const box = elem("details", "about-place"), top = elem("summary", "", say("About {name}", { name: it.town || it.name })), inside = elem("div");
  let asked = false;
  box.append(top, inside);
  box.addEventListener("toggle", async () => {
    if (!box.open || asked) return;
    asked = true;
    inside.append(elem("p", "side-meta", say("One moment.")));
    try {
      if (typeof drawAbout !== "function") await loadLater("about.js");
      const drawn = elem("div");
      await drawAbout(drawn, it);
      inside.replaceChildren(...drawn.childNodes);
    } catch (e) {
      asked = false;                       // closed and opened again, it asks again
      inside.replaceChildren(elem("p", "side-meta", e.message));
    }
  });
  return box;
}

// "Where was it?": the countries and towns of a stream, and from when on, to correct (D-235).
function whereButton(v, host) {
  return v && v.yt && !v.rm && known.meta.countries ? changeButton(say("Where was it?"), { kind: "where", v, about: streamName(v).name }, host) : "";
}

function copyButton(v, t, title, label = false) {
  if (!v || !v.yt || v.rm) return "";
  const b = elem("button", "copy");
  b.type = "button";
  b.title = say("copies the title and the link with its second");
  const rest = () => {
    b.innerHTML = '<svg width="11" height="12" viewBox="0 0 11 12" aria-hidden="true"><path d="M3.5 3.5h6.8v7.8H3.5zM7.5 3.5V.7H.7v7.8h2.8" ' +
      'fill="none" stroke="currentColor" stroke-width="1.4"></path></svg>';
    if (label) b.append(say("Copy"));
    b.setAttribute("aria-label", say("Copy: {title}, {time}", { title, time: fmtTs(t) }));
  };
  b.addEventListener("click", async () => {
    await copyLine(b, `${title} ${ytLink(v.yt, t)}`, say("Copied"), say("copy this line"));
    if (copied) copied();
    copied = b.isConnected ? rest : null;
    if (b.isConnected) b.removeAttribute("aria-label");           // its text says it now
  });
  rest();
  return b;
}

// The header's "Random moment": a small card first, so nobody lands in the middle of a
// stream unasked. What it draws from is loaded by the first press.
function mountRandom(meta) {
  const b = elem("button");
  b.id = "random-moment";
  b.type = "button";
  b.setAttribute("aria-label", say("Random moment"));
  b.title = say("Random moment");
  b.innerHTML = '<svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true"><rect x="1.5" y="1.5" width="13" ' +
    'height="13" rx="3" fill="none" stroke="currentColor" stroke-width="1.5"></rect><circle cx="5.3" cy="5.3" r="1.3" ' +
    'fill="currentColor"></circle><circle cx="8" cy="8" r="1.3" fill="currentColor"></circle><circle cx="10.7" ' +
    'cy="10.7" r="1.3" fill="currentColor"></circle></svg>';
  b.appendChild(elem("span", "", say("Random moment")));
  document.getElementById("theme-toggle").before(b);
  let data = null;
  b.addEventListener("click", async () => {
    try {
      data = data || await Promise.all([loadData("videos.json"), meta.moments ? loadData("moments.json") : [],
        meta.chapters ? loadData("titles.json") : []]);
    } catch (e) {
      openBox("Random moment", say("Not loaded: {what}", { what: e.message }), b);
      return;
    }
    const m = pickMoment(...data);
    if (!m) return;
    const v = data[0][m.id];
    const box = openBox("Random moment", say("Random moment"), b);
    const text = elem("div", "card-text");
    const foot = elem("div", "card-foot");
    const again = iconed(elem("button", "", say("Another one")), "again");
    again.type = "button";
    again.addEventListener("click", () => b.click());
    const shown = v.pic || m.at, more = [v.date && longDay(v.date), streamName(v).name].filter(Boolean).join(" - ");
    foot.append(videoLink(v, m.t, "", say("Open at {time}", { time: fmtTs(m.t) })), shown ? "" : playButton(v, m.t, m.title, true), keepButton(v, m.t, m.title), copyButton(v, m.t, m.title), again,
      suggestButton(v, m.t, m.title));
    if (shown) box.append(momentTile({ v: m.id, t: m.t, title: m.title }, v, "360px", more, Boolean(m.at)));
    else text.append(elem("h3", "", m.title), elem("div", "side-meta", more));
    text.append(foot);
    box.appendChild(text);
    again.focus({ preventScroll: true });
  });
}

// --- a helper's changes (T-074) and a fan's own list (T-076) ---------------------------
// Both live in this browser alone. What a change needs is loaded by the first press; a site that
// did not switch it on never loads it.
const loadedLater = {};
function loadLater(file, again = false) {
  loadedLater[file] = loadedLater[file] || new Promise((done, failed) => {
    const s = elem("script");
    s.dataset.later = "1";
    s.src = file;
    s.onload = done;
    s.onerror = async () => {
      delete loadedLater[file];            // the next press asks again
      s.remove();
      if (!again && await serverHas(file)) loadLater(file, true).then(done, failed);       // the press goes on by itself
      else failed(new Error(say("{file}: the server did not send it", { file })));
    };
    document.head.append(s);
  });
  return loadedLater[file];
}

// A challenge of no trip, like 100 countries; "0" stands for the trip (D-261).
const suggestChallenge = () => changeButton(say("Suggest a challenge"), { kind: "challenge", trip: "0", about: say("for everything") }, (b) => b.closest("section"));

// `what`: {kind: "subtitle" | "moment" | "place" | "challenge", ...}, as suggest.js reads it. The form opens
// at the end of the element that `host` names, or of the button's own row.
function changeButton(text, what, host) {
  if (features.suggest_changes !== true || (what.was || "").length > 400) return "";
  const b = elem("button", "change");
  b.type = "button";
  b.innerHTML = '<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 10l.6-2.4L8.4 1.8l1.8 1.8-5.8 5.8z" ' +
    'fill="none" stroke="currentColor" stroke-width="1.4"></path></svg>';
  b.append(elem("span", "words", text));
  b.setAttribute("aria-expanded", "false");
  b.addEventListener("click", async () => {
    await loadLater("suggest.js");
    if (what.kind === "where") await knowWhere(what);
    openChange(what, b, host ? host(b) : b.parentElement);
  });
  return b;
}

// Kept per folder: two sites of one address do not share a list.
const here = (what) => `${what} ${location.pathname.replace(/[^/]*$/, "")}`;
const unkept = {};      // a browser that keeps nothing: it holds until the page is closed

function kept(what, none) {
  try {
    return JSON.parse(localStorage.getItem(here(what))) || unkept[what] || none;
  } catch (_) {
    return unkept[what] || none;
  }
}

function keep(what, value) {
  unkept[what] = value;
  try {
    localStorage.setItem(here(what), JSON.stringify(value));
  } catch (_) { /* told by the page that shows it: keepsNothing() */ }
  document.dispatchEvent(new Event(`kept-${what}`));
}

function keepsNothing() {
  try {
    localStorage.setItem(here("test"), "1");
    localStorage.removeItem(here("test"));
    return false;
  } catch (_) {
    return true;
  }
}

function keptList() {
  const list = kept("list", {});
  const good = (i) => i && /^[\w-]{11}$/.test(i.y) && Number.isInteger(i.t) && Number.isInteger(i.s);
  // `n`: what was said there, for a line that was kept from Words; it stays in this browser
  const plain = ({ y, t, s, n }) => ({ y, t, s, ...(typeof n === "string" && n && { n: oneLine(n, LIST_NAME) }) });
  return { name: String(list.name || ""), items: Array.isArray(list.items) ? list.items.filter(good).map(plain) : [] };
}

const listed = (list, v, t) => list.items.findIndex((i) => i.y === v.yt && i.t === Math.floor(t));

// Puts a moment into the fan's list, or takes it out again.
function keepButton(v, t, title, seconds) {
  if (!v || !v.yt || features.my_list === false) return "";
  const b = elem("button", "keep");
  b.type = "button";
  const show = () => {
    const on = listed(keptList(), v, t) >= 0;
    b.setAttribute("aria-pressed", String(on));
    b.setAttribute("aria-label", say(on ? "Kept in my list: {title}, {time}" : "Keep in my list: {title}, {time}", { title, time: fmtTs(t) }));
    b.innerHTML = `<svg width="10" height="12" viewBox="0 0 10 12" aria-hidden="true"><path d="M1.5 1h7v10L5 8 1.5 11z" ` +
      `fill="${on ? "currentColor" : "none"}" stroke="currentColor" stroke-width="1.4"></path></svg>`;
    b.append(elem("span", "", say(on ? "Kept" : "Keep")));
    b.title = say(on ? "in my list" : "keep it in my list");
  };
  b.addEventListener("click", () => {
    const list = keptList(), at = listed(list, v, t);
    if (at >= 0) list.items.splice(at, 1);
    else if (list.items.length >= LIST_MOST) return b.replaceChildren(say("The list is full, {n} moments", { n: LIST_MOST }));
    else list.items.push({ y: v.yt, t: Math.floor(t), s: seconds || LIST_SECONDS });
    keep("list", list);
    document.getElementById("nav-moments").hidden = false;
  });
  b.show = show;
  show();
  return b;
}
document.addEventListener("kept-list", () => { for (const b of document.querySelectorAll("button.keep")) b.show(); });

// Puts moments into a list, each once and no more than it holds; says how many of them are in it now.
function addMoments(list, items) {
  const there = (i) => list.items.some((o) => o.y === i.y && o.t === i.t);
  for (const i of items) if (list.items.length < LIST_MOST && !there(i)) list.items.push(i);
  return items.filter(there).length;
}

// Hands the reader a file that this page made; nothing leaves the browser.
function saveFile(name, what, kind = "json") {
  const a = elem("a");
  a.href = URL.createObjectURL(kind === "json" ? new Blob([`${JSON.stringify(what, null, 1)}\n`], { type: "application/json" }) : what);
  a.download = `${[...fold(name).replace(/'/g, "").replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-+|-+$/g, "")].slice(0, 60).join("") || "list"}.${kind}`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  return a.download;
}
const LIST_SECONDS = 20;       // of a moment that says nothing about its length

// --- "Play here" -------------------------------------------------------------------
// Nothing is asked of YouTube before the press: the frame is made by it and removed again
// by closing. The site sends no referrer, and YouTube refuses to play without one, so this
// one frame says which site it is on.
let player = null;      // {box, opener} while the box is open

function closePlayer() {
  if (!player) return;
  const { box, opener } = player;
  player = null;
  emptyBox(box);
  document.body.classList.remove("playing");
  if (opener.isConnected) opener.focus();
}

// `change`: what "Suggest a change" gets for a chosen moment (changeButton); `seconds`: how long that one is.
function openPlayer(v, t, title, opener, more = {}) {
  // pressed inside the box itself: give the keyboard back to what opened that
  const box = openBox("Player", say("{title}, from {time}", { title, time: fmtTs(t) }),
    player && player.box.contains(opener) ? player.opener : opener);
  const frame = elem("iframe");
  frame.title = title;
  frame.referrerPolicy = "strict-origin-when-cross-origin";
  frame.allow = "autoplay; encrypted-media; fullscreen; picture-in-picture";
  frame.allowFullscreen = true;
  frame.src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(v.yt)}` +
    `?autoplay=1&start=${Math.floor(t || 0)}`;
  const foot = elem("div", "player-foot");
  foot.append(elem("span", "", say("Plays from YouTube, which sees your visit.")),
    videoLink(v, t, "", say("The whole stream")), signed(watchLink(v, t, "", say("Open on YouTube")), "youtube"), ...placeLinks(v, t), ...playerButtons(v, t, title, more));
  box.append(frame, foot);
}

// An own clip (`src`) in the place of YouTube, with sound.
function playerButtons(v, t, title, { change = null, seconds = 0 } = {}) {
  return [keepButton(v, t, title, seconds), copyButton(v, t, title, true),
    change ? changeButton(say("Suggest a change"), change, (b) => b.closest(".player")) : suggestButton(v, t, title), whereButton(v, (b) => b.closest(".player"))];
}

function openClip(v, t, title, src, opener, more = {}) {
  const box = openBox("Player", title, opener);
  const clip = elem("video");
  clip.controls = clip.autoplay = clip.playsInline = true;
  clip.src = src;
  const foot = elem("div", "player-foot");
  foot.append(videoLink(v, t, "", say("Open the stream here")), ...playerButtons(v, t, title, more));
  box.append(clip, foot);
}

document.addEventListener("keydown", (e) => { if (e.key === "Escape") closePlayer(); });

// The small button beside a moment's link, or an empty text where nothing can play here.
// `label` writes the words beside the triangle; long lists leave them out.
function playSign(b) {
  b.innerHTML = '<svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">' +
    '<path d="M2 1l7 4-7 4z" fill="currentColor"></path></svg>';
  return b;
}

function playButton(v, t, title, label = false, more = {}) {
  if (!v || !v.yt || v.rm || features.play_here === false) return "";
  const b = elem("button", "play");
  b.type = "button";
  b.title = say("Play here");
  b.setAttribute("aria-label", say("Play here: {title}, {time}", { title, time: fmtTs(t) }));
  playSign(b);
  if (label) b.append(say("Play here"));
  b.addEventListener("click", () => openPlayer(v, t, title, b, more));
  return b;
}

// Once a second: how long it is until `then`, "5:12:03". `over` when it has come. Returns what stops it.
function countDown(then, tell, over) {
  const each = setInterval(tick, 1000);
  function tick() {
    const left = Math.ceil((then - Date.now()) / 1000);
    if (left > 0) return tell(fmtTs(left));
    clearInterval(each);
    over();
  }
  tick();
  return () => clearInterval(each);
}

// The same things in an order of chance, another one at each visit: nobody sees only the first ones.
function shuffled(list) {
  const out = [...list];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

// Put a "Show N more" button into `box`, or empty it when nothing is left. A second
// click while the first still loads does nothing; keyboard focus stays on the button.
const PARTS = 100;       // of a list in parts, before "Show more": all countries of somebody who has seen many

// The order of a list (D-257): a button for each, and a second press on the one that is on turns it around. `choices`: [[key, words, the key
// of the other way round, its words], ...]. The key "" is the order without a word in the address. -> the key that is on.
function orderButtons(box, choices, asked, onPick) {
  let now = choices.some(([one, , other]) => asked === one || asked === other) ? asked : "";
  const draw = () => box.replaceChildren(...choices.map(([one, words, other, turned]) => {
    const on = now === one || now === other, b = elem("button", "", say(now === other ? turned : words));
    b.type = "button";
    b.setAttribute("aria-pressed", String(on));
    if (on) {
      iconed(b, "swap");
      b.title = say(now === other ? words : turned);          // what a second press gives
    }
    b.addEventListener("click", () => {
      now = now === one ? other : one;
      draw();
      box.querySelector("[aria-pressed=true]").focus();
      onPick(now);
    });
    return b;
  }));
  draw();
  return now;
}

// A long list in parts: each has a heading with its number and opens with a press, the first one is open. `parts`: [{name, told, draw(list,
// more)}]. `after` is told when the box below the list was drawn anew.
async function partList(list, more, parts, after = () => {}) {
  let shown = 0;
  function part({ name, told, draw }) {
    const li = elem("li", "part"), head = elem("button", "part-head"), own = elem("ol", "rows"), rest = elem("div", "more");
    let drawn = false;
    head.type = "button";
    head.append(elem("span", "", name), elem("span", "side-meta", told));
    iconed(head, "down");
    li.open = async (yes) => {
      head.setAttribute("aria-expanded", String(yes));
      own.hidden = rest.hidden = !yes;
      if (yes && !drawn) {
        drawn = true;
        try {
          await draw(own, rest);
        } catch (e) {
          drawn = false;                  // the next press tries again
          rest.textContent = e.message;
        }
      }
    };
    head.addEventListener("click", () => li.open(head.getAttribute("aria-expanded") !== "true"));
    li.append(head, own, rest);
    return li;
  }
  async function grow() {
    const some = parts.slice(shown, shown + PARTS).map(part), first = !shown;
    list.append(...some);
    shown += some.length;
    showMore(more, parts.length - shown, PARTS, grow);
    after();
    for (const [i, li] of some.entries()) if (i || !first) li.open(false);
    if (first && some.length) await some[0].open(true);
  }
  list.textContent = "";
  await grow();
}

function showMore(box, left, step, onClick, label = "") {
  const focused = box.contains(document.activeElement);
  box.textContent = "";
  if (left <= 0) return;
  const b = elem("button", "", label || (left > step ? say("Show {n} more of {all}", { n: step, all: left })
    : say("Show {n} more", { n: left })));
  iconed(b, "down");
  b.type = "button";
  let busy = false;
  b.addEventListener("click", () => {
    if (busy) return;
    busy = true;
    onClick();
  });
  box.appendChild(b);
  if (focused) b.focus();
}
