// The show of a year: one big thing at a time over the whole window, for whoever tells it to an
// audience (D-144). Nothing goes on by itself and nothing makes a sound unasked: the one who talks
// decides when the next card comes. Keys, a click, a swipe, or the buttons below.
"use strict";

const QUIET_MS = 2500;       // the bar and the pointer hide after this, so a stream shows only the card
const SWIPE = 50;            // px a finger goes for the next card
const LINES = 6;             // rows of a list on one card
const LIGHT_MS = 650;        // one country of the map

// `y` is what year.js gathered. `full`: fill the screen, which a browser allows only after a press.
function openShow(y, opener, full) {
  const cards = showCards(y), box = elem("div"), stage = elem("div"), bar = elem("div");
  let at = 0, leave = () => {}, quiet = 0, wasFull = false;
  box.id = "show";
  box.tabIndex = -1;
  for (const [k, v] of [["role", "dialog"], ["aria-modal", "true"], ["aria-label", say("The show of {year}", { year: y.name })]]) box.setAttribute(k, v);
  stage.id = "show-card";
  stage.setAttribute("aria-live", "polite");
  bar.id = "show-bar";
  const button = (sign, label, press) => {
    const b = elem("button", "", sign);
    b.type = "button";
    if (label) b.setAttribute("aria-label", label);
    b.addEventListener("click", press);
    return b;
  };
  const back = button("<", say("the card before"), () => go(at - 1)), next = button(">", say("the next card"), () => go(at + 1));
  const done = elem("div", "part-bar"), fill = done.appendChild(elem("div")), where = elem("span");
  bar.append(back, next, done, where, button(say("End the show"), "", end));
  box.append(stage, bar);
  const others = [...document.body.children];
  for (const e of others) e.inert = true;            // a player that opens later is none of them
  document.documentElement.classList.add("showing");
  document.body.append(box);
  document.addEventListener("keydown", keys, true);  // before the one that closes the player
  document.addEventListener("fullscreenchange", left);
  if (full && document.documentElement.requestFullscreen) {
    document.documentElement.requestFullscreen().then(() => { wasFull = true; }, () => { /* then it fills the window */ });
  }
  gestures(box, (step) => go(at + step));
  for (const what of ["pointermove", "pointerdown", "focusin"]) box.addEventListener(what, stir);
  box.focus({ preventScroll: true });
  go(0);
  stir();

  function go(to) {
    if (to < 0 || to >= cards.length) return;
    closePlayer();
    leave();
    at = to;
    const card = cards[at]();
    leave = card.leave || (() => {});
    stage.replaceChildren(card.box || card);
    fill.style.width = `${((at + 1) / cards.length * 100).toFixed(1)}%`;
    where.textContent = say("{n} of {all}", { n: at + 1, all: cards.length });
    back.disabled = !at;
    next.disabled = at === cards.length - 1;
    if (document.activeElement === document.body) box.focus({ preventScroll: true });      // its button went
  }

  function keys(e) {
    if (e.ctrlKey || e.altKey || e.metaKey) return;
    const pressed = e.target.closest?.("button, a, video") && (e.key === " " || e.key === "Enter");
    const step = { ArrowRight: 1, ArrowDown: 1, PageDown: 1, " ": 1, ArrowLeft: -1, ArrowUp: -1, PageUp: -1 }[e.key];
    if (e.key === "Escape" && !player) end();
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(cards.length - 1);
    else if (step && !pressed && !(player && e.target.closest?.(".player"))) go(at + step);
    else return;
    e.preventDefault();
  }

  function stir() {
    clearTimeout(quiet);
    box.classList.remove("quiet");
    quiet = setTimeout(() => box.classList.add("quiet"), QUIET_MS);
  }

  function left() { if (wasFull && !document.fullscreenElement) end(); }

  function end() {
    closePlayer();
    leave();
    clearTimeout(quiet);
    document.removeEventListener("keydown", keys, true);
    document.removeEventListener("fullscreenchange", left);
    box.remove();
    for (const e of others) e.inert = false;
    document.documentElement.classList.remove("showing");
    if (document.fullscreenElement) document.exitFullscreen();
    opener.focus({ preventScroll: true });
  }
}

// A click on the left third goes back, anywhere else on; a finger may also swipe. A tap acts on
// its click, or a tenth of a second later: Chromium sends none for a tap soon after a swipe.
function gestures(box, step) {
  const free = (e) => !e.target.closest("button, a[href]");
  let from = null, waiting = 0;
  const tap = (x) => step(x < innerWidth / 3 ? -1 : 1);
  box.addEventListener("pointerdown", (e) => { from = e.isPrimary && e.button === 0 && free(e) ? { x: e.clientX, y: e.clientY } : null; });
  box.addEventListener("pointercancel", () => { from = null; });
  box.addEventListener("pointerup", (e) => {
    if (!from || !e.isPrimary) return;
    const [dx, dy, x] = [e.clientX - from.x, e.clientY - from.y, e.clientX];
    from = null;
    if (Math.abs(dx) > SWIPE && Math.abs(dx) > Math.abs(dy)) step(dx < 0 ? 1 : -1);
    else if (Math.hypot(dx, dy) < 10) {
      waiting = setTimeout(() => { waiting = 0; tap(x); }, 100);
    }
  });
  box.addEventListener("click", (e) => {
    if (!waiting) return;
    clearTimeout(waiting);
    waiting = 0;
    if (free(e)) tap(e.clientX);
  });
}

// --- the cards ---------------------------------------------------------------------------------

// Each card is made when it comes, so its pictures are asked for only then.
function showCards(y) {
  const { o, months } = y, cards = [], calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const scene = (...parts) => {
    const s = elem("section", "scene");
    s.append(...parts.filter(Boolean));
    return s;
  };
  const p = (text, name = "") => (text ? elem("p", name, text) : null), h = (text) => elem("h2", "", text);
  const pic = (id) => {
    const a = streamPicture(id, y.videos[id], { length: false }), plain = elem("span", a.className);
    plain.append(...a.childNodes);                   // a picture on a card is no link: a click goes on
    return plain;
  };
  const wall = (ids, most, name = "") => {           // as many rows as columns, so it has the shape of the screen
    const across = Math.min(most, Math.floor(Math.sqrt(ids.length)));
    if (!across) return null;
    const w = elem("div", `wall ${name}`), every = ids.length / across ** 2;
    w.style.setProperty("--across", across);
    w.append(...Array.from({ length: across ** 2 }, (_, i) => pic(ids[Math.floor(i * every)])));
    return w;
  };
  const beside = (words, picture) => {               // words on the left, pictures on the right
    if (!picture) return scene(...words);
    const text = elem("div"), s = scene(text, picture);
    text.append(...words.filter(Boolean));
    s.classList.add("side");
    return s;
  };
  const one = (id) => {
    if (!y.videos[id].pic) return null;
    const w = wall([id], 1, "one");
    return w;
  };
  const list = (title, rows) => {
    const ul = elem("ul");
    for (const [name, more] of rows.slice(0, LINES)) {
      const li = elem("li", "", name);
      if (more) li.append(" ", elem("span", "", more));
      ul.append(li);
    }
    return scene(h(title), ul, p(rows.length > LINES ? say("and {n} more", { n: rows.length - LINES }) : ""));
  };
  const big = (over, number, under, more) => scene(p(over), elem("b", "", number), under && h(under), p(more));

  cards.push(() => scene(wall(months.flatMap((m) => y.pictures(m, 5)), 7, "behind"), p(y.site), elem("b", "", y.name), p(y.when)));
  cards.push(() => big(say("Live for"), fmtN(Math.round(o.hours)), say("hours"), y.nonstop && say("That is {long}.", { long: y.nonstop })));
  cards.push(() => {
    const grid = y.days();
    for (const a of grid.querySelectorAll("a")) a.removeAttribute("href");     // a click goes on
    return scene(h(plural(o.days, "day live", "days live")), grid, p(y.inARow));
  });
  if (y.countries.length) {
    cards.push(() => {
      const fresh = y.countries.filter((c) => c.fresh).length, told = p(" ", "world-now"), place = elem("div", "world-box");
      const s = scene(h([plural(y.countries.length, "country", "countries"), fresh ? say(fresh === y.countries.length ? "all for the first time" : "{n} for the first time", { n: fresh }) : ""].filter(Boolean).join(", ")), place, told);
      let timer = 0, gone = false;
      y.world(y.countries).then(({ svg, light }) => {
        if (gone) return;
        place.replaceChildren(svg);
        let n = calm ? y.countries.length : 0;
        const next = () => {
          light(n);
          told.textContent = n ? y.countries[n - 1].name : "\u00a0";
          if (n === y.countries.length) {
            clearInterval(timer);
            told.textContent = fresh ? say("orange: for the first time") : "\u00a0";
          }
          n++;
        };
        timer = setInterval(next, LIGHT_MS);
        next();
      });
      return { box: s, leave: () => { gone = true; clearInterval(timer); } };
    });
  }
  // A month is one card: its numbers and chosen moments beside its pictures, those of the moments first.
  const chosen = (m) => {
    const ul = elem("ul", "chosen");
    for (const { v: id, t, title, clip } of m.moments.slice(0, LINES)) {
      const v = y.videos[id], li = elem("li"), what = elem("span", "what", title);
      const play = clip ? playSign(elem("button", "play")) : playButton(v, t, title);
      if (clip) {
        play.type = "button";
        play.setAttribute("aria-label", say("Play here: {title}, {time}", { title, time: fmtTs(t) }));
        play.addEventListener("click", () => openClip(v, t, title, `data/clips/${clip}.mp4`, play));
      }
      if (play) play.addEventListener("click", () => player?.box.querySelector(".size")?.click());      // big at once
      li.append(play, what, elem("span", "when", shortDay(v.date)));
      ul.append(li);
    }
    return ul;
  };
  for (const m of months) {
    cards.push(() => {
      const own = [...new Set(m.moments.slice(0, LINES).map(({ v }) => String(v)))].filter((id) => y.videos[id].pic);
      const ids = [...own, ...y.pictures(m, 9, (d) => d).filter((id) => !own.includes(id))];
      const shown = new Set(ids.slice(0, Math.min(3, Math.floor(Math.sqrt(ids.length))) ** 2));      // what the wall has room for
      return beside([p(y.name, "month-of"), h(m.name), p(hoursOnDays(m)), p(m.countries.join(", ")), m.moments.length ? chosen(m) : null,
        p(m.moments.length > LINES ? say("and {n} more", { n: m.moments.length - LINES }) : "")], wall(m.ids.filter((id) => shown.has(id)), 3));
    });
  }
  if (y.longest.length) {
    const [id, seconds] = y.longest[0];
    cards.push(() => beside([p(say("The longest stream"), "month-of"), h(streamName(y.videos[id]).name), p(`${shortDay(y.videos[id].date)}, ${spanText(Math.floor(seconds / 60) * 60)}`)], one(id)));
  }
  if (o.words) cards.push(() => big(say("Words said"), bigN(o.words), "", say("{n} different ones", { n: o.different })));
  if (y.said.length) {
    cards.push(() => {
      const pills = elem("div", "pills");
      pills.append(...y.said.slice(0, 12).map(([w]) => elem("span", "pill", w)));
      return scene(h(say("The words of this year")), pills);
    });
  }
  if (y.trips.length) cards.push(() => list(say("Trips"), y.trips.map((t) => [t.title, t.facts.meta.replaceAll(" - ", ", ")])));
  const told = y.challenges.filter((c) => c.status === "done" || y.features.count_failed !== false);
  if (told.length) cards.push(() => list(say("Challenges"), told.map((c) => [c.title, say(SIGNS[c.status][0])])));
  for (const { c, n } of y.counters) cards.push(() => big(c.name, fmtN(n), "", c.every ? say("times said") : ""));
  cards.push(() => scene(p(y.site), h(say(y.runs ? "That was {year} so far." : "That was {year}.", { year: y.name }))));
  return cards;
}
