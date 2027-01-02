// The fan's own list of moments (T-076, D-124): on top of the Moments page. It lives in this
// browser; its link carries the whole list, so nothing is stored anywhere. A list that came with
// a link is shown as somebody else's and never touches one's own.
"use strict";

const LENGTHS = [10, 15, 20, 25, 30, 45, 60, 90, 120];     // seconds to choose from

function listButton(text, act, className) {
  const b = elem("button", className, text);
  b.type = "button";
  b.addEventListener("click", () => act(b));
  return b;
}

function mountList(host, { videos, trips, moments, chapters }) {
  const byYt = new Map(Object.entries(videos).map(([id, v]) => [v.yt, id]));
  let titles = null;            // [[id, [[t, title], ...]], ...] once a moment needs a chapter's name
  let emptied = null;           // the list before it was emptied, for "Bring it back"
  let playing = null;           // the moment that plays now
  let given = null;             // the list of the address
  let quiet = false;            // a change that needs no new drawing
  let drawn = 0;                // a newer drawing makes the older one stop
  let cutting = null;           // "Cut and order" while it is open (cutorder.js)

  // The moment's name: what was said there, if it was kept from Words, else as the page has it, else the
  // chapter it lies in, else the stream.
  function about(item) {
    const id = byYt.get(item.y), v = videos[id];
    if (!v) return { title: say("A stream that is not on this site any more"), where: "", v: null };
    const trip = trips.find((t) => t.videos[id]), day = trip && trip.videos[id].day;
    const chosen = moments.find((m) => String(m.v) === id && m.t === item.t);
    const chapter = titles && (titles.get(id) || []).filter(([t]) => t <= item.t).pop();
    const { name } = streamName(v);
    const there = chosen ? chosen.title : chapter ? chapter[1] : name, title = item.n || there;
    const where = [item.n && there, trip ? onDay(trip.title, day) : v.date ? longDay(v.date) : ""].filter(Boolean).join(", ");
    return { id, v, title: title || v.yt, where: v.rm ? [where, say("removed from YouTube")].filter(Boolean).join(", ") : where, plays: !v.rm };
  }

  async function names(items) {
    const missing = items.some((i) => byYt.has(i.y) && !moments.some((m) => videos[m.v].yt === i.y && m.t === i.t));
    if (missing && chapters && !titles) titles = new Map((await loadData("titles.json", [])).map(([id, list]) => [String(id), list]));
  }

  function change(edit) {
    const list = keptList();
    edit(list);
    keep("list", list);
  }

  const press = listButton;

  function sign(path, label, act) {
    const b = press("", act, "sign");
    b.setAttribute("aria-label", label);
    b.innerHTML = `<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="${path}" fill="none" stroke="currentColor" stroke-width="1.6"></path></svg>`;
    return b;
  }

  // --- drawing ------------------------------------------------------------------------------

  async function draw() {
    const mine = ++drawn;
    const own = keptList();
    const link = listFromLink(location.hash);
    given = link && listToLink(link) !== listToLink(own) ? link : null;
    const list = given || own;
    host.hidden = !list.items.length && !emptied;
    if (host.hidden) return host.replaceChildren();
    await names(list.items);
    if (mine !== drawn) return;
    const focus = document.activeElement && document.activeElement.dataset.key;
    if (cutting && given) closeCut();
    host.replaceChildren(...(given ? givenHead(given) : ownHead(own)), cutting ? cutting.node : rows(list), foot(list));
    const again = focus && host.querySelector(`[data-key="${CSS.escape(focus)}"]`);
    if (again) again.focus();
  }

  function buttons(list, ...more) {
    const box = elem("div", "list-buttons");
    if (features.play_here !== false && list.items.some((i) => about(i).plays)) {
      const all = press(say("Play all"), () => playInARow(list.items.filter((i) => about(i).plays).map((i) => ({ ...i, title: about(i).title })), all, mark), "go");
      all.append(elem("span", "wide", say(", one after another")));
      box.append(all);
    }
    box.append(press(say("Copy the link"), (b) => copy(given || keptList(), b)), press(say("Save as a file"), () => save(given || keptList())), ...more);
    return box;
  }

  function ownHead(own) {
    if (!own.items.length) {
      return [elem("p", "side-meta", say("The list is empty.")), press(say("Bring it back"), () => { const old = emptied; emptied = null; keep("list", old); })];
    }
    const label = elem("label", "list-name", say("Name of the list"));
    const input = elem("input");
    input.type = "text";
    input.value = own.name;
    input.maxLength = LIST_NAME;
    input.placeholder = say("for example: Soup in every country");
    input.dataset.key = "name";
    // Said when the field is left, that is in the middle of a press on a button: drawing anew
    // would take the button away from under it.
    input.addEventListener("change", () => {
      input.value = oneLine(input.value, LIST_NAME);
      quiet = true;
      change((l) => { l.name = input.value; });
      quiet = false;
    });
    label.append(input);
    const head = elem("div", "list-head");
    const team = features.send === true && kept("team", false);           // the same sign as for the tab "Team" (D-279)
    head.append(label, buttons(own, ...(team ? [cutButton()] : []), press(say("Empty the list"), () => { emptied = keptList(); keep("list", { name: "", items: [] }); })));
    return [head];
  }

  // --- cut and order, for the team ------------------------------------------------------------

  function cutButton() {
    const b = press(say(cutting ? "Back to the list" : "Cut and order"), async () => {
      if (cutting) closeCut();
      else {
        b.disabled = true;
        await Promise.all([loadLater("cutorder.js"), names(keptList().items)]);
        let full = keptList();
        cutting = await mountCut(full, about, videos, (items) => {
          quiet = true;
          change((l) => { l.items = items; });
          quiet = false;
          if (!items.length) { closeCut(); emptied = full; return draw(); }
          full = keptList();
          host.lastElementChild.replaceWith(foot(full));
        });
      }
      await draw();
      host.querySelector("[data-key=cut]")?.focus();
    }, cutting ? "go" : "");
    b.dataset.key = "cut";
    return b;
  }

  function closeCut() {
    cutting.close();
    cutting = null;
  }

  // The list changed elsewhere: by "Keep" on this page, or in another tab.
  function changed() {
    if (quiet) return;
    const { items } = keptList(), key = (i) => `${i.y} ${i.t} ${i.s}`;
    if (items.length) emptied = null;
    if (cutting) {
      const have = cutting.items().map(key), more = items.slice(have.length);
      if (more.length && have.every((k, n) => k === key(items[n]))) return cutting.add(more);
      if (items.map(key).join() !== have.join()) closeCut();
    }
    draw();
  }

  function givenHead(list) {
    const own = keptList(), head = elem("div", "list-head"), text = elem("div", "list-name");
    text.append(elem("h2", "", list.name || say("A list without a name")),
      elem("span", "side-meta", say("Somebody's list, it came with the link. They wrote its name, not this site.")));
    head.append(text, buttons(list, press(say(own.items.length ? "Add it to my list" : "Make it my list"), () => {
      change((l) => {
        if (!l.items.length) l.name = list.name;
        addMoments(l, list.items);
      });
      leaveLink();
    }), press(say(own.items.length ? "Show my own list" : "Close it"), leaveLink)));
    return [head];
  }

  function leaveLink() {
    history.replaceState(null, "", location.pathname + location.search);
    draw();
  }

  function rows(list) {
    const ol = elem("ol", "list-rows");
    ol.setAttribute("aria-label", say(given ? "Moments of the list" : "Moments of my list"));
    list.items.forEach((item, i) => {
      const { id, v, title, where, plays } = about(item);
      const li = elem("li");
      const text = elem("div", "list-text");
      text.append(elem("b", "", title), elem("span", "side-meta", where));
      const picture = v ? streamPicture(id, v, { t: item.t, length: false }) : elem("span", "pic");
      picture.append(elem("span", "clip-len", fmtTs(item.t)));
      const tools = elem("div", "list-tools");
      if (given) tools.append(elem("span", "side-meta", spanText(item.s)));
      else tools.append(length(item, title));
      if (plays) tools.append(playButton(v, item.t, title, true));
      if (!given) {
        const move = (to) => () => change((l) => l.items.splice(to, 0, ...l.items.splice(i, 1)));
        const up = sign("M2 8l4-4 4 4", say("Move up: {title}", { title }), move(i - 1));
        const down = sign("M2 4l4 4 4-4", say("Move down: {title}", { title }), move(i + 1));
        const away = sign("M2.5 2.5l7 7M9.5 2.5l-7 7", say("Take out of the list: {title}", { title }), () => change((l) => l.items.splice(i, 1)));
        [up.disabled, down.disabled] = [i === 0, i === list.items.length - 1];
        // the keyboard goes with the moment, so "up" can be pressed three times
        for (const [b, key] of [[up, "up"], [down, "down"], [away, "away"]]) b.dataset.key = `${key} ${item.y} ${item.t}`;
        tools.append(up, down, away);
      }
      li.dataset.item = `${item.y} ${item.t}`;
      if (li.dataset.item === playing) li.setAttribute("aria-current", "true");
      li.append(elem("span", "list-n", String(i + 1)), picture, text, tools);
      ol.append(li);
    });
    return ol;
  }

  function length(item, title) {
    const select = elem("select");
    select.setAttribute("aria-label", say("How long: {title}", { title }));
    select.dataset.key = `length ${item.y} ${item.t}`;
    for (const s of [...new Set([...LENGTHS, item.s])].sort((a, b) => a - b)) select.append(new Option(spanText(s), s, false, s === item.s));
    select.addEventListener("change", () => change((l) => {
      for (const i of l.items) if (i.y === item.y && i.t === item.t) i.s = Number(select.value);
    }));
    return select;
  }

  function foot(list) {
    if (!list.items.length) return "";
    const all = `${plural(list.items.length, "moment")}, ${spanText(list.items.reduce((n, i) => n + i.s, 0))}. `;
    return elem("p", "side-meta", all + (given ? say("Your own list stays as it is.") : keepsNothing()
      ? say("This browser keeps nothing for a page, so the list is gone when you leave. Copy the link.")
      : say("The list lives in this browser only. The link carries the whole list in itself, so whoever opens it sees the same, and nothing is stored anywhere.")));
  }

  // --- the link and the file -------------------------------------------------------------------

  const copy = (list, b) => copyLine(b, location.origin + location.pathname + listToLink(list), say("Copied"), say("the link of this list, copy it"), "list-link");

  function save(list) {
    const moments = list.items.map((i) => ({ video: i.y, t: fmtTs(i.t), seconds: i.s, title: about(i).title }));
    saveFile(list.name || say("my list"), { file: "list", version: 1, name: list.name, moments });
  }

  function mark(item) {
    playing = item && `${item.y} ${item.t}`;
    for (const li of host.querySelectorAll("li")) {
      if (li.dataset.item === playing) li.setAttribute("aria-current", "true");
      else li.removeAttribute("aria-current");
    }
  }

  document.addEventListener("kept-list", changed);
  window.addEventListener("hashchange", draw);
  window.addEventListener("storage", changed);       // the same list in another tab
  return draw();
}

// --- one after another --------------------------------------------------------------------------
// `list`: [{y, t, s, title}, ...]; `now` hears which of them plays, and null at the end. YouTube's
// player says when the seconds of a moment are over (player.js). One that does not say it stops
// there by itself, and "Next" goes on.
function playInARow(list, opener, now = () => {}) {
  const box = openBox("Player", "", opener), screen = elem("div", "list-screen"), told = elem("span"), go = elem("div", "list-go"), bar = elem("div", "player-foot");
  told.setAttribute("role", "status");
  let i = 0;
  const tube = makePlayer(screen, tell, () => step(1), say("Player"));
  const back = listButton(say("Back"), () => step(-1)), next = listButton(say("Next"), () => step(1));
  go.append(back, next);
  bar.append(told, go, elem("span", "", say("Plays from YouTube, which sees your visit.")));
  box.append(screen, bar);
  box.addEventListener("closed", () => { tube.stop(); now(null); });
  step(0);

  function step(by) {
    if (!box.isConnected) return;
    i += by;
    if (i >= list.length) {
      tube.stop();
      screen.replaceChildren(listButton(say("Play it once more"), () => { i = 0; step(0); }));
      told.textContent = say("That was the list.");
      [back.disabled, next.disabled] = [false, true];
      now(null);
      return;
    }
    [back.disabled, next.disabled] = [i === 0, false];
    const item = list[i];
    box.querySelector(".player-title").textContent = item.title;
    now(item);
    tube.play(item.y, item.t, item.t + item.s, true);
  }

  function tell() {
    const text = say(tube.silent ? "{n} of {all}. Press Next when it is over" : "{n} of {all}", { n: i + 1, all: list.length });
    if (i < list.length && told.textContent !== text) told.textContent = text;
  }
}
