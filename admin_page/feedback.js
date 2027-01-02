// What people wrote with the button "Feedback" on the site (T-185). The server is asked each time, and nothing of it is
// kept on this computer but what was answered (news.js). Somebody with a login stands first, a text with an address in it last.
"use strict";

const SHOULD_GO = "Should go away: ";         // site/feedback.js begins a text so that was written with the button at the bottom of a page
let feedbackList = { ready: false };      // what the server said last: {ready, rows, left, without, now, site}

// Quietly when the desk opens, for the number in the menu; the pages themselves say when the server is silent.
async function countPeople() {
  await Promise.all([ask("feedback").then((said) => { feedbackList = said; }), readTeam()].map((p) => p.catch((e) => { if (!(e instanceof Refused)) throw e; })));
  drawPeopleCount();
  if (desk) drawStart();
}

function drawPeopleCount() {
  const n = (feedbackList.ready ? feedbackList.rows.length + feedbackList.left : 0) + (crew.ready ? crew.waiting : 0);
  byId("people-count").textContent = n || "";
}

async function openFeedback() {
  const page = byId("page-feedback");
  if (!page.childElementCount) page.replaceChildren(panel("Feedback", [], el("p", { className: "muted", role: "status" }, "Asking the server ...")));
  try {
    [feedbackList] = await Promise.all([ask("feedback"), readNews()]);
  } catch (e) {
    page.replaceChildren(panel("Feedback", [], el("p", { className: "muted" }, "The server gave no answer. What people wrote stays there.")));
    throw e;
  }
  drawFeedback();
}

const readFeedback = () => openFeedback();

async function pressFeedback(asked, text, back) {
  feedbackList = await ask("heard", asked);
  drawFeedback();
  tell(text, false, back && (async () => { feedbackList = await ask("heard", back); drawFeedback(); }));
}

function drawFeedback() {
  drawPeopleCount();
  const page = byId("page-feedback"), { ready, rows, left, without } = feedbackList;
  if (!ready) {
    page.replaceChildren(panel("Feedback", [], el("p", {}, "The site has no button \"Feedback\" yet. The manual says how to switch it on, in its part \"Feedback\".")));
    return;
  }
  page.replaceChildren(panel("Feedback", [el("span", { className: "muted small" }, rows.length ? plural(rows.length + left, "text") : "")],
    el("p", { className: "small" }, "Visitors write this with the button \"Feedback\" on the site, most of them without a login. Only you and your team read it, and it stays on the server until one of you deletes it."),
    rows.length ? el("ul", { className: "list", id: "feedback-list" }, ...rows.map(feedbackRow)) : el("p", { className: "muted", id: "feedback-none" }, "Nothing new."),
    left ? el("p", { className: "muted small" }, `${left} more come after these.`) : null,
    without > 1 ? el("div", { className: "row end" }, doing(`Delete all ${without} without a login`, (b) => {
      b.replaceWith(el("span", { className: "small" }, "Also those that you have not read. "), doing("Delete them", () => pressFeedback({ without: feedbackList.now }, "All without a login are deleted."), { id: "feedback-sweep" }), button("Leave it", drawFeedback));
      byId("feedback-sweep").focus();
    }, { id: "feedback-all" })) : null));
}

function feedbackRow(r) {
  const who = r.person ? [el("b", {}, r.name), ...(r.new ? [el("span", { className: "bad small" }, "new here")] : [])] : [el("span", { className: "muted" }, "without a login")];
  const li = el("li", { className: "suggestion" },
    el("div", { className: "row small" }, ...who, el("span", { className: "muted" }, shortDay(r.day)),
      ...(r.page ? [el("a", { href: feedbackList.site + r.page, target: "_blank", rel: "noopener noreferrer" }, r.page)] : [])),
    el("p", { className: "wrote" }, r.text),
    el("div", { className: "row" }, r.text.startsWith(SHOULD_GO) ? el("span", { className: "small" }, "It was promised that this never stands on the site.")
      : button("Answer", () => answerHere(r, li), { ariaLabel: `Answer: ${r.text.slice(0, 60)}`, className: "go" }), doing("Delete", () => pressFeedback({ id: r.id, away: true }, "Deleted.", { id: r.id, away: false }), { ariaLabel: `Delete: ${r.text.slice(0, 60)}` }),
      ...(r.person ? [doing("Ignore this person", () => pressFeedback({ person: r.person, on: true }, `Everything of ${r.name} is gone, and nothing more of them comes. They are not told.`), { ariaLabel: `Ignore this person: ${r.name}` })] : [])));
  return li;
}
