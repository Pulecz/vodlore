// Zoom and a tooltip for the maps that are pictures of lines: that of a country and that of a year. The
// globe has a zoom of its own and uses the tooltip.
"use strict";

const ZOOM_MOST = 16, ZOOM_STEP = 1.7, A_PRESS = 5;      // pixels: a pointer that moved further was no press

// Buttons, dragging and two fingers move `svg`, which fills `host`; the wheel stays with the page. `--px` is
// the size of a pixel on it, so that marks and letters are as large on a phone and when it is zoomed in;
// `drawn` is called when it has changed. `mark()` may give a point [x, y] that the buttons zoom to.
// -> {reset, see: a box [x0, y0, x1, y1] with some room around it, hold: a point that has to be in sight}
function zoomable(svg, host, drawn = null, mark = null) {
  const [x0, y0, w0, h0] = svg.getAttribute("viewBox").split(" ").map(Number), whole = { x: x0, y: y0, k: 1 };
  let view = whole, moved = false;
  const at = new Map();                                  // the fingers that are down: id -> the last event
  const bar = elem("div", "zoom-bar"), button = (sign, label, press) => {
    const b = elem("button", "", sign);
    b.type = "button";
    b.title = label;
    b.setAttribute("aria-label", label);
    b.addEventListener("click", press);
    bar.append(b);
    return b;
  };
  const closer = button("+", say("Zoom in"), () => zoom(ZOOM_STEP)), back = button("\u2212", say("Zoom out"), () => zoom(1 / ZOOM_STEP));
  const all = button("\u2922", say("Show the whole map"), () => show(whole));
  host.classList.add("zoom-host");
  host.append(bar);

  function show(v) {
    const k = Math.min(ZOOM_MOST, Math.max(1, v.k)), w = w0 / k, h = h0 / k;
    const inside = (n, from, size, part) => Math.min(from + size - part, Math.max(from, n));
    view = { k, x: inside(v.x, x0, w0, w), y: inside(v.y, y0, h0, h) };
    svg.setAttribute("viewBox", [view.x, view.y, w, h].map((n) => n.toFixed(3)).join(" "));
    size();
    host.classList.toggle("zoomed", k > 1);
    closer.disabled = k === ZOOM_MOST;
    back.disabled = all.disabled = k === 1;
  }

  function size() {
    const wide = svg.getBoundingClientRect().width;
    if (!wide) return;
    svg.style.setProperty("--px", (w0 / wide / view.k).toFixed(4));
    if (drawn) drawn();
  }

  const point = (x, y) => new DOMPoint(x, y).matrixTransform(svg.getScreenCTM().inverse());

  // The point `p` of the map stays where it is.
  function zoom(by, p = middle()) {
    const k = Math.min(ZOOM_MOST, Math.max(1, view.k * by)), r = view.k / k;
    show({ k, x: p.x - (p.x - view.x) * r, y: p.y - (p.y - view.y) * r });
  }

  function middle() {
    const at = mark && mark();
    return at ? { x: at[0], y: at[1] } : { x: view.x + w0 / view.k / 2, y: view.y + h0 / view.k / 2 };
  }

  function see([ax, ay, bx, by]) {
    const k = Math.min(w0 / (bx - ax) / 1.4, h0 / (by - ay) / 1.4, ZOOM_MOST / 2);
    show({ k, x: (ax + bx - w0 / Math.max(1, k)) / 2, y: (ay + by - h0 / Math.max(1, k)) / 2 });
  }

  function hold([x, y]) {
    const w = w0 / view.k, h = h0 / view.k;
    if (x < view.x || x > view.x + w || y < view.y || y > view.y + h) show({ ...view, x: x - w / 2, y: y - h / 2 });
  }

  svg.addEventListener("pointerdown", (e) => {
    if (e.button) return;
    if (!at.size) moved = false;
    at.set(e.pointerId, e);
  });
  // A finger may leave the map while it moves it, so the window listens.
  addEventListener("pointermove", (e) => {
    const was = at.get(e.pointerId);
    if (!was) return;
    const others = [...at.values()].filter((o) => o.pointerId !== e.pointerId);
    if (others.length) {                                 // two fingers: what lies between them stays there
      const o = others[0], far = (a) => Math.hypot(a.clientX - o.clientX, a.clientY - o.clientY);
      const before = point((was.clientX + o.clientX) / 2, (was.clientY + o.clientY) / 2);
      zoom(far(e) / Math.max(1, far(was)), before);
      const now = point((e.clientX + o.clientX) / 2, (e.clientY + o.clientY) / 2);
      show({ ...view, x: view.x + before.x - now.x, y: view.y + before.y - now.y });
      moved = true;
    } else if (view.k > 1) {
      if (!moved && Math.hypot(e.clientX - was.clientX, e.clientY - was.clientY) < A_PRESS) return;
      const a = point(was.clientX, was.clientY), b = point(e.clientX, e.clientY);
      show({ ...view, x: view.x + a.x - b.x, y: view.y + a.y - b.y });
      moved = true;
    }
    at.set(e.pointerId, e);
  });
  for (const end of ["pointerup", "pointercancel"]) addEventListener(end, (e) => at.delete(e.pointerId));
  svg.addEventListener("dragstart", (e) => e.preventDefault());        // a link in it would be dragged away
  svg.addEventListener("click", (e) => {                 // the end of a drag opens nothing
    if (moved) { e.preventDefault(); e.stopImmediatePropagation(); }
    moved = false;
  }, true);
  show(whole);
  new ResizeObserver(size).observe(svg);
  return { reset: () => show(whole), see, hold };
}

// One tooltip in `host`. `on(element, lines, href)`: the lines that it says, the first one in bold; under a
// finger it stays and has the link, for there is no hovering on a phone. A mouse that presses goes there, whether the
// element is a link or not. `show` and `hide` are for a map that finds out by itself what lies under the pointer.
function mapTip(host) {
  const box = elem("div", "map-tip"), of = new WeakMap();
  box.hidden = true;
  box.setAttribute("role", "status");
  host.append(box);
  box.addEventListener("mousedown", (e) => e.preventDefault());      // or the mark loses the focus, that closes the box, and its link is gone before the click

  function show(lines, x, y, link = null) {
    box.replaceChildren(...lines.filter(Boolean).map((text, n) => elem(n ? "span" : "b", "", text)));
    if (link) box.append(pageLink(link.href, link.text));
    box.classList.toggle("stays", Boolean(link));
    box.hidden = false;
    const r = host.getBoundingClientRect(), w = box.offsetWidth, h = box.offsetHeight;
    const left = Math.min(r.width - w - 4, Math.max(4, x - r.left - w / 2)), above = y - r.top - h - 14;
    box.style.left = `${left}px`;
    box.style.top = `${above >= 4 ? above : Math.min(r.height - h - 4, y - r.top + 18)}px`;
  }
  const hide = () => { box.hidden = true; };

  const under = (e) => {
    for (let n = e.target; n && n !== host; n = n.parentNode) if (of.has(n)) return n;
    return null;
  };
  // Presence, not entering: a page that loads under a still pointer tells of no entering.
  const move = (e) => {
    if (e.pointerType === "touch") return;
    const n = under(e);
    if (n) show(of.get(n).lines, e.clientX, e.clientY);
    else if (!box.contains(e.target)) hide();
  };
  host.addEventListener("pointerover", move);
  host.addEventListener("pointermove", move);
  host.addEventListener("pointerleave", (e) => { if (e.pointerType !== "touch") hide(); });
  host.addEventListener("click", (e) => {
    const n = under(e);
    if (e.pointerType !== "touch") {
      if (n && !n.closest("a") && of.get(n).href) location.href = of.get(n).href;
      return;
    }
    if (!n) { if (!box.contains(e.target)) hide(); return; }
    e.preventDefault();
    const { lines, href, text } = of.get(n);
    show(lines, e.clientX, e.clientY, href && { href, text });
  });
  host.addEventListener("focusin", (e) => {
    const n = under(e);
    if (!n || !n.matches(":focus-visible")) return;
    const r = n.getBoundingClientRect();
    show(of.get(n).lines, r.left + r.width / 2, r.top);
  });
  host.addEventListener("focusout", hide);
  host.addEventListener("keydown", (e) => { if (e.key === "Escape") hide(); });
  return { on: (n, lines, href = "", text = say("Open")) => of.set(n, { lines, href, text }), show, hide };
}

