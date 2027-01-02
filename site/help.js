// "How this site works" (D-212), the manual: a part for each kind of reader, the first one for viewers. Its texts and examples are
// those of features.js, so what this archive does not have is not explained, and no example leads to an empty page.
"use strict";

(async function () {
  const [meta, videos, collections] = await Promise.all(["meta", "videos", "collections"].map((n) => loadData(`${n}.json`)));
  mountPage(meta, "How this site works", collections);
  const a = await archiveFacts(meta, videos, collections), at = (id) => document.getElementById(id), rooms = [{ id: "viewers", name: word("For viewers") }, ...ROOMS.filter((r) => !r.on || r.on(a))];

  function partOf(f, id, level) {
    const box = elem("section", "panel manual-part"), steps = elem("ol"), list = elem("ul", "to-press"), examples = examplesOf(f, a), title = elem(level, "", say(f.name));
    box.id = id;
    box.classList.toggle("wide", f.wide === true);
    steps.append(...f.steps.map((s) => elem("li", "", say(s))));
    list.append(...examples);
    box.append(f.icon ? iconed(title, f.icon) : title, elem("p", "", say(f.what)), ...(f.steps.length > 1 ? [steps] : f.steps.map((s) => elem("p", "", say(s)))), ...(f.note ? [elem("p", "side-meta", say(f.note))] : []), ...(examples.length ? [list] : []));
    if (f.picture) {
      const img = elem("img"), whole = pageLink(f.picture[0], "");
      Object.assign(img, { src: f.picture[0], alt: say(f.picture[1]), loading: "lazy", width: 1200, height: 750 });
      whole.append(img);
      whole.title = say("Show it large");
      box.append(whole);
      box.classList.add("with-picture");
    }
    return box;
  }

  function viewers(host, contents) {
    for (const [group, title] of GROUPS) {
      const some = featuresOf(a, group).filter((f) => f.steps.length), links = elem("div");
      if (!some.length) continue;
      host.append(elem("h3", "manual-group", say(title)), ...some.map((f) => partOf(f, `how-${f.id}`, "h4")));       // the pages have styles for ids like "map"
      links.append(elem("b", "", say(title)), ...some.map((f) => pageLink(`#how-${f.id}`, say(f.name))));
      contents.append(links);
    }
  }

  function room(r, host, contents) {
    const links = elem("div"), some = r.parts.map((p, i) => [p, `${r.id}-${i + 1}`]).filter(([p]) => !p.on || p.on(a));        // a number stays when another part is left out
    host.append(elem("p", "manual-lead", say(r.what)), ...some.map(([p, id]) => partOf(p, id, "h3")));
    links.append(elem("b", "", say(r.name)), ...some.map(([p, id]) => pageLink(`#${id}`, say(p.name))));
    contents.append(links);
  }

  let shown = null;
  function show(id, to) {
    const r = rooms.find((x) => x.id === id) || rooms[0];
    if (r !== shown) draw(r);                  // drawing it again would take the focus from whoever goes through it by keyboard
    shown = r;
    const target = to && document.getElementById(to);
    if (target) target.scrollIntoView();
  }
  function draw(r) {
    const host = elem("div", "manual-parts"), contents = elem("nav", "manual-contents");
    contents.setAttribute("aria-label", say("Contents"));
    (r.parts ? room : (_, h, c) => viewers(h, c))(r, host, contents);
    at("manual").replaceChildren(contents, host);
    for (const b of at("readers").children) b.setAttribute("aria-pressed", String(b.dataset.to === r.id));
  }
  for (const r of rooms) {
    const b = elem("button", "pill", say(r.name));
    b.type = "button";
    b.dataset.to = r.id;
    b.addEventListener("click", () => { history.replaceState(null, "", `#${r.id}`); show(r.id); });
    at("readers").append(b);
  }
  const from = () => { const h = location.hash.slice(1), r = rooms.find((x) => h === x.id || h.startsWith(`${x.id}-`)); show(r ? r.id : "viewers", h); };
  window.addEventListener("hashchange", from);
  from();
})();
