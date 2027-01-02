// Who else is in the streams (T-229): people with a channel of their own. Titles that name them count by themselves; the
// chapters that do are asked about here, and so are the notes of other people (D-273), which no page of the site shows.
"use strict";

let guestList = null;          // what the program said last: {guests, one}
let guestBox = null;           // the panel with the form, kept while the page is drawn again

async function openGuests(name) {
  if (!guestList) byId("page-guests").replaceChildren(panel("Guests", [], el("p", { className: "muted", role: "status" }, "Reading ...")));
  guestList = await ask(name ? `guests?name=${encodeURIComponent(name)}` : "guests");
  drawGuests();
}

const readGuests = () => openGuests(guestList?.one?.name);

function drawGuests() {
  const focus = document.activeElement?.id;
  guestBox ||= makeGuests();
  guestBox.draw();
  byId("page-guests").replaceChildren(guestBox.box, ...(guestList.one ? [oneGuest()] : []));
  if (focus) byId(focus)?.focus();
}

async function guestNow(route, asked, text) {
  const said = await ask(route, asked);
  guestList = said;
  drawGuests();
  tell(text, false, said.saved ? async () => {
    const state = await ask("undo", { ids: [said.saved] });
    await readGuests();
    keep(state);
  } : undefined);
  keep(await ask("state"));
}

function makeGuests() {
  let was = "";                // the name of whoever is changed
  const name = el("input", { type: "text", id: "guest-name", autocomplete: "off" }), link = el("input", { type: "text", id: "guest-link", autocomplete: "off", placeholder: "https://" });
  const titles = el("input", { type: "text", id: "guest-titles", autocomplete: "off" }), list = el("ul", { className: "list", id: "guests" }), count = el("span", { className: "muted small" });
  const save = doing("Put on the list", async () => {
    const is = name.value.trim();
    await guestNow("guest", { was, name: name.value, link: link.value, titles: titles.value }, was ? "The change is saved." : `${is} is on the list.`);
    clear();
  }, { id: "guest-save", className: "go" });
  const leave = button("Never mind", () => clear(), { id: "guest-leave", hidden: true });

  function clear() {
    was = name.value = link.value = titles.value = "";
    save.textContent = "Put on the list";
    leave.hidden = true;
  }

  function row(g) {
    return el("li", { className: "row" }, el("span", { className: "text" }, el("a", { href: `#guests/${encodeURIComponent(g.name)}`, ariaCurrent: g.name === guestList.one?.name ? "true" : null }, el("b", {}, g.name)),
      el("span", { className: "muted small" }, [plural(g.n, "stream"), g.asks && `${plural(g.asks, "chapter")} to answer`, g.noted && `${plural(g.noted, "note")} to read`, g.titles.length && `also ${g.titles.join(", ")}`].filter(Boolean).join(", "))),
      g.plain ? doing(`Yes to ${plural(g.plain, "note")}`, () => guestNow("guest-said", { name: g.name, all: "notes", yes: true }, `${g.name} is in ${plural(g.plain, "stream")} more.`), { className: "go", ariaLabel: `Yes to ${plural(g.plain, "note")} about ${g.name}` }) : null,
      el("a", { href: g.link, target: "_blank", rel: "noopener noreferrer", ariaLabel: `Channel of ${g.name}` }, "Channel"),
      button("Change", () => {
        [was, name.value, link.value, titles.value] = [g.name, g.name, g.link, g.titles.join(", ")];
        save.textContent = "Save the change";
        leave.hidden = false;
        name.focus();
      }, { ariaLabel: `Change ${g.name}` }),
      doing("Take off the list", () => guestNow("guest", { away: g.name }, `${g.name} is off the list, and off every stream.`), { ariaLabel: `Take off the list: ${g.name}` }));
  }

  const draw = () => {
    count.textContent = guestList.guests.length ? guestList.guests.length === 1 ? "one person" : `${guestList.guests.length} people` : "nobody yet";
    list.replaceChildren(...guestList.guests.map(row));
  };
  const box = panel("Who else is in the streams", [count],
    el("p", { className: "small" }, "The search field of the site finds them by name, and the page of a stream names them. Only people with a public channel belong here: friends and family without one do not. Whoever wants to be gone is gone with one press."),
    el("div", { className: "row end" }, field("Name", name), field("Their channel", link), field("Other names in titles, with commas. May be empty", titles), leave, save), list);
  box.id = "guests-box";
  return { box, draw };
}

function oneGuest() {
  const { name, asks, notes, on } = guestList.one, all = guestList.guests.find((g) => g.name === name).asks;
  const about = (s) => `${s.title || s.video}, ${s.date ? longDay(s.date) : "no date"}`;
  const answer = (videos, yes, text) => guestNow("guest-said", { name, videos, yes }, text);
  const box = panel(name, [el("span", { className: "muted small" }, plural(on.length, "stream"))],
    asks.length ? el("h3", {}, "Are they there?") : null,
    asks.length ? el("div", { className: "row" }, el("span", { className: "text small" }, `${plural(all, "chapter")} ${all === 1 ? "names" : "name"} them, and no title does.`), doing(`Yes to all ${all}`, () => guestNow("guest-said", { name, all: true, yes: true }, `${name} is in ${plural(all, "stream")} more.`))) : null,
    el("ul", { className: "list", id: "guest-asks" }, ...asks.map((s) => {
      const row = el("li", { className: "suggestion" });
      row.append(el("div", { className: "row" }, el("div", { className: "text" }, el("b", {}, s.chapter), el("span", { className: "muted small" }, `${about(s)}, ${clock(s.t)}`)), playHere(s, row, s.chapter),
        doing("Yes", () => answer([s.video], true, `${name} is there.`), { className: "go", ariaLabel: `Yes: ${s.chapter}` }), doing("No", () => answer([s.video], false, `${name} is not there.`), { ariaLabel: `No: ${s.chapter}` })));
      return row;
    })),
    notes.length ? el("h3", {}, "What other people wrote") : null,
    notes.length ? el("p", { className: "small" }, "Only this page shows these notes, never the site. Those that say it plainly are one press in the list above; the others stand here first.") : null,
    el("ul", { className: "list", id: "guest-notes" }, ...notes.map((s) => el("li", { className: "suggestion" }, el("div", { className: "row" }, el("div", { className: "text" }, el("b", {}, s.note), el("span", { className: "muted small" }, `${about(s)}${s.plain ? ", plainly" : ""}`)),
      el("a", { href: `https://www.youtube.com/watch?v=${encodeURIComponent(s.video)}`, target: "_blank", rel: "noopener noreferrer", ariaLabel: `Watch: ${about(s)}` }, "Watch"),
      doing("Yes", () => answer([s.video], true, `${name} is there.`), { className: "go", ariaLabel: `Yes: ${s.note}` }), doing("No", () => answer([s.video], false, `${name} is not there.`), { ariaLabel: `No: ${s.note}` }))))),
    el("h3", {}, "They are in these"),
    el("ul", { className: "list", id: "guest-on" }, ...on.map((s) => el("li", { className: "row" }, el("span", { className: "text" }, about(s)), doing("Not here", () => answer([s.video], false, `${name} is not in this stream any more.`), { ariaLabel: `Not here: ${about(s)}` })))));
  box.id = "guest-one";
  return box;
}
