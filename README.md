# vodlore

<img src="docs/public/logo.svg" width="128" height="128"
     alt="An open book in the shape of a V, with a play button above the fold">

Makes a searchable website out of a streamer's YouTube archive: every word that was said,
every trip on a map, every day in a calendar. It was vibecoded: pulec had it written by
Claude Opus 5.6, Claude Fable 5, Claude Opus 5.5 and Claude Fable 5.1, following
[llm_slop_rules](https://github.com/Pulecz/llm_slop_rules), a set of rules for such
projects. No human wrote it line by line. Treat it as potentially dangerous: it may contain
hallucinated code.

![The first page: search, visited countries, newest streams](docs/public/home.png)

The streamer in the pictures is made up, and so is everything they say. The logo was
drawn by Recraft, a program that makes pictures, on a paid plan that leaves the rights
with its user.

Supported: Arch Linux. Licence: AGPL-3.0-or-later; a website made with it is free of any
condition (`LICENSE-EXCEPTION`). The design and every decision: `DESIGN.md`. Source and
issues: [GitHub](https://github.com/Pulecz/vodlore).

## What it does
![The Words page: every second at which one word was said](docs/public/words.png)

- **Words.** Type a word or a sentence and get every second at which it was said, over
  thousands of streams, the newest first, from the east of the world to the west, or where
  it was said most. A press opens the page of that stream: the video at that second, and
  everything said in it, running along beside it.
- **Trips.** A route file and a date make a day on a globe, with what was said and done
  there, and plays day by day with the pictures of its streams. A Google map on which a fan
  pinned streams and times makes a trip too, with the hotels left out.
- **Countries.** A page for each country: its towns, the parks, sights and markets that
  a stream named, each with a picture of that second, and what to do there the next
  time. A person says where each stay was, a whole year on one sheet. The globe shows from
  cold to hot where most streams were, and plays the journey from country to country, of
  all years or of one.
- **Moments.** Visitors keep moments in a list and send it as a link; `vodlore super` cuts
  the same list, or every time a word was said, into one video or a timeline for an editor.
- **A year on one page.** Its days, countries, months and chosen moments, and a show of it
  over the whole screen for a stream: one thing at a time, by key, click or swipe. The
  browser saves the year as one picture to post.
- **Which country is this?** A game for a chat: ten places a day, the same for everybody, to
  be found on a globe, or on a flat map as long as nobody made the satellite picture
  (`vodlore tiles --satellite`).
- **Counters.** Count what you like: how often a phrase falls, or how often something
  happened, each with its second in the video.
- **A site of files.** No server program, no account, no cookies, no request to anybody else
  before a visitor presses "Play here". English and Korean.
- **Ideas from the audience**, if you want them: a small program on your server takes an
  idea or a correction after a login with Discord. It is off from the start, and nobody
  sees what was sent before your team says yes.
- **Feedback**: a button on every page for everybody, without a login. You read it on the
  admin's desk. A short calculation in the browser and a limit on your server keep the spam
  small.
- **Live now**, if you want it: a small program on your server looks at Twitch, Kick and
  YouTube, without a key, and the pages say that the channel is live. No visitor asks them,
  and no title is shown.
- **Work for the person behind it** is on a page of their own computer (`vodlore admin`):
  sort streams, correct what captions misheard, draw a route, choose the moments of a year,
  take something out.

## What it does about safety
A map of somebody's trips is a list of the beds they slept in, and streamers are followed by
people who want exactly that. So these are on from the start:
- Routes stop before the place where a night was spent, and hotels, camps and rooms are left
  out.
- Routes and places show up 14 days after the stream, and minutes that mention a hotel too.
- A private place (home, family) shows on no day of any trip.
- A minute, a word, a name or a stream can be taken out, and what YouTube removed goes too.

`scripts/stalker.py` attacks a finished site the way such a person would; the tests run it.
What none of this can hide is what a video on YouTube shows by itself. **If the archive is
not about yourself, ask the person first.**

## Try it
It needs Python, [uv](https://docs.astral.sh/uv/), `yt-dlp` and `ffmpeg`:

```sh
make demo                          # a made-up streamer, nothing is loaded from YouTube
uv run vodlore -C demo serve       # http://localhost:8000
```

Then `uv run vodlore init my-archive` and `uv run vodlore -C my-archive setup`, which asks
for the channel on a page in your browser. `docs/TUTORIAL.md` goes on from there,
`vodlore --help` shows the commands for every day, and `docs/MANUAL.md` has all of them. A
large archive takes disk: about 3,000 videos of 7 hours each are 15 GB on the computer and
5 GB on the server.

## Why not one of these
| | vodlore | [yt-fts](https://github.com/NotJoeMartinez/yt-fts) 0.1.62 | [SubTubular](https://github.com/h0lg/SubTubular) 5.0.0 | [Tube Archivist](https://github.com/tubearchivist/tubearchivist) 0.6.1 | [Filmot](https://filmot.com) |
|---|---|---|---|---|---|
| in its own words | `DESIGN.md`, section 1 | ["YouTube Full Text Search"](https://github.com/NotJoeMartinez/yt-fts), a command line program | "A full-text search for YouTube subtitles and video metadata with a GUI and command line interface" | "Your self hosted YouTube media server" | a website that searches YouTube's subtitles |
| who can search | everybody who opens the site (D-002) | whoever installed it | whoever installed it | whoever has a login | everybody |
| what has to run | a web server for files | nothing | nothing | Docker with ElasticSearch and Redis ([source](https://github.com/tubearchivist/tubearchivist#installing)) | their site |
| trips on a map | yes (D-057) | no | no | no | no |
| keeps the videos | no | no | no | yes ([source](https://github.com/tubearchivist/tubearchivist#core-functionality)) | no |
| other channels at once | no, one streamer for each archive (D-009) | yes | yes | yes | yes, millions |
| search by meaning | no | yes ([source](https://github.com/NotJoeMartinez/yt-fts#vsearch-semantic-search)) | no | no | no |

Read on 2026-12-25 in each project's README and release page; none was installed or
measured. yt-fts calls itself abandoned there. If you want one answer about one channel, on
your own computer, start with SubTubular. If you want the videos themselves, take Tube
Archivist.

## What stayed private
The program was written on the real archive of one streamer. That archive, the journal of
the work (more than 150 entries) and the old history are not here, because all of them talk
about a real person. This repository begins with one commit; `DESIGN.md` carries the
decisions and the numbers.

Two commands can not be used by anybody else yet: `vodlore listen` (words for streams
without captions) and `vodlore twitch` (what viewers clipped) need `vid2text`, a program for
speech recognition that is not published.

## How it was built
The code was written in many sessions, and a new one remembers nothing of the last. So the
decisions are written down: `DESIGN.md` has 257 of them, each with its date, and a script
refuses a commit that names one which is not there. An example: for a stream that is not
spoken in English, YouTube also offers English captions. They look like the better choice,
and they are a machine's translation, not what was said. D-033 says to take the language
that was spoken, so nobody "repairs" it. The rules for this way of working are
[llm_slop_rules](https://github.com/Pulecz/llm_slop_rules). They keep the record; whether
the code is right is what the tests are for.

## Related projects
| project | what it is for |
|---|---|
| [llm_slop_rules](https://github.com/Pulecz/llm_slop_rules) | rules and checks for building software with a coding agent |
| [llm_lessons_learned](https://github.com/Pulecz/llm_lessons_learned) | what coding agents got wrong, in eight kinds of code |
| [fuguhiki](https://github.com/Pulecz/fuguhiki) | a security second look at code that agents wrote |
| [bench_kit](https://github.com/Pulecz/bench_kit) | benchmarks of Linux desktop programs, from the outside |

## Reporting
Issues: [GitHub](https://github.com/Pulecz/vodlore/issues), after `CONTRIBUTING.md`. A way
around one of the protections above goes to `SECURITY.md`, never into a public issue.

