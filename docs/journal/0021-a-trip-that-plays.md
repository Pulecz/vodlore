# 0021 - A trip that plays, and lists that turn around

- **Date:** 2026-12-31
- **Commits:** this commit
- **Tier:** 3
- **Decisions:** D-244 to D-257
- **Done when:** a trip plays on the map day by day, every list can be ordered by place, and
  `vodlore --help` fits on one screen.

> Plain English for someone who does not read Python or JavaScript fluently.

## What + why
**The map.** The globe shows all years or one, and plays each: a year goes from town to
town and counts its new countries. A trip plays, too: every day draws its road, and the
picture of its stream travels along. The settings of the map are behind one button.

**The lists.** Words, streams and countries had one order each. Now a press puts what was
said first on top, or goes from the east of the world to the west, or begins where a word
was said most. A second press turns it around.

**Live now** asks the public pages of Twitch, Kick and YouTube, so nobody needs a key any
more, and has a link to each place. One that gives no answer for a while stays, as long as
the same stream runs at another.

**For the person behind it.** `vodlore --help` is one screen, `--help all` has everything,
and there is a manual page (`man vodlore`). The manual has two files for a timer that gets
the new streams each morning; what is uploaded where is the operator's own script. The
bottom of each page can say "Made with NAME" with links to the code. Nothing says it by
itself.

**Signs.** Buttons have a small drawing before their words, never instead of them.

## Concepts explained
- **East is a number.** A list by place goes by the longitude, from 180 to -180, so it
  begins at the date line, where the day does. Time zones would be wrong for China, which
  has one zone for five.
- **A list in parts.** The moments of the most frequent words can be 49 MB. The page draws
  only the headings with their numbers and loads the lines of a country when somebody opens
  it (`partList` in `site/common.js`).
- **One table, three texts.** The short help, the long one and the manual page come from
  the same table and from the parser, and a test fails when one of them is old.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** the public pages of the three places keep their shape. **Would break if:**
  one is rebuilt; then the page says nothing about it, and never that nobody is live.
  **DESIGN bet:** D-246.
- **Assumed:** a stream belongs to the country in which it began. **Would break if:** days
  over a border get common. **DESIGN bet:** D-257.
- A trip whose route has no names of towns plays with its days alone.

## How to verify
`make test T="tests/test_live.py tests/test_usage.py"`, `make test-js`, and
`make test-browser T="tests/test_order.py tests/test_roadtrip.py tests/test_icons.py"`.
