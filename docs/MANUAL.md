# vodlore operator manual

vodlore turns one streamer's YouTube VOD channel into a searchable archive: every
stream findable by **what was said** (word search — available now), **where**
(maps, from M5), and **when** (dates, chapters — available now). It never
downloads full videos; it collects metadata and subtitles and builds a database
you can query and (from M3) publish as a static website.

This manual covers what is built today (milestones M1–M3): the full loop from
channel to published website.

## Concepts

- **An archive is just a folder.** You create it with `vodlore init`, it holds a
  config file (`vodlore.toml`), a database (`archive.db`), and a `data/` directory.
  One archive per streamer. Delete the folder, the archive is gone — nothing is
  stored anywhere else. All commands run from inside the folder (or use
  `vodlore -C /path/to/archive <command>` from anywhere).
- **A video row** is what vodlore knows about one VOD: title, date, duration,
  chapter list, where its subtitle file lives, and its pipeline status.
- **The date** of a video is the day it was RECORDED, taken from the first source that has
  one: your manual override; a date written at the start or end of the title (`2017 05 14
  - Lake walk`, `Harbour day 2 2023 08 14`, `[2023/08/14] Harbour`, `Harbour - Aug 14 2023 Part 2`;
  not `1/8/2024`, which two countries read differently); YouTube's stream timestamp for a
  real live stream; and last the upload day, marked `upload-approx`. VOD channels
  re-upload old streams years later, which is why the title outranks YouTube's timestamps.
  A title date later than the upload is ignored. When nothing is known the video sits in
  an honest "undated" bucket (visible in `status`, never silently dropped). Titles are
  read at `discover`, so videos are dated before they are fetched. To ignore titles
  entirely set `[channel] title_date = false`.
- **An override** is a per-video manual correction you write into
  `data/overrides.toml`. It always wins.
- **A collection** groups videos into trips or tags; a video can be in many.
  Membership lives in `data/collections/<slug>.toml` files you edit by hand —
  see "Collections" below.
- **Subtitle status** per video: `pending` (not tried yet), `fetched` (subs on
  disk), `none` (YouTube has no captions), `error` (temporary failure — retried
  automatically next run), `unavailable` (members-only / age-gated / private —
  skipped from now on; `fetch --retry-unavailable` forces another try).

## Prerequisites

- Linux or macOS.
- [uv](https://docs.astral.sh/uv/) (Python environment manager) — Python 3.12+.
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) on PATH — used by `discover`/`fetch`.
- ffmpeg — only needed for supercuts (`super`); everything else works without it.

Install from the repo checkout: `uv tool install .` puts a `vodlore` command on
your PATH (or run everything as `uv run vodlore …` inside the repo).

**On Arch Linux** it can be a package, built with the system's own Python: `make build`
builds it in `dist/` and runs its tests, `make install` builds and installs it and asks
for your password, and `make uninstall` prints the line that takes it off again. It then
needs neither uv nor this checkout.

Run `vodlore check` any time to verify all of the above — it is always the first
debugging step.

## Command reference

`vodlore --help` shows the everyday commands, `vodlore --help all` every command in its group,
and `vodlore --help search` one of them with its options. With the Arch package there is
`man vodlore`, too.

### `vodlore init [DIR]`

Creates a new archive in DIR (default: current directory). Refuses a non-empty
directory unless you pass `--force`; never overwrites an existing archive.
Writes `vodlore.toml` (edit it next), `archive.db`, `data/` dirs, and a
`.gitignore`. `--no-fts` skips the optional search accelerator (results stay
identical, queries at full scale get a bit slower).

After init, run `vodlore setup`, or open `vodlore.toml` and set the channel by hand:

```toml
[channel]
urls = ["https://www.youtube.com/@YourStreamerVods/streams"]
```

### `vodlore trust`

An archive is more than data: its settings can make yt-dlp start programs, and a link in it
can lead a write out of the folder. So the first command that fetches, writes or deletes in an
archive that this computer does not know asks once whether it is yours, or from somebody you
trust. It shows what is unusual in it: every extra option for yt-dlp, a cookies line, addresses
that are not YouTube's, a translator on another computer, the address that gets the list of the
team, a list of words or videos outside of the folder, links that lead out, and folders that can
not be listed. Captions and info files outside of the folder are never read. `vodlore search`,
`status`, `videos`, `todo`, `check` and `serve` ask nothing, and they change nothing in such an
archive.

- **They ask after all** when the database is a link, comes from an older version or was not
  closed, since opening it alone would change it; `serve`, when a link in `site/` leads out of it.
  Until you said yes, `serve` hands out nothing that lies outside of `site/`.
- An archive that you make with `vodlore init` in an empty folder is yours, without a question.
  After `init --force` in a folder with files the question comes.
- After you moved one, or copied it to another computer, the question comes once more.
- **"a trigger or a view that this program does not make"**: the database has a part that changes
  it while it is used, so no command opens it, also not after a yes. If you made that part
  yourself, take it out with `sqlite3 archive.db`; the message says how. The same goes for a
  virtual table, and for a column that is computed from others.
- A file with settings is at most 1 MB. "The words of a stream are cut off, or more than 16 MB":
  the database holds something that is no list of words. In your own archive, put your backup
  of `archive.db` back.
- **A timer can not answer.** It ends with an error until you ran `vodlore trust` once.
- `vodlore trust --forget` takes it back. The answers lie in `~/.local/state/vodlore/`.

**yt-dlp reads no settings but these.** What you keep in `~/.config/yt-dlp/` or in a `yt-dlp.conf`
does not count here. A proxy or another option belongs into `vodlore.toml`:

```toml
[ytdlp]
extra_args = ["--proxy", "socks5://127.0.0.1:9050"]
# or your whole file: extra_args = ["--config-locations", "/home/you/.config/yt-dlp/config"]
```

### `vodlore setup`

Opens a page in your browser that asks, in six short steps, for the settings worth a
thought before the site is public: the channel, what stays private, name and colour, what
visitors can press, how a trip is told, and translation. Every step can be skipped, and
"Skip setup" writes nothing. Run it again at any time: it shows today's answers, and the
last page lists them all with a link to change one.

- **What it writes:** only answers that changed, into `vodlore.toml`, and the words that
  never appear into `data/overrides.toml`. Your comments and all other lines stay. The file
  as it was before is kept as `vodlore.toml.before-setup`; the next run that changes
  something replaces it. The page never sees your cookies line.
- **Which archive:** the first page and the foot of every step name it, with its folder.
  To try things out, make a second archive (`vodlore init`) and run setup there.
- **Taking it back:** "Undo all of this" on the last page puts back both files as they were
  when setup started. Later, copy `vodlore.toml.before-setup` over `vodlore.toml`.
- **What comes next:** the last page names the commands that bring the answers to the site.
  `vodlore export` is among them, because `vodlore update` alone does not export when only a
  setting changed.
- **Translation:** under each language you choose every stream or single trips, and see how
  long each takes on a graphics card. That can be weeks for a whole channel. `vodlore
  translate` can be stopped with Ctrl-C and goes on where it stopped; `index` and `export`
  bring what is done to the site.
- **Taking a channel link away:** every stream that no other link lists leaves the site at
  the next update. The page says up to how many and asks again. Their text stays on your
  computer and comes back with the link.
- **Who can open it:** this computer only, with a key in the address that is made anew for
  each run. It ends when you close it, with Ctrl-C, or after half an hour without a press.
- **On a server without a screen:** run `vodlore setup --port 8123` there, and on your own
  computer `ssh -L 8123:127.0.0.1:8123 THE_SERVER`. Then open the printed address on your
  own computer. `--no-browser` only prints the address.

### `vodlore admin`

Opens the admin's desk in your browser: what is to be checked, one question after the other,
and doing by hand what automation got wrong. It answers this computer only, like `vodlore
setup`, and takes the same `--port` and `--no-browser`.

A change goes through three places. Each press is saved in the archive at once. **Put them on
the site**, the button on top, writes the pages in `site/` on this computer anew; it runs
`vodlore index` and `vodlore export`, so you need neither by hand. If the site is on a server,
copy `site/` there afterwards: only then do visitors see it. The line beside the button says
how many changes are not on the site yet.

- **Start** says what comes next, with one button that leads there. Below it stands what else
  waits: corrections that do not fit any more, minutes that are held back, minutes in which
  somebody asked to keep something out, streams without captions. On the right: how far you are
  with checking, what people sent, what you did today, what is protected. Every change has its
  "Undo", and "Undo all of it" gives back the files of this morning, byte for byte.
- **Check**: see "Saying where a stay was".
- **Streams**: see "Sorting streams on the desk". Beside it are **Subtitles**, see "Correcting
  subtitles", and **Map**, see "The map, drawn by hand".
- **Site**: **Year**, see "The page of a year"; **Countries**, see "How many countries"; **Places**,
  see "The page of a country"; **Counters**, see "Counters", and challenges in "What a trip's page
  tells"; **Game**, see "The pictures of the game"; **What's new**, see "Feedback".
- **People**: **Feedback**, see there; **Ideas**, see "Ideas" and "Wishes"; **The team**, see "The team
  and what people send".

What you did is remembered in `data/desk.json`, the last 300 changes and 300 stays. It also holds the
private places you changed: keep it to yourself, like `data/private.toml`.

### `vodlore discover`

Scans the channel (fast, one request per page of the listing) and creates one
row per video — ids and titles only. Also notices videos that vanished from the
channel and marks them removed (the row and its search entries stay; links are
marked dead; nothing is ever re-hosted).

When YouTube answers with an empty list, or more than a tenth of your archive is missing in
it, nothing is marked, and a warning says how many are missing. That is nearly always a bad
answer; the next run repairs it. Did you really delete so many?
`vodlore discover --many-removed` marks them, and the next export takes them off the site.
Without that it takes three days: what is missing on three different days in a row counts as
removed. An empty list never counts. Until it is clear, `vodlore update` does everything else
and then ends with an error, so that a timer tells you.

### `vodlore fetch`

Works through videos that still need data: ONE yt-dlp call per video downloads
its metadata (`data/info/…info.json`) and auto-generated subtitles
(`data/subs/…`). Flags:

- `--limit N` — stop after N videos (recommended for the first load, see below).
- `--retry-none` — also retry old videos YouTube reported captionless. Fresh
  videos retry automatically for the first `retry_none_days` (captions often
  appear hours-to-days after a stream). Run it once on an archive fetched before
  2026-12-12: earlier versions stored a refused answer as `none` (see "Rate
  limits", the third halt).
- `--retry-unavailable` — also retry members-only/age-gated/private rows.

Progress is committed per video — interrupting loses nothing; the next run
resumes exactly where it stopped.

**Which captions.** vodlore fetches each video's auto-captions in the
**original spoken language** (`[channel] sub_lang = ".*-orig"` — a yt-dlp
`--sub-langs` expression). A Korean stream is indexed in Korean, an English one
in English; the archive is multilingual on purpose, because the index answers
"where was this word *said*". Do not set a fixed language like `"en"` unless
every stream is spoken in it: for any other stream YouTube would hand out a
machine translation — not what was said, and throttled so hard that `fetch`
halts (`vodlore check` warns about this setting).

**Rate limits.** vodlore sleeps a random interval between calls
(`[ytdlp] sleep_min` and `sleep_max`) and HALTS the run after a few consecutive refusals —
retrying harder makes it worse. A halted run exits nonzero; just run again
later (a cron job does this naturally). A video that fails is parked and
retried *after* the untried ones, so a few bad videos never block the queue; after five
failures in a row (`error_attempts`) it counts as `unavailable`.
Three different halts, told apart by the message:

- **"subtitle downloads refused (HTTP 429) while the player API still
  answers"** — only caption downloads fail. Nearly always a translated track:
  check `sub_lang` (above). With `".*-orig"` already set, the subtitle
  endpoint itself is throttling; wait and re-run. The video's title, date and
  chapters are fetched anyway (a green `metadata` line).
- **"answers without video formats or caption tracks"** — YouTube answered,
  but with an empty answer: no formats, no captions, no error. A quiet bot
  check. Each such video prints `refused` and is parked as `error` (retried,
  never given up on); wait and re-run, and try the remedies below.
- **"rate-limits / bot challenges"** — YouTube refuses this client entirely
  ("confirm you're not a bot"). Remedies, in this order:

1. **Update yt-dlp** (`yt-dlp -U` or your package manager). YouTube's bot
   detection changes faster than packaged releases; a stale yt-dlp is the most
   common cause of a seemingly permanent block.
2. **Cookies** — being signed in raises the limits a lot. Set
   `[ytdlp] cookies = "cookies.txt"` (path relative to the archive), or pass
   `--cookies PATH` to `discover`/`fetch`/`update`/`super` for one run. The
   file must be **Netscape format**: export it with the "Get cookies.txt
   LOCALLY" browser extension. A raw browser JSON export will NOT work —
   `vodlore check` tells the two apart and names the fix. With cookies, lower
   the sleeps to `0.2`/`0.8`.

**Cookie hygiene** — that file holds live account tokens:

- Use a **throwaway account**, never your main one — accounts doing bulk
  metadata scraping can get flagged.
- Export from a **private window, then close it**. YouTube rotates the tokens
  of a session that keeps browsing, which kills your export within hours —
  the private-window trick freezes them.
- `chmod 600 cookies.txt`, and never commit it — `vodlore init`'s `.gitignore`
  already ignores `cookies.txt`. If an export ever leaks, change the account
  password: that invalidates all of its sessions.

**The first load is the slow one.** ~3000 videos means days-to-weeks of polite
batching (`fetch --limit 200` per run, or a cron job). Steady state is one new
video a day — trivial.

### `vodlore ingest DIR`

The offline alternative to `fetch`: point it at a folder of existing yt-dlp
downloads (`<title> [youtube-id].ext` naming). Subtitle files are copied into
the archive (`--symlink` to link instead), `.info.json` sidecars fill in
metadata, and video files are recorded as `local_path` so supercuts use
them directly (no clip download for those videos). Warnings you should act on:

- `incomplete download (….part)` — finish the download; until then that video
  would be a hole in any supercut.
- `only a split-DASH stream (….f251.webm)` — that file is audio-only (or
  video-only); re-download a normal muxed file.

`discover`/`fetch` and `ingest` can be mixed freely — they never overwrite each
other's data.

### `vodlore status`

Counts per pipeline stage: how many videos, how far metadata/subtitles are, the
date-quality breakdown (override / title / stream / upload-approx / undated), and how
much is waiting to be indexed/exported. Read-only, safe anytime.

### `vodlore videos`

The query command — find videos by title and time:

```
vodlore videos --title korea            # substring over titles AND chapter titles
vodlore videos --year 2024
vodlore videos --date 2024-03-01..2024-03-21
vodlore videos --undated                # the honesty bucket
vodlore videos --title "day 1" --year 2023 --limit 20
```

Output: id, date, duration, markers (`H` hidden, `R` removed from YouTube),
title. Overridden titles/dates are what you see — overrides win everywhere.
Word search (what was *said*) is `vodlore search`, below.

### `vodlore index`

Builds the word index from fetched subtitles (only new/changed videos are
reprocessed; `--limit N` caps a run). Three things happen automatically every run:

- **Hand-edited subtitles are picked up.** Drop a corrected `.srt` into
  `data/subs/` (same `<youtube-id>.<lang>.srt` naming — an `.srt` beats a
  fetched auto-sub) or edit a file in place; the next `index` notices the
  changed content and reprocesses just that video.
- **The right caption file is chosen.** When a video has several files in
  `data/subs/`, the index reads one: a hand-edited `.srt` first, then the track
  in the language the stream was spoken in (from its `.info.json`), then an
  original-language (`-orig`) track over a plain one, `.json3` over `.vtt`.
  YouTube's auto-dubbing gives a stream one `-orig` track per dubbed language;
  the language rule keeps the German dub of an English stream out of the index.
  A line `N video(s) moved to another caption file` says the choice changed; a
  `warning` naming several languages means the stream's language is unknown, so
  delete the wrong tracks from `data/subs/` and run `index` again.
- **Config changes are absorbed.** Changing `[parse]` settings re-indexes
  affected videos on the next run — no flags needed.

Search is accent-insensitive by design: `café`, `über`, `kočka` are found as
`cafe`, `uber`, `kocka` (and as typed). Korean and other non-Latin text is
searchable by its contiguous chunks.

### `vodlore search`

Find where something was said, across the whole archive:

```
vodlore search "bear spray"                  # a phrase
vodlore search "shut up|shut your|wonder"    # any of several alternatives
vodlore search barcelona --year 2026         # narrowed by time
vodlore search "visa" --date 2024-03-01..2024-03-21 --limit 50
vodlore search bear --lang ko                # only streams captioned in Korean
```

`--lang` keeps the videos whose caption track (the file `index` reads, see
above) is in that language: `ko` matches a `.ko-orig.json3` track. On the Words
page type the language into the field and press its name: the answer is the same, and
the address carries it as `l=ko`. A track file without a language tag (`<id>.srt`) matches no
language.

Each line: youtube-id, date, timestamp, and the spoken context. Combine with the
video id to build a YouTube link (`youtube.com/watch?v=<id>&t=<seconds>s`).
Longest alternative wins at a position (`shut up` beats `shut`). How many seconds
of words are printed around a hit is `[export] ctx_pad`; the site does not use it.
A word that follows itself within half a second counts once, because captions stutter
(`[parse] collapse_gap`); with another word between, both count. A word that YouTube bleeped
out becomes `[censored]`, so that it can be searched; `[parse] censor_token` writes another one.

### `vodlore translate`

Translates caption tracks with a model that runs on your own machine (through ollama), into
ordinary subtitle files: `data/translated/<id>.<lang>.srt`. Nothing is sent anywhere. Say
what you want once, in `vodlore.toml`:

```toml
[translate]
model = "gemma4-vk"
[[translate.into]]
lang = "en"                     # every stream not spoken in English
[[translate.into]]
lang = "ko"
collections = ["summer-trip"]   # English streams of this trip only
```

`vodlore translate` then works that list, newest stream first, and goes on where it stopped.
`--to en`, `--collection summer-trip`, `--limit 3` or a few video ids narrow it.

- An hour of speech takes roughly one to three minutes on a graphics card.
- You may edit a finished file. An edited file is never overwritten, not even with `--redo`.
- When a stream's own captions change, its translation is only reported as "with a changed
  original" by `vodlore status`. `vodlore translate --redo` makes those again.
- A stream where the model lost more than 2 of 100 lines gets no file and a red line.
- It never blocks `vodlore update`: both may run at the same time.
- `[translate] url` says where ollama answers, `http://localhost:11434` without the line. With an
  address on another computer everything that was said goes there.

A translation is a program's guess. It never mixes with the words really said: word counts
and the plain search do not see it.

After `vodlore index` and `vodlore export` (or `vodlore update`) the Words page has a second
part under the results, "In translations": the translated line and under it what was really
said. In a stream with a translation, every ordinary result shows its translated line, and
so does "Words said here" on the map. On the command line: `vodlore search --translated
market`.

What you take out leaves the translation too. A line goes when it touches a cut, holds a
blocked word, or when a blocked word was taken out of the original under it.

### `vodlore listen`

```
vodlore listen --dry-run      # which streams have no words, nothing is loaded
vodlore listen --limit 5      # hear the five newest of them
vodlore listen --year 2021    # only streams of one year
vodlore listen ID --lang en   # one stream, again, in a language you name
vodlore listen --sound ID     # only its sound again, to check the words
```

Words for streams without captions. YouTube makes none for some streams, mostly older ones;
nobody can search those. This command loads the sound of one stream, lets the program
`vid2text` recognise it on this computer and goes on with the next. It needs `vid2text`
0.4.0 or newer and a graphics card.

- **What it costs:** an hour of speech is 22 MB to load and about 40 seconds of the card. While
  it is worked on it takes 140 MB of the disk. It stops when less than 5 GB would stay free.
- **Stop it whenever you like** (Ctrl-C). Finished streams stay, the next run goes on.
- **It never uses your cookies**, even when `[ytdlp] cookies` is set. When YouTube refuses three
  streams in a row it stops; try again some hours later.
- It leaves out streams younger than `retry_none_days`, because their captions may still come,
  and for 30 days those it could not get or where nobody speaks (`data/heard/left-out.json`).
- **A stream that only Twitch has yet** is heard first, without waiting. Twitch gives nothing smaller
  than about 95 MB an hour.
- It may run beside `vodlore update`.

The words lie in `data/heard/`. After `vodlore index` and `vodlore export` they are found like
captions, and each line says "heard by a program": it mishears, as YouTube's captions do. If
it took the language wrong, name it with `--lang`. To check the words, see "Checking heard
words". `vodlore fetch --retry-none` asks YouTube
again; captions that come then take the place of the heard words.

### `vodlore pictures`

```
vodlore pictures              # every video that has none yet, the newest first
vodlore pictures --limit 50   # at most 50 this time
vodlore pictures --dry-run    # only say how many are missing
```

Gets the small picture that YouTube shows for each video (320 x 180), once, without your
cookies, into `data/pictures/`. `vodlore update` does it for new videos by itself. The site
serves the copies, so no visitor asks YouTube. When YouTube refuses, the run stops and says
so; the next one goes on where it was. An empty file means that YouTube has no picture;
delete the file to ask again. About 3,000 videos take a quarter of an hour and 40 MB.

A few come a second time, large (1280 x 720, `data/pictures/large/`): those that the page of a
year and its show put over the whole screen. That is the stream of each chosen moment, the
longest of every month, trip and year, and one for each new country. The game needs one only for a stream without pictures of the place. A new moment on the desk
gets its large picture with the next `vodlore pictures` or `vodlore update`; until then the
small one stands there.

**A picture of the exact moment.** Each place that a chapter names ("Exploring the Old Pier
Market"), each confirmed town and each chosen moment gets a small frame of its own, into
`data/pictures/at/`. It comes from the sheets that YouTube keeps for its seek bar, so no video
is touched. For a thousand places that is about ten minutes and 15 MB, once. About two of
three show the place itself; the others show a face or the way there. To take one off the
site, empty its file (`<youtube id>_<second>_<second of the frame>.jpg`); the page then shows the picture of the
stream. Streams before 2024 mostly have no good frames. Only streams whose country is known
are asked for, so confirming countries on the desk brings more of them.

**Pictures from all over a stream.** Its page shows up to six more, one of each part of it, and
a press on one plays from there. They come from the same sheets. For 1,250 streams they are
about 5,300 pictures, 50 minutes and 70 MB, once; `--limit 500` gets that many and the next run
goes on. `vodlore update` takes sixty each time, the newest streams first. Nothing comes from a
minute that you took out or that still waits. To take one off the site, write its stream and
its time, as the page shows it, into `data/diary/game.toml` (see "The pictures of the game").

`picture = false` in the overrides file keeps every picture of one stream off the site.

### `vodlore super`

Builds a supercut of every place a word/phrase was said (same query language
as `search`: word, phrase, `|`-alternation):

```
vodlore super wonder --year 2024 --demo          # list matches + YouTube links, no render
vodlore super "bear spray" --collection mytrip -o bears.mp4
```

- Filters: `--collection a,b,c` (clips ordered collection-major, then
  day/part), `--year`, `--date A..B`. `--pre`/`--post` pad each clip
  (default 1.0 s — auto-captions drift; keep some padding).
- **No VODs needed for `.mp4`**: per clip, a local video file (`ingest` /
  `local_path` override) wins; otherwise vodlore downloads JUST that clip's
  seconds into `data/clips/` — a cache, so re-runs are free, and safe to
  delete anytime. Fetched clip resolution is capped by `[clips] max_height`
  in vodlore.toml (default 1080; 0 = source).
- Over 25 clips to download it asks first; `--yes` skips the question
  (scripts), `--demo` previews for free, `--local-only` never downloads.
- The `-o` extension picks the format: `.mp4` bakes the video (re-encode). `.xml` is a
  timeline for Premiere, Resolve or Final Cut 7, to edit it later. `.edl` is a cut list for
  mpv; it needs your own local VODs and skips videos without one.
- **To edit a compilation later**, write a timeline: `vodlore super --list soup.json -o
  soup.xml`. Beside `soup.xml` comes a folder `soup clips` with one video for each moment,
  `01 Fish market.mp4`. Import `soup.xml` in the editor: the moments stand one after another,
  picture and sound, and each can be made up to five seconds longer at both ends. Keep the
  file and the folder together. A stream that you have as a whole on the disk is used as it is.
  If the editor asks where the files are, show it the folder once.
- **Your team can cut and order.** Who logged in as one of the team finds "Cut and order" above
  the list on Moments. The moments become a row of pictures: pull one to another place, pull
  the two ends of the bar below the video, or press a word, and the piece begins or ends
  there. An end stays at the second where you let it go. "Cut in two", "Take out", three
  orders, and "Undo" for each step. With the keys: Space plays, the arrows move the chosen
  end by a second, Q and W set the start and the end to where the video stands, Delete takes
  the piece out. "Save as a file" gives the file for `vodlore super --list`. Other visitors
  do not see the button; their list has up, down and a length.
- **Somebody else cuts the video?** `help.html#cutters` on your site tells them the way: they
  collect moments, put them in order, press "Save as a file" and send you the file. You make
  `soup.xml` of it and give them that file and its folder.
- Videos removed from YouTube with no local file are skipped with a warning
  (nothing left to download); heed the "not indexed yet" / "sub file changed"
  warnings — run `vodlore index` and re-try to cut from current subtitles.
- Rate limits behave like `fetch`: a clip YouTube refuses (429) is counted and
  the run goes on; `[ytdlp] halt_after_consecutive_rate_limits` refusals in a
  row (default 3) halt it. A run with any refused clip renders nothing and says
  so: run the same command again later, and the clips it did fetch are cached.
- While a clip downloads, its line shows the seconds done of its window and
  the bytes so far (`1-35s 12/34s 1.2 MB`).
- **A list as one video**: `vodlore super --list soup.json -o soup.mp4` takes the file that
  "Save as a file" on the Moments page writes, yours or a visitor's. The moments come in the
  order of the list, each as long as the list says; `--pre` and `--post` add room around
  them. Minutes that the site hides are left out, and the run says which.
- Every downloaded clip is checked against its window: one more than half a
  second off would cut the wrong words, so it is skipped, renamed
  `….rejected` in `data/clips/` and downloaded again on the next run.

### `vodlore check`

The doctor. Validates `vodlore.toml`, `data/overrides.toml`, database integrity,
data directories, external tools (yt-dlp, ffmpeg), and whether another command runs. `ok` lines
are fine, `WARN` is informational, `FAIL` names the file and the fix. Exit code
is the number of failures — cron-friendly. It also names every video your collections
list and the archive does not have, with the likely reason.

### `vodlore update`

Everything in one shot: discover → apply overrides + collection tomls → fetch
(`--limit N` budget) → index → export (skipped when nothing changed). This is
the cron target:

```
# crontab: every 6 hours, fetch at most 200 videos per tick
0 */6 * * *  cd /home/me/archives/streamer && vodlore update --limit 200
```

With systemd a morning on which the computer was off is made up for. Two files in
`~/.config/systemd/user/`, then `systemctl --user enable --now vodlore-daily.timer`:

```
# vodlore-daily.timer
[Timer]
OnCalendar=*-*-* 07:00:00
Persistent=true
[Install]
WantedBy=timers.target

# vodlore-daily.service; the second line, your upload, runs only when the first went well
[Service]
Type=oneshot
ExecStart=/usr/bin/vodlore -C /home/me/archives/streamer update
ExecStart=/home/me/bin/upload-site
```

What you saved on the desk goes out with it, finished or not.

**An older version never writes over newer pages.** `archive.db.made-by` says which version wrote
the site. `export`, `update` and the desk stop when they are older than that, before they fetch or
write anything. Install the newer version and run them again. To go back on purpose, delete that
file.

A rate-limit halt exits nonzero mid-run and loses nothing — the next tick
resumes exactly where it stopped. During the first big load this cron IS the
backfill; at steady state it absorbs one new video a day and republishes the
site data automatically.

### `vodlore export`

Emits the static site into `site/` inside the archive: the page shell
(html/js/css packaged with vodlore) plus `site/data/` (all the JSON the pages
read). Incremental — only artifacts affected since the last export are
rewritten, and stale files are deleted. Flags:

- `--dry-run` — list exactly what would be written/deleted, write nothing.
  Trust-builder before the first real export.
- `--full` — regenerate everything and compare every file with what is on disk.
  A normal export trusts its own record of what it wrote; use `--full` after
  files under `site/data/` were edited, damaged or restored from elsewhere.
- `--gzip` (or `[export] gzip = true`) — write `.gz` siblings for nginx
  `gzip_static`. Static hosts that compress on the fly don't need this.

What to expect: a first export of 1968 videos (54 million words) took about four
minutes, 0.8 GB of memory, and wrote 217,000 files (2.4 GB, map tiles not
counted). One new stream takes about two minutes, an export with nothing new
about three seconds. Words on the stopword list ("the", "and", …)
get no page of their own; change the list (`[parse] stopwords`) and the next
export adds or removes the affected words by itself.

`site/extra/` is yours (recap images, custom assets) — export never touches it.

**Deploy** = copy `site/` to any static host: `rsync -a site/
host:/var/www/archive/`. First deploy of a big archive is many small files —
`tar` it across once, rsync incrementally after. The copy never deletes on the
host: files a later export removed from `site/` stay there until you remove
them. To list them by name, compare the two trees:

```
ssh host 'cd /var/www/archive && find . -type f' | sort > /tmp/remote.txt
(cd site && find . -type f) | sort > /tmp/local.txt
comm -23 /tmp/remote.txt /tmp/local.txt
```

Look at the list before deleting anything there: a file you put on the host
yourself shows up in it too. Host limits: ~200 k files at
full scale is fine on your own nginx; Cloudflare Pages caps deploys at 20 k
files (incompatible for now); GitHub Pages caps repo size ~1 GB.

### A private link

The site works in any folder of a server and behind a password, so a few people can see it
before it is public. With nginx, one password file only for them, and the site in a folder
of its own:

```nginx
location /streams/ {
    alias /srv/streams/;
    auth_basic           "streams";
    auth_basic_user_file /etc/nginx/htpasswd-streams;
    gzip on;
    gzip_types application/json text/javascript application/javascript text/css image/svg+xml;
    add_header Cache-Control "no-cache" always;
    add_header X-Robots-Tag "noindex" always;
    add_header Referrer-Policy "strict-origin-when-cross-origin" always;
    add_header Content-Security-Policy "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; worker-src blob:; frame-src https://www.youtube-nocookie.com; frame-ancestors 'none'; base-uri 'none'; form-action 'none'" always;
}
```

- **Both names for scripts** in `gzip_types`: newer versions of nginx call them `text/javascript`,
  older ones the other name, and a name that is not in the list goes out unpacked.
- **`no-cache`** means "ask whether it is still the same". Without it a visitor's browser mixes
  old and new data after an upload.
- **A limit on requests** (`limit_req`) has to let 200 through at once: one search for a sentence
  asks for about 70 small files, and a globe that is turned goes on asking.
- **Only `site/` goes to the server.** The archive's folder holds the cookies, the routes with
  every hotel, and `private.toml`; none of that is in `site/`.
- The password goes to them on another way than the link. Everybody who has both sees
  everything on the site, and can copy it.

**A page for the people who get the link** says what the site is, what it never does and what
is not good yet, in English and Korean, with pictures of your own site:

```sh
uv run python -I scripts/team_page.py /path/to/archive --name NAME --contact "NAME on Discord"
```

The next time it needs neither name: it takes those of the page that is there. It runs
`index` and `export` first and writes `site/extra/team/`; send them the address
`/extra/team/index.html`. Its pictures show the site of that day, with every word and place on
it. So an export that changes anything **removes these pictures** and names them: remove them on
the server too, and run the script again when you want new ones. The text stays.

### An open link

Without the password everybody who has the link reads the site. **It can not be taken back:** what
was open once may have been copied. Before you open it:

- **Private places.** Enter homes and the places of family and friends on the desk, page "Map",
  "Private place". The site protects no place that nobody named, apart from nights and hotels.
- **"Don't clip this".** The desk lists the minutes in which somebody asks to keep something out,
  page "Start", "After that". `vodlore takeout suggest | tail -1` says how many are still on the site.
- **The page for the team** was written for them, not for everybody. Move `site/extra/team` out of
  the archive and delete it on the server.
- **How soon a route shows:** `place_delay_days = 14` under `[site]` lets two weeks pass.

A login also held back the crowd. Its place takes a limit on the data files that are under way at
once, tried with nginx 1.30:

```nginx
# in "http": data files are counted, for everybody together and for each address
map $uri $data_all { default ""; "~/data/.*\.(json|geojson|pmtiles)$" all; }
map $uri $data_one { default ""; "~/data/.*\.(json|geojson|pmtiles)$" $binary_remote_addr; }
limit_conn_zone $data_all zone=everybody:1m;
limit_conn_zone $data_one zone=one:10m;

location /streams/ {
    alias /srv/streams/;
    limit_conn everybody 600;
    limit_conn one 60;
    limit_conn_status 429;
    add_header Cache-Control "no-cache" always;
    add_header X-Robots-Tag "noindex" always;
}
# a map is read in pieces; nobody may take a whole one
location ~ ^/streams/(?<map>.*\.pmtiles)$ {
    alias /srv/streams/$map;
    if ($http_range !~ "^bytes=\d+-\d+$") { return 403; }
    limit_conn everybody 600;
    limit_conn one 60;
    limit_conn_status 429;
    add_header Cache-Control "public, max-age=86400" always;
    add_header X-Robots-Tag "noindex" always;
}
```

- **600 for everybody** is about 100 people who load in the same moment: a page asks for 6 files at
  a time. Who comes too late gets a 429, and the page says so, waits and asks again by itself.
  Pages, scripts and pictures are never counted, so the page always opens.
- **60 for one address** keeps one program from taking all places. A school or a mobile network is
  one address, too; its people wait in the queue sooner.
- **`(?<map>...)` and not `$1`:** the `if` below it has a pattern of its own and empties `$1`.
- The policy and the other headers of the private link belong in both locations, since an
  `add_header` in one drops those from outside.
- `noindex` keeps the site out of search engines that ask. A `robots.txt` at the top of the host
  with `Disallow: /streams/data/` spares you their traffic. Do not name the whole folder there: a
  robot has to read a page to see the `noindex`.
It refuses when a protection is off that the page promises. Read it before you send it: the
sentences speak for you.

### `vodlore serve`

Local preview of `site/` at `http://localhost:8000` (`--port` to change).
Only this computer can open it. `vodlore serve --lan` lets phones and other computers
in your network open it too, at this computer's address, for as long as it runs.
When it says that a port of `::1` is taken, another program answers at that number: use
another one with `--port`.
Without `--lan` it answers only to `localhost` and `127.0.0.1`; another name for this
computer gets "not a name of this server".
The pages fetch data over HTTP and never work from a `file://` open.

## Streams that YouTube does not have

A channel on YouTube is seldom everything. The first years may be missing, and the stream of last
night is not there yet. The site can have such streams, too: they stand in the list, in the
calendar, in the years and in the hours. Where nobody kept a video, the line says "no video".
They are in no game, no playlist and no "Random moment", because there is nothing to play.

### The newest stream, before YouTube has it

Write the names of the channels into `vodlore.toml`, as they stand in their addresses:

```toml
[recordings]
twitch = "mara"       # https://www.twitch.tv/mara
kick = "mara"         # https://kick.com/mara
```

From then on `vodlore fetch` and `vodlore update` also ask the public list of each, without a
login. A stream that is over and that nobody knows comes onto the site with its links, after the
next `index`, `export` and upload. It has no country and no town until you say them under "Check"
in `vodlore admin`.

- **When the video comes to YouTube,** `vodlore discover` knows it by its day and its title. The
  stream keeps its place, and what you wrote about it stays.
- **Every other stream gets the links, too.** On Twitch a link opens the same second, as long as
  the video was not cut. Kick opens at the beginning, and "Kick (subscribers)" says who may see it.
- **Twitch deletes recordings after some weeks.** A recording that two lists in a row do not have
  loses its link.
- **The words** come from Twitch, too: `vodlore listen` hears such a stream the same day (see
  "Words for streams without captions"). They go when YouTube has captions, or at once when the
  video on YouTube was cut. Until then, what the streamer cuts out can be found by its words; the
  minutes about hotels are hidden as everywhere.

### What VODFrogs knows (`vodlore compare`)

[VODFrogs](https://vodfrogs.com) keeps for some streamers a list of all streams with their day,
length, country and town, written by the people who use it.

```
vodlore compare mara           # load the list and say in numbers what is missing here
vodlore compare --write        # fill it, as one change
```

`mara` is the last part of the streamer's page there. The list is loaded once and kept in
`data/others/`; without a name, `compare` reads the one that is kept.

- **Only what is missing is filled:** streams without a video, countries, towns. What you have is
  never changed. "Undo" on the first page of `vodlore admin` takes all of it back.
- **Where the two differ,** nothing happens. `vodlore admin`, "Check", asks for each such stream:
  "Osaka or Sapporo?". Yours, theirs, or something else is one press.
- **A town from there does not show what was said about hotels.** Only a town that you called right
  does: "Check", "Towns nobody checked".
- **A stream without a video does not decide which country was first** until you called its country
  right: "Check", "Streams without a video".
- **The footer of the site names VODFrogs** as long as something from there is on it.
- **To take one such stream off,** delete its block in `data/diary/streams.toml`. A later `compare`
  leaves it off; `--again` brings it back.

## The site's pages

**Streams** (the first page) begins with what a new visitor needs: the name of the site (`title` under
`[site]`) and its address, so that whoever shows the page says the right one; what the site is, one
field, and the visited countries on a small map that opens the large one. **The field** finds titles and
chapters while somebody types, and says how often a single word was said. **Enter** or
**Show every place** opens the Words page with all of them. The three moments are those with
`start = true`; where there are fewer, others are drawn by chance at each visit. The three texts beside "Try" come
from the archive itself; `not_said_most` under `[site]` keeps a word out of them, and a word about
hotels is never among them.

Beside the list stand the doors, each a picture that leads somewhere: the newest year, the
newest trip, the country game, and pages of your own that have a picture (see "A link of your
own"). The archive fills the first three by itself. With a goal for the countries, the small
map says how far it is. The three moments for somebody new stand below the doors.

A long stream is often two or three videos. Then the page says both numbers: "8 streams since 2023,
in 9 parts", and above the list how many parts have no video.

The list has every video, the newest first, and the newest one plays with one press. The buttons
above it give another order (see "The order of a list").

The field above it takes names of every kind and any text; the next part is about it.

Each square of the calendar is one
week; the stronger its colour, the more hours were streamed that week, compared with this
archive's other weeks. Click a square to see only that week, click it again to undo. With
the keyboard, Tab reaches the calendar and the arrow keys move inside it. Chapters that
match the field are listed under their stream, each with its time. Every stream shows its
small picture (see `vodlore pictures`) and its length; **12 chapters** opens them below it.
A title is shown without its date and its "[ Part 2 ]", because both stand under it; the
field still finds the whole title as YouTube has it. On a phone **Start here**, **Calendar**
and **Trips** jump further down, **Filters** opens the rest.

**The search field** is the same on the first page and on Words. It takes everything: a streamer, a
country, a town, a trip, a year, a language, and any text. Type the first letters of a name and press
it below the field. It stays in the field, only its streams are left, and the next one can be added.

| In the field | What it finds |
|---|---|
| **Mara** | the streams with Mara, also under the other names that you wrote down for them |
| **Mara** **Nils** | the streams in which both are there |
| **Mara** **Japan** | the streams with Mara in Japan |
| **Japan** **2025** | the streams in Japan in 2025 |
| **Japan** `ferry` | while you type: these streams, with "ferry" in the title or a chapter; with Enter: every time that "ferry" was said in them |
| `our ferry` | the two words, one after the other |
| `boat\|ferry` | one or the other, on Words |
| `@` | all streamers; `@ma` those with "ma" |

- Two streamers mean that both are there. A second country, town, trip, year or language takes the
  place of the first. A week of the calendar counts as a year.
- The number beside a name says how many streams would be left. A name with 0 can not be pressed.
- The × takes one name off, Backspace in the empty field the last one, **Clear filters** all of them.
- A press on the empty field shows the kinds: **Streamer**, **Country**, **Town**, **Trip**, **Year**,
  **Language**. On a phone **Filters** does. Each opens its own names,
  the most frequent first, and the years from the newest.
- With the keyboard the down arrow goes to the names, Enter takes one, Esc closes them. Enter in the
  field itself always searches what was said, and the names go along to Words.
- The address keeps the names, so it can be sent to somebody.
- There is no "without" and no "one of these two streamers".

Streamers are there once you wrote down who else is in the streams (see "Who else is in a stream"),
countries and towns once they are known (see "Countries"), languages when there is more than one. Your
visitors find the same in `help.html#how-search`, with examples out of your archive.

**The bottom of every page** has all pages of this archive in groups, your own links, your
footer and whom to tell. The map and the country game have none, because the globe fills the
screen.

**How this site works** (`help.html`, linked there) is the manual for everybody else. It has five
parts: for viewers, for moderators, for the streamer, for whoever cuts videos, and for whoever
runs the site. Each part has an address, so you can send somebody `help.html#moderators` or
`help.html#cutters`. You write nothing for it. The examples come from the archive, and what is
switched off or not there is left out: the part for moderators is there only with `send = true`.
The pictures in it show a made-up streamer.

**Ideas** (`ideas.html`, in the top bar with `ideas = true` under `[features]`) says what the site can
do today, what could be next, and takes ideas for the site itself. See "Ideas for the site".

**What's new** (`news.html`, linked there once it has an entry) says what changed and answers
what people asked. You write both in `vodlore admin`, page "Feedback": see "Answers, and what
changed".

**English and Korean.** The site speaks the language of the visitor's browser; the button at
the top right names the other one. Titles and what was said stay as they are. The Korean was
written by a program: let somebody who speaks it read the pages once. A sentence is corrected
in `site/lang/ko.json` of the program's folder, on the right side of its line; the next export
takes it along. For another language, put a file with the same lines beside it and name it at
the top of `site/say.js`; the tests name every line that is missing.

**Trips**, beside the list, has a button and a line on a small map for each trip. Press
either to see only that trip's streams, press again to undo. Its weeks have an edge in the
calendar. The coloured **Island loop, day 6** in a stream's line opens that day on the
trip's page.

**Words** finds what was said: a word, a phrase, or `one|other` for either. It
shows how often it was said per year and the moments, newest first or in another order; the time is
a link to the page of that stream at that second. A sentence is found wherever it was said, with the same
count as `vodlore search`. When its words are all frequent, the newest years come first and
a button looks in the older ones; until then the line above says from which year on it
counted. A very common word alone ("the", "and") has no index; use `vodlore search` for it.
A sentence of only such words ("it is what it is") is looked for in 20 streams at a time,
newest first, each press 20 more.

**The order of a list.** Three buttons above the words and above the streams, and four beside the
globe, say what comes first. Press the one that is on once more and the order turns around.

| List | Orders |
|---|---|
| Words | newest first, east to west, most said first |
| Streams | newest first, east to west, longest first |
| Countries | most streams, east to west, last visited, A to Z |

**East to west** begins in the Pacific, where the day begins, and has a heading with a number
for each country. A press opens it; inside, the towns go from east to west, too. A stream whose
country nobody has written down stands at the end, so the countries and towns you confirm
(`vodlore places`, "Check" on the desk) are what makes this order good. **Most said first** has a heading for each stream. On a phone the buttons
of the streams are behind **Filters**. The address keeps the order, so a link shows the same list.

With an empty search field the page shows three examples to press, **Said most** and the
words you confirmed for each trip. A word is under **Said most** when at least one stream in
20 says it, but not half of them: what everybody says all the time is no news. With fewer
than 20 streams there are no such limits. The spelling is the one of the newest 40 streams.
What YouTube writes in brackets, like `[Music]`, is not in the list, because nobody said it;
it can still be searched, and "words said" on the page Years counts it. The first name of
somebody who often comes along can be in the list. To keep a word out of it, and out of the
examples:

```toml
[site]
not_said_most = ["alex"]
```

It can still be searched. To remove a word from the site altogether, use `blocked_words`.

Your own examples take the place of those from the archive, one of each kind: a word, words in
a row, and one or the other with a `|` between them. Each needs a stream that says it.

```toml
[site]
try = ["ferry", "your mom", "goat|ferry"]
```

**Play them one after another**, above the results, plays the newest 50 of them, eight seconds
each, from three seconds before the word. The line that plays is marked in the list. Choose a
year or a trip first to hear only those. **To keep some of them**, put a tick at their lines and
press **Keep these**: they go into the visitor's own list on the Moments page, each named by what
was said. On a phone the
lines come first; **Per year** and **On the route** lead down to the two boxes, and **Filters**
shows the names to choose from.

**On the route**, beside the results, shows where on a trip the word was said. A dot is
placed by the time, between the places known for that stream, so a long stop can shift
it; press a dot or its line for the moments. Words from streams whose way is not known
are counted below the map. For a common word, press the button to load the dots.
**On the big map** opens the page Map with the same word. The bars beside the results count the
years; press one for that year alone, press it again for all.

**Map** appears once a country is known or a trip has a route (see "Trips on the map"). It
opens with the countries (see "Countries"); **Trips** at the upper left shows all trips on
one globe. Click one there or in the list to open it. Its line, the start of each
day, blue dots (a moment with a video) and hollow dots (a place without one) are on
the map; the list on it has every day. On a phone the list is a sheet at the lower edge:
press it or pull it up. A **time** opens the page of the stream there, a
**name** shows the place on the map, and **Day 3** zooms to that day. In a dot's
popup, **Words said here** shows what was said around that moment. The globe button
zooms all the way out.

**A word on this trip**, the field in the list, shows where on the trip a word was
said: from far away as a glow along the line, closer as dots. A press on a dot lists its
moments. The bars say how often it was said on each day, and a press on one goes to that
day. `one|other` finds either. The address keeps the word, so it can be shared. An empty
field takes it away.

**Trips** opens with all of them, the newest first: a picture, the days, the countries and a
small drawing of the route. The buttons with the years narrow it down. Press one: the page
tells hours live, streams, kilometres and words, and has an arrow to the trip before and
after. Below is **a picture for each day**. Press a day to see what happened: the chapters
of each part with their times, the kilometres, and that day bright on the route. `<` and `>`
go to the next day with a stream; "Its streams in the list" leads to the Streams page. The
page opens on the first day, and each day has its own address to share. Chapters that never
come up by chance (see `never_random`) are not in this list. A word leads to where it was
said. A trip of more than 62 days shows months. If none of your collections is a trip, the
tab is called **Series**; without collections there is no tab. What you can add to the page
is in "What a trip's page tells".

**Years** opens with all of them as pictures, and below them the numbers of the whole
archive (see "The numbers of everything"). **One year on one page** opens with a press on
its picture, or from the Streams page (choose a year, then "2024 on one page"). The row on
top leads to the other years. It begins with the best of the year: up to five of your chosen
moments, those with `start = true` first and then the newest. Then come the countries in the
order of the visits, every day as a square, the twelve months with two lines each, and the
records. A month without a chosen moment names its longest streams. **Show it** makes it a
show for a stream or a television: one thing at a time, over the whole screen. **Save as a
picture** makes one picture of the year to post in a chat: numbers, countries and six
photos, no title, and nothing of a stream whose places still wait. Your browser draws it and
saves it with your downloads; nothing is sent. See "The page of a year".

**The page of a stream** opens with every title and every time. The video plays there, and
everything that was said stands beside it and runs along. Press a line and the video goes
there; the field above the lines looks in this stream only. When you scroll, the lines stay
where you put them until you press **Back to where it plays**. Below the video are the day,
the country, the towns, the trip, chosen moments, pictures and chapters, and **Open on
YouTube**. On a phone the video stays on top, and you choose between **Subtitles**,
**Chapters** and **About**. What you hid or what still waits is not in the lines, and the
page does not say that something is missing.

A pressed line has a pencil, **Suggest a change**. A line that your team corrected says what
the captions had, with **Put it back**, which fills the same form with the old words. Your
own corrections are never told there, and neither are words that somebody took out: a name
could be among them.

**Play here**, the small triangle beside a time, plays that moment in a player at the
lower right of the page. A time itself opens the page of the stream. YouTube is asked
for nothing until a visitor presses the button; then it sees their visit, and the player
says so. The button with two corners makes it bigger, over the page, for that moment; the
next one opens small again. Escape or the cross closes it. To leave **Play here** out:

```toml
[features]
play_here = false
```

Open the preview as `http://localhost:8000`, never as `127.0.0.1`: YouTube may refuse to
play on a page whose address is a number.

**The card of a moment** plays when its picture is pressed. Its two small signs are **Keep**, a
ribbon, and **Copy**, two sheets of paper: that takes its title and the link with its second.
Pasted into Discord, the link plays there from that second.

**Keep** puts a moment into the visitor's own list: on the Moments page, in the player and in
the random moment. The list stands on top of the Moments page. It has a name, an order and a
length for each moment; **Play all** plays one after another; **Copy the link** gives an address
that carries the whole list; **Save as a file** writes it down. It lives in the visitor's
browser and is sent to nobody, you neither. `my_list = false` under `[features]` removes it.

**On this day**: the first page names up to four streams of today's day and month, one of each
other year. `on_this_day = false` under `[features]` removes the line.

**Which country is this?** is a game: ten pictures of streams a day, the same for everybody.
Tap on the globe where each one was, zoom in for a small country, then **This is my answer**.
A press on the large picture shows it across the whole window; Esc or another press closes it,
and the arrow keys go to the others of that question. On a phone every picture opens like that.
With the keyboard the arrow keys turn the globe, Enter sets the pin in the middle and Enter
again answers. A browser that cannot draw the globe has a flat map, and so has a site without
the satellite picture. In the country it is 100 points, outside it fewer with the distance
to its border: about 95 at 100 km, 60 at 1,000 km.
At the end each of the ten pictures has the title of its stream, the day, the town and the
trip, where they are known. **Copy the result** gives a few lines for a chat, without the
answers: the points of each one with a sign that goes with the number, and their sum. New ones
come at midnight UTC, for everybody at once: a countdown under the result and on the first page
says how long that is, and which hour it is where you are.
**Now the exact place** under the result opens the second game of the day, "Where exactly was
this?": ten other pictures, and the kilometres to the place count. Up to 25 km away it is 100
points, about 85 at 100 km and 25 at 1,000 km, so zoom in before you tap. It is there for who has
answered the ten countries of the day in that browser; a shared link to it opens the countries
first. On a phone the pictures get small when you touch the globe, and a press on one shows it
large again. Two fingers zoom the globe. The second game takes streams with a route, and
those with exactly one town that somebody here said: a town that only the other list named
counts after you confirmed it. It is there as soon as twenty streams or more can be asked.

The first page leads to the game, as soon as ten streams with a picture have a country and there
are four countries. A stream whose place still waits is never asked. An export draws 30 days
ahead and never changes a day it has drawn. The answers stand in a file of the site: who
looks there spoils their own game.
`guess = false` under `[features]` removes it.

### The pictures of the game

The game asks with two or three pictures of the places in a stream, those that `vodlore
pictures` cut from it. A stream with fewer is not asked, as long as others are enough.
Nobody has to look at them before. Who wants to opens the page **Game** of `vodlore admin`:
it shows the pictures of the days ahead, five days at a time, those of both games.

- **Not in the game** is for a picture on which the name of the country can be read, or that
  is too easy. It stays on the page of its country.
- **Off the site** is for one that nobody should see, for example with the face of a child.

The next best picture of the stream comes in its place, or another stream. What you took out
stands at the bottom, with **Put it back**. It counts after "Put them on the site" and the
upload. The lines are in `data/diary/game.toml`, and can be written by hand:

```toml
[[picture]]
video = "dQw4w9WgXcQ"
t = "1:02:40"
off = "game"            # or "site"
```

The address bar always holds the current search and filters (`?q=`, `y=`, `c=`, `l=`, `p=`
for a country, `t=` for a town, `who=` for a streamer, once for each, `w=` for a week, `d=` for
a trip's day: its number on the map, its date on the trip's page), so a link to a result can be
shared. A text in the field of the first page is not part of it.
A link to a video always opens a new tab.

### Title, footer and colours

All branding comes from `vodlore.toml`; the next `vodlore export` applies it.
`vodlore setup` asks for both names, bottom line and accent with a preview; the rest is written
by hand.

```toml
[site]
title = "My Streamer Archive"                 # the name of the page
streamer = "Mara"                             # whose streams these are
streamer_page = "https://example.org/mara"    # a page of their own
footer = "Hello from the team"
made_by = "Sam"          # a site made by a fan: whom to tell when something should go

[site.colors]            # both themes
accent = "#e0a030"

[site.colors.light]      # only the light theme (there is also: dark)
accent = "#8a5a00"
```

`streamer` is the name in the first sentence of the site: "Every stream of Mara, and every word
said in them". With `streamer_page` the name leads there, in a new tab. Without `streamer` the
sentence names nobody. The feed of new streams calls the streamer its author.

`made_by` writes "Unofficial, made by a fan. Should something go away? Tell Sam." at the bottom of
every page, in English or Korean like the page. Use it when the streamer did not ask for the
site: people see that it is not official, and somebody who is in a stream knows whom to ask.
Leave it out for a site of the streamer's own. With `feedback = true` (see "Feedback") there is a button
behind it, **Say what should go**. Who opens a page without JavaScript reads the line, too, and a link
to your site says it below the name of the streamer, where a chat shows what is behind a link.

**What it is made with.** The site never names vodlore by itself. If you want to say it, or to name
another program of yours, write

```toml
[site.made_with]
name = "a program"
zabagit = "https://git.example.org/program/"
github = "https://github.com/example/program"
```

The bottom of every page then says "Made with a program", and behind it stands the sign of each
place that has the code, GitHub before zabagit. One place is enough, and the name alone works,
too.

**Another page first.** The site opens with its streams. With

```toml
[site]
first_page = "globe"
```

whoever opens the address of the site gets the globe with the countries. The tab **Streams** and
every link that was shared before work as they did. Without a country in the archive the setting
does nothing.

**A link of your own.** Put your files into `site/extra/`, which an export leaves alone, and
name them at the end of `vodlore.toml`:

```toml
[[site.links]]
title = "My guide"
href = "extra/guide/index.html"    # a path inside the site, or an https:// address
```

It stands at the bottom of every page after the next export, under "This site". With a picture
it is a door on the first page instead, beside the year and the newest trip, and the bottom
has it under "To play":

```toml
[[site.links]]
title = "My guide"
href = "extra/guide/index.html"
picture = "extra/guide/card.jpg"   # 16:9, at least 640 pixels wide, .jpg, .png or .webp
text = "all about the bike"        # one line below it; may be left out
```

To change the picture, put another file in its place. Write one such block for each link;
take the block out, and the link is gone.

The pages are dark, or light when the viewer's system asks for it; the round button in the
toolbar overrides that. The tab's icon has the accent colour, also on the home screen of a
phone. A shared link shows the site's name and one sentence about the page; put a picture of
yours into `site/extra/`, 1200 pixels wide and 630 high, and
its whole public address under `[site]` as `preview = "https://..."`, and the link shows
that too. With the address of the site itself, `address = "https://example.org/archive/"`,
the export also writes `feed.xml`: the 30 newest streams for a feed reader, title, date and
link, nothing else. A reader keeps what it once loaded. A colour is written as `#rgb` or `#rrggbb`. A name that does not exist, or any
other value, stops the export with a message, and `vodlore check` reports it too. The
names:

| Name | Used for |
|------|----------|
| `bg`, `panel`, `field` | the page, boxes and rows on it, inputs and buttons |
| `fg`, `muted`, `line` | text, secondary text, borders |
| `accent` | links, the current page, an active filter, the focus outline |
| `trip` | trips: the route, a trip's weeks, the bar of a challenge |
| `good`, `bad` | the sign of a challenge that is done, or failed |
| `mark`, `mark-fg` | the searched word: background and text |
| `cal-0` to `cal-4` | calendar squares, from no stream to the most hours |

## Collections — organizing trips and tags

Membership is YOUR call, in plain files: `data/collections/<slug>.toml`, one
file per collection, re-read by every `update`/`index`/`export` run. YouTube
playlists are messy (wrong order, missing parts, stray videos) — so vodlore
only ever writes *suggestions*; you curate.

```toml
title = "River 2025"
kind = "trip"          # or "tag"; trips can carry GPS routes later
# color = "#4ea1ff"
# sync = false         # stop seed re-runs from appending suggestions

[[videos]]
youtube_id = "dQw4w9WgXcQ"
day = 1
[[videos]]
youtube_id = "xxxxxxxxxxx"
day = 2
part = 1               # multi-video days: part 1, 2, …
```

Rules (same safety model as overrides.toml): a broken file is skipped loudly
as a whole and its collection keeps its previous state — you cannot break the
archive; deleting a file removes its collection on the next run; day gaps are
fine (rest days exist); an id that isn't in the archive yet just waits.

**Seeding** — three ways to get a starter file, all suggestions-only:

```
vodlore collection seed river-2025 --playlist "https://www.youtube.com/playlist?list=…"
vodlore collection seed korea2024   --date-range 2024-03-01..2024-03-21
vodlore collection seed cooking     --title-match "cook"      # accent-insensitive
```

The starter comes ordered with suggested `day` numbers (consecutive stream
dates; parts on multi-video days) and a title comment per entry — prune in
your editor with YouTube open in the other window. Re-running the same seed =
**sync**: new ids are appended as commented-out suggestions; your curated
entries and comments are never touched. Playlist entries that are
`[Private video]`/`[Deleted video]` are skipped with a note; a collab VOD from
another channel is skipped unless you pass `--adopt` (which adds it as a
normal row).

**External tools** can propose memberships: `vodlore suggestions import
file.jsonl` (rows `{"youtube_id": …, "collection": …, "confidence": …,
"note": …}`) appends commented suggestions to the matching tomls; re-imports
never duplicate.

### Trips that nobody marked

Every `index` looks for trips by itself: streams in a row whose titles count days or parts ("Day 3", "Part 2"), or that
were all in countries away from home. What you marked in `data/collections/` always goes first. On the page "Trips" your
own trips and the found ones that somebody confirmed stand on top with their pictures. All others are in the calendar
below them, which is folded: a press on a year opens the list of its trips. The page of a found trip says that the
program found it.

- **On the desk:** "Streams", and choose it on top. Its name and its first and last day can be changed there. "It is
  right" keeps it, "It is no trip" takes it off the site.
- **Visitors** who may suggest changes see "Is that right?" on its page. From somebody you trust it counts at once, from
  others it waits for your yes. This needs `suggest_changes` or `send`.
- **By hand:** `data/diary/found.toml` holds the answers, one block each. Delete a block, and the program decides again.
- **None of them:** `found_trips = false` below `[site]` in `vodlore.toml`.

A trip that is right but needs days, parts or a route becomes one of your own: tick its streams and put them into "a
new trip".

### Sorting streams on the desk

`vodlore admin`, then "Streams". It opens with the new streams that are in no trip. Tick
them, choose a trip under "Put into", or "a new trip" with its name, and press "Put them
there". Days and parts are numbered by date, the way the trip counts so far; days that are
there keep their numbers, because the route on the map is told by day. Choose a trip on top
to see its streams, and to take some out.

A press on a stream opens its page:

- **About this stream**: its title, the day it was streamed, its day and part in each trip,
  and "keep it off the site".
- **Chapters**: correct a name or a time, remove one, add one. "A chapter begins here"
  takes the second from the player. Your list then stands in the place of YouTube's, also
  when `fetch` reads the stream again, and lies in `data/chapters/<id>.toml`. "Take
  YouTube's again" goes back.
- **Moments**: "This is a moment" while the player runs, a name, and "Set the moment".
- **Travelled by**: the flights and rides that the map shows from this stream. Say how it really was, or press "No ride".

Everything can also be written by hand, in the files that this manual describes.

## Trips on the map - routes, places and moments

A trip collection (`kind = "trip"`) can carry geo: the route of each day, named
places, and moments that tie a place to a video at a time. Like collections, it
lives in plain files, `data/geo/<slug>/`, re-read by every `update`, `index` and
`export`. The export writes each trip's routes, places and moments into
`site/data/geo/<slug>/`, and `update` exports after a route edit even when no video
changed. The site's Map page shows them.

Places get their videos by themselves where they can: a moment from your CSV wins; a
place named `Day 3` opens day 3's first video at its start; a place named like a chapter
of one of the trip's videos opens that chapter. Other places are drawn without a video.

```
vodlore geo import river-2025 day1.gpx day2.gpx places.kml anchors.csv
```

`geo import` checks the files together with what the trip already has and copies
them in; if one fails, nothing is copied and the message names the file and the
spot. The collection file (`data/collections/<slug>.toml`, `kind = "trip"`) must
exist first. Importing a file of the same name again replaces it: edit the route,
export it again, import it again.

What it reads:

- **GPX** (draw and edit routes at gpx.studio, or record them with GPSLogger):
  tracks and routes are the route lines, waypoints are places.
- **KML** (Google My Maps, "Export to KML"): lines and points; areas are ignored
  with a note.
- **GeoJSON** (`.geojson` or `.json`): lines and points.
- **Moments**, a CSV with the header `lat,lng,youtube_id,timestamp,label`; the time
  is `1:02:03`, `2:03` or seconds.
- **Track points**, a CSV with the header `youtube_id,t_seconds,lat,lng`: where the
  streamer was at a time of a video.

**A map that a fan made.** Fans mark the way of a stream on a Google map, with the link
and the time of the stream in each pin. On the desk: open "Map", then "A map that a fan
made", paste the link and press **Look at it**. You see the pins and which of them count
as beds. Then choose a trip, or give a new one a name, and press **Take it**. "Undo"
takes it back. Do the same again when the fan changed the map. The same with a command:

```
vodlore geo import river-2025 "https://www.google.com/maps/d/viewer?mid=..." --new "River 2025"
```

`--new` makes the trip from the streams that the pins name, each date a day; look at the file
it writes and change what is wrong. For a trip that is there already, leave it out. Several
links make one trip. A press on such a pin on the site plays its second. To take changes that
the fan made, run the same line without `--new`.

- Pins in mainland China are moved by about 500 m, because the maps there use a shifted grid.
  If they were right before, write `china_shift = false` into `days.toml`, at the top.
- Hotels are left out, see below. Look at the desk's page "Map" before you export.
- The site shows the places without a line between them and says that nobody recorded the way.
  Between two places it says how it went on, by plane or by train for example, see "The map,
  drawn by hand". Such a trip has no kilometres, except where you draw the way.
- Ask the person who made the map. It is their work, and their own map still shows the hotels.
  The site says "Places marked by a fan". If they want their name there, write
  `marked_by = "Their name"` into `data/collections/<trip>.toml`, above the first `[[videos]]`.

**Days.** Every route line needs a day. Name it with the day (`Day 3`, `DAY 3`,
`day3`; gpx.studio names a track after its file, so `day3.gpx` works), or say it in
`data/geo/<slug>/days.toml`:

```toml
[files]
"loop-east.gpx" = 3        # every line of this file is day 3
[lines]
"Ferry crossing" = 5       # one line, by its name
```

A line with no day stops the import and is named; it is never dropped quietly.

Rules: a broken file makes its whole trip keep its previous geo, with a warning;
removing a trip's folder removes its geo on the next run; a moment for a video
that is not in the archive yet waits for it; a latitude past 90 is reported as
"latitude and longitude swapped?" (CSV files are `lat,lng`, KML and GeoJSON store
`lng,lat`, and `geo import` reads each the right way round).

### Nights and private places

On a route one day ends where the next begins, so a map of a trip is a list of beds. The
site leaves them out by itself. Around each place where a day starts or ends lies a circle
of 1.4 to 2 km, its centre moved at random; the line ends up to 2 km before it. The
circles stay in `archive.db`: the same bed has the same circle in every export, so old
copies of the site tell nothing more. Also gone are points named "Day 5", hotels, camps
and "my room", and places in a circle that belong to the first or last half hour of a day.
An old temple beside the hotel stays.

A fan's map has no route that ends at a bed. There a place counts as a bed when its name says
so, or when two streams begin or end at it. That hides too much at times: a stream that is cut
in two in a park looks the same. A person decides, for a place of any trip: the desk's page
"Map" lists the beds that were found, and an open place has the buttons "Slept here" and "Not
a bed". They write into `data/geo/<trip>/by-hand.toml`:

```toml
[[place]]
of = "City park"          # the name and the position as the desk shows them
at = [48.1, 16.2]
bed = false               # nobody slept here; true: somebody did
```

Pins do not say how long a stay was, so such a trip shows as a whole, 14 days after its last
stream.

A day says how many km are drawn. A trip says its true length to the nearest 10 km, or from
fewer than five days only what is drawn: an exact number would say how much is hidden.

**Home, family, a friend:** write them into `data/private.toml`, one block each. Nothing at
all is shown there, on no day of any trip.

```toml
[[places]]
name = "home"         # for you; it is never written to the site
lat = 48.2
lng = 16.37
radius_km = 2         # from 0.2 to 50; 1 without this line
```

A town that you confirmed and that lies in such a place is on no page. The same goes for a town
with a blocked word in its name; the desk says so beside it.

An export stops while this file can not be read. Keep it out of a repository that others
see.

**Do not switch this off.** `hide_nights = false` under `[site]` draws every line to its
end. Whoever wants to find the streamer then has every hotel as a point, and sees which
one they come back to. Private places stay hidden even then. What no setting can hide:
what the video itself shows, and streams that are still on YouTube.

### The map, drawn by hand

`vodlore admin`, then "Streams", then "Map". The dark hatched circles are what no visitor sees.

- **A day without a line, or with a wrong one:** press "Draw" or "Change" beside the day
  and press along the way. Drag a point to move it, press on the line to put one between,
  Backspace takes the last one back, Enter saves. Without a mouse, type positions the way
  every map program copies them: `50.3569, 7.5890`. The page then says how many kilometres
  of the day visitors see.
- **A place:** press its dot, or find it by its name on the right. Move it, rename it,
  hide it. Moments of the streams that stand there go with it.
- **A private place:** a circle on every trip, on no page. It is written to
  `data/private.toml`.

**A trip without a recorded route** has a list of stops instead: the pins of a fan's map, or
the towns you confirmed. You have to draw nothing. Press a day to see its stops in their
order, and between them how it went on: plane, train, bus, car, scooter, bike, boat or on
foot. Most are known already, and the page says why, with the second to play.

- **Wrong, or nothing there:** "Change" shows the icons; press the right one. The same one again
  takes it away.
- **Draw it:** a line for this piece only, from one stop to the next, for a walk or a bike
  tour that people should see. Only drawn pieces have kilometres.
- **The stops of the day:** the arrows beside a stop move it up or down, the cross takes it out,
  "Add a stop" puts a new one in. "The stops as they were" gives back those of the program.
- "Fits between no two stops any more" stands at a piece whose stops are gone. Draw it again or
  press "Take it away"; visitors do not see it meanwhile.

Visitors see the places with the numbers of their days, the icons in the list of the day, and
a button for each place that moves the map there.

Your route files keep every byte. Drawn days go into `data/geo/<trip>/by-hand.geojson`,
places into `by-hand.toml` beside it; without these two files the map is the old one.

### Map tiles

The map's background comes from your own server, never from a tile service. It is
made of PMTiles files in `data/tiles/`:

- `world.pmtiles`: the whole globe, down to country and big-city detail (zoom 6).
- `<slug>.pmtiles`: one per trip, street detail (zoom 12) along the route and
  around every marked place.

`vodlore tiles` cuts them with the `pmtiles` tool (Arch package `pmtiles`) from a
Protomaps build of OpenStreetMap. Look first; it downloads nothing:

```sh
vodlore tiles trip-2025 --dry-run
# tiles: trip-2025.pmtiles: box 15.8203,47.8721,16.5234,48.3416, 15 cells at zoom 11 ...
# would run: pmtiles extract <SOURCE> data/tiles/trip-2025.pmtiles --region=...
```

Then cut, naming a build (the list is at https://maps.protomaps.com/builds/):

```sh
vodlore tiles trip-2025 --source https://build.protomaps.com/20261201.pmtiles
vodlore tiles --world --source https://build.protomaps.com/20261201.pmtiles
```

`pmtiles` fetches only the tiles inside the corridor, not the whole planet. The
corridor is a band of squares about 14 km wide along the route, plus one square of
margin all round; its outline is saved beside the tiles as
`<slug>.region.geojson`. A failed cut leaves the previous file as it was. Re-cut
after adding places far from the route, or after a new route file.

The corridor leaves out what the site hides: private places, and the ends of a day. **When you
name a private place after the cut**, or hid the nights only later, the outline of the old
corridor could show where that is. The same is true when you take a stretch out of a route.
So the export leaves out every file that covers more than the trip shows today, and says so:
cut it again, and delete the old one on your server, because an upload does not do that.

**The export checks the tiles before it writes anything.** Every marked place of a
trip must lie inside the trip's corridor, and the corridor must reach street zoom;
otherwise the export stops:

```
export: map tiles do not cover the trips (nothing written):
  trip-2025: 2 marked place(s) outside the corridor trip-2025.pmtiles: Lookout, Old mill
```

Fix it by cutting the corridor again, or move the corridor file out of
`data/tiles/` to publish that trip with the globe only. A trip with no corridor file
is published with the globe only, and the export says so.

The export places the tiles in `site/data/tiles/` as hard links: no second copy on
disk, and an unchanged file is not touched again. If `site/` is on another disk, the
export copies them instead, which costs their full size again. A file you remove
from `data/tiles/` is removed from `site/` by the next export. Tiles cut elsewhere
(for example by another map tool) work too; for those the check uses the area in
the file's header.

On the site each map has eight more letters in its name, such as
`trip-2025.3fa09c1e.pmtiles`. They come from its content, so a map that you cut again gets
a new name, and nobody's browser mixes pieces of the old one with the new one. Maps that
were on your site before keep their names until they change. The export says when a map got
a new name, and which old file you can take off the server: a day after the upload, for
people who have the page open, or at once when you hid a place since, because the shape of
the old map shows where it was. Upload the maps before `data/meta.json` and
`data/collections.json`, which name them.

### The satellite picture

```sh
vodlore tiles --satellite
```

This downloads eight photographs of the Earth from NASA once (420 MB), checks them, and
makes `data/tiles/satellite.pmtiles` (45 MB) out of them. It takes about 3 minutes and needs
the Arch packages `gdal` and `pmtiles`, 2 GB of free disk while it works, and 3 GB of
memory. If it is interrupted, run it again; it goes on where it was. `--dry-run` only prints
what it would do.

After the next `vodlore export` the settings of the map (the gear, see "The settings of the map")
have **Satellite** / **Drawn**, and the browser remembers the choice. To hide the switch: `satellite = false` under
`[features]`.

### Bringing in trips from the old per-trip tool

A trip folder of the old per-trip word map tool (one folder per trip, with
`data/videos.toml`) comes in with the commands a new trip uses. The video list, with
each video's day and part:

```sh
vodlore collection seed river-2025 --wayword /path/to/old/river-2025/data/videos.toml
```

A video the archive does not have yet stays in the file, marked
`# not in the archive yet`, and joins the trip once `discover` finds it. Then the
routes and places (`vodlore geo import`, above) and the tiles (`cp --link` the old
corridor into `data/tiles/<slug>.pmtiles`; the export checks it covers the trip).


## The backlog workflow (`vodlore todo`)

For a years-deep archive, the intended order:

1. Named trips first — playlist/date-range seeds, curate each toml.
2. `vodlore todo` — everything unreviewed, grouped year → month, newest
   first (`--year 2024` to focus). Work down the list: add videos to
   collection tomls, or mark ordinary ones `reviewed = true` in
   `data/overrides.toml` ("seen it, nothing special that day").
3. Done-state = empty todo. `vodlore status` shows the score as you go.

New videos flow in automatically (searchable by words+date on day one) and
cost at most one toml line if they belong to a trip.

### `vodlore subs` — the one flat-file utility

`subs` exports cleaned, editable SRT/VTT from any folder of raw subtitle
files. It is deliberately archive-independent (point it at anything, e.g. to
prepare hand-edit copies); everything else operates on the archive.

## Correcting subtitles

`vodlore admin`, then "Streams", then "Subtitles", then a stream. Press the pencil beside a line, or its
time to hear it first. Enter saves the line and opens the next one, Esc leaves it. "Nobody
said this" takes a line away that speech recognition made up. Nothing comes from YouTube
before you press play.

If the same wrong words stand in other streams, the page shows where. "Make it Koblenz in
all 14" corrects them together, and one "Undo" takes all of them back.

The caption file is never changed. Corrections are small files, `data/fixes/<video
id>.toml`, and can be written by hand too:

```toml
[[fix]]
at = "1:12:43"        # when the first wrong word is said, to 2 seconds
was = "cove lens"     # what the captions have there
now = "Koblenz"       # what was said; "" when nobody said it
```

### Checking heard words

The sound of a stream that `vodlore listen` heard stays on this computer for a while. The
desk's Subtitles page lists those streams first, and plays the sound instead of YouTube's
player: a press on a line plays from there at once, the bar goes anywhere, and the line that
runs is marked. Nobody listens to eight hours: **Another place** jumps to a line anywhere,
and a few of them tell how good the words are. **Picture from YouTube** changes to the video
at the same second.

**Checked** says that the words are good enough. It deletes the sound and remembers the day.
Sounds that nobody checks go too, the oldest first, when all together take more than 5 GB,
about 230 hours, or when the disk gets low:

```toml
[listen]
keep_sound_gb = 5       # 0 keeps none
```

`vodlore listen --sound ID` loads a sound again, also for a stream with captions of YouTube.
The sound lies in `data/heard/sound/` and never gets on the site. It holds the whole stream,
also minutes that you cut from the site; only this computer can open the desk. When a stream
leaves the site, its sound is deleted.

### When captions change

When YouTube makes new captions and the wrong words are gone from them, the correction is
not used. `vodlore index`, `vodlore status` and the desk then name it; look, and forget it
or write it anew.

## The overrides file — `data/overrides.toml`

Your manual corrections, one table per video (the 11-character id from the
YouTube URL):

```toml
[videos.dQw4w9WgXcQ]
hidden = true            # exclude from the published site (still indexed; cheap to undo)
reviewed = true          # "seen it, deliberately in no collection" (for the M3 todo list)
date = 2024-03-02        # fix a wrong calendar day (timezone, re-upload)
title = "DAY 3 — The harbour"  # display title override
local_path = "/vods/x.mp4"      # without the first / it counts from the folder of the archive
note = "re-upload of the crashed stream"
picture = false          # do not show the picture of this video
cut = ["1:02:10-1:05:00"]  # take these minutes out of search, pages, clips and supercuts
```

A list at the top of the file, above every `[videos...]` table, takes single words or names
out of everything the site shows, also out of titles, chapters and place names:

```toml
blocked_words = ["Jane Doe"]
```

"Jane Doe" also takes out "Jane Doe's", and the name in quotes. Another spelling is another word.

Rules, all deliberate:

- The file is the single source of truth and is re-read by every
  `discover`/`fetch`/`ingest` run. **Delete an entry and its effect is undone**
  on the next run (exception: `local_path` is never un-set).
- A broken file (typo, bad date) is **skipped loudly as a whole** — the message
  names the entry, the problem, and a did-you-mean; the archive keeps the
  previous good state. You cannot damage the archive by editing it. **Only the export stops**
  until it is corrected, because the file says what the site must not show.
- An entry for a not-yet-known video warns and simply waits; it applies once
  the video is discovered.

### What should not be on the site

- **A whole stream:** `hidden = true`.
- **A picture:** `picture = false`. **A few minutes:** `cut`. **A name:** `blocked_words`
  ("Jane Doe" goes only as a pair; "Jane" alone would take every Jane). Run `vodlore
  index`, then `vodlore export`; an export that would still show it refuses to run. Delete
  the entry and it is back. The caption file on your disk is never changed.
- **A stream deleted on YouTube** leaves the site by itself at the next `update`: title,
  words, places, all of it. Your copy stays, and it returns if the stream does. To keep such
  streams on the site with a dead link: `keep_removed = true` under `[site]`.
- **Where somebody is now:** routes, days and places appear 14 days after their stream.
  `place_delay_days = 30` under `[site]` waits longer, `0` shows them at once; hotels wait
  all the same. A day waits
  until 14 days after the **last** night at the place where it ended: five days in one hotel
  appear together, after the streamer has left.
- **Where somebody slept, and home:** see "Nights and private places".
- **What is said about a hotel** waits 14 days, and stays hidden for good in towns the streamer
  comes back to. It is on by itself; the next chapter says why, and what the team has to do.

`vodlore status` says how much is kept back now. It and every export also say, in yellow,
which of these protections is switched off and what a visitor sees then.

`vodlore takeout suggest` helps to find such minutes: it lists every place where somebody
says "don't clip that" or "delete the vod", with a link and the finished `cut` line. Listen
before you paste. For a channel in another language give it your own phrases: `vodlore
takeout suggest "nicht clippen|vod loeschen"`.

## Hotels: what is hidden, and why

A streamer says in passing where they sleep: "back to the hotel", "the lobby is nice", "my room
is on the fourth floor". Nobody finds that in a stream of nine hours. A search box finds it in a
second: type "hotel", and the newest result is tonight's bed. So the site leaves these minutes
out by itself. There are three parts to it, and each answers one question of somebody who wants
to stand at that door:

- **Where are they tonight?** As long as the stay may go on, what was said about it waits: 14
  days, and on a trip with a route 14 days after the last night in that place.
- **Where will they be next time?** People book the same place again. In a town that the
  streamer came back to, a sentence of two years ago can be true next month. There it stays
  hidden for good.
- **Where is the hole?** Two minutes without a word would say "look here". So for each real gap
  two random ones are hidden, just as long. Which is which is written down nowhere.

### What a visitor sees, and what the team sees

**A visitor sees nothing of it.** The words of these minutes are not in the search, not in the
counts, on no page and in no supercut. No page says that something is missing. The video on
YouTube plays as ever.

**The team sees everything.** The desk (`vodlore admin`) reads the captions on your disk, so the
hidden minutes are all there. It also says what is hidden:

- The first page, "Protected": which parts are switched on, and how many streams stay hidden.
- The first page, "After that": "Minutes of 3 new streams wait", with the first day on
  which each may show.
- "Check", "Streams without a town": what stays hidden only because nobody wrote down where it was.

**"My moment is not on the site."** The page of the stream says why. It is one of these:

- It lies in the minute before or after such a word, or its name has such a word in it.
- The stream is new. Then the moment comes by itself when the stay is over.
- It lay in a random minute. That one moves away at the next `vodlore index`, and the moment is
  there after the export.

The same holds for challenges, confirmed counts, clips and chapters. If somebody asks in public
why a minute is missing, do not explain it: the answer is what the site hides.

### What the team does

**Write down the town with the bed.** Everything else follows from it. `vodlore admin`, then
"Check", then "Streams without a town". Each town says before you press what happens: "hotel talk
shows again" or "came back here, stays hidden".

- **Not only the town of the day trip.** Somebody sleeps in Oldport and streams all day from
  Millbrook. With only Millbrook written down, "our hotel in Oldport" shows. Write both.
- **Nothing has to be done.** A stream without a town stays hidden, and that is the safe side.
- **A wrong town** is corrected on the page of the stream: "Streams", the stream, "Change".

**When did the streamer come back?** When a stream somewhere else lies between two in the town,
or more than 30 days. Then every stream in that town stays hidden, the first visit too:

| Streams | What they say about hotels |
|---|---|
| 3, 4 and 5 May in Oldport | shows after 14 days |
| 3 May in Oldport, 4 May in Millbrook, 5 May in Oldport | Oldport stays hidden, Millbrook shows |
| 3 May in Oldport, 4 May in another country, 5 May in Oldport | Oldport stays hidden |
| 3 May in Oldport, 20 June in Oldport | Oldport stays hidden |
| 3 May in Oldport, 4 May without a town, 5 May in Oldport | 4 May stays hidden, Oldport shows |

- Places within 10 km are one town, so a suburb is not "somewhere else".
- A stream that was in both towns is a day in each of them, and nobody left.
- **One town can shut another.** In the last row Oldport shows only until somebody writes
  "Millbrook" for 4 May. The page reads its list again after each press and says so.

### The settings of it

The tick boxes stand in `vodlore setup`, step "Private"; "Settings" on the first page of the desk
opens it. In `vodlore.toml` the same stands under `[site]`:

| Setting | Without a line | What it does | What the other choice gives away |
|---|---|---|---|
| `hold_minutes` | `true` | The main switch of all of this | `false`: "hotel" in the search box finds tonight's hotel |
| `hold_days` | `14` | So many days the minutes of a new stream wait | under 7: the stay may still go on |
| `hold_returns` | `true` | They stay hidden in towns the streamer came back to, and without a town | `false`: after two weeks everybody can look up where they slept, in towns they will be in again |
| `hold_words` | none | More words, for another language: `["gasthof", "zimmer"]` | a word that is missing here is found |

- `hold_days` is 1 or more, and never shorter than `place_delay_days`. It also holds when places
  show at once.
- **The words that are built in:** hotel, hotels, motel, motels, hostel, hostels, airbnb, airbnbs,
  air bnb, check in, checking in, checked in, checkin, reception, lobby, front desk, my room, our
  room, room number, guest house, guesthouse, ryokan, apartment, landlord. `hold_words` adds to
  them; none can be taken away.
- **What no setting changes:**

| Fixed | |
|---|---|
| Hidden before and after such a word | 60 seconds |
| Random gaps for each real one | 2 |
| One town | 10 km |
| So long away, and the next stream is another visit | 30 days |

After a change: `vodlore index`, then `vodlore export`. The first index with `hold_returns` reads
every such stream again, 12 minutes for 1,600 streams.

**Leave `hold_minutes` on.** On a site that people can read, off and on again does not take it
back: they have the words by then, and the new random gaps show which ones are real. While one of
these is off, `vodlore status` and every export say so in yellow, with what a visitor sees then.

### What it does not do

- **It does not change the video.** Who watches it hears the name of the hotel. For that, cut the
  minute out on YouTube.
- **It knows only its words.** "The place with the blue door" is found, and so is the name of a
  hotel without the word "hotel" near it. Take such a minute out with `cut`, or the name with
  `blocked_words` (see "What should not be on the site").
- **It protects no home that nobody entered.** That is `data/private.toml`, see "Nights and
  private places". The same section says what the map leaves out.
- **It can not call back a copy.** What was on the site once may have been saved.
- **It costs words.** About a sixth of a new stream waits, and in an archive of 2,800 streams a
  tenth of all words stayed hidden. Most of that comes back when the towns are written down.

## Countries visited

The site can show which countries the streams came from. You decide; vodlore only suggests.
It reads the flags and country names in the titles:

```sh
vodlore places suggest             # a table: how many titles name each country
vodlore places suggest --alone     # flags with no other stream of that country near: read these
vodlore places suggest KR          # the titles themselves
```

A title can name a country nobody was in ("tomorrow I fly to ..."). Take those out first,
then write the rest in one go:

```sh
vodlore places reject US dQw4w9WgXcQ
vodlore places confirm --single-flag
vodlore places confirm --trips     # the countries under each trip's route
vodlore places add JP dQw4w9WgXcQ  # by hand; --trip SLUG for a whole trip
vodlore places add QA dQw4w9WgXcQ --transit   # a layover: shown, but not counted
```

An id that begins with a dash needs two dashes before it: `places add JP -- -dQw4w9WgXc`.
Add `--dry-run` to see the counts first. Everything lands in `data/diary/places.toml`, one
line per stream with its date and title. Delete a line to undo it. The list has the 238
countries and territories that have a country code of their own; a flag outside it is
reported. A place appears on the site when routes do (`place_delay_days`).

After the next `vodlore export` the map page opens with the countries, and has a switch
**Countries** / **Trips**. Visited countries are bright with an edge, a layover has a dashed
edge, the rest is dark. The list on the map begins with the countries that have the most
streams. **Find one** looks among all of them, **59 to go** shows what is left, and **In
numbers** counts them by continent.

**One year:** the field beside the play button has "All years" and each year. A year shows its own
countries, those for the first time in orange, and the list counts the streams of that year. **The
whole year** leads to its page, and "on the map" there leads back. The address keeps it:
`map.html?v=countries&y=2026`.

**Most visited**, in the settings of the map, colours the countries by their number of streams, from cold to hot: blue for
1 or 2, light blue from 3, yellow from 10, orange from 30, red from 100. The colours mean the
same in every year and in every archive, and people who do not see red or green can tell them
apart. **Save as a picture** below the colours makes a file for a chat. The address of the page
keeps it: `map.html?v=countries&by=streams`.

**Every town is a dot**, the larger the more was streamed there, and its name comes as you move closer. A press on a dot
shows its newest streams, "Show its streams" all of them. A year shows the towns of that year. The dots are the towns of
`towns.toml`; a stream without a town has none.

**Really seen**, in the settings of the map, answers another question: one day in one town counts as the whole country,
so how much of it was seen? The map turns black and white, and the streamer is a marker that paints along the way.

- **Generous:** 60 km around every town and stop of a trip, and along the ways over land between them, up to 120 km. Of a
  longer way nobody recorded where the road or the rails ran, so only its two ends are painted. A flight paints nothing.
- **Pedantic:** 1 km around every town and nothing else. Of most countries less than 0.01 % is left.

The list says the share of each country, and the line below the two buttons the land of all of them together. The number of
countries stays as it is. The address keeps it: `map.html?v=countries&by=marker`, and `&km=1` for the pedantic one. More is
painted with every town that somebody writes down.

**Travelled by**, above the list of the countries, has a button for each way to travel, and says below it how often it was
in the chosen year. Flights are bows from town to town, a thicker one was flown more often. The train, the bus, the car, the scooter,
the bike and the boat are signs at the town where the streamer was on one. A press on a bow or a sign lists the streams,
each from the second on where it is said. The address keeps it: `map.html?v=countries&went=plane,boat`.

The program reads it in the chapters ("Flying to Lisbon", "Night bus"). Two towns 1,500 km apart within three days are a
flight, too, and so are 800 km from one country into another. From 600 km on, when nothing says how, the desk asks ("Long ways" in "Check"). The answers lie in
`data/diary/travel.toml`: `[[came]]` is how it went on to a town, `[[not]]` a line that is no ride.

```toml
[[came]]
video = "dQw4w9WgXcQ"        # the stream that arrives
to = "Lisbon"
by = "train"                 # plane, train, bus, car, scooter, bike, boat, or unknown

[[not]]
video = "dQw4w9WgXcQ"
t = 754                      # the second of the chapter
by = "bus"
```

**Play the journey**, the button beside the years, goes from country to country in the order of
the streams. Where the streamer arrives, the picture of that stream pops up; a new country
stays twice as long. The text below the picture says where and when, and the bar above how many of
the countries are done. With one year chosen the globe comes nearer and goes from town to town in
each country; towns close to each other are one stop, "Seoul, Suwon +2". When a stream has several
towns, nobody wrote which came first, so the nearest one comes next. The globe takes its time over
an ocean, at any speed.

**Pause** holds it, and the same button goes on from there. The arrows beside it go **one place back**
or **forward**; press several times for several places. On a keyboard it is the space bar and the
arrow keys. **Speed** goes from 3 seconds a picture down to 0.2, also while it plays, and the browser
remembers it. On a phone the other buttons go away until you press pause. Who moves the globe by hand meanwhile keeps their view. A press on a
picture opens the video. For a visitor whose computer asks for less motion no picture pops up
and the globe does not turn.

**The settings of the map** open with the gear in the lower left corner, on a phone at the upper
right: the background, the colours, whether a year plays **Town by town** or **Countries only**,
and whether the globe turns by itself. The browser remembers each of them.

**Play a trip:** open a trip on the map and press play. Each day draws its road, the picture of its
stream travels along, and the bar counts the kilometres. The arrows go one day back or forward, and
an open day is where it begins. The day numbers are those of the collection: count as the titles of
the streams do, also when a day of rest lies between two of them. A trip that has no route has no
play button.

Under the mouse a country says how many streams and hours it has
and when the first and the last one were; a press opens its page. On a phone a tap opens a card
with the same and the links. The globe turns by itself here until somebody
touches it, but not for a visitor whose computer asks for less motion.

### Which country was first

"First" is a statement about every stream before it. So the site says "for the first time",
the number of a country and the stream that completed an achievement only up to the oldest
stream whose countries nobody has checked. Until then the globe lists the countries "In order
of the oldest stream found so far" and says how many videos have a country.

What somebody checked stands in `data/checks/countries.toml`, one line per stream: the day,
who, and which countries it had then. `""` is an answer, too: it was in none.

```toml
"dQw4w9WgXcQ" = ["2026-12-29", "Ana", "JP"]  # 2024-03-01 Fish market
```

When the stream gets another country later, the line does not count any more until somebody
looks again. A flag in the title that `places confirm` took over is no check. Delete a line
to undo it.

`vodlore places stays` shows where the streamer seems to have been, from when to when, from
titles, routes and what was said, and how many streams of a stay say so themselves. It writes
nothing. At home people talk about the last trip, so the words alone are a bad witness. A
model on your own computer reads better (`[translate] model`, see `vodlore translate`):

```sh
vodlore places read                # 3 to 6 seconds a stream; Ctrl-C stops, the same command goes on
vodlore places read --year 2019    # only this year; --limit N stops after N streams
vodlore places stays --year 2019
```

What the model answers is a proposal. It is on no page and in no file of the site.

### Saying where a stay was

`vodlore admin`, then "Check". It asks one question after the other, with pictures, and the next
one comes by itself. A stay is all streams in a row in one country, and one press answers for all
of them. Write your name once, at the bottom; it stands beside every answer.

- **Right** (key R): it was so. The towns below the question that have a tick go with it.
- **Change** (key C): write the country and the towns. "From" says from which second of a stream
  on it was the second country; play the stream there and press "The border is here" to take the second from it. For some of
  the streams only, open "For all ... streams" and take the ticks away: the rest is asked next.
  "Only an airport" is for a layover.
- **Later** (key L): it comes again at the end.
- **Undo** (key U) takes the last answer back.

There are eight kinds of questions, in this order. "Another kind first" chooses one.

| | Asked |
|---|---|
| Border days | A stream in two countries, and from when on. See below |
| Checked, and the title says something else | The title, a chapter or a flag names a country that is not counted, also when somebody said yes before. One "No" ends it |
| Streams without a video | Another list knows them. They do not count for "for the first time" before |
| Stays nobody checked | "Was this Japan?", the most doubtful first |
| Another list says something else | "Osaka or Sapporo?" See "What VODFrogs knows" |
| Towns nobody checked | They are on the site, and nobody called them right |
| Long ways | 600 km or more from one town to the next, and nothing says how the streamer got there |
| Streams without a town | What they say about hotels stays hidden. See "Hotels: what is hidden, and why" |

Quarters and villages below 1,000 people are not in the list of towns. With only the town of a
day trip written down, the hotel shows: the town with the bed is the one that counts.

**One stream.** `vodlore admin`, then "Streams", and paste its YouTube link, or a word of its
title, its date or its id. Its page asks "Where was it?" and is answered right there:

- **Right, next one** (key R) confirms the country and the towns together and opens the nearest
  stream that nobody has checked. When you changed something the button says "Save, next one".
- **Later** (key L) goes on without an answer. **Undo** (key U) takes the last answer back.
- The arrows, also those of the keyboard, open the stream before and after this one.
- Below each town stands **why it is there**: VODFrogs, the title, a chapter, how often it was said,
  or who wrote it. Press a time to hear it. A pale town with a question mark is a guess; one
  press takes it in.
- **How far it is** from the day before stands there, too. When there is a larger or a nearer place
  of the same name, "Or the ... with" changes to it. A line in the colour of a warning says when
  the town would mean a journey there and back within a few days. That was nearly always a
  street, a park or a hotel with the name of a town.

**A whole year at once.** "Site", then "Countries", then a year. The sheet has one row for each
stay of that year in which nothing speaks for another country: its days, a picture, some titles,
its towns. Take the tick away where a row is wrong, or write another country; towns without a
tick are guesses. **These are right** confirms every row that has a tick. Below the list, "Take it
back" undoes a single one. What is not clear stands at the end of the page and is answered one by
one.

What you said about towns stands in `data/diary/towns.toml`, one block for each town. A line you
delete there is gone.

### Border days

A stream that begins in one country and ends in another belongs to both. When the second of the
border is known, the country game and the pages of the countries take pictures only from the part
that was there. So the game never asks for Italy with a picture of France.

- **Which streams are asked:** those with two countries and no second, those in which a chapter,
  the title or the model on your computer names a border, and those in which people only talk
  about one. Until somebody answers, the game leaves all of them out.
- **"Right"** takes the second that stands in the question. It comes from a chapter, or from the
  words "cross the border"; press it to hear it.
- **"Only Italy"**, or whatever stands there, says that there was no border. It is not asked again.
- **More than one border in a stream**: "Change", then "Add a country", also the first one again.

It stands in `data/diary/places.toml`:

```toml
[[border]]
video = "dQw4w9WgXcQ"
t = "2:09:18"         # from this second on it was in the other country
from = "FR"
to = "IT"
```

No picture is taken from the two minutes before and after a border. When you change the countries
of the stream later and the border does not fit any more, it goes with the change.

### How many countries

`vodlore admin`, then "Site", then "Countries". Write the goal there, and the streamer's own
count with the YouTube link of the second in which it is said. The globe then shows both:
"40 of 50 countries, the goal", and how many of them are found. Under it are countries that
something names and that lie in no stay, an hour in a small country for example. Listen, then
press "Was there" or "Was not there". The first page of the site has the same number and a bar
under its small map. A press on what is left, "10 to go", shows "Where next?": the countries that somebody
wants to see; the ideas and wishes you keep on the page **Ideas** put a country there.

**Not going there**, in the same box, is for a country that is out of the question. It leaves
"still to go", it has no page, takes no ideas, and its lines leave "Ideas". The site does not say that there is
such a list. A country with a stream stays on the site. "Take it off" brings it back.

The program never changes a stream that you checked. "Put them on the site", the button
on top, brings the answers there.

### The page of a country

Press a country on the globe, then "All about ...". Or open "Find a country" beside the globe
and type its name. The page has the towns, the places, the best moments, trips, challenges and
streams of that country, and a map that can be zoomed.

"31 % really seen" is the share of the country around its towns and ways, as the globe counts it under
"Really seen". Islands and lands over the sea that are not on the map stand below it as small pictures,
each under the name of its largest town, until a stream comes from there.

A country without a stream has a page too. It says how many countries are left until your goal,
how often the country was said, with the three newest lines and a link to all of them, and which
countries with a stream are the nearest. It counts the word, whatever it meant: Georgia the state
counts as well, and the page says so.

You do nothing for it. It grows with what you say elsewhere:

- **Towns** come from "Check", when you confirm them with a stay.
- **Places** come from the names of the chapters: "Exploring the Old Pier Market". Their pictures
  come with `vodlore pictures`, which `vodlore update` runs.
- **"The best of it"** shows your chosen moments first, then chapters with an unusual name.
- **"Next time in ..."** shows the wishes you kept on the page "Ideas".
- **"Ideas for the next time"**, or "What to do there" where nobody was yet: see "Ideas".
- **"About NAME"**, closed, under each town and at the end for the country: see "About the places".
- **"28 of 50 states"**, only on the page of the United States, counts the towns you
  confirmed. A state that is wrong is a town that is wrong: correct it on the page of its stream.

A place is sorted by the last word of its name, so some land in the wrong list. `vodlore admin`,
then "Site", then "Places", then the country: choose another list beside the place, or **Not a place**, and it
is gone from the page. This holds for every stream that names it, and has its "Undo". It stands
in `data/diary/sights.toml`, one block for each name.

### About the places

On the page of a stream (last in "About") and of a country stands one closed line for each town:
**About NAME**. Opened, it shows what your streams have there from other days, the sights with
"was there" and the day, what the travel guide Wikivoyage says in two or three sentences, what
people eat, and a photo. A country also has what is polite, "hello" and "thank you", capital, money
and languages. A stream without a town shows its country.

You do nothing for it. The texts come with the program. The photos come from Wikimedia Commons
with `vodlore update` or `vodlore pictures`, at most 100 in one update, about 60 KB each, into
`data/guide/`. Each keeps its author and its licence, and the page names both; one without a
licence that allows it is left out. To take a single photo off, delete its file and write `null` for
it in `data/guide/photos.json`.

The texts are English, written by strangers, and can be old or wrong. The page says that they are
not from the streams. A word on your list of words that never appear keeps a text away, and a place
that waits shows nothing. To switch all of it off:

```toml
[features]
guide = false
```

### Ideas

A place, a dish, a thing to try, on the page of its country. `vodlore admin`, then "People",
then "Ideas".
Paste a message from Discord into the first field: the sender, the country and the links are
taken out of it. Give it a name, shorten the text to one or two sentences, and press
**Keep it**. What you keep has your yes, so it is on the site after "Put them on the site".

- **Leave out when somebody will be there.** There is no field for a day, and nothing takes
  a day out of the text for you.
- **The name in the letters of the country** becomes a button on the page. It shows the name
  as large as the screen allows, for a driver.
- **It was done**: paste the YouTube link of the second in which it happens (Share, then
  "Start at"). The page then says when, and plays it. "Open again" takes that back.
- **Change** and **Take it away** stand beside each one, and every answer has its "Undo".
- A country on "Not going there" takes no ideas.
- **Look in the travel guide**, below the list, finds sights by a town or by their name,
  also in towns nobody was in. "Take it" fills in the name, the country and the link.
  The reason is yours to write.

The ideas stand in `data/diary/ideas.toml`, one block for each. A mistake typed there is said
by the next export, and until it is repaired the site shows no ideas.

### Ideas for the site

What the site itself could do next, on a page of its own. Put `ideas = true` under `[features]` in
`vodlore.toml`. The page has three parts:

- **What it can do today**, out of the same list as the manual for visitors. You write nothing.
- **What could be next**: one card for each idea. With "The team and what people send" set up, a
  visitor who logged in presses "I want to see this", and the most wanted stand first.
- **Your own idea**: a name and two sentences. It waits for a yes of your team, as an idea for a
  country does.

You write a card on the desk, "People", then "Ideas", with **This site** as the country. Or in
`data/diary/ideas.toml`:

```toml
[[idea]]
country = "XX"                     # the site itself, not a country
name = "Then and now"
what = "Places that were visited twice: the first picture beside the last one."
size = "m"                         # how much work: s, m or l. The large ones stand below the others
needs = "Somebody has to look at every pair"   # may stay out
see = "year.html"                  # may stay out: a page of the site, or an https:// address
see_name = "Look at it"
robot = true                       # a program had the idea, and the card says so
name_ko = "..."                    # may stay out: the same in Korean; also what_ko, needs_ko, see_name_ko
```

**The streamer picks.** Whoever may pick sees "Yes, do it", "Later" and "No" on every card. A yes
marks it as "Picked" for everybody. A no takes the card off the page; only who may pick still sees it. It
counts at once, and the same press takes it back. To let them:

1. They open `team.html`, log in, and send you the number they see.
2. `vodlore admin`, "People", "The team": put them on the list, and tick **Picks ideas**.
3. Press **Refresh**, at the top of the desk.

What they picked comes to you with the next `update`, into the list of what was changed, with its
"Undo". Until they log in, or when they tell you by chat, press yes, later or no yourself: the same
three buttons stand beside each card on the desk.

### Who else is in a stream

People with a channel of their own, so that a visitor can type a name into the field and see only
those streams, or search only in them. Two names show the streams in which both are there. The page of a stream says "With" and the name.

`vodlore admin`, "People", then "Guests": write the name and the address of their channel, and press
**Put on the list**. The third field takes other ways in which titles write them, with commas
between them; the site finds them by these names, too.

- **A title that names them counts by itself.**
- **A chapter only asks.** "Trying to call Mara" names somebody who is not there. The desk shows each
  of these chapters with "Play here": yes, or no.
- **Notes of other people ask, too.** A community often keeps a list of who was where. Put it into
  `data/diary/notes.tsv`, one line for each stream: the id of the video, a tab, the text. Ask whoever
  wrote it first. "Dinner with Mara" says it plainly: all of these are one press, **Yes to 12 notes**.
  "A call with Mara" does not, so you read it and say yes or no. The text stays on the desk; only the
  name goes on the site.
- **Not here** takes one stream away from them, whatever its title says.
- **Nobody without a channel.** The program refuses a name without an address that begins with
  `https://`. Friends and family who do not stream are not for a list that everybody can search.
- **Somebody wants to be gone?** Take them off the list and put it on the site: the name leaves the
  list, the pages and the search by name. The titles stay as they are on YouTube.

With `suggest_changes = true`, a visitor presses "Who else is here?" on the page of a stream. That
waits for you on the page "Start". The button is there only when the program on the server is new
enough to take it.

The list is `data/diary/people.toml`:

```toml
[[guest]]
name = "Mara"
link = "https://www.twitch.tv/mara"
titles = ["maralive"]              # other ways in which a title or a chapter writes them
here = ["abcdefghijk"]             # streams they are in, and no title says so
not_here = ["lmnopqrstuv"]         # a title or a chapter names them, and they are not there
```

### How the captions write a name

The program at YouTube that writes the captions spells a name as it hears it. "Mara" is "Marah" in one
stream and "Mahra" in the next, and a search finds only the one that was typed. Write down what you
have seen, in `data/diary/spellings.toml`:

```toml
[[name]]
name = "Mara"
also = ["Marah", "Mahra"]      # one word each
```

After the next `vodlore export`, whoever searches for any of them on Words reads "The captions also
write marah, mahra." **Search for all** looks for every spelling at once. It works inside of a phrase,
too: "hello mara" becomes `hello mara|hello marah|hello mahra`.

- A spelling that no caption has belongs there, too, and is the most useful one: the real name of a
  streamer, for example. Whoever types it gets the places of all the others at once, and the page says
  "No caption writes maralive. These are the places with mara, marah."
- No caption is changed, since "Marah" can be somebody else. The desk corrects one where you say so
  (see "Correcting subtitles").
- `vodlore export` warns about a mistake in the file and goes on without it.

### Wishes

What the streamer said they want to do one day: "next time I come to", "I want to visit".
`vodlore index` looks for such sentences, for the first time in all streams, which takes about
a minute. `vodlore admin`, then "People", then "Ideas", shows below the ideas which countries they name, first those
that are not on the globe so far. Choose one, press "Play here", and listen. Then either

- write in the field what it is, in one sentence, and press **Yes, a wish**. Correct the
  country beside it when it is another one; or
- press **No**. The line is not asked again.

About every third line is a joke, somebody else, or a plan for the same day. What you kept
stands in `data/diary/wishes.toml`, one block for each wish, and can be corrected there.

### What is checked of each stream

A stream can be right about its country and wrong about its trip. So there are six points,
each with its own answer: countries and towns; date, day and trip; challenges; moments and
chapters; subtitles; private places.

`vodlore admin` shows on its first page, under "Checked", how many streams of each year are done.
Choose a point there; the link below the bars opens the next stream that nobody checked for it.
On the page of the stream every point is one press, and one more takes it back. A point that
does not apply says so: "no challenge". **All of it is right** answers all that is left at once.
"The next stream for: ..." goes on. Countries and towns are one point and are answered under "Where was it?".

Every answer stands in `data/checks/`, one file per point and one line per stream: the day,
who, and what was true then.

```toml
"dQw4w9WgXcQ" = ["2026-12-29", "Ana", "done Eat ten dumplings"]  # 2024-03-01 Fish market
```

When that changes, the point says "changed since Ana looked: look again". A new caption file
asks again for the subtitles, a word that you corrected does not. Delete a line to undo it.

## Chosen moments

A page of good moments is the best door for somebody new. You choose them. On YouTube press
Share, tick "Start at", copy the link, and:

```sh
vodlore moments add "https://youtu.be/dQw4w9WgXcQ?t=3765" "Fish market" --tag food
```

`--start` puts it under "Start here" as well, `--tag` may be repeated, `--dry-run` only
checks. The block lands in `data/diary/moments.toml`; edit or delete it there. After the
next `vodlore export` the site has a **Moments** tab, in another order at each visit. A moment of a stream younger than 14
days waits, like a route.

Every page has a **Random moment** button. It shows a card first, with a link and "Play
here". Until you have chosen 20 moments it also draws from the chapters, but never from one
that names a stalker, a creep, harassment, an assault, a threat or a break-in, in its own
name or in the stream's title. Those chapters stay on the site and in the search; they only
do not come up by chance. The words are English. Your own list replaces them:

```toml
[site]
never_random = ["stalker", "break in", "hospital"]   # [] draws everything
```

Viewers can hand moments in: **Suggest this moment**, on the card and in the player, copies
a line with the link and a name, and they send it to you in any way they like. Take such
lines like this:

```sh
vodlore moments add        # paste the lines, then press Ctrl-D
```

Paste them there and not into the command itself: a stranger's text on a command line could
do harm. `random = false` and `suggest = false` under `[features]` remove the two buttons.

### What happened in a stream

The model on your computer (`[translate] model`, see `vodlore translate`) can read what was
said and list what happened. On the page of a stream in `vodlore admin` press **Read this
stream**: a minute or two, in which the graphics card is busy. Then every line has its time:

- the time plays it, five seconds before;
- **Moment** keeps it as a chosen moment, **Challenge** as a challenge of the stream's trip.
  Change the name first if you like: it will be on the site;
- **No** hides it for good.

About one line in seven is wrong, and jokes are taken for challenges. Nothing of the list is
on the site before you keep it. In the terminal, for the evening:

```sh
vodlore read --limit 20            # the 20 newest that were not read; Ctrl-C stops, it goes on from there
vodlore read --year 2024 --limit 20
```

### Moments to choose from

On the page "Start" of `vodlore admin`, **Look for some** reads the streams in which it
gets loud and shows ten proposals: a chapter with an unusual name, at its loudest minute.
"Play here" shows it, the name can be changed, "Keep" makes it a moment, "No" is never asked
again. About every second one is worth keeping. Minutes that you hid are not proposed.

**What viewers clipped on Twitch** can be among them:

```sh
vodlore twitch somechannel --dry-run     # the name in twitch.tv/NAME; lists, loads nothing
vodlore twitch somechannel               # the 20 most watched ones that are new
```

It needs no account and no key. Each clip is loaded, heard by `vid2text` as in "`vodlore
listen`", and deleted. Then its words are looked for in the streams of those days, because a
second of the live video is another one in the published video. Expect a place for every
second clip whose stream has captions. One that you cut out of the video is not found. Type
your own name for it: what a viewer called it stands beside the field, and it is often
nothing for a site. Play it before you keep it.

`--range 30d` looks at the last month only (`24hr`, `7d`, `30d`, `all`), `--limit` loads more or
fewer. A clip is loaded once. One that `vid2text` can not hear is tried three times, behind
the others; when three in a row fail, the run stops and says why.

### Helpers

Somebody you trust can do more than hand in moments. Switch it on in `vodlore setup` under
"Visitors", or by hand, and export:

```toml
[features]
suggest_changes = true
```

Beside each line on the Words page and each place on the map stands then **Suggest a change** (at
the lines of the Words page only its pencil, on a computer and on a phone). For a chosen moment it
is in the player: press its picture first. "Suggest this
moment" in the player can also be one more for a counter, or a challenge of the trip; a trip's page
has **Suggest a challenge**, and so have Stats and the page of a year, for one of no trip. **Where was it?** in the player corrects the country and the towns of a
stream, and from when on it was in another country. **Is that right?** on the page of a trip that the program found
corrects its name and its days, or says that it is none.

**With a login** (`send = true`, see "The team and what people send") the button under each form is
**Send it**. Who is not logged in yet reads "Log in with Discord and send it", and comes back from
Discord to the same page, where it says "Sent". There is no second page and no second press. When
it can not be sent, the page says why, and the text is kept under "My suggestions" on the Words
page. For a subtitle, a moment, a place or a counter there is **Collect it, send later**, too: a
member can send twenty times a day, and one sending can hold two hundred changes.

**Without a login** the button is **Put it in my list**. The change waits in their browser, under
"My suggestions" on the Words page. **Save them as a file** writes a small file, for example
`ana-2026-12-24.json`; they send it to you like any other file. Everybody who opens the site sees
the buttons, but nothing reaches you unless somebody sends you a file.

Open it in `vodlore admin`: **Open a file of suggestions**. Each change shows what stands on the
site now beside what is suggested. **Accept** writes it as if you had done it, **Refuse** puts it
away, and both have an "Undo". The site changes when you press "Put them on the site".

Some changes have no "Accept", and the page says why. Take care with one of the reasons: if a
place lies where a night is hidden, do not write that to the helper. "I can not take this one" is
enough; the reason would tell them where to look.

When every change of a file is answered, the page has a text for the helper to copy: what
was taken, by name, and how many were not. It never says which ones or why.

### The team and what people send

Visitors can send an idea for a country, their changes, "I want to see this" and a report, once
they logged in with Discord. Everything waits until somebody of your team says yes. This needs a
small program on the server where your site is. Until you set it up, nothing of it is on the site.

**Once, to set it up.** You need a server with Python 3.12 or newer, systemd and nginx, and the
site has to have an address that begins with `https://`.

1. Open <https://discord.com/developers/applications>, press **New Application**, and give it
   the name of your site: people read it when they log in. You need no bot.
2. In the menu on the left press **OAuth2**. Under "Redirects" add the address of your site with
   `send/back` at its end, for example `https://example.org/streams/send/back`, and save. Copy the
   **Client ID**. Press **Reset Secret** and keep the secret for step 5; it is shown once.
3. In Discord itself: Settings, Advanced, switch on "Developer Mode". Then press the right mouse
   button on the server whose members may send, and **Copy Server ID**. You can be a normal member
   there.
4. On your computer, with the address of your site:

   ```
   vodlore receive setup --site https://example.org/streams/
   ```

   It writes four files into `data/sending/for-the-server/`. Write the two numbers of steps 2 and 3
   into `receive.toml` there, as `client` and `server`, in quotes.
5. On the server, as root: make the folder `/etc/vodlore-receive`, and copy `receive.pyz` and
   `receive.toml` into it so that everybody may read them (`install -m 644`). Write the secret
   into `/etc/vodlore-receive/discord-secret`, a file that only root may read (`chmod 600`). Copy
   `receive.service` to `/etc/systemd/system/vodlore-receive.service`, and put the lines of
   `nginx.conf` where its comments say. Then `systemctl daemon-reload`,
   `systemctl enable --now vodlore-receive`, `nginx -t`, and reload nginx.
   `journalctl -u vodlore-receive` says `receive: ready on 127.0.0.1:8437`.
6. On your computer put `send = true` under `[features]` in `vodlore.toml`, then run
   `vodlore receive sync`, `vodlore export`, and upload the site.

**Where people find it.** The first page then has **Send an idea** (on a phone "Ideas", beside
"Start here"). It asks for which country, with those that are wanted most on top, and the page of
that country opens with the form. Who is not logged in yet presses **I have an idea** there and
comes back from Discord to the same form. The bottom of every page leads there, too.

**Your team.** Everybody who is to say yes or no opens "For the team" at the bottom of any page of
your site (`team.html`) and logs in. After the first time "Team" stands at the top, too, in that
browser. It shows them a number, which they send to you. `vodlore admin`, then "People", then "The team":
write the name and the number, **Put on the list**, and press **Refresh** at the top. From then on
`team.html` shows them the list. **Take off the list** works the same way; it counts once the server
was asked.

**Trusted or new.** Everybody whom you add begins as new: what they say about countries, towns
and subtitles waits for you on the page "Start". Tick **Trusted** beside those you know, yourself
included. What they say counts with your next `update`. The tick counts at once, and the server
does not have to be asked.

**For a new person of the team** the site has its own manual: send them `help.html#moderators`. If
nothing waits when they log in for the first time, the list is empty and says little. Let them send one
idea for a country **before** you put them on the list; then they find it there.

**Taking back what somebody did.** Beside each person stands how many changes of theirs hold, on
any day. Press it for the list, each with "Undo". **Take back everything of Ana** takes all of
them after a second press; nothing brings them back. What somebody else changed later stays, and
the line on top names it. "Take off the list" asks whether their changes go, too. Then press "Put
them on the site", and upload it.

**What the team does** on `team.html`:

- **Yes**: an idea is on the page of its country at once. **Change the text** first when somebody
  wrote down when a person will be there, or a word that must not be on the site: the server does
  not know your list of such words. A yes to changes brings them to your desk, page "Start", where
  you see each of them beside what stands there now.
- **The name** of the sender stands beside an idea on the site only when they wanted that; the list
  says "wants their name beside it".
- **No**: it is gone, and nobody is told. Yes and no have an "Undo" as long as the page is open,
  for at most a day.
- **Reported**: "Keep it" or "Take it away". Until then the idea stays on the page.
- **Ignore this person**: everything of theirs goes and nothing more comes. They are not told.
- **Where was it?** stands on the page of each stream: press its title in the list. Country,
  towns, and for a day at a border the time from which on it was in another country, like
  `2:09:18`. **Send it**, and it counts with your next `update` when you marked them as trusted.
  The same goes for a corrected subtitle.
- **Not taken by the site**: something had a yes, and your computer could not read it. That
  needs a fault in the program, so tell whoever runs the site, then press **Delete**.

**On your computer** the button **Refresh**, at the top of every page of the desk, fetches what got a
yes, asks for new feedback, tells the server the list of your team, and shows the page anew. A line
says what came, each with the way to it. Something half written on the page stays as it is.
`vodlore update`, "Put them on the site" and `vodlore receive sync` fetch it, too. Ideas come into the list on the page "Ideas", each with its "Undo". What the team said
about countries, towns and subtitles counts, too, when it comes from somebody trusted, and stands in
the list of what was changed, "..., from Ana", with its "Undo". When you take one back there, the desk
asks you about it again.

**When the desk asks you.** A correction of somebody new waits on the page "Start". One of somebody
trusted waits when you corrected that line of the subtitles yourself, or when something says
something else about the country: you or somebody else checked that stream before, a chapter names another country,
or the local model is sure of another one. You see what stands there, what the correction says, and
why it waits: **Accept** or **Refuse**. At most twenty corrections of countries and a hundred
subtitles are taken at one time, the rest the next time.

- **The server does not answer**: `update` warns and goes on. The site shows what the last export
  wrote, without the buttons. What people sent stays on the server. After "Put them on the site"
  the desk says so in the bar on top.
- **The team wants an idea away that you wrote**, or many at once: the page "Ideas" asks you, "Take
  it away" or "Keep it". What came from the server goes by itself, at most five at a time.
- **"The server does not know this list as it is now"**: you changed the team. Press **Refresh**.
- **Everything of a trusted person waits**: the program on the server is older than vodlore here, and does
  not say yet whose yes a change has. The line "A new version of vodlore" below helps.
- **"... is of no known kind"** when somebody presses "Send it" at "Where was it?", or there is no
  "Yes, do it" for somebody who may pick, or no "Who else is here?": the program on the server is older
  than the site. The next line helps.
- **A new version of vodlore**: run `receive setup` again with the same address, and copy
  `receive.pyz` to the server when `update` or the page says that something can not be read. The key
  and your numbers stay as they are. Then `systemctl restart vodlore-receive`.
- **The key is gone or known to somebody**: move `data/sending/key.toml` away, run `receive setup`,
  and copy the new `receive.toml` to the server.
- **What the server knows about people** is in one file, `/var/lib/vodlore-receive/receive.db`: the
  texts, the names at Discord, and since when somebody is there. The file `salt` beside it belongs
  to it; a copy of the first without the second tells less about people. Who sent something is forgotten 90
  days after the yes, and what nobody answered after 180 days.
- `data/sending/` holds the key and the numbers of your team. Keep it out of git and off the server.

### Feedback

Every page can have a button **Feedback** in its header. Anybody can write there, up to 1,000
letters and without a login. You read it on the desk, and can answer it on the site. It needs the
small program on your server that ideas need, too, but nothing from Discord.

**Once, to set it up.** Your site has to have an address that begins with `https://`.

1. On your computer, with the address of your site:

   ```
   vodlore receive setup --site https://example.org/streams/
   ```

   It writes four files into `data/sending/for-the-server/`. Leave `client` and `server` in
   `receive.toml` empty.
2. On the server, as root: make the folder `/etc/vodlore-receive`, and copy `receive.pyz` and
   `receive.toml` into it so that everybody may read them (`install -m 644`). Copy
   `receive.service` to `/etc/systemd/system/vodlore-receive.service`, and put the lines of
   `nginx.conf` where its comments say. Then `systemctl daemon-reload`,
   `systemctl enable --now vodlore-receive`, `nginx -t`, and reload nginx.
   `journalctl -u vodlore-receive` says `receive: ready on 127.0.0.1:8437` and `for feedback
   alone`.
3. On your computer put `feedback = true` under `[features]` in `vodlore.toml`, then run
   `vodlore receive sync`, `vodlore export`, and upload the site.

**Reading it.** `vodlore admin`, then "People". The number beside the name is how many there are.
Each text has its day and a link to the page on which it was written. **Delete** it when you are
done with it; "Undo" brings it back, and after a day it is gone. **Refresh** asks the server once
more. `vodlore update` says how many there are, too.

**What should go away.** With `made_by` under `[site]` every page has a second button at its bottom,
**Say what should go**. It opens the same box with another question. Such a text begins with "Should go
away:" on the desk. The page promises that it never stands on the site, so the desk has no **Answer**
for it. Take out what it asks for (see "Nights and private places"), run `vodlore update`, upload, and delete
the text.

**Answers, and what changed.** Press **Answer** at a text. What they asked stands in the form
already; make it shorter if you like, write your answer, press **Answer**. The text goes from
the server, and both stand on the page "What's new" of the site after the next export and
upload. "Undo" takes the answer off and brings the text back. "Site", then
"What's new", has the list of all that stands on that page, with **Write what changed** for news of
your own.

- Everybody can read an answer. Take out of the question what tells who asked it.
- What people wrote before this page existed was meant for the team alone, as the box said
  then: write in your own words what they asked.
- It lies in `data/diary/news.toml`. `robot = true` below an entry puts a robot beside it, for
  what a program wrote; it goes when you change the text on the desk.

**Spam.** Before a text is sent, the browser of the visitor calculates for a moment, which stops
programs that send thousands. nginx takes about six a minute from one address. An address in a
text is no link, and such a text stands last. When a flood comes all the same: **Delete all without a
login**. At most 300 texts without a login wait at a time.

- **Your team** reads the same list on `team.html`, once you set up the login ("The team and what
  people send"). The box then offers a login to visitors, too: such a text has a name, stands first,
  and you can write to that person. **Ignore this person** works as with ideas.
- **"This site takes no feedback."** The server does not know yet that you switched it on: run
  `vodlore receive sync`.
- **Switch it off** by taking the line out of `vodlore.toml`; then `vodlore receive sync`, export and
  upload. What was written before stays readable for the team.
- **What the server keeps**: the text, the page, the time, and with a login the name at Discord. No
  address of a computer. What nobody reads is deleted after 180 days.

### Live now

The pages can say that the channel is live right now: on the first page "Live now for 1 hour 20
minutes: Twitch, Kick, YouTube", on every other page a red dot and "Live now" beside the name of
the site, with the sign of each place. A press on a place opens the channel there. On a phone it is
the one word "Live", which leads to the first page. The title of the stream is never shown, since it can name a hotel.

A small program on your server looks at the public pages of Twitch, Kick and YouTube every two
minutes, and the pages read its answer from your site. You register nothing and need no key. No
visitor asks any of the three, and the program opens no port. It needs Python 3.11 or newer,
systemd and nginx. One of the three channels is enough.

**Once, to set it up:**

1. In `vodlore.toml`, the names as they stand in the addresses of the channels:

   ```toml
   [live]
   twitch = "mara"       # https://www.twitch.tv/mara
   kick = "mara"         # https://kick.com/mara
   youtube = "mara"      # https://www.youtube.com/@mara
   ```

   The page shows them in the order in which you write them here. For YouTube it is the channel that is live, which
   can be another one than that of your archive. Its other videos are left alone.
2. On your computer, with the address of your site:

   ```
   vodlore live setup --site https://example.org/streams/
   ```

   It writes four files into `data/sending/for-the-server/`.
3. On the server, as root: make the folder `/etc/vodlore-live`, and copy `live.pyz` and
   `live.toml` into it so that everybody may read them (`install -m 644`). Then ask one time:

   ```
   python3 -I /etc/vodlore-live/live.pyz /etc/vodlore-live/live.toml --once
   ```

   It prints `twitch: live since ...` or `twitch: not live`, and the same for the others.
4. Copy `live.service` to `/etc/systemd/system/vodlore-live.service`, and put the lines of
   `live-nginx.conf` beside the location of your site. Then `systemctl daemon-reload`,
   `systemctl enable --now vodlore-live`, `nginx -t`, and reload nginx.
5. On your computer `vodlore export`, then upload the site.

- **Nothing shows although the channel is live.** Look at `journalctl -u vodlore-live`. It says
  when a place gives no answer and why: `it answered 404` or `no page of such a channel` is a
  wrong name, `it answered 403` or `429` a site that refuses your server, `an answer about
  something else` a page that has changed, so look for a newer vodlore. The other places go on.
  A place that was live a moment ago keeps its link while the same stream runs at another one.
- **It is up to five minutes behind,** also at the end of a stream. When the program stops, the
  pages say nothing within five minutes.
- **Their terms** do not like programs that read their pages. This one asks seldom and says its
  name, `live-now`. The worst is that a site refuses your server.
- **To switch it off,** take `[live]` out of `vodlore.toml` and export. On the server:
  `systemctl disable --now vodlore-live`.

### Achievements

With confirmed countries the page Years has a box "Still ahead" with achievements: 10, 25,
50 and 100 countries, every continent, every country of a continent, every UN member. Each
one links to the stream that completed it, when that is certain ("Which country was first").
Add your own in `data/diary/achievements.toml`:

```toml
[[achievement]]
name = "The Nordic countries"
countries = ["DK", "FI", "IS", "NO", "SE"]
# count = 3        # when some of them are enough
```

### Own clips

A card can show a short clip from your own web space. This is off by default: every 20
seconds are about 6 MB on the server, and the video is then in your hands and no longer
YouTube's.

1. Ask for a clip: `--clip 20` with `moments add`, or `clip = 20` in the moment's block. At
   most 60 seconds.
2. `vodlore clips --dry-run`, then `vodlore clips`. It cuts from your own video file when
   there is one and fetches the few seconds from YouTube otherwise. It stops at the first
   refusal.
3. Set `on_page = true` under `[clips]`, then `vodlore export`.

The clip runs without sound while the pointer rests on its card, and opens with sound on a
press. When the stream is deleted on YouTube, or the minute is taken out, the next export
takes the clip off the site. **Listen to a clip before you publish it:** a blocked word is
taken out of texts, not out of the sound.

## Counters

How many cats were petted, how many buses were missed, how often is one word said? `vodlore
admin`, page **Counters**, button **New counter**: a name, the words to look for with commas
between them, all streams or one trip, and what counts.

- **Only what somebody confirms**, for things that happen. **Look at the places** shows each
  place where the words fall, one for each 20 minutes, the newest stream first. "Play here"
  shows it, then press **Counts** or **No**. What nobody says aloud: open the stream under
  Subtitles, choose the counter beside "Count", and press **+1** beside the line where it
  happens. Press it again to take it out.
- **Every time it is said**, for words. No work, but jokes and old stories count too. The number
  is the one that the Words page shows for the same words.

With new words the page may read the streams first, once, up to a minute for a large archive. A
counter without words is fine when people only press +1.

**A counter is not on the site until you press "Put it on the site"**, and then "Put them on
the site" on the page Waiting. It stands on each trip's page with a bar for each day, and on
the page Years with a bar for each year. A confirmed one opens its second in the video. When
a stream is deleted or a minute is cut, what was counted there is gone from the number too.

Everything lies in `data/diary/counters.toml`, every "No" as well, so nobody is asked twice.

## What a trip's page tells

Hours, streams, words, countries and the route are counted by the export. Two things only
you can say: which challenges there were, and which words belong to the trip. Both stand
in `data/diary/trips.toml`. A challenge is easiest on the page **Counters** of `vodlore admin`,
button **New challenge**. Three commands write challenges and words too. `island-loop` is the
short name of the trip, the name of its file in `data/collections/`.

```sh
vodlore recap suggest island-loop     # unusual words, and titles with "challenge"; only prints
vodlore recap words island-loop lighthouse ferry squid
vodlore recap challenge island-loop "Sleep under a lighthouse" --done --link "https://youtu.be/dQw4w9WgXcQ?t=13280"
vodlore recap challenge island-loop "500 km by bicycle" --have 470 --of 500 --unit km --note "Too windy."
vodlore recap challenge island-loop "No plastic bottle" --failed
```

A trip's most unusual words are often **names of people** who came along, so no word appears
until you confirm it. A challenge without `--done` or `--failed` counts as not finished.
`--dry-run` only checks. To change or undo something, edit the file:

```toml
[[challenge]]
trip = "island-loop"
title = "500 km by bicycle"
status = "open"        # done, failed or open
have = 470             # a bar; leave have, of and unit out for none
of = 500
unit = "km"
note = "Too windy."

[[words]]
trip = "island-loop"
words = ["lighthouse", "ferry", "squid"]
```

A challenge with a link goes from the site together with its moment: when the stream is
deleted, the minute is cut, or the stream is younger than 14 days. To keep such a challenge,
take its `video` and `t` lines out.

**A challenge for everything** belongs to no trip: "a stream in 100 countries". On the page Counters
choose "no trip, for everything"; in the file leave the line `trip` out; in a terminal write `0` in
the place of the trip:

```sh
vodlore recap challenge 0 "A stream in 100 countries" --have 71 --of 100 --unit countries
```

It stands on the page Stats, and with a link also in the year of its stream. Viewers find
**Suggest a challenge** there, too. It comes to you like every suggestion.

A challenge needs only its name and how it went. **It can be counted** opens three more fields, on
the site and on the desk: how far, out of how many, and of what. Only "out of how many" is needed
for a bar; how far is 0 then, or all of it when the challenge is done.

Failed challenges are counted: "4 of 6, one failed". If you do not want that number:

```toml
[features]
count_failed = false
```

The page then says "4 done". A failed challenge stays in the list; delete its block to
take it out.

## The page of a year

Every year with a stream has a page, `year.html?y=2024`. The tab **Years** opens all of
them, and a press on one opens it. The first page of the site has a door to the newest one,
and in January to the year before. The numbers need nothing from you. Two things make it a
recap instead of a table, and only a person can choose them. Both are on the page **Year**
of `vodlore admin`:

**Copy the list** beside "Play the year" copies the countries with their flags, one in a line, in the
order of the visits.

- **Moments.** Press a month. The desk proposes five minutes, from unusual chapters at their
  loudest. **Play here** shows the minute; give it a name of your own and press **Keep**, or
  **No** for the next one. Twenty good ones for a year are plenty. A minute in which somebody
  says "don't clip this" is never proposed. The pins of a fan's map are proposed as well.
  Streams without chapters and pins have no proposals: choose there by hand, on the page
  **Streams**.
- **Words of the year.** Press those that belong on the page; a second press takes one off.
  None is on by itself, because names of people are often among them.

Beside them stands what is missing: titles that name a country nobody confirmed, streams
without a country or without words, and how new the newest stream is. After the last press
use "Put them on the site" at the top of the page. If your site is on a server, upload it
after that: before it, the upload sends the site without your new moments.

The words lie in `data/diary/trips.toml`, where you can write them by hand too:

```toml
[[words]]
year = 2024
words = ["lighthouse", "ferry"]
```

**The show.** Press **Show it**. The right arrow, the space bar, a click or a swipe leads to the
next card, the left arrow or a click on the left third back, Escape ends it. It waits on every
card until you go on, and plays nothing until you press the triangle beside a moment. A month
is one card, with up to six of its moments. In OBS add a browser
source of 1920 x 1080 with the address `year.html?y=2024&show=1`; "Interact" sends it your keys.

Countries, moments and words of the last 14 days wait there as everywhere (`place_delay_days`),
so the map of a year is complete two weeks after its last stream. Until the year is over the
page says until which day it is counted.

## The numbers of everything

Every export counts the archive anew: streams, hours live, countries, words, kilometres,
hours per year, the longest streams and the busiest weeks. They stand on the page **Years**,
below the years; an old link to `stats.html` leads there. Nothing needs to be set up; a part
with nothing to show is left out. Parts of one stream ("Part 1", "Part 2" on the same day)
count as one stream. A press on a bar opens its year, a press on a record its streams.

**A life on stream** says how much of all time was live, from the first stream to the newest:
"12 % of all the hours since 3 March 2021 were live". A column is a month, and a full one
would be a month live day and night; a press on it lists its streams. **Save as a picture**
makes a file for a chat, with these numbers and the name of your site, and nothing else. Only
what is in your archive counts, so streams that were deleted before are missing. An archive
of less than 90 days has no such box.

## Backups

Back up: `archive.db` (**the database is permanent — a from-scratch rebuild renumbers
every video and breaks every published link**), `vodlore.toml`, `data/subs/` (hand-edited
subtitles are irreplaceable), `data/overrides.toml`, `data/fixes/` and `data/chapters/`
(your corrections), `data/checks/`, `data/private.toml`, `data/collections/`, `data/geo/` (your route
files), `data/translated/` and `data/heard/` (hours of work for the graphics card, and
your edits), `data/diary/`, `data/own/` (your clips; a deleted stream's can not be made
again), and later `site/extra/`.

Safe to skip (re-fetchable or regenerated): `data/info/`, `data/clips/`,
`data/chat/`, `site/data/`, `data/tiles/` (cut again with `vodlore tiles`; a newer
build gives a newer map).

## Moving an archive

An archive is one folder and nothing in it remembers where it lives: every path
in the database is relative to the folder. To move it to another place, disk or
machine, move the folder:

```
mv practice ~/archives/streamer
cd ~/archives/streamer && vodlore trust && vodlore check
```

Video ids, subtitles, the word index and the exported site all come along;
nothing is fetched again and the next `export` rewrites nothing. This is also
how a practice archive becomes the real one. Two things to mind: stop any cron
`update` first, and if a video has a `local_path` pointing at a VOD file on
another drive, that path is absolute and stays where it was.

## Using git on the archive (recommended, manual)

`init` writes a `.gitignore` covering the bulky regenerable parts, so
`git init && git add -A && git commit` in the archive gives you history over
your config, overrides, and hand-edited subtitles. vodlore itself **never runs
git** — when and what to commit stays entirely your call.

Three of its lines keep exact private places out of every commit: `data/private.toml`,
`data/desk.json` and `data/suggestions/`. An archive from before December 2026 does not have
them; `vodlore update` and `vodlore check` say so, and also when git holds one of them already.
What was committed once stays in the older commits, so such a repository must not leave your
computer.

**Who can read the archive.** You alone: the database and `data/` hold every place that the
site hides. Only `site/` is made so that a web server can read it. If somebody else on the same
computer works with you on it, give their group the rights again.

## Troubleshooting

1. `vodlore check` first. It names broken files and missing tools.
2. `… is not a vodlore archive` — you're in the wrong directory; `cd` into the
   archive or use `-C DIR`.
3. `halting: N consecutive rate-limits` — YouTube cooldown. Wait (hours are
   normal), or add cookies. Nothing was lost.
4. `held by running pid …` — another vodlore command (often cron) is running;
   wait for it. The file `.vodlore.lock` stays when nobody holds it; leave it there.
5. `warning: ... 3 video(s) not in the archive` — a file of yours names videos the archive
   does not have. `vodlore check` says for each what is likely: an older upload of a stream
   that was uploaded again (delete its lines; if places name the old id, put the new one
   there), an unlisted or private video, or a typo. Everything else goes on working.
6. A video's data looks wrong — fix it in `data/overrides.toml`, don't edit the
   database.

## When a page says that a part did not load

One line under the header names the file and why. "no connection" is the visitor's network
or your web server being away. "not there" after an upload means the copy was not
complete: copy `site/` again, all of it. "broken or cut off" is a file that arrived half.
"this page needs a web server" is what a page says that was opened from a folder; use
`vodlore serve`.

The pages can be used by keyboard alone and with a screen reader: the first Tab offers "Skip
to the content", the arrow keys move in the calendar.

## When many people come at once

A page asks for at most six data files at a time. If your web server cannot serve everybody,
let it answer **429** with a `Retry-After` of a few seconds for what lies below `data/`, and
for nothing else. The page then waits, says in one line that the visitor is in a
queue, and goes on by itself. Never refuse the pages, scripts, styles and pictures: without
them nothing can say why.

When the server is away for a moment (**502**, **504** or no answer), an open page says "Quick
maintenance, brb in a few. No need to reload." and goes on by itself; after ten minutes there is a
button, "Try now". For somebody who opens the site just then your web server has to answer: let it
give out the pages, scripts and styles from its own copies, never what lies below `data/`.

To close the site for a while, answer **503** with a `Retry-After`. The page says "Closed for
the moment. Please come back later." and asks for nothing more.


## The licence, and a made-up archive to try things on

vodlore is under the GNU Affero General Public License, version 3 or later: anybody may use,
change and sell it; who passes it on, or runs a changed version for others over a network,
offers its source under the same licence. **The website it writes is yours without any
condition**: no source, no notice, no name of the tool (`LICENSE-EXCEPTION`). Only the map
programs, the font and the icons need their notices. Every export writes them to
`vendor/LICENSES.txt`, and the map page links to it; leave that file where it is.

`make demo` in a checkout builds the archive of a streamer who does not exist into
`demo/`, in about ten seconds, and then says how to look at it. Nothing in it is anybody's
life, so it is the place to try a setting, and what to show to somebody who has not
decided yet.

## What lands next

- **What happened on a day** — pressing a day on a trip's page shows its chapters.
