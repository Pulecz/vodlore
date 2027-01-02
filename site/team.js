// The list of the team (T-118, D-167): everything that people sent waits here for a yes. Who is on the team is a
// list on the computer of the site; somebody else sees the number that belongs on it, and nothing more.
"use strict";

(async function () {
  const [meta, videos, collections] = await Promise.all(["meta", "videos", "collections"].map((n) => loadData(`${n}.json`)));
  mountPage(meta, word("The team"), collections);
  const page = document.getElementById("team-page"), nameOf = countryNamer(), told = toldLine();
  const english = new Map(meta.countries ? (await loadData("places.json")).countries.map(([code, name]) => [code, name]) : []);
  const ofYt = new Map(Object.values(videos).map((v) => [v.yt, v]));
  const note = (...kids) => { const p = elem("section", "panel"); p.append(...kids); page.replaceChildren(p); };
  if (features.send !== true) return note(elem("p", "", say("This site takes nothing that somebody sends.")));
  afterLogin();
  let who;
  try {
    who = await askWho();
    if (who && who.is === "team") return await list();
  } catch (e) {
    if (!(e instanceof NotNow)) throw e;
    return note(elem("p", "", e.message));
  }
  if (!who) return note(elem("h2", "", say("The list of the team")), elem("p", "", say("Here the team says yes or no to what people send.")), press(say("Log in with Discord"), () => toLogin(), "go"));
  note(elem("h2", "", say("The list of the team")), elem("p", "", say("Only the team sees this list. To be on it, send this number to whoever runs the site:")), elem("p", "own-number", who.number), told, whoLine(who, told));

  async function list() {
    const [said, heard] = await Promise.all([askTeam("waiting"), askTeam("read")]), rows = elem("ul", "team-rows");
    const head = elem("div", "side-head"), first = elem("section");
    const about = elem("p", "side-meta", say("Ideas for places and changes come from people who logged in with Discord, feedback from everybody. After a yes an idea is on the site at once, and a change goes to whoever runs the site. After a no it is gone, and nobody is told."));
    head.append(elem("h2", "", say("Waiting for a yes")), elem("span", "side-meta", plural(said.rows.length + said.left, "thing", "things")), asking(say("Look again"), told, list));
    rows.append(...said.rows.map(row));
    first.append(head, about, told, said.rows.length ? rows : elem("p", "panel", say("Nothing waits. Nobody has sent an idea or a change since the last answer.")));
    if (said.left) first.append(elem("p", "side-meta", say("{n} more come after these: answer some, then look again.", { n: fmtN(said.left) })));
    page.replaceChildren(first, ...[heard.rows.length && feedback(heard), said.reported.length && box(say("Reported"), said.reported.map(reported)),
      said.refused.length && box(say("Not taken by the site"), said.refused.map(refused)), said.ignored.length && box(say("Ignored"), said.ignored.map(ignored))].filter(Boolean), whoLine(who, told));
  }

  function box(title, rows) {
    const b = elem("section", ""), ul = elem("ul", "team-rows");
    ul.append(...rows);
    b.append(elem("h2", "", title), ul);
    return b;
  }

  // What people wrote about a page: with a login first. An address in it is text and no link, since anybody can write one.
  function feedback(heard) {
    const b = elem("section"), head = elem("div", "side-head"), ul = elem("ul", "team-rows"), near = toldLine();
    b.id = "team-feedback";
    head.append(elem("h2", "", say("Feedback")), elem("span", "side-meta", fmtN(heard.rows.length + heard.left)));
    ul.append(...heard.rows.map((r) => {
      const li = elem("li", "panel"), from = elem("p", "side-meta"), foot = elem("div", "change-row"), told_ = toldLine();
      from.append(...[r.person ? elem("b", "", r.name) : elem("span", "", say("without a login")), r.is === "new" && elem("span", "new-here", say("new here")),
        elem("span", "", dayWords(new Date(r.at * 1000).toISOString().slice(0, 10), { day: "numeric", month: "short" })), r.page && pageLink(r.page, r.page)].filter(Boolean));
      const away = asking(say("Delete"), told_, async () => {
        await askTeam("read", { id: r.id, away: true });
        const old = [...li.childNodes], line = elem("p", "side-meta answered", say("Deleted.")), near_ = toldLine();
        line.append(" ", asking(say("Undo"), near_, async () => { await askTeam("read", { id: r.id, away: false }); li.replaceChildren(...old); away.focus(); }));
        li.replaceChildren(line, near_);
        line.querySelector("button").focus();
      });
      foot.append(...[away, r.person && ignoreButton(r, li, told_)].filter(Boolean), told_);
      li.append(from, elem("p", "wrote", r.text), foot);
      return li;
    }));
    b.append(head, ul);
    if (heard.left) b.append(elem("p", "side-meta", say("{n} more come after these: answer some, then look again.", { n: fmtN(heard.left) })));
    if (heard.without > 1) {
      const all = elem("p", "side-meta"), ask = press(say("Delete all {n} without a login", { n: fmtN(heard.without) }), () => {
        all.replaceChildren(say("Also those that nobody has read."), " ", asking(say("Delete them"), near, async () => { await askTeam("read", { without: heard.now }); await list(); }), " ",
          press(say("Leave it"), () => { all.replaceChildren(ask); ask.focus(); }));
        all.querySelector("button").focus();
      });
      all.append(ask);
      b.append(all, near);
    }
    return b;
  }

  // Everything of a person goes; asked once more in a line below.
  function ignoreButton(r, li, near) {
    const ignore = press(say("Ignore this person"), () => {
      const sure = elem("p", "side-meta");
      sure.append(say("Everything of {name} goes, and nothing more of them comes here. They are not told.", { name: r.name }), " ", asking(say("Ignore them"), near, async () => {
        await askTeam("ignore", { person: r.person, on: true });
        await list();
      }), press(say("Leave it"), () => { sure.remove(); ignore.hidden = false; ignore.focus(); }));
      ignore.hidden = true;
      li.append(sure);
      sure.querySelector("button").focus();
    }, "link");
    return ignore;
  }

  // What an answer leaves in the place of the row: a line, and the way back.
  function answered(li, text, id, again) {
    const old = [...li.childNodes], line = elem("p", "side-meta answered", text), near = toldLine();
    line.append(" ", asking(say("Undo"), near, async () => {
      await askTeam("answer", { id, yes: null });
      li.replaceChildren(...old);
      again.focus();
    }));
    li.replaceChildren(line, near);
    line.querySelector("button").focus();
  }

  function landLink(code) {
    return code === FOR_THE_SITE ? pageLink("ideas.html", say("for this site")) : pageLink(`country.html?c=${encodeURIComponent(code)}`, nameOf(code, english.get(code) || code));
  }

  function row(r) {
    const li = elem("li", "panel"), from = elem("p", "side-meta"), body = elem("div"), near = toldLine(), foot = elem("div", "change-row");
    let idea = r.idea, edit = null;
    from.append(...[elem("b", "", r.name), r.is === "new" ? elem("span", "new-here", say("new here")) : "", elem("span", "", say("on the server since {day}", { day: dayWords(r.since, { day: "numeric", month: "short", year: "numeric" }) })), r.idea && r.named ? elem("span", "", say("wants their name beside it")) : ""].filter(Boolean));
    const write = () => {
      if (r.changes) return body.replaceChildren(changes(r.changes.changes));
      const links = elem("p", "idea-links");
      links.append(...(idea.links || []).map((href) => { const a = elem("a", "", href); Object.assign(a, { href, target: "_blank", rel: "noopener noreferrer nofollow" }); return a; }));
      const top = elem("p", "idea-name");
      top.append(elem("b", "", idea.name), landLink(idea.country));
      body.replaceChildren(top, ...(idea.what ? [elem("p", "", idea.what)] : []), ...(idea.links && idea.links.length ? [links] : []));
    };
    const say_ = (yes, text) => asking(text, near, async () => {
      const now = edit ? edit.read() : idea;
      if (!now && yes && r.idea) return;
      await askTeam("answer", { id: r.id, yes, ...(yes && r.idea ? { idea: now } : {}) });
      if (yes && edit) { idea = now; edit = null; write(); change.hidden = false; }
      answered(li, yes ? say("Yes to {what}.", { what: r.idea ? idea.name : say("the changes of {name}", { name: r.name }) }) : say("No to {what}.", { what: r.idea ? idea.name : say("the changes of {name}", { name: r.name }) }), r.id, yes_);
    }, yes ? "go" : "");
    const yes_ = say_(true, say("Yes")), no = say_(false, say("No"));
    const change = press(say("Change the text"), () => {
      edit = ideaFields(idea, near);
      body.replaceChildren(edit.fields);
      change.hidden = true;
      body.querySelector("input").focus();
    });
    foot.append(...[yes_, no, r.idea && change, ignoreButton(r, li, near)].filter(Boolean), near);
    write();
    li.append(from, body, foot);
    return li;
  }

  // "Italy, now: France, from 2:09:18 on Italy"
  function whereSaid(c) {
    const name = (code) => nameOf(code, english.get(code) || code), of = (code) => (c.towns || []).filter(([x]) => x === code).map(([, town]) => town).join(", ");
    const now = c.parts.map(([t, code], i) => { const land = of(code) ? `${name(code)} (${of(code)})` : name(code); return !i ? land : t === null ? say("then {land}", { land }) : say("from {time} on {land}", { time: fmtTs(t), land }); }).join(", ");
    return c.was.length ? say("not {was}, but: {now}", { was: c.was.map(name).join(", "), now }) : now;
  }

  // "Norway, August 2024: No trip", or how it is called and from when to when it was.
  function tripSaid(c) {
    const t = Object.values(collections).find((x) => x.slug === c.trip), name = t ? t.title : c.trip;
    return `${name}: ${c.is ? [c.title, dateSpan(c.first, c.last)].filter(Boolean).join(", ") : say("No trip")}`;
  }

  // Changes of the archive in words. A yes brings them to the desk of the site, where each of them is asked about.
  function changes(some) {
    const all = elem("details"), ul = elem("ul");
    all.open = some.length <= 5;
    all.append(elem("summary", "", plural(some.length, "change of the archive", "changes of the archive")), ul);
    ul.append(...some.map((c) => {
      const li = elem("li"), v = ofYt.get(c.video), t = Math.floor(c.t || 0);
      const what = c.kind === "subtitle" ? (c.now ? say("\"{was}\" is \"{now}\"", c) : say("nobody said \"{words}\"", { words: c.was }))
        : c.kind === "where" ? whereSaid(c) : c.kind === "with" ? say("{name} is there, too", { name: c.name }) : c.kind === "trip" ? tripSaid(c) : c.kind === "place" ? `${c.of}: ${c.name}, ${c.lat}, ${c.lng}` : c.kind === "count" ? say("Once more: {name}", { name: c.counter }) : c.title;
      li.append(what, " ");
      if (c.note) li.append(elem("q", "", c.note), " ");
      if (c.link) li.append(Object.assign(elem("a", "", c.link), { href: c.link, target: "_blank", rel: "noopener noreferrer nofollow" }), " ");
      if (v) li.append(videoLink(v, t, "", `${streamName(v).name}, ${fmtTs(t)}`));
      else if (c.video) {
        const a = elem("a", "", fmtTs(t));
        Object.assign(a, { href: ytLink(c.video, t), target: "_blank", rel: "noopener noreferrer" });
        li.append(a);
      }
      return li;
    }));
    return all;
  }

  function reported(r) {
    const li = elem("li", "panel"), near = toldLine(), top = elem("p", "idea-name"), foot = elem("div", "change-row");
    top.append(elem("b", "", r.name), landLink(r.country), elem("span", "side-meta", plural(r.times, "report")));
    const keep_ = asking(say("Keep it"), near, async () => { await askTeam("answer", { id: r.id, yes: true }); li.replaceChildren(elem("p", "side-meta", say("{name} stays.", { name: r.name }))); }, "go");
    const away = asking(say("Take it away"), near, async () => { await askTeam("answer", { id: r.id, yes: false }); answered(li, say("{name} is taken away.", { name: r.name }), r.id, keep_); });
    foot.append(keep_, away, near);
    li.append(top, ...r.why.map((w) => elem("q", "", w)), foot);
    return li;
  }

  // Something with a yes that the computer of the site could not read. Nothing brings it there any more.
  function refused(r) {
    const li = elem("li", "panel change-row"), near = toldLine();
    li.append(elem("b", "", r.idea || say("the changes of {name}", { name: r.from })), elem("span", "side-meta", say("The computer of the site could not read it.")),
      asking(say("Delete"), near, async () => { await askTeam("answer", { id: r.id, yes: false }); await list(); }), near);
    return li;
  }

  function ignored(p) {
    const li = elem("li", "panel change-row"), near = toldLine();
    li.append(elem("b", "", p.name), asking(say("Listen to them again"), near, async () => { await askTeam("ignore", { person: p.person, on: false }); await list(); }), near);
    return li;
  }
})();

