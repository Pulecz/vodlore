// "Live now" (D-218, D-246). A small file beside the site says when its server last looked at Twitch, Kick and YouTube, and
// since when the channel is live there. It is not below data/, since it changes all the time. A file that is not there, broken or older
// than five minutes says nothing, and so does the page.
const LIVE_OLD = 300, LIVE_AGAIN = 120;      // seconds
const LIVE_SAME = 600;                       // streams that began so near to each other are one stream at several places
const LIVE_AT = [["twitch", "Twitch", "https://www.twitch.tv/"], ["kick", "Kick", "https://kick.com/"], ["youtube", "YouTube", "https://www.youtube.com/@", "/live"]];

// `names`: {twitch: "name", kick: "name", youtube: "name"} as the operator wrote them; in the order in which the page shows them.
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

  // [{key, name, href, seconds}] of the places where the channel is live. `now`: the clock of the server, since a visitor's may be wrong.
  // A place that gives no answer for a while stays when it was live and the same stream still runs at another one: YouTube refuses the
  // server now and then, and its link was gone in the middle of a stream.
  function liveOn(said, now) {
    const isLive = (s) => Boolean(s) && Number.isFinite(s.at) && Number.isFinite(s.since), isNew = (s) => Math.abs(now / 1000 - s.at) <= LIVE_OLD;
    const at = new Map(LIVE_AT.map(([key, name, href, end = ""]) => [key, { name, href: href + encodeURIComponent(names[key]) + end }]));
    return Object.keys(names).filter((key) => at.has(key)).flatMap((key) => {
      const s = said[key], runs = isLive(s) && (isNew(s) || s.at * 1000 < now && Object.values(said).some((o) => isLive(o) && isNew(o) && Math.abs(o.since - s.since) <= LIVE_SAME));
      return runs ? [{ key, ...at.get(key), seconds: Math.max(0, now / 1000 - s.since) }] : [];
    });
  }

  function link(on, text) {
    return Object.assign(elem("a", "", text), { href: on.href, target: "_blank", rel: "noopener noreferrer" });
  }

  function draw(on) {
    const old = document.getElementById("live-now"), field = document.querySelector("#hello #find");      // the first page
    const nameOf = (a) => a.getAttribute("aria-label") || a.textContent, at = document.activeElement && document.activeElement.closest(":is(#live-now, #live-line) a"), held = at && nameOf(at);
    if (old) old.remove();
    if (document.getElementById("live-line")) document.getElementById("live-line").remove();
    if (!on.length) return;
    if (field) {                                      // the line has a link to each, so there is no badge
      const places = elem("span");
      places.append(...on.flatMap((x, i) => {
        const a = link(x, x.name);
        a.prepend(signOf(x.key));
        return [i ? " " : "", a];
      }));
      const line = elem("p");
      line.id = "live-line";
      line.append(elem("span", "live-dot"), ...sayParts("Live now for {time}: {places}", { time: spanText(Math.max(60, Math.floor(on[0].seconds / 60) * 60)), places }));
      field.before(line);
    } else {
      const badge = elem("div"), short = elem("a", "short", say("Live"));      // a phone has no room for three signs: it goes to the line
      badge.id = "live-now";
      short.href = "index.html";
      badge.append(elem("span", "live-dot"), elem("span", "long", say("Live now")), short, ...on.map((x) => {
        const a = link(x, "");
        a.append(signOf(x.key));
        a.title = say("Live now: {place}", { place: x.name });
        a.setAttribute("aria-label", a.title);
        return a;
      }));
      document.querySelector("header h1").after(badge);
    }
    if (held) [...document.querySelectorAll(":is(#live-now, #live-line) a")].find((a) => nameOf(a) === held)?.focus({ preventScroll: true });
  }

  document.addEventListener("visibilitychange", () => { if (!document.hidden && Date.now() - asked > LIVE_AGAIN * 1000) ask(); });
  ask();
}
