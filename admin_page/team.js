// Who says yes or no to what people send to the site (T-118), and what the server has, once `vodlore receive setup`
// was run.
"use strict";

let crew = { ready: false };      // what the program said last: {ready, team, waiting, at, site}
let crewBox = null;               // its panel, kept while the page is drawn again, with what is typed in it
let ofOne = null;                // whose changes are open: {number, name, changes, most, sure, off}
const ONCE_SHOWN = 30;

async function readTeam() {
  crew = await ask("team");
}

async function openTeam() {
  await readTeam();
  drawPeopleCount();
  if (!crew.ready) {
    byId("page-team").replaceChildren(panel("The team", [], el("p", {}, "The site takes nothing from people yet. The manual says how to switch that on, in its part \"The team and what people send\".")));
    return;
  }
  crewBox ||= makeTeam();
  crewBox.draw();
  byId("page-team").replaceChildren(crewBox.box);
}

function makeTeam() {
  const name = el("input", { type: "text", id: "team-name", autocomplete: "off" }), number = el("input", { type: "text", id: "team-number", autocomplete: "off", inputMode: "numeric" });
  const list = el("ul", { className: "list", id: "team" }), asks = el("div", { id: "team-asks" }), state = el("p", { className: "small", id: "team-state" });

  async function send(route, asked, text) {
    const said = await ask(route, asked);
    crew = said;
    draw();
    tell(text, false, async () => {
      const now = await ask("undo", { ids: [said.saved] });
      await readTeam();
      draw();
      keep(now);
    });
    keep(await ask("state"));
  }

  async function answer(i, yes) {
    crew = await ask("sent-away", { id: i.id, yes });
    draw();
    keep(await ask("state"));
    tell(yes ? `${i.name} is taken away.` : `${i.name} stays.`, false, crew.saved || undefined);
  }

  function draw() {
    const there = crew.at ? new Date(crew.at * 1000).toLocaleString("en-GB", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }) : "";
    state.replaceChildren(there ? `Asked last on ${there}: ${crew.waiting ? `${plural(crew.waiting, "thing")} waited for the team` : "nothing waited"}. ` : "The server was not asked yet. ",
      el("a", { href: `${crew.site}team.html`, target: "_blank", rel: "noopener noreferrer" }, "The list of the team"),
      ...(crew.told ? [] : [" ", el("b", { id: "team-new" }, "The server does not know this list as it is now."), " Press \"Refresh\". Until then, whoever was on the old one can still say yes."]));
    asks.replaceChildren(...(crew.asks.length ? [el("p", {}, el("b", {}, "The team wants these taken away."), " They did not come from the server, or they are many at once, so it is yours to say."),
      el("ul", { className: "list" }, ...crew.asks.map((i) => el("li", { className: "row" }, el("span", { className: "text" }, el("b", {}, i.name), `, ${i.land}`),
        doing("Take it away", () => answer(i, true), { ariaLabel: `Take it away: ${i.name}` }), doing("Keep it", () => answer(i, false), { ariaLabel: `Keep it: ${i.name}` }))))] : []));
    list.replaceChildren(...crew.team.map((p) => member(p, true)), ...crew.gone.map((p) => member(p, false)));
  }

  // Somebody on the list, or somebody who was on it and whose changes still hold.
  function member(p, on) {
    const row = el("li", { className: "suggestion", "data-number": p.number }), open = ofOne?.number === p.number;
    const trust = el("input", { type: "checkbox", checked: Boolean(p.trusted), ariaLabel: `Trusted: ${p.name}` });
    trust.addEventListener("change", async () => {
      trust.disabled = true;
      try {
        await send("person", { trust: p.number, yes: trust.checked }, trust.checked ? `What ${p.name} says counts at once from now on.` : `What ${p.name} says waits for you from now on. What counts already stays.`);
      } catch (e) {
        if (!(e instanceof Refused)) throw e;
        tell(e.message, true);
        draw();
      }
    });
    const picks = el("input", { type: "checkbox", checked: Boolean(p.picks), ariaLabel: `Picks ideas: ${p.name}` });
    picks.addEventListener("change", async () => {
      picks.disabled = true;
      try {
        await send("person", { picks: p.number, yes: picks.checked }, picks.checked ? `${p.name} picks what comes next, once you press "Refresh".` : `${p.name} does not pick any more, once you press "Refresh".`);
      } catch (e) {
        if (!(e instanceof Refused)) throw e;
        tell(e.message, true);
        draw();
      }
    });
    row.append(el("div", { className: "row" },
      el("div", { className: "text" }, el("b", {}, p.name), el("span", { className: "muted small" }, on ? p.number : "not on the list any more")),
      on ? el("label", { className: "trust" }, trust, "Trusted") : null,
      on && (crew.ideas || p.picks) ? el("label", { className: "trust" }, picks, "Picks ideas") : null,
      p.changes ? doing(plural(p.changes, "change"), () => look(open ? null : p), { ariaExpanded: String(open), ariaLabel: `${plural(p.changes, "change")} of ${p.name}` }) : el("span", { className: "muted small" }, "no changes"),
      on ? doing("Take off the list", () => p.changes ? look(p, true) : off(p), { ariaLabel: `Take off the list: ${p.name}` }) : null));
    if (open) row.append(...details(p));
    return row;
  }

  const off = (p) => send("person", { away: p.number }, `${p.name} is off the team, once you press "Refresh".`);

  async function look(p, leaving = false) {
    ofOne = p && { ...p, ...(await ask(`team/${p.number}`)), most: ONCE_SHOWN, sure: false, off: leaving };
    draw();
  }

  // Take back all of one person, or one change; then the page says what is still there and why.
  async function back(p, ids) {
    const said = await ask("team-back", { number: p.number, ...(ids && { ids }) });
    crew = said;
    ofOne = [...crew.team, ...crew.gone].some((x) => x.number === p.number && x.changes) ? { ...ofOne, ...(await ask(`team/${p.number}`)), sure: false, off: false } : null;
    draw();
    keep(await ask("state"));
    tell(`Taken back: ${plural(said.went, "change")} of ${p.name}.${said.stayed.length ? ` ${said.stayed.length === 1 ? "One stays" : `${said.stayed.length} stay`}, because something newer stands there: ${said.stayed.slice(0, 5).join("; ")}${said.stayed.length > 5 ? " and more" : ""}.` : ""} The site shows it after "Put them on the site".${said.why ? ` ${said.why}` : ""}`, Boolean(said.stayed.length));
  }

  function details(p) {
    const n = ofOne.changes.length, all = `Take back ${n === 1 ? "this change" : `all ${n}`}`;
    const line = (i) => el("li", { className: "row" }, el("span", { className: "text" }, i.what, el("span", { className: "muted small" }, new Date(i.at * 1000).toLocaleString("en-GB", { day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" }))),
      doing("Undo", () => back(p, [i.id]), { ariaLabel: `Undo: ${i.what}` }));
    const redraw = (more) => () => { Object.assign(ofOne, more); draw(); };
    const head = ofOne.off ? el("div", { className: "row" }, el("span", { className: "text" }, el("b", {}, `Should the changes of ${p.name} go, too?`)),
      doing("Keep them", async () => { ofOne = null; await off(p); }), doing(`${all}, too`, async () => { await back(p); await off(p); }), button("Cancel", redraw({ off: false })))
      : ofOne.sure ? el("div", { className: "row" }, el("span", { className: "text" }, el("b", {}, `Take back ${plural(n, "change")} of ${p.name}?`), el("span", { className: "small" }, "There is no button that brings them back. What somebody changed later stays.")),
        doing(`Yes, take back ${n}`, (b) => { b.textContent = "Taking them back ..."; return back(p); }), button("No", redraw({ sure: false })))
        : el("div", { className: "row end" }, button(`Take back everything of ${p.name}`, redraw({ sure: true })));
    const left = n - ofOne.most;
    return [head, el("ul", { className: "list changes" }, ...ofOne.changes.slice(0, ofOne.most).map(line)),
      ...(left > 0 ? [button(`Show ${Math.min(left, ONCE_SHOWN)} more of ${left}`, redraw({ most: ofOne.most + ONCE_SHOWN }))] : [])];
  }

  const box = panel("The team", [],
    el("p", { className: "small" }, "What people send to the site waits until one of these says yes. Ideas then come to the page \"Ideas\", changes to the page \"Start\". The server learns of a change of this list when you press \"Refresh\", and with each update."),
    el("p", { className: "small" }, el("b", {}, "Trusted"), " means: what they say about countries, towns and subtitles counts at once, unless you said something else there. Of everybody else it waits for you on the page \"Start\". Whoever you add begins without it."),
    crew.ideas ? el("p", { className: "small" }, el("b", {}, "Picks ideas"), " is for the streamer: on the page \"Ideas\" of the site they say yes, later or no to what could be next.") : null,
    state, asks, list, el("div", { className: "row end" }, field("Name", name), field("Number at Discord", number), doing("Put on the list", async () => {
      await send("person", { name: name.value, number: number.value }, `${name.value.trim()} is on the team, once you press "Refresh".`);
      name.value = number.value = "";
    }, { id: "team-add" })),
    el("p", { className: "muted small" }, "The number stands on the page \"The list of the team\" for whoever logs in there and is not on it."));
  box.id = "team-box";
  return { box, draw };
}

