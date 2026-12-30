# 0009 - The pages anew

- **Date:** 2026-12-30
- **Commits:** this commit
- **Tier:** 3
- **Decisions:** D-201 to D-210

## What + why
A panel of readers (DESIGN section 22) did about forty tasks on the pages and got stuck in
five. What was drawn after that is built here, and the panel did the tasks again:

| task | before | now |
|---|---|---|
| the next trip | 2 presses in a drop-down | 1 |
| from a year to the numbers of all years | not possible | 1 |
| a list of ten lines out of the results | not possible | 11: ten ticks, one button |
| where the newest stream begins (1,000 px high) | 955 px | 130 px |
| where the map begins on a phone (844 px high) | 254 px | 82 px |

**The game** asks with pictures of the place and is played on the satellite globe. The
export takes the pictures with the most detail out of the frames it has, 30 days ahead, and
the desk shows them on a sheet, where one press takes one out.

**A list becomes a timeline.** `vodlore super --list list.json -o list.xml` loads each
moment with five seconds more on both sides, as a file of its own, and writes the timeline
that points to them. It stops at minutes that the site keeps to itself.

## Key files walked
- `site/globe.js` - the globe and its tiles, for the map and the game.
- `src/vodlore/guess.py`, `src/vodlore/gamelist.py`, `admin_page/game.js` - the pictures of
  the days ahead, and the sheet.
- `site/home.js`, `site/trip.js`, `site/year.js`, `site/words.js` - the pages.
- `src/vodlore/supercut.py` - `with_room`, `write_fcpxml`.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** fewer presses are better, and people find the first one. The seats of the
  panel are no real people.
- **Not proven:** Premiere and Resolve were not there to open a timeline.
- **A round of the game loads about 3 MB**, five times as much as before. Browsers may keep
  the tiles for a day if the server says so.

## How to verify
`make demo`, then `make test-browser`.
