// The panel of a journey (D-252): play and pause, one place back or forward, the speed, and their keys. The countries of a year and the
// days of a trip share it; map.js says whose it is.
"use strict";

const SLOW = 3000, FAST = 200;       // milliseconds that a picture of the journey is the newest, at both ends of the slider
const SPEED = 40;         // where it stands at first: one second

// -> {owner, start, pause, leave, again}. An owner is {does, files, onStart(), ready(), make({pace, onEnd}) -> the journey, onEnd(box), onLeave()}:
// `does` names the button, `files` are loaded with the first press, `ready` may wait for data.
function mountPlaybar({ play, back, on, speed, arrival }) {
  let of = null, film = null, playing = false, over = false;

  // The slider goes from SLOW to FAST in equal shares: half of it is not half of the time, or all of the slow
  // speeds would lie in its first third.
  const pace = () => SLOW * (FAST / SLOW) ** (speed.value / 100);
  const tellSpeed = () => speed.setAttribute("aria-valuetext", say("{n} seconds a picture", { n: (pace() / 1000).toFixed(1) }));

  function label() {
    document.body.classList.toggle("plays", playing);
    document.body.classList.toggle("on-way", Boolean(film));
    const does = say(playing ? "Pause" : film ? "Go on" : over ? "Play again" : of ? of.does : "Play the journey");
    play.setAttribute("aria-label", does);
    play.title = does;
    play.querySelector("path").setAttribute("d", playing ? "M1.8 1h2.3v8H1.8zM5.9 1h2.3v8H5.9z" : "M2 1l7 4-7 4z");
    back.hidden = on.hidden = !film;
  }

  function owner(next) {
    leave();
    of = next;
    label();
  }

  async function start() {
    const mine = of;
    if (!mine) return;
    playing = true;
    mine.onStart();
    label();
    try {
      await Promise.all(mine.files.map(loadLater));
      if (mine.ready) await mine.ready();
    } catch (_) { if (of === mine) pause(); return; }
    if (!playing || of !== mine) return;            // pressed again before it was there
    film = film || mine.make({ pace, onEnd: (box) => { playing = false; film = null; over = true; mine.onEnd(box); label(); } });
    film.play();
    label();
  }

  function pause() {
    playing = false;
    if (film) film.pause();
    label();
  }

  // Off the globe with its pictures: another year, another trip, the other view.
  function leave() {
    const was = film;
    pause();
    film = null;
    over = false;
    if (was) was.clear();
    if (was && of.onLeave) of.onLeave();
    arrival.hidden = true;
    label();
  }

  const step = (by) => { if (film) film.step(by); };

  play.addEventListener("click", () => (playing ? pause() : start()));
  for (const b of [back, on]) b.title = b.getAttribute("aria-label");      // translated by now
  back.addEventListener("click", () => step(-1));
  on.addEventListener("click", () => step(1));
  document.addEventListener("keydown", (e) => {              // before the map, which would move with the arrows
    const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key], where = e.target.closest ? e.target : document.body;
    if (!film || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || where.closest("input, select, textarea, dialog")) return;
    if (!by && (e.key !== " " || where.closest("button, a, summary"))) return;
    e.preventDefault();
    e.stopPropagation();
    if (by) step(by); else if (playing) pause(); else start();
  }, true);
  speed.value = localStorage.getItem("journey-speed") || SPEED;
  speed.addEventListener("input", () => {
    localStorage.setItem("journey-speed", speed.value);
    tellSpeed();
    if (film) film.hurry();
  });
  tellSpeed();
  label();
  return { owner, start, pause, leave, again: () => { if (film) film.again(); } };
}
