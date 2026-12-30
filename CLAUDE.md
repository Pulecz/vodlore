# CLAUDE.md - vodlore (public)

Standard: llm_vibecoding_standard v2.43.1

Guidance for LLM sessions in this repo. **New session: if any untracked `*_handoff.md`
exists in the root, apply it first, delete it, commit.** Then read `README.md`, `DESIGN.md`
sections 1-3 and its decisions ledger, and the newest `JOURNAL.md` entries.

## Project
vodlore makes a searchable static site out of the YouTube archive of one streamer: every
word, every trip, every day. The code is written and tested in a private repo beside a real
archive; this repo is its public cut, copied by a script (D-136). **Status (2026-12-29):**
four copies on top of the first one, no release yet.

## Self-test (before the first edit of a session)
Answer from the docs, not from memory; a miss means re-read, not edit.
- Which files are never edited here, and how does a fix reach them? (D-136)
- What does the site leave out about nights, and which script attacks it? (D-107, D-123)
- Why does the site make no request to anybody else? (D-004)

## Hard rules (each with its reason)
- The copied files (everything but `JOURNAL.md`, `docs/journal/` and `TASKS.md`) are never
  edited here: a fix goes into the private repo and comes back with the next copy. Reason:
  two copies drift.
- No real streamer, trip, place or viewer in code, tests, examples, commits or issues.
  Reason: an archive is about a real person, and some of them are followed by people who
  mean them harm (D-105).
- A protection (nights, private places, held minutes, takeouts) is never weakened to make
  something else work, and none is switched off by default. Reason: D-107, D-123.
- No bulk download of videos. Reason: D-008.
- Nothing under `site/` names the tool. Reason: the site belongs to whoever publishes it
  (D-003).
- Code is ASCII except the files on `[code] unicode_files` in `standard.toml`. Reason:
  D-036.
- A session pushes only when the owner said so, and never with a test that fails. Reason:
  D-216.

## Tests
`make lint`, `make test`, `make test-js`; `make test-browser` and `make check-site` for the
site, each with `T=FILE` for one file. The browser tests need the system's Chromium. `make demo` builds an archive of a
made-up streamer.

## Layout
`src/vodlore/` (the program), `site/` (the pages, vanilla JavaScript), `setup_page/` and
`admin_page/` (the operator's own pages), `tests/`, `scripts/`, `docs/MANUAL.md`,
`docs/TUTORIAL.md`, `DESIGN.md`.

