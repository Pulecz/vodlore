// "What's new" (T-194): what changed on the site, day by day, and what people asked with the answers to it. The operator
// writes both on the desk; a robot stands beside what a program wrote.
"use strict";

(async function () {
  const [meta, videos, collections] = await Promise.all(["meta", "videos", "collections"].map((n) => loadData(`${n}.json`)));
  mountPage(meta, "What's new", collections);
  const host = document.getElementById("news-both"), { changes, answers } = meta.news ? await loadData("news.json", { changes: [], answers: [] }) : { changes: [], answers: [] };
  if (!changes.length && !answers.length) return host.append(elem("p", "panel", say("Nothing is written here yet.")));

  function robot() {
    const r = elem("span", "robot", "\u{1F916}");
    r.setAttribute("role", "img");
    r.setAttribute("aria-label", say("a program wrote this"));
    r.title = say("a program wrote this");
    return r;
  }
  const head = (tag, text, one) => { const h = elem(tag, "", text); if (one) h.append(" ", robot()); return h; };
  const said = (r) => [r.text && elem("p", "", r.text), r.link && pageLink(r.link, r.name || say("Open it"))].filter(Boolean);

  if (changes.length) {
    const left = elem("div", "news-days");
    for (const day of new Set(changes.map((r) => r.day))) {
      const rows = changes.filter((r) => r.day === day), all = rows.every((r) => r.robot), box = elem("section", "panel"), ul = elem("ul");
      for (const r of rows) {
        const li = elem("li");
        li.append(head("b", r.title, r.robot && !all), ...said(r));
        ul.append(li);
      }
      box.append(head("h3", longDay(day), all), ul);
      left.append(box);
    }
    host.append(left);
  }

  if (answers.length || features.feedback === true) {
    const box = elem("section", "panel"), ul = elem("ul");
    box.id = "answers";
    for (const r of answers) {
      const li = elem("li"), answer = elem("div", "answer");
      answer.append(...said(r));
      if (r.robot) answer.prepend(robot());
      li.append(elem("span", "side-meta", longDay(r.day)), elem("p", "asked", r.asked), answer);
      ul.append(li);
    }
    box.append(elem("h3", "", say("You asked")), answers.length ? ul : elem("p", "side-meta", say("Nothing is answered yet.")),
      ...(features.feedback === true ? [elem("p", "side-meta", say("Something is missing or wrong? Press \"Feedback\" at the top of the page."))] : []));
    host.classList.toggle("answered", answers.length > 0);
    host.append(box);
  }
})();
