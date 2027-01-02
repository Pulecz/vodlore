// "Ideas" (D-265): what this site can do today, what could be next, and an idea of one's own. The cards of what could be next are
// data/next.json; how many want one, what the streamer said, and the form come from the program below send/ when it answers (send.js).
"use strict";

const SIZES = { s: word("small"), m: word("medium"), l: word("large") };

(async function () {
  const [meta, videos, collections] = await Promise.all(["meta", "videos", "collections"].map((n) => loadData(`${n}.json`)));
  mountPage(meta, "Ideas", collections);
  const at = (id) => document.getElementById(id);
  if (features.ideas !== true) return at("ideas-page").replaceChildren(elem("p", "panel", say("This site has no list of ideas.")));
  const [a, next] = await Promise.all([archiveFacts(meta, videos, collections), loadData("next.json", [])]);

  // --- what it can do today, group by group; on a phone they are folded
  const wide = !window.matchMedia("(max-width: 640px)").matches;
  let n = 0;
  for (const [group, title] of GROUPS) {
    const some = featuresOf(a, group), box = elem("details", "panel can-do"), list = elem("ul"), head = elem("summary", "", say(title));
    if (!some.length) continue;
    n += some.length;
    box.open = wide;
    head.append(" ", elem("span", "side-meta", fmtN(some.length)));
    list.append(...some.map(canDo));
    box.append(head, list);
    at("today").append(box);
  }
  at("today-count").textContent = plural(n, "thing");

  function canDo(f) {
    const li = elem("li"), top = elem("div", "can-name"), [first] = f.go(a).filter(Boolean), how = pageLink(`help.html#how-${f.id}`, say("How it works"));
    how.className = "how";
    how.setAttribute("aria-label", `${say("How it works")}: ${say(f.name)}`);
    top.append(iconed(first ? pageLink(first[0], say(f.name)) : elem("span", "", say(f.name)), f.icon), ...(f.steps.length ? [how] : []));
    li.append(top, elem("p", "", f.what ? say(f.what) : f.go(a).map(([, name]) => name).join(", ")));
    return li;
  }

  // --- what could be next
  const RANK = { yes: 0, later: 2, no: 3 }, told = (i, key) => (i[language] || {})[key] || i[key];          // a card has its own words for each language
  function draw(ideas, more = () => [], who = null) {
    const mine = Boolean(who && who.picks), rank = (i) => RANK[i.pick] ?? 1;
    const seen = ideas.filter((i) => mine || i.pick !== "no").sort((x, y) => rank(x) - rank(y) || (y.want || 0) - (x.want || 0));
    for (const [id, some] of [["near", seen.filter((i) => i.size !== "l")], ["far", seen.filter((i) => i.size === "l")]]) {
      at(id).replaceChildren(...some.map((i) => card(i, more(i))));
      at(id).parentElement.hidden = !some.length;
    }
    at("next-count").textContent = plural(seen.length, "idea");
    at("may-pick").hidden = !mine;
  }

  function card(i, more) {
    const li = elem("li", "panel next-card"), top = elem("div", "can-name"), foot = elem("div", "idea-foot"), about = elem("p", "side-meta");
    if (i.pick) li.dataset.pick = i.pick;
    top.append(elem("h3", "", told(i, "name")));
    if (i.pick === "yes" || i.pick === "later") top.append(iconed(elem("span", "picked", say(i.pick === "yes" ? "Picked" : "Later")), i.pick === "yes" ? "check" : "calendar"));
    about.textContent = [i.size && say("Work: {size}", { size: say(SIZES[i.size]) }), told(i, "needs"), i.by && say("an idea of {name}", { name: i.by })].filter(Boolean).join(" \u00b7 ");
    li.append(top, ...(i.what ? [elem("p", "", told(i, "what"))] : []), ...(about.textContent ? [about] : []));
    const links = elem("p", "idea-links");
    links.append(...(i.robot ? [elem("span", "of-robot", `\u{1F916} ${say("idea of the robot")}`)] : []), ...(i.see ? [away(pageLink(i.see, told(i, "see_name")))] : []),
      ...(i.links || []).map((href) => away(pageLink(href, new URL(href).hostname))));
    if (links.childElementCount) li.append(links);
    foot.append(...more);
    if (more.length) li.append(foot);
    return li;
  }

  const away = (link) => (/^https:/.test(link.getAttribute("href")) ? Object.assign(link, { target: "_blank", rel: "noopener noreferrer nofollow" }) : link);
  draw(next);
  if (["#next", "#own"].includes(location.hash)) at(location.hash.slice(1)).scrollIntoView();      // what the site can do came after the browser had looked for them

  // --- an idea of one's own
  if (features.send !== true) { at("own").hidden = at("to-own").hidden = true; return undefined; }
  await loadLater("send.js");
  await mountSending(at("own"), FOR_THE_SITE, next, draw);
  return undefined;
})();
