// "Live now" (D-218). A small file beside the site says when its server last asked Twitch and Kick, and since when the
// channel is live there. It is not below data/, since it changes each minute. A file that is not there, broken or older
// than three minutes says nothing, and so does the page.
const LIVE_OLD = 180, LIVE_AGAIN = 120;      // seconds
const LIVE_AT = [["twitch", "Twitch", "https://www.twitch.tv/"], ["kick", "Kick", "https://kick.com/"]];

// `names`: {twitch: "name", kick: "name"} as the operator wrote them; the first one that is live gets the badge.
function mountLive(names) {
  let asked = 0, timer = 0;

  async function ask() {
    clearTimeout(timer);
    timer = setTimeout(ask, LIVE_AGAIN * 1000);
    if (document.hidden) return;                       // nobody looks: the next look asks
    asked = Date.now();
    let on = [];
    try {
      const r = await fetch("live.json", { cache: "no-store", credentials: "same-origin" });
      if (r.ok) on = liveOn(await r.json(), Date.parse(r.headers.get("Date")) || Date.now());
    } catch (_) { /* no answer is no news */ }
    draw(on);
  }

  // [{name, href, seconds}] of the places where the channel is live. `now`: the clock of the server, since a visitor's may be wrong.
  function liveOn(said, now) {
    const at = new Map(LIVE_AT.map(([key, name, href]) => [key, { name, href }]));
    return Object.keys(names).filter((key) => at.has(key)).flatMap((key) => {
      const s = said[key], seconds = s && Number.isFinite(s.since) ? Math.max(0, now / 1000 - s.since) : null;
      return s && Number.isFinite(s.at) && Math.abs(now / 1000 - s.at) <= LIVE_OLD && seconds !== null
        ? [{ name: at.get(key).name, href: at.get(key).href + encodeURIComponent(names[key]), seconds }] : [];
    });
  }

  function link(on, text) {
    return Object.assign(elem("a", "", text), { href: on.href, target: "_blank", rel: "noopener noreferrer" });
  }

  function draw(on) {
    const old = document.getElementById("live-now"), field = document.querySelector("#hello #find");      // the first page
    const held = document.activeElement && document.activeElement.closest("#live-now, #live-line") ? document.activeElement.id || document.activeElement.textContent : null;
    if (old) old.remove();
    if (document.getElementById("live-line")) document.getElementById("live-line").remove();
    if (!on.length) return;
    const badge = link(on[0], "");
    badge.id = "live-now";
    badge.append(elem("span", "live-dot"), elem("span", "long", say("Live now")), elem("span", "short", say("Live")));
    badge.setAttribute("aria-label", say("Live now: {place}", { place: on[0].name }));
    document.querySelector("header h1").after(badge);
    if (field) {
      const places = elem("span");
      places.append(...on.flatMap((x, i) => [i ? ", " : "", link(x, x.name)]));
      const line = elem("p");
      line.id = "live-line";
      line.append(elem("span", "live-dot"), ...sayParts("Live now for {time}: {places}", { time: spanText(Math.max(60, Math.floor(on[0].seconds / 60) * 60)), places }));
      field.before(line);
    }
    if (held) [...document.querySelectorAll("#live-now, #live-line a")].find((a) => (a.id || a.textContent) === held)?.focus({ preventScroll: true });
  }

  document.addEventListener("visibilitychange", () => { if (!document.hidden && Date.now() - asked > LIVE_AGAIN * 1000) ask(); });
  ask();
}
