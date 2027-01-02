// The page of one country (T-125): its map, its towns and places with a picture of the moment, trips,
// challenges and wishes. ?c=XX is the permalink, &k= the kind of places; without a country the page is
// the list of all. A country nobody was in has a page, too.
"use strict";

const BEST_HERE = 6, PLACES_HERE = 12, OF_A_TOWN = 4, TOWNS_HERE = 6, STREAMS_HERE = 8, MAP_W = 780, MAP_H = 520, SAID_HERE = 3;
const PLACE_KINDS = [["nature", word("Nature")], ["sights", word("Sights")], ["food", word("Markets and food")], ["fun", word("Fun")]];

(async function () {
  const json = (n) => loadData(`${n}.json`);
  const [meta, videos, collections] = await Promise.all(["meta", "videos", "collections"].map(json));
  mountPage(meta, "Countries", collections);
  const page = document.getElementById("country-page"), site = meta.site.title || say("Archive");
  if (!meta.countries) {
    page.append(elem("p", "panel", say("No country is noted in this archive yet.")));
    return;
  }
  const places = await json("places"), nameOf = countryNamer();
  const rows = countryRows(places.countries, videos).map((r) => ({ ...r, name: nameOf(r.code, r.name) }));
  const asked = new URLSearchParams(location.search), me = rows.find((r) => r.code === (asked.get("c") || "").toUpperCase());
  const hrefOf = (code) => `country.html?c=${encodeURIComponent(code)}`;
  const { trips } = await loadTrips(collections, videos);
  if (me) await one(); else list();

  // --- all countries ---------------------------------------------------------------------------

  // `?idea` asks for which country an idea is, and each of them leads to its form (D-222).
  function list() {
    const idea = asked.has("idea") && features.send === true, field = elem("input"), told = elem("p", "side-meta"), boxes = [];
    field.type = "search";
    field.placeholder = say("the name of a country");
    field.setAttribute("aria-label", say("the name of a country"));
    told.setAttribute("role", "status");
    const head = elem("div", "side-head");
    head.append(elem("h2", "", say(idea ? "An idea for which country?" : "Countries")), field);
    page.append(head, ...(idea ? [elem("p", "hint", say("Its page opens with a form. You log in with Discord, and the team reads what you send before anybody else does."))] : []), told);
    const wanted = idea ? (places.next || []).map((w) => ({ ...rows.find((r) => r.code === w.c), wanted: wantedWords(w) })).filter((r) => r.code) : [];
    const seen = rows.filter((r) => r.is === "visited").sort((a, b) => b.n - a.n), left = rows.filter((r) => r.is !== "visited").sort((a, b) => a.name.localeCompare(b.name));
    for (const [title, some] of [...(wanted.length ? [[say("Where next?"), wanted]] : []), [say("Visited"), seen], [say("Still to go"), left]]) {
      const box = elem("section", "panel"), all = elem("ul", "country-list");
      for (const r of some) {
        const li = elem("li"), a = pageLink(`${hrefOf(r.code)}${idea ? "#have-idea" : ""}`, r.name);
        li.append(a, elem("span", "side-meta", r.wanted ? r.wanted : r.n ? plural(r.n, "stream") : r.is === "passed" ? say("only passed through") : ""));
        li.dataset.name = fold(`${r.name} ${places.countries.find((c) => c[0] === r.code)[1]}`);
        all.append(li);
      }
      box.append(elem("h2", "", title), all);
      boxes.push(box);
      page.append(box);
    }
    const filter = () => {
      const pat = fold(field.value.trim());
      let n = 0;
      for (const box of boxes) {
        let some = 0;
        for (const li of box.querySelectorAll("li")) if (!(li.hidden = !li.dataset.name.includes(pat))) some++;
        box.hidden = !some;
        n += some;
      }
      told.textContent = pat ? plural(n, "country", "countries") : "";
    };
    field.addEventListener("input", filter);
    if (idea) field.focus();
    field.addEventListener("keydown", (e) => {              // Enter opens the first that is left
      const first = [...page.querySelectorAll("li:not([hidden]) a")].find((a) => a.checkVisibility());
      if (e.key === "Enter" && field.value.trim() && first) location.href = first.href;
    });
  }

  // --- one country -------------------------------------------------------------------------------

  async function one() {
    const own = places.countries.find((c) => c[0] === me.code), ids = [...(own[4].length ? own[4] : own[5])].filter((id) => videos[id]);
    const here = new Set(ids), [data, moments, recap] = await Promise.all([json(`country/${me.code}`), meta.moments ? json("moments") : [], meta.recap ? json("recap") : {}]);
    const towns = data.towns || [], spots = data.places || [];
    const newest = [...ids].sort((a, b) => (videos[b].date || "").localeCompare(videos[a].date || "") || b - a);
    let reveal = () => {};                   // a card or a town that stands behind "Show more"
    const went = [...trips.filter((t) => ids.some((id) => t.videos[id])), ...foundWith(collections, videos, ids)].sort((a, b) => b.facts.last.localeCompare(a.facts.last));
    document.title = `${me.name} \u2014 ${site}`;
    const way = elem("nav", "way-here");
    way.setAttribute("aria-label", say("you are here"));
    way.append(pageLink("country.html", say("Countries")), " / ", elem("span", "", me.name));
    const first = elem("div", me.is ? "country-first" : "country-first ahead");
    first.append(...(me.is ? [head()] : [notYet(), saidBox()]), mapBox());
    page.append(way, first);
    const chosen = moments.filter((m) => here.has(m.v)), used = new Set(chosen.map((m) => m.v));
    const best = [...chosen, ...(data.best || []).filter((m) => videos[m.v] && !used.has(m.v))].slice(0, BEST_HERE);
    const cols = elem("div", "country-cols"), main = elem("div"), side = elem("aside");
    let suggest = null;                      // of send.js, once the program for ideas answers
    const thought = data.ideas || [], also = me.is === "visited", ideas = thought.length || features.send === true;      // where nobody was yet, the ideas are what the page is about
    main.append(...[!also && ideas && ideasBox(), best.length && bestBox(best), data.states && statesBox(), (spots.length || towns.length) && placesBox(), ids.length && streamsBox()].filter(Boolean));
    side.append(...[wishesBox(), also && ideas && ideasBox(), tripsBox()].filter(Boolean));
    cols.append(...[main, side].filter((b) => b.childElementCount));
    if (cols.childElementCount) page.append(cols);
    if (data.about && features.guide !== false) page.append(aboutFold({ videos, code: me.code, name: me.name, town: "", stream: "", places: false }));
    if (!me.is && (data.near || []).length) page.append(nearBox());
    const go = () => {
      reveal(location.hash);
      const there = /^#(town|place)-\d+$/.test(location.hash) && document.getElementById(location.hash.slice(1));
      if (there) there.scrollIntoView({ block: "center" });
    };
    addEventListener("hashchange", go);
    go();

    // Its picture and its numbers. "The 9th country" only where every stream before it was checked.
    function head() {
      const box = elem("section", "country-top panel"), text = elem("div"), numbers = elem("div", "country-sums");
      const face = newest.find((id) => videos[id].pic === 2) ?? newest.find((id) => videos[id].pic);
      if (face !== undefined) box.append(sizedPicture(face, videos[face], "(max-width: 640px) 100vw, 60vw"));
      box.classList.toggle("bare", face === undefined);
      const sure = places.sure === null || Boolean(places.sure && me.first && me.first < places.sure);
      const when = me.is === "passed" ? say("only passed through") : !me.first ? ""
        : me.first === me.last ? longDay(me.first) : say(sure ? "first on {first}, last on {last}" : "found so far: {first} to {last}", { first: longDay(me.first), last: longDay(me.last) });
      text.append(elem("h2", "", me.name), elem("p", "", when));
      const order = rows.filter((r) => r.is === "visited" && r.first).sort((a, b) => a.first.localeCompare(b.first) || a.code.localeCompare(b.code)).indexOf(me) + 1;
      const add = (n, what) => { const b = elem("div"); b.append(elem("strong", "", n), " ", elem("span", "", what)); numbers.append(b); return b; };
      if (me.n && data.seen) {
        const a = pageLink("map.html?v=countries&by=marker", say("really seen"));      // the generous share; what it means stands there
        a.title = say("{part} when only the town itself counts", { part: inPercent(data.seen[0]) });
        add(inPercent(data.seen[1]), "").lastChild.append(a);
      }
      if (me.n) {
        add(fmtN(me.n), say(me.n === 1 ? "stream" : "streams"));
        add(fmtN(Math.round(me.hours)), say(Math.round(me.hours) === 1 ? "hour" : "hours"));
        if (towns.length) add(fmtN(towns.length), say(towns.length === 1 ? "town" : "towns"));
        if (spots.length) add(fmtN(spots.length), say(spots.length === 1 ? "place" : "places"));
        if (sure && order) add(nth(order), say("country"));
      }
      text.append(numbers);
      box.append(text);
      return box;
    }

    // --- where nobody was yet (D-209) ------------------------------------------------------------

    function notYet() {
      const box = elem("section", "country-ahead"), own = ownCount(places.own), n = Math.max(rows.filter((r) => r.is === "visited").length, own ? own.n : 0), left = (places.goal || 0) - n;
      box.append(elem("p", "hint", left > 0 ? say("Not yet. {countries} to go until {goal}.", { countries: plural(left, "country", "countries"), goal: fmtN(places.goal) }) : say("still to go")), elem("h2", "", me.name), ...ownName());
      return box;
    }

    // Its names as somebody says them, for a search. The outlines shorten theirs ("Dem. Rep. Congo"), the browser
    // writes "Congo - Kinshasa" and "Myanmar (Burma)".
    function spoken() {
      const plain = (name) => tokenize(name.replace(/ [-\u2013] .*| ?\(.*/, "").replace(/&/g, "and").replace(/\bSt\. /, "Saint ")).join(" ");
      let other = "";
      try { other = new Intl.DisplayNames(["en"], { type: "region", fallback: "none" }).of(me.code); } catch (_) { /* an old browser */ }
      return [...new Set([own[1], other].filter((name) => name && !/\. /.test(name.replace(/^St\. /, ""))).map(plain))].filter(Boolean).join("|");
    }

    // How often its name was said, and the newest lines, each of another stream.
    function saidBox() {
      const box = elem("section", "panel country-said"), asks = spoken(), line = elem("div", "side-head"), all = elem("ol", "said-here"), index = mountSaid({ meta, videos });
      box.setAttribute("aria-label", say("How often it was said"));
      box.append(elem("p", "side-meta", say("searching\u2026")));
      find().then(([counts, some]) => {
        const times = counts.reduce((sum, [, n]) => sum + n, 0);
        if (!times) return box.replaceChildren(elem("p", "side-meta", say("Not said yet, as far as the captions know.")));
        line.append(elem("h2", "", say("Said {times}", { times: plural(times, "time") })), elem("span", "side-meta", say("in {videos}, and never there", { videos: plural(counts.length, "video") })));
        for (const r of some) {
          const v = videos[r.vid], li = elem("li");
          li.append(elem("span", "when", v.date || ""), videoLink(v, r.t, "at", fmtTs(r.t)), saidLine(r, asks), playButton(v, r.t, streamName(v).name));
          all.append(li);
        }
        const foot = elem("p", "side-meta");
        foot.append(pageLink(`words.html?${new URLSearchParams({ q: asks })}`, say("Read all {n}", { n: fmtN(times) })), elem("span", "", say("The word is counted, whatever it meant: this country, another place, a name.")));
        box.replaceChildren(line, all, foot);
        return null;
      }).catch((e) => box.replaceChildren(elem("p", "side-meta", say("search failed: {what}", { what: e.message }))));
      return box;

      async function find() {
        const alts = askedWords(asks), known = (vid) => Boolean(videos[vid]);
        const newestOf = (list) => {
          const seen = new Set();
          return list.sort((a, b) => (videos[b.vid].date || "").localeCompare(videos[a.vid].date || "") || b.vid - a.vid || a.t - b.t).filter((r) => !seen.has(r.vid) && seen.add(r.vid)).slice(0, SAID_HERE);
        };
        if (!alts.length) return [[], []];
        if (alts.length > 1 || alts[0].length > 1) {
          const found = await index.everyRow(asks, known) || [];
          return [index.perVideo(found), newestOf(found)];
        }
        const one = await index.wordOf(alts[0][0]);
        if (!one) return [[], []];
        const counts = one.counts.filter(([vid]) => known(vid)), years = [...new Set(counts.map(([vid]) => yearOf(videos[vid])))].sort().reverse(), some = [];
        for (const year of years) {                        // the newest first; of a common word a year is a file of its own
          some.push(...await one.rows(year, known));
          if (new Set(some.map((r) => r.vid)).size >= SAID_HERE) break;
        }
        return [counts, newestOf(some)];
      }
    }

    function nearBox() {
      const box = elem("section"), all = elem("ul", "country-near");
      for (const [code, km] of data.near) {
        const r = rows.find((x) => x.code === code), on = r && places.countries.find((c) => c[0] === code)[4].filter((id) => videos[id]);
        if (!on || !on.length) continue;
        const face = on.sort((a, b) => (videos[b].date || "").localeCompare(videos[a].date || "")).find((id) => videos[id].pic), li = elem("li", "panel"), text = elem("div");
        text.append(pageLink(hrefOf(code), r.name), elem("span", "side-meta", `${plural(r.n, "stream")}, ${km ? say("{km} km away", { km: fmtN(km) }) : say("next door")}`));
        if (face !== undefined) li.append(sizedPicture(face, videos[face], "96px"));
        li.append(text);
        all.append(li);
      }
      box.append(elem("h2", "", say("The nearest countries with a stream")), all);
      return box;
    }

    // --- the map ---------------------------------------------------------------------------------

    function mapBox() {
      const box = elem("section", "country-map panel"), plot = elem("div", "country-plot"), of = went.filter((t) => t.days && t.bbox);
      const { svg, project } = miniMap({ width: MAP_W, height: MAP_H, bbox: data.box, land: data.around, trips: of,
        label: say("a map of {name}", { name: me.name }) });
      const line = (rings) => rings.map((r) => `M${r.map((p) => project(p).map((n) => n.toFixed(1)).join(" ")).join("L")}Z`).join("");
      svg.querySelector(".land").after(svgElem("path", { d: line(data.shape), class: "here" }));
      plot.append(svg);
      const tip = mapTip(plot);
      const pin = (p, href, cls, sign, lines) => {
        const [x, y] = project([p[1], p[0]]), a = svgElem("a", { href, class: cls, "aria-label": lines.join(", "), transform: `translate(${x.toFixed(1)} ${y.toFixed(1)})` });
        const g = svgElem("g", { class: "same-size" });
        g.append(svgElem("circle", { r: sign ? 11 : 5 }));
        if (!sign) a.setAttribute("tabindex", "-1");
        if (sign) { const t = svgElem("text", { y: 4 }); t.textContent = sign; g.append(t); }
        a.append(g);
        svg.append(a);
        tip.on(a, lines, href, say("Show it below"));
        return g;
      };
      // The places are in the list below for the keyboard; there can be a hundred of them.
      for (const p of spots) if (p.at) pin(p.at, `#${idOf(p)}`, "spot", "", [p.name, say(PLACE_KINDS.find(([k]) => k === p.kind)[1])]);
      towns.forEach((t, n) => {
        const g = pin(t.at, `#town-${n}`, "town", String(n + 1), [t.name, plural(t.v.length, "stream"), hours(t.v), days(t.v)]);
        const name = svgElem("text", { y: 4, x: 16, class: "name" });
        name.textContent = t.name;
        g.append(name);
      });
      const names = [...svg.querySelectorAll(".name")], marks = [...svg.querySelectorAll(".town circle")];
      zoomable(svg, plot, () => sparse(names, marks));
      plot.addEventListener("click", (e) => {
        const a = e.target.closest("a[href^=\"#\"], a[*|href^=\"#\"]");
        if (a && !e.defaultPrevented) reveal(a.getAttribute("href"));
      });
      box.append(plot, ...((data.far || []).length ? [farBox()] : []));
      return box;
    }

    // Islands and lands over the sea stand beside the map, each in a size of its own: on it the rest would be tiny.
    function farBox() {
      const box = elem("div", "far-lands"), row = elem("div", "far-row");
      for (const { name, box: [w, s, e, n], shape } of data.far) {
        const k = Math.cos((s + n) * Math.PI / 360), size = Math.max((e - w) * k, n - s), fig = elem("figure");
        const svg = svgElem("svg", { viewBox: `0 0 ${Math.max(((e - w) * k) / size, 0.4) * 60 + 4} ${Math.max((n - s) / size, 0.4) * 60 + 4}`, "aria-hidden": "true" });
        svg.append(svgElem("path", { d: shape.map((r) => `M${r.map(([x, y]) => `${(2 + (x - w) * k * 60 / size).toFixed(1)} ${(2 + (n - y) * 60 / size).toFixed(1)}`).join("L")}Z`).join("") }));
        fig.append(svg, elem("figcaption", "", name));
        row.append(fig);
      }
      box.append(row, elem("p", "side-meta", say("Also {name}, and no stream from here yet.", { name: me.name })));
      return box;
    }

    // A name that would lie on another one or on another mark waits until somebody zooms in.
    function sparse(names, marks) {
      const taken = marks.map((m) => m.getBoundingClientRect()), hit = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
      const most = towns.map((t, n) => [t.v.length, n]).sort((a, b) => b[0] - a[0]);
      for (const [, n] of most) {
        const name = names[n], free = [16, -16].some((x) => {
          name.setAttribute("x", x);
          name.style.textAnchor = x < 0 ? "end" : "start";
          const r = name.getBoundingClientRect(), good = !taken.some((other, m) => m !== n && hit(r, other));
          if (good) taken.push(r);
          return good;
        });
        name.style.visibility = free ? "" : "hidden";
      }
    }

    function hours(of) {
      return plural(Math.round(of.reduce((sum, id) => sum + (videos[id]?.dur || 0), 0) / 3600), "hour");
    }

    function days(of) {
      const all = of.map((id) => videos[id]?.date).filter(Boolean).sort();
      return !all.length ? "" : all[0] === all.at(-1) ? longDay(all[0]) : `${longDay(all[0])} \u2013 ${longDay(all.at(-1))}`;
    }

    // --- its moments and places --------------------------------------------------------------------

    function bestBox(some) {
      const box = elem("section"), tiles = elem("div", "best best-3");
      tiles.append(...some.map((m) => momentTile(m, videos[m.v], "(max-width: 640px) 100vw, 33vw", videos[m.v].date ? longDay(videos[m.v].date) : "", Boolean(m.at))));
      box.append(elem("h2", "", say("The best of it")), tiles);
      return box;
    }

    function idOf(p) { return `place-${spots.indexOf(p)}`; }

    // Its places under the town they are in; a kind can be chosen. Without a town they are one list.
    function placesBox() {
      const box = elem("section"), line = elem("div", "side-head"), pills = elem("div", "pills"), lists = elem("div", "town-by-town"), further = elem("div"), shown = new Map();
      let most = TOWNS_HERE;
      const count = (kind) => spots.filter((p) => !kind || p.kind === kind).length;
      let kind = PLACE_KINDS.some(([k]) => k === asked.get("k")) && count(asked.get("k")) ? asked.get("k") : "";
      const pill = (k, text) => {
        const b = elem("button", "pill", `${text} ${fmtN(count(k))}`);
        b.type = "button";
        b.dataset.kind = k;
        b.addEventListener("click", () => {
          kind = kind === k ? "" : k;
          if (kind) asked.set("k", kind); else asked.delete("k");
          history.replaceState(null, "", `?${asked}`);
          draw();
        });
        pills.append(b);
      };
      if (spots.length) pill("", say("All"));
      for (const [k, text] of PLACE_KINDS) if (count(k)) pill(k, say(text));
      line.append(elem("h2", "", say(towns.length ? "Town by town" : "Places")), pills);
      box.append(line, lists, further);
      reveal = (hash) => {
        const p = spots.find((s) => `#${idOf(s)}` === hash), n = p ? p.town ?? -1 : towns.findIndex((t, i) => `#town-${i}` === hash);
        if (!p && n < 0) return;
        if (kind && (!p || p.kind !== kind)) kind = "";
        most = Math.max(most, n < 0 ? towns.length + 1 : n + 1);
        if (p) shown.set(n, Math.max(shown.get(n) || 0, in_(n).indexOf(p) + 1));
        draw();
      };
      draw();
      return box;

      function in_(n) { return spots.filter((p) => (p.town ?? -1) === n && (!kind || p.kind === kind)); }

      function draw() {
        for (const b of pills.children) b.setAttribute("aria-pressed", String(b.dataset.kind === kind));
        const groups = [...towns.map((t, n) => [t, n]), [null, -1]].map(([t, n]) => [t, n, in_(n)]).filter(([t, , some]) => some.length || t && !kind);
        lists.replaceChildren(...groups.slice(0, most).map(([t, n, some]) => group(t, n, some)));
        showMore(further, groups.length - most, TOWNS_HERE, () => { most += TOWNS_HERE; draw(); }, say("Show more towns"));
      }

      function group(t, n, some) {
        const part = elem("section", "town"), cards = elem("div", "place-cards"), more = elem("div");
        if (t) {
          const top = elem("div", "side-head"), first = t.t.find(([id]) => videos[id]);
          part.id = `town-${n}`;
          top.append(elem("span", "town-number", String(n + 1)), elem("h3", "", t.name), elem("span", "side-meta", days(t.v)));
          if (first) top.append(playButton(videos[first[0]], first[1], t.name, true) || videoLink(videos[first[0]], first[1], "", say("Open at {time}", { time: fmtTs(first[1]) })));
          part.append(top);
        } else if (towns.length) part.append(elem("h3", "", say("Elsewhere in {name}", { name: me.name })));
        const some_ = () => {
          const here = shown.get(n) || (towns.length ? OF_A_TOWN : PLACES_HERE);
          cards.replaceChildren(...some.slice(0, here).map(placeCard));
          showMore(more, some.length - here, PLACES_HERE, () => { shown.set(n, here + PLACES_HERE); some_(); });
        };
        some_();
        part.append(cards, more);
        if (t) part.append(streamsOf(t));
        if (t && t.about && !kind && features.guide !== false) part.append(aboutFold({ videos, code: me.code, name: me.name, town: t.name, at: t.at, stream: "", places: false, suggest: () => suggest }));
        return part;
      }
    }

    // The states of the US, from the towns that are known; the capital is none and is told apart.
    function statesBox() {
      const box = elem("section", "panel states"), line = elem("div", "side-head"), plot = elem("div", "country-plot"), all = elem("ul"), been = data.states.filter((s) => s[3].length);
      const count = been.filter((s) => s[2]).length, of = data.states.filter((s) => s[2]).length, capital = been.find((s) => !s[2]), left = data.states.filter((s) => s[2] && !s[3].length);
      const svg = svgElem("svg", { viewBox: "60 10 860 520", role: "img", "aria-label": say("{n} of {all} states", { n: count, all: of }) }), tip = mapTip(plot);
      for (const [code, name, , on, path] of data.states) {
        const p = svgElem("path", { d: path, class: on.length ? "been" : "", "data-state": code });
        svg.append(p);
        tip.on(p, [name, on.length ? plural(on.length, "stream") : say("still to go")]);
      }
      plot.append(svg);
      for (const [, name, , on] of been.sort((a, b) => b[3].length - a[3].length || a[1].localeCompare(b[1]))) {
        const li = elem("li"), known = on.filter((id) => videos[id]).sort((a, b) => (videos[a].date || "").localeCompare(videos[b].date || ""));
        li.append(known.length ? videoLink(videos[known[0]], 0, "", name) : name, " ", elem("span", "side-meta", plural(on.length, "stream")));
        all.append(li);
      }
      line.append(elem("h2", "", say("{n} of {all} states", { n: count, all: of })), elem("span", "side-meta", [capital && say("and {name}, which is no state", { name: capital[1] }), say("from the towns that are known")].filter(Boolean).join(", ")));
      const both = elem("div", "states-row");
      both.append(plot, all);
      box.append(line, both);
      if (left.length && left.length <= 12) box.append(elem("p", "side-meta", say("Still to go: {names}", { names: left.map((s) => s[1]).join(", ") })));
      return box;
    }

    function streamsOf(t) {
      const box = elem("details", "town-streams"), all = elem("ul");
      for (const [id, s] of t.v.map((v) => [v, (t.t.find(([x]) => x === v) || [v, 0])[1]])) {
        if (!videos[id]) continue;
        const li = elem("li");
        li.append(videoLink(videos[id], s, "", streamName(videos[id]).name), elem("span", "side-meta", videos[id].date ? longDay(videos[id].date) : ""));
        all.append(li);
      }
      box.append(elem("summary", "", plural(all.childElementCount, "stream")), all);
      return box;
    }

    // One place: its picture, and its other visits below. A press plays the moment here.
    function placeCard(p) {
      const visits = p.v.filter(([id]) => videos[id]), [id, t, own] = visits.find((v) => v[2]) || visits[0], card = elem("div", "place-card");
      card.id = idOf(p);
      card.dataset.kind = p.kind;
      const day = (v) => (videos[v].date ? longDay(videos[v].date) : streamName(videos[v]).name);
      card.append(momentTile({ v: id, t, title: p.name }, videos[id], "(max-width: 640px) 50vw, 20vw", day(id), Boolean(own)));
      const others = visits.filter((v) => v[0] !== id);
      if (others.length) {
        const fold_ = elem("details"), all = elem("ul");
        for (const [v, s] of others) {
          const li = elem("li");
          li.append(...[videoLink(videos[v], s, "", day(v)), playButton(videos[v], s, p.name)].filter(Boolean));
          all.append(li);
        }
        fold_.append(elem("summary", "", say(others.length === 1 ? "one more time" : "{n} more times", { n: fmtN(others.length) })), all);
        card.append(fold_);
      }
      return card;
    }

    // --- its streams, trips and wishes ------------------------------------------------------------

    function streamsBox() {
      const box = elem("section"), line = elem("div", "side-head"), all = elem("ul", "country-streams");
      line.append(elem("h2", "", say(me.is === "passed" ? "Streams on the way" : "Its streams")), pageLink(`index.html?p=${encodeURIComponent(me.code)}`, say("Show all {n}", { n: fmtN(ids.length) })));
      for (const id of newest.slice(0, STREAMS_HERE)) {
        const v = videos[id], li = elem("li"), text = elem("div");
        text.append(videoLink(v, 0, "", streamName(v).name), elem("span", "side-meta", v.date ? longDay(v.date) : ""));
        li.append(...[meta.pictures && streamPicture(id, v), text].filter(Boolean));
        all.append(li);
      }
      box.append(line, all);
      return box;
    }

    function wishesBox() {
      const some = (data.wishes || []).filter((w) => videos[w.v]);
      if (!some.length) return null;
      const box = elem("section", "panel"), all = elem("ul", "wishes");
      for (const w of some) {
        const li = elem("li"), v = videos[w.v];
        li.append(elem("q", "", w.what), elem("span", "side-meta", v.date ? say("said on {day}", { day: longDay(v.date) }) : ""),
          ...[playButton(v, w.t, w.what, true) || videoLink(v, w.t, "", say("Open at {time}", { time: fmtTs(w.t) }))]);
        all.append(li);
      }
      box.append(elem("h2", "", say(me.is === "visited" ? "Next time in {name}" : "One day in {name}", { name: me.name })), all);
      return box;
    }

    // The country in its own language, from the browser. It has no Georgian, Khmer and 39 others and
    // would answer in English, so it is asked which language it took.
    function ownName() {
      try {
        const lang = new Intl.Locale(`und-${me.code}`).maximize().language, names = new Intl.DisplayNames([lang], { type: "region" }), name = names.of(me.code);
        if (name === me.name || name === me.code || lang === "en" || new Intl.Locale(names.resolvedOptions().locale).language !== lang) return [];
        const p = elem("p", "own-name", name);
        p.lang = lang;
        return [p];
      } catch (_) { return []; }                          // an old browser
    }

    // What people propose: a name, a sentence, links. The team said yes to each (D-167).
    function ideasBox() {
      const box = elem("section", also ? "panel" : ""), line = elem("div", "side-head"), count = elem("span", "side-meta"), all = elem("ul", also ? "ideas" : "ideas idea-cards");
      box.id = "ideas";
      line.append(elem("h2", "", say(also ? "Ideas for the next time" : "What to do there")), count);
      box.append(line, all);
      const draw = (some, more = () => []) => {
        const open_ = some.filter((i) => !i.done).length;
        count.textContent = open_ ? plural(open_, "idea") : some.length ? say("all done") : "";
        all.hidden = !some.length;
        all.replaceChildren(...some.map((i) => ideaRow(i, more(i))));
      };
      draw(thought);
      if (features.send === true) loadLater("send.js").then(() => mountSending(box, me.code, thought, draw)).then((ready) => {
        suggest = ready;
        const sight = asked.get("suggest"), from = asked.get("from");
        if (sight && suggest) {                // pressed on the page of a stream; once, not after the login again
          history.replaceState(null, "", `country.html?c=${encodeURIComponent(me.code)}#ideas`);
          suggest({ name: sight.slice(0, 80), links: from ? [guideLink(from.slice(0, 120))] : [] });
        }
        for (const b of document.querySelectorAll(".suggest-this")) b.hidden = !suggest;
      });
      return box;
    }

    function ideaRow(i, more) {
      const li = elem("li", also ? "" : "panel"), top = elem("div", "idea-name"), foot = elem("div", "idea-foot"), v = i.done && videos[i.done[0]];
      top.append(elem("h3", "", i.name));
      if (i.local) {
        const show = elem("button", "", i.local);
        show.type = "button";
        show.title = say("Show the name large");
        show.setAttribute("aria-label", `${say("Show the name large")}: ${i.name}`);
        show.addEventListener("click", () => showLarge(i));
        top.append(show);
      }
      li.append(top);
      if (i.what) li.append(elem("p", "", i.what));
      if (i.links) {
        const links = elem("p", "idea-links");
        for (const href of i.links) {
          const of = siteOf(href);
          if (!of) continue;
          const a = elem("a", "", of);
          Object.assign(a, { href, target: "_blank", rel: "noopener noreferrer nofollow", title: href });
          links.append(a);
        }
        if (links.childElementCount) li.append(links);
      }
      if (v) {
        const s = elem("span", "idea-done");
        s.append(...[playButton(v, i.done[1], i.name, true)].filter(Boolean), videoLink(v, i.done[1], "", v.date ? say("Done: {day}", { day: longDay(v.date) }) : say("Done")));
        foot.append(s);
      }
      if (i.by) foot.append(elem("span", "side-meta", say("an idea of {name}", { name: i.by })));
      if (more.length) foot.append(...more);
      else if (i.want) foot.append(elem("span", "side-meta", plural(i.want, "person wants to see this", "people want to see this")));
      if (foot.childElementCount) li.append(foot);
      return li;
    }

    // "Wikipedia", "YouTube", "Google Maps" or the name of the host; "" for an address that this browser can not read.
    function siteOf(href) {
      let url;
      try { url = new URL(href); } catch (_) { return ""; }
      const host = url.hostname.replace(/^www\./, "");
      return /(^|\.)wikipedia\.org$/.test(host) ? "Wikipedia" : /(^|\.)(youtube\.com|youtu\.be)$/.test(host) ? "YouTube" : ["maps.app.goo.gl", "maps.google.com"].includes(host) || host === "google.com" && /^\/maps(\/|$)/.test(url.pathname) ? "Google Maps" : host;
    }

    // For a driver: nothing on the screen but the name, black on white in every theme.
    function showLarge(i) {
      const box = elem("dialog", "name-large"), close = elem("button", "", say("Close")), name = elem("p", "", i.local), rest = elem("div");
      close.type = "button";
      close.addEventListener("click", () => box.close());
      rest.append(elem("p", "", `${i.name}, ${me.name}`));
      box.setAttribute("aria-label", i.name);
      box.append(close, name, rest);
      box.addEventListener("close", () => box.remove());
      document.body.append(box);
      box.showModal();
    }

    function tripsBox() {
      const only = went.filter((t) => Object.keys(t.videos).every((id) => here.has(Number(id)))).map((t) => String(t.cid));
      const found = Object.entries(recap).flatMap(([cid, r]) => (r.challenges || []).filter((c) => (c.v ? here.has(c.v) : only.includes(cid))));
      if (!went.length && !found.length) return null;
      const box = elem("section", "panel"), all = elem("ul", "country-trips");
      for (const t of went) {
        const li = elem("li");
        li.append(pageLink(`trip.html?c=${encodeURIComponent(t.slug)}`, t.title), elem("span", "side-meta", t.facts.meta), ...(t.found === 1 ? [foundSign()] : []));
        all.append(li);
      }
      box.append(elem("h2", "", say(went.length && found.length ? "Trips and challenges" : found.length ? "Challenges" : "Trips")), all);
      if (!went.length) all.remove();
      if (found.length) {
        const list_ = elem("ol", "challenges");
        list_.append(...found.map((c) => challengeRow(c, videos[c.v], "")));
        box.append(list_);
      }
      return box;
    }
  }
})();

