// "Which country is this?" (D-155): ten pictures of streams, four countries each. Everybody gets the same
// ten on one day, so people in a chat can compare. It knows no more than the map does: a stream whose
// place still waits is no question. The title comes after the answer, because many titles carry the flag.
"use strict";

(async function () {
  const [meta, videos, collections] = await Promise.all(["meta", "videos", "collections"].map((n) => loadData(`${n}.json`)));
  mountPage(meta, "Which country is this?", collections);
  const byId = (id) => document.getElementById(id);
  const countries = meta.countries && features.guess !== false ? (await loadData("places.json")).countries : [];
  const now = new Date(), two = (n) => String(n).padStart(2, "0");
  const day = `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`, dayName = dayWords(day, { day: "numeric", month: "long" });
  const name = countryNamer(), names = new Map(countries.map(([code, english]) => [code, name(code, english)]));
  const longDay = (d) => dayWords(d, { day: "numeric", month: "long", year: "numeric" });

  let at = { d: day, n: 1, a: [] }, round = null;        // the day, which ten of it, the countries answered so far
  let ahead = null;                                      // the picture of the next question, on its way already
  const saved = kept("guess", null);
  if (saved && saved.d === day && Number.isInteger(saved.n) && Array.isArray(saved.a)) at = { d: day, n: saved.n, q: saved.q, a: saved.a.slice(0, 10).map(String) };
  open();
  if (!round) {
    byId("guess-note").textContent = say("There is no game here: it needs ten streams with a picture in four countries.");
    byId("guess-note").hidden = false;
    return;
  }
  document.addEventListener("keydown", (e) => {
    const b = byId("guess-answers").children[Number(e.key) - 1];
    if (!b || !/^[1-4]$/.test(e.key) || e.ctrlKey || e.metaKey || e.altKey || !byId("guess-told").hidden || byId("guess-box").hidden) return;
    b.click();
  });

  function open() {
    round = guessRound(countries, videos, at.n === 1 ? day : `${day} ${at.n}`);
    if (!round) return;
    const q = round.map(({ id }) => id).join(" ");
    if (at.q !== q) at = { d: day, n: at.n, q, a: [] };     // the site has new streams since: other ten
    byId("guess-when").textContent = at.n === 1 ? say("{day}, the same ten for everybody", { day: dayName }) : say("{day}, ten number {n}", { day: dayName, n: at.n });
    byId("guess-head").hidden = false;
    draw();
  }

  function draw() {
    marks(byId("guess-marks"));
    const over = at.a.length === round.length;
    byId("guess-box").hidden = byId("guess-head").hidden = over;
    byId("guess-end").hidden = !over;
    if (over) end();
    else ask(round[at.a.length]);
  }

  function right() {
    return at.a.filter((code, i) => code === round[i].code).length;
  }

  function marks(box) {
    box.setAttribute("aria-label", say("{right} right, {wrong} wrong, {left} to go", { right: right(), wrong: at.a.length - right(), left: round.length - at.a.length }));
    box.replaceChildren(...round.map((q, i) => elem("i", i < at.a.length ? (at.a[i] === q.code ? "good" : "bad") : i === at.a.length ? "here" : "")));
  }

  function picture(id) {
    const img = sizedPicture(id, videos[id], "(max-width: 900px) 100vw, 880px");
    img.dataset.v = id;
    img.loading = "eager";                              // a lazy one that is not in the page never comes
    return img;
  }

  function ask({ id, answers, code }) {
    const n = at.a.length, img = ahead?.dataset.v === id ? ahead : picture(id);
    img.alt = say("picture {n} of {all}", { n: n + 1, all: round.length });
    byId("guess-picture").replaceChildren(img);
    byId("guess-told").hidden = true;
    byId("guess-told").replaceChildren();
    byId("guess-hint").hidden = false;
    byId("guess-said").textContent = "";
    byId("guess-answers").replaceChildren(...answers.map((c) => {
      const b = elem("button", "panel", names.get(c));
      b.type = "button";
      b.addEventListener("click", () => {
        at.a.push(c);
        keep("guess", at);
        tell({ id, answers, code }, c);
      });
      return b;
    }));
    ahead = round[n + 1] ? picture(round[n + 1].id) : null;
  }

  function tell({ id, answers, code }, mine) {
    const v = videos[id], told = byId("guess-told"), foot = elem("div", "guess-foot"), next = elem("button", "do-it", say(at.a.length === round.length ? "The result" : "Next"));
    marks(byId("guess-marks"));
    [...byId("guess-answers").children].forEach((b, i) => {
      const c = answers[i];
      b.disabled = true;
      if (c === code) b.classList.add("good");
      else if (c === mine) b.classList.add("bad");
      if (c === code || c === mine) b.append(elem("span", "side-meta", say(c === code ? "right" : "your answer")));
    });
    byId("guess-said").textContent = mine === code ? say("Right, {country}.", { country: names.get(code) }) : say("No, it is {country}.", { country: names.get(code) });
    next.type = "button";
    next.addEventListener("click", () => {
      draw();
      byId(byId("guess-end").hidden ? "guess-answers" : "guess-copy").focus();      // not an answer: Enter pressed twice would give it
    });
    const title = streamName(v).name;
    foot.append(playButton(v, 0, title, true), next);
    told.replaceChildren(videoLink(v, 0, "guess-title", title), elem("span", "side-meta", [v.date ? longDay(v.date) : "", names.get(code)].filter(Boolean).join(", ")), foot);
    told.hidden = false;
    byId("guess-hint").hidden = true;
    next.focus();
  }

  function end() {
    const score = say("{n} of {all}", { n: right(), all: round.length }), site = meta.site.title || say("Archive");
    const line = at.n === 1 ? say("{site}, which country is this? {day}: {score}", { site, day: dayName, score })
      : say("{site}, which country is this? {day}, ten number {n}: {score}", { site, day: dayName, n: at.n, score });
    byId("guess-day").textContent = say("Which country is this? {day}", { day: dayName });
    byId("guess-score").textContent = score;
    marks(byId("guess-all"));
    byId("guess-line").textContent = line;
    const copy = elem("button", "do-it", say("Copy the result")), again = elem("button", "", say("Another ten"));
    copy.type = again.type = "button";
    copy.id = "guess-copy";
    copy.addEventListener("click", () => copyLine(copy, line, say("Copied"), say("copy this line")));
    again.addEventListener("click", () => {
      at = { d: day, n: at.n + 1, a: [] };
      open();
      keep("guess", at);
      byId("guess-answers").focus();
    });
    byId("guess-again").replaceChildren(copy, again);
  }
})();
