"use strict";
// The page finds a sentence from the moments of one of its words (D-117). Whichever word it
// starts from, it must count what the command line counts, or say that it can not know.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
Object.assign(globalThis, require("../../site/say.js"));       // loaded before it on every page
const L = require("../../site/wordlib.js");

const { cases } = JSON.parse(
  fs.readFileSync(path.join(__dirname, "..", "fixtures", "sentences_parity.json"), "utf8"));

test("a sentence is counted as the command line counts it, from any of its words", () => {
  let known = 0, open = 0;
  for (const { moments, times } of cases) {
    for (const [sentence, truth] of Object.entries(times)) {
      const words = L.tokenize(sentence);
      for (const word of new Set(words)) {
        const rows = moments.filter((m) => m[0] === word).map((m) => m.slice(1));
        const at = L.sentenceAt(rows, words, word);
        if (at) assert.equal(at.length, truth, `"${sentence}" from "${word}"`);
        if (at) known++;
        else open++;
        // within 3 words on each side only the first and last words of a stream leave it open
        if (!at && words.length <= 4) assert.ok(touchesAnEnd(moments, words), `"${sentence}" from "${word}"`);
      }
    }
  }
  assert.ok(known > 60 && open > 3, `known ${known}, open ${open}`);
});

// Do the first or the last words of the stream fit a part of the sentence?
function touchesAnEnd(moments, words) {
  const all = moments.map((m) => m[0]);
  const fits = (from) => words.every((w, k) => all[from + k] === undefined || all[from + k] === w);
  for (let k = 1; k < words.length; k++) if (fits(-k) || fits(all.length - k)) return true;
  return false;
}

test("alternatives: which are looked up, and when only the stream can tell", () => {
  const split = (query) => {
    const { wanted, mixed } = L.splitAlts(query.split("|").map(L.tokenize));
    return [wanted.map((a) => a.join(" ")).join("|"), mixed];
  };
  assert.deepEqual(split("road trip|hell no"), ["road trip|hell no", false]);
  assert.deepEqual(split("the hell|what the hell|The Hell"), ["the hell", false], "it always counts as the shorter");
  assert.deepEqual(split("a b|b c"), ["a b|b c", true]);
  assert.deepEqual(split("no|no no"), ["no|no no", true], "two in one");
  assert.deepEqual(split("r|x r|r x r"), ["r|x r|r x r", true], "any doubt keeps them all");
});

test("ctxWindow: a sentence said slowly is shown to its end", () => {
  const entries = [[0, "so"], [4, "the"], [7, "end"], [8, "is"], [12, "near"]];
  const starts = entries.map((e) => e[0]);
  assert.equal(L.ctxWindow(entries, starts, 4, 1.5), "the");
  assert.equal(L.ctxWindow(entries, starts, 4, 1.5, 7), "the end is");
});

test("a moment with a pause around it does not hide the rest of the sentence", () => {
  const rows = [[0, "so the end of the road is", undefined], [90, "end is near", 0]];
  assert.deepEqual(L.sentenceAt(rows, ["end", "of", "the", "road"], "end"), [0]);
  assert.equal(L.sentenceAt([[0, "the end of"]], ["end", "of", "the", "road"], "end"), null);
});
