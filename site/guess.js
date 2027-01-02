// "Which country is this?" (D-155, D-197, D-204): ten questions a day, the same for everybody, so people can
// compare. Each shows pictures of the place, and one taps on the globe where it was; the nearer, the more points. The
// title comes after the answer, because many titles carry the flag. guess.json knows no more than the map does: a
// stream whose place still waits is in none of its days.
// guess.html?exact is the second game, "Where exactly was this?" (D-236): ten other streams, and the kilometres to the
// place itself count. The result of the first one leads to it, and nothing else does (D-237).
"use strict";

(async function () {
  const [meta, videos, collections] = await Promise.all(["meta", "videos", "collections"].map((n) => loadData(`${n}.json`)));
  const byId = (id) => document.getElementById(id), wish = new URLSearchParams(location.search).has("exact");
  const drawn = meta.guess && meta.features?.guess !== false ? await loadData("guess.json", null) : null;       // `features` is empty before mountPage
  const games = drawn && { guess: guessToday(drawn, Date.now()), ...(drawn.exact && { "guess-exact": guessToday(drawn, Date.now(), drawn.exact) }) };    // a small archive has the first one only
  const exact = wish && Boolean(drawn?.exact) && !toGo("guess");
  mountPage(meta, exact ? "Where exactly was this?" : "Which country is this?", collections);
  if (!drawn) {
    byId("guess-note").textContent = say("There is no game here: it needs ten streams with a picture in four countries.");
    byId("guess-note").hidden = false;
    return;
  }
  const KEPT = exact ? "guess-exact" : "guess", OTHER = exact ? "guess" : "guess-exact";
  const { day, next, ten: all } = games[KEPT], ten = all.filter(({ id }) => videos[id]);
  const dayName = dayWords(day, { day: "numeric", month: "long" });
  const NEAR = 60, SMALL = 3, FINGER = 30;               // points of a yellow square; units and km of a country that a finger covers
  const TOWNS = 2;                                       // so many are named with a stream
  const STEP = 60, FINE = 8;                             // pixels that an arrow key turns the globe, with Shift the small one
  const answers = savedAnswers(KEPT);                    // {video id: [longitude, latitude, km, points]}
  const body = document.body.classList, host = byId("guess-map"), sure = byId("guess-sure");
  let ahead = null;                                      // the pictures of the next question, on their way already
  let spot = null, open = false;                         // the pin, and whether it can be moved
  let map = null, stop = () => {};                       // the globe, and what ends the countdown
  const canGlobe = Boolean(meta.satellite_tiles) && features.satellite !== false;
  body.add(canGlobe ? "globe" : "flat");
  byId("guess-title").textContent = say(exact ? "Where exactly was this?" : "Which country is this?");
  host.addEventListener("pointerdown", () => body.add("small-pictures"));      // on a phone they lie over the globe
  byId("guess-larger").addEventListener("click", larger);
  window.visualViewport?.addEventListener("resize", zoomed);
  zoomed();
  if (at() < ten.length) draw();                         // the outlines are 1.5 MB: the pictures do not wait for them
  const [land, known, library] = await Promise.all([landShapes(), loadData("places.json", null).catch(() => null), canGlobe && mapLibrary()]);
  const naming = countryNamer(), name = (code) => naming(code, land.get(code)?.name || code);
  if (at() < ten.length) map = theMap();
  draw();

  function savedAnswers(key) {
    const saved = kept(key, null), good = (a) => Array.isArray(a) && a.length === 4 && a.every(Number.isFinite);
    return saved && saved.d === games[key].day && saved.a && !Array.isArray(saved.a) ? Object.fromEntries(Object.entries(saved.a).filter(([, a]) => good(a))) : {};
  }

  // How many of the ten of that game have no answer yet.
  function toGo(key) {
    const had = savedAnswers(key);
    return games[key].ten.filter(({ id }) => videos[id] && !had[id]).length;
  }

  // The first one without an answer. A stream that left the site gave its place to another one, and only that one is asked.
  function at() {
    const n = ten.findIndex(({ id }) => !answers[id]);
    return n < 0 ? ten.length : n;
  }

  function draw() {
    const n = at(), over = n === ten.length;
    body.toggle("guessing", !over);
    body.remove("told");
    byId("guess-stage").hidden = over;
    byId("guess-end").hidden = !over;
    if (over) end();
    else ask(ten[n], n);
  }

  function points() {
    return ten.reduce((sum, { id }) => sum + (answers[id]?.[3] || 0), 0);
  }

  function level([, , km, got]) {
    return (exact ? got === 100 : !km) ? "good" : got >= NEAR ? "near" : "bad";
  }

  function marks(here = -1) {
    const box = byId("guess-marks"), n = (what) => ten.filter(({ id }) => answers[id] && level(answers[id]) === what).length;
    box.setAttribute("aria-label", say(exact ? "{right} at the place, {near} near it, {far} far away, {left} to go" : "{right} in the right country, {near} near it, {far} far away, {left} to go", { right: n("good"), near: n("near"), far: n("bad"), left: ten.filter(({ id }) => !answers[id]).length }));
    box.replaceChildren(...ten.map(({ id }, i) => elem("i", answers[id] ? level(answers[id]) : i === here ? "here" : "")));
    byId("guess-sum").textContent = byId("guess-got").textContent = plural(points(), "point");
  }

  // --- a question --------------------------------------------------------------------------------

  // The pictures of the place, or the one of the stream where there are none.
  function pictures({ id, at: seconds }) {
    const list = seconds.length ? seconds.map((t) => pictureAt(id, t)) : [sizedPicture(id, videos[id], "(max-width: 720px) 100vw, 470px")];
    list.forEach((img, i) => {
      img.dataset.v = id;
      img.loading = "eager";                            // a lazy one that is not in the page never comes
      img.alt = say("picture {n} of {all}", { n: i + 1, all: list.length });
    });
    return list;
  }

  // The first one is large. A press on it shows it across the whole window, a press on another one changes the two.
  // On a phone all of them are large.
  function show(list) {
    byId("guess-picture").replaceChildren(...list.map((img, i) => {
      const b = elem("button"), sign = elem("span", "whole-sign");
      b.type = "button";
      sign.append(byId("guess-larger").firstElementChild.cloneNode(true));
      b.append(img, sign);
      b.addEventListener("click", () => {
        const mine = b.querySelector("img"), large = byId("guess-picture").querySelector("img");
        if (mine === large || window.matchMedia("(max-width: 720px)").matches) return wholeWindow(list, list.indexOf(mine));
        b.prepend(large);                                // it leaves the first place by that
        byId("guess-picture").firstElementChild.prepend(mine);
      });
      return b;
    }));
    byId("guess-picture").scrollLeft = 0;
  }

  // One picture across the whole window. Esc or a press closes it, the arrow keys go to the others. On a phone that
  // is held upright it is twice as wide as the screen, and a finger moves it.
  function wholeWindow(list, n) {
    const box = elem("dialog", "guess-whole"), pane = elem("div", "whole-pane"), foot = elem("div", "whole-foot"), told = elem("span"), close = elem("button", "whole-close", "\u00d7");
    const turn = (step) => {
      n = (n + step + list.length) % list.length;
      const img = list[n].cloneNode();
      if (img.srcset) img.sizes = "100vw";
      pane.replaceChildren(img);
      told.textContent = img.alt;
      pane.scrollLeft = (pane.scrollWidth - pane.clientWidth) / 2;
    };
    told.setAttribute("role", "status");
    for (const [step, name] of [[-1, say("The picture before")], [1, say("The next picture")]]) {
      const b = elem("button");
      b.type = "button";
      b.append(arrowSign(step > 0));
      b.setAttribute("aria-label", name);
      b.addEventListener("click", () => turn(step));
      if (list.length > 1) foot.append(b);
    }
    foot.firstElementChild?.after(told);
    close.type = "button";
    close.setAttribute("aria-label", say("Close"));
    box.setAttribute("aria-label", say("The pictures of this question"));
    box.append(pane, close, foot);
    box.addEventListener("click", (e) => { if (!e.target.closest(".whole-foot")) box.close(); });
    box.addEventListener("keydown", (e) => {
      e.stopPropagation();                               // the globe behind it does not turn
      const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (step) { e.preventDefault(); turn(step); }
    });
    box.addEventListener("close", () => box.remove());
    document.body.append(box);
    box.showModal();
    turn(0);
  }

  // On a phone: the small row is large again, at the picture that was pressed.
  function larger(e) {
    const box = byId("guess-picture"), all = [...box.children], n = all.findIndex((b) => e.clientX <= b.getBoundingClientRect().right);
    body.remove("small-pictures");
    box.scrollLeft = all.at(n).offsetLeft - all[0].offsetLeft;
  }

  // While somebody plays two fingers belong to the globe. A page that is zoomed already must get small again.
  function zoomed() {
    body.toggle("page-zoomed", window.visualViewport?.scale > 1.01);
  }

  function ask(question, n) {
    const { id } = question, onGlobe = canGlobe && (!map || map.set), warmUp = !n && wish && !exact && games[OTHER] && say("First the country, then the exact place.");
    if (byId("guess-picture").querySelector("img")?.dataset.v !== id) {
      show(ahead?.[0].dataset.v === id ? ahead : pictures(question));
      body.remove("small-pictures");
    }
    byId("guess-when").textContent = `${dayName},`;
    byId("guess-number").textContent = say("{n} of {all}", { n: n + 1, all: ten.length });
    byId("guess-how").replaceChildren(
      elem("span", "on-wide", [warmUp, say(onGlobe ? "Tap the globe where this was. Drag to turn it." : "Tap on the map where this was."), n ? "" : say(exact ? "Zoom in: up to 25 km from the place it is 100 points." : "The nearer, the more points.")].filter(Boolean).join(" ")),
      elem("span", "on-phone", warmUp || say(exact && !n ? "Zoom in, then tap the place." : "Tap the globe where this was.")));
    byId("guess-told").hidden = true;
    byId("guess-told").replaceChildren();
    byId("guess-ask").hidden = false;
    byId("guess-said").textContent = "";
    marks(n);
    free();
    open = Boolean(map);
    if (map) map.fresh();
    const after = ten.slice(n + 1).find((q) => !answers[q.id]);
    ahead = after ? pictures(after) : null;
  }

  function free() {
    spot = null;
    sure.hidden = true;
    body.remove("has-pin");
  }

  // The pin stands at `point`, [longitude, latitude], unless the question is answered.
  function chosen(point) {
    if (!open || !point) return false;
    spot = point;
    sure.hidden = false;
    body.add("has-pin");
    return true;
  }

  // How much of the map lies under something: the panel at its left, or on a phone the small pictures above and the button or the answer below.
  function room() {
    const [box, panel, view, low] = ["guess-map", "guess-panel", "guess-view", byId("guess-told").hidden ? "guess-ask" : "guess-told"].map((id) => byId(id).getBoundingClientRect());
    if (panel.width < box.width * 0.7) return { left: panel.right - box.left };
    return { top: view.bottom - box.top, bottom: box.bottom - low.top };
  }

  // The globe, or the flat map where the site has no picture of the earth or the browser cannot draw it.
  // {fresh(): nothing on it, tell(code, gap, place): the country and the way to it}
  function theMap() {
    const globe = library && gameGlobe(host, meta, land, { chosen, room });
    sure.addEventListener("click", () => { if (spot && open) answer(spot); });
    if (!globe) {
      body.remove("globe");
      body.add("flat");
      host.setAttribute("aria-label", say("the world without names: the arrow keys move your pin, Enter is your answer"));
      host.classList.add("world-box");
      return flatMap();
    }
    host.setAttribute("aria-label", say("the globe without names: the arrow keys turn it, Enter sets your pin in the middle, Enter again is your answer"));
    byId("guess-credit").replaceChildren(elem("span", "on-wide", `${say("satellite picture: NASA Blue Marble")}, ${say("borders: Natural Earth")}`), elem("span", "on-phone", "NASA Blue Marble, Natural Earth"), " - ", pageLink("vendor/LICENSES.txt", say("licences")));
    byId("guess-credit").hidden = false;
    host.addEventListener("keydown", (e) => {
      const to = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      if (e.target.closest("button") || e.ctrlKey || e.metaKey || e.altKey || !open) return;
      if (e.key === "Enter" && !e.repeat) {
        const [lon, lat] = globe.middle();
        e.preventDefault();
        if (spot && hav(spot, [lon, lat]) < 1) sure.click();
        else globe.set([lon, lat]);
      }
      if (!to) return;
      e.preventDefault();
      globe.turn(...to.map((n) => n * (e.shiftKey ? FINE : STEP)));
    });
    return { ...globe, tell: (code, gap, place) => globe.tell(code, spot, place, place || (gap.km ? gap.at : null), exact) };
  }

  function flatMap() {
    const svg = svgElem("svg", { class: "world", viewBox: `0 0 ${WORLD.w} ${WORLD.h}`, "aria-hidden": "true" });
    const paths = new Map([...land].map(([code, { d }]) => [code, svgElem("path", { d })])), ring = svgElem("circle", { class: "there" }), way = svgElem("path", { class: "way" });
    const pin = svgElem("path", { class: "pin", d: "M0 0C-3-6-9-10-9-17A9 9 0 1 1 9-17C9-10 3-6 0 0Z" });
    let p = null;                                        // the pin on the map
    svg.append(...paths.values(), ring, way, pin);
    host.replaceChildren(svg);
    const view = zoomable(svg, host, null, () => p);
    const put = (to) => {
      if (!chosen(offFlat(to))) return;                 // beside the world
      p = to;
      pin.style.transform = `translate(${p[0].toFixed(2)}px, ${p[1].toFixed(2)}px) scale(var(--px))`;
      pin.style.display = "";
    };
    svg.addEventListener("click", (e) => {
      const to = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse());
      put([to.x, to.y]);
    });
    host.addEventListener("keydown", (e) => {
      const to = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      if (e.target !== host || e.ctrlKey || e.metaKey || e.altKey || !open) return;
      if (e.key === "Enter" && p) { e.preventDefault(); sure.click(); }
      if (!to) return;
      e.preventDefault();
      const step = Number(svg.style.getPropertyValue("--px") || 1) * (e.shiftKey ? 3 : 14), from = p || [WORLD.w / 2, WORLD.h / 2];
      put(p ? [from[0] + to[0] * step, from[1] + to[1] * step] : from);
      view.hold(p);
    });
    return {
      fresh() {
        p = null;
        for (const x of paths.values()) x.removeAttribute("class");
        for (const x of [pin, ring, way]) x.style.display = "none";
        view.reset();
      },
      tell(code, gap) {
        const { box } = land.get(code), [x, y] = onFlat(gap.at), [cx, cy] = exact ? [x, y] : [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2];
        paths.get(code).setAttribute("class", "there");
        svg.insertBefore(paths.get(code), ring);         // its border lies over those of its neighbours
        if (exact || isSmall(code)) {
          for (const [k, v] of Object.entries({ cx, cy, r: 5 })) ring.setAttribute(k, v);
          ring.style.display = "";
        }
        if (gap.km && Math.abs(x - p[0]) < WORLD.w / 2) {             // else the way goes over the edge of the map
          way.setAttribute("d", `M${p.map((n) => n.toFixed(2)).join(" ")}L${x.toFixed(2)} ${y.toFixed(2)}`);
          way.style.display = "";
        }
        const all = [Math.min(box[0], p[0]), Math.min(box[1], p[1]), Math.max(box[2], p[0]), Math.max(box[3], p[1])], room = Math.max(0, 40 - (all[2] - all[0])) / 2;
        const tall = all[3] - all[1] + room;              // the pin stands above its point
        view.see([all[0] - room, all[1] - room / 2 - tall / 3, all[2] + room, all[3] + room / 2]);
      },
    };
  }

  function isSmall(code) {
    const { box } = land.get(code);
    return Math.max(box[2] - box[0], box[3] - box[1]) < SMALL;
  }

  // --- an answer ---------------------------------------------------------------------------------

  // The towns of a stream in the country that was asked: [[name, [longitude, latitude]], ...]
  function townsOf({ id, code }) {
    return (known?.towns || []).filter((t) => t[0] === code && t[4].includes(Number(id))).map((t) => [t[1], [t[3], t[2]]]);
  }

  function answer(point) {
    const question = ten[at()], { id, code, place } = question, gap = exact ? { km: hav(point, place), at: place } : landGap(point, land.get(code).rings);
    if (!exact && isSmall(code) && gap.km <= FINGER) gap.km = 0;
    answers[id] = [Number(point[0].toFixed(3)), Number(point[1].toFixed(3)), exact ? Math.round(gap.km) : Math.ceil(gap.km), exact ? placePoints(gap.km) : guessPoints(gap.km)];
    keep(KEPT, { d: day, a: answers });
    open = false;
    body.add("small-pictures");
    if (exact) {
      tell(question, null);
      map.tell(code, gap, place);
      return;
    }
    const mine = gap.km ? [...land].find(([c, { rings }]) => c && c !== code && landGap(point, rings).km === 0)?.[0] : null;
    tell(question, mine);
    // a country that is a dot on the globe is shown by one where no town is known
    map.tell(code, gap, townsOf(question)[0]?.[1] || (isSmall(code) ? land.get(code).middle : null));
  }

  // "12 October 2025 - Lisbon - Coast ride", the trip as a link.
  function whenWhere(question) {
    const v = videos[question.id], line = elem("span", "quiet"), towns = exact ? [] : townsOf(question).map(([town]) => town);      // it was said above
    const trip = (v.cols || []).map((cid) => collections[cid]).filter((c) => c?.kind === "trip").sort((a, b) => (a.found || 0) - (b.found || 0))[0];
    line.append([v.date ? longDay(v.date) : "", towns.slice(0, TOWNS).join(", ") + (towns.length > TOWNS ? "\u2026" : "")].filter(Boolean).join(" - "));
    if (trip) {
      const link = meta.recap ? pageLink(`trip.html?${new URLSearchParams({ c: trip.slug, ...(v.date && { d: v.date }) })}`, trip.title) : elem("span", "", trip.title);
      link.className = "of-trip";
      line.append(line.textContent ? " - " : "", link);
    }
    return line;
  }

  function howFar(question, mine) {
    if (exact) return say("It was {place} in {country}.", { place: question.name, country: name(question.code) });
    const [lon, lat, km] = answers[question.id], town = townsOf(question)[0];
    if (km) return mine ? say("Your pin is in {country}, {n} km from the border.", { country: name(mine), n: km }) : say("Your pin is in the sea, {n} km from the country.", { n: km });
    return town ? say("Your pin is in the right country, {n} km from {town}.", { n: Math.round(hav([lon, lat], town[1])), town: town[0] }) : say("Your pin is in the right country.");
  }

  function tell(question, mine) {
    const { id, code, at: seconds } = question, v = videos[id], told = byId("guess-told"), [, , km, got] = answers[id], title = streamName(v).name, t = seconds[0] || 0;
    const head = !exact ? say(km ? "It is {country}" : "Right, {country}", { country: name(code) }) : got === 100 ? say("Right there") : say("{n} km away", { n: fmtN(km) }), how = howFar(question, mine);
    const line = elem("div", "guess-answer"), gave = elem("span", `got quiet ${level(answers[id])}`), stream = elem("div", "guess-stream"), foot = elem("div", "guess-foot"), go = elem("button", "do-it", say(at() === ten.length ? "The result" : "Next"));
    gave.append(elem("b", "", fmtN(got)), " ", say(got === 1 ? "point" : "points"));
    line.append(elem("h3", "", head), gave);
    stream.append(aside(videoLink(v, t, "guess-title", title)), whenWhere(question));
    go.type = "button";
    go.addEventListener("click", () => {
      draw();
      (byId("guess-end").hidden ? host : byId("guess-copy")).focus({ preventScroll: true });
    });
    foot.append(playButton(v, t, title, true), go);
    byId("guess-said").textContent = `${head}. ${plural(got, "point")}. ${how}`;
    told.replaceChildren(line, elem("p", "quiet", how), stream, foot);
    told.hidden = false;
    byId("guess-ask").hidden = true;
    marks();
    body.add("told");
    go.focus({ preventScroll: true });
  }

  // --- the result --------------------------------------------------------------------------------

  function end() {
    const site = meta.site.title || say("Archive"), most = ten.length * 100;
    byId("guess-day").textContent = say(exact ? "Where exactly was this? {day}, the same ten for everybody" : "Which country is this? {day}, the same ten for everybody", { day: dayName });
    otherGame();
    byId("guess-score").textContent = fmtN(points());
    byId("guess-of").textContent = say("of {all} points", { all: most });
    // Each number with its sign, and no word says which country it was.
    const line = [say(exact ? "{site}, where exactly was this? {day}" : "{site}, which country is this? {day}", { site, day: dayName }), ...guessLines(ten.map(({ id }) => answers[id][3])), say("{n} of {all} points", { n: points(), all: most }), location.origin + location.pathname + (exact ? "?exact" : "")].join("\n");
    byId("guess-line").textContent = line;
    byId("guess-copy").onclick = () => copyLine(byId("guess-copy"), line, say("Copied"), say("copy this line"));
    if (map?.gone) map.gone();
    map = null;
    const world = byId("guess-world"), box = elem("div");
    let result = null;
    if (library) {
      world.hidden = false;
      world.prepend(box);
      result = resultMap(box, meta, land, ten.map((q) => ({ pin: answers[q.id].slice(0, 2), place: q.place || townsOf(q)[0]?.[1] || land.get(q.code).middle, title: whatPlace(q) })),
        (n) => [...byId("guess-ten").children].forEach((li, i) => li.classList.toggle("on", i === n)));
      world.hidden = !result;
    }
    byId("guess-ten").replaceChildren(...ten.map((q, i) => card(q, i, result && ((n) => { result.show(n); world.scrollIntoView({ block: "nearest" }); }))));
    byId("guess-more").onclick = () => byId("guess-ten").classList.remove("few");
    wait(result ? say("Press a number to see where it was.") : "");
  }

  function whatPlace(q) {
    return exact ? `${q.name}, ${name(q.code)}` : name(q.code);
  }

  // The way to the other game of the day, or its points where it is played.
  function otherGame() {
    const box = byId("guess-second"), other = games[OTHER];
    box.hidden = !other;
    if (!other) return;
    const had = savedAnswers(OTHER), left = toGo(OTHER), sum = other.ten.reduce((n, { id }) => n + (had[id]?.[3] || 0), 0);
    const go = pageLink(exact ? "guess.html" : "guess.html?exact", say(exact ? "Which country is this?" : "Now the exact place"));
    if (left) go.className = "do-it";
    box.replaceChildren(go, elem("span", "side-meta", left ? say("Ten other pictures, and the kilometres to the place count.") : say("{n} of {all} points", { n: sum, all: other.ten.length * 100 })));
  }

  // The stream opens in a tab of its own: whoever looks at it is in the middle of a game.
  function aside(a) {
    a.target = "_blank";
    return a;
  }

  // One of the ten in the result: what stream it was, when, in which town and on which trip. Its number shows it on the map.
  function card(question, i, onMap) {
    const { id, code, at: seconds } = question, li = elem("li"), v = videos[id], [, , km, got] = answers[id], title = streamName(v).name, t = seconds[0] || 0;
    const shot = elem("div", "guess-shot"), what = elem("div", "guess-what"), number = elem(onMap ? "button" : "b", "", String(i + 1)), stream = aside(videoLink(v, t, "guess-title", title));
    if (onMap) {
      number.type = "button";
      number.title = say("where it was");
      number.setAttribute("aria-label", say("number {n}: {title}", { n: i + 1, title: say("where it was") }));
      number.addEventListener("click", () => onMap(i));
    }
    shot.append(seconds.length ? pictureAt(id, t) : sizedPicture(id, v, "(max-width: 720px) 92px, 280px"), number);
    stream.title = title;                                // a long one is cut
    what.append(elem("strong", "", whatPlace(question)), elem("span", "got", `${got} ${guessSign(got)}`), stream, whenWhere(question));
    if (km && got < 100) what.append(elem("span", "side-meta", say("{n} km away", { n: km })));
    li.append(shot, what);
    return li;
  }

  // When the next ten come: midnight of UTC, so for everybody at once. Said in the visitor's own time, too (D-239).
  function wait(more) {
    const box = byId("guess-next"), left = elem("strong"), utc = !new Date(next).getTimezoneOffset();
    const hour = new Date(next).toLocaleTimeString(LANGUAGES[language].locale, { hour: "numeric", minute: "2-digit" });
    const when = utc ? say("It comes at 00:00 UTC, for everybody at the same moment.") : say("It comes at {hour} your time, 00:00 UTC, for everybody at the same moment.", { hour });
    box.replaceChildren(left, elem("span", "side-meta", [when, more].filter(Boolean).join(" ")));
    stop();
    stop = countDown(next, (time) => { left.textContent = say("The next game in {time}", { time }); }, () => box.replaceChildren(pageLink("guess.html", say("The next ten are here."))));
  }
})();
