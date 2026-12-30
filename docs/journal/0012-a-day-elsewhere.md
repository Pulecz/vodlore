# 0012 - A day elsewhere

- **Date:** 2026-12-30
- **Commits:** this commit
- **Tier:** 3
- **Decisions:** D-217 (changes D-196)

## What + why
The fourth review found that the last repairs hold, and twelve new causes. Four are about
the people whose streams are in an archive, the others about one that somebody else made.

| what | before | now |
|---|---|---|
| back in a town | after more than 30 days without a stream there | also when a stream somewhere else lies between two |
| the random minutes beside the ones about a hotel | stayed a minute away from every chosen moment, and the real ones do not | may come as close as a real one |
| pictures for the streamer's team | stayed when a wish, an idea or the picture of a second was taken out | every key of the data files is counted, or on a list of what nobody can take out |
| a removed picture | "removed" | "it may still be on the server", with its path |
| a folder that can not be listed | was left out of the question | is named, and `serve` hands out nothing from outside of the site |
| what the question shows | the first ten options of yt-dlp | all of them, the address that gets the team's list, videos in another folder |
| captions outside of the archive | were read | are refused |
| a video that is a list of files | ffmpeg opened what the list names | ffmpeg is told the kinds of video |
| `init --force` | wrote through a link that leads to nothing | refuses |
| git's index | one length could be read to the end of the file | stops when it is longer than any path |
| a fan's map | was counted after the slow part | is counted before |
| one test | could not fail | brackets |

**The manual has a new chapter,** "Hotels: what is hidden, and why". It is written for the
people who look after a site: why these minutes are hidden, what a visitor and the team see,
what they have to do, every setting, and what it can not do.

## Key files walked
- `src/vodlore/geo.py` - `Stays`, `came_back`, `returns`: who was where on which day.
- `src/vodlore/takeout.py` - `_free`: what a random minute may not cover.
- `src/vodlore/shots.py` - `_shown`; `tests/test_shots.py` holds each key against two lists.
- `src/vodlore/trust.py` - `stands_out`; `src/vodlore/archive.py` - `own_file`.
- `src/vodlore/supercut.py` - `as_input`: a video as an input of ffmpeg.

## Assumptions + risks  (the postmortem ledger)
- **The random minutes of older streams stay as they are.** New ones would show the real
  ones to whoever kept an older copy of the site.
- **Assumed:** a stream elsewhere means that somebody left. A day trip counts too, and hides
  more than it had to.
- **A kind of video** that ingest does not take is refused with ffmpeg's own words.

## How to verify
`uv run pytest tests/test_held.py tests/test_shots.py tests/test_trust.py
tests/test_strangers.py tests/test_manual.py`.
