// "What's new" on the desk (T-194): the answers to what people wrote and what changed on the site. Both stand
// on the page news.html after "Put them on the site". An answer is written at the text that it answers.
"use strict";

let newsNow = { news: [], long: {} };          // what the program said last: {news: [{kind, ref, hidden}], long}

async function readNews() {
  newsNow = await ask("news");
}

async function openNews() {
  await readNews();
  drawNews();
}

// The answers are written on the page "Feedback", the rest on a page of its own.
function drawNews() {
  if (document.body.dataset.page === "feedback") drawFeedback();
  else byId("page-news").replaceChildren(newsPanel());
}

// One entry goes to the program; `then` runs before the pages are drawn again, `undone` after an Undo.
async function sendNews(asked, text, then, undone) {
  newsNow = await ask("news-put", asked);
  const saved = newsNow.saved;
  await then?.();
  drawNews();
  tell(text, false, saved ? async () => {
    const state = await ask("undo", { ids: [saved] });
    await undone?.();
    await readNews();
    drawNews();
    keep(state);
  } : null);
  keep(await ask("state"));
}

// The form of one entry. `was`: its block, or what the fields begin with; `ref`: the block that it changes.
function newsForm(kind, was, ref, shut, then, undone) {
  const input = (key, props = {}) => el("input", { id: `news-${key}`, autocomplete: "off", maxLength: newsNow.long[key], value: was[key] || "", ...props });
  const area = (key, rows) => el("textarea", { id: `news-${key}`, rows, maxLength: newsNow.long[key], value: was[key] || "" });
  const first = kind === "answer" ? area("asked", 4) : input("title"), text = area("text", kind === "answer" ? 4 : 2), link = input("link", { placeholder: "year.html?y=2026" }), name = input("name");
  const box = el("div", { className: "news-form" },
    kind === "answer" ? el("p", { className: "small muted" }, "Everybody can read both. Who wrote it is not said; take out what tells who they are.") : null,
    field(kind === "answer" ? "What they asked" : "What changed", first), field(kind === "answer" ? "Your answer" : "In one or two sentences. May be empty", text),
    el("div", { className: "row end" }, field("A page of the site that it is about. May be empty", link), field("The words of that link. May be empty", name), button("Leave it", shut),
      doing(ref ? "Save the change" : kind === "answer" ? "Answer" : "Keep it", async () => {
        for (const f of [first, text, link, name]) f.removeAttribute("aria-invalid");
        try {
          await sendNews({ kind, ref, [kind === "answer" ? "asked" : "title"]: first.value, text: text.value, link: link.value.trim(), name: name.value },
            ref ? "Changed." : kind === "answer" ? "Answered. The site shows it after \"Put them on the site\" and an upload." : "Kept.", then, undone);
        } catch (e) {
          if (e instanceof Refused && e.field) {
            byId(e.field)?.setAttribute("aria-invalid", "true");
            byId(e.field)?.focus();
          }
          throw e;
        }
      }, { className: "go" })));
  box.focus_ = () => (kind === "answer" ? text : first).focus();
  return box;
}

// "Answer" below one text: its words stand in the form already. An answered text goes from the server.
function answerHere(r, li) {
  document.querySelector(".news-form")?.remove();             // one form at a time: its fields have names of their own
  const heard = async (away) => { feedbackList = await ask("heard", { id: r.id, away }); };
  const form = newsForm("answer", { asked: r.text, link: /^[a-z-]+\.html/.test(r.page) ? r.page : "" }, null, () => form.remove(), () => heard(true), () => heard(false));
  li.append(form);
  form.focus_();
}

function newsPanel() {
  const list = el("ul", { className: "list", id: "news-list" }), place = el("div");
  const write = (kind, was, ref, host) => {
    document.querySelector(".news-form")?.remove();
    const form = newsForm(kind, was, ref, () => form.remove());
    host.append(form);
    form.focus_();
  };
  list.append(...newsNow.news.map(({ kind, ref, hidden }) => {
    const what = ref.title || ref.asked, li = el("li", { className: "suggestion" });
    li.append(el("div", { className: "row" }, el("div", { className: "text" }, el("span", {}, el("span", { className: "kind" }, kind === "answer" ? "answer" : "change"), " ", el("b", {}, what.slice(0, 120)), ref.robot ? " \u{1F916}" : ""),
      el("span", { className: "small muted" }, `${shortDay(ref.day)}. ${ref.text || ""}`), hidden ? el("span", { className: "small bad" }, "A word in it is taken out of the site, so the site does not show it.") : null),
    button("Change", () => write(kind, ref, ref, li), { ariaLabel: `Change: ${what.slice(0, 60)}` }),
    doing("Take it off", () => sendNews({ kind, ref, away: true }, "It is off the page."), { ariaLabel: `Take it off: ${what.slice(0, 60)}` })));
    return li;
  }));
  const box = panel("What's new", [button("Write what changed", () => write("change", {}, null, place), { id: "news-new" })],
    el("p", { className: "small" }, "The page \"What's new\" of the site: your answers and what changed. A robot stands beside what a program wrote; it goes when you change the text."), place, list);
  box.id = "news-box";
  return box;
}
