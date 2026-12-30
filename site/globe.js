// The earth as a picture, drawn by the map library (vendor/): the tile files for the map page, and for the
// game (D-204) the globe that is asked and the flat map of its result. Everything comes from this host: tiles
// are PMTiles files under data/tiles/, read in byte ranges.
"use strict";

const VENDOR = new URL("vendor/", location.href).href;
const DATA = new URL("data/", location.href).href;

// The address of a tile file for the map library, which then finds it here. A file is read through the
// page's queue. The library's own source asks at once and knows no waiting; what it checks is checked here too.
let tileFiles = null, QueuedTiles = null;
function tileFile(name) {
  QueuedTiles = QueuedTiles || class extends pmtiles.FetchSource {
    async getBytes(from, length, signal, etag) {
      const other = () => {                                    // the file was changed under the page: the library asks again
        this.mustReload = true;
        return new pmtiles.EtagMismatch(`${this.url.split("/").pop()} is another file now`);
      };
      const ask = (cache) => askData(this.url, { signal, headers: { range: `bytes=${from}-${from + length - 1}` }, cache,
        accept: (a) => {
          if (a.status === 200 && !(Number(a.headers.get("Content-Length") || NaN) <= length)) {
            // a browser that keeps pieces asks "only if it is still this file", and gets all of a new one
            throw etag && !this.mustReload ? other() : new Error("the web server sends whole files only, no ranges");
          }
          if (!a.ok && a.status !== 416) throw new Error(`${this.url.split("/").pop()}: ${a.status}`);
        } });
      const usual = this.mustReload ? "reload" : this.chromeWindowsNoCache ? "no-store" : "default";
      const r = await ask(usual).catch((e) => {
        if (!(e instanceof TypeError) || !etag || usual === "reload") throw e;
        return ask("reload");                                  // a server can break off when its own copy is of the old file
      });
      let tag = r.headers.get("Etag");
      if (tag && tag.startsWith("W/")) tag = null;
      if (r.status === 416 || (etag && tag !== etag)) throw other();
      return { data: await r.arrayBuffer(), etag: tag || undefined, cacheControl: r.headers.get("Cache-Control") || undefined,
        expires: r.headers.get("Expires") || undefined };
    }
  };
  if (!tileFiles) {
    tileFiles = new pmtiles.Protocol();
    maplibregl.addProtocol("pmtiles", tileFiles.tile);
  }
  const url = `${DATA}tiles/${name}`;
  if (!tileFiles.get(url)) tileFiles.add(new pmtiles.PMTiles(new QueuedTiles(url)));
  return `pmtiles://${url}`;
}

// The map library, 1.1 MB, for a page that can do without it. False where it cannot draw: no WebGL, or a file is missing.
async function mapLibrary() {
  if (!document.createElement("canvas").getContext("webgl2")) return false;
  try {
    const css = elem("link"), there = new Promise((done, failed) => { css.onload = done; css.onerror = failed; });
    css.rel = "stylesheet";
    css.href = "vendor/maplibre-gl.css";
    document.head.querySelector("link[rel=stylesheet]").before(css);           // ours goes over it
    await Promise.all([there, loadLater("vendor/maplibre-gl.js"), loadLater("vendor/pmtiles.js")]);
    return true;
  } catch (e) {
    console.warn(e);
    return false;
  }
}

// --- the game ------------------------------------------------------------------------------------

const RAD = Math.PI / 180;
const START = [12, 30];         // the middle of the first view
const NEAREST = 1.2;            // degrees around a pin that is right at the place
const CLOSEST = 5.6;            // the answer goes no nearer: the picture has nothing more to show
const lonOf = (x) => ((x + 540) % 360) - 180;

// The earth as a picture with the borders of the countries, in `host`; null where the browser cannot draw it.
function pictureMap(host, meta, land, options) {
  const css = (name) => getComputedStyle(host).getPropertyValue(name).trim();
  const empty = { type: "geojson", data: { type: "FeatureCollection", features: [] } };
  const white = css("--on-space"), dot = { "circle-stroke-color": white, "circle-stroke-width": 2.4 };
  const style = { version: 8, projection: { type: options.flat ? "mercator" : "globe" },
    ...(options.flat ? {} : { sky: { "atmosphere-blend": 1 } }),
    sources: { photo: { type: "raster", url: tileFile(meta.satellite_tiles), tileSize: 512 },
      borders: { type: "geojson", data: { type: "MultiLineString", coordinates: landBorders(land) } }, right: empty, ways: empty, ends: empty },
    layers: [
      { id: "space", type: "background", paint: { "background-color": css("--space") } },
      { id: "photo", type: "raster", source: "photo", paint: { "raster-fade-duration": 0 } },
      { id: "borders", type: "line", source: "borders", paint: { "line-color": white, "line-opacity": 0.4, "line-width": 1 } },
      { id: "right", type: "fill", source: "right", paint: { "fill-color": css("--good"), "fill-opacity": 0.45 } },
      { id: "right-edge", type: "line", source: "right", paint: { "line-color": css("--good"), "line-width": 2 } },
      { id: "ways", type: "line", source: "ways", layout: { "line-cap": "round" },
        paint: { "line-color": white, "line-width": options.flat ? 2 : 2.6, "line-dasharray": [1.6, 1.6] } },
      { id: "pins", type: "circle", source: "ends", filter: ["==", ["get", "is"], "pin"],
        paint: { "circle-radius": options.flat ? 5 : 9, "circle-color": css("--accent"), ...dot } },
      { id: "places", type: "circle", source: "ends", filter: ["==", ["get", "is"], "place"],
        paint: { "circle-radius": options.flat ? 3 : 11, "circle-color": css("--trip"), ...dot } },
    ] };
  let m;
  try {
    m = new maplibregl.Map({ container: host, style, attributionControl: false, fadeDuration: 0, keyboard: false, dragRotate: false, pitchWithRotate: false,
      touchPitch: false, maxZoom: 9, ...options.map });
  } catch (e) {
    console.warn(e);
    return null;
  }
  m.touchZoomRotate.disableRotation();
  m.getCanvas().tabIndex = -1;                           // the box around it has the keyboard
  m.getCanvas().setAttribute("aria-hidden", "true");
  host.map = m;                                          // the page's own tests look at it here
  new ResizeObserver(() => {
    const c = m.getCanvas();
    if (Math.abs(c.clientHeight - host.clientHeight) > 1 || Math.abs(c.clientWidth - host.clientWidth) > 1) m.resize();
  }).observe(host);
  const ready = new Promise((done) => { m.once("style.load", done); });
  const point = (is, at) => ({ type: "Feature", properties: { is }, geometry: { type: "Point", coordinates: at } });
  return { m,
    // `pairs`: [{pin, place, to}], `to` where the way ends
    async put(pairs, code = null) {
      await ready;
      m.getSource("ends").setData({ type: "FeatureCollection", features: pairs.flatMap(({ pin, place }) => [pin && point("pin", pin), place && point("place", place)].filter(Boolean)) });
      m.getSource("ways").setData({ type: "MultiLineString", coordinates: pairs.filter(({ to }) => to).map(({ pin, to }) => greatCircle(pin, to)) });
      m.getSource("right").setData({ type: "MultiPolygon", coordinates: code ? land.get(code).shapes : [] });
    } };
}

// The globe of the game: a tap or Enter sets the pin, and it shows the answer. `chosen(point)` says whether the
// pin may stand there, `room()` how much of the box at each side lies under something. {fresh, tell, enter, gone}
function gameGlobe(host, meta, land, { chosen, room }) {
  const map = pictureMap(host, meta, land, { map: { center: START, zoom: 1, minZoom: 0 } });
  if (!map) return null;
  const { m } = map, cross = elem("span", "cross"), reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let view = null;                                       // what the camera looks at, until somebody moves it
  cross.setAttribute("aria-hidden", "true");
  host.append(cross);

  // How far the camera is and how large the globe is under it: at zoom 0 the earth is 512 units around.
  const far = () => 1.5 * host.clientHeight;
  const zoomOf = (radius, lat) => Math.log2(2 * Math.PI * radius * Math.cos(lat * RAD) / 512);
  function free() {
    const pad = { top: 0, left: 0, right: 0, bottom: 0, ...room() };
    return { pad, half: Math.max(60, Math.min(host.clientWidth - pad.left - pad.right, host.clientHeight - pad.top - pad.bottom) / 2) };
  }

  // The zoom at which `degrees` around the middle fill the free room; the whole globe where they are too many.
  function zoomTo(degrees, lat, half) {
    const seen = half * 0.92, d = far(), whole = zoomOf((seen * seen + Math.sqrt(seen ** 4 + d * d * seen * seen)) / d, lat);
    if (degrees > 60) return whole;
    const part = half * 0.72, a = degrees * RAD, down = d * Math.sin(a) - part * (1 - Math.cos(a));
    return down <= 0 ? CLOSEST : Math.max(whole, Math.min(CLOSEST, zoomOf(part * d / down, lat)));
  }

  function look(to, slowly) {
    const { pad, half } = free();
    view = to;
    cross.style.left = `${(pad.left + host.clientWidth - pad.right) / 2}px`;
    cross.style.top = `${(pad.top + host.clientHeight - pad.bottom) / 2}px`;
    const camera = { center: to.at, zoom: zoomTo(to.degrees, to.at[1], half), padding: pad };
    if (slowly && !reduced.matches) m.easeTo({ ...camera, duration: 900 });
    else m.jumpTo(camera);
  }

  function set(point) {
    if (chosen(point)) map.put([{ pin: point }]);
  }

  m.on("click", (e) => {
    const p = m.project(e.lngLat);                       // beside the globe it gives the nearest point of it
    if (Math.hypot(p.x - e.point.x, p.y - e.point.y) < 4) set([lonOf(e.lngLat.lng), e.lngLat.lat]);
  });
  for (const e of ["dragstart", "wheel", "zoomstart"]) m.on(e, (x) => { if (x.originalEvent) view = null; });
  m.on("resize", () => { if (view) look(view, false); });
  const bar = elem("div", "zoom-bar");
  for (const [sign, label, by] of [["+", "Zoom in", 1], ["\u2212", "Zoom out", -1]]) {
    const b = elem("button", "", sign);
    b.type = "button";
    b.title = say(label);
    b.setAttribute("aria-label", say(label));
    b.addEventListener("click", () => { view = null; m.zoomTo(m.getZoom() + by, { duration: reduced.matches ? 0 : 250 }); });
    bar.append(b);
  }
  host.append(bar);
  look({ at: START, degrees: 180 }, false);
  map.put([]);

  return {
    fresh() {
      map.put([]);
      const c = m.getCenter();
      look({ at: view && view.degrees > 90 ? START : [c.lng, Math.max(-20, Math.min(START[1], c.lat))], degrees: 180 }, true);
    },
    turn(x, y) {
      view = null;
      m.panBy([x, y], { animate: false });
    },
    middle() {
      const c = m.getCenter();
      return [lonOf(c.lng), c.lat];
    },
    set,
    // The country, the place in it where that is known, and the way to it.
    // `near`: only the way matters, not all of the country.
    tell(code, pin, place, to, near = false) {
      map.put([{ pin, place, to }], near ? null : code);
      if (near) {
        look({ at: halfWay(pin, place), degrees: Math.max(NEAREST, hav(pin, place) / 2 / 111.2) }, true);
        return;
      }
      const { ring, middle } = land.get(code), all = [pin, ...(place ? [place] : []), ...ring.filter((_, i) => i % Math.ceil(ring.length / 60) === 0)];
      const at = halfWay(pin, middle), degrees = Math.max(...all.map((p) => hav(at, p))) / 111.2;
      look(degrees > 75 ? { at: middle, degrees: 180 } : { at, degrees }, true);
    },
    gone() {
      m.remove();
      host.replaceChildren();
      delete host.map;
    },
  };
}

// The ten on one flat map: `rows` = [{pin, place, title}]. A press on a number shows it from near, a second one all of
// them again. `shown(n)`: which one it shows, -1 for all. {show(n)} or null.
function resultMap(host, meta, land, rows, shown) {
  const whole = () => ({ center: [11, 24], zoom: Math.log2(host.clientWidth / 512) });
  const map = pictureMap(host, meta, land, { flat: true, map: { ...whole(), minZoom: -2, renderWorldCopies: true, scrollZoom: false, dragPan: false, doubleClickZoom: false, touchZoomRotate: false } });
  if (!map) return null;
  const { m } = map, back = elem("button", "whole", say("Show the whole map")), still = matchMedia("(prefers-reduced-motion: reduce)");
  let now = -1;
  const buttons = rows.map(({ place, title }, i) => {
    const b = elem("button", "number", String(i + 1));
    b.type = "button";
    b.addEventListener("click", () => show(i === now ? -1 : i));
    const marker = new maplibregl.Marker({ element: b }).setLngLat(place).addTo(m);
    b.setAttribute("aria-label", say("number {n}: {title}", { n: i + 1, title }));      // after the library has written its own
    return { b, marker };
  });
  map.put(rows.map(({ pin, place }) => ({ pin, place, to: place })));

  // Two numbers that lie over each other move apart, so each can be read and pressed; the dot stays where the place is.
  function apart() {
    const at = rows.map(({ place }) => m.project(place)), to = at.map((p, i) => ({ x: p.x + i / 1000, y: p.y })), wide = Math.max(27, buttons[0].b.offsetWidth + 3);
    for (let round = 0; round < 200; round++) {
      let moved = false;
      for (let i = 0; i < to.length; i++) {
        for (let j = 0; j < i; j++) {
          const dx = to[i].x - to[j].x, dy = to[i].y - to[j].y, gap = Math.max(Math.abs(dx), Math.abs(dy)) || 0.01;      // as squares: across a corner two circles are apart and their boxes are not
          if (gap >= wide) continue;
          const by = (wide - gap) / 2 / gap;
          [to[i].x, to[i].y, to[j].x, to[j].y] = [to[i].x + dx * by, to[i].y + dy * by, to[j].x - dx * by, to[j].y - dy * by];
          moved = true;
        }
      }
      if (!moved) break;
    }
    buttons.forEach(({ marker }, i) => marker.setOffset([to[i].x - at[i].x, to[i].y - at[i].y]));
  }
  m.on("moveend", apart);
  m.once("load", apart);
  back.type = "button";
  back.addEventListener("click", () => show(-1));
  host.append(back);
  m.on("resize", () => { if (now < 0) m.jumpTo(whole()); });

  function show(n) {
    now = n;
    back.hidden = n < 0;
    buttons.forEach(({ b }, i) => b.setAttribute("aria-pressed", String(i === n)));
    if (n < 0) m.easeTo({ ...whole(), duration: still.matches ? 0 : 700 });
    else {
      const box = new maplibregl.LngLatBounds();
      for (const p of greatCircle(rows[n].pin, rows[n].place)) box.extend(p);
      m.fitBounds(box, { padding: 50, maxZoom: 4.5, duration: still.matches ? 0 : 900 });
    }
    shown(n);
  }
  show(-1);
  return { show };
}
