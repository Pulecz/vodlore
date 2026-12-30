# 0008 - One line for each row, and whose archive is this

- **Date:** 2026-12-30
- **Commits:** this commit, and those after it that name this entry
- **Tier:** 2
- **Decisions:** D-199, D-200

## What + why
**A row of the Words page** is one line on a computer again. The button of a helper took a
line of its own under each sentence; it is a pencil now, and its words appear when one
points at it or reaches it with the keyboard. What was said keeps its room, and the title is
cut.
The name of the site leads to the first page, on every page.

**An archive that this computer does not know** is asked about once, before anything is
fetched, written or deleted: is it yours, or from somebody you trust? Its settings go to a
downloader that can start programs, and a link in it leads a write wherever it points. The
answer lies outside of the archive. `vodlore trust` gives it before a timer runs.

**A street map** is cut along a route, so its outline draws that route. The export now
asks of each square of the outline whether the trip needs it as it shows today. Before, a
stretch that somebody took out of a route was still drawn by the squares along it.

## Key files walked
- `src/vodlore/tiles.py` - `_too_many`.
- `src/vodlore/trust.py` - `stands_out` looks, `ask` asks.
- `site/app.css` - the grid of `.rows`.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** a pencil is understood without words. A phone and a tablet keep the words,
  since nobody points at anything there.

## How to verify
`make test` and `make test-browser`; each new test says in its first line or its messages
what it holds.

The package of these commits is 0.6.0.dev4.
