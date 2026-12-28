// YouTube's player, steered by the messages of YouTube's own script, without loading that script
// (D-130). The admin's desk uses it to play single lines, the Moments page to play a list. The
// messages are not a promise of YouTube's: a player that stays silent is told by `silent`, and
// whoever uses this file must have a way without them.
"use strict";

const TUBE = "https://www.youtube-nocookie.com";
const SILENT_MS = 5000;

// `box` is where the player goes; `changed` is called after every message; `over` when the time
// that was asked for is played, without it the player pauses there. `title`: what a screen reader
// says; the desk has no other language, so this file never asks say.js.
function makePlayer(box, changed, over, title = "Player") {
  const p = { video: null, frame: null, speaks: false, silent: false, playing: false, at: 0, until: null, rate: 1 };
  let calling = 0, next = null, from = 0, arrived = false;

  function post(message) {
    if (p.frame.contentWindow) p.frame.contentWindow.postMessage(JSON.stringify({ id: 1, channel: "widget", ...message }), TUBE);
  }
  const command = (func, ...args) => post({ event: "command", func, args });

  function ended() {
    p.until = null;
    if (over) over();
    else command("pauseVideo");
  }

  window.addEventListener("message", (e) => {
    if (!p.frame || e.source !== p.frame.contentWindow || e.origin !== TUBE) return;
    let said;
    try {
      said = JSON.parse(e.data);
    } catch {
      return;
    }
    if (!p.speaks) {
      p.speaks = true;
      p.silent = false;
      clearInterval(calling);
      if (next % 1) command("seekTo", next, true);            // the address knows whole seconds only
      if (p.rate !== 1) command("setPlaybackRate", p.rate);
      next = null;
    }
    const info = said?.info || {};
    if (typeof info.playerState === "number") p.playing = info.playerState === 1 || info.playerState === 3;
    if (typeof info.currentTime === "number") {
      p.at = info.currentTime;
      // after a jump backwards the next message may still tell the old time
      if (p.until != null && p.at >= from - 10 && p.at < p.until) arrived = true;
      if (p.until != null && arrived && p.at >= p.until && p.playing) ended();
    }
    if (info.playerState === 0 && p.until != null && arrived) ended();
    changed();
  });

  // `end`: the player itself stops there, also one that says nothing
  function load(video, t, end) {
    clearInterval(calling);
    Object.assign(p, { video, speaks: false, silent: false, playing: true, at: t });
    next = t;
    const q = new URLSearchParams({ enablejsapi: 1, autoplay: 1, rel: 0, playsinline: 1, start: Math.floor(t), origin: window.location.origin });
    if (end) q.set("end", Math.ceil(end));
    const frame = document.createElement("iframe");
    Object.assign(frame, { title, allow: "autoplay; encrypted-media; fullscreen; picture-in-picture",
      allowFullscreen: true, referrerPolicy: "strict-origin-when-cross-origin", src: `${TUBE}/embed/${encodeURIComponent(video)}?${q}` });
    p.frame = frame;
    box.replaceChildren(frame);
    const since = performance.now();
    frame.addEventListener("load", () => {
      calling = setInterval(() => {
        if (p.frame !== frame || p.speaks) return clearInterval(calling);
        post({ event: "listening" });
        if (!p.silent && performance.now() - since > SILENT_MS) {
          p.silent = true;
          changed();
        }
      }, 250);
    });
    changed();
  }

  return Object.assign(p, {
    // `alone`: a player of its own for these seconds, which it can not leave
    play(video, t, until = null, alone = false) {
      from = Math.max(0, t);
      arrived = false;
      p.until = until;
      if (alone || p.video !== video || !p.speaks) return load(video, from, alone && until);
      command("seekTo", from, true);
      command("playVideo");
    },
    pause: () => command(p.playing ? "pauseVideo" : "playVideo"),
    speed(rate) {
      p.rate = rate;
      if (p.speaks) command("setPlaybackRate", rate);
    },
    stop() {
      clearInterval(calling);
      box.replaceChildren();
      Object.assign(p, { video: null, frame: null, speaks: false, silent: false, playing: false, until: null });
    },
  });
}
