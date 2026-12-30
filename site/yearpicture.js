// "Save as a picture": one year on 1600 x 900 pixels, to post somewhere (D-154). The browser draws it
// from files of this site and hands it over as a file; nothing is sent. It leaves the site for good,
// so it holds no title and no stream whose places still wait, and nothing finer than a country.
"use strict";

const SHEET = { w: 1600, h: 900, edge: 64 };
const SHOTS = 6;             // photos in the row at the bottom
const MAP = { x: 550, y: 206, w: 986, h: 452 };

// The streams whose photos it shows, the oldest first: of each month a chosen moment, else the first in a
// new country, else its longest. Of more than six months six, from the first to the last; of fewer, a second one.
function photosOf({ months, countries, videos, o }) {
  const waits = new Set((o.later || []).map(String)), fresh = countries.filter((c) => c.fresh).map((c) => c.v);
  const of = months.map((m) => {
    const wanted = [...m.moments.filter((x) => x.start), ...m.moments].map((x) => x.v)
      .concat(fresh.filter((v) => m.ids.includes(String(v))), [...m.ids].sort((a, b) => videos[b].dur - videos[a].dur));
    return [...new Set(wanted.map(String))].filter((id) => videos[id]?.pic && !videos[id].rm && !waits.has(id));
  }).filter((ids) => ids.length);
  const out = of.length > SHOTS ? Array.from({ length: SHOTS }, (_, i) => of[Math.round(i * (of.length - 1) / (SHOTS - 1))][0]) : of.map((ids) => ids[0]);
  for (let n = 1; out.length < SHOTS && of.some((ids) => ids.length > n); n++) out.push(...of.filter((ids) => ids.length > n).map((ids) => ids[n]).slice(0, SHOTS - out.length));
  return out.sort((a, b) => videos[a].date.localeCompare(videos[b].date) || a - b);
}

// The four numbers: [number, its words, in the colour of what is new].
function numbersOf({ o, countries }) {
  const fresh = countries.filter((c) => c.fresh).length;
  return [[fmtN(o.days), say("days live")], [fmtN(Math.round(o.hours)), say("hours")],
    countries.length ? [fmtN(countries.length), fresh ? say("countries, {n} for the first time", { n: fresh }) : say("countries"), fresh > 0] : null,
    o.words ? [inWords(o.words), say("words said")] : null, [fmtN(o.streams), say("streams")]].filter(Boolean).slice(0, 4);
}

// An empty dark sheet: {c, colour, write, blob, done}. `done` takes it off the page again.
function sheet() {
  const canvas = elem("canvas"), c = canvas.getContext("2d");
  canvas.id = "year-picture";                       // it takes the dark colours, as the show does
  canvas.hidden = true;
  [canvas.width, canvas.height] = [SHEET.w, SHEET.h];
  document.body.append(canvas);
  const css = getComputedStyle(canvas), colour = (name) => css.getPropertyValue(`--${name}`).trim(), right = SHEET.w - SHEET.edge;
  c.fillStyle = colour("space");
  c.fillRect(0, 0, SHEET.w, SHEET.h);
  return { c, colour, done: () => canvas.remove(),
    // Writes `text` no wider than `most`: smaller letters first, then without its end. Returns its width.
    write: (text, x, base, { size, weight = 400, most = right - x, least = size * .6, name = "on-space", soft = 1, align = "left" }) => {
      const font = (px) => { c.font = `${weight} ${px}px ${css.fontFamily}`; };
      let px = size, all = [...text];
      for (font(px); px > least && c.measureText(text).width > most; font(px)) px -= 1;
      while (all.length > 1 && c.measureText(text).width > most) {
        all = all.slice(0, -1);
        text = `${all.join("").trimEnd()}\u2026`;
      }
      Object.assign(c, { fillStyle: colour(name), globalAlpha: soft, textAlign: align });
      c.fillText(text, x, base);
      c.globalAlpha = 1;
      return c.measureText(text).width;
    },
    blob: async () => {
      const blob = await new Promise((done) => canvas.toBlob(done, "image/png"));
      if (!blob) throw new Error("no picture");
      return blob;
    } };
}

async function drawYear(y) {
  const pen = sheet(), { c, colour, write } = pen, right = SHEET.w - SHEET.edge;
  try {
    const [map, ...shots] = await Promise.all([y.countries.length ? y.world(y.countries) : null,
      ...photosOf(y).map((id) => new Promise((done) => {
        const img = new Image();
        img.onload = () => done(img);
        img.onerror = () => done(null);            // a photo less, not a picture less
        img.src = y.videos[id].pic > 1 ? `data/pictures/large/${id}.jpg` : `data/pictures/${id}.jpg`;
      }))]);
    const inside = (x, yy, w, h, draw) => {
      c.save();
      c.beginPath();
      c.roundRect(x, yy, w, h, 10);
      c.clip();
      draw();
      c.restore();
    };
    const wide = write(y.name, SHEET.edge - 6, 178, { size: 150, weight: 800 }), until = write(y.when, right, 177, { size: 25, most: 420, soft: .65, align: "right" });
    write(y.site, SHEET.edge + wide + 26, 177, { size: 46, weight: 700, most: right - until - 40 - (SHEET.edge + wide + 26) });
    numbersOf(y).forEach(([n, what, fresh], i) => {
      write(n, SHEET.edge, 272 + i * 113.5, { size: 60, weight: 800, most: MAP.x - SHEET.edge - 30, name: fresh ? "trip" : "on-space" });
      write(what, SHEET.edge, 311 + i * 113.5, { size: 25, most: MAP.x - SHEET.edge - 30, soft: .8 });
    });
    if (map) inside(MAP.x, MAP.y, MAP.w, MAP.h, () => land(c, map.svg, colour));
    const good = shots.filter(Boolean), gap = 14;
    const across = map ? SHOTS : 2, w = map ? (SHEET.w - 2 * SHEET.edge - gap * (SHOTS - 1)) / SHOTS : (MAP.w - gap) / 2, h = w * 9 / 16;
    const few = good.slice(0, map ? SHOTS : 4), rows = Math.ceil(few.length / across);
    few.forEach((img, i) => {
      const x = map ? SHEET.edge + i * (w + gap) : MAP.x + (i % across) * (w + gap);
      const top = map ? 717 : MAP.y + (642 - rows * h - (rows - 1) * gap) / 2 + Math.floor(i / across) * (h + gap);
      const fit = Math.max(w / img.naturalWidth, h / img.naturalHeight), [iw, ih] = [img.naturalWidth * fit, img.naturalHeight * fit];
      inside(x, top, w, h, () => c.drawImage(img, x + (w - iw) / 2, top + (h - ih) / 2, iw, ih));
    });
    return await pen.blob();
  } finally {
    pen.done();
  }
}

// The map of the page once more, by its own paths.
function land(c, svg, colour) {
  const [x0, y0, w] = svg.getAttribute("viewBox").split(" ").map(Number), scale = MAP.w / w;
  c.fillStyle = colour("sea");
  c.fillRect(MAP.x, MAP.y, MAP.w, MAP.h);
  c.translate(MAP.x - x0 * scale, MAP.y - y0 * scale);
  c.scale(scale, scale);
  c.lineWidth = 1 / scale;
  c.strokeStyle = colour("sea");
  for (const e of svg.querySelectorAll("path, circle")) {
    const lit = { new: "trip", been: "cal-4" }[e.getAttribute("class")], at = (k) => Number(e.getAttribute(k)), ring = e.tagName === "circle";
    const shape = ring ? new Path2D() : new Path2D(e.getAttribute("d"));
    if (ring) shape.arc(at("cx"), at("cy"), at("r"), 0, 7);
    c.fillStyle = colour(lit || "line");
    c.fill(shape);
    c.stroke(shape);
  }
}

// "Most visited" as a picture: the world with each country from cold to hot, and the five that come first (D-223).
async function drawMost({ site, n, when, streams, top, shapes, heat }) {
  const pen = sheet(), { c, colour, write } = pen, { w, edge } = SHEET, wide = w - 2 * edge;
  try {
    const big = write(fmtN(n), edge - 4, 150, { size: 110, weight: 800 }), x = edge + big + 24;
    write([say(n === 1 ? "country" : "countries"), when].filter(Boolean).join(", "), x, 104, { size: 40, weight: 700, most: 640 });
    write(plural(streams, "stream"), x, 146, { size: 27, soft: .8, most: 640 });
    write(site, w - edge, 104, { size: 30, weight: 700, most: 560, soft: .85, align: "right" });
    const [north, south] = [equalEarth([0, 84])[1], equalEarth([0, -56])[1]], scale = Math.min(wide / (2 * equalEarth([180, 0])[0]), 552 / (north - south));
    const at = (place) => { const [u, v] = equalEarth(place); return [w / 2 + u * scale, 184 + (north - v) * scale]; };
    c.save();
    c.beginPath();
    c.rect(edge, 180, wide, 560);                     // without Antarctica
    c.clip();
    c.lineWidth = 1;
    c.strokeStyle = colour("space");
    for (const f of shapes.features) {
      const shape = new Path2D();
      for (const part of f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates) for (const ring of part) {
        ring.forEach((place, i) => shape[i ? "lineTo" : "moveTo"](...at(place)));
        shape.closePath();
      }
      const step = heat.get(f.properties.c);
      c.fillStyle = colour(step ? `heat-${step}` : "line");
      c.fill(shape, "evenodd");
      c.stroke(shape);
    }
    c.restore();
    const part = 96;
    HEAT.forEach((from, i) => {
      c.fillStyle = colour(`heat-${i + 1}`);
      c.fillRect(edge + i * part, 790, part - 2, 20);
      write(i === HEAT.length - 1 ? `${fmtN(from)}+` : `${fmtN(from)}\u2013${fmtN(HEAT[i + 1] - 1)}`, edge + i * part + part / 2, 838, { size: 21, soft: .8, align: "center" });
    });
    write(say("Streams in each country"), edge, 776, { size: 21, soft: .8, most: 5 * part });
    const left = edge + 5 * part + 48, col = (w - edge - left) / top.length;
    top.forEach((r, i) => {
      write(fmtN(r.n), left + i * col, 806, { size: 38, weight: 800, most: col - 16 });
      write(r.name, left + i * col, 838, { size: 21, soft: .8, most: col - 16 });
    });
    return await pen.blob();
  } finally {
    pen.done();
  }
}

// `b` saves what `which` gives when it is pressed, a year or what `draw` draws, and says how the file is called.
function savesPicture(b, which, draw = drawYear) {
  b.type = "button";
  b.addEventListener("click", async () => {
    const y = which();
    b.disabled = true;
    try {
      b.textContent = say("Saved as {file}", { file: saveFile(`${y.site} ${y.year}`, await draw(y), "png") });
    } catch (e) {
      console.error(e);
      b.textContent = say("It cannot be drawn here. Try again.");
    }
    b.disabled = false;
    b.focus();
  });
  return b;
}
