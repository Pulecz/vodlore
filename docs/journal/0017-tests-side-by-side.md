# 0017 - The tests run side by side

- **Date:** 2026-12-30
- **Commits:** this commit
- **Tier:** 2
- **Decisions:** D-226
- **Done when:** all tests pass twice in a row with many at once, in less than half the
  time, and a test that is killed fails the run.

> Plain English for someone who does not read Python or JavaScript fluently.

## What + why
A full run of the browser tests had grown from 66 seconds to 200 in two days, and it ran 37
times in one of them. The owner waited for it and had a busy computer meanwhile.

- **Single tests are handed out, not files.** Four files ran at once, each as one piece, and
  the longest took 91 seconds. `pytest-xdist` starts 12 workers, and each takes the next
  tests as soon as it is free.
- **The browser draws with the graphics card.** Without a window Chromium calculates every
  picture of the globe on the processor. `--enable-gpu` changes that, and where there is no
  card it calculates as before.
- **Fewer runs.** `make test T=FILE` and `make test-browser T=FILE` are for the work itself.
  Everything runs once before a commit, and in the public copy once before a push.

| | before | now |
|---|---|---|
| browser tests | 200 s, 4 files at once | 73 and 80 s, 12 tests at once (99 s with 8) |
| Python tests | 73 s, 3 parts at once | 21 and 25 s, 12 tests at once |

## Concepts explained
- **Taking work from others** (`--dist worksteal`). Each worker begins with a part of the
  list. Who is done takes from who still has much. Tests that share a site made for them
  stay mostly together, so it is not made twelve times.

## Assumptions + risks  (the postmortem ledger)
- **Tests share nothing.** Each has its own folder and its own port. **Would break if** one
  wrote to a fixed place: then it fails now and then, only when many run.
- **Another project's measurement** that begins in the middle holds the run up (D-054). Each
  new browser waits for its end, ten minutes at most, where it gave up at once before: with
  623 tests in one run that would have ended most of them. The tests that have their browser
  already go on and can disturb the measurement, as they could before.

## How to verify
`make test`, `make test-browser`.
