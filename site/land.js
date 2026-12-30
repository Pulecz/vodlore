// The world as shapes in an SVG, for the map of a year and for the game: Equal Earth, on which every
// country has its true size.
"use strict";

const WORLD = { w: 960, h: 440 };                  // the map's units
const FLAT = WORLD.w / 2 / equalEarth([180, 0])[0], FLAT_TOP = equalEarth([0, 84])[1];
const onFlat = (point) => { const [x, y] = equalEarth(point); return [WORLD.w / 2 + x * FLAT, (FLAT_TOP - y) * FLAT]; };
const offFlat = ([x, y]) => fromEqualEarth([(x - WORLD.w / 2) / FLAT, FLAT_TOP - y / FLAT]);      // null beside the globe

// {code: {d, box of its largest part, that part as a ring, size, name, rings, shapes as GeoJSON has them, middle}}, read
// once. Points closer than a pixel are left out of `d`. A country may have several shapes in the file: far islands
// have one of their own.
let landRead = null;
function landShapes() {
  landRead = landRead || loadData("countries.geojson").then((geo) => {
    const out = new Map();
    for (const f of geo.features) {
      let { d, box, ring: largest, size, rings, shapes } = out.get(f.properties.c) || { d: "", box: null, ring: null, size: -1, rings: [], shapes: [] };
      shapes.push(...f.geometry.coordinates);
      for (const ring of f.geometry.coordinates.flat()) {
        let [px, py] = [Infinity, Infinity], line = "";
        const own = [Infinity, Infinity, -Infinity, -Infinity];
        for (const point of ring) {
          const [x, y] = onFlat(point);
          [own[0], own[1], own[2], own[3]] = [Math.min(own[0], x), Math.min(own[1], y), Math.max(own[2], x), Math.max(own[3], y)];
          if (Math.abs(x - px) + Math.abs(y - py) < 0.4) continue;
          line += `${line ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`;
          [px, py] = [x, y];
        }
        d += `${line}Z`;
        rings.push(ring);
        const area = (own[2] - own[0]) * (own[3] - own[1]);
        if (area > size) [box, largest, size] = [own, ring, area];
      }
      let middle = null;
      out.set(f.properties.c, { d, box, ring: largest, size, name: f.properties.n, rings, shapes, get middle() { return middle = middle || insideOf(largest); } });
    }
    return out;
  }).catch((e) => {
    landRead = null;
    throw e;
  });
  return landRead;
}

const landBorders = (land) => sharedEdges([...land.values()].flatMap(({ rings }) => rings));
