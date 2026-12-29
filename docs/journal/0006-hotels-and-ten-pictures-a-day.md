# 0006 - Hotels stay hidden where somebody comes back, and ten pictures a day

- **Date:** 2026-12-30
- **Commits:** this commit
- **Tier:** 3
- **Decisions:** D-196 to D-198; D-054 changed

## What + why
**Hotels.** For 14 days after a stay the site keeps back the minutes in which a hotel is
named. Who comes back to a town may sleep in the same house again. So these minutes now
stay hidden in every town with two visits, and in every stream without a town.
`hold_returns = false` turns that off. The page "No town yet" of the desk lists the stays
without a town and says before the press what follows from each choice.

**The game.** `guess.html` has one set of ten pictures a day, the same for everybody. One
answers with a tap on the map, and the result can be copied into a chat. The export draws
the sets ahead and writes them down, so a later export changes none of them.

**The page for a streamer's team** keeps its pictures when a stream is new. They go when
something was taken out.

**The tests** say through a shared mark that they run, and the browser tests no longer
wait for others that only run checks.

## Key files walked
- `src/vodlore/geo.py` - `returns`, the towns with two visits.
- `src/vodlore/townless.py`, `admin_page/townless.js` - the page "No town yet".
- `src/vodlore/guess.py`, `site/guess.js` - the draw and the game.
- `src/vodlore/shots.py` - what the pictures of the team's page show.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** two visits are more than 30 days apart. **Would break if:** somebody stays
  in one house twice within a month; the 14 days cover the most of it.
- **Assumed:** the words for a hotel are the ones in the list. A name that nobody put on
  the list of hidden words can still be said.

## How to verify
`make test`, `make test-js`, `make test-browser` and `make check-site`.
