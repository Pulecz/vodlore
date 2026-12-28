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

async function drawYear(y) {
  const canvas = elem("canvas"), c = canvas.getContext("2d");
  canvas.id = "year-picture";                       // it takes the dark colours, as the show does
  canvas.hidden = true;
  [canvas.width, canvas.height] = [SHEET.w, SHEET.h];
  document.body.append(canvas);
  try {
    const css = getComputedStyle(canvas), colour = (name) => css.getPropertyValue(`--${name}`).trim(), right = SHEET.w - SHEET.edge;
    const [map, ...shots] = await Promise.all([y.countries.length ? y.world(y.countries) : null,
      ...photosOf(y).map((id) => new Promise((done) => {
        const img = new Image();
        img.onload = () => done(img);
        img.onerror = () => done(null);            // a photo less, not a picture less
        img.src = y.videos[id].pic > 1 ? `data/pictures/large/${id}.jpg` : `data/pictures/${id}.jpg`;
      }))]);
    // Writes `text` no wider than `most`: smaller letters first, then without its end. Returns its width.
    const write = (text, x, base, { size, weight = 400, most = right - x, least = size * .6, name = "on-space", soft = 1, align = "left" }) => {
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
    };
    const inside = (x, yy, w, h, draw) => {
      c.save();
      c.beginPath();
      c.roundRect(x, yy, w, h, 10);
      c.clip();
      draw();
      c.restore();
    };
    c.fillStyle = colour("space");
    c.fillRect(0, 0, SHEET.w, SHEET.h);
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
    const blob = await new Promise((done) => canvas.toBlob(done, "image/png"));
    if (!blob) throw new Error("no picture");
    return blob;
  } finally {
    canvas.remove();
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

// `b` saves the year that `which` gives when it is pressed, and says how the file is called.
function savesPicture(b, which) {
  b.type = "button";
  b.addEventListener("click", async () => {
    const y = which();
    b.disabled = true;
    try {
      b.textContent = say("Saved as {file}", { file: saveFile(`${y.site} ${y.year}`, await drawYear(y), "png") });
    } catch (e) {
      console.error(e);
      b.textContent = say("It cannot be drawn here. Try again.");
    }
    b.disabled = false;
    b.focus();
  });
  return b;
}
