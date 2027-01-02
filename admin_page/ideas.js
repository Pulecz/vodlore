// Ideas for the countries (T-128), on the page "Ideas": type one in or paste a message, change it, say that it
// was done. What is kept here has the yes of the team and goes to the site with the next "Put them on the site".
"use strict";

const IDEAS_HERE = 20;     // of the list at once
let thought = null;        // what the program said last: {ideas, world, long, links}
let ideaBox = null;        // its panel, kept while the page is drawn again, with all that is typed in it

async function readIdeas() {
  thought = await ask("ideas");
}

function ideasPanel() {
  ideaBox ||= makeIdeas();
  ideaBox.draw();
  return ideaBox.box;
}

// The parts of a pasted message: a first line like "Mika - 12/28/2026 3:14 PM" is whose idea it is.
function takeApart(text, world) {
  const lines = text.trim().split("\n"), head = lines.length > 1 && /^(.{1,40}?)\s+[\u2014-]\s+.*\d/.exec(lines[0]);
  const body = (head ? lines.slice(1) : lines).join(" "), links = (body.match(/https:\/\/[^\s<>"']+/g) || []).map((x) => x.replace(/[).,!?;]+$/, ""));
  const low = ` ${body.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ")} `;
  const land = world.map(([, name]) => name).filter((name) => low.includes(` ${name.toLowerCase()} `)).sort((a, b) => b.length - a.length)[0] || "";
  return { by: head ? head[1] : "", links: [...new Set(links)], what: links.reduce((s, x) => s.replace(x, " "), body).replace(/\s+/g, " ").trim(), land };
}

function makeIdeas() {
  let ref = null, all = false;                 // the block of the idea that is changed; the whole list
  const input = (id, props = {}) => el("input", { type: "text", id, autocomplete: "off", ...props });
  const paste = el("textarea", { id: "idea-paste", rows: 2 }), what = el("textarea", { id: "idea-what", rows: 2 }), links = el("textarea", { id: "idea-links", rows: 2, placeholder: "https://" });
  const name = input("idea-name"), land = input("idea-country"), local = input("idea-local"), by = input("idea-by");
  land.setAttribute("list", "idea-lands");
  const lands = el("datalist", { id: "idea-lands" }), list = el("ul", { className: "list", id: "ideas" }), more = el("div"), find = input("idea-find", { type: "search" });
  const ask_ = input("guide-find", { type: "search", placeholder: "a town or a sight" }), where_ = input("guide-country"), shelf = el("ul", { className: "list", id: "guide" }), said = el("p", { className: "muted small", role: "status" });
  where_.setAttribute("list", "idea-lands");
  const count = el("span", { className: "muted small" }), title = el("h3", {}, "A new one");
  const code = () => thought.world.find(([, n]) => n.toLowerCase() === land.value.trim().toLowerCase())?.[0] || "";
  const save = doing("Keep it", () => send("idea", { ref, country: code(), name: name.value, what: what.value, links: links.value, local: local.value, by: by.value }, ref ? "The change is saved." : "Kept.", clear), { id: "idea-save", className: "go" });
  const leave = button("Never mind", () => { clear(); name.focus(); }, { id: "idea-leave", hidden: true });

  paste.addEventListener("input", () => {
    if (!paste.value.trim()) return;
    const got = takeApart(paste.value, thought.world);
    what.value = got.what.slice(0, thought.long.what);
    links.value = got.links.slice(0, thought.links).join("\n");
    if (got.by) by.value = got.by;
    if (got.land) land.value = got.land;
  });
  find.addEventListener("input", rows);
  const look = doing("Look", async () => {
    const only = where_.value.trim(), c = only && thought.world.find(([, n]) => n.toLowerCase() === only.toLowerCase())?.[0];
    if (only && !c) { shelf.replaceChildren(); said.textContent = "Write the name of a country from the list, or leave it empty."; return where_.focus(); }
    const { sights, from } = await ask(`guide?${new URLSearchParams({ q: ask_.value, ...(c && { c }) })}`);
    shelf.replaceChildren(...sights.map(sight));
    said.textContent = sights.length ? `${plural(sights.length, "sight")}, the best first. ${from}` : "The guide has nothing by that name. Try the town alone.";
  }, { id: "guide-look" });
  for (const f of [ask_, where_]) f.addEventListener("keydown", (e) => { if (e.key === "Enter") look.click(); });

  // One of the guide: a press fills the form above, and the reason is left to a person.
  function sight(s) {
    return el("li", { className: "suggestion" }, el("div", { className: "row" }, el("div", { className: "text" }, el("span", {}, el("b", {}, s.name), `, ${s.article}, ${s.land}`), el("span", { className: "small" }, s.what)),
      el("a", { href: s.link, target: "_blank", rel: "noopener noreferrer" }, "Read"), button("Take it", () => {
        clear();
        name.value = s.name.slice(0, thought.long.name);
        land.value = s.land;
        links.value = s.link;
        what.focus();
      }, { ariaLabel: `Take ${s.name}` })));
  }

  function clear() {
    ref = null;
    for (const f of [paste, name, land, what, links, local, by]) f.value = "";
    show();
  }

  function show() {
    title.textContent = ref ? `Change "${ref.name}"` : "A new one";
    save.textContent = ref ? "Save the change" : "Keep it";
    leave.hidden = !ref;
    paste.closest("label").hidden = Boolean(ref);
  }

  function change(i) {
    ref = i.ref;
    name.value = i.name;
    land.value = i.land;
    what.value = i.what;
    links.value = i.links.join("\n");
    local.value = i.local;
    by.value = i.by;
    show();
    name.focus();
  }

  async function send(route, asked, text, then) {
    const said = await ask(route, asked);
    thought = said;
    then?.();
    draw();
    tell(text, false, said.saved ? async () => {
      const state = await ask("undo", { ids: [said.saved] });
      await readIdeas();
      draw();
      keep(state);
    } : null);
    keep(await ask("state"));
  }

  function row(i) {
    const li = el("li", { className: "suggestion" }), rest = [i.robot && "an idea of the robot", i.by && `an idea of ${i.by}`, i.links.length ? plural(i.links.length, "link") : "", i.local].filter(Boolean).join(", ");
    const link = el("input", { type: "text", placeholder: "https://youtu.be/...?t=3600", autocomplete: "off", ariaLabel: `Where ${i.name} was done: a YouTube link with a time` });
    const where = el("div", { className: "row", hidden: true }, link, doing("Save", () => {
      link.id = "idea-link";                    // the program names the field that is wrong
      return send("idea-done", { ref: i.ref, link: link.value }, "Done, with its second.").finally(() => link.removeAttribute("id"));
    }));
    li.append(el("div", { className: "row" }, el("span", { className: "kind" }, i.video ? "done" : "open"),
      el("div", { className: "text" }, el("span", {}, el("b", {}, i.name), `, ${i.land}`), i.what ? el("span", {}, i.what) : "", rest ? el("span", { className: "muted small" }, rest) : "",
        i.hidden ? el("span", { className: "small bad" }, "A word in it is taken out of the site, so the site does not show it.") : ""),
      i.country === "XX" ? el("span", { className: "row", role: "group", ariaLabel: `What the streamer says: ${i.name}` }, ...[["yes", "Yes, do it"], ["later", "Later"], ["no", "No"]].map(([is, text]) => doing(text, () => send("idea-pick",
        { ref: i.ref, pick: i.pick === is ? "" : is }, i.pick === is ? "The answer is taken back." : `The streamer's answer: ${text}.`), { ariaPressed: String(i.pick === is), ariaLabel: `${text}: ${i.name}` })))
        : i.video ? playHere({ video: i.video, t: i.t }, li, i.name) : button("It was done", () => { where.hidden = !where.hidden; if (!where.hidden) link.focus(); }, { ariaLabel: `${i.name}: it was done` }),
      i.video ? doing("Open again", () => send("idea-done", { ref: i.ref, again: true }, "It is open again."), { ariaLabel: `${i.name}: open again` }) : "",
      button("Change", () => change(i), { ariaLabel: `Change ${i.name}` }),
      doing("Take it away", () => send("idea", { ref: i.ref, away: true }, "Taken away.", () => { if (ref && ref.name === i.name) clear(); }), { ariaLabel: `Take away: ${i.name}` })), where);
    return li;
  }

  function rows() {
    const pat = find.value.trim().toLowerCase(), some = thought.ideas.filter((i) => `${i.name} ${i.land} ${i.by}`.toLowerCase().includes(pat));
    const n = all || pat ? some.length : IDEAS_HERE;
    list.replaceChildren(...some.slice(0, n).map(row));
    more.replaceChildren(...(some.length > n ? [button(`Show all ${some.length}`, () => { all = true; rows(); })] : []));
  }

  function draw() {
    const open_ = thought.ideas.filter((i) => !i.video).length, done = thought.ideas.length - open_;
    count.textContent = thought.ideas.length ? `${open_} open, ${done} done` : "none yet";
    lands.replaceChildren(...thought.world.map(([, n]) => el("option", { value: n })));
    find.closest("label").hidden = thought.ideas.length <= 8;
    rows();
  }

  const box = panel("Ideas", [count],
    el("p", { className: "small" }, "A place, a dish, a thing to try, on the page of its country. With \"This site\" as the country it is a card on the page \"Ideas\". What you keep here is on the site after \"Put them on the site\". Leave out when somebody will be there."),
    title, field("Paste a message from Discord: sender, country and links are taken out of it", paste),
    el("div", { className: "row end" }, field("What is it called?", name), field("Country", land), field("Whose idea? May be empty", by)),
    field("Why is it fun to watch? One or two sentences", what), field("Links, one in a line: Wikipedia, a video, a map", links),
    el("div", { className: "row end" }, field("Its name in the letters of the country, for a driver. May be empty", local), leave, save),
    lands, field("Find an idea", find), list, more,
    el("h3", {}, "Look in the travel guide"), el("p", { className: "small" }, "Wikivoyage, a free guide that people write: 64,000 sights, also for towns nobody was in. \"Take it\" fills in the form above."),
    el("div", { className: "row end" }, field("What do you look for?", ask_), field("Country, may be empty", where_), look), said, shelf);
  box.id = "ideas-box";
  return { box, draw };
}
