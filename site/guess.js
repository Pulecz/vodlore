// "Which country is this?" (D-155, D-197): ten pictures a day, the same for everybody, so people can
// compare. One taps on the map where each was; the nearer, the more points. The title comes after the
// answer, because many titles carry the flag. guess.json knows no more than the map does: a stream whose
// place still waits is in none of its days.
"use strict";

(async function () {
  const [meta, videos, collections] = await Promise.all(["meta", "videos", "collections"].map((n) => loadData(`${n}.json`)));
  mountPage(meta, "Which country is this?", collections);
  const byId = (id) => document.getElementById(id);
  const drawn = meta.guess && features.guess !== false ? await loadData("guess.json", null) : null;
  if (!drawn) {
    byId("guess-note").textContent = say("There is no game here: it needs ten streams with a picture in four countries.");
    byId("guess-note").hidden = false;
    return;
  }
  const { day, next, ten: all } = guessToday(drawn, Date.now()), ten = all.filter(({ id }) => videos[id]);
  const dayName = dayWords(day, { day: "numeric", month: "long" }), longDay = (d) => dayWords(d, { day: "numeric", month: "long", year: "numeric" });
  const NEAR = 60, SMALL = 3, FINGER = 30;               // points of a yellow square; units and km of a country that a finger covers
  const answers = savedAnswers();                        // {video id: [longitude, latitude, km, points]}
  let ahead = null;                                      // the picture of the next question, on its way already
  byId("guess-when").textContent = say("{day}, the same ten for everybody", { day: dayName });
  let map = null, waiting = 0;
  if (at() < ten.length) draw();                         // the outlines are 1.5 MB: the picture does not wait for them
  const land = await landShapes(), naming = countryNamer(), name = (code) => naming(code, land.get(code)?.name || code);
  map = theMap();
  draw();

  function savedAnswers() {
    const saved = kept("guess", null), good = (a) => Array.isArray(a) && a.length === 4 && a.every(Number.isFinite);
    return saved && saved.d === day && saved.a && !Array.isArray(saved.a) ? Object.fromEntries(Object.entries(saved.a).filter(([, a]) => good(a))) : {};
  }

  // The first one without an answer. A stream that left the site gave its place to another one, and only that one is asked.
  function at() {
    const n = ten.findIndex(({ id }) => !answers[id]);
    return n < 0 ? ten.length : n;
  }

  function draw() {
    const n = at(), over = n === ten.length;
    marks(byId("guess-marks"), n);
    byId("guess-box").hidden = byId("guess-head").hidden = over;
    byId("guess-end").hidden = !over;
    if (over) end();
    else ask(ten[n], n);
  }

  function points() {
    return ten.reduce((sum, { id }) => sum + (answers[id]?.[3] || 0), 0);
  }

  function level([, , km, got]) {
    return !km ? "good" : got >= NEAR ? "near" : "bad";
  }

  function marks(box, here = -1) {
    const n = (what) => ten.filter(({ id }) => answers[id] && level(answers[id]) === what).length;
    box.setAttribute("aria-label", say("{right} in the right country, {near} near it, {far} far away, {left} to go", { right: n("good"), near: n("near"), far: n("bad"), left: ten.filter(({ id }) => !answers[id]).length }));
    box.replaceChildren(...ten.map(({ id }, i) => elem("i", answers[id] ? level(answers[id]) : i === here ? "here" : "")));
    byId("guess-sum").textContent = plural(points(), "point");
  }

  function picture(id) {
    const img = sizedPicture(id, videos[id], "(max-width: 900px) 100vw, 760px");
    img.dataset.v = id;
    img.loading = "eager";                              // a lazy one that is not in the page never comes
    return img;
  }

  function ask({ id }, n) {
    const shown = byId("guess-picture").firstElementChild, img = shown?.dataset.v === id ? shown : ahead?.dataset.v === id ? ahead : picture(id);
    img.alt = say("picture {n} of {all}", { n: n + 1, all: ten.length });
    if (img !== shown) byId("guess-picture").replaceChildren(img);
    byId("guess-told").hidden = true;
    byId("guess-told").replaceChildren();
    byId("guess-ask").hidden = false;
    byId("guess-said").textContent = "";
    if (map) map.fresh();
    const after = ten.slice(n + 1).find((q) => !answers[q.id]);
    ahead = after ? picture(after.id) : null;
  }

  // --- the map ---------------------------------------------------------------------------------

  // The world without names. {fresh(): nothing on it, tell(code, gap): the country and the way to it}
  function theMap() {
    const host = byId("guess-map"), sure = byId("guess-sure"), svg = svgElem("svg", { class: "world", viewBox: `0 0 ${WORLD.w} ${WORLD.h}`, "aria-hidden": "true" });
    const paths = new Map([...land].map(([code, { d }]) => [code, svgElem("path", { d })])), ring = svgElem("circle", { class: "there" }), way = svgElem("path", { class: "way" });
    const pin = svgElem("path", { class: "pin", d: "M0 0C-3-6-9-10-9-17A9 9 0 1 1 9-17C9-10 3-6 0 0Z" });
    let spot = null, open = true;
    svg.append(...paths.values(), ring, way, pin);
    host.replaceChildren(svg);
    const view = zoomable(svg, host, null, () => spot);
    const put = (p) => {
      if (!open || !offFlat(p)) return;                 // beside the globe
      spot = p;
      pin.style.transform = `translate(${p[0].toFixed(2)}px, ${p[1].toFixed(2)}px) scale(var(--px))`;
      pin.style.display = "";
      sure.disabled = false;
    };
    svg.addEventListener("click", (e) => {
      const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse());
      put([p.x, p.y]);
    });
    host.addEventListener("keydown", (e) => {
      const to = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      if (e.target !== host || e.ctrlKey || e.metaKey || e.altKey || !open) return;
      if (e.key === "Enter" && spot) { e.preventDefault(); sure.click(); }
      if (!to) return;
      e.preventDefault();
      const step = Number(svg.style.getPropertyValue("--px") || 1) * (e.shiftKey ? 3 : 14), from = spot || [WORLD.w / 2, WORLD.h / 2];
      put(spot ? [from[0] + to[0] * step, from[1] + to[1] * step] : from);
      view.hold(spot);
    });
    sure.addEventListener("click", () => {
      if (spot && open) answer(offFlat(spot));
    });
    return {
      fresh() {
        [spot, open] = [null, true];
        for (const p of paths.values()) p.removeAttribute("class");
        for (const x of [pin, ring, way]) x.style.display = "none";
        sure.disabled = true;
        view.reset();
      },
      tell(code, gap) {
        const { box } = land.get(code), [x, y] = onFlat(gap.at), [cx, cy] = [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2];
        open = false;
        paths.get(code).setAttribute("class", "there");
        svg.insertBefore(paths.get(code), ring);         // its border lies over those of its neighbours
        if (isSmall(code)) {
          for (const [k, v] of Object.entries({ cx, cy, r: 5 })) ring.setAttribute(k, v);
          ring.style.display = "";
        }
        if (gap.km && Math.abs(x - spot[0]) < WORLD.w / 2) {          // else the way goes over the edge of the map
          way.setAttribute("d", `M${spot.map((n) => n.toFixed(2)).join(" ")}L${x.toFixed(2)} ${y.toFixed(2)}`);
          way.style.display = "";
        }
        const all = [Math.min(box[0], spot[0]), Math.min(box[1], spot[1]), Math.max(box[2], spot[0]), Math.max(box[3], spot[1])], room = Math.max(0, 40 - (all[2] - all[0])) / 2;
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

  function answer(point) {
    const n = at(), { id, code } = ten[n], gap = landGap(point, land.get(code).rings);
    if (isSmall(code) && gap.km <= FINGER) gap.km = 0;
    answers[id] = [Number(point[0].toFixed(3)), Number(point[1].toFixed(3)), Math.ceil(gap.km), guessPoints(gap.km)];
    keep("guess", { d: day, a: answers });
    map.tell(code, gap);
    const mine = gap.km ? [...land].find(([c, { rings }]) => c && c !== code && landGap(point, rings).km === 0)?.[0] : null;
    tell(id, code, mine);
  }

  function tell(id, code, mine) {
    const v = videos[id], told = byId("guess-told"), [, , km, got] = answers[id], title = streamName(v).name;
    const foot = elem("div", "guess-foot"), go = elem("button", "do-it", say(at() === ten.length ? "The result" : "Next"));
    const head = km ? say("It is {country}.", { country: name(code) }) : say("Right, {country}.", { country: name(code) });
    const how = [plural(got, "point"), km ? say("{n} km away", { n: km }) : "", mine ? say("your pin is in {country}", { country: name(mine) }) : ""].filter(Boolean).join(", ");
    marks(byId("guess-marks"));
    byId("guess-said").textContent = `${head} ${how}`;
    go.type = "button";
    go.addEventListener("click", () => {
      draw();
      byId(byId("guess-end").hidden ? "guess-map" : "guess-copy").focus({ preventScroll: true });
    });
    foot.append(playButton(v, 0, title, true), go);
    const line = elem("p", "guess-line"), sign = elem("i", level(answers[id]));
    line.append(sign, elem("b", "", head), " ", elem("span", "", how));
    told.replaceChildren(line, videoLink(v, 0, "guess-title", title), elem("span", "side-meta", v.date ? longDay(v.date) : ""), foot);
    told.hidden = false;
    byId("guess-ask").hidden = true;
    go.focus({ preventScroll: true });
  }

  // --- the result --------------------------------------------------------------------------------

  function end() {
    const site = meta.site.title || say("Archive"), most = ten.length * 100;
    byId("guess-day").textContent = say("Which country is this? {day}", { day: dayName });
    byId("guess-score").textContent = fmtN(points());
    byId("guess-of").textContent = say("of {all} points", { all: most });
    marks(byId("guess-all"));
    // The squares say how good an answer was, and no word says which country it was.
    const squares = ten.map(({ id }) => ({ good: "\u{1F7E9}", near: "\u{1F7E8}", bad: "\u{2B1B}" })[level(answers[id])]).join("");
    const line = [say("{site}, which country is this? {day}", { site, day: dayName }), squares, say("{n} of {all} points", { n: points(), all: most }), location.origin + location.pathname].join("\n");
    byId("guess-line").textContent = line;
    byId("guess-copy").onclick = () => copyLine(byId("guess-copy"), line, say("Copied"), say("copy this line"));
    if (map) byId("guess-ten").replaceChildren(...ten.map(({ id, code }, i) => {
      const li = elem("li"), v = videos[id], a = videoLink(v, 0, "", ""), [, , km, got] = answers[id];
      const img = sizedPicture(id, v, "(max-width: 640px) 45vw, 240px");
      a.append(img, elem("b", "", String(i + 1)));
      a.setAttribute("aria-label", say("number {n}: {title}", { n: i + 1, title: streamName(v).name }));
      li.append(a, elem("strong", "", name(code)), elem("span", "side-meta", km ? say("{km} km away, {points}", { km, points: plural(got, "point") }) : plural(got, "point")));
      return li;
    }));
    wait();
  }

  function wait() {
    clearTimeout(waiting);
    const left = Math.ceil((next - Date.now()) / 60000), box = byId("guess-next");
    if (left > 0) {
      box.textContent = say("The next ten come in {time}, for everybody at the same moment.", { time: spanText(left * 60) });
      waiting = setTimeout(wait, 20000);
    } else {
      box.replaceChildren(pageLink("guess.html", say("The next ten are here.")));
    }
  }
})();
