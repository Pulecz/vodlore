// The show of a year: one big thing at a time over the whole window, for whoever tells it to an
// audience (D-144). Nothing goes on by itself and nothing makes a sound unasked: the one who talks
// decides when the next card comes. Keys, a click, a swipe, or the buttons below.
"use strict";

const QUIET_MS = 2500;       // the bar and the pointer hide after this, so a stream shows only the card
const SWIPE = 50;            // px a finger goes for the next card
const LINES = 6;             // rows of a list on one card
const LIGHT_MS = 650;        // one country of the map
const FEW_MOMENTS = 3;       // of a month: so many have a picture each
const TILES = 24;            // new countries on one card
const DAYS_NAMED = 5;        // on the map of a trip

// `y` is what year.js gathered. `full`: fill the screen, which a browser allows only after a press.
function openShow(y, opener, full) {
  const cards = showCards(y, () => go(0)), box = elem("div"), stage = elem("div"), bar = elem("div");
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
    for (const id of cards[at + 1]?.ahead || []) new Image().src = `data/pictures/large/${id}.jpg`;      // it is there when its card comes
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

// Each card is made when it comes, so its pictures are asked for only then, and the large ones of
// the next card. `first` goes back to the beginning.
function showCards(y, first) {
  const { o, months } = y, cards = [], calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const scene = (...parts) => {
    const s = elem("section", "scene");
    s.append(...parts.filter(Boolean));
    return s;
  };
  const p = (text, name = "") => (text ? elem("p", name, text) : null), h = (text) => named("h2", "", text);
  const pic = (id) => {
    const a = streamPicture(id, y.videos[id], { length: false }), plain = elem("span", a.className);
    plain.append(...a.childNodes);                   // a picture on a card is no link: a click goes on
    return plain;
  };
  // The large picture (D-150) in its place; the small one stands there until it has come, and stays without it.
  const large = (id) => {
    const img = elem("img", "large"), small = `data/pictures/${id}.jpg`;
    img.alt = "";
    img.style.backgroundImage = `url(${small})`;
    img.src = y.videos[id].pic === 2 ? `data/pictures/large/${id}.jpg` : small;
    img.addEventListener("error", () => { img.src = small; }, { once: true });
    return img;
  };
  const wordsBox = (words) => {
    const text = elem("div", "words");
    text.append(...words.filter(Boolean));
    return text;
  };
  const full = (id, words, right, name = "") => {     // one picture over the whole screen, words at its lower edge
    const back = elem("div", "back"), s = scene(back, wordsBox(words), right);
    back.append(large(id));
    s.className = `scene full ${name}`;
    return s;
  };
  const add = (ids, make) => cards.push(Object.assign(make, { ahead: ids.filter((id) => y.videos[id]?.pic === 2) }));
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
  const big = (over, number, under, more) => {
    const b = elem("b", "", number);
    b.style.setProperty("--long", letters(number));
    return scene(p(over), b, under && h(under), p(more));
  };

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
  // The countries that were new, each with a picture of a stream there: all of them on one card.
  const fresh = y.countries.filter((c) => c.fresh), seen = fresh.slice(0, TILES);
  if (seen.some((c) => y.videos[c.v]?.pic)) {
    add(seen.map((c) => c.v), () => {
      const grid = elem("div", "tiles"), down = [1, 3, 8, 15].filter((n) => n < seen.length + (seen.length === 1)).length, wide = Math.ceil(seen.length / down);
      const tall = Math.min(seen.length, seen.length > 12 ? 3 : 2);
      for (const [k, n] of [["--wide", wide], ["--down", down], ["--wide-tall", tall], ["--down-tall", Math.ceil(seen.length / tall)]]) grid.style.setProperty(k, n);
      grid.append(...seen.map((c) => {
        const t = elem("div", "tile");
        if (y.videos[c.v]?.pic) t.append(large(c.v));
        t.append(named("span", "tile-name", c.name), elem("span", "when", shortDay(c.first)));
        return t;
      }));
      const s = scene(h(say(fresh.length === 1 ? "One country for the first time" : "{n} countries for the first time", { n: fresh.length })), grid,
        p(fresh.length > TILES ? say("and {n} more", { n: fresh.length - TILES }) : ""));
      s.classList.add("filled");
      return s;
    });
  }
  // A month is one card: its numbers and its chosen moments on one picture over the whole screen. Three
  // moments or fewer have a picture each. Without a large picture they stand beside the small ones.
  const chosen = (m, few) => {
    const ul = elem("ul", `chosen ${few ? "few" : "many"}`);
    ul.style.setProperty("--n", Math.min(LINES, m.moments.length));
    for (const { v: id, t, title, clip } of m.moments.slice(0, LINES)) {
      const v = y.videos[id], li = elem("li"), what = elem("span", "what", title), shot = elem("span", "shot");
      const play = clip ? playSign(elem("button", "play")) : playButton(v, t, title);
      if (clip) {
        play.type = "button";
        play.setAttribute("aria-label", say("Play here: {title}, {time}", { title, time: fmtTs(t) }));
        play.addEventListener("click", () => openClip(v, t, title, `data/clips/${clip}.mp4`, play));
      }
      if (play) play.addEventListener("click", () => player?.box.querySelector(".size")?.click());      // big at once
      if (few && v.pic) shot.append(pic(id));
      if (play) shot.append(play);
      li.append(shot, what, elem("span", "when", shortDay(v.date)));
      ul.append(li);
    }
    return ul;
  };
  // The longest stream of a list with a large picture; first those that are on no moment's card.
  const used = new Set();                            // no two cards with the same one, while there is another
  const largest = (ids, taken = []) => {
    const have = ids.filter((id) => y.videos[id]?.pic === 2).sort((a, b) => y.videos[b].dur - y.videos[a].dur);
    const id = have.find((x) => !taken.includes(String(x)) && !used.has(String(x))) || have[0];
    used.add(String(id));
    return id;
  };
  for (const m of months) {
    const of = m.moments.slice(0, LINES).map(({ v }) => String(v)), face = largest(m.ids, of), few = m.moments.length <= FEW_MOMENTS;
    const words = () => [p(y.name, "month-of"), h(m.name), p(hoursOnDays(m)), p(m.countries.join(", "))];
    const rest = () => p(m.moments.length > LINES ? say("and {n} more", { n: m.moments.length - LINES }) : "");
    if (face) {
      add([face], () => full(face, [...words(), rest()], m.moments.length ? chosen(m, few) : null));
      continue;
    }
    cards.push(() => {
      const own = [...new Set(of)].filter((id) => y.videos[id].pic);
      const ids = [...own, ...y.pictures(m, 9, (d) => d).filter((id) => !own.includes(id))];
      const shown = new Set(ids.slice(0, Math.min(3, Math.floor(Math.sqrt(ids.length))) ** 2));      // what the wall has room for
      return beside([...words(), m.moments.length ? chosen(m, false) : null, rest()], wall(m.ids.filter((id) => shown.has(id)), 3));
    });
  }
  if (y.longest.length) {
    const [id, seconds] = y.longest[0], v = y.videos[id];
    const words = () => [p(say("The longest stream"), "month-of"), h(streamName(v).name), p(`${shortDay(v.date)}, ${spanText(Math.floor(seconds / 60) * 60)}`)];
    if (v.pic === 2) add([id], () => full(id, words(), null, "titled"));
    else cards.push(() => beside(words(), one(id)));
  }
  if (o.words) cards.push(() => big(say("Words said"), bigN(o.words), "", say("{n} different ones", { n: o.different })));
  if (y.said.length) {
    cards.push(() => {
      const pills = elem("div", "pills");
      pills.append(...y.said.slice(0, 12).map(([w]) => elem("span", "pill", w)));
      return scene(h(say("The words of this year")), pills);
    });
  }
  // A trip with a route is its map, another one its largest picture; those with neither share a list.
  const facts = (t) => t.facts.meta.replaceAll(" - ", ", "), plain = [];
  for (const t of y.trips) {
    const ids = Object.keys(t.videos).filter((id) => y.videos[id]?.pic).sort((a, b) => y.videos[a].date.localeCompare(y.videos[b].date) || a - b);
    const face = largest(ids), some = ofThree(ids, (id) => y.videos[id].dur, face && !t.days ? [face] : []);
    const words = () => [p(say("Trip"), "month-of"), named("h2", "", t.title, Boolean(t.days)), p(facts(t))];
    const shots = () => {
      const ul = elem("ul", "shots");
      ul.append(...some.map((id) => {
        const li = elem("li"), day = t.videos[id].day;
        li.append(large(id), elem("span", "when", day == null ? shortDay(y.videos[id].date) : say("Day {n}", { n: day })));
        return li;
      }));
      return some.length ? ul : null;
    };
    if (t.days) add(some, () => { const s = scene(way(t), wordsBox([...words(), fanLine(t)]), shots()); s.classList.add("way-card"); return s; });
    else if (face) add([face, ...some], () => full(face, words(), shots()));
    else plain.push(t);
  }
  if (plain.length) cards.push(() => list(say("Trips"), plain.map((t) => [t.title, facts(t)])));
  const told = y.challenges.filter((c) => c.status === "done" || y.features.count_failed !== false);
  if (told.length) cards.push(() => list(say("Challenges"), told.map((c) => [c.title, say(SIGNS[c.status][0])])));
  for (const { c, n } of y.counters) cards.push(() => big(c.name, fmtN(n), "", c.every ? say("times said") : ""));
  cards.push(() => {
    const sums = elem("div", "sums"), again = iconed(elem("button", "", say("Again")), "again"), row = elem("div", "end-row");
    for (const [n, what] of [[say("{n} h", { n: Math.round(o.hours) }), say("Live")], [fmtN(o.days), say("Days live")],
      y.countries.length ? [fmtN(y.countries.length), say("Countries")] : null, o.words ? [bigN(o.words), say("Words said")] : null].filter(Boolean)) {
      const d = elem("div");
      d.append(elem("strong", "", n), elem("span", "", what));
      sums.append(d);
    }
    again.type = "button";
    again.addEventListener("click", first);
    row.append(again, savesPicture(iconed(elem("button", "", say("Save as a picture")), "image"), () => y));
    const s = scene(wall(months.flatMap((m) => y.pictures(m, 5)), 7, "behind"), p(y.site, "month-of"), h(say(y.runs ? "That was {year} so far." : "That was {year}.", { year: y.name })), sums, row);
    s.classList.add("last");
    return s;
  });
  return cards;
}

// How wide a text is in letters: one of Korean, Chinese or an emoji counts for more.
const letters = (text) => [...text].reduce((n, c) => n + (c > "\u02ff" ? 1.6 : 1), 0);

// A name whose size follows its longest word, so none is broken in two; or all of it, for one line.
function named(tag, cls, text, whole = false) {
  const e = elem(tag, cls, text);
  e.style.setProperty("--long", Math.max(...(whole ? [text] : text.split(/\s+/)).map(letters)));
  return e;
}

// Three of `ids`, one from each third of them: the one with the most of `by`, none that is in `not`.
function ofThree(ids, by, not) {
  const left = ids.filter((id) => !not.includes(id)), out = [], part = left.length / Math.min(3, left.length);
  for (let i = 0; i < Math.min(3, left.length); i++) {
    out.push(left.slice(Math.round(i * part), Math.round((i + 1) * part)).reduce((a, b) => (by(b) > by(a) ? b : a)));
  }
  return out;
}

// The map of a trip over the whole window: its way left of the pictures and below the title, on a
// tall window between them. Some days are named, at the middle of their line and not where it ends.
function way(t) {
  const [w, h, tall] = [innerWidth, innerHeight, innerHeight > innerWidth];
  const at = tall ? { x: .08, y: .27, w: .84, h: .36 } : { x: .06, y: .34, w: .58, h: .5 };
  const { svg, project } = miniMap({ width: w * at.w, height: h * at.h, bbox: t.bbox, land: t.land, trips: [t], label: say("the route of {trip}", { trip: t.title }) });
  svg.setAttribute("viewBox", `${-w * at.x} ${-h * at.y} ${w} ${h}`);
  svg.setAttribute("preserveAspectRatio", "xMidYMid slice");
  const days = Object.keys(t.days).map(Number).sort((a, b) => a - b), named = Math.min(DAYS_NAMED, days.length), size = Math.max(13, Math.min(w, h) * .026);
  let last = null;
  const taken = [];
  for (const [name, lon, lat] of t.places || []) nameBeside(svg, name, ...project([lon, lat]), taken, w * at.w);
  for (let i = 0; i < (t.places ? 0 : named); i++) {
    const day = days[named === 1 ? 0 : Math.round(i * (days.length - 1) / (named - 1))], line = t.days[day].flat();
    if (!line.length) continue;
    const [x, y] = project(line[Math.floor(line.length / 2)]);
    if (last && Math.hypot(x - last[0], y - last[1]) < size * 3.4) continue;      // the names would lie over each other
    last = [x, y];
    const name = svgElem("text", { x: x + size, y: y + size * 1.3, "font-size": size });
    name.textContent = say("Day {n}", { n: day });
    svg.append(svgElem("circle", { cx: x, cy: y, r: size * .42, class: "stop" }), name);
  }
  return svg;
}
