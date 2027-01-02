// ts/clips_core.ts
var UNDOS = 300;
var words = new Intl.Collator(void 0, {
  sensitivity: "base",
  numeric: true
});
var ClipList = class {
  random;
  now;
  on;
  last;
  past;
  run;
  heard;
  lim;
  constructor(clips, limits = {}, random = Math.random) {
    this.random = random;
    this.now = [];
    this.on = 0;
    this.last = 0;
    this.past = [];
    this.run = "";
    this.heard = [];
    this.lim = {
      step: 1e-3,
      shortest: 0.1,
      longest: Infinity,
      most: Infinity,
      length: () => 0,
      ...limits
    };
    this.now = clips.map((c) => this.keep(c));
    this.on = this.now[0]?.key ?? 0;
  }
  get items() {
    return this.now;
  }
  get picked() {
    return this.now.find((c) => c.key === this.on) ?? null;
  }
  get seconds() {
    return this.now.reduce((n, c) => n + c.end - c.start, 0);
  }
  get canUndo() {
    return this.past.length > 0;
  }
  // length is a video's length, 0 for not known; shortest the least a piece lasts.
  length(source) {
    return this.lim.length(source);
  }
  get shortest() {
    return this.lim.shortest;
  }
  at(key) {
    return this.now.findIndex((c) => c.key === key);
  }
  // plain gives the pieces as they came, without their keys.
  plain() {
    return this.now.map((c) => {
      const { key: _, ...rest } = c;
      return rest;
    });
  }
  // changed calls f after every change with what it was: "pick", "move", "take",
  // "add", "order", "set", "split" or "undo".
  changed(f) {
    this.heard.push(f);
  }
  pick(key) {
    if (key === this.on || this.at(key) < 0) return false;
    this.on = key;
    this.run = "";
    this.tell("pick");
    return true;
  }
  // walk picks the piece so many places on; at an end it stays.
  walk(by) {
    const i = this.at(this.on);
    const to = Math.min(Math.max(i + by, 0), this.now.length - 1);
    return this.now.length > 0 && this.pick(this.now[to].key);
  }
  // move puts a piece at a place, counted as the list is afterwards.
  move(key, to) {
    const i = this.at(key);
    to = Math.min(Math.max(to, 0), this.now.length - 1);
    if (i < 0 || i === to) return false;
    const next = [
      ...this.now
    ];
    next.splice(to, 0, ...next.splice(i, 1));
    return this.change("move", next, key);
  }
  // take takes a piece out; the one after it is picked, or the last.
  take(key) {
    const i = this.at(key);
    if (i < 0) return false;
    const next = this.now.filter((c) => c.key !== key);
    const on = key === this.on ? next[Math.min(i, next.length - 1)]?.key ?? 0 : this.on;
    return this.change("take", next, on);
  }
  // add puts pieces in from a place on (the end unless said) and returns how many
  // the list had room for.
  add(clips, at = this.now.length) {
    const fit = clips.slice(0, Math.max(this.lim.most - this.now.length, 0));
    if (fit.length === 0) return 0;
    const kept = fit.map((c) => this.keep(c));
    this.change("add", [
      ...this.now.slice(0, at),
      ...kept,
      ...this.now.slice(at)
    ], kept[0].key);
    return kept.length;
  }
  // again puts a second one of a piece right after it.
  again(key) {
    const i = this.at(key);
    return i >= 0 && this.add([
      this.now[i]
    ], i + 1) > 0;
  }
  // order puts the whole list in order once. A list that is in this order already
  // is turned round; pieces that count the same keep their order.
  order(o) {
    const by = this.now.map((c) => ({
      c,
      v: o.of(c)
    }));
    const some = by.filter((e) => e.v !== null);
    const none = by.filter((e) => e.v === null);
    const cmp = (a, b) => typeof a === "number" && typeof b === "number" ? a - b : words.compare(String(a), String(b));
    const sorted = (way2) => [
      ...[
        ...some
      ].sort((a, b) => way2 * cmp(a.v, b.v)),
      ...none
    ].map((e) => e.c);
    const way = o.down ? -1 : 1;
    const next = sorted(way);
    const same = (l) => l.every((c, i) => c.key === this.now[i].key);
    return this.change("order", same(next) ? sorted(-way) : next, this.on);
  }
  shuffle() {
    const next = [
      ...this.now
    ];
    for (let i = next.length - 1; i > 0; i--) {
      const j = Math.floor(this.random() * (i + 1));
      [next[i], next[j]] = [
        next[j],
        next[i]
      ];
    }
    return this.change("order", next, this.on);
  }
  // set changes what a piece holds beside its times.
  set(key, what, run = "") {
    return this.put(key, what, run);
  }
  // setStart and setEnd move one side of a piece as far as it goes: the video's
  // ends, the shortest and the longest a piece may be. Steps with one run (a drag, a
  // key pressed ten times) are one change to undo.
  setStart(key, t, run = "") {
    const c = this.now[this.at(key)];
    if (!c || !Number.isFinite(t)) return false;
    const { shortest, longest } = this.lim;
    t = Math.min(Math.max(t, 0, c.end - longest), c.end - shortest);
    return this.put(key, {
      start: this.whole(t, Math.floor)
    }, run);
  }
  setEnd(key, t, run = "") {
    const c = this.now[this.at(key)];
    if (!c || !Number.isFinite(t)) return false;
    const { shortest, longest, length } = this.lim;
    const last = length(c.source) || Infinity;
    t = Math.max(Math.min(t, c.start + longest, last), c.start + shortest);
    const end = this.whole(t, Math.ceil);
    return this.put(key, {
      end: end > last ? this.whole(t, Math.floor) : end
    }, run);
  }
  // split makes two pieces of one, the second from t on, and picks that. A place
  // that leaves one of them too short is "early" or "late", and nothing changes.
  split(key, t) {
    const i = this.at(key);
    const c = this.now[i];
    t = this.whole(t);
    if (!c || !(t - c.start >= this.lim.shortest - 1e-6)) return "early";
    if (!(c.end - t >= this.lim.shortest - 1e-6)) return "late";
    if (this.now.length >= this.lim.most) return "full";
    const second = this.keep({
      ...c,
      start: t
    });
    const next = [
      ...this.now
    ];
    next.splice(i, 1, {
      ...c,
      end: t
    }, second);
    this.change("split", next, second.key);
    return "";
  }
  // undo takes the last change back, the picked piece too, and says what it was.
  undo() {
    const was = this.past.pop();
    if (!was) return "";
    this.now = was.items;
    this.on = was.picked;
    this.run = "";
    this.tell("undo");
    return was.why;
  }
  // done ends a run: the next step is a change of its own.
  done() {
    this.run = "";
  }
  keep(c) {
    return {
      ...c,
      key: ++this.last
    };
  }
  // whole is the time in whole steps, without the crumbs of a float. A start goes down
  // to one and an end up, so that whole seconds never cut off half a word.
  whole(t, way = Math.round) {
    const n = way(Math.round(t / this.lim.step * 1e3) / 1e3) * this.lim.step;
    return Math.round(n * 1e3) / 1e3;
  }
  put(key, what, run) {
    const i = this.at(key);
    const c = this.now[i];
    if (!c) return false;
    const same = Object.keys(what).every((k) => c[k] === what[k]);
    if (same) return false;
    const next = [
      ...this.now
    ];
    next[i] = {
      ...c,
      ...what
    };
    return this.change("set", next, this.on, run && `${run} ${key}`);
  }
  change(why, next, picked, run = "") {
    if (next.length === this.now.length && next.every((c, i) => c === this.now[i])) return false;
    if (!run || run !== this.run) {
      this.past.push({
        items: this.now,
        picked: this.on,
        why
      });
      if (this.past.length > UNDOS) this.past.shift();
    }
    this.run = run;
    this.now = next;
    this.on = picked;
    this.tell(why);
    return true;
  }
  tell(why) {
    for (const f of this.heard) f(why);
  }
};
function markBefore(marks, t) {
  const i = after(marks, t + 1e-3);
  return i > 0 ? marks[i - 1] : t;
}
function markAfter(marks, t) {
  const i = after(marks, t - 1e-3);
  return i < marks.length ? marks[i] : t;
}
function markNear(marks, t) {
  if (marks.length === 0) return t;
  const [a, b] = [
    markBefore(marks, t),
    markAfter(marks, t)
  ];
  if (!marks.includes(a)) return b;
  if (!marks.includes(b)) return a;
  return t - a <= b - t ? a : b;
}
var Marks = class {
  all = [];
  known = [];
  get size() {
    return this.all.length;
  }
  // add takes the marks of a stretch: from the last at or before from to the first at
  // or after to. Where such a one is missing there is none in the whole video.
  add(from, to, marks) {
    const m = [
      ...marks
    ].sort((a2, b2) => a2 - b2);
    this.all = [
      .../* @__PURE__ */ new Set([
        ...this.all,
        ...m
      ])
    ].sort((a2, b2) => a2 - b2);
    let a = m.length && m[0] <= from + 1e-3 ? m[0] : 0;
    let b = m.length && m[m.length - 1] >= to - 1e-3 ? m[m.length - 1] : Infinity;
    this.known = this.known.filter(([x, y]) => {
      if (y < a || x > b) return true;
      [a, b] = [
        Math.min(a, x),
        Math.max(b, y)
      ];
      return false;
    });
    this.known.push([
      a,
      b
    ]);
  }
  knows(from, to) {
    return this.known.some(([a, b]) => a <= from + 1e-3 && b >= to - 1e-3);
  }
  // before is the last mark at or before t, after the first at or after it; null where
  // none is known.
  before(t) {
    const i = after(this.all, t + 1e-3);
    return i > 0 ? this.all[i - 1] : null;
  }
  after(t) {
    return this.all[after(this.all, t - 1e-3)] ?? null;
  }
  between(a, b) {
    return this.all.filter((t) => t >= a && t <= b);
  }
};
function after(marks, t) {
  let [lo, hi] = [
    0,
    marks.length
  ];
  while (lo < hi) {
    const mid = lo + hi >> 1;
    if (marks[mid] <= t) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}
function clock(seconds, places = 1) {
  const f = 10 ** places;
  const n = Math.round(Math.max(seconds, 0) * f);
  const whole = Math.floor(n / f);
  const [h, m, s] = [
    Math.floor(whole / 3600),
    Math.floor(whole / 60) % 60,
    whole % 60
  ];
  const two = (x) => String(x).padStart(2, "0");
  const rest = places > 0 ? "." + String(n % f).padStart(places, "0") : "";
  return (h > 0 ? `${h}:${two(m)}` : String(m)) + `:${two(s)}${rest}`;
}
function readClock(text) {
  const m = /^\s*(?:(?:(\d+):)?(\d+):)?(\d+(?:[.,]\d+)?)\s*$/.exec(text);
  if (!m) return null;
  const s = Number(m[3].replace(",", "."));
  if (m[2] !== void 0 && s >= 60) return null;
  if (m[1] !== void 0 && Number(m[2]) >= 60) return null;
  return Number(m[1] ?? 0) * 3600 + Number(m[2] ?? 0) * 60 + s;
}

// ts/clipstrip.ts
var HOLD_MS = 350;
var STILL = 8;
var EDGE = 70;
function typing(e) {
  const t = e.target;
  return !!t?.closest?.("input:not([type=checkbox]):not([type=radio]), textarea, select, [contenteditable]");
}
function placeAt(boxes, x, y, wide) {
  let best = 0;
  let near = Infinity;
  for (const [i, b] of boxes.entries()) {
    const dy = Math.max(b.y - y, y - b.y - b.h, 0);
    const dx = Math.max(b.x - x, x - b.x - b.w, 0);
    const far = dy * 1e4 + dx;
    if (far >= near) continue;
    near = far;
    best = (wide ? x > b.x + b.w / 2 : y > b.y + b.h / 2) ? i + 1 : i;
  }
  return best;
}
function mountStrip(host, list, o) {
  const doc = host.ownerDocument;
  const edit = o.edit !== false;
  host.replaceChildren();
  host.classList.add("cs");
  host.classList.toggle("cs-edit", edit);
  host.setAttribute("aria-label", o.label);
  const tiles = /* @__PURE__ */ new Map();
  const bar = doc.createElement("li");
  bar.className = "cs-bar";
  bar.setAttribute("aria-hidden", "true");
  const el = (tag, cls) => {
    const n = doc.createElement(tag);
    n.className = cls;
    return n;
  };
  const make = (key2) => {
    const li = el("li", "cs-tile");
    li.dataset.key = String(key2);
    const pick = el("button", "cs-pick");
    pick.setAttribute("type", "button");
    const pic = el("span", "cs-pic");
    pic.append(el("b", "cs-n"), el("span", "cs-len"), el("span", "cs-mark"));
    pick.append(pic, el("span", "cs-title"), el("span", "cs-line"));
    li.append(pick);
    if (edit) {
      pic.append(el("span", "cs-grip"));
      for (const [cls, word] of [
        [
          "cs-up",
          o.up
        ],
        [
          "cs-down",
          o.down
        ]
      ]) {
        const b = el("button", cls);
        b.setAttribute("type", "button");
        b.setAttribute("aria-label", word);
        b.title = word;
        li.append(b);
      }
    }
    return li;
  };
  const q = (li, sel) => li.querySelector(sel);
  const fill = (li, c, place) => {
    const t = o.tile(c, place);
    const pick = q(li, ".cs-pick");
    q(li, ".cs-n").textContent = String(place);
    q(li, ".cs-len").textContent = t.length;
    q(li, ".cs-title").textContent = t.title;
    q(li, ".cs-line").textContent = t.line;
    const mark = q(li, ".cs-mark");
    mark.textContent = t.mark ?? "";
    mark.hidden = !t.mark;
    pick.setAttribute("aria-label", t.about);
    pick.title = t.title;
    const src = o.picture(c);
    let img = li.querySelector("img");
    if (src && !img) {
      img = doc.createElement("img");
      img.alt = "";
      img.setAttribute("loading", "lazy");
      img.setAttribute("draggable", "false");
      q(li, ".cs-pic").prepend(img);
    }
    if (src && img && img.getAttribute("src") !== src) img.setAttribute("src", src);
  };
  const draw = () => {
    const focus = doc.activeElement;
    const on = list.picked?.key;
    const now = /* @__PURE__ */ new Set();
    list.items.forEach((c, i) => {
      let li = tiles.get(c.key);
      if (!li) tiles.set(c.key, li = make(c.key));
      now.add(c.key);
      fill(li, c, i + 1);
      const picked = c.key === on;
      li.classList.toggle("on", picked);
      const pick = q(li, ".cs-pick");
      if (picked) pick.setAttribute("aria-current", "true");
      else pick.removeAttribute("aria-current");
      for (const b of li.querySelectorAll("button")) {
        b.setAttribute("tabindex", picked ? "0" : "-1");
      }
      if (edit) {
        q(li, ".cs-up").disabled = i === 0;
        q(li, ".cs-down").disabled = i === list.items.length - 1;
      }
    });
    for (const [key2, li] of tiles) {
      if (now.has(key2)) continue;
      li.remove();
      tiles.delete(key2);
    }
    let at = host.firstElementChild;
    for (const c of list.items) {
      const li = tiles.get(c.key);
      if (li === at) at = at.nextElementSibling;
      else host.insertBefore(li, at);
    }
    if (focus && /^cs-/.test(focus.className)) {
      const here = host.contains(focus) && !focus.disabled;
      const to = here ? focus : pickButton();
      if (to !== doc.activeElement) to?.focus({
        preventScroll: true
      });
    }
  };
  const pickButton = () => host.querySelector(".cs-tile.on .cs-pick");
  const show = () => host.querySelector(".cs-tile.on")?.scrollIntoView?.({
    block: "nearest"
  });
  const keyOf = (t) => Number(t?.closest?.(".cs-tile")?.dataset.key ?? 0);
  let dragged = false;
  host.addEventListener("click", (e) => {
    const t = e.target;
    const key2 = keyOf(t);
    if (dragged || !key2) {
      dragged = false;
      return;
    }
    if (t.closest(".cs-up, .cs-down")) {
      list.pick(key2);
      list.move(key2, list.at(key2) + (t.closest(".cs-up") ? -1 : 1));
      show();
      return;
    }
    if (!list.pick(key2) && list.picked) o.open?.(list.picked);
  });
  let drag = null;
  const view = () => doc.defaultView;
  const drop = (keep) => {
    const d = drag;
    if (!d) return;
    drag = null;
    clearTimeout(d.timer);
    view().cancelAnimationFrame?.(d.frame);
    d.li.classList.remove("cs-lifted");
    d.li.style.transform = "";
    host.classList.remove("cs-dragging");
    bar.remove();
    if (!d.lifted) return;
    dragged = true;
    setTimeout(() => dragged = false, 0);
    if (keep && !list.move(d.key, d.to)) list.pick(d.key);
  };
  const lift = () => {
    if (!drag || drag.lifted) return;
    drag.lifted = true;
    drag.scroll = view().scrollY;
    const all = list.items.map((c) => {
      const r = tiles.get(c.key).getBoundingClientRect();
      return {
        x: r.x,
        y: r.y,
        w: r.width,
        h: r.height
      };
    });
    drag.to = list.at(drag.key);
    drag.wide = all.some((b, i) => i > 0 && b.y === all[0].y);
    drag.boxes = all.filter((_, i) => i !== drag.to);
    drag.li.classList.add("cs-lifted");
    host.classList.add("cs-dragging");
    host.append(bar);
    follow();
  };
  const follow = () => {
    const d = drag;
    if (!d?.lifted) return;
    const down = view().scrollY - d.scroll;
    d.li.style.transform = `translate(${d.px - d.x}px, ${d.py - d.y + down}px)`;
    d.to = placeAt(d.boxes, d.px, d.py + down, d.wide);
    const next = d.boxes[d.to];
    const last = d.boxes[d.boxes.length - 1];
    const b = next ?? last;
    if (b) {
      const h = host.getBoundingClientRect();
      const left = b.x - h.x, top = b.y - down - h.y;
      bar.classList.toggle("cs-flat", !d.wide);
      bar.style.left = `${d.wide ? left + (next ? -6 : b.w + 2) : left}px`;
      bar.style.top = `${d.wide ? top : top + (next ? -6 : b.h + 2)}px`;
      bar.style.width = d.wide ? "" : `${b.w}px`;
      bar.style.height = d.wide ? `${b.h}px` : "";
    }
    const room = view().innerHeight;
    const by = d.py < EDGE ? d.py - EDGE : d.py > room - EDGE ? d.py - room + EDGE : 0;
    view().cancelAnimationFrame?.(d.frame);
    if (by !== 0) {
      d.frame = view().requestAnimationFrame(() => {
        const was = view().scrollY;
        view().scrollBy(0, by / 4);
        if (view().scrollY !== was) follow();
      });
    }
  };
  if (edit) {
    host.addEventListener("pointerdown", (e) => {
      drop(false);
      dragged = false;
      const t = e.target;
      const key2 = keyOf(t);
      if (!key2 || e.button !== 0 || !e.isPrimary || t.closest(".cs-up, .cs-down")) return;
      drag = {
        li: tiles.get(key2),
        key: key2,
        id: e.pointerId,
        x: e.clientX,
        y: e.clientY,
        px: e.clientX,
        py: e.clientY,
        scroll: 0,
        boxes: [],
        wide: false,
        to: 0,
        lifted: false,
        timer: 0,
        frame: 0
      };
      if (e.pointerType === "touch") drag.timer = setTimeout(lift, HOLD_MS);
    });
    const move = (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      [drag.px, drag.py] = [
        e.clientX,
        e.clientY
      ];
      if (drag.lifted) return follow();
      if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < STILL) return;
      if (e.pointerType === "touch") drop(false);
      else lift();
    };
    view().addEventListener("pointermove", move);
    view().addEventListener("pointerup", (e) => {
      if (drag && e.pointerId === drag.id) drop(true);
    });
    view().addEventListener("pointercancel", (e) => {
      if (drag && e.pointerId === drag.id) drop(false);
    });
    host.addEventListener("dragstart", (e) => e.preventDefault());
    host.addEventListener("contextmenu", (e) => {
      if (drag?.lifted) e.preventDefault();
    });
    host.addEventListener("touchmove", (e) => {
      if (drag?.lifted && e.cancelable) e.preventDefault();
    }, {
      passive: false
    });
  }
  const key = (e) => {
    if (e.defaultPrevented || typing(e)) return false;
    if (e.key === "Escape" && drag) {
      drop(false);
      return true;
    }
    if (drag?.lifted) return false;
    const on = list.picked;
    const ctrl = e.ctrlKey || e.metaKey;
    if (edit && ctrl && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "z") {
      return list.undo() !== "";
    }
    if (!on || ctrl || e.shiftKey) return false;
    const back = e.key === "ArrowLeft" || e.key === "ArrowUp";
    const ahead = e.key === "ArrowRight" || e.key === "ArrowDown";
    const by = back ? -1 : ahead ? 1 : 0;
    const end = e.key === "Home" ? 0 : e.key === "End" ? list.items.length - 1 : -1;
    if (e.altKey) {
      if (!edit || by === 0 && end < 0) return false;
      list.move(on.key, end >= 0 ? end : list.at(on.key) + by);
      show();
      return true;
    }
    if (edit && e.key === "Delete") {
      list.take(on.key);
      show();
      return true;
    }
    if (!host.contains(doc.activeElement)) return false;
    if (by !== 0) list.walk(by);
    else if (end >= 0) list.pick(list.items[end].key);
    else return false;
    pickButton()?.focus({
      preventScroll: true
    });
    show();
    return true;
  };
  list.changed(draw);
  draw();
  return {
    draw,
    key
  };
}

// ts/cliptrim.ts
var LONG = 300;
var NEAR = 30;
function mountTrim(host, list, o) {
  const doc = host.ownerDocument;
  const edit = o.edit !== false;
  const { player } = o;
  const room = o.room ?? 3;
  const el = (tag, cls) => {
    const n = doc.createElement(tag);
    n.className = cls;
    return n;
  };
  host.replaceChildren();
  host.classList.add("ct");
  const track = el("div", "ct-track");
  const pics = el("div", "ct-pics");
  const head = el("i", "ct-head");
  const now = el("i", "ct-now");
  const row = el("div", "ct-marks");
  const handle = (side) => {
    const h = el("div", `ct-end ct-${side}`);
    h.setAttribute("role", "slider");
    h.setAttribute("tabindex", edit ? "0" : "-1");
    h.setAttribute("aria-label", side === "start" ? o.start : o.end);
    return h;
  };
  const ends = {
    start: handle("start"),
    end: handle("end")
  };
  track.append(pics, el("i", "ct-off ct-before"), el("i", "ct-off ct-after"), head, el("i", "ct-frame"), now);
  if (edit) track.append(ends.start, ends.end);
  host.append(track, row);
  const stores = /* @__PURE__ */ new Map();
  const asked = /* @__PURE__ */ new Map();
  const dumb = /* @__PURE__ */ new Set();
  const store = (source) => {
    let s = stores.get(source);
    if (!s) stores.set(source, s = new Marks());
    return s;
  };
  const need = (source, from, to) => {
    from = Math.max(from, 0);
    if (!o.marks || dumb.has(source) || store(source).knows(from, to)) return Promise.resolve();
    const id = `${source} ${from} ${to}`;
    let p = asked.get(id);
    if (!p) {
      const read = o.marks;
      p = (async () => {
        try {
          store(source).add(from, to, await read(source, from, to));
        } catch {
          if (dumb.has(source)) return;
          dumb.add(source);
          o.told?.({
            what: "marks",
            why: "failed"
          });
        }
      })().finally(() => asked.delete(id));
      asked.set(id, p);
    }
    return p;
  };
  const free = (c, side) => !o.marks || !!o.loose?.(c, side);
  const snap = async (c, side, t) => {
    if (free(c, side)) return t;
    await need(c.source, t, t);
    const m = store(c.source);
    return (side === "start" ? m.before(t) : m.after(t)) ?? t;
  };
  let shown = {
    key: 0,
    source: "",
    a: 0,
    b: 1
  };
  const fit = (c) => {
    const long = c.end - c.start;
    const beside = Math.max(long / 4, room);
    const last = list.length(c.source) || Infinity;
    const left = c.start - shown.a, right = shown.b - c.end;
    const good = shown.key === c.key && shown.source === c.source && (left >= beside / 3 || shown.a === 0 && left >= 0) && (right >= beside / 3 || shown.b === last && right >= 0) && long / (shown.b - shown.a) > 0.3;
    if (good) return;
    shown = {
      key: c.key,
      source: c.source,
      a: Math.max(c.start - beside, 0),
      b: Math.min(c.end + beside, last)
    };
  };
  const share = (t) => (t - shown.a) / (shown.b - shown.a) * 100;
  const within = (t) => Math.min(Math.max(share(t), 0), 100);
  let pull = null;
  let loose = 0;
  const place = (c) => {
    const at = {
      start: c.start,
      end: c.end
    };
    if (pull?.side) at[pull.side] = pull.t;
    track.style.setProperty("--cs-a", `${within(at.start)}%`);
    track.style.setProperty("--cs-b", `${within(at.end)}%`);
    for (const side of [
      "start",
      "end"
    ]) {
      const h = ends[side];
      h.setAttribute("aria-valuemin", "0");
      h.setAttribute("aria-valuemax", String(list.length(c.source) || Math.ceil(shown.b)));
      h.setAttribute("aria-valuenow", String(at[side]));
      h.setAttribute("aria-valuetext", o.time(at[side]));
    }
  };
  const playhead = () => {
    const c = list.picked;
    const t = c && player.time ? player.time(c.source) : null;
    now.hidden = t === null || t < shown.a || t > shown.b;
    if (t !== null) now.style.left = `${within(t)}%`;
  };
  const pictures = (c) => {
    if (!o.picture) return;
    const n = (host.clientWidth || 1e3) < 560 ? 6 : 12;
    while (pics.children.length > n) pics.lastElementChild.remove();
    while (pics.children.length < n) {
      const img = doc.createElement("img");
      img.alt = "";
      img.setAttribute("draggable", "false");
      pics.append(img);
    }
    [
      ...pics.children
    ].forEach((img, i) => {
      const t = shown.a + (shown.b - shown.a) * (i + 0.5) / n;
      const src = o.picture(c.source, Math.round(t * 10) / 10);
      if (src && img.getAttribute("src") !== src) img.setAttribute("src", src);
      img.hidden = !src;
    });
  };
  const ticks = (c) => {
    row.replaceChildren();
    const m = store(c.source);
    const all = m.between(shown.a, shown.b);
    const own = [
      c.start,
      c.end
    ];
    const mine = (t) => own.some((x) => Math.abs(x - t) < 2e-3);
    const some = all.length > (host.clientWidth || 1e3) / 5 ? all.filter(mine) : all;
    row.append(...some.map((t) => {
      const i = el("i", mine(t) ? "ct-mark ct-own" : "ct-mark");
      i.style.left = `${share(t)}%`;
      return i;
    }));
    const next = o.marks && o.loose?.(c, "start") && !o.tied?.(c, "start") ? m.after(c.start) : null;
    loose = next === null ? 0 : Math.max(Math.min(next, c.end) - c.start, 0);
    head.hidden = loose < 1e-3;
    head.style.left = `${within(c.start)}%`;
    head.style.width = `${within(c.start + loose) - within(c.start)}%`;
  };
  const draw = () => {
    const c = list.picked;
    host.classList.toggle("ct-none", !c);
    if (!c) {
      o.drawn?.();
      return;
    }
    if (!pull) fit(c);
    place(c);
    playhead();
    if (pull) return;
    ticks(c);
    const { source } = c;
    const parts = shown.b - shown.a <= LONG ? [
      need(source, shown.a, shown.b)
    ] : [
      need(source, c.start - NEAR, c.start + NEAR),
      need(source, c.end - NEAR, c.end + NEAR)
    ];
    const had = store(source).size;
    pictures(c);
    o.drawn?.();
    Promise.all(parts).then(() => {
      const c2 = list.picked;
      if (pull || c2?.source !== source || store(source).size === had) return;
      ticks(c2);
      o.drawn?.();
    });
  };
  const give = async (side, t, to, run) => {
    const c = list.picked;
    if (!c || !edit || !Number.isFinite(t)) return;
    const got = await to(c);
    if (list.at(c.key) < 0) return;
    if (side === "start") list.setStart(c.key, got, run);
    else list.setEnd(c.key, got, run);
    draw();
    const is = list.items[list.at(c.key)];
    if (is && side === "start" && !player.playing?.()) player.seek?.(is.source, is.start);
    if (is) o.told?.({
      what: "put",
      side,
      asked: t,
      got: is[side]
    });
  };
  const inside = (c, side, t) => {
    const last = list.length(c.source) || Infinity;
    return side === "start" ? Math.min(Math.max(t, 0), c.end - list.shortest) : Math.max(Math.min(t, last), c.start + list.shortest);
  };
  const put = (side, t, run = "") => give(side, t, (c) => snap(c, side, inside(c, side, t)), run);
  const step = async (side, by) => {
    const c = list.picked;
    if (!c) return;
    const from = c[side];
    let to = from + by * (o.step ?? 0.1);
    if (!free(c, side)) {
      const beyond = from + by * 2e-3;
      await need(c.source, beyond, beyond);
      const m = store(c.source);
      const next = by < 0 ? m.before(beyond) : m.after(beyond);
      if (next === null && !dumb.has(c.source)) return;
      to = next ?? to;
    }
    if (Math.abs(inside(c, side, to) - to) > 2e-3) return;
    await give(side, to, () => to, "key");
  };
  const standing = () => {
    const c = list.picked;
    return c && player.time ? player.time(c.source) : null;
  };
  const here = async (side) => {
    const t = standing();
    if (t !== null) await put(side, t);
  };
  const split = async () => {
    const c = list.picked;
    const t = standing();
    if (!c || t === null || !edit) return;
    let at = t;
    if (!free(c, "start")) {
      await need(c.source, t, t);
      const m = store(c.source);
      at = markNear([
        m.before(t),
        m.after(t)
      ].filter((x) => x !== null), t);
    }
    if (list.at(c.key) < 0) return;
    o.told?.({
      what: "split",
      why: list.split(c.key, at)
    });
  };
  const play = (whole = false) => {
    const c = list.picked;
    if (!c) return;
    if (!whole && player.playing?.()) return player.stop?.();
    const t = whole ? null : standing();
    const inside2 = t !== null && t > c.start && t < c.end - 0.05;
    player.play(c.source, inside2 ? t : c.start, c.end);
  };
  const gaps = () => {
    const c = list.picked;
    if (!c || !o.marks) return {
      start: 0,
      end: 0
    };
    const m = store(c.source);
    const held = (side) => !free(c, side) && !o.tied?.(c, side);
    const a = !held("start") || !m.knows(c.start, c.start) ? null : m.before(c.start);
    const b = !held("end") || !m.knows(c.end, c.end) ? null : m.after(c.end);
    return {
      start: a === null ? 0 : c.start - a,
      end: b === null ? 0 : b - c.end
    };
  };
  const timeAt = (x) => {
    const r = track.getBoundingClientRect();
    return shown.a + (x - r.left) / (r.width || 1) * (shown.b - shown.a);
  };
  const view = () => doc.defaultView;
  const follow = () => {
    const c = list.picked;
    if (!pull || !c) return;
    const r = track.getBoundingClientRect();
    const last = list.length(c.source) || Infinity;
    const [low, high] = [
      pull.x < r.left + 6,
      pull.x > r.right - 6
    ];
    const t = low && shown.a === 0 ? 0 : high && shown.b === last ? last : timeAt(pull.x) + pull.off;
    pull.t = pull.side ? inside(c, pull.side, t) : Math.min(Math.max(t, shown.a), shown.b);
    player.seek?.(c.source, pull.t);
    place(c);
    playhead();
    const more = (shown.b - shown.a) / 60;
    view().cancelAnimationFrame(pull.frame);
    if (!pull.side) return;
    if (low && shown.a > 0) shown.a = Math.max(shown.a - more, 0);
    else if (high && shown.b < last) shown.b = Math.min(shown.b + more, last);
    else return;
    pull.frame = view().requestAnimationFrame(follow);
  };
  const letGo = (keep) => {
    const p = pull;
    if (!p) return;
    pull = null;
    view().cancelAnimationFrame(p.frame);
    host.classList.remove("ct-pulled");
    if (keep && p.side) put(p.side, p.t);
    else draw();
  };
  track.addEventListener("pointerdown", (e) => {
    const c = list.picked;
    if (!c || e.button !== 0 || !e.isPrimary) return;
    const h = e.target.closest(".ct-end");
    const side = h ? h === ends.start ? "start" : "end" : null;
    if (!side && !player.seek) return;
    e.preventDefault();
    if (side) ends[side].focus({
      preventScroll: true
    });
    if (player.playing?.()) player.stop?.();
    pull = {
      side,
      t: 0,
      id: e.pointerId,
      off: side ? c[side] - timeAt(e.clientX) : 0,
      x: e.clientX,
      frame: 0
    };
    host.classList.add("ct-pulled");
    follow();
  });
  view()?.addEventListener("pointermove", (e) => {
    if (e.pointerId !== pull?.id) return;
    pull.x = e.clientX;
    follow();
  });
  view()?.addEventListener("pointerup", (e) => {
    if (e.pointerId === pull?.id) letGo(true);
  });
  view()?.addEventListener("pointercancel", (e) => {
    if (e.pointerId === pull?.id) letGo(false);
  });
  for (const h of [
    ends.start,
    ends.end
  ]) {
    h.addEventListener("touchstart", (e) => {
      if (e.cancelable) e.preventDefault();
    }, {
      passive: false
    });
  }
  let space = false;
  doc.addEventListener("keyup", (e) => {
    if (e.key === " " && space) e.preventDefault();
    space = false;
  });
  const key = (e) => {
    if (e.defaultPrevented || typing(e) || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || !list.picked) return false;
    const t = e.target;
    const side = t === ends.start ? "start" : t === ends.end ? "end" : null;
    switch (e.key) {
      case "ArrowLeft":
      case "ArrowRight":
        if (!side) return false;
        step(side, e.key === "ArrowLeft" ? -1 : 1);
        return true;
      case "Escape":
        if (!pull) return false;
        letGo(false);
        return true;
      case " ":
        if (t?.closest?.("button, a, summary, input") && !t.closest(".cs-pick")) return false;
        space = true;
        if (!e.repeat) play();
        return true;
    }
    if (!edit || e.repeat || !player.time) return false;
    switch (e.key.toLowerCase()) {
      case "q":
        here("start");
        return true;
      case "w":
        here("end");
        return true;
      case "s":
        split();
        return true;
    }
    return false;
  };
  let on = list.picked?.key ?? 0;
  list.changed((why) => {
    const c = list.picked;
    const other = (c?.key ?? 0) !== on;
    on = c?.key ?? 0;
    const plays = player.playing?.() ?? false;
    if (!c) player.stop?.();
    else if (other && plays && why !== "split") player.play(c.source, c.start, c.end);
    else if (other && !plays) player.seek?.(c.source, c.start);
    else if (plays) player.until?.(c.end);
    draw();
  });
  player.watch?.(playhead);
  if (typeof ResizeObserver !== "undefined") {
    let was = 0;
    new ResizeObserver(() => {
      if (Math.abs(host.clientWidth - was) < 20) return;
      was = host.clientWidth;
      draw();
    }).observe(host);
  }
  draw();
  if (list.picked) player.seek?.(list.picked.source, list.picked.start);
  return {
    draw,
    key,
    put,
    step,
    here,
    play,
    split,
    loose: () => loose,
    gaps
  };
}
export {
  ClipList,
  Marks,
  clock,
  markAfter,
  markBefore,
  markNear,
  mountStrip,
  mountTrim,
  placeAt,
  readClock,
  typing
};
