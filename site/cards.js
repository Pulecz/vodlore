// Cards of chosen moments and rows of challenges, shared by the pages of moments, trips and years.
"use strict";

const REST_MS = 300;    // the pointer rests this long on a picture before its clip runs

// {card, rest}: `card(moment)` makes one, `rest()` stops the clip that runs. `landOf(id)`: the country of a stream, or "".
function momentCards(videos, trips, landOf = () => "") {
  const tripOf = (m) => trips.find((t) => t.videos[m.v]);

  // --- the clip on a card ------------------------------------------------------------
  // One <video> for the whole page. It moves to the card the pointer rests on and holds a
  // file only while it runs: a page of sixty of them would keep sixty connections open.
  const video = elem("video");
  video.muted = video.loop = video.playsInline = true;
  video.setAttribute("aria-hidden", "true");
  const told = elem("span", "clip-told", say("playing, no sound"));
  const done = elem("span", "clip-done");
  const still = window.matchMedia("(prefers-reduced-motion: reduce)");
  let waiting = 0;
  video.addEventListener("timeupdate", () => {
    done.style.width = `${(video.currentTime / video.duration * 100 || 0).toFixed(1)}%`;
  });

  function rest() {
    clearTimeout(waiting);
    if (!video.isConnected) return;
    stopVideo(video);
    for (const e of [video, told, done]) e.remove();
  }

  function picture(m, v, change) {
    const b = elem("button", "clip");
    b.type = "button";
    b.setAttribute("aria-label", say("Play the clip: {title}, {length}", { title: m.title, length: plural(m.len, "second") }));
    const img = elem("img");
    img.src = `data/clips/${m.clip}.jpg`;
    img.alt = "";
    img.loading = "lazy";
    b.append(img, playSign(elem("span", "play-round")), elem("span", "clip-len", fmtTs(m.len).slice(3)));
    const start = () => {
      rest();
      if (still.matches) return;
      waiting = setTimeout(() => {
        done.style.width = "0";
        video.src = `data/clips/${m.clip}.mp4`;
        b.append(video, told, done);
        video.play().catch(() => {});       // the pointer left before it began
      }, REST_MS);
    };
    b.addEventListener("pointerenter", (e) => { if (e.pointerType === "mouse") start(); });
    b.addEventListener("pointerleave", rest);
    b.addEventListener("click", () => { rest(); openClip(v, m.t, m.title, `data/clips/${m.clip}.mp4`, b, { change, seconds: m.len }); });
    return b;
  }

  // --- one card (D-209) --------------------------------------------------------------
  // Its picture plays it; beside the name two small signs. What a helper can say about it is in the
  // player, and on the card only where nothing plays here.

  function card(m) {
    const v = videos[m.v], trip = tripOf(m), where = trip ? onDay(trip.title, trip.videos[m.v].day) : landOf(m.v);
    const box = elem("article", "card panel"), line = elem("div", "card-line"), text = elem("div", "card-text"), signs = elem("div", "card-signs");
    const change = { kind: "moment", v, t: m.t, title: m.title, tags: m.tags, seconds: m.len, about: trip ? where : streamName(v).name };
    const plays = !v.rm && (m.clip || features.play_here !== false);
    text.append(elem("h3", "", m.title), elem("div", "side-meta", [v.date ? longDay(v.date) : "", where].filter(Boolean).join(", ")));
    if (v.rm) text.append(elem("div", "side-meta", say("removed from YouTube, text kept")));
    else signs.append(keepButton(v, m.t, m.title, m.len), copyButton(v, m.t, m.title), plays ? "" : changeButton(say("Suggest a change"), change, () => box));
    text.title = v.title;
    line.append(text, signs);
    if (m.clip) box.append(picture(m, v, change));            // of the moment itself; the other is the stream's
    else if (!v.rm) {
      const face = playPicture(m.v, v, m.t, m.title, { own: Boolean(m.at), sizes: "(max-width: 640px) 100vw, 320px", change, seconds: m.len });
      face.append(elem("span", "clip-len", fmtTs(m.t)));
      box.append(face);
    } else if (v.pic || m.at) box.append(streamPicture(m.v, v, { t: m.t, length: false, own: Boolean(m.at) }));
    box.append(line);
    return box;
  }

  return { card, rest };
}

// One challenge: what it was, how it ended, its moment. `v` is the stream of that moment, `when`
// says where it stands in time.
const SIGNS = { done: [word("done"), "M2 6l3 3 5-6"], failed: [word("failed"), "M3 3l6 6M9 3l-6 6"], open: [word("not finished"), "M3 6h6"] };

function challengeRow(c, v, when) {
  const li = elem("li", "challenge");
  const head = elem("div", "challenge-head");
  const [name, sign] = SIGNS[c.status];
  const is = elem("span", `is ${c.status}`);
  is.innerHTML = '<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path fill="none" ' +
    `stroke="currentColor" stroke-width="2" d="${sign}"></path></svg>`;
  is.append(elem("span", "", say(name)));
  head.append(elem("b", "", c.title), is);
  if (v) {
    const go = elem("span", "card-foot");
    if (v.rm) go.append(elem("span", "side-meta", say("removed from YouTube")));
    else go.append(videoLink(v, c.t, "", say("Open at {time}", { time: fmtTs(c.t) })), playButton(v, c.t, c.title, true));
    head.append(go);
  }
  li.append(head);
  if (when || c.note) {
    const line = elem("div", "side-meta");
    line.append(...[when, when && c.note && " ", c.note].filter(Boolean));
    li.append(line);
  }
  if (c.of) {
    const line = elem("div", "side-meta how-far");
    const bar = elem("div", "part-bar");
    bar.appendChild(elem("div")).style.width = `${Math.min(100, c.have / c.of * 100).toFixed(1)}%`;
    line.append(bar, elem("span", "", say("{n} of {all}", { n: c.have, all: fmtN(c.of) + (c.unit ? ` ${c.unit}` : "") })));
    li.append(line);
  }
  return li;
}
