// The "On the route" pane of the Words page: one trip's day lines with a dot wherever the
// searched word was said. Placing and grouping are in wordlib.js, the map in trips.js.
"use strict";

const DOT_GAP = 12;       // px between two dots of the 420 px map; closer ones are one dot
const NAME_KM = 2;        // a dot is called by the nearest place within this many km
const SPOTS = 5;          // places listed at once
const MOMENTS = 20;       // moments of one place listed at once

// -> {hide(), show(counts, rows, load)}. counts: [[video id, n], ...] after the filters;
// rows: the moments, or null when they are many and load(trip) fetches them on a press.
// said(row) makes the text of a moment.
function mountRoute(box, { trips, videos, said }) {
  const routed = trips.filter((t) => t.days);
  const markers = new Map();    // trip -> its places, for the names
  let search = null;            // {counts, rows, load}; a newer search replaces it
  let picked = null;

  function hide() {
    search = null;
    box.hidden = true;
  }

  const hitsOn = (trip) => search.counts.reduce((sum, [vid, n]) =>
    sum + (trip.videos[vid] ? n : 0), 0);

  async function show(counts, rows, load, prefer) {
    search = { counts, rows, load };
    const hit = routed.filter((t) => hitsOn(t) > 0);
    box.hidden = !hit.length;
    if (!hit.length) return;
    picked = hit.find((t) => t.slug === prefer) || (hit.includes(picked) ? picked
      : hit.reduce((a, b) => (hitsOn(b) > hitsOn(a) ? b : a)));
    await draw(hit);
  }

  async function draw(hit) {
    const mine = search, trip = picked;
    if (mine.rows && !markers.has(trip)) {
      markers.set(trip, await loadData(`geo/${trip.slug}/markers.json`, []));
      if (search !== mine || picked !== trip) return;    // a newer search or press
    }
    const total = mine.counts.reduce((sum, [, n]) => sum + n, 0);
    const during = mine.counts.reduce((sum, [vid, n]) =>
      sum + (routed.some((t) => t.videos[vid]) ? n : 0), 0);
    box.textContent = "";
    const head = elem("div", "side-head");
    head.append(elem("h2", "", say("On the route")),
      elem("span", "hint", say("{n} of {all} said during a trip on the map", { n: during, all: total })));
    box.appendChild(head);
    if (hit.length > 1) box.appendChild(tripPills(hit));
    const map = miniMap({ width: 420, height: 300, bbox: trip.bbox, land: trip.land,
      trips: [trip], label: say("the route of {trip}", { trip: trip.title }) });
    box.appendChild(map.svg);
    const fan = fanLine(trip);
    if (fan) box.append(fan);
    if (!mine.rows) {
      box.appendChild(loadButton(mine, trip, hit));
      return;
    }
    const onTrip = mine.rows.filter((row) => trip.videos[row.vid]);
    const placed = placeRows(trip, onTrip);
    const spots = groupSpots(placed, map.project, DOT_GAP);
    if (spots.length) {
      box.appendChild(elem("p", "hint", say("A dot is placed by the time it was said, between the places known for that stream; a long stop can shift it. Bigger = said more often there. Press one for its moments.")));
      listSpots(trip, spots, map.svg);
    }
    if (placed.length < onTrip.length) {
      box.appendChild(elem("p", "hint route-unplaced", say(spots.length ? "{n} more said on this trip in streams whose way is not known."
        : "{n} said on this trip in streams whose way is not known.", { n: onTrip.length - placed.length })));
    }
  }

  function tripPills(hit) {
    const pills = elem("div", "pills");
    for (const t of hit) {
      const b = elem("button", "pill", `${t.title} - ${fmtN(hitsOn(t))}`);
      b.type = "button";
      b.dataset.trip = t.slug;
      b.setAttribute("aria-pressed", String(t === picked));
      b.addEventListener("click", async () => {
        picked = t;
        await draw(hit);
        const again = [...box.querySelectorAll(".pill")].find((p) => p.dataset.trip === t.slug);
        if (again) again.focus();
      });
      pills.appendChild(b);
    }
    return pills;
  }

  // A very common word: its moments are megabytes, so they come only when asked for.
  function loadButton(mine, trip, hit) {
    const b = elem("button", "", say("Place the {moments} of this trip", { moments: plural(hitsOn(trip), "moment") }));
    b.type = "button";
    b.addEventListener("click", async () => {
      b.disabled = true;
      b.textContent = say("loading...");
      try {
        const rows = await mine.load(trip);
        if (search !== mine || picked !== trip) return;
        search = { ...mine, rows };
        await draw(hit);
        search = { ...search, rows: null };              // another trip loads its own
      } catch (e) {
        b.textContent = say("Not loaded: {what}", { what: e.message });
      }
    });
    return b;
  }

  function nameOf(trip, spot) {
    let best = null, km = NAME_KM;
    for (const p of markers.get(trip) || []) {
      if (/^day *[0-9]+$/i.test(p.name)) continue;       // where the next day starts names nothing
      const d = hav([p.lng, p.lat], spot.at);
      if (p.name && d < km) [best, km] = [p, d];
    }
    return best ? best.name : guessed(trip, spot.day) ? say("on the way") : say("km {n}", { n: Math.round(spot.km) });
  }

  // One line per spot, most often first; a dot opens its line and a line lights its dot.
  function listSpots(trip, spots, svg) {
    const list = elem("div", "spots");
    const rest = elem("div", "more");
    const dots = spots.map((spot, i) => {
      const dot = svgElem("circle", { cx: spot.x.toFixed(1), cy: spot.y.toFixed(1), class: "dot",
        r: Math.min(8, 4 + Math.log2(spot.rows.length)).toFixed(1) });
      dot.appendChild(svgElem("title")).textContent =
        `${onDay(nameOf(trip, spot), spot.day)}: ${plural(spot.rows.length, "time")}`;
      dot.addEventListener("click", () => {
        while (list.children.length <= i) grow();
        const line = list.children[i];
        line.open = !line.open;
        line.scrollIntoView({ block: "nearest" });
      });
      svg.appendChild(dot);
      return dot;
    });
    function grow() {
      const from = list.children.length;
      spots.slice(from, from + SPOTS).forEach((spot, k) =>
        list.appendChild(spotLine(trip, spot, dots[from + k])));
      showMore(rest, spots.length - list.children.length, SPOTS, grow);
    }
    grow();
    box.append(list, rest);
  }

  function spotLine(trip, spot, dot) {
    const line = elem("details");
    const sum = elem("summary");
    sum.append(elem("b", "", fmtN(spot.rows.length)), " ", nameOf(trip, spot), " ",
      elem("span", "hint", say("day {n}", { n: spot.day })));
    line.appendChild(sum);
    line.addEventListener("toggle", () => {
      dot.classList.toggle("on", line.open);
      if (!line.open || line.children.length > 1) return;
      const list = elem("ol", "moments");
      const rest = elem("div", "more");
      const rows = [...spot.rows].sort((a, b) => a.vid - b.vid || a.t - b.t);
      function grow() {
        const from = list.children.length;
        for (const row of rows.slice(from, from + MOMENTS)) {
          const li = elem("li");
          const v = videos[row.vid];
          li.append(videoLink(v, row.t, "at", fmtTs(row.t)),
            playButton(v, row.t, nameOf(trip, spot)), said(row));
          list.appendChild(li);
        }
        showMore(rest, rows.length - list.children.length, MOMENTS, grow);
      }
      grow();
      const map = elem("a", "", say("on the map"));
      map.href = `map.html?${new URLSearchParams({ c: trip.slug, d: spot.day })}`;
      line.append(list, rest, map);
    });
    return line;
  }

  return { hide, show };
}
