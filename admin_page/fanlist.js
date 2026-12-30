// A map that a fan made (T-099), on the page "Map": paste its link, look at the pins and at the beds that were
// found, take it. Nothing is written before "Take it", and that has its Undo.
"use strict";

const SEEN_W = 340, SEEN_H = 260;

// `then(slug)` opens the trip that has the map now.
function fanBox(then) {
  const link = el("input", { type: "url", id: "fan-link", placeholder: "https://www.google.com/maps/d/viewer?mid=...", autocomplete: "off" }), found = el("div", { id: "fan-found" });
  const look = doing("Look at it", async () => { found.replaceChildren(); found.replaceChildren(...lookedAt(await ask("fan-look", { link: link.value }))); }, { id: "fan-look" });
  link.addEventListener("keydown", (e) => { if (e.key === "Enter") look.click(); });
  const box = el("details", { id: "fan" }, el("summary", {}, "A map that a fan made"),
    el("p", { className: "muted small" }, "A Google map whose pins have the link of a stream and a time. This program loads it once from Google; nothing is kept before you take it."),
    el("div", { className: "row end" }, field("Its link", link), look), found);
  return box;

  function lookedAt(m) {
    const title = el("input", { type: "text", id: "fan-title", value: m.trips.length ? "" : m.name, autocomplete: "off" }), where = el("select", { id: "fan-trip" });
    where.append(...m.trips.map((t) => el("option", { value: t.slug }, `${t.title} (${plural(t.streams, "stream")} of it)`)), el("option", { value: "" }, "a new trip"));
    const named = field("Name of the new trip", title), show = () => { named.hidden = Boolean(where.value); };
    where.addEventListener("change", show);
    show();
    const take = doing(m.again ? "Take the new version" : "Take it", async () => {
      const where_ = where.value, r = await ask("fan-take", { id: m.id, ...(where.value ? { trip: where.value } : { title: title.value }) });
      await then(r.slug);
      box.open = false;
      link.value = "";
      found.replaceChildren();
      tell(r.note || `The map is taken${r.left ? `; ${plural(r.left, "stream")} of it ${r.left === 1 ? "is" : "are"} not in this trip, so their pins stay off` : ""}. "Not a bed" and "Slept here" beside a place correct what was found.`, Boolean(r.note), where_ ? r.saved : async () => {      // a trip that goes away can not stay open
        const state = await ask("undo", { ids: [r.saved] });
        await then("");
        keep(state);
      });
    }, { id: "fan-take", className: "go" });
    return [el("p", {}, el("b", {}, m.name || "The map"), `: ${plural(m.count, "pin")} in ${plural(m.streams.length, "stream")}${m.strange ? `, and ${plural(m.strange, "stream")} that this archive does not have` : ""}${m.more ? `; ${plural(m.more, "pin")} without a time` : ""}.`),
      seen(m),
      el("p", { className: "small" }, el("b", {}, m.beds.length ? `Somebody slept here, as far as the names and the ends of the streams say: ` : "No bed was found. "), m.beds.length ? (m.hidden ? "around each of them visitors see nothing." : "visitors see them too, because hide_nights is false in vodlore.toml.") : "Look at the pins yourself before you take it."),
      el("ul", { className: "list small", id: "fan-beds" }, ...m.beds.map((b) => el("li", {}, b.name))),
      el("details", {}, el("summary", {}, "All pins"), el("ul", { className: "list small", id: "fan-pins" }, ...m.streams.flatMap((s) => [el("li", {}, el("b", {}, `${s.date || "no date"} ${s.title}`)),
        ...m.pins.filter((p) => p.video === s.video).map((p) => el("li", { className: "row" }, el("span", { className: "muted" }, clock(p.t)), el("span", { className: "text" }, p.name)))]))),
      el("div", { className: "row end" }, field("Put it into", where), named, take)];
  }

  // The pins on the outlines of the countries, the beds as rings.
  function seen(m) {
    const ns = "http://www.w3.org/2000/svg", part = (tag, attrs) => { const e = document.createElementNS(ns, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };
    const [w, s, e, n] = m.bbox, kx = Math.cos((s + n) / 2 * Math.PI / 180), k = Math.min((SEEN_W - 24) / ((e - w) * kx), (SEEN_H - 24) / (n - s));
    const at = (lng, lat) => [SEEN_W / 2 + (lng - (w + e) / 2) * kx * k, SEEN_H / 2 - (lat - (s + n) / 2) * k].map((x) => x.toFixed(1));
    const svg = part("svg", { viewBox: `0 0 ${SEEN_W} ${SEEN_H}`, role: "img", "aria-label": `${m.count} pins on a map`, class: "fan-map" });
    svg.append(part("path", { class: "land", d: m.land.map((r) => `M${r.map((p) => at(...p).join(" ")).join("L")}Z`).join("") }));
    for (const p of m.pins) {
      const [cx, cy] = at(p.lng, p.lat), dot = part("circle", { cx, cy, r: 3, class: "pin" });
      dot.append(part("title", {}));
      dot.firstChild.textContent = p.name;
      svg.append(dot);
    }
    for (const b of m.beds) { const [cx, cy] = at(b.lng, b.lat); svg.append(part("circle", { cx, cy, r: 7, class: "bed" })); }
    return svg;
  }
}

