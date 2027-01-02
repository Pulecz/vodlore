// "Travelled by" on the map of the countries (D-287): each flight as a bow from town to town, and for the train, the bus,
// the boat and so on a sign at the town where the streamer was on one. Loaded with the first press on a switch. A press on
// a bow or a sign lists the streams, each with the second where it is said.
"use strict";

const BOW_STEPS = 64, RIDES_LISTED = 40;

// The shortest way over the globe between two [lon, lat], in short pieces; over the date line it goes on counting.
function bowOf([lon1, lat1], [lon2, lat2]) {
  const rad = Math.PI / 180, out = [];
  const at = (lon, lat) => [Math.cos(lat * rad) * Math.cos(lon * rad), Math.cos(lat * rad) * Math.sin(lon * rad), Math.sin(lat * rad)];
  const a = at(lon1, lat1), b = at(lon2, lat2), w = Math.acos(Math.max(-1, Math.min(1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2])));
  if (w < 1e-6) return [[lon1, lat1], [lon2, lat2]];
  for (let i = 0; i <= BOW_STEPS; i++) {
    const k = i / BOW_STEPS, [x, y, z] = a.map((v, j) => (Math.sin((1 - k) * w) * v + Math.sin(k * w) * b[j]) / Math.sin(w));
    let lon = Math.atan2(y, x) / rad;
    if (out.length) while (Math.abs(lon - out[out.length - 1][0]) > 180) lon += lon < out[out.length - 1][0] ? 360 : -360;
    out.push([lon, Math.atan2(z, Math.hypot(x, y)) / rad]);
  }
  return out;
}

// A round sign with the icon of a kind, as the map wants it.
async function rideSign(kind, fill, ink, edge) {
  const c = document.createElement("canvas"), g = c.getContext("2d"), img = new Image(), icon = iconed(elem("span"), kind).querySelector("svg").cloneNode(true);
  c.width = c.height = 48;
  Object.assign(g, { fillStyle: fill, strokeStyle: edge, lineWidth: 3 });
  g.beginPath();
  g.arc(24, 24, 21, 0, 7);
  g.fill();
  g.stroke();
  icon.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  icon.setAttribute("width", "28");
  icon.setAttribute("height", "28");
  for (const [k, v] of Object.entries({ color: ink, fill: "none", stroke: ink, "stroke-width": "2", "stroke-linecap": "round", "stroke-linejoin": "round" })) icon.setAttribute(k, v);
  img.src = `data:image/svg+xml,${encodeURIComponent(new XMLSerializer().serializeToString(icon))}`;
  await img.decode();
  g.drawImage(img, 10, 10, 28, 28);
  return g.getImageData(0, 0, 48, 48);
}

// `data`: travel.json, `shows(day)`: whether the chosen year and the journey have that day. -> what countries.js asks.
function mountTravel({ data, videos, css, photo, shows }) {
  const spot = (n) => data.spots[n], at = ([, lon, lat]) => [lon, lat], collect = (features) => ({ type: "FeatureCollection", features });
  const on = new Set(), rows = (kind) => data[kind].filter((r) => videos[r[kind === "plane" ? 2 : 1]] && shows(videos[r[kind === "plane" ? 2 : 1]].date || ""));
  const groups = (kind) => {                  // the rows of one bow or one sign, by what it is called on the map
    const out = new Map();
    for (const r of rows(kind)) {
      const key = kind === "plane" ? [r[0], r[1]].sort((a, b) => a - b).join("-") : String(r[0]);
      out.set(key, [...(out.get(key) || []), r]);
    }
    return out;
  };
  const GROUND = Object.keys(RIDE_NAMES).filter((k) => k !== "plane" && data[k].length);

  // The layers go under the names, above the dots; a new style has forgotten them.
  async function add(map) {
    const bow = css(photo() ? "--bow-space" : "--bow"), edge = css(photo() ? "--space" : "--panel"), signs = {};
    for (const kind of GROUND) signs[kind] = await rideSign(kind, css("--accent"), css("--panel"), edge);
    if (map.getSource("bows") || !map.getSource("countries")) return;             // another style came meanwhile, or this was asked twice
    const names = map.getLayer("town-name") ? "town-name" : undefined;
    map.addSource("bows", { type: "geojson", data: collect([]) });
    map.addLayer({ id: "bow-edge", type: "line", source: "bows", layout: { "line-cap": "round" }, paint: { "line-color": edge, "line-opacity": 0.55, "line-width": ["interpolate", ["linear"], ["get", "n"], 1, 3, 6, 6.5] } }, names);
    map.addLayer({ id: "bow", type: "line", source: "bows", layout: { "line-cap": "round" }, paint: { "line-color": bow, "line-width": ["interpolate", ["linear"], ["get", "n"], 1, 1.3, 6, 4.5] } }, names);
    GROUND.forEach((kind, i) => {
      const turn = 2 * Math.PI * i / GROUND.length;                     // several at one town stand around it
      if (!map.hasImage(`ride-${kind}`)) map.addImage(`ride-${kind}`, signs[kind], { pixelRatio: 2 });
      map.addSource(`ride-${kind}`, { type: "geojson", data: collect([]) });
      map.addLayer({ id: `ride-${kind}`, type: "symbol", source: `ride-${kind}`, layout: { "icon-image": `ride-${kind}`, "icon-padding": 0, "symbol-sort-key": ["-", ["get", "n"]],
        "icon-offset": [Math.round(20 * Math.cos(turn)), Math.round(20 * Math.sin(turn))], "icon-size": ["interpolate", ["linear"], ["zoom"], 1, 0.7, 5, 1] } });
    });
  }

  async function draw(map) {
    if (!map.getSource("bows")) await add(map);
    if (!map.getSource("bows")) return;
    map.getSource("bows").setData(collect(on.has("plane") ? [...groups("plane")].map(([key, l]) => (
      { type: "Feature", properties: { key, n: l.length }, geometry: { type: "LineString", coordinates: bowOf(at(spot(l[0][0])), at(spot(l[0][1]))) } })) : []));
    for (const kind of GROUND) {
      map.getSource(`ride-${kind}`).setData(collect(on.has(kind) ? [...groups(kind)].map(([key, l]) => (
        { type: "Feature", properties: { key, n: l.length }, geometry: { type: "Point", coordinates: at(spot(l[0][0])) } })) : []));
    }
  }

  const kindOf = (layer) => (layer === "bow" ? "plane" : layer.startsWith("ride-") ? layer.slice(5) : null);
  const head = (kind, l) => (kind === "plane" ? say("{a} and {b}", { a: spot(l[0][0])[0], b: spot(l[0][1])[0] }) : spot(l[0][0])[0]);

  function tip({ layer, properties }) {
    const kind = kindOf(layer.id), l = kind && groups(kind).get(properties.key);
    return l ? [head(kind, l), kind === "plane" ? `${plural(l.length, "flight")}, ${say(l.length > 1 ? "{n} km each" : "{n} km", { n: fmtN(l[0][4]) })}` : `${say(RIDE_NAMES[kind])}: ${plural(l.length, "stream")}`] : null;
  }

  function card({ layer, properties }) {
    const kind = kindOf(layer.id), l = kind && groups(kind).get(properties.key);
    if (!l) return null;
    const box = elem("div", "place"), top = elem("div", "country-head"), list = elem("ul", "town-streams"), [, more] = tip({ layer, properties });
    top.append(elem("span", "place-name", head(kind, l)), elem("span", "side-meta", more));
    const sorted = [...l].sort((a, b) => (videos[b[kind === "plane" ? 2 : 1]].date || "").localeCompare(videos[a[kind === "plane" ? 2 : 1]].date || ""));
    for (const r of sorted.slice(0, RIDES_LISTED)) {
      const [id, t, text] = kind === "plane" ? [r[2], r[3], r[5] || say("{a} to {b}", { a: spot(r[0])[0], b: spot(r[1])[0] })] : [r[1], r[2], r[3] || say("{a} to {b}", { a: spot(r[4])[0], b: spot(r[0])[0] })];
      const li = elem("li");
      li.append(videoLink(videos[id], t, "", text), elem("span", "side-meta", videos[id].date || ""));
      list.append(li);
    }
    box.append(top, list);
    return box;
  }

  return { draw, tip, card, on, count: (kind) => rows(kind).length, km: () => rows("plane").reduce((sum, r) => sum + r[4], 0),
    layers: (map) => ["bow", ...GROUND.map((k) => `ride-${k}`)].filter((id) => map.getLayer(id)) };
}

if (typeof module !== "undefined") module.exports = { bowOf };
