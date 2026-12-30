# 0013 - One place for one path

- **Date:** 2026-12-30
- **Commits:** this commit
- **Tier:** 3
- **Decisions:** D-221
- **Done when:** each cause of the review has a test that fails on the code before.

> Plain English for someone who does not read Python or JavaScript fluently.

## What + why
The fifth read of the repairs says that the twelve of last time hold. It found six more,
one medium and five low. All of them need an archive or a map file that a stranger made.

| what | how it was | how it is |
|---|---|---|
| where a video lies | the question looked in the archive, the clip was cut from the folder the command was started in | one function answers for both |
| info files | could lie outside of the archive, and their chapter titles came onto the site | refused like captions |
| what the question shows | an option was cut after 200 signs, folders after ten | nothing is cut, all folders |
| triggers in a database | ran with the first write after the yes | such a database is not opened |
| settings | read before the yes, whatever they were | a plain file of at most 1 MB |
| a placemark in a placemark | its points counted once for each one around it | refused |

Beside them stood four of the same kind, repaired as well. `check` read
`data/overrides.toml` and the files of the collections without a limit, and a link to an
endless device filled the memory. Captions could be such a link, too. The description of a
placemark was read once for each of its points. A name in a map file could be a book, and
was copied for each point.

## Concepts explained
- **`Path(root) / name`.** When `name` is absolute, the left side is dropped, so one line
  serves both kinds of path. Written in three files it was forgotten in two of them.
- **A trigger** is a small program inside of a database. SQLite runs it by itself when a row
  changes. This program has three, and their text is compared with its own schema.
- **Devices are files.** `/dev/zero` gives zeros without an end, and a pipe waits until
  somebody writes. `os.stat` says what a name is before it is opened.
- **`functools.cache`** remembers the answer for a text that it had before. For the same
  object in memory that costs nothing, however long the text is.
- **The square of a number.** 3,000 placemarks in one another with 3,000 points were nine
  million points from a file of 200 KB.

## Key files walked
- `src/vodlore/archive.py` `plain_bytes`, `read_settings`, `own_file`, `video_file`.
- `src/vodlore/db.py` `_own_parts`; `src/vodlore/trust.py` `_shown`, `_folded`.
- `src/vodlore/geo.py` `read_kml`, `src/vodlore/fanmap.py` `pins`.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** nobody has a view or a trigger of their own in an archive. **Would break
  if:** somebody added one for a report. The message names it and says how it goes.
- **Assumed:** settings stay below 1 MB. The largest file of that kind has 11 KB today.
- **Changes for somebody** who wrote a relative `local_path` for the folder they start in.
  The practice archive has none.
- **Tried:** all commands that only read, 161 runs, each with one file of the archive as a
  link to an endless device. Two of them filled the memory before, none does now.

- **A test that failed by chance.** The days of the game are drawn from a secret of each
  archive, and one test counts how often a country comes. In 150 draws three gave 19 where
  it wants 20 or more, so it failed in one run of fifty. It draws from a fixed secret now.

## How to verify
`uv run pytest tests/test_strangers.py tests/test_trust.py`. On the code before, 23 of the
new tests fail.
