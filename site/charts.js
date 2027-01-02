// Numbers as bars and lists in boxes, shared by the pages of the years and the trips.
"use strict";

// Read at a glance: 12.3 M and 348 k, not 12,345,678.
const bigN = (n) => (language !== "en" && n >= 1e4 ? new Intl.NumberFormat(LANGUAGES[language].locale, { notation: "compact", maximumFractionDigits: 1 }).format(n)
  : n >= 1e6 ? `${(n / 1e6).toFixed(1)} M` : n >= 1e4 ? `${Math.round(n / 1e3)} k` : fmtN(n));

// 3.9K over a bar as narrow as three letters.
const shortN = (n) => (n < 1e3 ? fmtN(Math.round(n)) : new Intl.NumberFormat(LANGUAGES[language].locale, { notation: "compact", minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(n));

// A panel with a heading and an empty place for its content: {box, plot}.
function statBox(title, note) {
  const box = elem("section", "panel stat-box");
  box.setAttribute("aria-label", title);
  const head = elem("div", "side-head");
  const plot = elem("div");
  head.append(elem("h2", "", title), typeof note === "string" ? elem("span", "side-meta", note) : note || "");
  box.append(head, plot);
  return { box, plot };
}

// A list with a name, a day and a number each: `rows` = [[link element, when, number], ...].
function recordBox(title, rows) {
  const { box, plot } = statBox(title, ""), list = elem("ol", "records");
  for (const [a, when, value] of rows) {
    const li = elem("li");
    li.append(a, elem("span", "side-meta", when), elem("span", "record-number", value));
    list.append(li);
  }
  plot.append(list);
  return box;
}

const PILLS = 12;       // counted moments that are shown before "Show more"

// One counter (D-143): `rows` as bars() takes them, none for a number alone; `link` leads to
// every mention, `at` = [[stream, second, what to call it], ...] are the ones a person counted.
function countBox(c, n, rows, { link = null, at = [] } = {}) {
  const { box, plot } = statBox(c.name, link || say("{n} counted by hand", { n }));
  box.classList.add("box-count");
  if (rows.length) bars(plot, rows, word("{n} counted"), { every: true });
  if (!at.length) return box;
  const pills = elem("div", "pills"), more = elem("div", "more");
  let shown = 0;
  const grow = (k) => {
    pills.append(...at.slice(shown, shown + k).map(([v, t, text]) => videoLink(v, t, "pill", text)));
    shown += k;
    showMore(more, at.length - shown, at.length, () => grow(at.length));
  };
  grow(PILLS);
  box.append(pills, more);
  return box;
}

const FEW = 14;         // as many bars have room for a number and a name each

// `rows`: [[name, number, address, more to say, short name], ...]; a row without an address is
// a day off, and a function in its place makes a button. The number stands over the highest
// and the last bar, with `every` over each; the others say it under the pointer and to a
// screen reader. More than FEW bars are drawn closer: only some of them have their name below,
// and only the highest has a number, which over a lower one would cover its neighbour.
function bars(box, rows, unit, { short = (n) => fmtN(Math.round(n)), full = short, every = false, none = say("off") } = {}) {
  const top = Math.max(...rows.map((r) => r[1])) || 1;
  const last = rows.reduce((at, r, i) => (r[1] > 0 ? i : at), -1);
  const few = rows.length <= FEW, step = few ? 1 : Math.ceil(rows.length / 7);
  const plot = elem("div", "plot");
  const names = elem("div", "plot-names");
  rows.forEach(([name, n, href, more, label = name], i) => {
    if (href) {
      const press = typeof href === "function", a = press ? elem("button") : pageLink(href, "");
      if (press) {
        a.type = "button";
        a.addEventListener("click", href);
      }
      a.title = `${name}: ${say(unit, { n: full(n) })}${more ? `, ${more}` : ""}`;
      a.setAttribute("aria-label", a.title);
      const bar = elem("span", "bar");
      bar.style.height = `${(n / top * 85).toFixed(1)}%`;
      a.append(elem("span", "", n === top || (few && (every || i === last)) ? short(n) : ""), bar);
      plot.appendChild(a);
    } else {
      plot.appendChild(elem("span", "off", few ? none : ""));
    }
    const named = few || (i % step === 0 && rows.length - i > step / 2);
    names.appendChild(elem("span", "", named ? label : ""));
  });
  box.classList.toggle("dense", !few);
  box.classList.toggle("close", few && rows.length > 8);
  box.replaceChildren(plot, names);
}
