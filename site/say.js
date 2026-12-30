// The words of the pages (D-140). English stands in the code and is the key: say("all years").
// Another language is one file, lang/<code>.json, {English: its words}, and a text that is not in
// it stays English. tests/test_language.py finds the missing and the left-over ones.
"use strict";

// `locale`: how it writes numbers and days.
const LANGUAGES = {
  en: { name: "English", locale: "en-US" },
  ko: { name: "\ud55c\uad6d\uc5b4", locale: "ko-KR" },
};
let language = "en", words = {};

const fmtN = (n) => n.toLocaleString(LANGUAGES[language].locale);

// say("{n} of {all}", { n: 3, all: 48 }). A number is written as the language does it; a year is
// a text, or it would become "2,024". A text with {n} may have several forms in the file, by
// the names of Intl.PluralRules: {"one": "...", "other": "..."}.
function say(text, values = {}) {
  let found = Object.hasOwn(words, text) ? words[text] : text;
  if (typeof found === "object") found = found[new Intl.PluralRules(language).select(values.n)] || found.other;
  return found.replace(/\{(\w+)\}/g, (all, k) => (!(k in values) ? all : typeof values[k] === "number" ? fmtN(values[k]) : values[k]));
}

// The same with elements in its places: sayParts("{what} was said", { what: element }) for append().
const sayParts = (text, parts) => say(text).split(/\{(\w+)\}/).map((s, i) => (i % 2 ? parts[s] : s)).filter((s) => s !== "");

// "12.3 million", as a sentence has it.
const inWords = (n) => (n < 1e6 ? fmtN(n) : language === "en" ? `${(n / 1e6).toFixed(1)} million`
  : new Intl.NumberFormat(LANGUAGES[language].locale, { notation: "compact" }).format(n));

// Marks a text that say() gets later, from a list for example.
const word = (text) => text;

// "1 video", "3 videos"; the file of another language has the second one alone.
const plural = (n, one, many = `${one}s`) => say(`{n} ${language === "en" && n === 1 ? one : many}`, { n });

// 9 as "9th", for "9th country".
const nth = (n) => (language !== "en" ? say("{n}th", { n }) : n + ({ one: "st", two: "nd", few: "rd" }[new Intl.PluralRules("en", { type: "ordinal" }).select(n)] || "th"));
const onDay = (what, day) => (day == null ? what : say("{what}, day {n}", { what, n: day }));
// "28 December 2026": how every page writes a day, except where days stand under each other in a list.
const longDay = (d) => dayWords(d, { day: "numeric", month: "long", year: "numeric" });

const yearName = (y) => (y === "undated" ? say("undated") : dayWords(`${y}-01-01`, { year: "numeric" }));
const kmDrawn = (km, cut) => say(cut ? "{n} km drawn" : "{n} km", { n: Math.round(km) });

// A date like "2025-04-18" in words; `how` as Intl.DateTimeFormat has it.
const dayWords = (date, how) => new Date(`${date}T00:00:00Z`)
  .toLocaleString(language === "en" ? "en-GB" : LANGUAGES[language].locale, { timeZone: "UTC", ...how });

// --- which language, and the page's own texts -------------------------------------------------

// The one chosen with the button, else the first one of the browser's that is here.
function wantedLanguage() {
  let chosen = "";
  try { chosen = localStorage.getItem("language") || ""; } catch (_) { /* this browser keeps nothing */ }
  return [chosen, ...navigator.languages].map((l) => l.slice(0, 2).toLowerCase()).find((l) => Object.hasOwn(LANGUAGES, l)) || "en";
}

// Every page waits for this before it says anything (loadData). The body is hidden meanwhile, so
// nobody sees the English first; without the file it comes back in English and says so.
async function openLanguage(code) {
  if (code === "en") return;
  const root = document.documentElement;
  root.classList.add("waiting");
  try {
    const r = await askData(`lang/${code}.json`, { timeout: 5000 });
    if (!r.ok) throw new Error(String(r.status));
    words = await r.json();
    [language, root.lang] = [code, code];
  } catch (e) {
    showFailure(`lang/${code}.json: ${e.message}`);
  }
  if (document.readyState === "loading") await new Promise((done) => document.addEventListener("DOMContentLoaded", done));
  sayPage(document.body);
  root.classList.remove("waiting");
}

// The texts that stand in the page's HTML.
function sayPage(root) {
  const texts = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const node = texts.currentNode, text = node.data.trim().replace(/\s+/g, " ");
    if (text && Object.hasOwn(words, text)) node.data = node.data.replace(/\S(?:[\s\S]*\S)?/, () => words[text]);
  }
  for (const name of ["aria-label", "placeholder"]) {
    for (const e of root.querySelectorAll(`[${name}]`)) e.setAttribute(name, say(e.getAttribute(name)));
  }
}

const wordsReady = typeof document === "undefined" ? null : openLanguage(wantedLanguage());

if (typeof module !== "undefined" && module.exports) {
  // `let` above: a test sets the language through this
  const speak = (code, file) => { [language, words] = [code, file]; globalThis.language = code; };
  module.exports = { LANGUAGES, language, fmtN, say, word, plural, onDay, yearName, kmDrawn, dayWords, longDay, speak };
}
