"use strict";
// site/marker.js: circles around the towns, cut with each other and with the outline of the country (D-286).
const test = require("node:test");
const assert = require("node:assert/strict");
const M = require("../../site/marker.js");

const KM = 111.2;
const areaOf = (ring) => {
  const k = Math.cos(ring[0][1] * Math.PI / 180) * KM * KM;
  return Math.abs(ring.reduce((sum, [x, y], i) => { const [a, b] = ring[(i + 1) % ring.length]; return sum + x * b - a * y; }, 0)) / 2 * k;
};
const landOf = (found) => found.features.flatMap((f) => f.geometry.coordinates).reduce((sum, [outer, ...holes]) => sum + areaOf(outer) - holes.reduce((a, h) => a + areaOf(h), 0), 0);
const square = (w, s, e, n) => [[w, s], [e, s], [e, n], [w, n], [w, s]];
const shapes = (...polygons) => ({ features: [{ properties: { c: "NO" }, geometry: { type: "MultiPolygon", coordinates: polygons } }] });
const near = (a, b, share) => assert.ok(Math.abs(a - b) <= share * b, `${a} is not ${b}`);

test("a circle far from every border is a whole circle", () => {
  near(landOf(M.mountMarker(shapes([square(-5, -5, 5, 5)]))({ NO: [[0, 0]] }, 60)), Math.PI * 3600, 0.01);
});

test("two circles that touch each other are painted once, with no gap between", () => {
  const paint = M.mountMarker(shapes([square(-5, -5, 5, 5)]));
  const d = 60 / KM, half = Math.acos(0.5), both = 2 * Math.PI * 3600 - 2 * 3600 * (half - Math.sin(half) * Math.cos(half));
  near(landOf(paint({ NO: [[0, 0], [d, 0]] }, 60)), both, 0.01);
});

test("only land is painted: the coast, a lake, and nothing of a country that is not there", () => {
  near(landOf(M.mountMarker(shapes([square(0, -5, 5, 5)]))({ NO: [[0, 0]] }, 60)), Math.PI * 1800, 0.01);
  near(landOf(M.mountMarker(shapes([square(-5, -5, 5, 5), square(-0.1, -0.1, 0.1, 0.1)]))({ NO: [[0, 0]] }, 60)), Math.PI * 3600 - (0.2 * KM) ** 2, 0.01);
  near(landOf(M.mountMarker(shapes([square(0, -5, 5, 5)]))({ NO: [[-0.02, 0]] }, 1)), Math.PI, 0.01);      // a town at the river
  assert.deepEqual(M.mountMarker(shapes([square(0, 0, 1, 1)]))({ SE: [[0, 0]], NO: [[40, 40]] }, 60).features, []);
});

test("in the far north a circle stays a circle", () => {
  const ring = M.cellOf([20, 70], [], 60), xs = ring.map((p) => p[0]), ys = ring.map((p) => p[1]);
  near((Math.max(...xs) - Math.min(...xs)) * Math.cos(70 * Math.PI / 180) * KM, 120, 0.01);
  near((Math.max(...ys) - Math.min(...ys)) * KM, 120, 0.01);
});

test("more points of a country are painted anew, the same ones are kept", () => {
  const paint = M.mountMarker(shapes([square(-5, -5, 5, 5)]));
  const one = paint({ NO: [[0, 0]] }, 1).features[0].geometry.coordinates;
  assert.equal(paint({ NO: [[0, 0]] }, 1).features[0].geometry.coordinates, one);
  assert.equal(paint({ NO: [[0, 0], [2, 2]] }, 1).features[0].geometry.coordinates.length, 2);
  assert.notEqual(paint({ NO: [[0, 0]] }, 60).features[0].geometry.coordinates, one);
});
