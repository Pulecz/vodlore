// Moments page: the chosen moments of data/moments.json as cards, some of them for somebody
// new, all of them by tag and trip, in an order of chance (D-238). URL params (?k= tag, &c= trip slug) are the permalink API.
"use strict";

const CARDS = 60;       // cards shown at once; "Show more" adds as many again

(async function () {
  const json = (n) => loadData(`${n}.json`);
  const [meta, videos, collections] = await Promise.all(["meta", "videos", "collections"].map(json));
  mountPage(meta, "Moments", collections);
  const byId = (id) => document.getElementById(id);
  const moments = meta.moments ? shuffled((await json("moments")).filter((m) => videos[m.v])) : [];
  const { trips } = await loadTrips(collections, videos);
  if (features.my_list !== false) mountList(byId("my-list"), { videos, trips, moments, chapters: meta.chapters });
  if (!meta.moments) {                         // an old link, or a list of moments found elsewhere
    byId("moments-note").textContent = say("No moments chosen yet.");
    return;
  }
  const how = [features.play_here !== false && say("Press a picture and it plays here."), features.my_list !== false && say("The sign with the ribbon puts it into your list.")].filter(Boolean);
  byId("how-it-plays").textContent = how.join(" ");
  byId("how-it-plays").hidden = !how.length;

  const params = new URLSearchParams(location.search);
  const state = { tag: params.get("k") || "", trip: params.get("c") || "", shown: CARDS };

  const lands = new Map(), nameOf = countryNamer();             // stream -> its countries, "Norway, Sweden"
  for (const [code, name, , , on] of meta.countries ? (await json("places")).countries : []) {
    for (const id of on) lands.set(id, [lands.get(id), nameOf(code, name)].filter(Boolean).join(", "));
  }
  const { card, rest } = momentCards(videos, trips, (id) => lands.get(id) || "");

  // --- the two lists -----------------------------------------------------------------

  const first = moments.filter((m) => m.start && !videos[m.v].rm);
  byId("start-note").textContent = plural(first.length, "moment for somebody new", "moments for somebody new");
  byId("start-cards").append(...first.map(card));

  const count = new Map();
  for (const m of moments) for (const k of m.tags || []) count.set(k, (count.get(k) || 0) + 1);
  if (!count.has(state.tag)) state.tag = "";
  const tags = [...count].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));

  function pill(tag, text) {
    const b = elem("button", "pill", text);
    b.type = "button";
    b.dataset.tag = tag;
    b.addEventListener("click", () => { state.tag = state.tag === tag ? "" : tag; sync(); });
    byId("tags").appendChild(b);
  }
  if (tags.length) {
    pill("", say("all {n}", { n: moments.length }));
    for (const [k, n] of tags) pill(k, `${k} ${fmtN(n)}`);
  }

  const pick = byId("f-trip");
  const used = trips.filter((t) => moments.some((m) => t.videos[m.v]));
  for (const t of used) pick.appendChild(new Option(t.title, t.slug));
  byId("f-trip-box").hidden = !used.length;
  if (!used.some((t) => t.slug === state.trip)) state.trip = "";
  pick.value = state.trip;
  pick.addEventListener("change", () => { state.trip = pick.value; sync(); });

  function sync() {
    const p = new URLSearchParams();
    if (state.tag) p.set("k", state.tag);
    if (state.trip) p.set("c", state.trip);
    history.replaceState(null, "", p.size ? `?${p}` : location.pathname);
    state.shown = CARDS;
    render();
  }

  function render() {
    rest();
    const trip = trips.find((t) => t.slug === state.trip);
    const plain = !state.tag && !trip;         // then "Start here" stands above, and is not repeated
    const found = moments.filter((m) => (!state.tag || (m.tags || []).includes(state.tag)) &&
      (!trip || trip.videos[m.v]) && !(plain && first.includes(m)));
    byId("start-here").hidden = !plain || !first.length;
    byId("all-moments").hidden = !found.length;
    byId("all-title").textContent = say(plain && first.length ? "More moments" : "All moments");
    for (const b of byId("tags").children) b.setAttribute("aria-pressed", String(b.dataset.tag === state.tag));
    byId("moments-note").textContent = plain ? ""
      : say("{n} of {all}", { n: found.length, all: plural(moments.length, "moment") });
    byId("cards").replaceChildren(...found.slice(0, state.shown).map(card));
    showMore(byId("more"), found.length - state.shown, CARDS, () => { state.shown += CARDS; render(); });
  }
  render();
})();
