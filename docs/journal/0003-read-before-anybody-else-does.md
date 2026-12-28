# 0003 - Read before anybody else does

- **Date:** 2026-12-28
- **Commits:** this commit
- **Tier:** 2
- **Decisions:** D-156, D-157

## What + why
Before this repository went to GitHub, somebody read all of it, for what no script finds.
Examples that came from the real archive are made up now, exact counts of it are round, and
notes about the author's own computers are gone.

**The three commits before this one were written anew** (D-156). A new commit on top would
have left the old lines readable below it. Nobody but one invited reader had them. From here
on the history only grows.

**The README has a logo.** Recraft drew it, a program that makes pictures. A website that
vodlore makes does not carry it (D-003).

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** a round number says enough about speed and size. **Would break if:** somebody
  wants to compare a run of their own to the last digit. **DESIGN bet:** D-157.

## How to verify
`make test`, `make test-js` and `make test-browser`.
