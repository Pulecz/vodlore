# vodlore tutorial — a 30-minute practice archive

An archive is just a folder, so the safest way to learn is a throwaway one:
build it, poke it, delete it. The exact same steps without the limits start
your real archive afterwards.

Prerequisites: `uv`, `yt-dlp` on PATH (see MANUAL.md). Check with:

```
vodlore check   # run it anywhere later too — it's the doctor
```

## 1. Create the practice archive

```
vodlore init practice/
cd practice/
```

Look around: `vodlore.toml` (config), `archive.db` (the database), `data/`
(where subtitles and metadata will land), `.gitignore` (in case you want git
here later — your call, vodlore never runs git).

## 2. Point it at a channel

Use a real VOD channel; a smaller one keeps the tutorial quick. Either run

```
vodlore setup
```

and give its link in the first step of the page that opens (the other five can be
skipped), or edit `vodlore.toml` by hand:

```toml
[channel]
urls = ["https://www.youtube.com/@SomeStreamerVods/streams"]
```

## 3. Discover the videos

```
vodlore discover
vodlore status
```

`discover` is fast — it only lists the channel. `status` now shows the total
and everything `pending`.

## 4. Fetch a small batch

```
vodlore fetch --limit 10
vodlore status
```

Watch `data/info/` and `data/subs/` fill up. The `--limit` is the habit to
build: the first full load of a big channel is days of polite batching (YouTube
rate-limits; vodlore sleeps between calls and halts cleanly when told off —
re-running always resumes where it stopped).

## 5. Query the title and time axes

```
vodlore videos --year 2024
vodlore videos --title "day 1"
vodlore videos --date 2024-03-01..2024-03-21
vodlore videos --undated
```

`--title` also matches chapter titles.

## 5b. Index and search what was SAID

```
vodlore index
vodlore search "bear spray"
vodlore search "day off|rest day" --year 2024 --limit 20
```

`index` only processes new/changed videos — running it again does nothing.
Each search hit is a youtube-id + timestamp + spoken context; accents don't
matter (`cafe` finds café). Drop a hand-corrected `.srt` into `data/subs/`
and the next `index` picks it up automatically — that's the whole workflow
for fixing bad auto-captions.

## 6. Fix something by hand

Pick a video id from the listing and create `data/overrides.toml`:

```toml
[videos.<the-11-char-id>]
title = "my better title"
date = 2024-03-02
```

Overrides apply on the next mutating run:

```
vodlore fetch          # empty batch is fine — it still syncs overrides
vodlore videos --title "my better"
```

Now break the file on purpose — misspell a key (`hiden = true`), run
`vodlore fetch` again, and read the warning: the file is skipped as a whole,
named precisely, and nothing was half-applied. Fix it back. That is the safety
model for every hand-edited file in vodlore.

Words and maps are easier to fix on a page:

```
vodlore admin
```

Press "Streams", then "Subtitles", choose a stream, press the pencil beside a line, correct a word, Enter.
"Start" now shows the change with an "Undo". Press it, and look into `data/fixes/`: the
file is gone, and the caption file was never touched.

## 7. (Optional) Ingest instead of fetch

If you already have yt-dlp downloads somewhere:

```
vodlore ingest ~/Downloads/some-vods/
```

Same rows, no network. Mind the warnings about `.part` and `.f251`-style files
(MANUAL.md explains them).

## 8. Group a trip, publish the site, look at it

```
vodlore collection seed mytrip --date-range 2024-03-01..2024-03-21
$EDITOR data/collections/mytrip.toml     # prune the suggestions, fix days
vodlore export
vodlore serve                             # -> http://localhost:8000
```

Click around: type a word into the field and press Enter, and the Words page shows every
place where it was said (`?q=…` URLs are shareable). A square of the calendar filters by
week, the buttons above the list by year, trip, country and language. On the Trips
page press a day to see its chapters.
Play a moment and press **Keep**, or put a tick at some lines of the Words page and press
**Keep these**: they go into your own list on the Moments page, which plays
one after another and is shared as a link.
`vodlore export --dry-run` right after should report zero work. Then check
your cleanup score:

```
vodlore todo
```

Want a supercut? Preview the matches for free, then let it download just
those few seconds per clip (needs ffmpeg):

```
vodlore super hello --demo          # what would it cut? (+ YouTube deep links)
vodlore super hello -o hello.mp4    # fetches only the matched clips, then bakes
```

## 9. Throw it away

```
cd ..
rm -rf practice/
```

That's the whole blast radius of an archive.

## 10. Start the real one

Same steps in a fresh directory — then put ONE command in cron and forget it:

```
0 */6 * * *  cd /path/to/archive && vodlore update --limit 200
```

That single line drains the backlog politely over days and keeps the site
fresh forever after. Then:
back up `archive.db` + `vodlore.toml` + `data/subs/` + `data/overrides.toml`
from day one — the database is permanent (see MANUAL.md "Backups").
