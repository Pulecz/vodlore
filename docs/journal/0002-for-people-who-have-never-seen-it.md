# 0002 - A site for people who have never seen it

- **Date:** 2026-12-28
- **Commits:** this commit
- **Tier:** 2
- **Decisions:** D-148 to D-155

## What + why
Somebody who opens such a site from a link in a chat gives it ten seconds. They saw a
calendar and a list, and no word on what it is.

**The first page says it in one sentence** and has one field, for titles and for what was
said. Below stand the newest year as a picture and three chosen moments.

**A year begins with its best moments**, and its twelve months have one height. The show has
one large picture on each card. `vodlore pictures` gets them for the few streams that need
one: the longest of each month, each chosen moment, the first in each new country.

**Three things to take along.** "Save as a picture" makes one PNG of a year. "Copy" takes
the title of a moment and its link. "Which country is this?" asks ten pictures a day, the
same for everybody. The picture carries no title and no photo of a stream whose places
still wait, because what is posted cannot be taken back.

**"Years" is a tab**, and `[site] made_by` writes at the bottom whom to tell when something
should go.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** a photo names no place more finely than its country. **Would break if:** a
  street sign can be read; `picture = false` takes that stream out everywhere. **DESIGN
  bet:** D-154, D-155.
- **Assumed:** YouTube keeps a picture of 1280 pixels for most streams. **Would break if:**
  it stops; the show then uses the small ones. **DESIGN bet:** D-150.

## How to verify
`make test`, `make test-js` and `make test-browser`. By eye: `make demo`, then
`uv run vodlore -C demo serve`.
