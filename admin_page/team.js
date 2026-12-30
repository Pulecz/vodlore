// Who says yes or no to what people send to the site (T-118), and what the server has, once `vodlore receive setup`
// was run.
"use strict";

let crew = { ready: false };      // what the program said last: {ready, team, waiting, at, site}
let crewBox = null;               // its panel, kept while the page is drawn again, with what is typed in it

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
      ...(crew.told ? [] : [" ", el("b", { id: "team-new" }, "The server does not know this list as it is now."), " Until it was asked, whoever was on the old one can still say yes."]));
    asks.replaceChildren(...(crew.asks.length ? [el("p", {}, el("b", {}, "The team wants these taken away."), " They did not come from the server, or they are many at once, so it is yours to say."),
      el("ul", { className: "list" }, ...crew.asks.map((i) => el("li", { className: "row" }, el("span", { className: "text" }, el("b", {}, i.name), `, ${i.land}`),
        doing("Take it away", () => answer(i, true), { ariaLabel: `Take it away: ${i.name}` }), doing("Keep it", () => answer(i, false), { ariaLabel: `Keep it: ${i.name}` }))))] : []));
    list.replaceChildren(...crew.team.map((p) => el("li", { className: "suggestion" }, el("div", { className: "row" }, el("div", { className: "text" }, el("b", {}, p.name), el("span", { className: "muted small" }, p.number)),
      doing("Take off the list", () => send("person", { away: p.number }, `${p.name} is off the team, once the server was asked.`), { ariaLabel: `Take off the list: ${p.name}` })))));
  }

  const box = panel("The team", [doing("Ask the server", async () => {
    const { done, ...said } = await ask("ask-server", {});
    crew = said;
    draw();
    drawPeopleCount();
    keep(await ask("state"));
    tell(`Taken: ${plural(done.ideas, "idea")}, ${plural(done.changes, "file")} with changes. ${done.gone ? `The team took ${plural(done.gone, "idea")} away. ` : ""}${crew.waiting ? `${plural(crew.waiting, "thing")} ${crew.waiting === 1 ? "waits" : "wait"} for the team.` : "Nothing waits."}`);
  }, { id: "team-ask" })],
    el("p", { className: "small" }, "What people send to the site waits until one of these says yes. Ideas then come to the page \"Ideas\", changes to the page \"Start\". The server learns of a change of this list when it is asked, and with each update."),
    state, asks, list, el("div", { className: "row end" }, field("Name", name), field("Number at Discord", number), doing("Put on the list", async () => {
      await send("person", { name: name.value, number: number.value }, `${name.value.trim()} is on the team, once the server was asked.`);
      name.value = number.value = "";
    }, { id: "team-add" })),
    el("p", { className: "muted small" }, "The number stands on the page \"The list of the team\" for whoever logs in there and is not on it."));
  box.id = "team-box";
  return { box, draw };
}

