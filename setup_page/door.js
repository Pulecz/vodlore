// What the pages of `vodlore setup` and `vodlore admin` share: parts of a page, and questions
// to the program behind them (door.py). <body data-command> names that program.
"use strict";

const light = window.matchMedia("(prefers-color-scheme: light)");
const follow = () => { document.documentElement.dataset.theme = light.matches ? "light" : "dark"; };
light.addEventListener("change", follow);
follow();

function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== "list") e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...kids.filter((k) => k != null));
  return e;
}

class Refused extends Error {
  constructor(said, status) {
    super(said.error);
    Object.assign(this, said, { status });
  }
}

async function ask(name, body) {
  let r;
  try {
    r = await fetch(name, body && { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body) });
  } catch {
    const { command } = document.body.dataset;
    throw new Refused({ error: `${command === "setup" ? "Setup" : "The desk"} is not running any more. `
      + `Start vodlore ${command} again in the terminal.` }, 0);
  }
  const said = await r.json();
  if (!r.ok) throw new Refused(said, r.status);
  return said;
}

function plural(n, word) {
  return `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : "s"}`;
}
