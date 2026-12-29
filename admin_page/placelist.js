// The places that the chapters name, country by country, with the moment to look at (T-125). One in the wrong
// list is moved, and what is no place is taken away; the answer holds for every stream that names it.
"use strict";

const SORTS = { nature: "Nature", sights: "Sights", food: "Markets and food", fun: "Fun", none: "Not a place" }, PLACES_SHOWN = 40;
let placeList = null, placesUpTo = PLACES_SHOWN, placesWanted = "";     // what the program said last: {countries, kinds, code, name, places}

async function openPlaces(code) {
  if (!placeList) byId("page-places").replaceChildren(panel("Places", [], el("p", { className: "muted", role: "status" }, "Reading ...")));
  if (code !== placeList?.code) [placesUpTo, placesWanted] = [PLACES_SHOWN, ""];
  placeList = await ask(code ? `placelist?country=${encodeURIComponent(code)}` : "placelist");
  drawPlaceList();
}

const readPlaces = () => openPlaces(placeList?.code);

function drawPlaceList() {
  const focus = document.activeElement?.id;
  byId("page-places").replaceChildren(placeLands(), ...(placeList.code ? [placeLand()] : []));
  if (focus) byId(focus)?.focus();
}

function placeLands() {
  const { countries } = placeList;
  return panel("Places that the chapters name", [el("span", { className: "muted small" }, `${countries.length} ${countries.length === 1 ? "country" : "countries"}`)],
    el("p", { className: "small" }, "They stand on the page of their country, sorted by the last word of their name. Here you put one into another list, or take away what is no place. Nothing has to be confirmed."),
    countries.length ? el("ul", { className: "chips" }, ...countries.map((c) => el("li", {}, el("a", { href: `#places/${c.code}`, ariaCurrent: c.code === placeList.code ? "true" : null }, c.name, el("span", { className: "muted small" }, ` ${c.n}`)))))
      : el("p", { className: "muted" }, "No chapter names a place, or no country is confirmed."));
}

function placeLand() {
  const { name, places } = placeList, list = el("ul", { className: "list", id: "places-list", ariaLabel: "Places" }), more = el("div");
  const wanted = el("input", { type: "search", id: "places-find", value: placesWanted, placeholder: "a name", ariaLabel: "Find a place" });
  const fill = () => {
    const some = places.filter((p) => p.name.toLowerCase().includes(placesWanted.toLowerCase()));
    list.replaceChildren(...some.slice(0, placesUpTo).map(placeRow));
    more.replaceChildren(...(some.length > placesUpTo ? [button(`Show ${Math.min(PLACES_SHOWN, some.length - placesUpTo)} more of ${some.length - placesUpTo}`, () => { placesUpTo += PLACES_SHOWN; fill(); })] : []));
  };
  wanted.addEventListener("input", () => { [placesWanted, placesUpTo] = [wanted.value.trim(), PLACES_SHOWN]; fill(); });
  fill();
  const box = panel(name, [wanted], list, more);
  box.id = "places-land";
  return box;
}

function placeRow(p) {
  const row = el("li", { className: "suggestion" }), pick = el("select", { ariaLabel: `Kind of ${p.name}` }, ...placeList.kinds.map((k) => el("option", { value: k }, SORTS[k])));
  pick.value = p.kind;
  pick.addEventListener("change", () => placeNow({ name: p.name, kind: pick.value }));
  row.append(el("div", { className: "row" }, p.pic ? el("img", { src: `pictures/${p.pic}`, alt: "", loading: "lazy", width: 128, height: 72 }) : el("span", { className: "no-pic" }),
    el("div", { className: "text" }, el("b", { className: p.kind === "none" ? "muted" : "" }, p.name), el("span", { className: "muted small" }, `${p.title || p.video}, ${p.date ? longDay(p.date) : "no date"}, ${clock(p.t)}${p.n > 1 ? `, and in ${plural(p.n - 1, "more stream")}` : ""}`)),
    playHere(p, row, p.name), pick));
  return row;
}

async function placeNow(asked) {
  const said = await ask("place-kind", { ...asked, page: placeList.code }).catch((e) => { if (e instanceof Refused) { tell(e.message, true); return null; } throw e; });
  if (!said) return drawPlaceList();
  placeList = said;
  drawPlaceList();
  [...document.querySelectorAll("#places-list select")].find((s) => s.ariaLabel === `Kind of ${asked.name}`)?.focus();
  tell(asked.kind === "none" ? "It is on no page any more." : `It stands under "${SORTS[asked.kind]}" now.`, false, said.saved ? async () => {
    const state = await ask("undo", { ids: [said.saved] });
    await readPlaces();
    keep(state);
  } : undefined);
  keep(await ask("state"));
}

