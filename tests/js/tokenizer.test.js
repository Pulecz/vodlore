"use strict";
// wordlib.js tokenizer must match src/vodlore/tokenizer.py exactly - both sides
// run the SAME fixture (tests/fixtures/tokenizer_parity.json).
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
Object.assign(globalThis, require("../../site/say.js"));       // loaded before it on every page
const L = require("../../site/wordlib.js");

const fixture = JSON.parse(
  fs.readFileSync(path.join(__dirname, "..", "fixtures", "tokenizer_parity.json"), "utf8"));

test("tokenize matches the shared Python parity fixture", () => {
  for (const c of fixture.cases) {
    assert.deepEqual(L.tokenize(c.input), c.tokens, JSON.stringify(c.input));
  }
});

test("fold: word-key normalization mirrors tokenizer.py fold()", () => {
  assert.equal(L.fold("Über"), "uber");
  assert.equal(L.fold("ß"), "ß"); // toLowerCase, NOT casefold semantics
  assert.equal(L.fold("don’t"), "don't");
  assert.equal(L.fold("İ"), "i");
});
