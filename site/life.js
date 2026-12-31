// "A life on stream" on the page of the years: how much of all time since the first stream was live, month by
// month, and what else that makes (D-220). The same as a picture to post. All of it is `life` in data/stats.json.
"use strict";

const NOVEL = 90000;         // words in a novel of about 300 pages

// What both say: {share, months, from, big, head, sum, facts: [[number, its words]], talk: [video, words] or null}.
function lifeTold(stats) {
  const { of, days, row, pause, months, talk } = stats.life, live = months.reduce((n, [, h]) => n + h, 0), nonstop = Math.round(live / 24);
  const heard = stats.years.reduce((n, y) => n + y[4], 0), percent = (n) => say("{n} %", { n: fmtN(n >= .01 ? Math.round(n * 100) : Math.round(n * 1000) / 10) });
  const long = Math.round(nonstop / 365.25 * 12), whole = plural(nonstop, "day");
  const years = [long >= 12 && plural(Math.floor(long / 12), "year"), long % 12 && plural(long % 12, "month")].filter(Boolean);
  const facts = [
    [say("{n} h", { n: fmtN(Math.round(live / of * 10) / 10) }), say("live on an average day, days off included")],
    [percent(days / of), say("of all days had a stream: {n} of {all}", { n: fmtN(days), all: fmtN(of) })],
    row[0] > 1 && [plural(row[0], "day"), say("in a row without a day off, until {day}", { day: longDay(row[2]) })],
    pause && [plural(pause[0], "day"), say("was the longest pause, until {day}", { day: longDay(pause[2]) })],
    stats.words && heard >= 1 && [fmtN(Math.round(stats.words / heard * live / days / 100) * 100), say("words on a day with a stream")],
    stats.words >= NOVEL * 2 && [fmtN(Math.round(stats.words / NOVEL)), say("novels of 300 pages have as many words")],
  ].filter(Boolean);
  return { share: live / of / 24, months, facts, talk, big: percent(live / of / 24), head: say("of all the hours since {day} were live", { day: longDay(stats.first) }),
    sum: say("{hours} in this archive. Without a pause that is {days}.", { hours: plural(Math.round(live), "hour"),
      days: long >= 12 ? say("{days}, or {years}", { days: whole, years: years.length > 1 ? say("{years} and {months}", { years: years[0], months: years[1] }) : years[0] }) : whole }) };
}

function lifeBox(stats, videos, site) {
  const told = lifeTold(stats), box = elem("section", "panel life"), text = elem("div", "life-said"), months = elem("div", "life-months"), names = elem("div", "life-years"), facts = elem("dl", "life-facts");
  const save = savesPicture(iconed(elem("button", "", say("Save as a picture")), "image"), () => ({ told, site, year: say("A life on stream") }), drawLife);
  box.setAttribute("aria-label", say("A life on stream"));
  text.append(elem("h2", "", say("A life on stream")), elem("strong", "life-share", told.big), elem("p", "life-head", told.head), elem("p", "side-meta", told.sum), save);

  // A column is a month, as high as the part of it that was live. So many links are no stops for the Tab key: the years below are.
  months.setAttribute("role", "group");
  months.setAttribute("aria-label", say("Each column is a month. A full one would be live day and night."));
  for (const el of [months, names]) el.style.setProperty("--months", told.months.length);
  for (const [month, h, all] of told.months) {
    const a = pageLink(`index.html?y=${month}`, ""), bar = elem("span");
    a.title = say("{month}: {n} h live, {share} % of the month", { month: dayWords(`${month}-01`, { month: "long", year: "numeric" }), n: fmtN(Math.round(h)), share: Math.round(h / all * 100) });
    a.setAttribute("aria-label", a.title);
    a.tabIndex = -1;
    bar.style.height = `${(h / all * 100).toFixed(1)}%`;
    a.append(bar);
    months.append(a);
  }
  for (const [year, n] of yearsOf(told.months)) {
    const a = pageLink(`year.html?y=${year}`, year);            // no "2019\ub144": 12 columns of a phone are 40 pixels
    a.style.gridColumn = `span ${n}`;
    a.classList.toggle("few", n < 9);
    names.append(a);
  }
  for (const [n, what] of told.facts) {
    const one = elem("div");
    one.append(elem("dt", "", n), elem("dd", "", what));
    facts.append(one);
  }
  const chart = elem("div", "life-chart");
  chart.append(months, names, elem("p", "side-meta", say("Each column is a month. A full one would be live day and night.")));
  box.append(text, chart, facts);
  if (told.talk && videos[told.talk[0]]) {
    const v = videos[told.talk[0]], line = elem("p", "side-meta life-talk");
    line.append(say("The most words in one stream: {n}", { n: fmtN(told.talk[1]) }), ", ", videoLink(v, 0, "", streamName(v).name));
    box.append(line);
  }
  return box;
}

// [year, how many of the months are in it]
function yearsOf(months) {
  const n = new Map();
  for (const [m] of months) n.set(m.slice(0, 4), (n.get(m.slice(0, 4)) || 0) + 1);
  return [...n];
}

async function drawLife({ told, site }) {
  const pen = sheet(), { c, colour, write } = pen, { w, edge } = SHEET, wide = w - 2 * edge;
  try {
    const big = write(told.big, edge - 6, 218, { size: 190, weight: 800, name: "trip" }), x = edge + big + 34;
    write(told.head, x, 150, { size: 46, weight: 700 });
    write(told.sum, x, 206, { size: 29, soft: .8 });
    const top = 268, high = 300, step = wide / told.months.length, gap = Math.min(3, step / 4);
    told.months.forEach(([, h, all], i) => {
      const at = edge + i * step, tall = Math.max(h / all * high, h ? 2 : 0);
      c.fillStyle = colour("cal-1");
      c.fillRect(at, top, step - gap, high);
      c.fillStyle = colour("trip");
      c.fillRect(at, top + high - tall, step - gap, tall);
    });
    let at = edge;
    for (const [year, n] of yearsOf(told.months)) {
      if (n * step > 70) write(year, at, top + high + 34, { size: 24, soft: .8, most: n * step - 6 });
      at += n * step;
    }
    const six = told.facts.slice(0, 6), across = Math.min(3, six.length), col = wide / across;
    six.forEach(([n, what], i) => {
      const left = edge + (i % across) * col, base = 690 + Math.floor(i / across) * 112;
      write(n, left, base, { size: 50, weight: 800, most: col - 30 });
      write(what, left, base + 34, { size: 23, most: col - 30, soft: .8 });
    });
    write(site, w - edge, 66, { size: 26, weight: 700, most: 900, soft: .8, align: "right" });
    return await pen.blob();
  } finally {
    pen.done();
  }
}
