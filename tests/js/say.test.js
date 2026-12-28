"use strict";
// site/say.js: numbers, plurals and days in the language of the page.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const S = require("../../site/say.js");
const ko = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "site", "lang", "ko.json"), "utf8"));

function speaking(code, file, then) {
  S.speak(code, file);
  try { then(); } finally { S.speak("en", {}); }
}

test("say: the places are filled, numbers as the language writes them, a year is a text", () => {
  assert.equal(S.say("{n} of {all}", { n: 1234, all: "48 videos" }), "1,234 of 48 videos");
  assert.equal(S.say("since {year}", { year: "2024" }), "since 2024");
  assert.equal(S.say("a {thing} that nobody gave"), "a {thing} that nobody gave");
  assert.equal(S.say("{x}", { x: "{n}", n: 5 }), "{n}", "what was filled in is not read again");
  assert.equal(S.say("constructor"), "constructor");
});

test("plural: English has two forms, another language asks with the second one", () => {
  assert.deepEqual([0, 1, 2, 1500].map((n) => S.plural(n, "video")), ["0 videos", "1 video", "2 videos", "1,500 videos"]);
  assert.equal(S.plural(1, "country", "countries"), "1 country");
  speaking("ko", ko, () => assert.deepEqual([1, 2].map((n) => S.plural(n, "video")), [1, 2].map((n) => ko["{n} videos"].replace("{n}", n))));
});

test("a language with several forms", () => {
  S.LANGUAGES.cs = { name: "x", locale: "cs-CZ" };
  const file = { "{n} videos": { one: "{n} video", few: "{n} videa", other: "{n} videi" } };
  speaking("cs", file, () => assert.deepEqual([1, 3, 5].map((n) => S.plural(n, "video")), ["1 video", "3 videa", "5 videi"]));
  delete S.LANGUAGES.cs;
});

test("a text that the file lacks stays English", () => {
  speaking("ko", {}, () => assert.equal(S.say("all years"), "all years"));
});

test("days and years", () => {
  assert.equal(S.dayWords("2024-03-05", { day: "numeric", month: "long", year: "numeric" }), "5 March 2024");
  assert.equal(S.yearName("2024"), "2024");
  assert.equal(S.yearName("undated"), "undated");
  speaking("ko", ko, () => {
    assert.equal(S.yearName("2024"), "2024\ub144");
    assert.equal(S.yearName("undated"), ko.undated);
  });
});

