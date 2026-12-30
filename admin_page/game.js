// The pictures that the next thirty days of the game ask with (T-160). Nobody has to look at them; one press takes a
// picture out of the game, another button takes it off the whole site, and the next best one comes in its place.
"use strict";

const GAME_DAYS = 5, GAME_OUT = { game: "not in the game", site: "nowhere on the site" };
let gameList = null, gameDays = GAME_DAYS;            // what the program said last: {days, left, out, off}

async function openGame() {
  if (!gameList) byId("page-game").replaceChildren(panel("The pictures of the game", [], el("p", { className: "muted", role: "status" }, "Reading, some seconds ...")));
  gameList = await ask(`gamelist?days=${gameDays}`);
  drawGame();
}

const readGame = () => openGame();

function drawGame() {
  const { days, left, out } = gameList;
  if (!days.length) {
    byId("page-game").replaceChildren(panel("The pictures of the game", [], el("p", {}, gameList.off ? "The game is switched off in vodlore.toml." : "There is no game yet: it needs ten streams with a picture in four countries.")));
    return;
  }
  byId("page-game").replaceChildren(
    panel("The pictures of the game", [el("span", { className: "muted small" }, "each day the same ten for everybody")],
      el("p", { className: "small" }, "The site asks with these on the next days. Nobody has to look at them. Take one out where the name of the country can be read, or where it shows a child or somebody who does not want to be seen: the next best picture of that stream comes in its place, or another stream.")),
    ...days.map(gameDay),
    ...(left ? [el("div", { className: "row" }, doing(`Show ${Math.min(GAME_DAYS, left)} more days of ${left}`, async () => { gameDays += GAME_DAYS; await openGame(); }))] : []),
    ...(out.length ? [panel("Taken out", [], el("ul", { className: "game-pictures", id: "game-out", ariaLabel: "Taken out" }, ...out.map(gameOut)))] : []));
}

function gameDay({ day, ten, exact }) {
  const box = panel(longDay(day), [], gameTen(ten), ...(exact.length ? [el("h3", {}, "Where exactly was this?"), gameTen(exact)] : []));
  box.id = `game-${day}`;
  return box;
}

function gameTen(ten) {
  return el("ol", { className: "game-ten" }, ...ten.map((q) => el("li", {},
    el("div", { className: "text" }, el("b", {}, q.place ? `${q.place}, ${q.country}` : q.country), el("span", { className: "muted small" }, `${q.title || q.video}, ${q.date ? longDay(q.date) : "no date"}`)),
    q.pictures.length ? el("ul", { className: "game-pictures" }, ...q.pictures.map((p) => gamePicture(q, p)))
      : el("p", { className: "muted small" }, "It is asked with the picture of the stream."))));
}

function gamePicture(q, { t, file }) {
  const at = `${q.country}, ${clock(t)}`;
  return el("li", {}, el("img", { src: `pictures/${file}`, alt: at, loading: "lazy", width: 320, height: 180 }),
    el("div", { className: "row" }, doing("Not in the game", () => gameNow(q, t, "game"), { ariaLabel: `Not in the game: ${at}` }),
      doing("Off the site", () => gameNow(q, t, "site"), { ariaLabel: `Off the site: ${at}` })));
}

function gameOut(p) {
  const at = `${p.title || p.video}, ${clock(p.t)}`;
  return el("li", {}, p.file ? el("img", { src: `pictures/${p.file}`, alt: at, loading: "lazy", width: 320, height: 180 }) : el("p", { className: "muted small no-frame" }, at),
    el("div", { className: "row" }, el("span", { className: "muted small" }, GAME_OUT[p.off]), doing("Put it back", () => gameNow(p, p.t, null), { ariaLabel: `Put it back: ${at}` })));
}

async function gameNow({ video }, t, off) {
  gameList = await ask("game-picture", { video, t, off, days: gameDays });
  const { saved } = gameList;
  drawGame();
  byId("content").focus({ preventScroll: true });          // the button that was pressed is gone
  tell(off === "site" ? "It is nowhere on the site after the next export." : off ? "The game does not ask with it any more." : "It can come up again.", false, saved ? async () => {
    const state = await ask("undo", { ids: [saved] });
    await openGame();
    keep(state);
  } : undefined);
  keep(await ask("state"));
}
