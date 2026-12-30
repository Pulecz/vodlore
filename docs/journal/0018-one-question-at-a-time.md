# 0018 - One question at a time, days at a border, and a game by distance

- **Date:** 2026-12-30
- **Commits:** this commit
- **Tier:** 3
- **Decisions:** D-227 to D-236
- **Done when:** the desk asks one question after the other, a stream can be in two
  countries, the team corrects a country from home, and both games of a day can be played.

> Plain English for someone who does not read Python or JavaScript fluently.

## What + why
- **Streams that YouTube does not have** (`vodlore compare`). A list that somebody else kept
  fills gaps and names disputes. Nothing that a person here said is changed by it.
- **"What's new".** A page with what changed, and answers to feedback.
- **"Check".** The desk had four lists that asked where a stream was, with hundreds of
  buttons. Now it is one question at a time, with its pictures and what speaks for the
  answer: "Right", "Change", "Later". The menu has five words instead of eleven.
- **Days at a border.** A stream can be in one country up to a second and in another one
  after it. The game and the pages of the countries take each picture for the country of its
  own second.
- **"Where was it?"** The team corrects countries, towns and borders in their own browser.
  It counts at once, unless an earlier check, a chapter or the local model says something
  else. Then the desk shows both sides.
- **"Where exactly was this?"** A second game each day, with ten other pictures, where the
  kilometres to the place count.

## Concepts explained
- **One queue out of four lists.** `questions.py` asks the parts that knew something before
  and gives each question a kind and a key. `check.js` asks for the next one while somebody
  looks at this one.
- **A doubt.** `inbox._against` collects what says something else than a correction. When
  nothing does, the correction is written down as a change with its Undo.
- **Keeping two games apart.** `guess._apart` leaves out what the other game asks within a
  week, because its answer tells the title and the town.

## Assumptions + risks  (the postmortem ledger)
- **A border that nothing names stays unseen**, and its stream has one country.
- **A mistake of the team is on the site with the next export.** Somebody has to notice it.
- **A town is a point in its middle**, so 25 km around it are free in the second game.
- **An older program on the server** does not know the new kind of change. The new
  `receive.pyz` has to be there before the new pages.

## How to verify
`make test` and `make test-browser`.
