# 0004 - A page for every country, and the repairs of the first review

- **Date:** 2026-12-29
- **Commits:** this commit
- **Tier:** 3 (spikes S9, S10 and S11 in the private repo)
- **Decisions:** D-158 to D-181

## What + why
**The first security review read all of this repository** at `c551d78`. Everything it
found is repaired here, and each repair has a test that fails without it. Most of it was
about what a site shows although it should not. The details come in an advisory later,
as `SECURITY.md` says.

**A page for every country.** Its towns, the parks, sights and markets that a stream named,
each with a picture of that second, and what to do there the next time. The names come from
the chapters. YouTube keeps small pictures for its seek bar; one of them is asked for once,
so no video is loaded.

**"For the first time" is only said when somebody checked every stream before it.** The desk
has a page "Where" for that. It puts the streams together into stays, and a person says yes
or no to a stay, or to all clear ones of a year at once.

**People can send ideas**, if the owner of a site wants it. That needs a small program on
the server, `vodlore receive`, with a login by Discord. It is off from the start. Nobody but
the sender sees an idea before the team says yes. The program knows nothing of the archive:
the owner's computer asks it, never the other way round.

## Key files walked
- `src/vodlore/country.py`, `sights.py`, `towns.py` - what the page of a country shows.
- `src/vodlore/frames.py` - the picture of a second, out of the sheets of the seek bar.
- `src/vodlore/stays.py`, `where.py`, `checks.py` - stays, answers, and what they prove.
- `src/vodlore/receive.py`, `sending.py` - the program on the server, and who asks it.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** Discord does what its pages say. The login was only tried against a made-up
  one. **Would break if:** a field has another name. Then nobody gets in. **DESIGN bet:**
  D-161.
- **Assumed:** the program on the server is safe enough for strangers. **Would break if:**
  its author missed an attack. So it goes online nowhere before a second review (D-180).
- **Assumed:** a chapter says where something is. **Would break if:** it was named an hour
  too late. The place then stands under the wrong town, and a person moves it. **DESIGN
  bet:** D-173.

## How to verify
`make test`, `make test-js`, `make test-browser` and `make check-site`.
