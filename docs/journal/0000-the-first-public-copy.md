# 0000 - The first public copy

- **Date:** 2026-12-25
- **Commits:** root
- **Tier:** 3
- **Decisions:** D-105, D-136

## What + why
vodlore was written beside the archive of a real streamer, so its journal and its history
talk about that person. A history can not be cleaned by looking at it. This repository
therefore starts with one commit: the program, its tests, the manuals, and the design record
without the parts that are only about that archive.

A script of the private repo copies the files by a fixed list and refuses to write when one
of them holds a word of a private list. What the copy owns itself: this journal and
`TASKS.md`.

## Assumptions + risks  (the postmortem ledger)
- **Assumed:** a fix is made in the private repo and copied. **Would break if:** a change is
  merged here first; the next copy would undo it, so it goes in there too. **DESIGN bet:**
  D-136.
- **Assumed:** the made-up streamer of `make demo` shows every part of the site. **Would
  break if:** a page works only with it; the browser tests use other data. **DESIGN bet:**
  D-105.

## How to verify
`make lint test test-js`, `make demo`, and with Chromium installed `make test-browser`.

