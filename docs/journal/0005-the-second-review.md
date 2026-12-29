# 0005 - Words on the big map, a travel guide, and the second review

- **Date:** 2026-12-29
- **Commits:** this commit
- **Tier:** 3
- **Decisions:** D-182 to D-195

## What + why
**The second security review** read `c551d78..ee254f9`, the program for the server above
all. What it found is repaired here. Most of it was about size: things were counted, and not
their bytes. Some was about readers that did not ask again what is taken out now, and some
about files that come from other people. The details come in an advisory later, as
`SECURITY.md` says.

**A word on the big map.** `map.html` takes a word with a trip and shows where it was said:
warm and cold from afar, dots from near, and a count for each day.

**The travel guide.** The page of a country names sights of the towns on it, from
Wikivoyage, with a button to suggest one. The file is made once, by `scripts/guide.py`; no
visitor asks another site. The United States have a map of their states.

**The first page** shows the newest trip with a route, a game, the newest country and four
numbers. Help for somebody new stands in the sidebar.

**A package for Arch**: `make build`, `make install`. Section 29 of `DESIGN.md` says what
Windows, another host and another person would need; nothing of it was tried.

## Key files walked
- `src/vodlore/receive.py`, `sending.py` - the limits of the server program and of a sync.
- `src/vodlore/edits.py` - `WHERE`, the files that a change of the desk may write.
- `src/vodlore/takeout.py` - `shut_towns`, asked by every reader of the towns.
- `src/vodlore/guide.py`, `site/said.js`, `site/wordmap.js` - the guide and the word map.
- `dist/PKGBUILD` - the package.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** 128 MB are enough for the server program. A full one with 64 people and a
  sync
  at once needed 60. **Would break if:** another Python keeps more memory back.
- **Assumed:** Discord does what its pages say. The login was still only tried against a
  made-up one. It goes online nowhere before this commit was read, too (D-180).
- **Assumed:** the guide's first sentence describes the sight. It is text, never code.

**One commit later:** `scripts/team_page.py` takes two pictures more than before, and the
export did not know their names, so it would not have removed them when the site changed.
One list says it for both now, and a page never names a picture that is gone.

## How to verify
`make test`, `make test-js`, `make test-browser` and `make check-site`.
