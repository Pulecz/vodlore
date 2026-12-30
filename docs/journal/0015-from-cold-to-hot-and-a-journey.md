# 0015 - From cold to hot, a journey, and who is live

- **Date:** 2026-12-30
- **Commits:** this commit
- **Tier:** 2
- **Decisions:** D-218, D-219, D-220, D-222, D-223, D-224
- **Done when:** each part works on the demo, in English and Korean, on a wide screen and on
  a phone, and nothing of it asks anybody but the site.

> Plain English for someone who does not read Python or JavaScript fluently.

## What + why
Six things that visitors see, or that keep what they see right:

- **Most visited.** The globe colours each country by its number of streams, blue to red.
- **The journey.** It plays from country to country in the order of the streams, with the
  picture of each arrival and a slider for the speed.
- **A life on stream.** Which share of all time was live, month by month.
- **Live now.** A small program on the server asks Twitch and Kick; it is off until somebody
  sets it up.
- **Send an idea** stands on the first page and asks for the country first; only where ideas
  are switched on.
- **A map that changes gets a new file name,** so no browser mixes the old with the new.

## Concepts explained
- **Steps that do not move.** A heatmap often makes the largest number red and shares out
  the rest. Then a colour means another number in each year. Here the steps are fixed at 1,
  3, 10, 30 and 100 streams.
- **An arrival** is a stream whose country is another than that of the stream before. A
  stream over a border has two countries, and the one before comes first.
- **A timer that can be changed.** Each stop sets a clock for the next one. When the slider
  moves, the clock is set again for what is left at the new speed.
- **A hash that is not a place.** `country.html?c=XX#have-idea` names a button that is made
  later, so the page looks at the hash itself when the button is there.

## Key files walked
- `site/wordlib.js` (`HEAT`, `arrivalsOf`), `site/journey.js`, `site/countries.js`.
- `site/life.js` and `life_of` in `src/vodlore/stats.py`.
- `src/vodlore/live.py`, `src/vodlore/live_setup.py`, `site/live.js`.
- `site/country.js` and `site/send.js` for the way to the form.
- `src/vodlore/tiles.py` for the names of the maps.

## Assumptions + risks  (the postmortem ledger)
- **The steps fit an archive of many hundred streams.** One of fifty stays blue and yellow.
- **The order inside of a day** is that of the videos in the archive; no hour is known.
- **A share of time says something about a person.** The box is on one page only, and says
  that it knows what is in the archive and no more.

## How to verify
`make demo`, `uv run vodlore -C demo serve`, then the Map page; `uv run pytest`, and the
same with `-m browser`.
