// Who says yes or no to what people send to the site (T-118), and what the server has. On the page "Ideas", once
// `vodlore receive setup` was run.
"use strict";

let crew = { ready: false };      // what the program said last: {ready, team, waiting, at, site}
let crewBox = null;               // its panel, kept while the page is drawn again, with what is typed in it

async function readTeam() {
  crew = await ask("team");
}

function teamPanel() {
  if (!crew.ready) return [];
  crewBox ||= makeTeam();
  crewBox.draw();
  return [crewBox.box];
}

function makeTeam() {
  const name = el("input", { type: "text", id: "team-name", autocomplete: "off" }), number = el("input", { type: "text", id: "team-number", autocomplete: "off", inputMode: "numeric" });
  const list = el("ul", { className: "list", id: "team" }), state = el("p", { className: "small", id: "team-state" });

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

  function draw() {
    const there = crew.at ? new Date(crew.at * 1000).toLocaleString("en-GB", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }) : "";
    state.replaceChildren(there ? `Asked last on ${there}: ${crew.waiting ? `${plural(crew.waiting, "thing")} waited for the team` : "nothing waited"}. ` : "The server was not asked yet. ",
      el("a", { href: `${crew.site}team.html`, target: "_blank", rel: "noopener noreferrer" }, "The list of the team"));
    list.replaceChildren(...crew.team.map((p) => el("li", { className: "suggestion" }, el("div", { className: "row" }, el("div", { className: "text" }, el("b", {}, p.name), el("span", { className: "muted small" }, p.number)),
      doing("Take off the list", () => send("person", { away: p.number }, `${p.name} is off the team, once the server was asked.`), { ariaLabel: `Take off the list: ${p.name}` })))));
  }

  const box = panel("The team", [doing("Ask the server", async () => {
    const { done, ...said } = await ask("ask-server", {});
    crew = said;
    await readIdeas();
    drawWishes();
    keep(await ask("state"));
    tell(`Taken: ${plural(done.ideas, "idea")}, ${plural(done.changes, "file")} with changes. ${done.gone ? `The team took ${plural(done.gone, "idea")} away. ` : ""}${crew.waiting ? `${plural(crew.waiting, "thing")} ${crew.waiting === 1 ? "waits" : "wait"} for the team.` : "Nothing waits."}`);
  }, { id: "team-ask" })],
    el("p", { className: "small" }, "What people send to the site waits until one of these says yes. Ideas then come into the list above, changes to the page \"Waiting\". The server learns of a change of this list when it is asked, and with each update."),
    state, list, el("div", { className: "row end" }, field("Name", name), field("Number at Discord", number), doing("Put on the list", async () => {
      await send("person", { name: name.value, number: number.value }, `${name.value.trim()} is on the team, once the server was asked.`);
      name.value = number.value = "";
    }, { id: "team-add" })),
    el("p", { className: "muted small" }, "The number stands on the page \"The list of the team\" for whoever logs in there and is not on it."));
  box.id = "team-box";
  return { box, draw };
}

