# 0008 - One line for each row, and whose archive is this

- **Date:** 2026-12-30
- **Commits:** this commit, and those after it that name this entry
- **Tier:** 2
- **Decisions:** none

## What + why
**A row of the Words page** is one line on a computer again. The button of a helper took a
line of its own under each sentence; it is a pencil now, and its words appear when one
points at it or reaches it with the keyboard. What was said keeps its room, and the title is
cut.
The name of the site leads to the first page, on every page.

## Key files walked
- `site/app.css` - the grid of `.rows`.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** a pencil is understood without words. A phone and a tablet keep the words,
  since nobody points at anything there.

## How to verify
`make test` and `make test-browser`; each new test says in its first line or its messages
what it holds.
