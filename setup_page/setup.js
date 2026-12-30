// The setup wizard (D-111): one page, six steps, one address part each (#channel ...).
// It asks the small server behind it for today's answers and hands back the ones that changed.
"use strict";

const DEMO = { title: "Trail Archive", footer: "A fan-made archive" };   // the preview while a field is empty
const COLOURS = [["blue", "#4ea1ff"], ["amber", "#e0a030"], ["green", "#4fbf8b"], ["pink", "#f08bb4"], ["violet", "#a99bf5"]];

const page = document.getElementById("page");
const skipped = new Set();
let undone = false;
let state = null;          // what the server said last
let one = false;           // a single answer is being changed: from the last page and back to it

const languageName = new Intl.DisplayNames(["en"], { type: "language", fallback: "none" });

function nameOf(code) {
  return languageName.of(code) || code;
}

// "Korean" or "ko" -> "ko"; null for what is no language
function codeOf(text) {
  const t = text.trim().toLowerCase();
  if (/^[a-z]{2,3}$/.test(t) && languageName.of(t)) return t;
  for (let a = 97; a < 123; a++) {
    for (let b = 97; b < 123; b++) {
      const code = String.fromCharCode(a, b);
      if ((languageName.of(code) || "").toLowerCase() === t) return code;
    }
  }
  return null;
}

// --- parts of a step ----------------------------------------------------------------------

function choice(type, name, checked, text, more, props = {}) {
  const input = el("input", { type, name, checked, ...props });
  return Object.assign(el("label", { className: "choice" }, input,
    el("span", {}, text, el("span", { className: "small" }, more))), { input });
}

// A setting that protects somebody: its text says what a visitor sees when it is off, in the
// colour of an error, for as long as it is off.
function guard(name, on, text, more, off) {
  const c = choice("checkbox", name, on, text, more), warning = el("p", { className: "warned", role: "status" });
  const say = () => { warning.textContent = c.input.checked ? "" : off; warning.hidden = c.input.checked; };
  c.input.addEventListener("change", say);
  say();
  return { box: el("div", {}, c, warning), read: () => c.input.checked };
}

// Two ways, one of them chosen: read() is true for the first.
function eitherOr(name, legend, first, value, yes, no) {
  const a = choice("radio", name, value === first, ...yes), b = choice("radio", name, value !== first, ...no);
  return { box: el("fieldset", {}, el("legend", {}, legend), a, b), read: () => (a.input.checked ? first : !first) };
}

// A list of words: Enter or a comma adds one, and so does saving with a word still in the box.
function wordList(id, words, hint) {
  const list = [...words];
  const input = el("input", { type: "text", id, placeholder: hint, autocomplete: "off" });
  const box = el("div", { className: "chips" }, input);
  const add = () => {
    for (const w of input.value.split(",").map((s) => s.trim()).filter(Boolean)) if (!list.includes(w)) list.push(w);
    input.value = "";
    draw();
  };
  function draw() {
    box.replaceChildren(...list.map((w) => el("span", { className: "chip" }, w, el("button", { type: "button",
      "aria-label": `take ${w} off the list`, onclick: () => { list.splice(list.indexOf(w), 1); draw(); input.focus(); } },
      "\u00d7"))), input);
  }
  input.addEventListener("keydown", (e) => {
    if (e.isComposing || (e.key !== "Enter" && e.key !== ",")) return;
    e.preventDefault();
    add();
    input.focus();
  });
  draw();
  return { box, read: () => { if (input.value.trim()) add(); return [...list]; } };
}

// One language: a tick, and under it which streams, each choice with the time it takes.
function language(lang, today) {
  const tick = choice("checkbox", "language", Boolean(today), nameOf(lang), "Streams that are not spoken in it.",
    { onchange: () => { which.hidden = !tick.input.checked; } });
  const which = el("fieldset", { className: "which", id: `trips-${lang}`, tabIndex: -1, hidden: !today });
  let every = null, trips = [];
  ask(`work/${lang}`).then((w) => {
    const some = today ? Boolean(today.trips) : w.all.long && w.trips.length > 0;
    every = choice("radio", `which-${lang}`, !some, "every stream", `${plural(w.all.streams, "stream")} to do: ${w.all.time}`);
    if (!w.trips.length && !today?.trips) {
      which.replaceChildren(small(`${plural(w.all.streams, "stream")} to do: ${w.all.time}`));
      return;                                                  // no trip to choose from
    }
    const only = choice("radio", `which-${lang}`, some, "only these trips", "Tick them below.", { disabled: !w.trips.length });
    trips = w.trips.map((t) => [t.slug, choice("checkbox", `trip-${lang}`, Boolean(today?.trips?.includes(t.slug)), t.title,
      `${plural(t.streams, "stream")} to do: ${t.time}`, { onchange: () => { only.input.checked = true; } })]);
    which.replaceChildren(el("legend", { className: "small" }, `Which streams into ${nameOf(lang)}`), every, only,
      el("div", { className: "which" }, ...trips.map((t) => t[1])));
  }, (e) => which.replaceChildren(e.message));
  return { box: el("div", { className: "field" }, tick, which),
    tick: () => { tick.input.checked = true; which.hidden = false; },
    read: () => {
      if (!tick.input.checked) return null;
      if (!every) return today || { lang, trips: null };      // the times have not come yet: the server asks about long ones
      return { lang, trips: every.input.checked ? null : trips.filter((t) => t[1].input.checked).map((t) => t[0]) };
    } };
}

function field(label, input) {
  return el("label", { className: "field" }, el("span", {}, label), input);
}

function code(text) {
  return el("code", {}, text);
}

function small(...kids) {
  return el("span", { className: "small" }, ...kids);
}

// --- the six steps: what they show, and read(), the answers as they stand on the page ------

const STEPS = [{
  id: "channel", name: "Channel", what: "where your streams are", head: "Where are your streams?",
  lead: "The page on YouTube that lists them. More than one is fine, one per line.",
  writes: () => ["Writes ", code("urls"), " and ", code("title_date"), " under ", code("[channel]"), " in vodlore.toml."],
  short: (a) => (a.urls.length ? plural(a.urls.length, "link") : "no link yet"),
  build(a) {
    const urls = el("textarea", { rows: Math.max(3, a.urls.length), value: a.urls.join("\n"), id: "urls", spellcheck: false,
      placeholder: "https://www.youtube.com/@your-channel/streams" });
    const date = choice("checkbox", "title_date", a.title_date, "A date in the title is the day of the stream",
      'For titles like "2024 03 01 Harbour walk". Without it the day of the upload counts.');
    return { parts: [field("Channel links", urls), small("Titles and captions are fetched, never the videos themselves. "
      + "A plain channel link gets /streams added, the tab with the live streams."), date],
      read: () => ({ urls: urls.value.split("\n").map((s) => s.trim()).filter(Boolean), title_date: date.input.checked }) };
  },
}, {
  id: "private", name: "Private", what: "what never appears, and what appears later", head: "What stays private?",
  lead: "Set before anything is on the site. Everything here can be taken back later.",
  writes: () => ["Writes ", code("place_delay_days"), ", ", code("hide_nights"), ", ", code("hold_minutes"), ", ", code("hold_days"), ", ", code("hold_returns"), " and ",
    code("keep_removed"), " in vodlore.toml, ", code("blocked_words"),
    " in data/overrides.toml."],
  short: (a) => [a.place_delay_days ? plural(a.place_delay_days, "day") : "places at once",
    a.hide_nights ? "" : "nights on the map", a.hold_minutes ? a.place_delay_days < a.hold_days ? `hotel talk after ${plural(a.hold_days, "day")}` : "" : "hotel talk at once",
    a.hold_minutes && !a.hold_returns ? "hotel talk of towns you come back to" : "",
    `deleted streams ${a.keep_removed ? "stay" : "leave"}`,
    a.blocked_words.length ? `${plural(a.blocked_words.length, "word")} never appear${a.blocked_words.length === 1 ? "s" : ""}` : "",
  ].filter(Boolean).join(", "),
  build(a) {
    const days = el("input", { type: "number", id: "place_delay_days", min: 0, max: 3650, step: 1, value: a.place_delay_days });
    const soon = el("p", { className: "warned", role: "status" });
    const say = () => {
      const n = days.value === "" ? 14 : Number(days.value);
      soon.textContent = n === 0 ? "With 0 the map and the search say where you are today. Only do it if every stream says so anyway."
        : n < 7 ? `Whoever looks is only ${plural(n, "day")} behind you. 14 is safer.` : "";
      soon.hidden = n >= 7;
    };
    days.addEventListener("input", say);
    say();
    const nights = guard("hide_nights", a.hide_nights, "The map leaves out where you slept",
      "A day ends in a bed and the next one starts there. The line stops a few kilometres before, hotels and camps are not named.",
      "Every hotel is then on the map, and anybody sees which one you come back to. Please leave this on.");
    const beds = el("input", { type: "number", id: "hold_days", min: 1, max: 3650, step: 1, value: a.hold_days });
    const minutes = guard("hold_minutes", a.hold_minutes, "What a new stream says about hotels waits",
      "The minute around \"hotel\", \"check in\" and the like can not be searched before that, and some random minutes with it.",
      "The word \"hotel\" in the search box then finds tonight's hotel. Please leave this on.");
    const again = guard("hold_returns", a.hold_returns, "Hotel talk stays hidden in towns you come back to, and where no town is known",
      "Next time it may be the same hotel. You came back when a stream somewhere else lies between two in the town, or more than 30 days. You write the towns down in vodlore admin, under \"Where\".",
      "Two weeks after a stay everybody can then look up where you slept, also in a town you will be in again. Please leave this on.");
    const removed = eitherOr("keep_removed", "When you delete a stream on YouTube", false, a.keep_removed,
      ["it leaves this site too", "Title, words, places and moments go at the next update. The captions stay on this computer."],
      ["it stays here", "Its text stays searchable; the video is gone."]);
    const words = wordList("blocked_words", a.blocked_words, "add a word or a name");
    return { parts: [el("div", {}, el("label", { className: "inline" }, "Places and routes appear ", days, " days after the stream"),
      small("A fresh route says where you are now. Days in one place appear together, after you left."), soon),
    nights.box, minutes.box, el("div", {}, el("label", { className: "inline" }, "Hotel talk can be found after ", beds, " days"),
      small("Also when places show at once. Never sooner than the places.")), again.box, removed.box,
    el("div", { className: "field" }, el("label", { htmlFor: "blocked_words" }, "Words that never appear"), words.box,
      small("Gone from search, pages and suggestions. An own clip can still let a name be heard."))],
    read: () => ({ place_delay_days: days.value === "" ? null : Number(days.value), hide_nights: nights.read(),
      hold_minutes: minutes.read(), hold_days: beds.value === "" ? null : Number(beds.value), hold_returns: again.read(), keep_removed: removed.read(),
      blocked_words: words.read() }) };
  },
}, {
  id: "looks", name: "Looks", what: "a name, a line below, one colour", head: "How does it look?",
  lead: "The preview changes as you type. Dark or light follows the visitor.",
  writes: () => ["Writes ", code("title"), ", ", code("streamer"), ", ", code("streamer_page"), ", ", code("footer"), " and ", code("accent"), " under ", code("[site]"), " in vodlore.toml."],
  short: (a) => [a.title || "no name yet", (COLOURS.find((c) => c[1] === a.accent) || [a.accent])[0]].join(", "),
  build(a) {
    const title = el("input", { type: "text", id: "title", value: a.title, maxLength: 200, oninput: () => draw() });
    const streamer = el("input", { type: "text", id: "streamer", value: a.streamer, maxLength: 60 });
    const page = el("input", { type: "url", id: "streamer_page", value: a.streamer_page, maxLength: 200, placeholder: "https://" });
    const footer = el("input", { type: "text", id: "footer", value: a.footer, maxLength: 200, oninput: () => draw() });
    const own = el("input", { type: "text", id: "accent", value: a.accent, maxLength: 7, spellcheck: false, oninput: () => paint() });
    const dots = COLOURS.map(([name, hex]) => {
      const b = el("button", { type: "button", className: "swatch", title: name, "aria-label": name, onclick: () => { own.value = hex; paint(); } });
      b.style.background = hex;
      return b;
    });
    const themes = Object.entries(state.themes).map(([name, colours]) => {
      const box = el("div", { className: "preview", role: "img", "aria-label": `how a page looks with it, ${name}` });
      for (const [k, v] of Object.entries(colours)) box.style.setProperty(`--p-${k}`, v);
      return [name, box];
    });
    function draw() {
      for (const [, box] of themes) {
        box.replaceChildren(el("div", {}, el("strong", {}, title.value.trim() || DEMO.title), el("span", { className: "tab" }, "Streams"),
          el("span", { className: "dim" }, "Words"), el("span", { className: "dim" }, "Map")),
        el("div", {}, el("span", { className: "dim" }, "2025-04-18"), el("span", { className: "linked" }, "Harbour walk, day 1"),
          el("span", { className: "dim" }, "6:12:40")),
        el("div", { className: "dim" }, footer.value.trim() || DEMO.footer));
      }
    }
    let latest = 0;
    async function paint() {
      const hex = own.value.trim().toLowerCase(), turn = ++latest;
      dots.forEach((b, i) => b.setAttribute("aria-pressed", String(COLOURS[i][1] === hex)));
      if (!/^#([0-9a-f]{3}|[0-9a-f]{6})$/.test(hex)) return;
      const tones = await ask(`tones/${hex.slice(1)}`).catch(() => null);
      if (tones && turn === latest) for (const [name, box] of themes) box.style.setProperty("--p-accent", tones[name]);
    }
    draw();
    paint();
    return { parts: [el("div", { className: "pair" }, field("Name of the site", title), field("Line at the bottom of every page", footer)),
      el("div", { className: "pair" }, field("Name of the streamer", streamer), field("Their own page", page)),
      small("The first page says \"Every stream of\" and this name, which leads to their page. Without a name it names nobody."),
      el("div", { className: "field" }, el("span", {}, "Colour of links and buttons"),
        el("div", { className: "swatches" }, ...dots, el("label", {}, "your own ", own)),
        small("Too pale to read on white, or too dark on black? That theme then gets another tone of it. You see both.")),
      el("div", { className: "previews" }, ...themes.map((t) => t[1]))],
    read: () => ({ title: title.value.trim(), streamer: streamer.value.trim(), streamer_page: page.value.trim(), footer: footer.value.trim(), accent: own.value.trim().toLowerCase() }) };
  },
}, {
  id: "visitors", name: "Visitors", what: "what they can press", head: "What can visitors do?",
  lead: "Each of these is a button on the site. Off means the button is not there.",
  writes: () => ["Writes ", code("play_here"), ", ", code("random"), ", ", code("my_list"), ", ", code("suggest"), " and ", code("suggest_changes"), " under ", code("[features]"), ", ",
    code("never_random"), " under ", code("[site]"), ", ", code("on_page"), " under ", code("[clips]"), "."],
  short: (a) => [a.play_here && "Play here", a.random && "Random moment", a.my_list && "Keep", (a.suggest || a.suggest_changes) && "Suggest", a.on_page && "own clips"]
    .filter(Boolean).join(", ") || "no buttons",
  build(a) {
    const play = choice("checkbox", "play_here", a.play_here, "Play here",
      "Plays a moment in a small box on your page. YouTube then sees the visit, and the box says so.");
    const random = choice("checkbox", "random", a.random, "Random moment",
      "Opens a chapter or a chosen moment by chance. Never a minute that was taken out.", { onchange: () => { more.hidden = !random.input.checked; } });
    const words = wordList("never_random", a.never_random, "add a word");
    const more = el("details", { hidden: !a.random }, el("summary", {}, "What it never opens"),
      el("label", { className: "small", htmlFor: "never_random" }, "Chapters with one of these words. They stay on the site and in the search."), words.box);
    const suggest = choice("checkbox", "suggest", a.suggest, "Suggest this moment",
      "Copies a line the visitor can send you. The page itself sends nothing.");
    const mine = choice("checkbox", "my_list", a.my_list, "Keep",
      "Puts a moment into the visitor's own list, which plays one after another and is shared as a link. It lives in their browser, not here.");
    const changes = choice("checkbox", "suggest_changes", a.suggest_changes, "Suggest a change",
      "For somebody who helps you: beside each line, moment and place. They save their changes as a small file and send it to you; you accept or refuse each one in vodlore admin. The page itself sends nothing.");
    const clips = choice("checkbox", "on_page", a.on_page, "Own clips on the moments you choose",
      'Needs space where the site is hosted: about 6 MB for 20 seconds. None shows before a moment asks for one: "Own clips" in the manual.');
    return { parts: [play, random, more, mine, suggest, changes, clips], read: () => ({ play_here: play.input.checked, random: random.input.checked,
      never_random: words.read(), suggest: suggest.input.checked,
      my_list: mine.input.checked, suggest_changes: changes.input.checked, on_page: clips.input.checked }) };
  },
}, {
  id: "trips", name: "Trips and challenges", what: "how a trip is told", head: "How is a trip told?",
  lead: "Each trip or series gets a page with its hours, route, words, moments and challenges.",
  writes: () => ["Writes ", code("count_failed"), " under ", code("[features]"), " in vodlore.toml."],
  short: (a) => `failed ones are ${a.count_failed ? "" : "not "}counted`,
  build(a) {
    const count = eitherOr("count_failed", "Challenges that failed", true, a.count_failed,
      ["are counted", "The top of a trip shows how it went, fails included."],
      ["are not counted", "The number shows what was done. A failed one you wrote down still stands in the list."]);
    const tile = (big, text) => el("div", {}, small("Challenges"), el("span", { className: "big" }, big), small(text));
    return { parts: [count.box, el("div", { className: "tiles" }, tile("4 of 6", "counted: one failed, one not finished"),
      tile("4 done", "not counted")), small("Only challenges and words you write down yourself appear. The program guesses neither.")],
    read: () => ({ count_failed: count.read() }) };
  },
}, {
  id: "translation", name: "Translation", what: "streams in another language", head: "Translate streams?",
  lead: "Into which languages. The original always stands beside it, marked as made by a program.",
  writes: () => ["Writes a ", code("[[translate.into]]"), " block for each language in vodlore.toml."],
  short: (a) => (a.languages.length ? `into ${a.languages.map((e) => nameOf(e.lang)
    + (e.trips ? ` (${plural(e.trips.length, "trip")})` : "")).join(", ")}` : "none"),
  build(a) {
    const found = el("div", { className: "box", role: "status" }, "Looking for a translation model on this computer ...");
    ask("model").then((m) => found.replaceChildren(...(m.found ? [`Found on this computer: a translation model, ${m.name}.`]
      : [`No translation model was found: ${m.name} does not answer. `, small("You can choose now and install it later. The manual says how, "
        + 'under "vodlore translate".')])), (e) => found.replaceChildren(e.message));
    const had = new Map(a.languages.map((e) => [e.lang, e]));
    const list = new Map([...new Set([...had.keys(), "en", ...state.facts.spoken])].map((c) => [c, language(c, had.get(c))]));
    const box = el("div", { className: "field" }, ...[...list.values()].map((l) => l.box));
    const other = el("input", { type: "text", id: "languages", placeholder: "name or two letters, then Enter", autocomplete: "off" });
    function add() {
      const more = codeOf(other.value);
      if (!more) throw new Refused({ error: `"${other.value.trim()}" is not a language this page knows.`, field: "languages" }, 422);
      if (!list.has(more)) {
        list.set(more, language(more));
        box.append(list.get(more).box);
      }
      list.get(more).tick();
      other.value = "";
    }
    other.addEventListener("keydown", (e) => {
      if (e.isComposing || e.key !== "Enter" || !codeOf(other.value)) return;    // an unknown one is told on saving
      e.preventDefault();
      add();
    });
    return { parts: [found, box, field("Another language", other), small("Nothing starts by itself. The time is a graphics card's; without one it is many times that.")],
      read: () => {
        if (other.value.trim()) add();
        return { languages: [...list.values()].map((l) => l.read()).filter(Boolean) };
      } };
  },
}];

// --- the pages ----------------------------------------------------------------------------

function show(className, title, ...kids) {
  page.className = className;
  page.replaceChildren(...kids.filter((k) => k != null));
  document.title = `${title} - setup`;
  const h = page.querySelector("h1");
  h.tabIndex = -1;
  h.focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

function go(id) {
  if (location.hash === `#${id}`) draw();
  else location.hash = id;
}

function button(text, onclick, className = "") {
  return el("button", { type: "button", className, onclick }, text);
}

function start() {
  show("start", "Set up your archive", el("h1", {}, "Set up your archive"),
    el("p", {}, "Six short steps, most of them one or two choices. Each can be skipped, and every answer can be changed later by starting this again."),
    el("p", { className: "box" }, "The answers are written into this archive: ", el("b", {}, state.archive.name),
      state.facts.videos ? `, ${plural(state.facts.videos, "video")}` : ", still empty", el("br"), small(state.archive.path)),
    el("div", { className: "buttons" }, button("Start setup", () => { one = false; go("channel"); }, "go"),
      button("Skip setup", () => { STEPS.forEach((s) => skipped.add(s.id)); go("done"); })),
    el("p", { className: "small" }, state.facts.videos ? "Skip setup changes nothing: every setting stays as it is."
      : "Skip setup writes nothing: the archive then runs on its defaults."),
    el("ol", {}, ...STEPS.map((s) => el("li", {}, el("a", { href: `#${s.id}` }, s.name), `: ${s.what}`))),
    el("p", { className: "small rule" }, "This page runs on this computer only and ends when you close setup. Nothing is sent anywhere."));
}

function step(n, message) {
  const s = STEPS[n], last = one || n + 1 === STEPS.length, next = last ? "done" : STEPS[n + 1].id;
  const today = state.answers[s.id];
  const { parts, read } = s.build(today);
  const problem = el("div", { className: "problem", role: "alert", hidden: !message }, message || "");
  const save = el("button", { type: "submit", className: "go" }, last ? "Save and finish" : "Save and next");

  async function send(sure) {
    problem.hidden = true;
    for (const e of form.querySelectorAll(".error")) e.remove();
    for (const e of form.querySelectorAll("[aria-invalid]")) e.removeAttribute("aria-invalid");
    save.disabled = true;
    try {
      const now = read();
      const changed = Object.fromEntries(Object.entries(now).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(today[k])));
      if (Object.keys(changed).length) state = await ask("save", { step: s.id, answers: changed, rev: state.rev, sure });
      skipped.delete(s.id);
      undone = false;
      go(next);
    } catch (e) {
      if (!(e instanceof Refused)) throw e;
      if (e.ask) {
        problem.replaceChildren(e.message, button(e.ask, () => send(true)));
      } else if (e.field && document.getElementById(e.field)) {
        const input = document.getElementById(e.field);
        const said = el("span", { className: "error", id: "error", role: "alert" }, e.message);
        input.setAttribute("aria-invalid", "true");
        input.setAttribute("aria-describedby", "error");
        (input.closest(".field, .inline, .swatches") || input).after(said);
        input.focus();
        return;
      } else if (e.status === 409) {         // the files are not what this page read: show them as they are
        state = await ask("state").catch(() => state);
        step(n, e.message);
        return;
      } else {
        problem.replaceChildren(e.message);
      }
      problem.hidden = false;
      problem.scrollIntoView({ block: "nearest" });
    } finally {
      save.disabled = false;
    }
  }

  const form = el("form", { noValidate: true, onsubmit: (e) => { e.preventDefault(); send(false); } }, problem, ...parts,
    el("p", { className: "small rule writes" }, ...s.writes()),
    el("div", { className: "buttons" }, button("Back", () => go(one ? "done" : n ? STEPS[n - 1].id : "start")),
      button("Skip this step", () => { skipped.add(s.id); go(next); }, "skip"), save));
  const bars = el("span", { className: "progress", "aria-hidden": "true" }, ...STEPS.map((_, i) => el("span", { className: i <= n ? "on" : "" })));
  show("step", s.head, el("div", { className: "top" }, el("span", {}, `Step ${n + 1} of ${STEPS.length}`), bars,
    el("a", { href: "#done" }, "Leave setup, keep what is saved")),
  el("div", {}, el("h1", {}, s.head), el("p", { className: "lead" }, s.lead)), form, whose());
}

// Which archive this is, on every page that can change it.
function whose() {
  return small(`Archive: ${state.archive.name}`, state.facts.videos ? `, ${plural(state.facts.videos, "video")}` : "", ` - ${state.archive.path}`);
}

function done() {
  one = true;
  const wrote = state.changed.length > 0;
  const head = wrote ? "Your settings are saved" : undone ? "Everything is as it was" : "Nothing was changed";
  const problem = el("div", { className: "problem", role: "alert", hidden: true });
  const rows = STEPS.map((s) => el("div", {}, el("span", {}, s.name),
    el("span", {}, (skipped.has(s.id) && !state.changed.includes(s.id) ? "skipped: " : "") + s.short(state.answers[s.id])),
    el("a", { href: `#${s.id}`, "aria-label": `change ${s.name}` }, "change")));
  show("done", head, el("h1", {}, head), el("div", { className: "answers" }, ...rows),
    state.answers.channel.urls.length ? null : el("p", { className: "box" }, "No channel yet. Nothing can be fetched before step 1 has a link."),
    state.next.length ? el("div", { className: "field" }, el("span", {}, "Next, in the terminal this started from:"),
      el("pre", {}, state.next.join("\n")),
      state.wait ? small(`translate: ${state.wait} of a graphics card. Ctrl-C stops it, and it goes on where it stopped. `
        + "The other commands can run before it is done.") : "") : null,
    wrote ? el("p", { className: "small" }, "The old vodlore.toml is kept beside it as vodlore.toml.before-setup. Your own comments in the file stay.") : null,
    problem,
    el("div", { className: "buttons" }, wrote ? button("Undo all of this", async () => {
      try {
        state = await ask("undo", { rev: state.rev });
        undone = true;
        skipped.clear();
        done();
      } catch (e) {
        if (!(e instanceof Refused)) throw e;
        problem.replaceChildren(e.message);
        problem.hidden = false;
      }
    }) : "", button("Close setup", async () => {
      await ask("close", {}).catch(() => null);
      show("done", "Closed", el("h1", {}, "Setup is closed"), el("p", {}, "You can close this tab. To change something, run vodlore setup again."),
        state.next.length ? el("pre", {}, state.next.join("\n")) : null);
    }, "go")), whose());
}

function draw() {
  const id = location.hash.slice(1), n = STEPS.findIndex((s) => s.id === id);
  if (n >= 0) step(n);
  else if (id === "done") done();
  else start();
}

window.addEventListener("hashchange", draw);
ask("state").then((s) => { state = s; draw(); }, (e) => show("done", "Setup", el("h1", {}, "Setup can not start"), el("p", {}, e.message)));
