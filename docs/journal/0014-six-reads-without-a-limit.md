# 0014 - Six reads without a limit, and a column that computes itself

- **Date:** 2026-12-30
- **Commits:** this commit
- **Tier:** 2
- **Decisions:** D-221
- **Done when:** each place has a test that fails on the code before.

> Plain English for someone who does not read Python or JavaScript fluently.

## What + why
The sixth read says that the six repairs of this afternoon hold, and names two more causes,
both low. Both need somebody who opens an archive that a stranger packed.

**Reads without a limit.** Search, `status`, `check` and `serve` ask nobody whose archive it
is, because they only read. What they read has to be small, or it fills the memory:

| what | how it was | how it is |
|---|---|---|
| `.gitignore`, in `check` | read whole | at most 1 MB, else it counts as none |
| the cookies file, in `check` | read whole for its first line | 200 bytes are read |
| a translation, in `status` | read whole for its checksum | at most 256 MB, else it counts as made by hand |
| the words of a stream, in `search` | unpacked, however much it was | at most 16 MB, else one line says so |
| the lines of a translation, in `search` | the same | the same |
| a text file of the site, in `serve` | packed in memory | above 64 MB it goes out as it is |

**A computed column.** A trigger from outside was refused already. SQLite can also compute a
column from the others of its row, and then the path of a video says something else after
the first write. A database with such a column is not opened now. A virtual table, which
brings its own program, has to be the word index of this program, word for word.

## Concepts explained
- **A packed text can be a bomb.** Zeros pack a thousand to one, so 16 KB can become 16 MB
  and a few MB many gigabytes. `zlib.decompressobj` unpacks up to a limit and says what is
  left; `zlib.decompress` has no limit.
- **A generated column** is written `other TEXT AS (a || b)`. SQLite computes it when it is
  read or when the row is written, and nothing in the row shows that it is not a value.
- **`PRAGMA table_xinfo`** lists the columns of a table, the hidden ones too, and says 2 or
  3 for a computed one. The names of the tables come from `pragma_table_list`, which is what
  SQLite itself has understood, and not from the text in the file.

## Key files walked
- `src/vodlore/tokens.py` `unpack`, `loads`; `src/vodlore/cli.py` `main` says it in one
  line.
- `src/vodlore/db.py` `_own_parts`.
- `src/vodlore/archive.py` `git_tells`, `src/vodlore/report.py` `check`,
  `src/vodlore/translate.py` `state`, `src/vodlore/serve.py` `Packed.of`.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** the words of a stream stay below 16 MB unpacked. The largest of 2,033 streams
  in the practice archive has 1.5 MB. **Would break if:** one stream lasted for ten days.
- **Assumed:** the text of the word index never changed. It did not since the first version.
  **Would break if:** a new version writes another text; then the old one is kept beside it.
- **Why the last round missed these:** it tried every file of an archive as a link to an
  endless device. These six are reached by a folder, a setting, a row or a browser. The list
  of such reads has to come from the code, not from the files that are there.

## How to verify
`uv run pytest tests/test_strangers.py tests/test_serve.py`. On the code before, 12 of the
new tests fail.
