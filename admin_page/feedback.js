// What people wrote with the button "Feedback" on the site (T-185). The server is asked each time, and nothing of it is
// kept on this computer. Somebody with a login stands first, a text with an address in it last.
"use strict";

let feedbackList = { ready: false };      // what the server said last: {ready, rows, left, without, now, site}

// Quietly when the desk opens, for the number in the bar; the page itself says when the server is silent.
async function countFeedback() {
  try {
    feedbackList = await ask("feedback");
  } catch (e) {
    if (!(e instanceof Refused)) throw e;
    byId("to-feedback").hidden = false;
    return;
  }
  drawFeedbackCount();
}

function drawFeedbackCount() {
  const n = feedbackList.ready ? feedbackList.rows.length + feedbackList.left : 0;
  byId("to-feedback").hidden = !feedbackList.ready;
  byId("feedback-count").textContent = n || "";
}

async function openFeedback() {
  const page = byId("page-feedback");
  if (!page.childElementCount) page.replaceChildren(panel("Feedback", [], el("p", { className: "muted", role: "status" }, "Asking the server ...")));
  try {
    feedbackList = await ask("feedback");
  } catch (e) {
    page.replaceChildren(panel("Feedback", [doing("Look again", openFeedback)], el("p", { className: "muted" }, "The server gave no answer. What people wrote stays there.")));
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
  drawFeedbackCount();
  const page = byId("page-feedback"), { ready, rows, left, without } = feedbackList;
  if (!ready) {
    page.replaceChildren(panel("Feedback", [], el("p", {}, "The site has no button \"Feedback\" yet. The manual says how to switch it on, in its part \"Feedback\".")));
    return;
  }
  page.replaceChildren(panel("Feedback", [el("span", { className: "muted small" }, rows.length ? plural(rows.length + left, "text") : ""), doing("Look again", openFeedback)],
    el("p", { className: "small" }, "Visitors write this with the button \"Feedback\" on the site, most of them without a login. Only you and your team read it, and it stays on the server until one of you puts it away."),
    rows.length ? el("ul", { className: "list", id: "feedback-list" }, ...rows.map(feedbackRow)) : el("p", { className: "muted", id: "feedback-none" }, "Nothing new."),
    left ? el("p", { className: "muted small" }, `${left} more come after these.`) : null,
    without > 1 ? el("div", { className: "row end" }, doing(`Put all ${without} without a login away`, (b) => {
      b.replaceWith(el("span", { className: "small" }, "Also those that you have not read. "), doing("Put them away", () => pressFeedback({ without: feedbackList.now }, "All without a login are put away."), { id: "feedback-sweep" }), button("Leave it", drawFeedback));
      byId("feedback-sweep").focus();
    }, { id: "feedback-all" })) : null));
}

function feedbackRow(r) {
  const who = r.person ? [el("b", {}, r.name), ...(r.new ? [el("span", { className: "bad small" }, "new here")] : [])] : [el("span", { className: "muted" }, "without a login")];
  return el("li", { className: "suggestion" },
    el("div", { className: "row small" }, ...who, el("span", { className: "muted" }, shortDay(r.day)),
      ...(r.page ? [el("a", { href: feedbackList.site + r.page, target: "_blank", rel: "noopener noreferrer" }, r.page)] : [])),
    el("p", { className: "wrote" }, r.text),
    el("div", { className: "row" }, doing("Put it away", () => pressFeedback({ id: r.id, away: true }, "Put away.", { id: r.id, away: false }), { ariaLabel: `Put it away: ${r.text.slice(0, 60)}` }),
      ...(r.person ? [doing("Ignore this person", () => pressFeedback({ person: r.person, on: true }, `Everything of ${r.name} is gone, and nothing more of them comes. They are not told.`), { ariaLabel: `Ignore this person: ${r.name}` })] : [])));
}
