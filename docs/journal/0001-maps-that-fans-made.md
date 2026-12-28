# 0001 - Maps that fans made, and a month on one card

- **Date:** 2026-12-28
- **Commits:** this commit
- **Tier:** 2
- **Decisions:** D-146, D-147, D-144, D-123

## What + why
Fans mark on a Google map where a stream went, each pin with the link of the stream and
the time in it. `vodlore geo import NAME LINK --new "TITLE"` makes a trip of such a map:
a pin is a moment that plays at its second.

**The hotels stay off.** A map of pins shows where somebody slept, and no route says
which pins those are. A pin counts as a bed when its name says so, or when two streams
begin or end there. Doubt hides, and the desk has the buttons "Not a bed" and "Slept
here".

**A dashed line joins the pins** and counts for nothing: nobody recorded the way
between, so there are no kilometres, no country under the line and no street tiles along
it.

**A month of the show is one card**, with its moments listed beside its pictures. Each
moment had a card of its own before, and with thirty of them no month was seen as a
whole. The first page leads to the year now, and the desk's page of the year has the
button that puts its moments on the site.

**Links of your own** in the menu: `[[site.links]]` in `vodlore.toml`.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** a bed is pinned under a name that says it, or at the start or end of two
  streams. **Would break if:** a hotel is pinned once, in the middle of a stream, under
  another name; a person has to press "Slept here" then. **DESIGN bet:** D-146.
- **Assumed:** pins in mainland China were set on Google's map, which is shifted there.
  **Would break if:** they come from a phone; `china_shift = false` is for that. **DESIGN
  bet:** D-146.

## How to verify
`make test` and `make test-browser`; both use a made-up map.
