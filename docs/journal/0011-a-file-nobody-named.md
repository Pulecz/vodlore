# 0011 - A file nobody named

- **Date:** 2026-12-30
- **Commits:** this commit
- **Tier:** 3
- **Decisions:** D-214, D-215 (extends D-199)

## What + why
The third review found that all earlier repairs hold, and seven new causes. Most of them are
about one question: what can an archive do that somebody else made and you only opened?

| what | before | now |
|---|---|---|
| yt-dlp reads a settings file of its own from the folder it stands in | it was read, and it can start programs | every call forbids it, in the one place that starts yt-dlp |
| `init --force` | said "this archive is mine" by itself, unless something stood out | only for a folder that was empty |
| the server program: a file of changes and an idea | a report could name a file, and then the list of the team stopped | only ideas can be reported, wanted or taken away |
| commands that only read | brought an older database up to date, also through a link | open it as it lies there, or ask |
| `serve` | handed out what a link in `site/` leads to | asks |
| the question itself | cut long options off, compared only the beginning of an address, forgot the list of words | one line for each option, an address is judged whole |
| a stream id | could end with a zero byte | is refused |
| git's index | a small file could become gigabytes of names in memory | each name is compared and forgotten |

**If you keep options in your own yt-dlp settings:** they do not count here any more. The
manual, under `vodlore trust`, says where a proxy goes now.

## Key files walked
- `src/vodlore/fetch.py` - `OURS`, `run_ytdlp`, `run_ytdlp_live`.
- `src/vodlore/db.py` - `touched`, `look`: why opening a database would change it.
- `src/vodlore/trust.py` - `stands_out`, `out_of_site`, `ASKED`.
- `src/vodlore/archive.py` - `_held`, `_names`.
- `src/vodlore/receive.py` - `_there`, `waiting`.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** hardly anybody keeps options for yt-dlp outside of the archive. **Would break
  if:** somebody needs a proxy from there and does not read the manual.
- **A yes is still a yes to everything.** Who trusts a bad archive has no protection behind
  it but the checks of names and paths.
- **The question for `serve` looks at links**, not at what is written in the files.

## How to verify
`uv run pytest tests/test_trust.py tests/test_strangers.py tests/test_receive.py`.
