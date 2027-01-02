// "About TOWN" and "About COUNTRY" (D-259): what is in the fold that common.js puts on the page of a stream and of a
// country. Loaded with the first one that opens. First what no guide has: the streams there. Then the sights of the
// free travel guide, those somebody stood at with the moment, and its photo and a few sentences, with their credit.
"use strict";

const OF_STREAMS = 6;             // pictures of what happened there
const NEAR_BY = 4, NEAR_KM = 150; // other towns with a stream

// `it`: {videos, code, name, town: its name or "", at, stream: the page's own stream or "", places: false where the
// page shows them already}.
async function drawAbout(box, it) {
  const { videos } = it, [land, told] = await Promise.all([loadData(`country/${it.code}.json`), loadData(`guide/${it.code}.json`, {})]);
  const towns = land.towns || [], n = it.town ? towns.findIndex((t) => t.name === it.town && (!it.at || t.at[0] === it.at[0])) : -1;
  const guide = it.town ? (told.towns || []).find((t) => t.name === it.town && (n < 0 || t.at[0] === towns[n].at[0])) || {} : told.land || {};
  const parts = [it.places !== false && seen(), sights(), article(), goOn()].filter(Boolean);
  box.append(...(parts.length ? parts : [elem("p", "side-meta", say("Nothing more is known about it."))]));

  // What happened there on other days: this day's own chapters stand on the page already.
  function seen() {
    const here = (land.places || []).filter((p) => (n < 0 ? !it.town : p.town === n)).map((p) => ({ p, v: p.v.find(([id]) => videos[id] && String(id) !== String(it.stream)) })).filter((x) => x.v);
    if (!here.length) return null;
    const part = group(say(it.stream ? "On other days there" : "On the streams")), tiles = elem("div", "about-tiles");
    here.sort((a, b) => (b.v[2] || 0) - (a.v[2] || 0));
    for (const { p, v: [id, t, own] } of here.slice(0, OF_STREAMS)) {
      tiles.append(momentTile({ v: id, t, title: p.name }, videos[id], "(max-width: 640px) 50vw, 200px", videos[id].date ? longDay(videos[id].date) : "", Boolean(own)));
    }
    part.append(tiles);
    return part;
  }

  function sights() {
    if (!(guide.sights || []).length) return null;
    const part = group(say("Sights")), all = elem("ul", "about-sights");
    for (const [name, what, article, visit] of guide.sights) {
      const li = elem("li"), text = elem("span"), v = visit && videos[visit[0]];
      text.append(elem("b", "", name), " ", english(elem("span", "", what)));
      li.append(text);
      if (v) li.append(playButton(v, visit[1], name, true) || videoLink(v, visit[1], "", say("Open at {time}", { time: fmtTs(visit[1]) })));
      else if (features.send === true) li.append(suggestSight(name, article));
      li.classList.toggle("been", Boolean(v));
      if (v) text.append(" ", elem("span", "been-there", say("was there, {day}", { day: v.date ? longDay(v.date) : say("undated") })));
      all.append(li);
    }
    part.append(all);
    return part;
  }

  // It becomes an idea for the next time, on the page of the country, where everybody can press "I want to see this".
  function suggestSight(name, article) {
    if (!it.suggest) return Object.assign(iconed(pageLink(`country.html?${new URLSearchParams({ c: it.code, suggest: name, from: article })}#ideas`, say("Suggest this")), "plus"), { className: "button suggest-sight" });
    const b = iconed(elem("button", "suggest-this suggest-sight", say("Suggest this")), "plus");
    b.type = "button";
    b.hidden = !it.suggest();
    b.setAttribute("aria-label", `${say("Suggest this")}: ${name}`);
    b.addEventListener("click", () => it.suggest()({ name: name.slice(0, 80), links: [guideLink(article)] }));
    return b;
  }

  function article() {
    const shot = guide.photo, texts = [[ "", guide.what], [say("Eating there"), guide.eat], [say("Being polite"), guide.polite]].filter(([, text]) => text);
    const facts = [guide.hello && [say("Hello"), guide.hello], guide.thanks && [say("Thank you"), guide.thanks], guide.language && [say("Language"), guide.languages || guide.language],
      guide.capital && [say("Capital"), guide.capital], guide.money && [say("Money"), guide.money], guide.people && [say("People"), fmtN(guide.people)]].filter(Boolean);
    if (!texts.length && !shot && !facts.length) return null;
    const part = group(say("From the travel guide")), row = elem("div", "about-text"), words = elem("div");
    for (const [head, text] of texts) {
      const p = elem("p");
      if (head) p.append(elem("b", "", head), " ");
      p.append(english(elem("span", "", text)));
      words.append(p);
    }
    if (facts.length) {
      const list = elem("dl", "about-facts");
      for (const [name, value] of facts) list.append(elem("dt", "", name), elem("dd", "", value));
      words.append(list);
    }
    row.append(words);
    if (shot) {
      const fig = elem("figure"), img = Object.assign(elem("img"), { src: `data/guide/${shot.file}`, alt: say("A photo of {name}", { name: it.town || it.name }), loading: "lazy", width: shot.w, height: shot.h });
      const by = elem("figcaption", "side-meta", `${say("Photo")}: `);
      by.append(outside(shot.page, shot.by || "Wikimedia Commons"), ", ", shot.url ? outside(shot.url, shot.licence) : shot.licence);
      fig.append(img, by);
      row.append(fig);
    }
    part.append(row);
    if (guide.article) {
      const credit = elem("p", "side-meta credit", `${say("Out of the free travel guide, not from the streams")}: `);
      credit.append(outside(guideLink(guide.article), `Wikivoyage, ${guide.article}`), ", ", outside("https://creativecommons.org/licenses/by-sa/4.0/", "CC BY-SA 4.0"));
      part.append(credit);
    }
    return part;
  }

  // The way on inside the archive.
  function goOn() {
    const part = group(say("Go on from here")), all = elem("div", "pills"), page = `country.html?c=${encodeURIComponent(it.code)}`;
    const add = (href, text) => all.append(Object.assign(pageLink(href, text), { className: "pill" }));
    if (it.stream) add(n >= 0 ? `${page}#town-${n}` : page, it.town ? say("{streams} in {name}", { streams: plural(towns[n] ? towns[n].v.length : 1, "stream"), name: it.town }) : say("All about {name}", { name: it.name }));
    if (n >= 0) {
      const [lat, lon] = towns[n].at, far = (t) => Math.hypot(t.at[0] - lat, (t.at[1] - lon) * Math.cos((lat * Math.PI) / 180)) * 111.2;
      const near = towns.map((t, i) => [far(t), t, i]).filter(([km, , i]) => i !== n && km > 0 && km < NEAR_KM).sort((a, b) => a[0] - b[0]);
      for (const [km, t, i] of near.slice(0, NEAR_BY)) add(`${page}#town-${i}`, `${t.name}, ${fmtN(Math.max(1, Math.round(km)))} km`);
      add(`words.html?${new URLSearchParams({ q: it.town.toLowerCase() })}`, say("where \u201c{name}\u201d is said", { name: it.town }));
    }
    part.append(all);
    return all.childElementCount ? part : null;
  }

  function group(title) {
    const part = elem("section");
    part.append(elem("h4", "", title));
    return part;
  }

  function english(e) {
    e.lang = "en";
    return e;
  }

  function outside(href, text) { return Object.assign(elem("a", "", text), { href, target: "_blank", rel: "noopener noreferrer" }); }
}
