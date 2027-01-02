// What people send to the team (T-118): a login with Discord, an idea for a country, "I want to see this", a
// report, a list of changes. It goes to a small program below send/ on the address of this site and waits there
// for the team. Loaded on a site with `[features] send = true`. When the program does not answer, the page
// stays what the last export made of it.
"use strict";

const ANSWER_IN = 8000, IDEA_LONG = { name: 80, what: 300 }, IDEA_LINKS = 5, REPORT_LONG = 200;
const FOR_THE_SITE = "XX";      // in the place of a country: an idea for the site itself (D-265)
const PICKS = [["yes", word("Yes, do it")], ["later", word("Later")], ["no", word("No")]];     // what the streamer says to one
const LOGIN_WORDS = {
  again: word("The login did not work. Begin again."),
  server: word("You are not on the Discord server of this site, so you can not send anything."),
  discord: word("Discord does not answer now. Try again later."),
};
// What the program answers, so that the page can say it in its language.
const ANSWERS = [word("That is enough for today. Thank you."), word("Too much waits already. Try again in a few days."), word("This idea is not there any more."), word("This country takes no ideas."),
  word("Too many at once. Try again."), word("Log in first."), word("Only the team sees this."), word("Only the streamer picks."), word("It is in the archive already, or a day has passed."), word("Something went wrong here. Try again later."),
  word("This site takes no feedback."), word("The calculation of your browser did not fit. Try again."), word("There is no more room for feedback without a login. Log in with Discord, then it goes through."), word("It is not there any more.")];

class NotNow extends Error {}

// The program's answer; NotNow says why there is none, in words for a reader.
async function askTeam(what, body, proof) {
  let r, said;
  try {
    r = await fetch(`send/${what}`, { signal: AbortSignal.timeout(ANSWER_IN), ...(body ? { method: "POST", body: typeof body === "string" ? body : JSON.stringify(body), headers: proof ? { "X-Proof": proof } : {} } : {}) });
    said = r.status === 429 && !/json/.test(r.headers.get("content-type")) ? { error: "Too many at once. Try again." } : await r.json();      // from the web server, as a page; the program says itself that a day is full
  } catch (_) {
    throw new NotNow(say("There is no answer now. Try again later."));
  }
  if (r.ok) return said;
  throw Object.assign(new NotNow(ANSWERS.includes(said.error) ? say(said.error) : String(said.error || r.status)), { status: r.status });
}

// The browser remembers somebody of the team, so that every page has the way to their list. Who is off the team loses it.
async function askWho() {
  const who = await askTeam("me");
  if (who.name && (who.is === "team") !== kept("team", false)) keep("team", who.is === "team");
  return who.name ? who : null;
}

// To Discord and back to this page; `then` is what the press was for.
function toLogin(then = {}) {
  try { sessionStorage.setItem(here("login"), JSON.stringify(then)); } catch (_) { /* the reader presses once more */ }
  location.href = `send/in?to=${encodeURIComponent((location.pathname.split("/").pop() || "index.html") + location.search)}`;
}

function afterLogin() {
  try {
    const then = JSON.parse(sessionStorage.getItem(here("login")));
    sessionStorage.removeItem(here("login"));
    return then;
  } catch (_) { return null; }
}

// The way back from Discord ended with "?login=why".
function loginFailed() {
  const q = new URLSearchParams(location.search), why = LOGIN_WORDS[q.get("login")];
  q.delete("login");
  history.replaceState(null, "", `${location.pathname}${q.size ? `?${q}` : ""}${location.hash}`);
  const then = afterLogin();
  if (!why) return;
  const box = elem("p", "panel login-failed", say(why));
  if (then && then.send) box.append(` ${say("It is not sent, and it is in your list:")} `, pageLink("words.html#suggestions", say("My suggestions")));
  box.setAttribute("role", "alert");
  underHeader(box);
}

function press(text, onClick, className = "") {
  const b = elem("button", className, text);
  b.type = "button";
  b.addEventListener("click", () => onClick(b));
  return b;
}

// A press that asks the program: it waits, and a refusal is written into `told`.
function asking(text, told, act, className) {
  return press(text, async (b) => {
    b.disabled = true;
    told.textContent = "";
    try {
      await act(b);
    } catch (e) {
      if (!(e instanceof NotNow)) throw e;
      told.textContent = e.message;
    } finally {
      b.disabled = false;
    }
  }, className);
}

function toldLine() {
  const p = elem("p", "side-meta");
  p.setAttribute("role", "status");
  return p;
}

const readByTeam = () => elem("p", "side-meta", say("You log in with Discord. This site learns your name and your number there and since when you are on the server, nothing else. The team reads what you send before anybody else does."));

// "You are Mika. Log out", for the team with the way to its list.
function whoLine(who, told) {
  const p = elem("p", "side-meta who-line");
  p.append(elem("span", "", say("You are {name}.", { name: who.name })), ...(who.is === "team" && !document.getElementById("team-page") ? [pageLink("team.html", say("The list of the team"))] : []),
    asking(say("Log out"), told, async () => { await askTeam("out", {}); location.reload(); }, "link"));
  return p;
}

// name, text and links of an idea, with what is there already -> {fields, read}. read() is the idea, or null
// when something is wrong, which is said then.
function ideaFields(idea, told) {
  const fields = elem("div", "change-fields"), inputs = {}, site = idea.country === FOR_THE_SITE;
  for (const [key, text] of [["name", say("What is it called?")], ["what", say(site ? "What would it do, and who would like it? One or two sentences" : "Why is it fun to watch? One or two sentences")],
    ["links", say(site ? "Links, one in a line. May stay empty" : "Links, one in a line: Wikipedia, a video, a map")]]) {
    const label = elem("label", "", text), input = elem(key === "name" ? "input" : "textarea");
    if (key === "name") Object.assign(input, { type: "text", autocomplete: "off" });
    else input.rows = 2;
    if (IDEA_LONG[key]) input.maxLength = IDEA_LONG[key];
    input.value = key === "links" ? (idea.links || []).join("\n") : idea[key] || "";
    input.addEventListener("input", () => { input.removeAttribute("aria-invalid"); told.textContent = ""; });
    inputs[key] = input;
    label.append(input);
    fields.append(label);
  }
  const wrong = (key, text) => {
    told.textContent = text;
    inputs[key].setAttribute("aria-invalid", "true");
    inputs[key].focus();
    return null;
  };
  const read = () => {
    const name = oneLineOf(inputs.name.value), links = inputs.links.value.split(/\s+/).filter(Boolean);
    if (!name) return wrong("name", say("An idea needs a name."));
    if (links.length > IDEA_LINKS || !links.every((x) => x.length <= 300 && canOpen(x))) return wrong("links", say("At most {n} links, and each begins with https://", { n: IDEA_LINKS }));
    return { country: idea.country, name, what: oneLineOf(inputs.what.value), links };
  };
  return { fields, read };
}

// An address that a browser takes: the program asks for the same.
function canOpen(x) {
  try { return /^https:\/\/[^\s"'<>\\]+$/.test(x) && /\.[^.\d][^.]*\.?$/.test(new URL(x).hostname); } catch (_) { return false; }
}

const oneLineOf = (text) => text.replace(/[\p{Cc}\p{Cf}]/gu, (c) => (/\s/.test(c) ? " " : c === "\u200d" || c === "\u200c" ? c : "")).replace(/\s+/g, " ").trim();

// The ideas of one country, or those for the site: `own` are those of the page, `draw(ideas, more, who)` writes them, and
// more(idea) are the buttons below each. `who` is the reader after a login, with `picks` for the streamer.
async function mountSending(box, code, own, draw) {
  const tools = elem("div", "sending"), told = toldLine(), then = afterLogin(), asked = location.hash === "#have-idea";
  let who = null, said = null, form = null;
  box.append(tools);
  try {
    [said, who] = await Promise.all([askTeam("ideas"), askWho()]);
  } catch (e) {
    if (!(e instanceof NotNow)) throw e;
    tools.append(elem("p", "side-meta", say("Sending an idea does not work at the moment.")));
    if (asked) box.scrollIntoView({ block: "center" });
    return;
  }

  // How many want what I want, as the program says it to me.
  const know = () => { if (who) Object.assign(said.wants, who.wants); };
  know();

  // Somebody whose hour is over logs in once more.
  const send = async (what, body) => {
    try {
      return await askTeam(what, body);
    } catch (e) {
      if (e.status === 401) { who = null; show(); }
      throw e;
    }
  };

  function wantButton(i, near) {
    const b = asking("", near, async () => {
      if (!who) return toLogin({ want: i.id });
      const on = !(i.id in who.wants), { want } = await send("want", { id: i.id, on });
      said.wants[i.id] = want;
      if (on) who.wants[i.id] = want;
      else delete who.wants[i.id];
      write();
    }, "want");
    const write = () => {
      const n = said.wants[i.id] || 0;
      b.setAttribute("aria-pressed", String(Boolean(who && i.id in who.wants)));
      b.setAttribute("aria-label", `${say("I want to see this")}: ${i.name}, ${n}`);
      b.replaceChildren(say("I want to see this"), ...(n ? [elem("b", "", fmtN(n))] : []));
    };
    write();
    return b;
  }

  // What the streamer says to an idea for the site; the same press again takes it back.
  function pickButtons(i, near) {
    const group = elem("div", "picks");
    group.setAttribute("role", "group");
    group.setAttribute("aria-label", say("Your answer to {name}", { name: i.name }));
    group.append(...PICKS.map(([is, text]) => {
      const b = asking(say(text), near, async () => {
        const pick = i.pick === is ? "" : is;
        await send("pick", { id: i.id, pick });
        said.picks = { ...said.picks, [i.id]: pick };
        show();
        const again = [...document.querySelectorAll(".picks button")].find((x) => x.dataset.of === `${i.id} ${is}`);
        if (again) again.focus();
      }, "pill");
      b.dataset.of = `${i.id} ${is}`;
      b.setAttribute("aria-pressed", String(i.pick === is));
      return b;
    }));
    return group;
  }

  function reportButton(i) {
    const b = press(say("Report"), () => {
      if (!who) return toLogin();
      const li = b.closest("li"), old = li.querySelector(".change-form");
      if (old) return old.remove();
      const f = elem("form", "change-form"), label = elem("label", "", say("What is wrong with it? May stay empty")), input = elem("input");
      Object.assign(input, { type: "text", maxLength: REPORT_LONG, autocomplete: "off" });
      label.append(input);
      const row = elem("div", "change-row"), here_ = toldLine(), go = iconed(elem("button", "go", say("Tell the team")), "send");
      row.append(go, press(say("Leave it"), () => { f.remove(); b.focus(); }), here_);
      f.append(label, row);
      f.addEventListener("submit", async (e) => {
        e.preventDefault();
        go.disabled = true;
        try {
          await send("report", { id: i.id, why: oneLineOf(input.value) });
          f.replaceChildren(elem("p", "side-meta", say("The team was told. Thank you.")));
        } catch (x) {
          if (!(x instanceof NotNow)) throw x;
          here_.textContent = x.message;
          go.disabled = false;
        }
      });
      li.append(f);
      input.focus();
    }, "link report");
    b.setAttribute("aria-label", `${say("Report")}: ${i.name}`);
    return b;
  }

  function show() {
    const gone = new Set(said.gone), there = new Set(own.map((i) => i.id));
    const some = [...own.filter((i) => !gone.has(i.id)), ...(said.ideas[code] || []).filter((i) => !there.has(i.id))].map((i) => ({ ...i, want: said.wants[i.id] || 0, pick: (said.picks || {})[i.id] ?? i.pick ?? "" }));
    draw(some.sort((a, b) => Boolean(a.done) - Boolean(b.done) || b.want - a.want), (i) => {
      const near = toldLine();
      return i.done ? [] : [wantButton(i, near), who && who.picks && code === FOR_THE_SITE && pickButtons(i, near), reportButton(i), near].filter(Boolean);
    }, who);
    const mine = who ? who.waiting.filter((i) => i.country === code) : [], waits = elem("ul", "waits");
    waits.append(...mine.map((i) => { const li = elem("li"); li.append(elem("b", "", i.name), " ", elem("span", "side-meta", say("waits for the team; only you see it"))); return li; }));
    const open = press(say("I have an idea"), () => {
      if (!who) return toLogin({ idea: true });
      if (form) return close();
      write();
    }, "go");
    open.id = "have-idea";
    open.setAttribute("aria-expanded", String(Boolean(form)));
    tools.replaceChildren(...[mine.length && waits, open, form, told, who ? whoLine(who, told) : readByTeam()].filter(Boolean));
  }

  function close() {
    form = null;
    show();
    document.getElementById("have-idea").focus();
  }

  function write(idea = {}) {
    form = elem("form", "change-form");
    const near = toldLine(), { fields, read } = ideaFields({ ...idea, country: code }, near), row = elem("div", "change-row"), go = iconed(elem("button", "go", say("Send it to the team")), "send");
    const named = elem("input"), tick = elem("label", "tick");
    named.type = "checkbox";
    tick.append(named, say("Show my name beside it: {name}", { name: who.name }));
    row.append(go, press(say("Leave it"), close), near);
    form.append(fields, tick, elem("p", "side-meta", say(code === FOR_THE_SITE ? "Everybody can read it once the team says yes." : "Everybody can read it once the team says yes. Leave out when somebody will be there.")), row);
    form.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const idea = read();
      if (!idea) return;
      go.disabled = true;
      try {
        await send("send", { idea, named: named.checked });
        [said, who] = await Promise.all([askTeam("ideas"), askWho()]);
        know();
        close();
        told.textContent = who && who.is === "team" ? say("It is on the page.") : say("Sent. It is on the page as soon as the team says yes.");
      } catch (x) {
        if (!(x instanceof NotNow)) throw x;
        near.textContent = x.message;
        go.disabled = false;
      }
    });
    show();
    form.querySelector(idea.name ? "textarea" : "input").focus();
  }

  // Something of the page as the beginning of an idea: {name, links}.
  const suggest = (idea) => (who ? write(idea) : toLogin({ idea }));

  show();
  if (!then && asked) {                 // from the first page: the form, or the button that leads to it
    if (who) write();
    else document.getElementById("have-idea").focus();
    tools.scrollIntoView({ block: "center" });
  }
  if (!then) return suggest;
  box.scrollIntoView({ block: "nearest" });
  if (!who) return suggest;
  if (then.idea) write(then.idea === true ? {} : then.idea);
  const wanted = then.want && !(then.want in who.wants) && [...own, ...(said.ideas[code] || [])].find((i) => i.id === then.want);
  if (wanted) {
    try {
      said.wants[wanted.id] = who.wants[wanted.id] = (await send("want", { id: wanted.id, on: true })).want;
      show();
    } catch (e) {
      if (!(e instanceof NotNow)) throw e;
      told.textContent = e.message;
    }
  }
}

// The box of a helper's changes (suggest.js): one press sends the file that it would save. `make()` is that
// file, `sent()` empties the list. Without an answer of the program the file is still there.
function mountSendFile(make, sent) {
  const box = elem("div", "sending"), told = toldLine();
  const show = (who) => box.replaceChildren(who ? asking(say("Send them to the team"), told, async () => {
    try {
      await askTeam("send", { file: JSON.stringify(make()) });
    } catch (e) {
      if (e.status === 401) show(null);
      throw e;
    }
    told.textContent = say("Sent. The team sees each change before it counts.");
    sent();
  }, "go") : press(say("Log in with Discord to send them"), () => toLogin(), "go"), ...(who ? [whoLine(who, told)] : [readByTeam()]));
  askWho().then((who) => { show(who); afterLogin(); }, () => {});
  return { box, told };
}

