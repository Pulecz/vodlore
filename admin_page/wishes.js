// What the streamer said they want to do one day (T-127), country by country. Captions do not say who
// speaks, so each line has "Play here", and a yes is a sentence that somebody wrote who listened.
"use strict";

let wishes = null;         // what the program said last: {countries, unread, world, code, name, lines, kept, of}

async function openWishes(code) {
  if (!wishes) byId("page-wishes").replaceChildren(panel("Ideas", [], el("p", { className: "muted", role: "status" }, "Reading ...")));
  [wishes] = await Promise.all([ask(code ? `wishes?country=${encodeURIComponent(code)}` : "wishes"), readIdeas(), readTeam()]);
  drawWishes();
}

const readWishes = () => openWishes(wishes?.code);

function drawWishes() {
  const focus = document.activeElement?.id;
  byId("page-wishes").replaceChildren(ideasPanel(), ...teamPanel(), wishLands(), ...(wishes.code ? [wishLand()] : []));
  if (focus) byId(focus)?.focus();
}

function wishLands() {
  const { countries, unread } = wishes, n = countries.reduce((sum, c) => sum + c.n, 0);
  const row = (been, title) => {
    const list = countries.filter((c) => c.been === been);
    return list.length ? [el("h3", {}, title), el("ul", { className: "chips" }, ...list.map((c) => el("li", {}, el("a", { href: `#wishes/${c.code}`, ariaCurrent: c.code === wishes.code ? "true" : null },
      c.name, el("span", { className: "muted small" }, ` ${[c.n || null, c.kept && `${c.kept} kept`].filter(Boolean).join(", ")}`)))))] : [];
  };
  return panel("What the streamer wants to do one day", [el("span", { className: "muted small" }, `${plural(n, "line")} to listen to`)],
    el("p", { className: "small" }, "Sentences like \"next time I come to\" and \"I want to visit\", by the country they name. About every third one is a joke, somebody else, or today's plan. Nothing goes to the site before you say yes."),
    unread ? el("p", { className: "small bad", id: "wishes-unread" }, `${plural(unread, "stream")} ${unread === 1 ? "was" : "were"} not searched yet. In the terminal, once: `, el("code", {}, `${desk?.command || "vodlore"} index`)) : null,
    ...row(false, "Not on the globe so far"), ...row(true, "On the globe"),
    countries.length || unread ? null : el("p", { className: "muted" }, "No stream says such a thing."));
}

function wishLand() {
  const { lines, kept, name, of } = wishes;
  const place = (l) => `${l.title || l.video}, ${l.date ? longDay(l.date) : "no date"}, ${clock(l.t)}`;
  const box = panel(name, [el("span", { className: "muted small" }, lines.length < of ? `${lines.length} of ${of} lines` : plural(of, "line"))],
    kept.length ? el("ul", { className: "list", id: "wishes-kept", ariaLabel: "Kept" }, ...kept.map((k) => {
      const row = el("li", { className: "suggestion" });
      row.append(el("div", { className: "row" }, el("span", { className: "kind" }, "kept"), el("div", { className: "text" }, el("b", {}, k.what), el("span", { className: "muted small" }, place(k))), playHere(k, row, k.what),
        doing("Take it away", () => wishNow("wish", { away: k.ref }, "Taken away."), { ariaLabel: `Take away: ${k.what}` })));
      return row;
    })) : null,
    lines.length ? el("ul", { className: "list", id: "wishes-lines", ariaLabel: "To listen to" }, ...lines.map(wishLine)) : el("p", { className: "muted" }, "No line is left here."),
    el("datalist", { id: "wish-lands" }, ...wishes.world.map(([, n]) => el("option", { value: n }))));
  box.id = "wishes-land";
  return box;

  function wishLine(l, i) {
    const row = el("li", { className: "suggestion" }), at = `${l.date ? shortDay(l.date) : l.video}, ${clock(l.t)}`;
    const what = el("input", { type: "text", id: i ? `wish-what-${i}` : "wish-what", maxLength: 200, value: l.what, ariaLabel: `What it is, ${at}` });
    const land = el("input", { type: "text", id: i ? `wish-country-${i}` : "wish-country", value: name, ariaLabel: `Its country, ${at}`, autocomplete: "off", size: 14 });
    land.setAttribute("list", "wish-lands");
    const code = () => wishes.world.find(([, n]) => n.toLowerCase() === land.value.trim().toLowerCase())?.[0] || "";
    const yes = doing("Yes, a wish", () => wishNow("wish", { video: l.video, t: l.t, country: code(), what: what.value }, "Kept."), { className: "go", ariaLabel: `Yes, a wish: ${at}` });
    what.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); yes.click(); } });
    row.append(el("div", { className: "row" }, el("div", { className: "text" }, el("span", {}, `"${l.text}"`), el("span", { className: "muted small" }, place(l))), playHere(l, row, at)),
      el("div", { className: "row" }, what, land, yes,
        doing("No", () => wishNow("nowish", { video: l.video, t: l.t }, "It is not asked again.", () => ask("nowish", { video: l.video, t: l.t, aside: false, page: wishes.code })), { ariaLabel: `No: ${at}` })));
    return row;
  }
}

// Writes, and draws the page again where it is. `back`: how a "no" is taken back, which changed no file.
async function wishNow(name, asked, text, back) {
  const said = await ask(name, { ...asked, page: wishes.code });
  wishes = said;
  drawWishes();
  tell(text, false, back ? async () => { wishes = await back(); drawWishes(); } : async () => {
    const state = await ask("undo", { ids: [said.saved] });
    await readWishes();
    keep(state);
  });
  (document.querySelector("#wish-what") || byId("page-wishes").querySelector("a"))?.focus();
  keep(await ask("state"));
}
