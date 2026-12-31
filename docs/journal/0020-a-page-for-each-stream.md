# 0020 - A page for each stream, and a team that can be taken back

- **Date:** 2026-12-31
- **Commits:** this commit
- **Tier:** 3
- **Decisions:** D-238 to D-243
- **Done when:** every title and every time of the site leads to the page of its stream, and
  one press takes back everything that one person of the team changed.

> Plain English for someone who does not read Python or JavaScript fluently.

## What + why
A title used to open YouTube. Now each stream has a page: the video, what is known about it,
up to six pictures from all over it, and beside it everything that was said, which runs
along. YouTube is one link there.

What the team says about countries, towns and subtitles counted at once, also from somebody
who was added five minutes ago. Now the owner marks people as trusted; all others wait. The
desk lists what each person changed and takes one of it back, or all.

The game counts down to the next ten, and a press shows a picture across the whole window.
The chosen moments come in another order at each visit.

## Concepts explained
- **One door changed, not twenty pages.** `videoLink()` in `site/common.js` makes every link
  to a stream. It now makes the address of the page; what it did before is `watchLink()`.
- **One small file for each stream**, `data/streams/<id>.json`: chapters, pictures, moments,
  and whether there are words. The chapters of all streams together would be a megabyte.
- **Where a line ends is one rule in two languages.** `groupLines()` repeats
  `subs.group_cues()`, and one file of examples holds both together.
- **Who it was is a number, not a name.** The server keeps only a mark of each account and
  compares it with the marks of the list that the owner's computer sends. So it can say
  whose yes a change has, and nobody can call themselves somebody else.
- **Pictures from all over a stream.** `frames.through()` parts it in up to six and asks for
  the middle of each, or for before or after when that is cut or waits.

## What "Put it back" does not tell
A corrected line says what the captions had. But a correction is also how somebody takes a
name out of the subtitles. So only corrections of the team are listed, never the owner's,
and nothing where words were taken out.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** a page with all words of a day helps a viewer more than somebody who wants to
  find the streamer. What is held back is not there. **Would break if:** the filter misses a
  hotel: the whole day around it can be read at once. **DESIGN bet:** D-241.
- **Assumed:** the server says the truth about whose yes a change has. **Would break if:**
  it is taken over; everything of one person still goes with one press. **DESIGN bet:**
  D-240.
- Nobody looks at the pictures from all over a stream before they are on the site.
  `picture = false` takes all of a stream away. **DESIGN bet:** D-243.

## Later that day
Version 0.6.0.dev5. The Arch package runs its tests in eight processes
(`python-pytest-xdist`), and the README says how all of this was built.

## How to verify
`make test T="tests/test_stream_page.py tests/test_trusted.py tests/test_frames.py"` and
`make test-browser T="tests/test_stream_page.py tests/test_team_list.py
tests/test_guess.py"`.
