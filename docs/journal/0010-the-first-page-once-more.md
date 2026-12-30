# 0010 - The first page once more, a site map and a manual

- **Date:** 2026-12-30
- **Commits:** this commit
- **Tier:** 3
- **Decisions:** D-211, D-212

## What + why
The first page of 0009 had the newest stream large beside the search, and the list below
began with the second one. The countries were only a bar. Now the list begins right under
the search with the newest stream, the small map is back, and the doors stand beside the
list.

| the first line of the list begins at | before | now |
|---|---|---|
| 1366 x 768 | 787 px | 440 px |
| 390 x 844 | 886 px | 650 px |

**The bottom of every page** has all pages of the archive in groups. **`help.html`** says
how the site works: the idea in five steps, then a part for each page with examples to
press. They come from the archive's own files, so none of them leads to an empty page.

## Key files walked
- `site/home.js` - `theWay`, `smallWorld`; `src/vodlore/world.py` writes the outlines.
- `site/common.js` - `siteMap`.
- `site/help.html`, `site/help.js` - the manual for visitors.
- `tests/test_site_map.py` - opens every address of both.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** who comes back looks for the newest stream in the list. **Would break if:**
  they do not see it there without a large picture.
- **A sentence of the manual can become untrue** when a page changes. The test finds only a
  dead example.

## How to verify
`make demo`, then `make test-browser`.
