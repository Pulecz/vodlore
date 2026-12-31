// "Feedback" (T-185): the box that the button in the header opens. Anybody can write, with a login or without one. It
// goes to the program below send/, which shows it to the team; the operator can put it on the page "What's new" with an answer. A login is there on a site with `send = true`. Without a login the browser first does a short
// calculation about this very text: a person does not notice it, and whoever sends thousands does.
"use strict";

const FEEDBACK_LONG = 1000, PAGE_LONG = 240;

// The first number, in hex, for which SHA-256 of what is asked and the number begins with so many zero bits.
async function proofOf(body, { hour, bits }) {
  const bytes = (text) => new TextEncoder().encode(text), hex = (b) => [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
  const sha = (text) => crypto.subtle.digest("SHA-256", bytes(text)), some = 256;
  const asked = hex(await sha(`feedback:${hour}:${hex(await sha(body))}`));
  for (let n = 0; ; n += some) {
    const tries = await Promise.all(Array.from({ length: some }, (_, i) => sha(asked + (n + i).toString(16))));
    const i = tries.findIndex((t) => Math.clz32(new DataView(t).getUint32(0)) >= bits);
    if (i >= 0) return (n + i).toString(16);
  }
}

// The page as the team opens it: without what the program would not take.
function pageNow() {
  const file = location.pathname.split("/").pop() || "index.html", all = file + location.search;
  return all.length <= PAGE_LONG && /^[a-z-]+\.html(\?[A-Za-z0-9=&%._-]{0,200})?$/.test(all) ? all : file;
}

let feedbackBox = null;

// `draft`: {text, page} of somebody who comes back from Discord.
function openFeedback(button, draft) {
  if (feedbackBox) return feedbackBox.hidden ? feedbackBox.show_() : feedbackBox.close_();
  const box = feedbackBox = elem("section", "panel"), form = elem("form", "change-form"), told = toldLine(), who_ = elem("p", "side-meta");
  const label = elem("label", "", say("What is wrong, what is missing, what do you like?")), text = elem("textarea"), row = elem("div", "change-row"), go = iconed(elem("button", "go", say("Send")), "send");
  const trap = elem("input");
  let who = null, page = draft ? draft.page : pageNow();
  box.id = "feedback-box";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-label", say("Feedback"));
  Object.assign(text, { rows: 5, maxLength: FEEDBACK_LONG, value: draft ? draft.text : "" });
  Object.assign(trap, { type: "text", name: "website", autocomplete: "off", tabIndex: -1 });
  trap.className = "sr-only";
  trap.setAttribute("aria-hidden", "true");
  label.append(text);
  row.append(go, press(say("Leave it"), () => box.close_()), told);
  form.append(label, trap, who_, row);
  box.append(elem("h2", "", say("Feedback")), form);

  const showWho = () => who_.replaceChildren(say("The team reads it, with the address of this page. It can stand with an answer on the page \"What's new\", without your name."), " ", ...(who ? [say("You are {name}.", { name: who.name })] : features.send !== true ? [] : [say("With a login the team can also write to you."), " ", press(say("Log in with Discord"), () => {
    try { sessionStorage.setItem(here("feedback"), JSON.stringify({ text: text.value, page })); } catch (_) { /* the text is written once more */ }
    toLogin();
  }, "link")]));
  const ask = () => askWho().then((said) => { who = said; showWho(); }, () => {});          // no answer is said when it is sent

  box.show_ = () => {
    if (!text.value) page = pageNow();                 // a page changes its address while it is open
    box.hidden = false;
    button.setAttribute("aria-expanded", "true");
    text.focus();
  };
  box.close_ = () => {
    box.hidden = true;
    button.setAttribute("aria-expanded", "false");
    button.focus();
  };
  box.addEventListener("keydown", (e) => {
    e.stopPropagation();                               // the keys of a page are not for who writes
    if (e.key === "Escape") box.close_();
  });
  text.addEventListener("input", () => { told.textContent = ""; });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!text.value.trim()) {
      told.textContent = say("Write something first.");
      return text.focus();
    }
    const body = JSON.stringify({ text: text.value, page, website: trap.value });
    go.disabled = true;
    told.textContent = say("One moment.");
    try {
      const send = async (proof) => askTeam("feedback", body, proof);
      await send(who ? "" : await proofOf(body, await askTeam("proof"))).catch(async (x) => {
        if (!who || x.status !== 403) throw x;         // the hour of the login is over
        who = null;
        showWho();
        return send(await proofOf(body, await askTeam("proof")));
      });
      text.value = "";
      told.replaceChildren(say("Sent. Thank you."), " ", pageLink("news.html", say("Answers stand on \"What's new\".")));
    } catch (x) {
      if (!(x instanceof NotNow)) throw x;
      told.textContent = x.message;
    } finally {
      go.disabled = false;
    }
  });
  document.body.append(box);
  showWho();
  if (features.send === true) ask();
  box.show_();
}
