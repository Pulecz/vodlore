// Map page: every trip on one globe, or one trip with its days, places and moments; or the
// countries visited (countries.js).
// The map library is in vendor/, the tile files are read by globe.js: everything comes from this host.
// The lists, the switches and the years lie on the map; on a phone they are a sheet at its lower end (D-207).
// URL params (?c= trip slug, &d= day, &q= a word said on it; ?v=trips; ?v=countries, &y= year, &by=streams, &o= order) are the permalink
// API - never rename them.
"use strict";

const MOMENTS = 5;      // moments listed per day before "Show more"
const SAID_PAD = 20;    // seconds of talk shown around a moment
const FULL_ZOOM = 6;    // from here on the thinned lines would look coarse
const TURN = 4;         // degrees a second when the globe turns
const TOWN_DEG = 0.07;  // around a town that has one dot, so the map shows its streets
const FAR_KM = 300;     // a trip of towns as wide as that has a button for each

(async function () {
  const [meta, videos, collections] = await Promise.all(
    ["meta", "videos", "collections"].map((n) => loadData(`${n}.json`)));
  mountPage(meta, "Map", collections);
  const byId = (id) => document.getElementById(id);
  const note = (text) => { byId("map-note").textContent = text; byId("map-note").hidden = !text; };

  const all = await loadTrips(collections, videos);
  const trips = all.trips.filter((t) => t.days), asked = await loadFound(collections, videos, new URLSearchParams(location.search).get("c"));
  if (asked && asked.days) trips.unshift(asked);           // the one that the address names; all of them are on the page "Trips"
  if (!trips.length && !meta.countries) {
    note(say("No trip has a route yet."));
    byId("map-sheet").classList.add("open");            // on a phone the bottom of the page is in it
    return;
  }

  const params = new URLSearchParams(location.search);
  const aboutTrips = params.get("v") !== "countries" && ["c", "d", "q", "v"].some((k) => params.get(k));
  let view = meta.countries && !(trips.length && aboutTrips) ? "countries" : "trips";
  let trip = trips.find((t) => t.slug === params.get("c")) || null;
  let day = trip && trip.days[params.get("d")] ? params.get("d") : null;
  let popup = null;
  let aim = null;               // the box that was fitted, until somebody moves the map
  // The background as chosen once; before that the countries lie on the picture, the trips
  // on the drawn map. null: this archive has no picture.
  const wantsPhoto = () => {
    const kept = localStorage.getItem("map-background");
    return kept ? kept === "satellite" : view === "countries";
  };
  let photo = meta.satellite_tiles && features.satellite !== false ? wantsPhoto() : null;
  const places = new Map();   // trip -> its markers.json, loaded when the trip is opened
  const full = new Map();     // trip -> its routes.geojson, the lines at full detail
  const said = new Map();     // video id -> [[seconds, word], ...]

  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const player = mountPlaybar({ play: byId("play-years"), back: byId("step-back"), on: byId("step-on"), speed: byId("speed"), arrival: byId("arrival") });
  let riding = false;           // the journey of the open trip is on the map
  const countries = meta.countries ? mountCountries({ videos, meta, player, css, year: params.get("y"), by: params.get("by"), near: params.get("km") === "1", went: (params.get("went") || "").split(","), order: params.get("o"), far: () => farZoom(),
    onYear: (y) => { countriesUrl(y); tellPull(); }, onPlay: () => { if (globe) globe.stop(); if (popup) popup.remove(); },
    boxes: { side: byId("days"), bar: byId("years"), pick: byId("year-pick"), colours: byId("colours"), stops: byId("stops"), freshKey: byId("fresh-key"), leftKey: byId("left-key"),
      passedKey: byId("passed-key"), townKey: byId("town-key"), legend: byId("country-legend"), heat: byId("heat"), save: byId("heat-save"), arrival: byId("arrival"), photo: () => photo } }) : null;
  if (view === "countries") await countries.load();
  const words = mountWordMap({ meta, videos, css, names: (t) => places.get(t), onAsk: (text) => { query = text; address(); lookFor(); },
    onDay: (d) => {
      const press = trip.days[d] ? open(trip, d === day ? null : d) : null;
      if (press) words.mark(day, true);
      else byId("days").querySelector(`[data-day="${d}"]`).scrollIntoView({ block: "nearest" });
    }, onChange: redraw });
  let query = params.get("q") || "";        // the word, kept while somebody goes from trip to trip
  const pullSheet = mountSheet();
  let map;                                  // null: this browser can not draw it
  showParts();                              // first, because the map keeps clear of what lies on it
  map = makeMap();
  if (!map) {
    showParts();
    pullSheet(true);
  }
  const globe = map && mountTurning();
  let paintBackground = () => {};
  if (map && photo !== null) mountBackground();
  mountSettings();
  if (countries && trips.length) mountViews();
  if (view === "countries") openCountries();
  else await open(trip, day, false);

  // --- what the map draws ----------------------------------------------------------

  function routes() {
    const features = trips.flatMap((t) => (full.has(t) ? full.get(t).features
      : Object.keys(t.days).map((d) => ({ type: "Feature", properties: { day: Number(d) },
        geometry: { type: "MultiLineString",
          coordinates: dayLines(t, d).map((l) => l.map(([lon, lat]) => [lon, lat])) } })))
      .map((f) => ({ ...f, properties: { day: String(f.properties.day), trip: t.slug } })));
    return collect(features);
  }

  function point(at, properties) {
    return { type: "Feature", properties, geometry: { type: "Point", coordinates: at } };
  }

  function collect(features) {
    return { type: "FeatureCollection", features };
  }

  // The start of each recorded day of the open trip, and the towns of the others with their days; with no trip
  // open, one dot and name per trip.
  function labels() {
    return collect(trip
      ? [...Object.entries(trip.days).filter(([d]) => !guessed(trip, d)).map(([d, lines]) => point(lines[0][0].slice(0, 2),
        { name: say("Day {n}", { n: d }), kind: "day", day: d, on: 1 })),
      ...(trip.places || []).map(([name, x, y, days], n) => point([x, y], { name, days: daysText(days), kind: "stop", n, near: (places.get(trip) || []).some((p) => p.town && p.name === name) ? 1 : 0, on: !day || !guessed(trip, day) || days.includes(Number(day)) ? 1 : 0 }))]
      : trips.map((t) => point([(t.bbox[0] + t.bbox[2]) / 2, (t.bbox[1] + t.bbox[3]) / 2],
        { name: t.title, kind: "trip", trip: t.slug, on: 1 })));
  }

  function dots() {
    return collect((trip && places.get(trip) || []).map((p, i) => [p, i]).filter(([p]) => !p.town).map(([p, i]) =>
      point([p.lng, p.lat], { i, on: p.m.length ? 1 : 0 })));
  }

  // What of a trip lies around one of its towns, as a box: the places of a fan's map there, else the town itself.
  function around([, x, y]) {
    const near = (places.get(trip) || []).filter((p) => !p.town && hav([p.lng, p.lat], [x, y]) < AREA_KM).map((p) => [p.lng, p.lat]);
    return unionBox([...near, [x, y]].map(([lng, lat]) => [lng - TOWN_DEG, lat - TOWN_DEG / 2, lng + TOWN_DEG, lat + TOWN_DEG / 2]));
  }

  function goTo(n) {
    const town = (places.get(trip) || []).findIndex((p) => p.town && p.name === trip.places[n][0]);
    if (popup) popup.remove();
    pullSheet(false);
    fit(around(trip.places[n]), true);
    if (town >= 0) openPlace(town);
  }

  // The layers of a drawn map. The library writes a town twice, the second time as its own people do, and for
  // most scripts there is no font here. One name: in the language of the page, in English, or as it is
  // spelled where the fonts have the letters (Han, kana and Hangul the browser draws itself).
  function named(source, colours) {
    const own = ["Greek", "Cyrillic", "Han", "Hiragana", "Katakana", "Hangul", "Mixed-Japanese"];
    const name = ["coalesce", ["get", `name:${language}`], ["get", "name:en"],
      ["case", ["any", ["!", ["has", "script"]], ["in", ["get", "script"], ["literal", own]]], ["get", "name"], ""]];
    return basemaps.layers(source, colours, { lang: language })
      .map((l) => (l.type === "symbol" && JSON.stringify(l.layout["text-field"] || "").includes("pgf:name") ? { ...l, layout: { ...l.layout, "text-field": name } } : l));
  }

  function style() {
    const dark = resolvedTheme() === "dark";
    const world = view === "countries";
    const sources = world ? countries.sources() : {
      routes: { type: "geojson", data: routes() },
      labels: { type: "geojson", data: labels() },
      places: { type: "geojson", data: dots() },
      said: { type: "geojson", data: words.collect() },
    };
    const flavor = { ...basemaps.namedFlavor(dark ? "dark" : "light"),
      background: css("--sea"), water: css("--sea"), earth: css("--panel") };
    const layers = [];
    if (photo) {
      sources.photo = { type: "raster", url: tileFile(meta.satellite_tiles),
        tileSize: 512 };
      layers.push({ id: "photo", type: "raster", source: "photo",
        paint: { "raster-fade-duration": 0, "raster-saturation": world ? countries.grey() : 0 } });
    }
    if (meta.world_tiles) {
      sources.globe = { type: "vector", url: tileFile(meta.world_tiles) };
      // over the picture only the borders and names of the drawn map are left
      const seen = named("globe", photo ? basemaps.namedFlavor("dark") : flavor)
        .filter((l) => !photo || l.type === "symbol" || l.id.startsWith("boundaries"))
        .filter((l) => !world || !/^places_(?!country)/.test(l.id))      // there every dot is a town that somebody was in
        .map((l) => (photo && l.type === "symbol" ? { ...l, paint: { ...l.paint,
          "text-color": css("--on-space"), "text-halo-color": css("--space"), "text-halo-width": 1.2 } } : l));
      layers.push(...seen.map((l) =>
        // these shine through and would darken twice where a trip's own tiles take over
        (l.type === "fill" && l.maxzoom == null &&
          /land(cover|use)|park|wood|forest|grass|scrub|sand|wetland|glacier|beach|pedestrian/i
            .test(l.id) ? { ...l, maxzoom: 7 } : l)));
    } else if (!photo && !world) {
      sources.land = { type: "geojson", data: collect([{ type: "Feature", properties: {},
        geometry: { type: "MultiPolygon", coordinates: all.land.map((ring) => [ring]) } }]) };
      layers.push({ id: "sea", type: "background", paint: { "background-color": css("--sea") } },
        { id: "land", type: "fill", source: "land",
          paint: { "fill-color": css("--panel"), "fill-outline-color": css("--line") } });
    }
    if (world) {       // under the names, over everything else
      const at = layers.findIndex((l) => l.type === "symbol");
      layers.splice(at < 0 ? layers.length : at, 0, ...countries.layers(photo, !photo && !meta.world_tiles));
    }
    for (const t of world ? [] : trips.filter((x) => x.tiles)) {
      const id = `tiles-${t.slug}`;
      sources[id] = { type: "vector", url: tileFile(t.tiles) };
      // the background would cover the globe; ids repeat per trip; below zoom 7 the globe rules
      layers.push(...named(id, flavor)
        .filter((l) => l.type !== "background")
        .map((l) => ({ ...l, id: `${l.id}__${t.slug}`,
          minzoom: Math.max(l.minzoom || 0, meta.world_tiles ? 7 : 0) })));
    }
    // The library draws a globe up to zoom 12. Without a graphics card the browser draws it on
    // the processor, and there it sits beside its own clicks: 5 px at zoom 9, 22 at zoom 11. So
    // from zoom 8 on, where a screen is a few hundred km wide, the map is flat.
    const projection = { type: ["step", ["zoom"], "vertical-perspective", 8, "mercator"] };
    const sky = { "atmosphere-blend": ["interpolate", ["linear"], ["zoom"], 0, 1, 5, 1, 7, 0] };
    return { version: 8, projection, ...(photo ? { sky } : {}), sources,
      layers: world ? layers : [...layers, ...ownLayers()],
      glyphs: `${VENDOR}fonts/{fontstack}/{range}.pbf`,
      sprite: `${VENDOR}sprites/${dark ? "dark" : "light"}` };
  }

  // Under a trip that is only its towns the line of another trip would look like its way.
  function ownLines() {
    return trip && trip.guess ? ["==", ["get", "trip"], trip.slug] : ["has", "trip"];
  }

  function lineOpacity() {
    if (riding) return ["case", ["!=", ["get", "trip"], trip.slug], 0.15, 0.3];
    return trip ? ["case", ["!=", ["get", "trip"], trip.slug], 0.35,
      ...(day ? [["!=", ["get", "day"], day], 0.45] : []), 1] : 1;
  }

  function ownLayers() {
    // near enough to see the places of a fan's map the dot for their town goes; a town that has nothing but its dot keeps it
    const far = ["step", ["zoom"], true, 9, ["any", ["!=", ["get", "kind"], "stop"], ["==", ["get", "near"], 1]]];
    const round = { "line-cap": "round", "line-join": "round" };
    const text = { "text-color": css("--fg"), "text-halo-color": css("--sea"), "text-halo-width": 1.5 };
    return [
      { id: "route", type: "line", source: "routes", layout: round, filter: ownLines(),
        paint: { "line-color": css("--trip"), "line-opacity": lineOpacity(),
          "line-width": ["interpolate", ["linear"], ["zoom"], 1, 2, 6, 5] } },
      { id: "place", type: "circle", source: "places", filter: ["==", ["get", "on"], 0],
        layout: { visibility: words.any() ? "none" : "visible" },
        paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, 2.5, 9, 6],
          "circle-color": css("--sea"), "circle-opacity": 0.5,
          "circle-stroke-color": css("--muted"), "circle-stroke-width": 2 } },
      { id: "moment", type: "circle", source: "places", filter: ["==", ["get", "on"], 1],
        layout: { visibility: words.any() ? "none" : "visible" },
        // Far out a long trip has a moment every few pixels: beads inside the line, not over it.
        paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 7.5, 1.2, 9.5, 8],
          "circle-color": css("--accent"), "circle-stroke-color": css("--sea"),
          "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 7.5, 0, 9.5, 2] } },
      { id: "chosen", type: "circle", source: "places", filter: ["==", ["get", "i"], -1],
        paint: { "circle-radius": 11, "circle-color": css("--accent"),
          "circle-stroke-color": css("--fg"), "circle-stroke-width": 3 } },
      ...words.layers(),
      { id: "start", type: "circle", source: "labels", filter: far,
        paint: { "circle-radius": ["match", ["get", "kind"], "day", 5, "stop", 8, 7], "circle-opacity": ["case", ["==", ["get", "on"], 1], 1, 0.35],
          "circle-stroke-color": css("--sea"), "circle-stroke-width": ["match", ["get", "kind"], "stop", 2, 0],
          "circle-color": ["match", ["get", "kind"], "day", css("--fg"), css("--trip")] } },
      { id: "names", type: "symbol", source: "labels", filter: far,
        layout: { "text-field": ["match", ["get", "kind"], "stop", ["format", ["get", "name"], {}, "\n", {}, ["get", "days"], { "font-scale": 0.9 }], ["get", "name"]], "text-font": ["Noto Sans Medium"], "text-size": 13,
          "text-justify": "auto",
          // a trip's name stands under its dot: beside it, a phone cut it off at the edge; there a town's does too
          "text-variable-anchor-offset": ["match", ["get", "kind"],
            isPhone() ? ["trip", "stop"] : "trip", ["literal", ["top", [0, 0.8], "bottom", [0, -0.8], "left", [0.8, 0], "right", [-0.8, 0]]],
            ["literal", ["left", [0.8, 0], "right", [-0.8, 0], "top", [0, 0.8], "bottom", [0, -0.8]]]] },
        paint: text },
    ];
  }

  function makeMap() {
    const options = { container: "map", style: style(), attributionControl: false,
      renderWorldCopies: false, ...(view === "countries" ? { center: countries.middle(), zoom: farZoom() }
        : { bounds: unionBox(trips.map((t) => t.bbox)), fitBoundsOptions: { padding: 60 } }) };
    let m;
    try {
      m = new maplibregl.Map(options);         // throws without WebGL
    } catch (e) {
      note(say("This browser cannot draw the map (it needs WebGL). The days and moments are listed here."));
      console.warn(e);
      byId("map-buttons").hidden = true;
      return null;
    }
    byId("map").map = m;                     // the page's own tests look at it here
    keepClear(m);
    credit();
    const press = (id, act) => byId(id).addEventListener("click", () => { globe.stop(); act(); });
    press("zoom-in", () => m.zoomIn());
    press("zoom-out", () => m.zoomOut());
    press("globe", () => m.flyTo({ zoom: farZoom() }));
    document.addEventListener("themechange", () => m.setStyle(style(), { diff: false }));
    for (const by of ["pointerdown", "wheel", "keydown"]) byId("map-box").addEventListener(by, () => { aim = null; }, { passive: true });
    // MapLibre watches its box too, but takes the first change for the start and ignores it: the
    // map stayed as tall as before the header got its second line, its lower end out of sight.
    new ResizeObserver(() => {
      const c = m.getCanvas(), box = byId("map");
      if (Math.abs(c.clientHeight - box.clientHeight) > 1 || Math.abs(c.clientWidth - box.clientWidth) > 1) m.resize();
    }).observe(byId("map"));
    m.on("resize", () => {
      keepClear(m);
      if (aim && view === "trips") fit(aim, false);
    });
    m.on("style.load", () => {
      if (view === "countries") countries.paint(m);
      else if (riding) redraw();
      player.again();
    });
    for (const layer of ["moment", "place", "said", "route", "start", "country", "town"]) {
      m.on("mouseenter", layer, () => { m.getCanvas().style.cursor = "pointer"; });
      m.on("mouseleave", layer, () => { m.getCanvas().style.cursor = ""; });
    }
    // What a country is, under the mouse; the globe waits while somebody reads. A finger opens the card, which
    // says the same and has the links.
    const tip = countries && mapTip(byId("map-box")), finger = (e) => e.originalEvent.pointerType === "touch" || matchMedia("(hover: none)").matches;
    const under = (e) => {                     // a dot is small, so a little beside it counts, for a finger more
      const r = finger(e) ? 12 : 4, { x, y } = e.point;
      return [...m.queryRenderedFeatures([[x - r, y - r], [x + r, y + r]], { layers: [...countries.rides(m), "town"] }), ...m.queryRenderedFeatures(e.point, { layers: ["country"] })];
    };
    if (tip) {
      m.on("mousemove", (e) => {
        const lines = view === "countries" && !finger(e) && !e.originalEvent.buttons && m.getLayer("country") && countries.tip(under(e));
        globe.wait(Boolean(lines));
        if (lines) tip.show(lines, e.originalEvent.clientX, e.originalEvent.clientY);
        else tip.hide();
      });
      m.on("mouseout", () => { globe.wait(false); tip.hide(); });
      m.on("movestart", tip.hide);
    }
    m.on("click", (e) => {
      if (view === "countries") {
        const page = !finger(e) && countries.page(under(e));
        if (page) { location.href = page; return; }
        const box = countries.click(under(e));
        if (popup) popup.remove();
        if (box) popup = new maplibregl.Popup({ maxWidth: "280px" }).setLngLat(e.lngLat).setDOMContent(box).addTo(m);
        return;
      }
      const near = [[e.point.x - 6, e.point.y - 6], [e.point.x + 6, e.point.y + 6]];
      const hit = m.queryRenderedFeatures(near, { layers: ["said", "moment", "place", "start", "route"] })[0];
      if (!hit) return;
      const p = hit.properties;
      if (p.said != null) { openSaid(p.said); return; }
      if (p.i != null) openPlace(p.i);
      else if (p.kind === "stop") goTo(p.n);
      else if (!trip) open(trips.find((t) => t.slug === p.trip), null);
      else if (p.kind !== "day" && p.trip !== trip.slug) open(trips.find((t) => t.slug === p.trip), null);
      else open(trip, p.day);
    });
    m.on("zoomend", () => {
      if (view === "trips" && !trip && m.getZoom() >= FULL_ZOOM) {
        const b = m.getBounds();
        for (const t of trips) {
          if (t.bbox[0] < b.getEast() && t.bbox[2] > b.getWest() &&
              t.bbox[1] < b.getNorth() && t.bbox[3] > b.getSouth()) loadFull(t);
        }
      }
    });
    return m;
  }

  // The globe stands in the middle of what is free; a trip is put there by fit().
  function keepClear(m) {
    if (view === "countries") m.setPadding(covered());
  }

  // How much of each edge of the map lies under a list or a sheet, in pixels. The camera looks at the middle of
  // the rest. An open sheet does not count: whoever closes it finds the map as it was.
  function covered() {
    const room = byId("map").getBoundingClientRect(), pane = byId("pane").getBoundingClientRect();
    if (isPhone()) {
      const sheet = byId("map-sheet"), open = sheet.classList.contains("open");
      if (open) sheet.classList.remove("open");
      const top = sheet.getBoundingClientRect().top;
      if (open) sheet.classList.add("open");
      return { top: 56, left: 0, right: 0, bottom: Math.max(0, room.bottom - top) };
    }
    return { top: 0, left: pane.width ? pane.right - room.left : 0, right: 0, bottom: 0 };
  }

  // A box of the earth, clear of what lies on the map; again when the map changes its size, since that keeps only
  // the middle. The library's own fitBounds is right on a flat map only when the edges are alike, and on the globe
  // it leaves the setting of keepClear out.
  function fit(box, animate) {
    const el = byId("map"), room = el.getBoundingClientRect(), legend = byId("legend").getBoundingClientRect(), phone = isPhone(), under = covered();
    // beside a dot at the edge its name needs room
    const edges = { top: under.top + (phone ? 28 : 60), left: under.left + 60, right: phone ? 60 : 90,
      bottom: under.bottom + (!phone && legend.height ? Math.max(60, room.bottom - legend.top + 24) : phone ? 32 : 60) };
    const [a, b] = [[box[0], box[3]], [box[2], box[1]]].map((at) => maplibregl.MercatorCoordinate.fromLngLat(at));
    const near = (free, part) => Math.log2(Math.max(free, 40) / 512 / Math.max(part, 1e-9));
    const zoom = Math.min(13, near(el.clientWidth - edges.left - edges.right, b.x - a.x), near(el.clientHeight - edges.top - edges.bottom, b.y - a.y));
    const center = new maplibregl.MercatorCoordinate((a.x + b.x) / 2, (a.y + b.y) / 2).toLngLat();
    // away from the equator the same zoom draws a larger globe
    const whole = farZoom() + Math.log2(Math.cos(center.lat * Math.PI / 180)) - (phone ? 0.25 : 0);
    map.flyTo({ center, zoom: Math.max(zoom, whole), padding: edges, duration: animate ? 1200 : 0 });
    aim = box;
  }

  // Far enough out to see the whole globe, on a phone too.
  function farZoom() {
    const box = byId("map"), { top, left, right, bottom } = covered();
    return Math.max(0.4, Math.log2(Math.min(box.clientWidth - left - right, box.clientHeight - top - bottom) / (isPhone() ? 165 : 148)));
  }

  // --- the sheet of a phone ------------------------------------------------------------

  function isPhone() {
    return matchMedia("(max-width: 700px)").matches;
  }

  // A press opens and closes it, and so does a finger that goes up or down on it. Returns pull(open).
  function mountSheet() {
    const sheet = byId("map-sheet"), button = byId("pull");
    let from = null, moved = false;
    const pull = (open) => {
      sheet.classList.toggle("open", open);
      button.setAttribute("aria-expanded", String(open));
      byId("pull-hint").textContent = say(open ? "back to the map" : "pull up for the list");
      if (open) byId("pane").scrollTop = 0;
    };
    button.addEventListener("pointerdown", (e) => {
      from = e.clientY;
      moved = false;
      button.setPointerCapture(e.pointerId);
    });
    button.addEventListener("pointermove", (e) => {
      if (from === null || Math.abs(e.clientY - from) < 20) return;
      moved = true;
      pull(e.clientY < from);
      from = null;
    });
    for (const end of ["pointerup", "pointercancel"]) button.addEventListener(end, () => { from = null; });
    button.addEventListener("click", () => { if (!moved) pull(!sheet.classList.contains("open")); moved = false; });
    return pull;
  }

  // What the sheet says while it is closed: how many countries, how many trips, or which trip.
  function tellPull() {
    const line = elem("span"), of = trip && `${trip.title}${day ? `, ${say("Day {n}", { n: day })}` : ""}`;
    line.append(...(view === "countries" ? countries.short() : [elem("b", "", of || fmtN(trips.length)), of ? "" : ` ${say(trips.length === 1 ? "trip" : "trips")}`]));
    byId("pull-says").replaceChildren(line);
  }

  // --- Trips or Countries ------------------------------------------------------------

  function showParts() {
    const world = view === "countries";
    byId("legend").hidden = world || map === null;
    byId("country-legend").hidden = !world || map === null;
    byId("years").hidden = map === null || !world && !trip;
    byId("year-pick").hidden = !world;
    byId("trip-says").hidden = world;
    byId("settings").hidden = map === null;
    for (const id of ["colours", "stops"]) byId(id).parentElement.classList.toggle("not-here", !world);
    byId("globe").hidden = world;                     // "Turn the globe" shows the whole of it
    document.body.classList.toggle("of-trips", !world);
    for (const b of byId("view").children) b.setAttribute("aria-pressed", String(b.dataset.to === view));
  }

  function mountViews() {
    byId("view").hidden = false;
    for (const b of byId("view").children) {
      b.addEventListener("click", async () => {
        if (b.dataset.to === view) return;
        if (globe) globe.stop();
        if (popup) popup.remove();
        if (b.dataset.to === "countries") {
          try { await countries.load(); } catch (e) { note(say("the countries did not load: {what}", { what: e.message })); return; }
        }
        player.owner(null);
        view = b.dataset.to;
        if (photo !== null) photo = wantsPhoto();
        paintBackground();
        showParts();
        pullSheet(false);
        if (map) {
          credit();
          keepClear(map);
          map.setStyle(style(), { diff: false });
        }
        if (view === "countries") openCountries();
        else open(trip, day);
      });
    }
  }

  function countriesUrl(year) {
    const p = new URLSearchParams({ v: "countries" });
    if (year) p.set("y", year);
    if (countries.by()) p.set("by", countries.by());
    if (countries.near()) p.set("km", "1");
    if (countries.order()) p.set("o", countries.order());
    if (countries.went()) p.set("went", countries.went());
    history.replaceState(null, "", `?${p}`);
  }

  function openCountries() {
    player.owner(countries.journey);
    countriesUrl(countries.year());
    countries.side();
    tellPull();
    if (!map) return;
    if (map.getZoom() > farZoom() + 0.5) map.jumpTo({ zoom: farZoom() });
    if (localStorage.getItem("map-turns") !== "off" && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) globe.start();
  }

  function credit() {
    const osm = meta.world_tiles || trips.some((t) => t.tiles)
      ? 'map data &copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" ' +
        'rel="noopener">OpenStreetMap</a> contributors - <a href="https://protomaps.com" ' +
        'target="_blank" rel="noopener">Protomaps</a>'          // as its licence words it, in every language
      : photo ? "" : say("country outlines: Natural Earth");
    byId("credit").innerHTML = [photo ? say("satellite picture: NASA Blue Marble") : "",
      view === "countries" ? say("borders: Natural Earth") : "", osm,
      `<a href="vendor/LICENSES.txt">${say("licences")}</a>`]
      .filter(Boolean).join(" - ");
  }

  // Map or Satellite; the choice is remembered, like the theme.
  function mountBackground() {
    const box = byId("background");
    box.parentElement.hidden = false;
    const paint = paintBackground = () => {
      document.body.classList.toggle("on-photo", photo);
      for (const b of box.children) {
        b.setAttribute("aria-pressed", String((b.dataset.to === "satellite") === photo));
      }
    };
    for (const b of box.children) {
      b.addEventListener("click", () => {
        if ((b.dataset.to === "satellite") === photo) return;
        photo = !photo;
        localStorage.setItem("map-background", b.dataset.to);
        paint();
        credit();
        map.setStyle(style(), { diff: false });
      });
    }
    paint();
  }

  // The globe turns until somebody touches it, and stands still by itself on a computer that
  // draws fewer than 30 frames a second.
  function mountTurning() {
    const buttons = [...byId("turn").children];
    let run = 0, waits = false;               // the turn that is on; 0 = it stands still
    const paint = () => { for (const b of buttons) b.setAttribute("aria-pressed", String((b.dataset.to === "on") === run > 0)); };
    function stop() {
      if (!run) return;
      run = 0;
      paint();
    }
    function start() {
      const mine = run = Date.now();
      const keepsUp = frameJudge();
      let last = null;
      paint();
      const frame = (now) => {
        if (run !== mine) return;
        if (!keepsUp(now)) { stop(); return; }
        if (last !== null && !waits) {
          const c = map.getCenter();
          map.jumpTo({ center: [c.lng - Math.min(now - last, 100) / 1000 * TURN, c.lat] });
        }
        last = now;
        requestAnimationFrame(frame);
      };
      const go = () => { if (run === mine) requestAnimationFrame(frame); };
      if (map.getZoom() > farZoom() + 1) {    // first out to where the whole globe is seen
        map.once("moveend", () => map.once("idle", go));
        map.easeTo({ zoom: farZoom(), duration: 1200 });
      } else if (map.loaded()) go();
      else map.once("idle", go);
    }
    for (const b of buttons) b.addEventListener("click", () => {
      localStorage.setItem("map-turns", b.dataset.to);
      player.pause();                               // the journey turns the globe itself
      stop();
      if (b.dataset.to === "on") start();
    });
    for (const e of ["mousedown", "touchstart", "wheel"]) {
      map.getCanvasContainer().addEventListener(e, stop, { passive: true });
    }
    map.getCanvas().addEventListener("keydown", stop);
    paint();
    return { start, stop, wait: (on) => { waits = on; } };
  }

  // The button in the corner and its small box: what is set once and then left alone (D-251).
  function mountSettings() {
    const button = byId("gear"), box = byId("settings-box");
    const open = (on) => { box.hidden = !on; button.setAttribute("aria-expanded", String(on)); };
    button.title = button.getAttribute("aria-label");
    button.addEventListener("click", () => open(box.hidden));
    document.addEventListener("pointerdown", (e) => { if (!box.hidden && !byId("settings").contains(e.target)) open(false); });
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape" || box.hidden) return;
      const inside = box.contains(document.activeElement);
      open(false);
      if (inside) button.focus();
    });
  }

  // What the panel plays while a trip is open: its days, one after the other (roadtrip.js).
  function roadOf(t) {
    const quiet = (on) => {
      riding = on;
      if (!on) showDay(null);
      redraw();
    };
    let towns = [];
    // the panel lies on the map too, and the bar with the kilometres
    const room = () => {
      const under = covered(), all = byId("map").getBoundingClientRect();
      return { ...under, top: Math.max(under.top, 56), bottom: Math.max(under.bottom, all.bottom - byId("years").getBoundingClientRect().top) };
    };
    return { does: word("Play this trip"), files: ["journey.js", "roadtrip.js"],
      onStart() { if (globe) globe.stop(); if (popup) popup.remove(); },
      async ready() {
        [{ towns = [] } = {}] = await Promise.all([meta.countries ? loadData("places.json", {}) : {}, loadFull(t)]);
      },
      make({ pace, onEnd }) {
        const from = day;
        day = null;
        address();
        words.mark(null);
        quiet(true);
        return roadtripOf({ map, box: byId("arrival"), trip: t, days: full.has(t) ? fineDays(t.days, full.get(t).features) : t.days, from, towns, videos, css, pace, room, onDay: showDay, onEnd });
      },
      onEnd() { quiet(false); fit(t.bbox, true); },
      onLeave() { quiet(false); } };
  }

  // The list goes with the journey, but not under somebody's hands.
  function showDay(d) {
    const side = byId("days"), pane = byId("pane"), it = side.querySelector(`[data-day="${d}"]`);
    for (const b of side.querySelectorAll(".day")) b.classList.toggle("now", b === it);
    if (it && !pane.matches(":hover") && !pane.contains(document.activeElement)) pane.scrollTo({ top: it.offsetTop - side.offsetTop, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }

  // Put the current trip and day on the map. The style may still be loading: a source that
  // is not there yet gets the same data from style() when it is.
  function redraw() {
    if (!map) return;
    const put = (id, data) => { const s = map.getSource(id); if (s) s.setData(data); };
    put("labels", labels());
    put("places", dots());
    put("said", words.collect());
    for (const { id, paint } of words.layers()) if (map.getLayer(id)) for (const [k, v] of Object.entries(paint)) map.setPaintProperty(id, k, v);
    for (const id of ["place", "moment"]) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", words.any() || riding ? "none" : "visible");
    for (const id of ["start", "names"]) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", riding ? "none" : "visible");
    byId("said-key").hidden = !words.any();
    byId("said-key").lastElementChild.textContent = say("said here: {word}", { word: words.asked() });
    for (const id of ["moment-key", "place-key"]) byId(id).hidden = words.any();
    if (map.getLayer("route")) {
      map.setPaintProperty("route", "line-opacity", lineOpacity());
      map.setFilter("route", ownLines());
    }
    const shown = trip ? [trip] : trips;
    byId("route-key").hidden = !shown.some((t) => Object.keys(t.days).some((d) => dayLines(t, d).length));
    byId("stop-key").hidden = !(trip && trip.places);
    const own = (trip && places.get(trip) || []).filter((p) => !p.town);
    byId("moment-key").hidden ||= Boolean(trip) && !own.some((p) => p.m.length);
    byId("place-key").hidden ||= Boolean(trip) && !own.some((p) => !p.m.length);
  }

  async function loadFull(t) {
    if (full.has(t)) return;
    const lines = await loadData(`geo/${t.slug}/routes.geojson`, null);
    if (!lines || full.has(t)) return;
    full.set(t, lines);
    if (map && map.getSource("routes")) map.getSource("routes").setData(routes());
  }

  // --- opening a trip, a day, a place ------------------------------------------------

  async function open(t, d, animate = true) {
    const other = t !== trip || !words.asked() && query;
    player.owner(null);
    [trip, day] = [t, d];
    showParts();
    byId("trip-says").textContent = trip ? trip.title : "";
    if (trip && map) player.owner(roadOf(trip));
    tellPull();
    if (animate) pullSheet(false);           // somebody chose it, and wants to see it
    if (globe) globe.stop();
    address();
    if (popup) popup.remove();
    if (map) {
      const lines = day ? trip.days[day].flat() : null;
      const box = lines && guessed(trip, day) ? unionBox(lines.map(([x, y]) => [x - TOWN_DEG, y - TOWN_DEG / 2, x + TOWN_DEG, y + TOWN_DEG / 2]))
        : lines ? unionBox(lines.map(([x, y]) => [x, y, x, y]))
        : trip ? trip.bbox : unionBox(trips.map((x) => x.bbox));
      fit(box, animate);
    }
    if (trip && !places.has(trip)) {
      places.set(t, await loadData(`geo/${trip.slug}/markers.json`, []));
      if (trip !== t) return;                 // another trip was opened meanwhile
    }
    words.mark(day);
    redraw();
    renderSide();
    if (trip) await loadFull(trip);
    if (other && trip === t) await lookFor();
  }

  function address() {
    const p = new URLSearchParams();
    if (trip) p.set("c", trip.slug);
    if (day) p.set("d", day);
    if (query) p.set("q", query);
    if (!p.size && countries) p.set("v", "trips");
    history.replaceState(null, "", p.size ? `?${p}` : location.pathname);
  }

  // The word on the open trip, on the lines as they are drawn here.
  function lookFor() {
    if (popup) popup.remove();
    return words.ask(trip, trip ? query : "", trip && full.has(trip) ? fineDays(trip.days, full.get(trip).features) : null);
  }

  function openSaid(i) {
    if (popup) popup.remove();
    popup = new maplibregl.Popup({ maxWidth: "340px", offset: 12 }).setLngLat(words.at(i)).setDOMContent(words.card(i)).addTo(map);
    showWhole();
    popup.on("close", () => { popup = null; });
  }

  function openPlace(i, only) {
    const p = places.get(trip)[i];
    if (popup) popup.remove();
    if (!map) return;
    const box = elem("div", "place");
    const v0 = p.m.length ? trip.videos[p.m[0][0]] : null;
    box.append(elem("div", "caption", !p.m.length ? say("place")
      : v0 && v0.day != null ? say("Day {n} - moment", { n: v0.day }) : say("moment")),
      elem("div", "place-name", p.name));
    const moments = only ? [only] : p.m;
    for (const [vid, t] of moments.slice(0, 4)) {
      const v = videos[vid] || {};
      box.appendChild(elem("div", "place-video", [streamName(v).name, v.date && longDay(v.date)].filter(Boolean).join(" - ")));
      const links = elem("div", "place-links");
      links.append(videoLink(v, t, "", say("Open at {time}", { time: fmtTs(t) })), playButton(v, t, p.name, true));
      const words = iconed(elem("button", "link", say("Words said here")), "speech");
      words.type = "button";
      const text = elem("p", "place-said");
      text.hidden = true;
      words.setAttribute("aria-expanded", "false");
      words.addEventListener("click", async () => {
        text.hidden = !text.hidden;
        words.setAttribute("aria-expanded", String(!text.hidden));
        if (text.textContent) return;
        text.textContent = await saidAt(vid, t);
        const line = await translatedAt(v, vid, t - SAID_PAD, t + SAID_PAD);
        if (line) text.append(line);
      });
      links.appendChild(words);
      box.append(links, text);
    }
    if (moments.length > 4) box.appendChild(elem("div", "place-video", say("and {n} more moments", { n: moments.length - 4 })));
    if (!p.m.length) box.appendChild(elem("div", "place-video", say("no video is tied to this place yet")));
    const change = changeButton(say("Suggest a change"), { kind: "place", trip: trip.slug, of: p.name, at: [p.lat, p.lng], about: trip.title },
      () => { pullSheet(true); return byId("place-change"); });              // on a phone the form is in the sheet
    if (change) box.append(change);
    popup = new maplibregl.Popup({ maxWidth: "320px", offset: 12 })
      .setLngLat([p.lng, p.lat]).setDOMContent(box).addTo(map);
    map.setFilter("chosen", ["==", ["get", "i"], i]);
    if (map.isMoving()) map.once("moveend", showWhole);
    else showWhole();
    popup.on("close", () => { popup = null; if (map.getLayer("chosen")) map.setFilter("chosen", ["==", ["get", "i"], -1]); });
  }

  // On a phone the box is nearly as wide as the map: beside a place at the edge it would be cut.
  function showWhole() {
    if (!popup) return;
    const box = popup.getElement().getBoundingClientRect(), room = byId("map").getBoundingClientRect(), under = covered();
    const over = (from, to, start, end) => (from < start ? from - start - 8 : to > end ? to - end + 8 : 0);
    const by = [over(box.left, box.right, room.left + under.left, room.right - under.right), over(box.top, box.bottom, room.top + under.top, room.bottom - under.bottom)];
    if (by[0] || by[1]) map.panBy(by);
  }

  async function saidAt(vid, t) {
    if (!said.has(vid)) {
      said.set(vid, (await loadData(`tokens/${vid}.json`, [])).map(([ds, raw]) => [ds / 10, raw]));
    }
    const entries = said.get(vid);
    const text = ctxWindow(entries, entries.map((e) => e[0]), t, SAID_PAD);
    return text ? `\u2026 ${text} \u2026`
      : say(entries.length ? "nobody spoke around this moment" : "this stream has no captions");
  }

  // --- the pane beside the map -------------------------------------------------------

  function renderSide() {
    const side = byId("days"), pane = byId("pane");
    side.textContent = "";
    pane.scrollTop = 0;
    if (!trip) {
      const head = elem("h2", "big-count");
      head.append(elem("b", "", fmtN(trips.length)), elem("span", "", say(trips.length === 1 ? "trip" : "trips")));
      side.append(head);
      for (const t of trips) side.appendChild(tripButton(t, false, () => open(t, null)));
      return;
    }
    const form = elem("div");            // of a suggested change: in the box on the map a phone has no room for it
    form.id = "place-change";
    side.appendChild(form);
    const head = elem("div");
    if (trips.length > 1) {
      const back = elem("button", "link to-all", say("All trips"));
      back.type = "button";
      back.addEventListener("click", () => { open(null, null); pullSheet(true); });
      head.append(back);
    }
    const facts = elem("div", "side-meta");
    facts.append(elem("span", "", trip.facts.dates), elem("span", "", trip.facts.meta));
    head.append(elem("h2", "", trip.title), facts);
    if (meta.recap) {
      const more = iconed(elem("a", "", say("This trip in numbers")), "chart");
      more.href = `trip.html?c=${encodeURIComponent(trip.slug)}`;
      head.append(more);
    }
    const fan = fanLine(trip);
    if (fan) head.append(fan);
    if (trip.places && trip.places.length > 1 && map && hav(trip.bbox.slice(0, 2), trip.bbox.slice(2)) > FAR_KM) {       // too far apart to see more than dots
      const row = elem("div", "jumps");
      row.setAttribute("role", "group");
      row.setAttribute("aria-label", say("Show a town on the map"));
      trip.places.forEach(([name], n) => {
        const b = elem("button", "", name);
        b.type = "button";
        b.addEventListener("click", () => goTo(n));
        row.append(b);
      });
      head.append(row);
    }
    side.append(head, words.box);
    const order = Object.keys(trip.videos).map(Number)
      .sort((a, b) => (trip.videos[a].part || 0) - (trip.videos[b].part || 0) || a - b);
    const moments = {};         // day -> [[order of its video, second, video id, place], ...]
    const seen = new Set();     // three shops of one name can share one chapter: listed once
    places.get(trip).forEach((p, i) => {
      for (const [vid, t] of p.m) {
        const key = `${vid} ${t} ${p.name}`;
        if (seen.has(key)) continue;
        seen.add(key);
        const d = trip.videos[vid] ? trip.videos[vid].day : null;
        (moments[d == null ? "" : d] ||= []).push([order.indexOf(vid), t, vid, i]);
      }
    });
    const days = new Set([...Object.keys(trip.days), ...Object.values(trip.videos)
      .map((v) => (v.day == null ? "" : String(v.day)))]);
    const last = (d) => (d === "" ? Infinity : Number(d));
    for (const d of [...days].sort((a, b) => last(a) - last(b))) {
      side.appendChild(dayBlock(d, order.filter((id) => String(trip.videos[id].day ?? "") === d),
        (moments[d] || []).sort((a, b) => a[0] - b[0] || a[1] - b[1])));
    }
    const chosen = day && side.querySelector(`[data-day="${day}"]`);
    if (chosen && !query) pane.scrollTop = chosen.offsetTop - side.offsetTop;  // never scrolls the page; with a word its bars stay in sight
  }

  function dayBlock(d, ids, moments) {
    const box = elem("section", "day");
    box.dataset.day = d;
    const head = elem("div", "day-head");
    const lines = trip.days[d];
    const badge = elem(lines ? "button" : "span", "badge", d === "" ? say("No day") : say("Day {n}", { n: d }));
    if (lines) {
      badge.type = "button";
      badge.title = say("show this day on the map");
      badge.setAttribute("aria-pressed", String(d === day));
      badge.addEventListener("click", () => open(trip, d === day ? null : d));
    }
    const first = videos[ids[0]] || {};
    head.append(badge, elem("span", "day-title", streamName(first).name), elem("span", "side-meta", [first.date ? shortDay(first.date) : "",
      plural(ids.length, "video"), !lines ? say("no route") : guessed(trip, d) ? "" : kmDrawn(dayKm(lines), trip.cut)]
      .filter(Boolean).join(" - ")));
    box.appendChild(head);
    const went = lines && wentLine(trip, d);
    if (went) box.appendChild(went);
    const list = elem("ul", "moments");
    const more = elem("div", "more");
    let shown = 0;
    let above = null;             // each part counts its time from zero, so each has its line
    const grow = () => {
      for (const [, t, vid, i] of moments.slice(shown, shown + MOMENTS)) {
        if (ids.length > 1 && vid !== above) {
          list.appendChild(elem("li", "part", say("Part {n}", { n: trip.videos[vid].part || ids.indexOf(vid) + 1 })));
        }
        above = vid;
        const li = elem("li");
        const name = elem("button", "link", places.get(trip)[i].name);
        name.type = "button";
        name.disabled = !map;
        name.addEventListener("click", () => {
          const p = places.get(trip)[i];
          aim = null;
          pullSheet(false);
          if (!map.getBounds().contains([p.lng, p.lat])) map.easeTo({ center: [p.lng, p.lat] });
          openPlace(i, [vid, t]);
        });
        li.append(videoLink(videos[vid], t, "at", fmtTs(t)),
          playButton(videos[vid], t, name.textContent), name);
        list.appendChild(li);
      }
      shown += MOMENTS;
      showMore(more, moments.length - shown, 20, () => { grow(); });
    };
    if (moments.length) {
      grow();
      box.append(list, more);
    }
    return box;
  }
})();
