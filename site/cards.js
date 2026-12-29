// Cards of chosen moments and rows of challenges, shared by the pages of moments, trips and years.
"use strict";

const REST_MS = 300;    // the pointer rests this long on a picture before its clip runs

// {card, rest}: `card(moment)` makes one, `rest()` stops the clip that runs.
function momentCards(videos, trips) {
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

  function picture(m, v) {
    const b = elem("button", "clip");
    b.type = "button";
    b.setAttribute("aria-label", say("Play the clip: {title}, {length}", { title: m.title, length: plural(m.len, "second") }));
    const img = elem("img");
    img.src = `data/clips/${m.clip}.jpg`;
    img.alt = "";
    img.loading = "lazy";
    b.append(img, elem("span", "clip-len", fmtTs(m.len).slice(3)));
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
    b.addEventListener("click", () => { rest(); openClip(v, m.t, m.title, `data/clips/${m.clip}.mp4`, b); });
    return b;
  }

  // --- one card ----------------------------------------------------------------------

  function card(m) {
    const v = videos[m.v], trip = tripOf(m);
    const box = elem("article", "card panel");
    const day = trip && trip.videos[m.v].day;
    const text = elem("div", "card-text");
    const foot = elem("div", "card-foot");
    if (v.rm) foot.append(elem("span", "side-meta", say("removed from YouTube, text kept")));
    else foot.append(videoLink(v, m.t, "", say("Open at {time}", { time: fmtTs(m.t) })), playButton(v, m.t, m.title, true));
    if (!v.rm) foot.append(keepButton(v, m.t, m.title, m.len), copyButton(v, m.t, m.title),
      changeButton(say("Suggest a change"), { kind: "moment", v, t: m.t, title: m.title, tags: m.tags, seconds: m.len,
        about: trip ? onDay(trip.title, day) : streamName(v).name }, () => box));
    text.append(elem("h3", "", m.title),
      elem("div", "side-meta", [trip ? onDay(trip.title, day) : "",
        v.date || "", (m.tags || []).join(", ")].filter(Boolean).join(" - ")), foot);
    text.title = v.title;
    if (m.clip) box.appendChild(picture(m, v));      // of the moment itself; the other is the stream's
    else if (v.pic || m.at) box.appendChild(streamPicture(m.v, v, { t: m.t, length: false, own: Boolean(m.at) }));
    box.appendChild(text);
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
