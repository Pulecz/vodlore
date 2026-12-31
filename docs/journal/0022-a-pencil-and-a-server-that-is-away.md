# 0022 - A pencil, and a server that is away for a minute

- **Date:** 2026-12-31
- **Commits:** this commit
- **Tier:** 2
- **Decisions:** D-258
- **Done when:** a press works again as soon as the server does, `vodlore compare` asks no
  address outside its one site, and a phone shows one line more of what was said.

> Plain English for someone who does not read Python or JavaScript fluently.

## What + why
**The seventh security read** went through everything since the sixth, in 27 calls. It names
two things:

| what | how much | what happens with it |
|---|---|---|
| a server that somebody took over can say that a trusted person of the team sent a correction | medium | known, and accepted in DESIGN section 26: at most 20 places and 100 subtitles in one look, none against what somebody checked, all taken back with one press |
| `vodlore compare` followed a redirect first and looked at the address afterwards | low | repaired: another site is not asked at all |

**A press that stayed dead.** What a press loads later (`loadLater` in `site/common.js`) was
remembered also when it failed. When the server started anew just then, "Play" gave the old
error until the page was loaded again. A failed file is forgotten now.

**On a phone** each line of Words had a wide "Suggest a change". It is a pencil now, beside
"play"; a screen reader still says the words.

## Concepts explained
- **A redirect** is the answer "ask there instead". Whoever asks for it from inside a home
  network can be sent to a machine that only the home network reaches. So the new address
  is judged before it is asked.
- **Hidden for the eye only.** The words of the pencil are one pixel large and cut off.
  `display: none` would take them from a screen reader, too.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** a wrong correction is noticed and taken back. **Would break if:** nobody
  looks at the list of the team for weeks. **DESIGN bet:** D-240.

## How to verify
`make test T="tests/test_compare_redirect.py"`, `make test-browser T="tests/test_order.py"`.
