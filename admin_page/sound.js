// The sound of a stream that lies on this computer (D-142), steered by the same names as YouTube's
// player (makePlayer in player.js), so whoever plays a line need not know which of the two it is.
"use strict";

// `box` is where the bar goes; `changed` is called whenever something moves; `broken` when the file
// is gone or this browser can not play it.
function makeSound(box, video, changed, broken) {
  const audio = el("audio", { controls: true, preload: "metadata", src: `sound/${video}`, ariaLabel: "Sound of this stream" });
  const p = { local: true, video: null, speaks: true, silent: false, playing: false, at: 0, until: null };
  let aim = null, over = false;                           // `aim`: where play() sent it

  function told() {
    if (over) return;
    p.playing = !audio.paused && !audio.ended;
    p.at = audio.currentTime;
    if (p.playing) p.video = video;                       // the first press may be on the bar itself
    if (p.until != null && p.playing && !audio.seeking && p.at >= p.until) {      // on its way elsewhere: "seeking" below says where to
      p.until = null;
      audio.pause();
    }
    changed();
  }
  for (const name of ["play", "pause", "seeked", "timeupdate", "ended"]) audio.addEventListener(name, told);
  audio.addEventListener("seeking", () => {
    // somewhere else than it was sent: the bar was dragged, and the end of the line does not hold any more
    if (aim == null || Math.abs(audio.currentTime - aim) > 0.3) p.until = null;
  });
  audio.addEventListener("error", () => { if (!over) broken(); });
  box.replaceChildren(audio);

  return Object.assign(p, {
    play(_, t, until = null) {
      p.video = video;
      p.until = until;
      p.at = Math.max(0, t);
      aim = p.at;
      audio.currentTime = p.at;
      audio.play().catch(() => {});                       // paused again before it began; an error has its own event
    },
    pause: () => (audio.paused ? audio.play().catch(() => {}) : audio.pause()),
    speed(rate) { audio.playbackRate = rate; },
    stop() {
      over = true;
      audio.pause();
      audio.removeAttribute("src");
      audio.load();                                       // lets the connection go
      box.replaceChildren();
      Object.assign(p, { video: null, playing: false, until: null });
    },
  });
}

