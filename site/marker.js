// "Really seen" on the map of the countries (D-286): the world is black and white, and the streamer is a marker that
// paints around every town and along every way over land. Loaded with the first press on it. The numbers come from the
// export (marker.json), which paints the same circles; here they are made into shapes, for a year and for the journey too.
"use strict";

const CIRCLE = 48;            // corners of one
const DEGREE_KM = 111.2;
const THIN = 1;               // km, the pedantic marker

// What of a shape (a ring of [lon, lat]) lies on the near side of a line: a x + b y <= c.
function cutRing(ring, a, b, c) {
  const out = [];
  let [x0, y0] = ring[ring.length - 1] || [], before = a * x0 + b * y0 - c;
  for (const [x, y] of ring) {
    const side = a * x + b * y - c;
    if ((side <= 0) !== (before <= 0)) {
      const k = before / (before - side);
      out.push([x0 + (x - x0) * k, y0 + (y - y0) * k]);
    }
    if (side <= 0) out.push([x, y]);
    [x0, y0, before] = [x, y, side];
  }
  return out;
}

const boxOf = (ring) => ring.reduce((b, [x, y]) => [Math.min(b[0], x), Math.min(b[1], y), Math.max(b[2], x), Math.max(b[3], y)], [Infinity, Infinity, -Infinity, -Infinity]);
const apart = (a, b) => a[0] > b[2] || b[0] > a[2] || a[1] > b[3] || b[1] > a[3];

// The part of a circle that is nearer to its own point than to any other, so that nothing is painted twice. The line half
// way between two points is the same one seen from both, and no gap stays open.
function cellOf([x, y], points, km) {
  const high = km / DEGREE_KM, wide = high / Math.cos(y * Math.PI / 180);
  let ring = Array.from({ length: CIRCLE }, (_, i) => [x + wide * Math.cos(2 * Math.PI * i / CIRCLE), y + high * Math.sin(2 * Math.PI * i / CIRCLE)]);
  for (const [px, py] of points) {
    const dy = py - y, k = Math.cos((py + y) * Math.PI / 360) ** 2, dx = (px - x) * k;
    if ((!dx && !dy) || Math.abs(dy) > 2 * high || Math.abs(px - x) > 2 * wide) continue;
    ring = cutRing(ring, dx, dy, dx * (px + x) / 2 + dy * (py + y) / 2);
    if (ring.length < 3) return [];
  }
  return ring;
}

// The cell of a circle cut with the outline of its country: every ring of it by every side of the cell, which has no dents.
function onLand(cell, polygons) {
  const out = [], around = boxOf(cell);
  const cut = (ring, box) => {
    if (apart(box, around)) return [];
    let left = ring;
    for (const [a, b, c] of [[-1, 0, -around[0]], [1, 0, around[2]], [0, -1, -around[1]], [0, 1, around[3]]]) if (left.length) left = cutRing(left, a, b, c);
    for (let i = 0; i < cell.length && left.length; i++) {
      const [x0, y0] = cell[i], [x1, y1] = cell[(i + 1) % cell.length];
      left = cutRing(left, y1 - y0, x0 - x1, (y1 - y0) * x0 + (x0 - x1) * y0);
    }
    return left.length > 2 ? [...left, left[0]] : [];
  };
  for (const rings of polygons) {
    const [outer, ...holes] = rings.map(([ring, box]) => cut(ring, box));
    if (outer.length) out.push([outer, ...holes.filter((h) => h.length)]);
  }
  return out;
}

// `shapes`: countries.geojson. -> paint({code: [[lon, lat], ...]}, km): the painted land as GeoJSON. A country whose points
// are the same as before is not made again, because the journey asks some times a second.
function mountMarker(shapes) {
  const land = new Map(), made = new Map();
  for (const f of shapes.features) {
    if (!f.properties.c) continue;
    const all = land.get(f.properties.c) || [];
    land.set(f.properties.c, all);
    for (const polygon of f.geometry.coordinates) all.push(polygon.map((ring) => [ring, boxOf(ring)]));
  }
  // The outline is coarser than the thin marker, so a town at a river can lie in the water: then all around it is painted.
  const inked = (p, some, km, polygons) => {
    const cell = cellOf(p, some, km), dry = cell.length && polygons ? onLand(cell, polygons) : [];
    return dry.length || !polygons || !cell.length || km > THIN ? dry : [[[...cell, cell[0]]]];
  };
  return (points, km) => {
    const features = [];
    for (const [code, some] of Object.entries(points)) {
      const key = `${km} ${some.length} ${some[0]} ${some[some.length - 1]}`;
      if (made.get(code)?.key !== key) {
        made.set(code, { key, polygons: some.flatMap((p) => inked(p, some, km, land.get(code))) });
      }
      const { polygons } = made.get(code);
      if (polygons.length) features.push({ type: "Feature", properties: { c: code }, geometry: { type: "MultiPolygon", coordinates: polygons } });
    }
    return { type: "FeatureCollection", features };
  };
}

if (typeof module !== "undefined") module.exports = { cutRing, cellOf, onLand, mountMarker };
