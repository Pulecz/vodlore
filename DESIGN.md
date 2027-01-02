# vodlore - Design

Living design record + decision ledger. Source of truth for WHAT this is, WHY it is that
way, and what is still UNDECIDED. When "why does it not do X" comes up, the answer is here
or gets added here.

Related documents: `POSTMORTEM.md` (lessons), `JOURNAL.md` + `docs/journal/` (per-chunk
teaching entries with ledgers), `spikes/` (PASS/FAIL prototypes), `TASKS.md` (work from
rulings), `TODO_human.md` (the owner's queue), `CLAUDE.md` (session rules),
`docs/MANUAL.md` + `docs/TUTORIAL.md` (operator docs; must never claim more than this
file backs).

Status legend: DECIDED (D-nnn, date), PROTOTYPE (exists, unvalidated), UNDECIDED (open
question or spike named), REJECTED (reason), TO FILL (owner input needed). Section
headings may still carry `[draft]`; that means UNDECIDED in the legend above.

Decisions are cited by id (`D-nnn`, ledger near the end), never by section number.
The revision history that produced them (rev 2 to rev 12) is kept as Appendix A.

## 1. Why this exists, honestly

A streamer's YouTube VOD channel holds years of streams: thousands of videos, tens of
thousands of hours. Nobody can answer "when did they say X", "what happened in March
2024" or "show me every time they said Y" from YouTube itself. vodlore turns one channel
into a searchable static site with three axes (title/name, location, time) and all
their combinations, plus command-line search and supercuts.

Pipeline: `init` -> `discover`/`fetch` (or file ingest) -> `index` -> `export` -> static
site. New streams are added later; only new or dirty videos are reprocessed. Trips and
series are collections; only some carry GPS. Output is white-label.

Searches: for the tool as a whole, one on 2026-12-25, long after the first line was written:
programs that search the captions of a channel, on the web and on GitHub, each read in its
README, none installed. Nothing found makes a site for visitors out of one channel, with
trips and days. vodlore succeeds the owner's own wayword (section 2). For the places and
achievements of section 19: eleven web searches on 2026-11-10 (travel trackers,
country-counting clubs, visit rules, place-list licences), each query and its findings in
`RESEARCH_travel_trackers.md`.

| Existing option | What it gives | Where it stops |
|---|---|---|
| YouTube search + transcript panel | per-video transcript, title search | no cross-video word search, no time axis, gone when a video is removed |
| yt-dlp + grep over subtitle files | finds a word in files on disk | no index, no timing merge, no site, rolling-duplicate captions |
| wayword (the predecessor, never published) | word map + supercuts for ONE trip | flat files, one instance per trip, no incremental store; hottest word file 4.3 MB at 450 h |
| Fan VOD archive sites (R) | browse by date and title | no spoken-word index, no supercut (claim needs a research doc) |
| [yt-fts](https://github.com/NotJoeMartinez/yt-fts) 0.1.62 | search in the captions of whole channels, by words and by meaning | a command line program for whoever installed it; calls itself abandoned |
| [SubTubular](https://github.com/h0lg/SubTubular) 5.0.0 | the same with a window, and it is kept up | no page for others, no places, no days |
| [Tube Archivist](https://github.com/tubearchivist/tubearchivist) 0.6.1 | a media server that keeps the videos and searches their captions | a server with Docker, ElasticSearch and a login for each visitor; the videos themselves (D-008) |
| [Filmot](https://filmot.com) | a website that searches the captions of millions of videos | somebody else's; no trips, nothing the streamer can take out |
| Search-server stacks (Meilisearch and similar) | fast full-text search | need a backend at runtime; REJECTED (D-011) |

"Why not the predecessor plus a small extension": it was the starting point and its
proven code was copied here. Its flat-file design could not take ~3000 videos
incrementally; that claim rests on the measured numbers in section 3, not on research.

## 2. Place in the ecosystem, non-goals

- **Target**: travel / IRL / event streamers, anyone whose content maps onto places
  and dates. Twitch VODs expire (7/14/60 days by account tier), so the durable norm
  among IRL streamers is a YouTube VOD archive channel: exactly the source vodlore
  consumes. Honest weak fit: a desktop-only streamer gets word + time search but the
  location axis, the differentiator, stays empty.
- **Also serves the solo recorder**: a record-only trip (no stream, no chat); file
  ingest of the recordings plus locally produced SRTs gives words, places, time and
  supercuts. No chat replay means moments stay hand-curated.
- **Scale**: one archive per streamer, one machine. Three kinds of people use it (D-124):
  the fan who watches and finds, the admin who keeps the archive, and the helper whom the
  admin lets correct things (section 24). Multi-channel archives are a non-goal. Accounts
  and a server that strangers can reach were one until D-161: a small program that takes
  suggestions and feedback, and nothing else (section 27).
- **Beta status**: everything through the last designed milestone is a BETA. The first
  production cleanup of a real ~3000-video archive is EXPECTED to force design
  revisions; that feedback loop is the plan. Changes go through this file first.
- **Extension points** (recorded, no plugin architecture yet): platform fetchers,
  suggestion importers, feature-flagged site pages. A plugin story is designed post
  beta, when a second streamer's real needs exist to test it against.
- **Open source**: AGPLv3 (D-014). White-label holds absolutely (D-003).
- **Complexity budget**: it goes to the word index and the incremental pipeline. The
  site stays dumb static files.

Non-goals:

- Search servers: REJECTED (D-011). The published site has no backend to query;
  FTS5 sees one document per video (~2700), answers in milliseconds, and is itself
  only an optional accelerator over the sufficient `postings` table.
- Bulk VOD download: REJECTED (D-008). Metadata and captions only; clip-range fetch at
  supercut time is in scope; full VODs stay operator-supplied via `local_path`. The sound
  alone, one stream at a time and deleted after use, may be loaded for speech recognition
  (D-126, section 25).
- Satellite basemaps from a third party: REJECTED (D-004, they force a consent banner). A
  self-hosted picture is in scope (D-080).
- Playing moments in mpv, and supercuts with captions or a map inset: REJECTED (D-083).
- Live-stream interaction of any kind (post-hoc principle, section 19).
- Publishing prep (CI, public README) and phrases-everywhere client search without a
  content word: out of scope for now.
- Translating everything into any language: post v1 (D-042). The design must not
  block it.

## 3. Owner constraints (measured, 2026-10-01)

Every capacity claim elsewhere cites this section.

- **People**: one owner, who is operator and reviewer; code is written in sessions and
  read by the owner through the journal. The eventual admin of a real deployment may
  be an amateur meeting the tool for the first time (section 9).
- **Machine**: one Linux workstation (Arch), one ordinary connection.
  External tools: `yt-dlp` (git build), `ffmpeg`/`ffprobe`, `deno`, `tidy`, the owner's
  `vid2text` speech-recognition wrapper.
- **The first real channel** (`practice/`, gitignored; not the final archive, D-040):
  some thousand videos, a quarter of them with captions on 2026-10-01. It is a re-upload
  channel: every fetched video is `live_status=not_live`, so YouTube's timestamp is the
  upload time. Every title carries the recording date, most as a prefix, the others as a
  suffix. Nearly all is spoken in one language; a few tracks are labelled with another one
  and bilingual.
- **Archive size**: 3.2 GB at 716 tracks (subs + info + DB + exported site). Index run
  over 706 videos: 21.2 M tokens, 122,000 distinct words.
- **Throughput seen**: 566 caption fetches in one hour (2026-09-18) without a refusal;
  auto-TRANSLATED tracks passed about 1 request per 2 minutes by day on 2026-10-01
  and failed 11 times out of 13 that night (spike S1); no sustained rate known.
  The 2026-11-10 backlog fetch was refused silently from 21:45 on (defect D15). On
  2026-12-12, right after a yt-dlp update, `fetch --retry-none` asked 1319 videos in
  73 min: 12 refusals, never 3 in a row.
- **Export, measured 2026-10-01** on a copy of the practice DB (726 indexed videos,
  21.9 M tokens, 123,000 words; NVMe, ext4): first export 58.0 s, peak memory
  0.64 GB, 128,083 files, 1.4 GB. Before T-017 the same export took 511.2 s and
  2.69 GB. An export or a dry-run with nothing dirty: 1.1 s.
- **Full size, measured 2026-12-23** on an emptied copy of the practice DB (spike S3:
  1968 indexed videos, 54 M tokens, 200,000 words; same drive, PC under load): index
  642 s, 0.16 GB; `export --full` 221 s, 0.74 GB (317 s and 2.86 GB before D17 was
  fixed), 217,240 files, 4.1 GB with 1.7 GB of tiles; one new stream 8.6 s to index and
  107 s to export, 0.58 GB; an export with nothing dirty 3.5 s.
- **Disk**: `practice/` was 4.6 GB at 726 tracks on 2026-10-01: caption files 2.5 GB,
  info files 0.45 GB, DB 0.21 GB, site 1.4 GB. A straight-line projection to 2700 videos
  was about 17 GB, too tight for the disk as it was then (UNVERIFIED: it assumes old
  streams are as long as recent ones). Flagged in H-1; open question O-10. Measured
  2026-12-12 with every video asked: `practice/` is 14 GB (caption files 6.2 GB for 1968
  videos, 3.15 MB each; info files 1.2 GB; DB 0.55 GB; site 4.6 GB; the tile files are
  mostly hard links to wayword's), and the disk has room for it. Caption files stay
  uncompressed (D-075).
- **Calibration from the predecessor**: 1061 h -> 1.66 M indexed occurrences (about
  1565 per hour); about 2200 raw tokens per hour; hottest per-word file 4.3 MB at
  450 h. Target scale: ~3000 videos, 15-25 k hours, ~31 M occurrences.

## 4. Design principles

1. **What was SAID is the product.** The index holds the original speech, with real
   timing (D-033). Anything derived (translation) is marked as derived.
2. **Files are canonical for everything a human edits** (subtitle files, collection and
   override TOMLs). The database is the incremental store and a cache of derived data.
3. **Static, white-label, zero third-party** on the publish side (D-002, D-003, D-004).
4. **Incremental and resumable.** Status columns are the checkpoint; an interrupted or
   halted run loses nothing and resumes where it stopped.
5. **Fail loudly.** Every error names the file, the line and the fix; no silent
   fallbacks. A failing video is parked, never allowed to block the queue (D-034).
6. **The owner runs full-scale real-data work** (D-039). Sessions prepare exact
   commands and run only small local smokes, unless the owner hands an `H-n` over:
   the session then runs it after a backup and a scratch run. A run that goes to
   YouTube with the owner's cookies stays the owner's (D-072).
7. **No tier 2 code without a section here; no tier 3 code without a PASS spike.**
8. **A recorded defect or diagnosis cites its evidence** (`path:line`, or a command and
   its output) or is marked UNVERIFIED. Network failures are diagnosed by probes that
   change one variable and control request order (earned by the 2026-10-01 postmortem).

## 5. Domain model

- **Archive** = one directory per streamer: `vodlore.toml`, `archive.db`, `data/`,
  `site/`. Relocatable as a whole (D-040); never rebuilt from scratch (D-010).
- **Video** = one row, permanent integer id (the export-wide key) plus `youtube_id`.
  Carries a recording date with its source, a caption status, and two dirty bits.
- **Caption track** = one file per video in `data/subs/`, in the original spoken
  language; a hand-edited SRT beside it wins. Translated tracks are a planned second
  class of track (section 20).
- **Words** = the fold of every token in every track; `postings` say which video holds
  which word how often; per-video token blobs keep raw text and timing.
- **Collection** = operator-curated set of videos (trip or tag) from a TOML file; a
  video can sit in many; day/part are per collection; trips may carry geo.
- **Export** = deterministic static files derived from the above; only what changed is
  rewritten.

## 6. Architecture

| Block | Location | Tag | Notes |
|---|---|---|---|
| CLI dispatch | `src/vodlore/cli.py` | KEEP | argparse only; `usage.py` has the help and the manual page (D-249) |
| Archive context | `src/vodlore/archive.py` | KEEP | root resolve, config, lock, init |
| Store | `src/vodlore/db.py` | KEEP | schema, migrations, date chain (D-038) |
| Overrides | `src/vodlore/overrides.py` | KEEP | files-canonical full sync |
| Collections | `src/vodlore/collections.py` | KEEP | smoked with one real trip only |
| Reports | `src/vodlore/report.py` | KEEP | status, videos, todo, search, check |
| Fetch | `src/vodlore/fetch.py` | KEEP | discover, combined fetch, clip fetch; clip exactness verified on one yt-dlp version |
| Ingest | `src/vodlore/ingest.py` | UNVALIDATED | unit-tested; no real-archive run recorded |
| Caption parsers | `src/vodlore/subs.py` | KEEP | copied, pinned by tests |
| Matcher | `src/vodlore/search.py` | KEEP | copied + DB prefilter |
| Tokenizer | `src/vodlore/tokenizer.py` | KEEP | rule + REV; JS mirror in `site/wordlib.js` |
| Token blobs | `src/vodlore/tokens.py` | KEEP | zlib + JSON codec |
| Indexer | `src/vodlore/indexer.py` | KEEP | 706 real videos, 21.2 M tokens |
| Export | `src/vodlore/export.py` | KEEP | 1968 real videos, 217,240 files, equal to the archive built in pieces (S3); a full export peaks at 0.74 GB (B-6) |
| Supercut | `src/vodlore/supercut.py` | KEEP | bake verified on real clips; `.edl`/`.xml` on a real local VOD untested |
| Preview server | `src/vodlore/serve.py` | KEEP | Range + gzip |
| Site validator | `src/vodlore/checksite.py` | KEEP | tidy hard gate |
| Output helpers | `src/vodlore/ui.py` | KEEP | rich console + progress |
| Geo | `src/vodlore/geo.py`, `trips.py` | KEEP | built in M5, section 21 |
| Diary | (not written) | UNDECIDED | designed, section 19; T-038 |
| Site shell | `site/` | KEEP | three pages in the house look (D-064) |
| Tests | `tests/` | KEEP | pytest, deno parity, real-browser suite |

Known defects (as of tag `v0.4.0`; each is a task or a spike, none fixed silently):

- **D1** Every date on a re-upload channel is the upload time labelled `'stream'`.
  Evidence: `src/vodlore/db.py:154` takes `release_timestamp or timestamp` and returns
  `'stream'`; in `practice/` all 756 info files are `live_status=not_live`, and 127
  fetched videos have a title year different from their `stream_date` year. FIXED by
  T-001 (journal 0006, D-038).
- **D2** When a video has two caption files, the alphabetically first one wins, so a
  stale `<id>.en.json3` shadows a newer `<id>.ko-orig.json3`. Evidence:
  `src/vodlore/fetch.py:368-372` (`sorted(glob)`, first match per extension); hit
  during the rev 12 repair, worked around by deleting two files. Also live in
  `practice/` on 2026-12-12: an auto-dubbed English stream indexed from its German
  dub. FIXED by T-003 (journal 0018, D-065).
- **D3** Clip fetch halts on the first 429 while the caption fetch tolerates N in a
  row. Evidence: `src/vodlore/fetch.py:437` raises `RateLimitHalt(1)`. FIXED by T-004
  (journal 0016).
- **D4** Clip fetch shows count and elapsed time but no byte progress; a slow clip
  looks frozen. Evidence: `src/vodlore/supercut.py:458`; journal 0002 ledger.
  FIXED by T-006 (journal 0016).
- **D5** Home-page heatmap cells are 3 px wide: fine for the browser tests, poor for
  people. Evidence: `site/app.css:259`; journal 0000 ledger. FIXED by T-012
  (journal 0029, D-079).
- **D6** Speech in another language inside an English-labelled stream is missing from
  the captions. Evidence: 80 sampled English-labelled tracks, 2,296,876 words, 0
  in another script; tracks labelled with another language are half English. This is a
  YouTube limit, not a vodlore bug; spike S2 decides whether it is recoverable.
- **D7** `make check-site` passes with a tidy warning (`<a> proprietary attribute
  "aria-current"`, `site/index.html:16`). Harmless. FIXED by T-012 (journal 0029): the
  check drops that one line, which is valid HTML, and fails on any other warning.

Found by the owner's first export at real vocabulary (2026-10-01, 726 indexed videos;
D10 to D13 FIXED by T-017, journal 0009, D-047):

- **D10** Stopword word files were exported although section 15 says they are not and
  the page cannot reach them. Evidence: the old `_sweep` had no stopword filter; the
  index shards leave stopwords out (`_emit_word_index`), `site/words.js` `shardEntry`
  is the only way to a word file. 10,389,726 of 21,943,524 occurrences (47.3%) and
  1382 files were stopwords.
- **D11** Peak memory 2.69 GB against the 500 MB bet of section 15. Evidence: the
  owner's run (`2687548 KB max RSS`) and the scratch baseline; one Python list and
  one string per occurrence, 11.3 M occurrences in year 2025.
- **D12** One SQLite commit, and so one fsync, per exported file. Evidence: 400
  single-row commits took 1.48 s on the owner's disk (3.69 ms each), 400 rows in one
  commit 4 ms; the same export took 108.8 s in memory-backed /tmp and 511.2 s on
  disk. Also every emitted file was read back and hashed although `export_state`
  already held its sha.
- **D13** One SQL variable per dirty word in `IN (?,?,...)` lists. Evidence:
  `sqlite3` limit 250,000 on this machine; 123,000 words at 726 videos, growing about
  1000 per 10 videos. Not yet hit; a test now exports under a limit of 50.

- **D8** A word file name had no length bound: a 649-letter word became a 656-byte
  name and the export died with `OSError: [Errno 36] File name too long`. Evidence:
  the owner's traceback; `max(length(slug))` = 656 in `practice/archive.db`; the old
  `slugify` did not cut the readable part. FIXED by T-016 (journal 0008, D-046).
- **D9** 11 pairs of words shared one slug, so one word's file silently overwrote the
  other. Evidence: `SELECT slug FROM words GROUP BY slug HAVING count(*)>1` = 11
  groups, all of the form `w_<6 hex>`; 14,883 words with no ASCII letter share the
  readable part `w`, and a 24-bit hash collides among that many. FIXED by T-016.
- **D14** After an index shard splits, a word whose readable slug part is one
  character is listed in `index-<c>_.json` by the build but looked up as
  `index-<c>.json` by the page. Evidence: `src/vodlore/export.py` keys the split by
  `slug[:2]`, `site/wordlib.js` `shardNames` returns one name for a one-char clean
  form; 15,045 such words in `practice/` (all Hangul words are among them). Latent:
  the largest shard is 166 KB against a 1 MB split threshold. FIXED by T-018
  (journal 0020, D-067).

Found reading the owner's backlog fetch of 2026-11-10 (2015 videos asked):

- **D15** A refused player request was stored as "no captions". Evidence: 1280 of
  the 2015 came back `none`. 895 of those info.json files list no playable format
  (763 an empty list, 132 storyboard images only) and no caption tracks, while all
  40 earlier `none` videos list streams. 365 videos got captions in the 15 minutes
  before 21:45, and 24 in the 15 after. `fetch` passes `--ignore-no-formats-error`,
  so the refusal exits 0, and `_apply_success` took "no caption file" for "no
  captions". The other 425 list streams but no captions; 15 of them are lake-2023
  videos that wayword holds captions for, so some are refusals too, undetectable
  locally. FIXED by T-029 (journal 0023, D-070); all 1320 rows heal with `fetch
  --retry-none` (H-1). Healed 2026-12-12 (journal 0026): of the 1319 asked again,
  507 came back with captions, 799 list streams and no caption track at all, 12 were
  refused again (parked) and 1 is unavailable. The 1320th row is a video removed from
  YouTube, which the fetch no longer asks about.
- **D16** A video whose only captions are uploaded by the channel (no automatic
  track) is stored as "no captions": `fetch` passes `--write-auto-subs` and never
  `--write-subs`. Evidence: 1 of the 799 `none` rows of 2026-12-12 lists an uploaded
  `en` track. Not fixed: asking for uploaded tracks by language collides with D-033
  (a fixed language brings machine translations), and it is one video.
- **D17** FIXED 2026-12-23 (D-085): a first export or `export --full` peaked at 2.86 GB of
  memory at full size, over the 2 GB budget of spike S3. The cause was the phrase counters
  behind `ngrams.json`, a file no page read. Without them it peaks at 0.74 GB (B-6).

## 7. Archive layout & config

**The cwd is the archive** - vodlore is an installed package, the operator picks any
directory per streamer. `vodlore init .` creates `vodlore.toml`, `archive.db`, and
`data/{info,subs,clips}/`; every command runs from inside that dir (`-C DIR` git-style
escape hatch; no parent-directory walking). Optional dirs appear when their feature
is used: `data/collections/` (collection TOMLs, M3), `data/overrides.toml`
(per-video overrides, M1), `data/chat/` (chat replays, M7), `data/diary/`
(diary TOMLs, M7).

`vodlore.toml` (TOML - stdlib `tomllib`), schema sketch:

```toml
[channel]
urls = ["https://www.youtube.com/@streamer/streams"]  # discover input(s)
sub_lang = ".*-orig"    # yt-dlp --sub-langs expr; default = original spoken language

[parse]                 # part of parse_fp - changing these re-indexes
collapse_gap = 0.5      # a word right after itself within N seconds counts once
censor_token = "[censored]"
# stopwords = "path/to/custom.txt"   # default: packaged stopwords.txt

[export]
gzip = false            # opt-in .gz siblings for nginx gzip_static
ctx_pad = 1.5           # seconds around a hit in `vodlore search`

[site]                  # white-label: ALL branding comes from here
title = "..."
# footer = "..."
# streamer = "Mara"    # whose streams these are, with streamer_page = "https://..." (D-202)
# made_by = "Sam"      # whom to tell when something should go (D-149)
# [site.colors]         # any page colour by token name, both themes (D-078)
# accent = "#4ea1ff"    # one theme: [site.colors.dark] / [site.colors.light]

[features]              # page gates -> meta.json

[ytdlp]
extra_args = []         # PO-token / rate workarounds, passed through
# cookies = "cookies.txt"  # Netscape export, archive-relative; --cookies overrides
sleep_min = 0.5         # random inter-call sleep window (0.2/0.8 with cookies)
sleep_max = 2.0
halt_after_consecutive_rate_limits = 3
retry_none_days = 14    # 'none' rows younger than this auto-retry (caption lag)
error_attempts = 5      # consecutive failures before 'unavailable'
```

Disk footprint: `archive.db` ~0.7-1.2 GB incl. FTS; `data/info` + `data/subs` a few
GB. **Videos are never stored** - only optional operator-supplied `local_path` files
and the bounded, deletable `data/clips/` supercut cache.

- **Path portability** (D-040): every stored path (`subs_path`, `info_path`,
  `export_state` paths, config `stopwords`, `cookies`) is **relative to the archive
  root** - the directory can move to another place or machine and everything still
  resolves; a test moves an exported archive and requires `check` clean, the same
  search results and an empty `export --dry-run`. Moving the folder is how a practice
  archive becomes the real one; nothing is refetched.
  Exception: `local_path` may be absolute (VODs often live on another drive);
  relative preferred when possible. A relative one counts from the archive, never from the
  folder a command was started in: `archive.video_file` answers for the question of D-199,
  for clips and for supercuts, so all three mean the same file.
- **Backup matrix**: back up `archive.db`, `vodlore.toml`, `data/subs/` (hand-edited SRTs
  are irreplaceable), `data/collections/`, `data/geo/` (D-057), `data/overrides.toml`,
  `data/fixes/`, `data/private.toml`, `data/diary/`, `data/checks/`, `site/extra/`.
  (One exception in it: the pictures of `scripts/team_page.py` show the site of one
  day, so an export that changes the data removes them, `export.outdated`.)
  Rebuildable, skip:
  `data/info/`, `data/chat/` (re-fetchable), `data/clips/` (cache), `data/tiles/`
  (re-cut), `site/data/` (re-export).
- **Site assembly**: `export` writes `site/` INSIDE the archive dir - it copies
  in the page shell packaged with vodlore (html/js/css; white-label values enter
  ONLY via meta.json), emits `site/data/`, and leaves `site/extra/` (operator
  assets: recap SVGs/videos, custom css) untouched - the deletion pass manages
  only export_state-tracked paths. Deploy = rsync `site/`.
- **Locking**: one `.vodlore.lock` per archive covers ALL mutating commands
  (update/fetch/index/export/collection import). The system holds it (`flock`) and lets go
  when the program ends, however it ends, so no lock is ever stale; the file stays, empty.
  Read-only commands (search, status) run lock-free. Cron `update` + a manual
  `index` cannot race.
- **Upgrades**: schema migrations run automatically at DB open
  (`PRAGMA user_version`, stepwise). Unknown config keys warn, never fail.

## 8. Collections - curation workflow

Membership is **operator-curated, files-canonical**. YouTube playlists are messy
(wrong order, missing parts, stray videos) - organizing video ids is the user's
job, not the channel's. This is the operator's single largest task; the tooling
makes it seedable, never automatic.

- **Source of truth**: `data/collections/<slug>.toml` - `title`, `kind` trip|tag,
  `color`, `sort`, then ordered `[[videos]]` entries: `youtube_id` + optional
  `day`/`part` (maps 1:1 onto `video_collections`).
- **Seed from a playlist**: `vodlore collection seed river-2025 --playlist <URL>`
  -- flat yt-dlp scan writes a STARTER toml with ids in playlist order; the
  operator hand-edits from there. The source may be a dedicated trip playlist
  (one of the trips has one) or a generic bucket like "2024 March" that
  merely CONTAINS the trip - **pruning starter entries is normal, expected work**
  (editor in one window, YouTube in the other: this video = Day 1, this = Day 2,
  Day 3 = two videos as part 1/2 ...). The toml stores its source `playlist` URL
  for provenance. Re-running the same command = **sync**: new playlist ids are
  appended as commented-out suggestions; hand-curated entries are NEVER removed
  or reordered; `sync = false` in the toml opts out entirely (for generic
  playlists sync is pure noise).
- **Day auto-numbering helper**: consecutive `stream_date`s suggest Day 1..N;
  operator overrides in the toml (multi-part days: `part`).
- **Out-of-channel ids** (collab VOD on another channel): warn by default and
  skip; `--adopt` inserts the video row and it flows through fetch like any other.
- **Geo attachment** (M5): `vodlore geo import <slug> route.gpx` - routes/anchors
  are always collection-scoped, referenced by the same slug. **GPX is the primary
  format** (.kml and .geojson also accepted); multi-track files (e.g. a converted
  Google-Maps link holding 3 routes) map tracks -> days by the `Day N` in each track
  name, or a `days.toml` override per track or per file (section 21).
  **Route authoring: gpx.studio is THE supported tool** - open source, no account,
  click-to-draw and edit, exports GPX. Alternatives for the admin preparing a per-trip
  path: Google My Maps (draw -> export KML),
  mapstogpx.com / gmapstogpx.com (convert an existing Google-Maps directions
  link -> GPX), and for streamer-recorded tracks - the best source, handed over
  after the trip - GPSLogger (Android, FOSS, battery-light) or OSMTracker.
  Slug rename = cheap but real re-export of that collection's facet/geo files
  (slugs are in URLs). Slugs validated `[a-z0-9-]{1,64}` at import (they live in
  paths and URLs).
- **Import**: every `update`/`index` run fully re-reads the tomls (they're tiny)
  into `collections` + `video_collections`; membership diffs mark affected videos
  `export_dirty` - an edit becomes visible on the next update tick, no separate
  trigger. Same files-canonical pattern as subs/diary. The site's collection
  facet needs membership at **M3** (not M5 as implicitly before); geo import
  stays M5.
- **Adopt scope**: the archive stays single-streamer. An adopted collab VOD is an
  ordinary row (its channel_name visible on the video entry); facets never group
  by channel; multi-channel archives are out of scope.

## 9. Curation at scale & admin UX

The realistic admin inherits **many years / ~3000 videos the streamer's team barely
organized**, and may be an amateur meeting this tool for the first time. Cleanup is
weeks of part-time work; the tooling must make it bulk-friendly, resumable, and
safe to get wrong.

- **Seeding beyond playlists**: trips are contiguous date runs, so
  `collection seed <slug> --date-range 2024-03-01..2024-03-21` is the backlog
  workhorse; `--title-match "korea day"` (accent-folded substring over titles)
  covers series conventions. Every seed variant writes the same starter toml -
  suggestions only, the admin curates.
- **Progress visibility**: `status` includes curation stats - videos in >=1
  collection vs uncategorized (per-year breakdown), trips defined / with geo,
  undated and unavailable counts. Weeks-long cleanup needs a visible score.
- **`vodlore todo [--year N]`** - the cleanup scoreboard: unreviewed videos
  grouped year -> month with counts, each row id/date/title/duration. Built for
  the real backlog plan: organize EVERY uploaded vod, newest year first, month
  by month, back to the first upload. overrides.toml `reviewed = true` marks
  "seen, deliberately in no collection" ("nothing special that day") - todo
  counts only unreviewed, so done-state = empty todo, NOT
  everything-in-a-collection.
- **Backlog workflow** (the intended order): (a) named trips first via
  playlist/date-range seeds; (b) rough sort newest-first by month - only the
  critical when/where; most vods match their title/description so seeds do the
  bulk, the rest is manual; (c) deep pass later on interesting/popular videos
  (moments, challenges, day/part polish); (d) steady state: a new video flows
  in automatically (words + date searchable day one) and costs at most one toml
  line if it belongs to a trip.
- **External categorization interop `[draft - M3]`**: `vodlore suggestions
  import <file>` - JSONL rows `{youtube_id, collection, confidence, note}`
  appended as commented-out suggestions into the target collection tomls; the
  admin confirms by uncommenting. Producer is any external tool or script of
  the operator's choosing (e.g. a video-summarizer pipeline); vodlore only
  defines the file format and never calls external services itself.
- **`data/overrides.toml`** - the files-canonical source for per-video manual
  fields (date_override previously had no file source): `[videos.<youtube_id>]`
  with `hidden` (dupes/re-uploads: excluded from export, still indexed - cheap to
  flip back), `date`, `title`, `local_path`, `note`. Re-read every update run
  like collection tomls.
- **Mistake recovery**: `init` writes a `.gitignore` (archive.db, data/info,
  data/chat, data/clips, site/data, and what names a private place, D-171)
  but **vodlore never runs git** - no
  automated init/add/commit (automated git + an amateur admin = complexity
  trap). Using git on the archive is recommended and documented in MANUAL.md;
  it stays entirely the admin's own action. TOML import is forgiving: a broken
  file is skipped LOUDLY (file, line, did-you-mean) and never half-applied; the
  DB keeps the previous good state. You cannot break the archive by editing
  tomls.
- **`vodlore check`** (M1) - doctor command: validates config + every toml + DB
  integrity + external tools present (yt-dlp/ffmpeg, versions). The amateur's
  first debugging step. **`export --dry-run`** (M3): lists would-write /
  would-delete (cheap via the sha gate) - trust before the first real export.
- **Error-message principle**: every error names the file, the line, and the fix;
  unknown keys get did-you-mean. `init` refuses a non-empty directory without
  `--force`.
- **No admin page (D-099)**: sorting videos and places is done by commands that write the
  TOML files (`suggestions import`, `places confirm`), so the preview server stays
  read-only. Settings are the one exception, a page of its own command (section 23).
- **Curation edge cases**: day-number gaps are legal (rest days - auto-numbering
  must not assume contiguity); dateline/timezone shifts mid-trip -> `date` +
  `day` overrides; a collection toml referencing an unknown youtube_id warns and
  goes on, one line per file; `check` tells an older upload of the same day from an unlisted
  video and a typo;
  `[Private video]`/`[Deleted video]` playlist entries are skipped by seed with a
  note; single-admin assumed - the toml layer can be shared via git, the DB
  stays on one machine.

## 10. Documentation & onboarding

The admin is not the developer. Docs are product, not publishing prep (README/CI
stays out of scope):

- **`docs/MANUAL.md`** - operator manual: concepts (an archive is just a folder;
  collection, trip, day/part, override), command reference, workflows,
  prerequisites (Linux/macOS, uv, yt-dlp, ffmpeg). **Milestone gate: a milestone
  is not done until its manual section exists.**
- **Developer-side record** (D-026, D-035; not operator docs): this file with its
  decisions ledger; `JOURNAL.md` + `docs/journal/NNNN-*.md`, one plain-English entry
  per work chunk (what and why, the Python/JS idioms used, files walked, assumptions +
  risks ledger, how to verify), committed with the code it describes (D-037);
  `POSTMORTEM.md`, which turns a broken ledger line into a change here; `TASKS.md`
  (work born from rulings) and `TODO_human.md` (the owner's queue, D-039); `spikes/`
  (one risk, one PASS/FAIL verdict, code never promoted). `make check` verifies the
  cross-references before every commit. Milestone tags (`v0.3.0` = M3, `v0.4.0` = M4)
  are the revert points; created on owner confirmation only.
- **`docs/TUTORIAL.md`** - 30-minute hands-on. Because an archive is a folder,
  the throwaway project is built in: `vodlore init practice/`, real channel with
  `--limit 10`, walk init -> discover -> fetch -> index -> search -> collection seed
  -> export -> serve, look at the site, then `rm -rf practice/`. The same steps
  without `--limit` start the real archive.

**The help fits on one screen (D-249).** `vodlore --help` has the everyday commands on at
most 40 lines, `vodlore --help all` every command in its group with the ones below it,
`vodlore --help NAME` one of them with its options, and `man vodlore` all of that together.
The one line for each command stands in one table, `src/vodlore/usage.py`; the options come
from the parser. `make man` writes `docs/vodlore.1` out of both. A wrong word gets two
lines: what is wrong, with the nearest right word, and where the help is.

## 11. Walkthroughs (living acceptance tests)

1. **First load**: `init .` -> set `[channel] urls=["...@streamer/videos"]` ->
   `discover` (~3000 rows) -> weeks of `update` cron ticks absorb meta+subs+index
   politely. (M1-M2)
2. **Trip curation**: `collection seed river-2025 --playlist <URL>` (dedicated
   playlist or a generic monthly one) -> prune + hand-fix order/days in the toml ->
   draw/edit the route in gpx.studio (or convert a Google-Maps link) ->
   `geo import river-2025 route.gpx` -> next `update` exports the trip facet +
   map. (M3/M5)
3. **Tomorrow's video**: cron `update` discovers it; title+date searchable that
   day; captions lag -> young-'none' auto-retry picks subs up when YouTube has
   them; sits uncategorized (first-class state) until the operator adds it to a
   collection toml. (M1-M3)
4. **Polished SRT drop**: file is dropped into `data/subs/` -> next `index` re-hash
   catches it -> re-index -> affected word pages re-export. (M2-M3)
5. **Clip hunt**: mod asks "when did they say X in Iceland" -> words page, word x
   collection facet -> moment permalink; editor wants a compilation -> `super
   "X" --collection river-2025 -o cut.xml` -> NLE cull, no VODs on disk (clip fetch,
   each moment a file of its own beside the timeline, D-210). (M3/M4)
6. **Deleted VOD**: discover stamps `yt_removed_at`; the next export takes the video
   off the site, words and moments with it; the archive keeps everything, and it returns
   with the video or with `keep_removed` (D-104). Its media is never re-hosted (D-082).
7. **Migration**: the 3 wayword instances import as trip collections; the parity
   gate lists every per-trip word-count difference with its cause (section 21). (M5)
8. **New-viewer funnel**: fan shares a moment permalink -> moments page ->
   YouTube timestamp out-link -> follow. (M7)
9. **Solo recorded trip** (no stream, no chat): ingest a dir of recordings +
   whisper SRTs -> same archive: words/places/time, supercuts; moments
   hand-curated. (M1/M2)

## 12. Pipeline

```
discover --> fetch ------------------> index --> export
(yt-dlp flat   (ONE yt-dlp call/video:    (parse_sub ->    (emit changed
 playlist scan  info.json + auto-subs ->   tokens blob,     static
 or file        videos row, chapters,      postings,        artifacts)
 ingest)        subs_path or 'none')       words, fts)
```

**Combined fetch (rev 6)**: metadata and auto-subs come from the SAME yt-dlp call
(`--skip-download --write-info-json --write-auto-subs`) - two passes over ~3000
throttled videos would double the weeks-long first load for nothing. The columns
stay separate (`meta_fetched_at`, `subs_fetched_at`, `subs_status`) so partial
outcomes are still representable.

Status-column driven (`meta_fetched_at`, `subs_status`, `indexed_at`) + two dirty bits
(`index_dirty`, `export_dirty`). `fetch` batches with `--limit N` + rate-limit sleeps.
Subs statuses:

- `'none'` = YouTube reports no captions. **Auto-captions lag hours-to-days after
  upload** - 'none' rows younger than `[ytdlp] retry_none_days` (default 14) are
  auto-retried every fetch run, so a fresh video is never stranded; older 'none'
  is terminal-but-retryable (`--retry-none`). Age basis = `stream_ts` when known,
  else `first_seen_at` (rev 6): keying on first-seen alone would make a 9-year
  backfill re-poll every captionless OLD video for two weeks - old streams don't
  grow captions, only genuinely fresh videos do.
- `'error'` = transient failure - including a 429 on the subtitle leg alone
  (rev 12); retried automatically next run, AFTER untried rows (batch order
  `fetch_attempts, id`, so a failing row can never block the queue).
  `fetch_attempts` counts consecutive failures; after N (config, default ~5)
  the row flips to
- `'unavailable'` = members-only / age-gated / private - terminal, excluded from
  batches (no infinite retry noise); `--retry-unavailable` forces another try.

Transitions (one place, so nobody invents new ones): `pending -> fetched | none |
error`; `error -> fetched | none | unavailable` (after `error_attempts`);
`none -> fetched | none` (young auto-retry or `--retry-none`); `unavailable ->`
retried only via `--retry-unavailable`. `fetched` never changes status again -
a subs-file re-hash mismatch sets `index_dirty`, not a status change.

Raw info.json stays on disk (`data/info/`); metadata-first means title+time axes
work before any subs exist. A stream crossing midnight dates to its START day
(`stream_date` derivation lives in one db.py helper, pinned by M1 unit tests).

**Which caption file a video is indexed from (D-065)**: one rule, `subs.pick_sub`,
shared by fetch, ingest and the folder tools, ranks a video's files in `data/subs/`:
an `.srt` (a hand edit) first, then the track in the original spoken language
(info.json `language`, read only when a video has several files), then an `-orig`
track over a plain tag, json3 before vtt, then the name. YouTube auto-dubbing adds
an `-orig` caption track per dubbed audio language (practice: one stream with 7),
and the old alphabetical pick indexed a German dub of an English stream (defect D2).
With several `-orig` tracks and no known language the pick is a guess, and says so.

**Hand-edited subs re-dirty via re-pick and re-hash**: every `index` run first
re-applies the pick rule to each fetched video's files (one listdir; a row whose
`subs_path` is not the pick moves to it), then compares the sha1 of each `subs_path` to the
stored `subs_sha1`. A file is read for it only when its size, mtime or ctime is not what
`archive.db.captions` says (D-274); without that file all are read - mismatch sets
`index_dirty`. Together that is the mechanism behind "drop a polished SRT into the
folder and it just re-processes", under its own name or the fetched file's.
Re-running `discover` upserts
new videos (a backfilled 2020 stream included) and stamps `yt_removed_at` on ids that
vanished from the channel. When a scan comes back empty, or more than a tenth of the
archive (and more than five) is not in it, it stamps nothing and says so;
`--many-removed` is the answer when it is true (D-177). Nobody may read that, and who takes
many streams away at once wants them gone. So `videos.missed` keeps the days on which such a
scan did not list a video: on the third day in a row it counts as removed, each video for
itself (D-191). A scan that lists it starts anew, and an empty scan never counts. Until then
`update` does all the rest and ends with an error, which a timer passes on.

**What others wrote is checked where it comes in.** An id is eleven signs, or it is no
id: it becomes the name of files. A title is one line without control characters, a
number is a real one within limits: a day up to 9999, a second below 1,000,000, and a
date that exists. What a file of somebody else says beyond that refuses the file; what
YouTube says beyond that counts as missing. `ui.plain_output` stands around every
command: what it prints reaches the terminal without the signs that a terminal obeys.
Map files are asked for a DOCTYPE by the parser and not by a look at the text. An
`info.json` is read by `db.read_info` alone: a real file, up to 64 MB, with an object in it.
`ui.escape` takes the signs out before it makes the marks of rich safe.

**An archive can come from somebody else, too (D-194).** Two of its lists name files that
this program then writes or deletes. The log of the desk: `edits.WHERE` says which file a
change of each kind writes, and "Undo" refuses every other one. The table of what the export
wrote: a row that leads out of `site/` is left alone, and a warning counts them. A sheet of
frames that takes too long, or says that it is huge, counts as a failed answer and ends no
run. Both servers for this computer hold their port of `::1`, since a browser that opens
`localhost` asks there first. Whether git holds a private file is read from the entries of
its index, in all of its versions.

**One question for each archive (D-199)** `[built 2026-12-30: T-151]`. The settings of an
archive go to yt-dlp, which has options that start programs, and a link in it leads a write
wherever it points. Both are wanted in an own archive. So the first command that fetches,
writes or deletes, the desk and the setup page ask once: is it yours, or from somebody you
trust? Beside it stand every option of `extra_args`, a cookies line, addresses that are not
YouTube's, a translator on another computer, the address that gets the list of the team, a
list of words or videos outside of the folder, links that lead out, and folders that can not
be listed, since a link in one of those still works for whoever knows its name. Options and
folders are all named and nothing is cut off, for the end of a long line is where somebody
would hide something. What stands in the settings is read before the answer, so
`archive.read_settings` takes a plain file of at most 1 MB and no device or pipe. Captions
and info files outside of the archive are never read (`archive.own_file`). The same holds
for everything else that a command without the question reads: a `.gitignore`, a
translation, the first 200 bytes of the cookies file. A packed text in the database is
unpacked to at most 16 MB (`tokens.unpack`), and `serve` packs no file above 64 MB in
memory. A database with a trigger, a view, a virtual table or a computed column that is not
in the schema of this program is not opened at all (D-221): such a part works with the first
write after the yes, and what the question showed is something else a moment later. A test
holds the settings against this list, so a new one that does something with a file, a
program or an address can not be forgotten. The yes lies outside of the archive, by its real
path, in `~/.local/state/vodlore/`. Without a terminal the command stops and names `vodlore
trust`. Search and the other commands that read ask nothing and change nothing (D-215):
`db.look` opens the database as it lies there. Where opening alone would change something,
because it is a link, older, or was not closed, they ask as well, and so does `serve` for a
site with a link that leads out of it; without a yes it hands out only what really lies in
`site/`. `cli.READS` lists them, so a new command asks. `init` answers for the archive it
makes in an empty folder, and for no other. yt-dlp gets its options from here alone (D-214):
`fetch.run_ytdlp` forbids it every settings file, for each call. Also after a yes: a name
from the database that leads out of `site/` ends the export, a stream id that YouTube would
not give ends every command, and an address stands behind `--`.

**Operational reality** (pacing model proven in another tool): YouTube
throttles yt-dlp - the subtitle endpoint hardest. Rules that keep runs healthy:

- **Random sleep between yt-dlp calls**: 0.5-2.0 s unauthenticated, 0.2-0.8 s with
  cookies (authenticated quota is higher). Config `[ytdlp] sleep_min/max`;
  `[ytdlp] cookies` = Netscape cookie file (validated by `check`, hard error
  when missing, `--cookies` per-run override); `extra_args` passes PO-token
  workarounds through verbatim.
- **429 / "Sign in to confirm you're not a bot" = HALT the run**, don't backoff -
  YouTube cooldowns are minutes-to-hours, exponential backoff just burns quota.
  Halt after N consecutive rate-limits (`[ytdlp] halt_after_consecutive_rate_limits`).
  Classification order matters: bot-challenge/rate-limit detection wins over generic
  transient errors ("HTTP Error 429" appears in both marker lists).
- **Captions = the original spoken-language track** (`--sub-langs ".*-orig"`,
  rev 12). A fixed `--sub-langs en` silently requests a machine TRANSLATION
  for any stream not spoken in English; YouTube throttles translated tracks
  (~1 request per 2 minutes measured) and the text is not what was said -
  wrong material for a "where was the word said" index. The archive is
  multilingual by design; the sub filename (`<id>.<lang>-orig.json3`) records
  the language.
- **Subtitle-leg 429 != bot challenge** (rev 12): "Unable to download video
  subtitles ... 429" means the player API answered (the client is not blocked)
  and only the caption download was refused. The row parks as `error`
  (attempt counted) and the consecutive-halt counter still ticks, so a real
  subtitle-endpoint throttle halts the run - with a message naming the
  translated-track cause. Checked BEFORE the bot-challenge markers, whose
  `http error 429` entry would otherwise swallow it.
- **A failed caption download keeps the metadata** (D-086): `yt-dlp` writes no
  info.json when the captions fail, so `fetch` asks once more for the metadata alone. It
  does so only for a video that has none yet, never on a bot check, never when halting.
- **One broken video never aborts the batch** (missing formats, age gate -> row parks
  as `subs_status='error'`, auto-retried next run; `--ignore-no-formats-error`).
  Batch order `fetch_attempts, id`: rows that failed sink behind untried rows.
- **An answer with no playable format AND no caption track is a refusal** (D-070,
  defect D15): the flag above makes a refused player request exit 0 with an empty
  format list or storyboard images only (no format with a video or audio codec).
  The row parks as `error` without counting an attempt and the consecutive-halt
  counter ticks; only an auth wall in `availability` makes it `unavailable`.
- First load is the heavy one - at ~2700 videos, weeks of polite batching is fine
  (incremental + resumable by design). Steady state ~ one new video a day, trivial.
- File ingest is the always-works fallback when YouTube fights back.

**`update`** (built M3): `discover -> fetch -> index -> export` in one
shot, honoring `--limit` budgets, single lock file, meaningful exit codes - the
zero-touch refresh loop: config holds the channel URL, a cron/systemd timer runs
`update`, new videos flow through with no human action. A rate-limit halt exits
nonzero mid-run; the next timer tick resumes exactly where it left off (status
columns are the checkpoint). The published site is a snapshot by design; this
command is how it stays fresh without an operator babysitting five commands.

## 13. Tokenizer (replaces ASCII `WORD_RE` from M2 on)

Streamers are mostly English, but hand-edited SRTs / whisper re-runs bring in other
languages (incl. non-Latin: Korean, Japanese, Arabic). The ASCII `[0-9a-z']+` rule
shreds those (a word starting with u-umlaut loses its first letter; a Czech word with
c-caron splits in two) - replaced by:

- **Normalize** (rev 8): `U+2019 -> '` -> `lower()` -> NFKD decompose -> strip combining
  marks (`\p{M}`) -> NFC recompose (Hangul: NFKD splits a precomposed syllable such as
  U+C548 into conjoining jamo -
  visually identical, byte-different; word keys must be stable bytes). So a word spelled
  with U+00DC or U+00FC indexes and searches as `uber`, one with U+00E9 as `cafe`,
  and the curly-apostrophe spelling of `don't` is the same token. Apostrophe kept (`don't`
  is one token).
  NOT `casefold()`: `casefold(U+00DF)='ss'` while JS `toLowerCase` keeps U+00DF -
  the two runtimes must fold byte-identically or page != CLI counts (U+00DF stays
  U+00DF, searchable as typed). Folding applies to the **word key only** - contexts
  and token blobs keep the raw text.
- **Token rule**: a token is a maximal run of characters whose Unicode general
  category is Letter (`L*`) or Number (`N*`), plus the ASCII apostrophe. Specified by
  CATEGORY, not regex: Python stdlib `re` has **no `\p{}` support** - implement via
  `unicodedata.category` behind a precomputed lookup table (indexing sweeps ~60 M
  chars; per-call category() is too slow). Non-Latin scripts tokenize as
  letter-run chunks - **no CJK word segmentation** (documented limitation; a
  Japanese line is searchable by its contiguous chunks only).
- **Mirror**: site/wordlib.js implements the identical rule - JS `[\p{L}\p{N}']`
  with `/u` selects exactly the same general categories; fold = U+2019-replace +
  `toLowerCase()` + `normalize('NFKD')` + strip `\p{M}`. One shared fixture
  (`tests/fixtures/tokenizer_parity.json`) is consumed by BOTH pytest and the
  deno tests - the rule cannot drift silently. The rule lives in `tokenizer.py`
  (+ its `REV` constant, part of `parse_fp`); indexer, search, and the subs
  ASR-collapse all import it. **Parity-gate correction (rev 8, found during
  M2)**: the wayword corpus is NOT pure ASCII as rev 2 assumed - 24/33
  river-2025 files carry accents (e-acute, o-umlaut and others) that old `WORD_RE`
  shredded (a word starting with one lost its first letter) and the unicode rule now
  indexes correctly, so
  old-vs-new byte-identity is impossible there BY DESIGN. The gate is
  two-part instead: (a) DB pipeline vs flat same-rule counts+slugs
  byte-identical over the FULL corpus (proves the store loses nothing), and
  (b) old-`WORD_RE` identity on the ASCII-only file subset (proves the rule
  is a strict extension). wayword's published site keeps its own counts; the
  M5 import will differ slightly on accented words - an improvement, not drift.
- **Transition**: copied `subs.py`/`search.py` keep the old `WORD_RE` until M2
  rewires them (pinned tests stay green); this section is the spec M2 implements.
  CLAUDE.md's `WORD_RE`/slug footgun entries get updated when that ships. Tokenizer
  changes carry a **rev number** - part of the parse fingerprint below.

## 14. Data store (SQLite, WAL, migrations via `PRAGMA user_version`)

Core decision: **token streams live as one zlib-compressed JSON blob per video** - not
per-token rows (5-10 GB, useless granularity), not parse-on-demand VTT (~1 s x 3000 per
query). Blob = the post-`parse_sub` `[[t_ms, raw], ...]` stream (~100-400 KB each,
~250-400 MB total); `occurrences()`/`context()` run unchanged after decode. Cache keyed by
`subs_sha1` **+ `parse_fp`** - a fingerprint of everything that shapes the blob, format
pinned (rev 8): `cg=<collapse_gap>;next=1;ct=<censor_token>;tok=<tokenizer REV>`
(`next=1`: only a word directly after itself collapses, T-057). Each `index` run treats a
`parse_fp` mismatch exactly like a `subs_sha1` mismatch - auto-dirty; a config tweak is
fully absorbed by the next `index` run, no `--full` needed for correctness. Without the
fingerprint a config tweak silently keeps old blobs and page/CLI counts diverge.

```sql
CREATE TABLE videos (
  id            INTEGER PRIMARY KEY,           -- int id used in ALL exports (bytes)
  youtube_id    TEXT NOT NULL UNIQUE,
  title         TEXT, channel_id TEXT, channel_name TEXT,
  stream_ts     INTEGER,   -- release_timestamp ?? timestamp (NOT upload date), UTC
  stream_date   TEXT,      -- 'YYYY-MM-DD' - the calendar/time-axis key
  date_source   TEXT,      -- 'title' | 'stream' | 'upload-approx' | NULL (undated)
  date_override TEXT,      -- manual 'YYYY-MM-DD' fix (wrong-UTC-day / tz adjust); wins
  yt_removed_at INTEGER,   -- video vanished from the channel; row stays, off the site
  duration      REAL,
  hidden        INTEGER NOT NULL DEFAULT 0,  -- overrides: not exported, still indexed
  reviewed      INTEGER NOT NULL DEFAULT 0,  -- overrides: seen, deliberately uncategorized
  title_override TEXT,     -- overrides.toml manual title; wins in exports/listings
  note          TEXT,      -- overrides.toml operator note (never exported)
  local_path    TEXT,      -- local VOD; NULL = supercut fetches clips on demand (M4)
  info_path     TEXT, subs_path TEXT, subs_sha1 TEXT,
  meta_fetched_at INTEGER, subs_fetched_at INTEGER,
  subs_status   TEXT NOT NULL DEFAULT 'pending'
                CHECK (subs_status IN ('pending','fetched','none','error','unavailable')),
  fetch_attempts INTEGER NOT NULL DEFAULT 0,  -- consecutive failures; N -> 'unavailable'
  first_seen_at INTEGER,   -- discover/ingest upsert time; young-'none' retry window key
  discovered_at INTEGER,   -- set by channel discover only - removed-stamping ignores
                           -- ingest-only rows (a local file need not be on the channel)
  indexed_at    INTEGER,
  index_dirty   INTEGER NOT NULL DEFAULT 1,
  export_dirty  INTEGER NOT NULL DEFAULT 1,
  export_snapshot TEXT   -- v2 migration (rev 9): json {y: effective year, h: hidden}
                         -- written at export; diff next run finds the OLD year/state
                         -- a date-override move or hidden flip must regenerate
);
CREATE INDEX videos_date ON videos(stream_date);

CREATE TABLE chapters (video_id INTEGER NOT NULL, seq INTEGER NOT NULL,
  t REAL NOT NULL, title TEXT NOT NULL, PRIMARY KEY (video_id, seq)) WITHOUT ROWID;

CREATE TABLE collections (id INTEGER PRIMARY KEY, slug TEXT NOT NULL UNIQUE,
  title TEXT, kind TEXT NOT NULL DEFAULT 'tag' CHECK (kind IN ('trip','tag')),
  color TEXT, sort INTEGER, has_geo INTEGER NOT NULL DEFAULT 0);
CREATE TABLE video_collections (video_id INTEGER NOT NULL, collection_id INTEGER NOT NULL,
  day INTEGER, part INTEGER,          -- day/part are per-trip concepts -> here, not videos
  PRIMARY KEY (video_id, collection_id)) WITHOUT ROWID;

CREATE TABLE geo_routes (collection_id INTEGER NOT NULL, day INTEGER NOT NULL,
  geojson BLOB NOT NULL, PRIMARY KEY (collection_id, day));          -- zlib(LineString)
CREATE TABLE geo_anchors (collection_id INTEGER NOT NULL, video_id INTEGER NOT NULL,
  t REAL NOT NULL, lat REAL NOT NULL, lng REAL NOT NULL, label TEXT,
  kind TEXT NOT NULL CHECK (kind IN ('poi','track')),
  PRIMARY KEY (collection_id, video_id, t, kind)) WITHOUT ROWID;
CREATE TABLE geo_pois (collection_id INTEGER NOT NULL, seq INTEGER NOT NULL,  -- v4, D-058
  name TEXT NOT NULL, lat REAL NOT NULL, lng REAL NOT NULL,
  PRIMARY KEY (collection_id, seq)) WITHOUT ROWID;   -- + collections.geo_sha1 (v4)

CREATE TABLE words (id INTEGER PRIMARY KEY, word TEXT NOT NULL UNIQUE,
  slug TEXT NOT NULL, total INTEGER NOT NULL DEFAULT 0);   -- slugify(), D-046;
                                -- total recomputed FROM postings each batch, never patched
CREATE UNIQUE INDEX words_slug ON words(slug);   -- v3: a collision fails loudly
CREATE TABLE tokens (video_id INTEGER PRIMARY KEY, n_tokens INTEGER NOT NULL,
  parse_fp TEXT NOT NULL,       -- fingerprint(collapse_gap, censor_token, tokenizer rev);
                                -- takeouts: videos.taken_out (v6), not in here
  blob BLOB NOT NULL);                                     -- zlib(json [[t_ms,raw],...])
CREATE TABLE postings (word_id INTEGER NOT NULL, video_id INTEGER NOT NULL,
  n INTEGER NOT NULL, PRIMARY KEY (word_id, video_id)) WITHOUT ROWID;  -- REQUIRED prefilter
CREATE INDEX postings_by_video ON postings(video_id);      -- dirty-video -> affected words

-- Words whose exported files must regenerate. Indexer inserts old + new word ids per
-- dirty video BEFORE replacing its postings (old = SELECT word_id FROM postings
-- WHERE video_id=? - postings_by_video exists for this; old-only words would
-- otherwise vanish from postings and their stale pages never rebuild); export
-- consumes + clears. Old-capture + postings replace + dirty_words insert = ONE
-- transaction per video; the per-archive mutating lock means export never
-- overlaps indexing, so no half-replaced state is ever exported.
CREATE TABLE dirty_words (word_id INTEGER PRIMARY KEY) WITHOUT ROWID;

-- OPTIONAL accelerator (probe at init: needs SQLite >= 3.43 for contentless_delete -
-- plain contentless FTS5 is INSERT-only, a dirty video's doc could never be replaced.
-- Probe fails or --no-fts -> no fts table at all; postings path is identical-results):
CREATE VIRTUAL TABLE fts USING fts5(text, content='', contentless_delete=1,
  tokenize = "unicode61 tokenchars ''''");        -- one doc per video, rowid = videos.id

CREATE TABLE export_state (path TEXT PRIMARY KEY, sha1 TEXT NOT NULL,
  exported_at INTEGER NOT NULL);                           -- write-if-changed gate
```

- **FTS5 = candidate prefilter only, never the source of truth.** Phrase MATCH ->
  candidate video ids in ms; exactness ALWAYS from `occurrences()` on decoded blobs.
  **The doc text is the NORMALIZED token stream** (tokenizer section), not raw sub
  text - indexing raw text would let unicode61's folding diverge from ours (its
  diacritic handling != our NFKD fold on edge cases), and any divergence makes the
  prefilter silently DROP true matches. Feeding it our already-normalized tokens
  makes divergence impossible by construction.
  Soundness argument: doc AND query both pass the same two-stage transform (our
  normalizer, then unicode61) - unicode61 may sub-split a token, but it does so
  identically on both sides, so phrase MATCH stays a guaranteed superset. MATCH
  input is built from normalized query tokens, each double-quoted (`"don't"` -
  apostrophes break bare FTS syntax). The probe runs at `init` (version +
  contentless_delete check); runtime code checks fts-table existence once per
  connection - never mid-pipeline surprises. Absent FTS5 -> intersect `postings`
  sets (looser superset, few more
  blob decodes, identical results). Never a degraded mode; `postings` is the required
  structure. FTS index cost at full scale: ~300-500 MB in the DB file (`--no-fts` if
  that hurts).
- **NOT in the DB**: occurrence rows with contexts (gigabytes of write amplification) -
  contexts regenerate at export via `search.Around` sweeps. DB total ~0.7-1.2 GB incl. FTS.
- **The DB file is permanent - back it up.** Int `videos.id` is the key in every
  exported record; a from-scratch rebuild renumbers, which rewrites the whole site and
  breaks shared links. `youtube_id` is stored and exported (`videos.json` `yt`) for
  "this moment lives in this YouTube video" deep links.
- **Dates** (D-006, refined by D-038): the recording date is taken from the first
  source that has one: `date_override` (manual, always wins) -> the **title date**
  (`date_source='title'`) -> `release_timestamp`, or `timestamp` on a video that was a
  live stream (`'stream'`) -> upload time (`'upload-approx'`) -> NULL. NULL is the
  "undated" bucket, surfaced in the UI and never silently dropped. `status` prints
  per-source counts.
  - Title date: a date at the START or END of the title, separators required
    (`2017 05 14 - ...`, `... 2023 08 14`), also in brackets, with the month's English
    name or before "Part 2" (D-120); a real calendar date, year 2005 or later.
    `1/8/2024` is not read: its order depends on the country.
    A date in the middle of a title is not trusted. On by default
    (`[channel] title_date`); owner ruling Q-4.
  - Guard: a recording cannot be dated after its upload. A title date later than the
    upload day plus one (the streamer's timezone can run a day ahead of UTC) is
    rejected; without an upload time, later than tomorrow is rejected.
  - Why the title outranks YouTube's timestamps: a VOD channel re-uploads files, and
    for an uploaded file `timestamp` is the upload moment. On the first real channel
    all 756 fetched videos were uploads, 127 of them more than 30 days after the
    recording, some eight years after. The same rule dates a video before it is ever
    fetched, because discover already knows the title.
  - Mechanics: one idempotent pass (`db.apply_title_dates`) runs beside the override
    import in every mutating command and once per row inside `fetch`; it writes
    `stream_date` + `date_source` and marks the row export-dirty only on change. A row
    that loses its title date (title edited, feature switched off) falls back to its
    info.json. `stream_ts` keeps the upload time (age basis for the caption retry).
- **Ingest/discover column ownership** (same youtube_id from both paths): upsert by
  `youtube_id`; `discover`/`fetch` own the metadata columns, `ingest` owns
  `local_path` (+`subs_path` when it finds sub files). Neither path ever nulls or
  clobbers the other's non-NULL columns. A re-upload is a different youtube_id =
  separate row.

## 15. Export - static artifact tree `[draft: shard thresholds]`

All exported records use the int `videos.id`; the client joins through one cached
`videos.json`. **Plain JSON is the primary artifact** - static hosts (Codeberg/GitHub
Pages, any CDN) compress text responses on the fly, so a deploy is hosting-friendly
as-is. Pre-gzipped `.gz` siblings (stdlib `gzip`) are an **opt-in export flag** for
self-hosted nginx `gzip_static`; the dev server (serve.py) already gzips dynamically. A
`.gz` is written beside its place and moved there, and it has a sum of its own, so a run
that was killed between the two files is repaired by the next. The dev server answers only
to the names of this computer, except with `--lan`.
Size figures below quote gz because that's what travels the wire either way.

```
site/data/
  meta.json          # {title, branding, features, stopwords[], ctx_pad, tokenizer_rev}
  collections.json   # {id: {slug, title, kind, color, sort, n}}; a trip with geo adds
                     #   has_geo, bbox [west, south, east, north], geo_rev (section 21)
  videos.json        # {id: {yt: youtube_id, title, date, dur, cols: [collection ids],
                     #   lang: the indexed track's language, when its file has a tag}}
                     #   ~100 KB gz - ONE fetch, powers all joins
  trips.json         # trips for the home and Words pages: day and part per video, km,
                     #   thinned day lines, land, second -> km per video (section 21)
  timeline.json      # per-stream-day {n,hours,ids}; 9 y ~ 40 KB gz, single file
  titles.json        # [[id,[[second,chapter],...]],...] - chapters ONLY; the
                     #   title-axis filter (accent-folded substring) searches video
                     #   titles from the already-loaded videos.json PLUS these chapters
  chapters/<collection_id>.json # {video: [[second, name], ...]}: what the days of a trip
                                #   show (T-059), without what never comes up by chance
                                #   (D-114); titles.json has it too, but is 1 MB
  words/top.json     # the Words page before a search (D-122): how many words, 24 said
                                #   most, three examples; under 1 KB
  words/index-<c>.json          # shards by slug first char, {word:[count,slug,videos]};
                                #   a shard > ~1 MB gz splits deterministically into
                                #   two-char shards (index-sa.json, index-a_.json for
                                #   a one-char word, index-w_c5.json for a word with
                                #   no ASCII letter: its first code point's 256-block,
                                #   D-067) - client tries the split name first, falls
                                #   back to one-char; export.shard_names == shardNames
  words/<slug>.json             # COLD word (total <= 2000): single file, ~98 % of vocab
  words/<slug>/v.json           # HOT word: [[video_id,n],...] <= 25 KB - exact wordxyear/
                                #   collection counts + sparklines client-side
  words/<slug>/<year>-<i>.json  # HOT word occurrence pages: year-partitioned,
                                #   <= 10 k occ/page (~250 KB gz, under the 1 MB-gz ceiling)
  world.json                    # the outlines for the small map of the first page (D-211), 9 KB gz
  pictures/<video_id>.jpg       # hard links to data/pictures/ (D-119); `pic: 1` in videos.json
  pictures/large/<video_id>.jpg # 1280 x 720, a few of them (D-150); `pic: 2`
  pictures/at/<video_id>_<second>.jpg   # a frame of that place or chosen moment (D-172); `at: 1`
  country/<XX>.json             # what the page of a country shows (D-173): its outline, towns, places,
                                #   unusual moments, wishes; one for each of the 238, 8 KB in the middle
  tokens/<video_id>.json        # per-video stream, fetched only where the moments of a
                                #   sentence's rarest word can not decide (section 16)
  geo/<collection_slug>/routes.geojson  # FeatureCollection, one MultiLineString per day,
                                #   properties {day}, positions [lon, lat]
  geo/<collection_slug>/markers.json    # [{name, lat, lng, m: [[video_id, t], ...]}]
  geo/<collection_slug>/track.json      # {video_id: {day, km, a: [[t, fraction of the
                                #   day's line], ...]}}: puts an occurrence on its line
  tiles/world.<sum>.pmtiles     # hard links to data/tiles/ (D-068): the globe base,
  tiles/<collection_slug>.<sum>.pmtiles  #   one street-zoom corridor per trip. <sum> is
                                #   eight letters of the file's sha256 (D-219)
```

- **Word file names (D-046)**: `<slug>` = at most 40 chars of the cleaned word
  (`[^a-z0-9]+` -> `_`; a word with no ASCII letter or digit cleans to `w`) + `_` + the
  first 12 hex digits of the word's SHA-1. The length bound keeps a 649-letter ASR
  token inside the 255-byte file-name limit; 48 hash bits keep the tens of thousands
  of Hangul words that share `w` apart (24 bits did not: defects D8, D9). Slugs are
  internal: URLs carry the word, the page finds the slug in the index shard. The rule
  is stored in `words.slug`, so changing it is a schema migration (v3 did it once).
- Occurrence record = `[video_id, t_ds, "context"]` (deciseconds), and a fourth number when
  the word stands in its own context before: how many times. The context is at least 3
  words and 0.75 s on each side (`search.Around`, D-117), fixed, because the page finds
  sentences in it; `ctx_pad` shapes only what the command line prints. Context ~ 70 % of
  the bytes.
- **Year partitioning makes history immutable**: a new 2026 stream rewrites only
  (affected-word x 2026) pages + `v.json` + index shards; backfilling 2019 dirties 2019.
- Worst case: a 600 k-occurrence word = 6-7 pages/year; UI defaults hot words to
  latest-year-first + load-more.
- ~200 k files at full vocab (217,240 measured with every video, S3): fine on a local
  ext4/btrfs target (assumption named:
  no NFS; host caps vary - Cloudflare 20 k hard, GitHub Pages ~1 GB repo); first
  deploy via tar, incrementals via hash-gated writes + rsync. Escape hatch (don't
  pre-build): bucket cold words by prefix, ~10x fewer files.
- Incremental export (rev 9): affected words = `dirty_words` (old + new from the
  indexer - NOT `postings WHERE video_id IN (dirty)`, which misses corrected-away
  words) **+ word-ids of export_dirty videos' postings** (hidden flips, removal
  stamps, date overrides dirty no index state but still stale word pages).
  Affected years = effective years of export_dirty videos + their
  `export_snapshot` OLD years (the moved-year case) + years of dirty words'
  videos (a dirty COLD word's single file spans all its years - worst case
  approaches `--full`, still per-year-bounded RAM). Contexts by **per-year
  sweep** (decode each affected year's blobs once, accumulate, emit dirty
  words' files); `"undated"` is a pseudo-year in this sweep and in file names.
  Measured cost in section 3 (221 s for a first export of 1968 videos; 107 s for one new
  stream; about three seconds when nothing is dirty). Dirty flags decide what to
  *regenerate*; `export_state` sha1
  decides what to *write*. Hidden videos are excluded from every artifact and every
  count - page counts come from postingsJOINvideos(NOT hidden), never `words.total`;
  videos off the site (hidden, removed: `videos.off_site`) likewise, D-104; with
  `[site] keep_removed` a removed video exports with `rm:1` and a dead link.
  `.gz` siblings written `mtime=0` or every export re-rsyncs them. Word-file
  schemas (pinned): cold `words/<slug>.json` = `{"w","n","occ":[[id,t_ds,"ctx"],...]}`;
  hot `v.json` = `[[id,n],...]`, year page = `[[id,t_ds,"ctx"],...]`; `tokens/<id>.json`
  = `[[t_ds,"raw"],...]` (deciseconds int, client /10).
- **Deletion pass**: after emitting, diff `export_state` paths against the
  freshly-generated set within the regenerated scope - files no longer produced
  (word gone from vocab after SRT fixes, cold<->hot shape flip across the 2000
  threshold) are deleted locally and dropped
  from `export_state`; a deploy never deletes on the host, stale files there are
  listed by name for the owner (MANUAL, "Deploy"). **Scope (rev 9)** = all
  `words/<slug>*` paths of dirty words + word paths whose slug no word owns
  (orphans: how the files of an older slug rule die, D-046) + `tokens/<id>.json`
  of ALL export_dirty
  videos (including ones now generating nothing - that is how a newly-hidden
  video's token file dies) + the always-regenerated singles.
- **Write gate and crash safety (D-047)**: a file is written when its sha differs
  from the `export_state` row or the file is missing; an unchanged file is neither
  read nor rewritten. `--full` also compares with the bytes on disk (the cure for
  files edited or damaged behind the state's back). State rows are queued and
  committed in batches of 500, never before their files exist: one commit is one
  fsync, 3.7 ms on the owner's disk, and one commit per file cost about 400 s of a
  511 s export (section 3). After a crash or a kill, at most one batch of files is
  on disk without rows; dirty flags are still set, so the next run regenerates those
  files, finds them identical, and only records them. The deletion pass runs LAST
  and only after a clean sweep; its rows are deleted in one transaction after the
  files are unlinked. Honest guarantee: a crashed export never deletes files the
  current site still needs; it MAY leave orphan files or state rows, which the next
  clean run prunes.
- **Determinism**: exported JSON is byte-stable - `sort_keys`, fixed separators,
  integer deciseconds - otherwise the `export_state` sha1 gate thrashes and every
  export rewrites (and re-rsyncs) the world.
- **Memory**: the per-year sweep is the RAM bound. Occurrences accumulate as JSON
  byte fragments per word (one `bytearray` per page), not as Python lists: the list
  form measured 2.69 GB for a year of 11.3 M tokens (defect D11), the byte form
  0.64 GB for the same export (section 3). Cold words' per-year runs go to ONE spool
  file with an in-memory offset index. Never accumulate across years - an all-years
  accumulator would need several GB.
- **Host limits**: ~200 k files is fine on own nginx / rsync targets; Cloudflare
  Pages hard-caps deploys at 20 k files - incompatible unless cold words are
  prefix-bucketed (the escape hatch above, ~10x fewer files).
- **Stopwords**: packaged `stopwords.txt` (config-overridable) is exported into
  `meta.json` so the client and CLI agree; an all-stopword phrase has no prefilter, so
  the page opens streams for it, 20 at a time and newest first, and the CLI all of them.
  Build-side there is NO stopword special case (rev 8): `postings` indexes every
  word - even "the" is <= one row per video - so DB search handles all-stopword
  phrases normally; only the EXPORTED per-word files exclude stopwords (enforced
  since T-017; before it they were written and unreachable, defect D10). A change of
  the list is detected against the stopwords in the exported `meta.json`: words that
  entered or left the list are regenerated in that run, and `meta.json` is written
  last so a crash does not lose the difference.

### What is taken out (D-104, D-106)

One column decides what the site may know of: `videos.off_site`, settled before every run
from the operator's `hidden`, `yt_removed_at` and `[site] keep_removed`. Every exported file
and every count reads it.

Below a whole video, `overrides.toml` takes out a stretch (`cut`) or a word anywhere
(`blocked_words`, also in titles, chapter and place names). Both act in the indexer, before
tokens exist, so no page, search, clip or supercut can still have them; the caption file is
not changed. `videos.taken_out` remembers what was removed from each video, so a new word
re-indexes only the videos that say it. An export refuses to run while the index is behind
an entry. A hand-edited subtitle line has one time for all its words and goes as a whole
when it reaches into a cut. `vodlore takeout suggest` lists the minutes where somebody asks
for it.

A blocked word is compared without the apostrophes around it and without a possessive
"s" (`takeout._forms`; another rule raises `takeout.RULE`, and the streams that hold a
blocked word are read once more). `super` takes the cuts out of every stretch after it
added room before and after the word, and passes by streams that are not on the site.
What was made from a hidden word hides it too: the site's id of a counter is a sum with
a random value (`counters.site_id`). A broken `overrides.toml` stops the export (D-170).
A caption file that nobody can read stops nothing: its stream keeps the words it has,
less what is taken out since.

What this can not do: find a wish nobody spoke, or take a word out of YouTube's own page.

### Minutes of a new stream that wait (D-123, T-065) `[built 2026-12-25]`

A new stream is searchable at once, and in 2026 half of the streams were on YouTube the
same day. Without this, "hotel" typed on day two of a stay finds the hotel although the
map waits. So for a video whose places still wait (`geo.fresh`), the minute before and
after every word of a list (hotel, check in, Airbnb, lobby, my room and the like, plus
`[site] hold_words`) is held back from search, pages, clips and supercuts, and a chapter
with such a word in its name is left out. When the places may show, the video is indexed
again and the minutes are there.

**A hole points at itself.** 33 of 60 new streams have no natural pause of two minutes, so a
gap in the words would say "look here". Twice as many random minutes are held with them, of
the same lengths, drawn from the system's own random numbers. They are stored
(`videos.held`): drawn anew at every run they would differ, and what two copies of the site
have in common would be the real ones.

**The cost,** measured on 60 new streams of the practice archive: 5 % of the time for the
real minutes, at most 15 %, and three times that with the random ones (16 %, at most 45 %),
for two weeks. The command line searches the same index, so it does not find them either.
An export refuses to run while a stream that has to wait was indexed without it.
`[site] hold_minutes = false` turns it off, and the export then says so.

**New is a matter of the day (D-182)** `[built 2026-12-29]`. The mark for "new" used to
come with the captions, and a stream that has none yet was read as old: the name of a
chapter about a hotel showed at once. Now the index marks every new stream by its date,
also one without captions or without a date. "Not looked yet" and "nothing found" are
two things (`takeout.NOT_LOOKED`), so captions that come a day later are still looked
through. An export refuses to run while a new stream has no mark.

**A wait of its own (D-162)** `[built 2026-12-29]`. A country and a bed are not the same
secret. Somebody who streams the whole day says where they are; which door they go through
at night is another matter. So `[site] hold_days` (14) counts for these minutes alone, and
`place_delay_days = 0` shows countries, places and moments at once while the minutes go on
waiting; nothing warns about that setting any more (D-183), the desk only says how it
stands. The longer of the two holds. What a person writes by hand waits as well: a moment,
a challenge, a clip or a counted "yes" inside such a minute, and a title that names a hotel
(`takeout.shut`). Before, the whole stream waited, so nothing had to look for that.

**For good where somebody comes back (D-196)** `[built 2026-12-29: T-146]`. Fourteen days
protect a bed that is left. They do not protect one that is booked again next year. So the
minutes stay hidden in every stream of a town with two visits; places within 10 km are one
town. Two visits are two streams there with more than 30 days between them, or with a stream
somewhere else in between (D-217): in another town, or in another country when its town is
not known. The first visit is hidden with the second one. A stream whose town nobody wrote
down stays hidden too, because nobody can say that it was the only visit. "Check" asks for
them, "Streams without a town" (section 26).

- `geo.returns` says which streams these are, from the days and the towns alone, and
  `geo.held` hands them to the same code that keeps the new ones. A town that is written
  down, corrected or visited again changes it with the next index.
- A random stretch never covers what a person chose: a moment, a challenge, a confirmed
  count. One that did moves away. It may lie right beside one, as a real stretch may: with
  a distance that only the random ones keep, the near ones would be known for real.
- **Why the days alone were not enough (D-217)** `[built 2026-12-30: T-175]`. Who sleeps in
  a town on Monday, elsewhere on Tuesday and there again on Wednesday has come back, and
  most likely to the same bed. With 30 days as the only sign that counted as one visit.
  The town of one stream can now shut another town, so the desk reads its list again after
  each answer.
- The manual has a chapter of its own for the team, and a test holds every setting, every
  built-in word and every fixed number against it. A moment beside a real word about a hotel
  stays hidden, and the index says how many there are.
- `[site] hold_returns = false`, or the tick on the setup page, turns it off for old
  streams, and every export says so. It is on in every archive, an older one included.

**The cost,** measured on a copy of the practice archive: about 1,500 of 2,800 streams have
such minutes, 1,300 hours of 17,300 with the random ones. A tenth of the words, one in
thirteen chapters and a fifth of the small pictures of places are gone from the site. Most
of it is streams without a town, and each of them that gets one that was visited once comes
back whole.

**What it can not do:** YouTube shows its own transcript of the same video. The aim is that
this site is never the easy way.

**The pictures on the page for the team (D-198)** `[built 2026-12-29: T-149]`. A picture of
the site keeps showing what was taken out since, so an export removes it. Before, any change
of the site did that, and the first new stream left the page without pictures. Now
`shots.noted` writes down what the site shows when they are made, one number for each title,
chapter, moment, place, day of a route and so on, and what it keeps back. An export removes
the pictures when one of the first is gone, or when a stream of that day keeps back more.
`tests/test_shots.py` opens the pages that are photographed, notes which data files they
read, and holds every key of these files against two lists: counted, or nothing that
somebody can take out. The export also says that the picture may still be on the server.
What is new leaves them alone. The numbers stay in the database, never beside the pictures.

## 16. Client search

- **URL params are the permalink API (rev 9, frozen)**: `?q=` query, `&y=` year, `&c=`
  collection slug, `&l=` language, `&p=` country (Streams, two-letter code), `&w=` week of
  the calendar (`2024-9`; `&y=` also takes a month, `2024-03`), `&k=` tag (Moments), `&d=`
  trip day and `&v=countries` (map page; there `&y=` is the last year shown), `&t=`
  timestamp - shared links (the M7 funnel) depend on these never changing.
- **Cold vs hot path choice**: the index shard entry's count decides -
  `n <= 2000` -> fetch `words/<slug>.json`, else `words/<slug>/v.json` + pages.
  Shard and files come from the same export, so they can't disagree.
- **Word / alternation**: index shard lookup (`index` in meta.json lists the shards that
  exist, by folder, so a page asks for no other; without the list it tries the two-char name
  first) -> cold single file or hot `v.json`+pages;
  facets (year/collection) narrow which pages to fetch. Wordxyear and wordxcollection
  counts derive client-side from `v.json` + videos.json - no precomputed triples.
- **Phrase (D-117)**: tokenize (wordlib.js mirrors the Tokenizer-section rule exactly) ->
  the index entry of each word that is no stopword -> the moments of the rarest one, cold
  file or year pages, newest year first -> `sentenceAt` compares the words around each
  moment with the sentence. Years load by themselves up to 150,000 moments (4 MB), then a
  button names the next year; the count and the bars say which years they cover.
- **When a stream is opened**: the words around end before the sentence does (from five
  words on, or at the first and last words of a stream); two alternatives that can share
  words (`a b|b c`) both occur in it; or the sentence has only stopwords. Everything else
  is decided from the word files.
- **Time of a hit**: that of the rarest word, less 0.4 s for each word before it. A pause
  inside the sentence shifts it by that pause.

## 17. Site pages `[draft - v1 shell in M3]`

- `index.html` - the first page (D-153, D-211). First, for somebody who has never seen the
  site: one sentence on what it is, how many streams, one field and three texts to try;
  beside it the visited countries on a small map, with the way to the goal below it (D-175,
  section 28). Right under both the list begins with the newest stream, so it is on the
  first screen; every line has the same small play sign on its picture (D-263), and the
  picture around it leads to the page of the stream. Beside the list *the doors*, two by
  two: the newest year (its show is a link of its own there), the newest trip, the game;
  then one for each link of the operator that has a picture. The archive fills the first
  three by itself. No picture stands there twice while there is another. One that is alone
  in its line fills it. Below the doors stand three moments: those marked for a new viewer,
  then the newest, each of another stream. *The field* takes names of six kinds, which stay
  in it (D-272, section 34), and a text. It searches titles and chapters (substring,
  accent-folded) while somebody types, and what was said. A single word gets its number from
  one index file, "boat was said 79 times in 12 videos", after a pause of a quarter of a
  second; Enter or "Show every place" opens the Words page with the names that are in the
  field. A sentence gets no number here, because it would cost the files of its rarest word.
  While something is asked for, what greets a visitor is gone, so the answer stands at the
  top. An archive without words promises none and has the field for titles alone. *Below:*
  the list, the newest first (D-257), without lists to choose from; what was picked stands
  in the field and in the URL (`y=`, `w=`, `c=`, `p=`, `t=`, `l=`, `who=`). A row is a
  picture (D-119) with the length on it, the title, the date, the trip and day as a link to
  that day, and a button that opens the chapters. Beside it the Trips panel (T-027), which
  draws the routes on a small SVG map and filters the list by a trip, today's day in other
  years, and the stream calendar: one row a year, one square a week, 24 px high to press; a
  click filters to that week (D-079), a trip's weeks are edged. *In one column,* up to 1073
  px, six streams come before the trips and the calendar (on a tablet the map beside their
  names, T-083), and the doors stand above the list. On a phone the small map is one low
  line, the newest stream is on the first screen, and the three moments stand below the
  list; "Start here", "Calendar" and "Trips" jump there, "Filters" opens the rest, and a
  press down there scrolls back to the list (T-063).
- `words.html` before a search - three examples to press (a word, a sentence, either of
  two), "Said most" and the confirmed words of each trip, all from the archive itself
  (D-122, T-063), without the hotel words (D-196). A moment that stands in the line of the
  one above it has no line of its own; the numbers count it. A search in other letters than
  most streams are spoken in says so.
- **Width:** lists and text end at 1,600 px. The map, a country and a year take the whole
  screen (owner, 2026-12-30).
- **Days** are "28 December 2026" (`longDay`); 2026-12-28 only where days stand under each
  other in a list.
- `words.html` - word/phrase/alternation search over the whole archive: a count per year
  as bars, moments newest first with the searched words marked, `Show more` in steps of
  200; a hot word's count comes from `v.json` and its moments load a year at a time.
  The same field as on the first page (D-272); `l=` gives the same answer as `search
  --lang` (D-066). A picked name searches at once.
- `words.html`, many lines at once (D-209) `[built 2026-12-30: T-164]` - "Play them one
  after another" plays the newest 50 of what is asked for, 8 seconds each, from 3 seconds
  before the word; the row that plays is marked. A tick at a row and "Keep these" put the
  rows into the visitor's own list (section 24). Before a search the page is a field, the
  number of words and the examples that play (D-205), each from another stream where there
  is one. On a phone the lines come first, two buttons lead down to the years and to the
  route, and the filters open with a press.
- **The order of a list (D-257)** `[built 2026-12-31: T-221]`. Above the lines of Words and
  above the streams stand three buttons, beside the globe four. Each says what comes first,
  the one that is on has a mark, and a second press turns it around. The order is in the
  address (`o=`), without a word for the usual one.
  - *Words:* newest first, east to west, most said first. *Streams:* newest first, east to
    west, longest first. *Countries:* most streams, east to west, last visited, A to Z.
  - East to west begins at the date line in the Pacific, where a day begins, and goes by the
    place on the map, not by the time zone: China is one zone from end to end. A country
    stands where half of its streams were further east; without a town, in the middle of its
    largest outline (`lon` in `places.json`). A stream over a border counts for the country
    in which it began. What has no place comes last either way.
  - By place and by "most said" the list has parts: a heading with its number for each
    country or stream, the first one open. The lines of the others are loaded when somebody
    opens them, 200 at a time, so a frequent word costs no more than before. The numbers of
    all parts together are the number above the list.
  - A sentence is looked for year by year, oldest year first with "oldest first". By place
    and by "most said" the list sorts what was looked in so far, and the line above says
    since which year. "Play them one after another" plays the open parts in their order.
  - The newest stream stays on the first screen: on a phone the buttons of the first page
    are behind "Filters", on a tablet they share the line of the filters.
- `words.html`, the pane "On the route" (T-028) - places each occurrence along its trip
  day's line, from `trips.json`, as an SVG without the map stack; dots nearer than 12 px
  are one. What cannot be placed is counted and said; a hot word's moments load on a press.
- **Look** (D-064, built by T-012): the house look (dark colours, 14 px system font) is
  the default for every page, with a light set for a viewer whose system asks for it.
  Every colour is a named token in the two theme blocks of `app.css`; `make check-site`
  fails on a colour typed elsewhere. Operator config sets the title, a footer line and
  any colour (`[site.colors]`, written as `theme.css`, D-078; white-label).
- **A page is compared with its board**: screenshots on the board's own data at the
  board's size, side by side; each difference is fixed or listed in the journal entry.
- `map.html` (built by T-024) - all trips on one globe, or one trip (`c=`, and `d=` for a
  day): day lines, day starts, moments with a video, places without one, and a pane that
  lists each day's moments. A time opens the video, a name shows the place; the popup's
  "Words said here" reads 20 s either side from `tokens/<id>.json`. Without WebGL the pane
  still works. The globe turns flat from zoom 8 (D-090). The Map tab shows only when a trip
  has a route or a country is known.
- `map.html`, what lies on it (D-207) `[built 2026-12-30: T-162]` - the map has the whole
  window. On it lie *Countries | Trips* and one pane at the left, *Satellite | Drawn* and
  the buttons at the right, the years at the lower edge. The tab opens the globe with the
  countries; `?c=`, `?d=`, `?q=` and `?v=trips` open the trips, `?v=countries` works as
  before. The pane of the countries has the number, a field that finds one, the visited
  ones with the most streams first, and behind "59 to go" what is left (section 28). Up to
  700 px the pane is a sheet: closed it says "41 countries, 59 to go", a press or a finger
  that goes up opens it, a choice in it closes it. What is shown is fitted into what is
  free (`covered`, `fit` in `map.js`): the library's own fit leaves the pane out on a globe.
- `map.html`, its tiles - location axis: whole-globe self-hosted PMTiles base +
  per-trip-collection corridor tiles (stack ported from wayword's atlas; same footguns:
  single-bbox extracts, suffixed layer ids, minzoom handoff). Only collections with geo
  appear. Deploy weight: basemap PMTiles are hundreds of MB - rules out small static hosts
  for the map page (self-host/rsync path); tiles are immutable, so after the first push
  incremental deploys don't touch them. **Corridor coverage guarantee**: the globe base only
  goes to low zoom; deep zoom comes from corridor extracts. Those extracts derive from the
  union of the route-buffer AND every geo anchor of the collection (buffered) - NOT
  route-only - so every visited/marked location is guaranteed high-zoom tiles. The geo
  export step verifies it: any anchor outside high-zoom coverage fails loudly (built as
  D-068: zoom-11 cells, one ring, checked before the export writes). Outside corridors the
  UI clamps max zoom to the basemap's native max, so unvisited areas stop at a crisp
  low-zoom view instead of zooming into blur.
- **Site validation** (M3; rev 10 reshuffle): `make check-site` = `tidy -errors` (hard
  gate - a missing tidy FAILS, a silently skipping gate is no gate) + quick-lint-js
  (warn-skip when absent); html5lib dropped (upstream dead since 2020). `make
  test-browser` = playwright driving the system Chromium (D-053) against a served export:
  zero third-party requests (the GDPR gate), no `vodlore`/`wayword` string in anything
  served (white-label gate), on-page counts == DB counts (CLI==page in a real browser),
  URL params round-trip. It never starts beside a timed run (D-054), reaches
  no host but loopback (D-055) and fails, never skips, on a missing browser or marker
  (D-056). The shell carries an empty inline icon (`data:,`) and the export puts
  `icon.svg` there (D-118), so a real browser asks for no `/favicon.ico`. Occasional full
  W3C pass with the Nu validator in a container. JS unit
  tests via deno. All dev-only.
- **No-tiles deploys**: the map is feature-flagged - export without tiles simply
  omits map data and the page hides itself (features gate); no mid-export
  failure, no broken page.
- The next pages are designed under "The next phase" below; no chapter page and no admin
  page (D-099).
- Visited-country colouring, the year/month filter and achievements on the globe:
  section 19 "Places and achievements" (M7).
- Feature flags: config `[features]` -> meta.json; pages gate with `!== false`
  (default-on, JS-gated - static HTML is shared).
- White-label: site title/colors/branding entirely from operator config.
- Links of the operator (`[[site.links]]`, D-147, D-206) `[built 2026-12-28, changed
  2026-12-30]`: `title` and `href`, written into the site map of every page. With a
  `picture` (a .jpg, .png or .webp inside the site) and one line of `text` it is a door of
  the first page instead (`doors` in `meta.json`). `href` is a path inside the site (no
  leading `/`, no part that begins with a dot, no other scheme) or an `https://` address,
  which opens in a new tab; anything else stops the export and is a FAIL of `check`. A
  path that is not in `site/` yet is a note, because files under `extra/` may come later.
  Without the setting every page keeps its bytes.
- The bar of every page has six tabs. "Stats" is one only where no page of a year is there
  to have its numbers (D-206); `stats.html` leads to `year.html` otherwise (D-208).
- **The site map (D-212, T-172)** `[built 2026-12-30]` is the bottom of every page: what the
  archive has, in groups (find, places, numbers, to play, this site), then the operator's
  line and whom to tell. The map and the game fill the screen and have none (D-247).
- **"How this site works"**, `help.html` (D-212, T-172) `[built 2026-12-30]`: the idea in
  five steps, the same for every streamer (a tool reads a channel, gets the words, each word
  has its second, many moments make one video, the map), then a short part for each page
  that the archive has, with examples to press. Every example comes from the archive's own
  files, so none leads to an empty page. The last part says how to suggest a change and that
  minutes can be left out on purpose, never which.

### The next phase `[designed 2026-12-23; play here, chapters, satellite built]`

Order and size are in TASKS (T-036 to T-045). Every part below has a switch in `[features]`;
an export without its data hides it.

**Play here (D-081, T-036).** Wherever a moment is listed, its time is a link to the page of
the stream (D-241). A small button beside it opens one player at the lower right, the same
one for the whole page. Only that press puts an `<iframe>` of `youtube-nocookie.com` on the
page, and the player says "plays from YouTube, which sees your visit". Closing it removes
the frame. The frame carries `referrerpolicy="strict-origin-when-cross-origin"`: with the
site's `no-referrer` YouTube refuses to play (error 153). No button on a video that is gone.
The browser test counts requests: none before the press, the one frame after it. `play_here
= false` removes the button. Escape closes the player and gives the keyboard back to the
button that opened it. On the map it stands beside the pane, never over the list. A button
in the player makes it 720 pixels wide over the page, for this one moment (D-110, T-054).

**The globe (D-080, D-096, D-097, T-037, T-039).** `map.html` has two switches: *Countries*
or *Trips*, and *Satellite* or *Drawn* (D-207 says where they lie). The satellite picture is
NASA's Blue Marble in a tile file of our own, `data/tiles/satellite.pmtiles`, zoom 0 to 6,
45 MB, made once by `vodlore tiles --satellite` (needs `gdal` and `pmtiles`; downloads eight
files, 420 MB, each against a pinned checksum). The trips' street maps take over at zoom 7.
*Countries* opens far out with the satellite picture: visited countries bright with an edge,
the rest darkened, places still to go listed by continent beside it. Under the mouse a
tooltip says its count, hours, first and last date, or "still to go"; a press opens the page
of the country (D-174). A finger opens a card with the same and the links (the Streams page
has a Country filter). The Map tab shows with a route or with a visit, and without any route
the page has no *Trips* switch. The background is what the visitor chose last; before that
*Trips* lies on the drawn map and *Countries* on the picture (both in the box of D-251). The
globe turns slowly until touched, stops by itself under 30 frames a second, and never turns
for a visitor who asked for less motion (spike S4). In *Trips* it stands still until the
turn button is pressed, because turning would carry the trips out of view. Over the picture
the drawn map leaves only its borders and names. The shapes are 0.4 MB on the wire and load
only with this view.

**From cold to hot (D-223).** *Most visited* colours each visited country by its number of
streams, `&by=streams` in the address. Five steps, `HEAT` in `wordlib.js`: from 1, 3, 10, 30
and 100 streams, blue, light blue, yellow, orange, red. They are fixed, so a colour means
the same in every year, and the journey does not repaint a country because another one grew.
No green among them: the five colours were computed for the three kinds of colour blindness,
and the nearest two stay 16 apart where 8 is enough. The outlines are dark and thin in this
view, because the orange edge of a visited country would read as heat. The number stands in
words under the mouse and in the list. *Save as a picture* draws the same on a flat map
(`yearpicture.js`, Equal Earth), with the five countries that come first.

**One year (D-247, T-193).** A field beside the play button has *All years* and each year.
One year is that year alone and not everything until its end: its countries bright, those of
other years dark like the ones still to go, those for the first time in orange, and the list
with the streams of that year. `&y=2026` in the address, where the page of a year leads.
"For the first time" is as far as the archive knows, as in the journey. The streamer's own
count and the way to the goal belong to all years and are not there.

**Its journey goes from town to town.** The globe comes nearer (1.5 zoom steps). Towns whose
pictures would stand on each other, less than 105 pixels apart, are one stop with all their
names (`townGroups`): at first each town had its own, half a second long, and nobody could
read them. A stop stays one second, and a quarter more for each further town. A dot stays
where a town was. The towns are those of `places.json`, so nothing is told that the pages of
the countries do not have. Which of the towns of one stream came first is written nowhere:
the nearest one is next.

**A turn takes as long as its way:** 0.8 seconds and 0.36 for each 1,000 km, with an even
speed, about 4 seconds for a quarter of the earth. The slider shortens it by a third at
most. A fixed 0.65 seconds was a jerk of 250 degrees a second on the way to another
continent. Over an ocean the globe goes back to its whole size on the way. A year with 79
stops turns about 50 times and takes about 4 minutes.

**The text stands below the picture,** because that is where people look: the country and
whether it is new, the towns, the days. Above is only a bar with "4/29 countries", which is
nothing to press. Without pictures (less motion) the text is above, too.

**Pause, one place back, one place forward,** also with the space bar and the arrow keys,
from the first press until the end. Going back takes back what was counted, coloured and
dotted, at once; the globe follows 0.26 seconds later, so several quick presses are one
turn. The panel has one line: these, the year, the speed. On a phone everything else goes
away while it plays.

**The journey (D-224).** *Play the journey* goes through the streams in their order and
stops where the country changes (`arrivalsOf` in `wordlib.js`, `site/journey.js`, loaded
with the first press). At each stop the picture of the stream stands on the country, a line
comes from the one before, the colours of the countries grow with the day, and a text says
where it is. One second a stop, two in a new country, the same in
every year; a slider goes from 3 seconds down to 0.2 while it plays. The globe turns only to
a country more than 4,700 km from its middle, because a globe that turns at every stop makes
people sick. Three pictures at most stand on it. With less motion there are no pictures and
no turning, only the text and the colours. At the end it says how many countries and
arrivals. A stream that is not on the site, or whose place still waits (`place_delay_days`),
is no stop: the page has only what the export wrote.

**The journey of a trip (D-252, T-213).** With a trip open the same panel plays its days
(`site/roadtrip.js`; `site/playbar.js` has the panel for both). Each day draws its own road,
in the order of the day numbers, and the picture of its stream travels at the end of it;
then it stands there for a moment. A usual day takes 1.2 paces to ride and 0.9 to stand, a
long one up to 2.5 times as long. The map stays near enough to see one day and moves only so
fast that people can follow. The bar counts the kilometres, and at the end they are those of
the page of the trip. A trip of places without a recorded way goes from place to place
without a road (D-278) and counts days.
The arrows go one day back or forward, and the roads go back, too. An open day is where it
begins. The day that rides is lit in the list. The roads are those that the site has anyway,
cut at both ends (D-107); a trip without a road has no panel. The number of a day is the one
in the collection, which the operator took from the titles: a day of rest has none.

**The settings of the map (D-251, T-214).** A button in the lower left corner, on a phone at
the upper right, opens a small box: the background, the colours, whether a year plays from
town to town or by countries only, and whether the globe turns by itself. What does not
belong to the view is not in it. The browser keeps each choice. Beside it only the two
buttons for near and far and the one for the whole globe are left, and the speed stays with
the play button, since it is used while something plays.

**Icons (D-250, T-216).** A button or a link that does or opens something has an icon before
its words, never instead of them: 24 drawings of the project's own in `site/icons.js`, lines
in the colour of the text. Links inside a sentence and in long lists have none. Every link
to the map has the globe as its icon and says "map" (D-255): the menu and the title of the
page do, too. "Globe" is the ball on it, which somebody turns or taps. A link to YouTube,
Twitch or Kick has the sign of that place everywhere, also in lists. One icon stands alone:
the pencil at each line of the Words page, on a phone and where a mouse can point at it
(D-258); its words are there for a screen reader and in the form it opens. A test fails for
a name without a drawing, for a drawing that nobody uses, and for two scripts of a page that
declare the same name.

**What it is made with (D-254, T-218).** `[site.made_with]` holds a name and the places of
its code, `github` and `zabagit`. The bottom of every page says "Made with NAME" and has the
sign of each place as a link, GitHub first. The places are a list in `preview.py`, and a
test holds it against the drawings in `site/icons.js`. An export without the setting has no
such line.

**The numbers of everything (T-040, D-208).** They stand on `year.html` below the years,
from `stats.json`: a strip (streams, hours live, countries, words said, kilometres on
trips), then boxes: hours per year, the longest streams and busiest weeks, what is still
ahead, words per hour, counters. `stats.html` leads there; only an archive in which no
stream has a day shows them on that page. Plain bars, no chart library; a bar opens its
year, a record its streams. Videos of one day whose titles differ only in a part number
("Part 2", "2/4", "Teil 2") are one stream here. Hours belong to the day a stream began. A
day of a week has 24 of them at most, and what is over lies on the days after it (D-203),
here and in the squares of the calendar; `weeks_of` and `weekHours` are the same rule in two
languages.

**A life on stream (D-220).** Under the strip a box says which share of all time was live,
from the day of the first stream to that of the last. Each month is a column against the
whole month, a press lists its streams. Below: hours of an average day, days with a stream,
the longest row of days and the longest pause, words on a day, and how many novels that is.
A stream counts on each day that it ran (`spread`). It is there from 90 days on. "Save as a
picture" draws it on 1600 x 900 pixels, on the same sheet as a year.

**Words per hour, not different words per year (T-082, 2026-12-25).** The old bars showed
which years have captions: one year looked poor because a quarter of its hours have any.
Now a year is its words divided by its hours with captions, both counted by the export, and
says under the pointer how many hours that are. A year with less than one such hour has no
bar; the line above the chart names it. Each bar has its number, here and over the hours
live; from ten bars on it is written short, "3.0K", and the years as "'17" (T-256).

**When something does not come (T-084, 2026-12-25).** Every data file is read by one
function, `loadData`, which says in words what happened: no connection, not there, broken.
A file that may be missing says so where it is asked for; every other failure, a script
that did not come included, puts one line under the header with the file's name and "Try
again". A page without content says that it has none. A first Tab offers "Skip to the
content", every control has a visible ring, and `tests/test_every_page.py` runs axe-core
(D-128) over every page and what opens on it, wide and narrow, dark and light, with no
finding left.

**When too many are there (T-111, D-158, 2026-12-28).** A web server that is full can only
refuse; waiting and asking again is something only the page can do. So all data files, the
map tiles and the language file included, go through one queue, `askData` in `common.js`:
- At most six files are under way for a page, from the question to the last byte. The rest
  waits in the order in which it was asked for. A question that nobody waits for any more
  (a map tile that left the view) leaves the queue.
- On a **429** the whole page pauses, not only the refused file, and then asks the oldest
  question first. The pause is what `Retry-After` says for the first 6 seconds, then 2
  seconds, after 15 seconds one: who has waited longer asks more often, so the order is
  roughly first come, first served. Each pause is up to a fifth shorter or longer, so that
  not all pages ask in the same moment.
- Meanwhile one line stands under the header: many people are here, you are in the queue,
  the page goes on by itself. It is no error: not red, no button. It goes when the last
  refused file is there.
- A **503 with `Retry-After`** is a site that was closed by hand. The page says so and asks
  for nothing more. A 503 without it is a broken server and is named like every failure.
- When the language file itself is refused, the page is shown in English with that line, and
  changes when the file comes. An empty page would say nothing to anybody.
- **A server that is away (T-224, D-262, 2026-12-31).** 502, 504 and no answer at all are
  a pause, too, not an error: "Quick maintenance, brb in a few. No need to reload." The page
  asks again after 3 seconds, then more slowly, at most every 20, and goes on where it was;
  what somebody types stays. After ten minutes it says so, with "Try now". When the own
  internet is gone it says that. Only what is read is asked for again, never what is sent.
  A script or a style sheet that did not come waits for the server, then the page loads
  itself again, at most once a minute; after that, or on a 404, the red line says what is
  missing. Whoever opens the site just then gets the answer of the web server in front,
  which is its part.
The numbers fit a server that lets 600 files at a time through for 100 visitors
(measured with a made-up crowd, 2026-12-28).
Whatever the page shall wait for lies below `data/` and is asked for with `askData`; a
server counts nothing else, because the map library loads its symbols past the queue.

**What a row calls a stream (T-081, 2026-12-25). Its title without the recording day and
without the part number, because the row says both beside it. `streamName` in `wordlib.js`
cuts the day only at the start or end of a title and only when it is the stream's own day; a
title that is nothing else stays whole. The part is the export's `PART`; one fixture pins
both. The filter looks in the full title, in the shown one and in the day. On the practice
archive every title becomes shorter, and hundreds of parts are named beside the day.

**Chapters (D-099, T-041).** Most videos have chapters, nearly all under different names,
so a page listing them would be a list of everything. Instead the title filter on the
Streams page shows the chapters that matched under their stream, five at first, the matched
letters marked, each with its time as a link and "Play here".

**All trips, then one (section 19, T-045, D-208).** `trip.html` shows every trip as a card,
the newest first: picture, days, countries, streams, kilometres, and a small drawing of its
route if it has one. Buttons with the years narrow it down (`?y=`); series that are no trips
stand below. There is no drop-down.

`trip.html?c=<slug>` is one trip: an arrow to the trip before and after with its name, one
line of numbers (hours, streams, km, words), the row of its days, the chosen day beside the
route, the trip's moments, challenges, confirmed words and counters. A word opens its
streams. A trip of more than 62 days has hours per month in place of the days, and a month
opens its streams. An unknown name shows all trips.

*A day (D-121, T-059, D-208).* The row has a picture for each day with a stream, with its
hours and place; days without one are a single pale box. A long row scrolls sideways and
opens with the chosen day in sight. For a keyboard it is one stop, and the arrow keys go
from day to day. The day shows date, hours, kilometres, and for each part of the stream its
picture and its chapters, eight at first, each with its time and "Play here". A day with
nothing beside it, as in a trip without a route, has two columns and sixteen at first (round
12). `<` and `>` go to the next day with a stream. The day is bright on the route, the
others faint. The page opens on day 1, never on the last day. `&d=<date>` is the address of
a day; a date and not a number, because one number can stand on two dates.

A press on a card or an arrow draws the page anew without loading it, and the browser's own
back button works (`staysHere` in `common.js`).

Every collection has this page; the tab is called "Series" when none of them is a trip,
and is hidden when there are none. A part with nothing to show is left out. The page of a
year and the map link to it.

**All years (D-208).** `year.html` alone shows every year as a picture with its days live
and its countries, the newest first, each with "Show it"; below them the numbers of
everything. In lines of four the newest year, or the two newest, are as large as four cards
when the last line would have a hole otherwise (round 12). An unknown year shows this page,
too. `?show=1` without a year plays the newest.

**The countries of a year as a list (D-260, T-225, 2026-12-31).** Each country under "Where
it went" has its flag, and "Copy the list" gives one country in a line with its flag, in
the order of the visits, for a post or a description. A system without flags (Chrome on
Windows shows "SG") gets them from a font of 78 KB out of Twemoji, CC BY 4.0, asked for only
where a flag stands.

**One year (D-144, T-094, built 2026-12-28).** `year.html?y=<year>`, from `years.json`:
`{year: {videos, streams, hours, days, first, last, runs, months: [[hours, days] x 12],
longest, week, words, different, silent, later, countries: [[code, name, number, first
day, months]], challenges, said}}`. Parts without content are not there. A video without a
date is in no year. `year.py` counts with the functions of `stats.py` and `recap.py`, so
the pages agree. From top to bottom (D-152):

0. The row of all years with small pictures, and an arrow to the year before and after.
1. Its numbers in one line, and "Show it".
2. *The best of the year:* up to five chosen moments with a picture, each of another stream,
   those for a new viewer first and then the newest. One is large. A press plays it. A year
   without moments begins with 3.
3. The world in Equal Earth, where every country has its true size, cut to where the year
   went, the countries lit in the order of the visits, new ones in another colour. Beside
   it a square for each day, darker with more hours, hours per month, and the longest run
   and stream in one sentence. Without a country the hours stand beside the squares.
4. *Month by month:* cards of one height, so no month leaves a hole: a picture with the
   name on it, one line of countries, two lines, a foot. The lines are chosen moments as
   they happened; where there are fewer, the longest streams, pale and without a sign to
   play. "Show more" opens the others. On a phone a year that runs begins with its newest
   month.
5. Longest streams, trips, challenges, confirmed words, counters.

A year that still runs says until which day it is counted. Rules:

- Places, moments, confirmed words and challenges wait like a route (D-107); hours do not.
- It never says how many days were off, and compares no year with another.
- At most 17 pictures, one a month and five moments, and a small one for each year in the
  row, asked for as they come near the
  screen: a server gives one address so many at once and no more. No picture stands there
  twice while there is another. The large one (D-150) is taken only where the small one
  would be drawn wider than it is. The outlines (1.5 MB) are loaded only when the map is
  reached.
- The tab "Years" leads to it from every page (D-148), and a door on the first page
  (D-206), with the days live: the year of the newest stream, and through its January the
  year before. The year chosen on the Streams page and the months on Stats link to it too.
  Six tabs fit in one line from 360 pixels on.

*The show.* "Show it" lays one card at a time over the whole window, in full screen, dark
in both themes, in letters that are read from a sofa or in the corner of a stream. Next:
right, down, space, PageDown, a click, a swipe to the left. Back: left, up, PageUp, a
click on the left third. Escape closes a player first and then the show. Nothing goes on
by itself and nothing makes a sound unasked. The bar with the buttons hides after 2.5
seconds. `&show=1` opens it without a press and without full screen, for the
browser of a streaming program.

*A picture to post (D-154).* "Save as a picture", beside "Show it" and on the last card of
the show, writes a PNG of 1600 x 900: the year, the name of the site, four numbers, the map
with its countries, six photos. Without a country it shows four larger photos in the place
of the map. The browser draws it (`yearpicture.js`) from files of the site and hands over a
file; nothing is sent. It leaves the login for good, so:

- No title of a stream, because a title may name a town. The finest place is a country.
- No photo of a stream whose places still wait. `later` in `years.json` is the list of
  them; the page shows only how many they are.
- One photo a month, from the first month to the last: a chosen moment, else the first
  stream in a new country, else the longest. A photo that does not come is left out.

*Which country is this? (D-155, D-197, D-204).* A game on a page of its own, `guess.html`:
ten questions, and for each a tap on a globe without names. Then the country lights up,
with the distance, the stream with its title and "Play here". The first page leads to it; it
has no tab, "Map" is marked there.

- **The globe** (`globe.js`) is the satellite picture with the borders in white and nothing
  else: no name, no road. The borders come from the outlines that the points are measured
  with (`sharedEdges`), so no street map is loaded, and what somebody sees is what counts.
  A turn of the globe is no answer: a tap sets the pin, "This is my answer" sends it. The
  answer turns the globe until pin and country are both beside the panel, with the shortest
  way between them.
- **By keyboard** the arrows turn the globe, with Shift in small steps, Enter sets the pin
  in its middle and Enter again answers.
- **Without WebGL, without a satellite picture (`[features] satellite`) or when the library
  does not load** the page has the flat map of the outlines, with the same questions and the
  same points. The result is on a flat map for everybody, because a globe hides half of ten
  places.
- A round loads about 3 MB on a computer and 2.5 MB on a phone, a third of it tiles
  (measured 2026-12-30 with an empty browser).

- **A press on the large picture (D-242)** shows it across the whole window. Esc or another
  press closes it, the arrow keys go to the others of the question. On a phone every picture
  opens that way, twice as wide as the screen while it is held upright, and a finger moves
  it.
- **Asked with the place, not with a face.** A question shows two or three pictures of the
  exact seconds in which a place, a town or a chosen moment was named (D-172), one of each
  part of the stream, the one with the most detail: `guess.shots`. Only a stream with two of
  them is asked. An archive that has too few for ten questions in four countries asks with
  the picture of the stream, as before.
- **What somebody took out** lies in `data/diary/game.toml`: `off = "game"` for a picture
  that names the country or shows a child's face, `off = "site"` for one that is to be
  nowhere. A mistake in that file stops the export (D-170). The desk's page "Game"
  (`gamelist.py`) draws the 30 days as the next export will and writes these lines; the next
  best picture of the stream comes in the place of one that is out, or another stream.
- **Ten a day, the same for everybody.** The export draws them (`guess.py`) for the next 30
  days and keeps them in the table `guess_days`. A day that was drawn stays as it is; only a
  stream that can not be asked any more is replaced, and only that one. Before, the page
  drew them itself, so every export changed the ten in the middle of a day.
- A day is one of UTC: the new ones come at the same moment everywhere. Who played sees the
  result and how long it is until then. There is no second round.
- A site without an export for 30 days shows its days again from the first one.
- No stream comes twice within 90 days, where the archive has enough of them. None from two
  countries, none without a picture, none that went from YouTube. A country with many
  streams comes more often, but not in proportion.
- **Points:** 100 in the country, else 100 e^(-km / 2000) to its border: 95 at 100 km, 61
  at 1,000 km. A country that a finger covers counts from 30 km. `landGap` in `wordlib.js`
  measures to the outlines of the globe.
- The result is text for a chat (D-201): the day, the points of each answer with a sign,
  five in a line, their sum, the link, and no country. The sign goes with the number: a
  target for 100, then others from 90, 70, 50 and 25 on, and ice below. The ten pictures
  stand above it with numbers, so people can say "number 4", and each has its title, day,
  town and trip.
- A stream of the days ahead without pictures of the place gets its own in large (D-150).
- The title is not in the page before the answer, because many titles carry the flag. The
  answers are in `guess.json`; who looks there spoils only their own game, and a server
  that keeps them would be another kind of site (D-011).
- It needs ten such streams and four countries. Otherwise the first page has no door to it.
  `[features] guess = false` removes it.

*Where exactly was this? (D-236, T-195) `[built 2026-12-30]`.* The second game of the day,
at `guess.html?exact`: ten other pictures, and the kilometres to the place itself count.

- **One after the other (D-237).** The page opens with the country, as before. Its result
  has the button "Now the exact place", and nothing else leads there: the ten countries are
  the warm-up. `guess.html?exact`, from a shared result or from "What's new", opens the
  country game as long as one of its ten has no answer in that browser, and says so in the
  first question. Each game has its own ten, its own points and its own text to share, and
  shows the points of the other one once that is played.
- **Other streams.** After an answer the first game tells the title and the town, so with
  the same pictures the second one would be no question. A stream that one game asks is not
  in the other one for a week, in a small archive not on that day.
- **Where a stream was** (`guess.spots`) is what the site shows anyway: on a trip with a
  route the place of a moment, with the pictures within five minutes of it, and one picture
  is enough. Elsewhere it is the town, of a stream with exactly one that a person said. A
  town that only the fan site named is left out, because nobody looked at it, and so is
  everything hidden: both lists come without it.
- **Points:** 100 up to 25 km, because a town is a point in its middle, then 100 e^(-km /
  700): 83 at 134 km, 24 at 1,000 km.
- It is drawn and kept as the first one (`guess_days`, the numbers 10 to 19). Where thirty
  days can not be filled there is no second game, and nothing points to it.

*The game on a phone (D-237) `[built 2026-12-30]`.* Up to 720 px wide the globe has the
screen, at least 60 % of its height, and the rest is small:

- The menu of the pages is gone while somebody plays; the name of the site stays, and the
  result has the menu again.
- One line has the question, the points and which of the ten it is. Where the text is so
  large that not all of it fits, the number goes, because the ten marks below say it too:
  full is right, more than half is near, a quarter is far.
- The pictures lie large over the upper part of the globe. The first touch of the globe
  makes them a row of 56 px, and a press on one shows it large again. The globe has the
  room of the row from the beginning, so it does not move under the finger.
- The answer is a card of three lines: what it was with the points, how far with "Next",
  and the title of the stream with a play sign. Day, town and trip are in the result.
- **Two fingers zoom the globe and never the page** (`touch-action`). A page that is zoomed
  already may be made small again, and the result can be zoomed, because some people have
  to.
- **The text of a phone has the size its owner chose.** The line on top, the pictures, the
  button and the credit stand in one column. Nothing is placed by a distance in pixels from
  the edge, so nothing lies on a button when the text grows. The tests play at 360, 412 and
  430 px, with text of 100 and 130 %.
- The flat map keeps its layout, below the pictures.

*The pictures on a computer `[built 2026-12-30]`.* The panel is as wide as the height of the
screen allows, from 470 to 834 px and at most 46 % of the width: the first picture is 436 px
wide on a small screen, 511 at 1366 x 650, 616 at 1536 x 730 and 800 from 1920 x 950 on. The
files are 320 px wide, so more would only show blur. On a low, wide screen the two small
ones get smaller for it. Two pictures, and the one beside the answer, are cut a little above
and below where the height is short. Nothing of the panel lies below its edge.

*When the next game comes `[built 2026-12-31]`, D-239.* The day of the game is one of UTC,
so in Europe the old ten are still there an hour after midnight. The result says it with a
countdown to the second, the hour where the visitor is, and 00:00 UTC. The door on the first
page counts, too. At zero both say that the next ten are there.

*Its cards (D-151).* The cards that tell of a place or a day are pictures over the whole
screen, with the words on their darkened lower part, because a face is in the upper one:

- A month: its longest stream that is on none of its moments, then the numbers, and the
  chosen moments with a play button that opens large. Three or fewer have a picture each,
  more of them are a list of up to six. (Until 2026-12-28 each moment was a card of its
  own; with thirty moments the show had 51 of them, too many to sit through.)
- The countries that were new: all on one card, up to 24, each with its picture, its name
  and its first day. The last row is as wide as the others.
- A trip with a route: its map, up to five days named on it, and three of its streams. A
  trip without one: its largest picture and three streams.
- The end: the pictures of the year, four numbers, and "Again".

Two cards show the same picture only when there is no other. The large picture of the next
card is asked for in advance. Without a large one (D-150) a month is as it was before:
small pictures, at most 480 pixels wide, beside its words. The size of a name follows its
longest word, so no word is broken in two.

**Moments (section 19, T-042, D-209).** `moments.html`: the operator's chosen moments as
cards, "start here" for a new viewer (`start = true`), by trip and tag (`?k=`, `?c=`). The
picture of a card plays the moment. Below it stand its name, the day, the country or the day
of the trip, and two small signs, keep and copy. "Suggest a change" is in the player; it
stands on the card only where nothing plays on the page. Three cards to start with fill the
line. The tab and
the line "New here?" on the Streams page exist only with a moment. "Random moment" in every
page's header opens a small card and never a stream unasked. It draws from the chosen ones,
and every second time from the chapters while fewer than 20 are chosen. It knows only what
the site knows, so never a minute that was taken out, and it passes by chapters that name a
stalker, an assault or a break-in (D-114, `[site] never_random`): the export marks them in
`titles.json`, and search and lists show them as before.
"Copy" (D-154), on the card of a moment, on that card and in the player, copies the title
and the link with its second, for a chat that plays it. Only the last one pressed says
"Copied".

"Suggest this moment", on that card and in the player, copies one line, a link and a name.
Nothing is sent. `vodlore moments add` reads such lines from its input, so a stranger's
text never passes a shell. `[features] random = false` and `suggest = false` remove them.

A card shows the picture of its own clip, else the small picture of the stream, never wider
than about 340 pixels, because it has 320. On a phone "Start here" keeps its cards and the
others are one list.

**Own clips (D-082, D-100, T-043).** Off by default (`[clips] on_page = true`). `vodlore
clips` makes `data/own/<id>_<second>_<seconds>.mp4` and a still picture for each chosen
moment that asks for one (`clip = 20`), from the local video or a fetched range: H.264
`yuv420p`, AAC, at most 720p, index at the front, at most 60 s, about 6 MB for 20 s. That
plays in every browser. The export links them into `data/clips/`. On a card the clip runs
without sound after the pointer has rested on it for 0.3 s; a press opens it in the player,
in the place of YouTube. Only the clip that plays holds a `src`, or each card keeps a
connection open. A stream removed from YouTube has its clips removed by the next export,
also with `keep_removed`, and so has a clip that touches a minute taken out later.

### The site's own words in another language (T-085, D-135, D-140) `[built 2026-12-25]`
Titles, names and what was said stay as they are; captions have their own translations
(section 20). This is about the page's own words: buttons, headings, sentences, dates.

- **Where the words live.** English stands in the scripts and pages. `site/lang/ko.json` is
  `{English: Korean}`. Every script asks through `say(text, {places})` of `say.js`; the
  words of the HTML files are replaced once before anybody sees the page.
- **Sentences, not pieces.** A sentence is one text with places in it, `{n} of {all}`,
  because another language puts its words in another order. A place that holds a sentence of
  its own ("3 videos") is filled with the translated one.
- **Numbers.** English has two forms (1 video, 2 videos), Korean one, others up to six. The
  key is always the form for many; a file may give one text or one for each form, and the
  browser knows which number takes which (`Intl.PluralRules`). Dates, months, country and
  language names come from the browser too.
- **Which one.** The language chosen with the button, else the first of the browser's
  languages that the site has, else English. The button names the next language in its own
  words. The body stays hidden until the words are there, five seconds at most; when the
  file does not come, the page is English and says so.
- **Checked:** `tests/test_language.py` reads every text out of the code and fails on one
  that is missing, left over, not translated, or has other places. `test_language_pages.py`
  shows every page in a made-up language that puts each text in brackets; what stands on a
  page without them can not be translated by anybody, and fails.
- **Not translated:** the setup page and the desk, which only the operator sees; own names
  of achievements in the operator's file (the twelve that every archive has are); the feed.

## 18. Supercut (M4) - DB store + clip-range fetch

Primary use is "where was the word said" - full VODs on disk are terabytes and NOT
required. Bulk VOD download stays out of scope.

**CLI** (runs inside the archive; no lock - writes only distinct cache files,
no DB writes):

```
vodlore super QUERY [--collection SLUGS] [--year Y] [--date A..B]
    [--pre S] [--post S] [--gap S] [--captions]
    [--order chrono|reverse] [--order-ids IDS] [--order-file F]
    [--local-only] [--yes] [-o OUT] [--demo] [--keep]
```

Removed from the old dialect: `--subs/--videos/--vids/--trips` (the DB is the
manifest; `--collection a,b,c` is the cross-source form) and `--collapse-gap`
(collapse_gap is baked into the tokens blob via `[parse]` - a flag would lie).
Order modes trimmed to `chrono` (collection day/part, else effective date) and
`reverse`, plus strict `--order-ids`/`--order-file` (only listed youtube_ids,
in that order); dropped id/title/upload modes are re-addable if a use appears
-- `vodlore videos` output feeds `--order-file` meanwhile.

**Clip collection** = the `search` path: `candidates()` prefilter -> filter by
`--collection` (join `video_collections`) and `--year`/`--date` on the
effective date -> decode `tokens.blob` -> `occurrences()` -> pad `--pre/--post`
-> `merge()`. Ordering: collection-major (slug order as given) -> `day IS NULL,
day, part` -> effective date -> id; a video in several selected collections
appears once (first wins). Clips stay time-ascending within a video. Honesty
warnings: matching candidates that are index-dirty ("run `vodlore index`");
`sha1(subs file) != subs_sha1` = hand-edited SRT awaiting re-index (stale
blob). Hidden videos are included - hidden is a site concept, `super` is
operator-side (same as `search`).

**Per-clip VOD resolution:**

1. `local_path` file exists -> use it (`has_video()` + 0.9xduration checks);
2. else fetch the clip (unless `--local-only`): cache lookup
   `data/clips/{yid}_{A}-{B}.*` with `A = max(0, floor(cs) - 1)`,
   `B = ceil(ce) + 1` clamped to `ceil(duration)` (int-second keys = reuse
   across runs; merge() runs first so overlapping occurrences fetch once);
   miss -> `yt-dlp --download-sections "*A-B" --force-keyframes-at-cuts
   -f <fmt> -o data/clips/{yid}_{A}-{B}.%(ext)s`.
   **`--force-keyframes-at-cuts` is load-bearing**: sections otherwise cut on
   keyframes, the clip's true start in VOD time is unknown, and the precise
   trim mis-cuts. With it the clip spans exactly A..B ->
   `extract(clip, cs-A, ce-A)`; everything downstream (re-encode concat,
   captions, spacer) is unchanged. Format = `bv*[height<=H]+ba/b` from
   `[clips] max_height` (default 1080; 0 = source);
3. neither -> warn + skip (counted). `yt_removed_at` + no local file = warn +
   skip without a network call.

**Fetch behavior**: one yt-dlp call per missing clip, `[ytdlp]` pacing +
`extra_args` honored; error classification reused from fetch.py. One rate-limit
policy with the caption fetch (defect D3, T-004, D-061): a bot-challenge/429 refuses that
clip, the run goes on, and `halt_after_consecutive_rate_limits` refusals in a row
halt it (the clip cache is the checkpoint, a rerun resumes). A run with any refused
clip renders nothing and exits nonzero: a cut with holes a rerun would fill is not
worth its re-encode. Gone/age-gate/other warns + skips the clip and **never**
touches `subs_status`. Before fetching: "N clips (M cached, K to fetch, ~X s of
video)"; K > 25 prompts y/N unless `--yes` (runaway-word guard). Progress per clip
(defect D4, T-006): yt-dlp hands a section to ffmpeg and its own progress hook fires
only at the end, but ffmpeg's stats line reaches stderr about twice a second
(measured on a loopback download); vodlore streams stderr and shows the window's
seconds done and the bytes. Exit-0-but-no-file = per-clip error; `.part` leftovers
warn; fetched clips pass `has_video()` too (audio-only VOD section). Every fetched
or cached clip must last its window within 0.5 s (T-005, D-062; up to a second short where
the window is clamped at the video's end): a clip that does not would cut the wrong
words, so it is renamed `<name>.rejected`, skipped, and fetched again next run.

Format notes: `.mp4` bake works fully remote; `.edl` references original VOD paths,
so it forces `--local-only` behavior; `--demo` needs no media at all (prints
yid/date/range/context + YouTube `&t=` deep link). The mixed-resolution bake warning
probes every unique source - local VODs and fetched clips alike.

**A timeline that can be edited (D-210)** `[built 2026-12-30: T-165]`. `.xml` points to a
local VOD where there is one. Where there is none, each moment is loaded with 5 seconds more
on both sides and written as `<name> clips/01 <title>.mp4` beside the timeline, whose cut
stands at the moment itself: the editor can pull it 5 seconds longer. The room ends where a
minute begins that the site keeps to itself. The files are H.264 and AAC, because what
YouTube sends is often VP9 in `.webm`, which Premiere and Resolve do not open. Every clip
has its sound, one track for each channel, linked to the picture. A rate like 29.97 is
written as 30 with `ntsc`; without it a cut an hour into a local VOD was 3.6 s off.

## 19. Diary & engagement layer `[built 2026-12-24]`

**What is built, in this order:** places and visits (T-038), the Countries view (T-039),
moments (T-042), achievements (T-044), challenges with the trip recap (T-045). The rest of
this section is a store of ideas, and none of it is promised: chat replays, bingo cards,
recap films, the challenge pool, templates.

**The two files that start it:**

```toml
# data/diary/places.toml
[[visit]]
country = "KR"
videos = ["<youtube id>", "<youtube id>"]
kind = "stream"            # or "transit" for a layover (D-050)

# data/diary/moments.toml
[[moment]]
video = "<youtube id>"
t = "1:02:45"
title = "Fish market"
tags = ["food"]
start = true               # also under "Start here"
clip = 20                  # seconds of an own clip; leave out for none
```

`[[reject]]` blocks of the same shape name titles that mention a country nobody was in, and
a reject wins over a visit. The commands only append to the file, each id with its date and
title beside it, so a wrong line is found by reading and undone by deleting it (T-038,
built):

- `vodlore places suggest [CODE] [--alone]` reads flags and names in titles; writes nothing.
- `places confirm --single-flag` writes every title with exactly one flag (D-052).
- `places confirm --trips` writes the countries under each trip's route, per video: 3 km of
  the video's way in a country, or a tenth of it.
- `places add CODE <id>...` and `places reject CODE <id>...`, with `--trip SLUG` for all of
  a trip and `--transit` for a layover.

A trip has no `countries` key of its own: `places add TW --trip <slug>` does the same and
leaves one file to read. A broken file is skipped loudly and changes nothing. Nothing
unconfirmed reaches the site, and a place waits 14 days like a route (D-107).

The archive doubles as the streamer's travel diary and as a **follower-growth
funnel**. Research base: IRL-stream fandom loves gamified progress (cycling
marathons: live km/map/heart-rate overlays, goal ladders), travel-vlog quest
formats ("visit every country" counters a la Drew Binsky), and fan-made VOD
archives (vodarchive.com, the community Projekt Melody archive) grow audiences
through one loop: **a fan shares a timestamped moment link -> a new viewer lands on
a great 30 seconds -> follows**. Design principle: every stat, challenge, and place
page terminates in shareable moment links - site permalink (URL params) + "watch on
YouTube at timestamp" out-link. The archive is a funnel, not a museum.

**Post-hoc principle**: vodlore never touches a live stream - it archives what
already happened. Live-interaction ideas (live bingo overlays, wheel widgets,
chat games) are permanently out of scope; their *aftermath* is exactly what the
diary records.

**Source of truth = TOML files** in `data/diary/` (hand-edited - same files-canonical
philosophy as subs); `update`/`index` imports them into DB tables; export emits one JSON
file per kind (`moments.json`, `recap.json`, ...). Static site stays read-only; GDPR
posture unchanged (no accounts, no tracking; what a helper sends is a file that the
admin accepts, section 24, never something a visitor writes into the site; section 27
says what a login would keep).

Draft schema:

```sql
CREATE TABLE visits (video_id INTEGER NOT NULL, country TEXT NOT NULL,   -- v7, built
  kind TEXT NOT NULL CHECK (kind IN ('stream','transit')),               -- D-050
  PRIMARY KEY (video_id, country)) WITHOUT ROWID;   -- ISO 3166-1; dates: the videos'
CREATE TABLE challenges (seq INTEGER PRIMARY KEY,                       -- v10, built
  collection_id INTEGER NOT NULL, title TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('done','failed','open')),
  have NUMERIC, target NUMERIC, unit TEXT, note TEXT,   -- "470 of 500 km"
  video_id INTEGER, t INTEGER);                         -- its moment, NULL for none
CREATE TABLE trip_words (collection_id INTEGER NOT NULL, key TEXT NOT NULL,  -- v10, built
  word TEXT NOT NULL, PRIMARY KEY (collection_id, key)) WITHOUT ROWID;
CREATE TABLE year_words (year TEXT NOT NULL, key TEXT NOT NULL,              -- v16, built
  word TEXT NOT NULL, PRIMARY KEY (year, key)) WITHOUT ROWID;   -- [[words]] year = 2024
CREATE TABLE moments (video_id INTEGER NOT NULL, t INTEGER NOT NULL,         -- v8, built
  title TEXT NOT NULL, tags TEXT NOT NULL,         -- a JSON list
  start INTEGER NOT NULL, clip INTEGER,            -- "Start here"; seconds of an own clip
  PRIMARY KEY (video_id, t)) WITHOUT ROWID;
CREATE TABLE counters (seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE,     -- v15, built
  name TEXT NOT NULL, words TEXT NOT NULL,         -- a JSON list, as written
  every INTEGER NOT NULL, collection_id INTEGER,   -- each mention counts; one trip or NULL
  show INTEGER NOT NULL);                          -- on the site
CREATE TABLE counts (counter TEXT NOT NULL, video_id INTEGER NOT NULL,       -- v15, built
  t INTEGER NOT NULL, PRIMARY KEY (counter, video_id, t)) WITHOUT ROWID;
CREATE TABLE counted (query TEXT NOT NULL, video_id INTEGER NOT NULL,        -- v15, built
  at TEXT NOT NULL, PRIMARY KEY (query, video_id)) WITHOUT ROWID;   -- found words, kept
```

**Counters** (T-093, D-143, built 2026-12-26). Anything a team wants to have counted: cats
petted, buses missed, a phrase of the streamer's. A counter has a name, the words to look
for, all streams or one trip, and one of two kinds, because saying is not doing:

- **Every mention counts.** The words themselves are the number, jokes and old stories
  included. Single words are counted by the word index, so the number is the one that the
  Words page shows, and a test compares them. It links there.
- **Only what a person confirms.** The desk (section 24) shows one place for each 20
  minutes in which the words fall, and somebody presses "Counts" or "No". What nobody says
  aloud gets a "+1" beside any line of a stream. Each one is a second in a video, so it
  obeys what a chosen moment obeys: a cut or held minute, a fresh or a removed stream takes
  it off the site and the number goes down with it.

```toml
# data/diary/counters.toml
[[counter]]
id = "cats-petted"
name = "Cats petted"
words = ["cat", "petting the cat"]
trip = "island-loop"       # leave out for all streams
every = true               # each mention counts; leave out for confirmed ones
show = true                # on the site; leave out to keep it to yourself

[[count]]
counter = "cats-petted"
video = "<youtube id>"
t = "1:02:45"
no = true                  # somebody looked, and it does not count; leave out for yes
```

A counter is off the site until somebody switches it on. A trip's page shows its number
with a bar for each day, in a row under both columns (inside one of them two counters left
the other half of the page empty), the Stats page one for each year, and every confirmed
one opens its second. There is no time of day: YouTube knows when a stream was uploaded,
not when it was live. A phrase is looked for once in every stream, 25 ms each, so about 40
seconds for one that falls in 1,500; what was found is kept in `counted` until the words
of a stream change, which triggers on `tokens` notice by themselves.

- **Stats page** (extends M6 stats): headline country counter ("x of y" against the
  pinned list it names, D-051),
  days/hours/streams per country, km per trip from existing `geo_routes`, firsts
  timeline (first time in each country), "on this day N years ago".
- **Challenges** (T-045, drawing A accepted 2026-12-24): done, failed
  or not finished, a bar for x of N, a link to the moment. Drawing A shows them inside a
  trip's recap, drawing B on a page of their own.
- **A challenge of no trip** (T-226, D-261) `[built 2026-12-31]`: `[[challenge]]` without
  `trip` belongs to everything. It stands first on `stats.html`, and in the year of its
  stream when it has one. "Suggest a challenge" stands there, too, and in the box of a year;
  it goes the same way as one of a trip. Between programs its trip is called `"0"`, which
  the receiving program of before knows already.
- **Per-country view**: streams, hours, visits, challenges, top moments; map
  choropleth of visited countries (self-hosted GeoJSON overlay - no new deps).
- **Moments page**: operator-curated "start here" best-of - the funnel's landing
  page for new viewers; random-moment button (M6 (dice)) draws from it too. YouTube
  has no Twitch-style "save moment", so vodlore fills the gap post-hoc:
  - **Chat-replay suggestion pipeline** (optional): yt-dlp also downloads the
    VOD's chat replay (`live_chat` JSON track) into `data/chat/` (same pacing
    rules as subs); a pure-python pass computes messages/min density spikes +
    superchat markers (the VOD-Highlight-Analyzer approach) and emits *suggested*
    moments. The greasyfork script's CSV export is accepted as an alternate
    import. Suggestions are a queue, nothing more - **admin confirms** each into
    `data/diary/moments.toml`. No automatic moments (subtitles/chat alone
    misfire), and no change by anybody without the admin's click (D-124). The first archive
    has nothing to feed this: none of its videos has a chat to replay, because they
    were uploaded and not streamed on YouTube.
  - **Deletion resilience**: streamers sometimes delete a VOD on purpose
    (protection - a feature). Its moments leave the site with it (D-104); the files
    keep them, so they are back when the video is. Deleted media is never re-hosted.
- **Templates & pool**: packaged starter TOMLs - visit capital, national park,
  local dish, learn 10 words, street-food-only day, use local transport, ...;
  `vodlore diary template CZ` emits one into `data/diary/` for the operator to
  expand. Separate **challenge pool** file feeds the wheel format: candidate
  dares (steps/km goals, food dares, cosplay, ...); a donation spins, the picked
  entry becomes a tracked challenge row with status + optional progress/target.
- **Trip recap** (T-045, drawing A): export emits per-collection `recap.json` (days, km,
  streams, hours, words, challenges, moments). It is made for every collection, so a
  series without a journey has one too, without route and km. The words of a trip are
  shown only when the operator confirmed them: measured on the real trips, a companion's
  first name is among the top words of two in three (round 2). `recap.json` counts hours
  per day, streams, words, countries and which of them were new; a stream younger than the
  delay is in no number, `later` says how many wait. A challenge whose moment is cut,
  waits, or lies in a stream that left the site goes with it, because its title tells the
  same (as D-104). Visual assets - SVG charts, short recap videos ("3-week trip: what all
  happened?") - are AUTHORED offline from that JSON (svg-diagram / manim-style tooling)
  and dropped into `site/` as static files. No charting JS runtime, no plotly vendoring;
  the site stays dumb.
- **Retrospective bingo**: per-trip card generated from what actually happened
  (completed challenges + moments sampled into a grid) as a static page/image -
  a shareable trip summary. Live bingo during streams = out of scope (post-hoc
  principle); this is its archived counterpart.
- **Milestones**: 100th stream, 1000th hour, first stream in each country -
  computed from existing rows, each deep-linking its video. Committed M7 scope.
- **Word stats crossover**: "most said word per country" from existing
  `postings` x `visits` - near-free given the word index. Committed M7 scope.
- **Country derivation helper** (optional): suggest `visits` rows from existing
  geo anchors/routes via pure-python point-in-polygon over vendored Natural Earth
  country polygons; operator confirms - never auto-writes.
- **Supercut tie-in**: `super --challenge <id>` / `super --moments <tag>` renders
  completion/highlight reels from evidence timestamps (M4 machinery unchanged).
- Idea backlog (recorded, NOT committed): donation-credit leaderboard (most
  challenges funded / highest completion rate - consent questions first).

### The goal and the own count (T-122, D-163) `[built 2026-12-29]`

An archive knows the countries that somebody noted. The streamer knows how many it were, and
often says so on stream: more than the archive has found. Some have a goal, too.
`data/diary/goal.toml` holds both:

```toml
[[goal]]
countries = 50

[[own]]
countries = 40
video = "dQw4w9WgXcQ"
t = "1:12:30"

[[never]]                  # not going there (D-169, section 28)
country = "AQ"
```

The globe shows the higher number large, "of 50 countries, the goal", below it the day of
the own count as a link to its second, and how many of them are found. The years of the
slider have the own count that was the newest then. The desk's page "Countries" writes the
file and says how many are still to be found. Without the file everything is as before.

### Places and achievements `[built 2026-12-23: T-038, T-039, T-044]`

Research: `RESEARCH_travel_trackers.md` (2026-11-10). No tracker app is used or called,
at build time or from the site (D-004); vodlore takes their ideas only. A GPX file a
tracker exports enters through `geo import` like any route (section 8).

**Where a video's places come from.** The first source that has one wins, the same shape
as the date chain (D-038):

1. a hand entry in `data/diary/places.toml` (files canonical, like the other diary files);
2. the trip's route (M5), by the outlines of the countries under it, confirmed as a trip;
3. a suggestion from the title: flag emoji, country, subdivision and city names. A
   suggestion is never published (D-052): the operator confirms it into `places.toml`,
   and titles with a single flag can be confirmed in bulk.

Measured on the practice archive (2026-11-10, aggregate, research doc "Measured"): more
than a third of the titles name a country by flag or name, and half of those carry a flag
emoji, none in the first years; one in nine names two or more countries, often a plan or a
route ("... before I go to Lisbon", "Norway to Finland"); no info file carries a location.
In the early years fewer titles name a country, so trip TOMLs and hand entries carry them.

**What counts as a visit** (D-050): a stream from the place. A stream from an airport
layover is a transit visit: recorded, shown in its own style, outside every main count.
One video can visit several places (a border crossing day).

**Every count names its list** (D-051). A count is "x of y" against a pinned list file,
and the page names the list. Countries: Natural Earth (public domain; outlines for the
globe, continent fields, Taiwan and Kosovo included): 238 with a code of their own. Eight
island groups it files under "Seven seas" go to the continent the UN counts them in, so the
Maldives are in Asia. A separate achievement counts UN members, x of 193. Further lists,
each a NEW data file with its own D-row before code (D-018): admin-1 states, provinces
and prefectures (Natural Earth, without its columns of unclear licence); cities over a
population line (GeoNames `cities15000`, CC BY 4.0, so the site credits GeoNames; that
names the data, not the tool, D-003); national parks and heritage sites (list and
licence not yet searched; not before D-102's lists are on the site).

**Achievement families.** Definitions are data: `achievements.toml` in the package holds
D-102's first set, and `data/diary/achievements.toml` adds an archive's own (a name, a
list of country codes or a set by name, and how many are needed). Export computes them
from `visits` into `achievements.json`; the stats page lists the reached ones with a
link to the stream that completed each, where that is proven (section 26), and the
others with a bar. The whole list of ideas, of which the first two are built:

- Country count tiers, such as 10, 25, 50, 100 (100 is the travel clubs' mark).
- Completion of a set: x of y in a continent, a region or a named set (the Nordic
  countries, the Baltic states), x of 193 UN members.
- Admin-1 completion: US states first (built, D-185: x of 50; Washington DC and the
  territories in a column of their own, as state collectors keep them), then the
  countries the streamer returns to.
- Cities: N cities over the population line in one country ("5 cities in Norway").
- Parks and heritage sites, from their lists.
- Firsts and returns: first stream in a country, back in a country in N different
  years, two countries in one day.
- Effort: km per trip from routes, hours streamed per country (stats page above).

Each unlock carries the visit that completed it (date, video, time), so every
achievement is a link into the stream (funnel principle above). No unlock percentages
and no viewer check-ins: one streamer, no accounts (D-004); "most-streamed place" is a
statistic instead. Thresholds and the first set of lists: D-102.

**Time.** Every visit has a date, so every count is "as of" a date. The globe and the
lists take a year or month filter (the countries of that month, the new countries of
that year) and a play-through in which countries light up in the order first visited;
unlock dates make an achievements timeline. Export writes `places.json` and
`achievements.json`; the page filters by date and never evaluates a rule.

**Globe.** `map.html` (section 17) colours visited countries from the Natural Earth
outlines over the self-hosted base, shaded by streams or hours; trip corridors and
routes as in M5; transit visits in their own style. How it looks and turns: section 17,
"The next phase". The list has 242 countries and territories, Antarctica, Greenland and Hong
Kong among them, and the page calls it that.

## 20. Translation `[built 2026-12-23: T-031 to T-033]`

Ruled in scope on 2026-10-01 (D-041), designed after spikes S1 and S2. Tasks T-031 to
T-033 build it.

**What it is for**, in the owner's priority order:

1. A sudden outburst in another language inside a mostly-English stream becomes readable
   in English. **Dropped (D-108):** the moments can not be found reliably.
2. Streams spoken in another language become accessible to English viewers: translated
   subtitle files, cross-language search, translated context beside the original on
   the site. (Captions in a supercut are out: D-083, D-092.)
3. The reverse direction, from English, for viewers who speak that language.

Directions for v1: Korean and Chinese speech to English, English speech to Korean
(D-042). Translating everything into any language is post v1; target languages must
therefore be data (a configured list), never code.

**How big it is** (practice archive, 2026-12-23): some thousand hours, nearly all of them in
one language. The few streams in another one took about 2.8 GPU hours into English beside
other work (2026-12-24, 5 of 35,883 lines lost); S1's rate had said 2. English to Korean
costs 0.046 GPU hours per hour spoken: 12 hours for river-2025, 26 for lake-2023, some weeks
for everything.

**Constraints already measured:**

- A translated track is DERIVED text. It never replaces or mixes into the original
  track's word index (principle 1); a cross-language hit is always marked "translated,
  not said".
- YouTube serves machine translations of a caption track, cue-level timing. The rate
  is NOT established: about one request per 2 minutes passed on 2026-10-01 by day (7
  requests), but that night 11 of 13 requests failed (5 confirmed HTTP 429, 5 with
  the reason not captured, 1 broken off mid-download), the last one after a 41-minute
  pause, while the original track of the same video passed half a minute later (spike
  S1 run log). The earlier "90 hours per language for a whole
  2700-video archive" was a projection from the daytime figure and is withdrawn.
- Use 1 cannot come from captions at all (defect D6): the text does not exist. It needs
  speech recognition on the audio of that moment. Ruling D-044: per-moment, on an
  audio range fetched through the existing clip cache, with an external tool
  (`vid2text`); never bulk audio download (D-008 stands).

**Calling the local model.** Any program here that talks to ollama follows the fleet's
checklist in the owner's notes on local models. Spike S1 already
sends `think: false` and caps the answer with `num_predict`, names `gemma4-vk` and gets
its 32768 context. Two items the spike does not show and app code must carry: this
machine keeps at most two models loaded (`OLLAMA_MAX_LOADED_MODELS=2` since 2026-10-27,
that repo's D-033 and checklist item 6, so the CPU embedder stays beside the translator),
and a call naming a third model unloads one, after which the next translation call
reloads it (8.0 to 8.5 s measured on a second computer: that repo's B-26 and
B-31); and an HTTP error carries ollama's reason in its body, while a 200 without
`eval_count`, with `done: false`, or with a `length` stop means the runner died or the
cap cut the answer, an error, never a translation. Thinking off is also the better
answer, not only the faster one: on the audit tool's review set gemma4-vk found 11 of 27
seeded bugs with thinking off and 4 with it on (that repo's B-33).

**Files (D-093).** Derived text has folders of its own, because everything in `data/subs/`
is an original track that the pick rule (D-065) may take:

- `data/translated/<youtube id>.<lang>.srt`: one cue per line of the original, where a line
  ends at a pause of 1.2 s, at the end of a sentence, or after 12 words (24 in English,
  because Korean puts a sentence in another order). Lines of sound tags alone are left out.
  An ordinary subtitle file; a player or an editor opens it.
One file per video and language, so nothing competes. The table `translations` (video,
language, the file's sha1, the original track's sha1, the maker's name, the date) says where
each file came from. A file whose sha1 is not the recorded one was edited by hand and is
never overwritten. A file whose original changed is reported as stale by `vodlore status`
and made again only on request.

**Index.** `vodlore index` reads the files into `tr_tokens` (a video's lines) and
`tr_postings` (language, word, video, number of lines), beside the originals' tables, with
the word as text: no ids, no slugs. `vodlore search --translated` reads them; the plain
search never does. Counts of what was said do not change. A line the program left as it was
is not listed, because it was said; neither is an English line in a Korean stream that the
program only tidied.

**What was taken out leaves the translation too (D-106).** A line goes when it touches a
cut, when it holds a blocked word, and when the original under it lost a word: a blocked
name comes back from a translation in another spelling. The export refuses while a track is
older than the entry.

**Export.** `data/tr/<lang>/<id>.json` holds a video's lines, `[[from, to, text, original],
...]` in tenths of a second, and `data/tr/<lang>/index-*.json` maps a word to its videos,
split by the shard rule of `data/words/`. The original line is in the file so that a page
asks for one file and not two. Three Korean streams with 6,485 listed lines are 0.48 MB of
lines and 0.05 MB of index. A third of the lines the program made equal what was said
(English words, sounds) and are not listed. `export_state` tracks the files like any other.

**Pages.** On the Words page a block "In translations" follows the results: date, time, the
translated line, the original line under it, and the words "translated by a program, not
said". It has its own count, and the filters hold for it. Where a stream has a translation,
an ordinary result and the map's "Words said here" show the translated line too.

**Configuration.** A list, so a new language is a new entry:

```toml
[translate]
model = "gemma4-vk"
[[translate.into]]
lang = "en"                      # every stream not spoken in English
[[translate.into]]
lang = "ko"
collections = ["river-2025"]    # English streams of these trips only
```

**`vodlore translate`** `[--to LANG] [--collection SLUG] [--limit N]` works that list,
newest stream first, one video at a time. It stops and goes on where it stopped; a file is
written only when it is whole. S1 lost 3.4% of the English lines because a batch came back
one line short. So the model gets whole sentences with numbered lines and must return the
same numbers; a batch that does not is asked again in halves. The same goes for an answer
that ollama stops because it repeats one word (HTTP 500, "token repeat limit reached"); any
other HTTP error ends the run. Over 2% lost is an error and no file.

**No `vodlore hear` (D-108).** Outbursts were to be found by the captions' lone "foreign"
and recognized in 12 s cuts (D-091). On twelve fresh minutes (S2, second run) 3 of 9 marked
ones held speech in another language that a cut gave back, where 6 were asked. The mark also
stands over music and shouting. A trip like lake-2023 would be two days of fetching for a
list that is mostly empty.

**The numbered batches held (T-032):** half an hour of English to Korean, 262 lines, none
lost, where S1 lost 3.4%. Source for Korean to English: the local model (D-074); YouTube's
own translations are dropped (D-076).

## 21. Geo and the map (M5) `[planned 2026-12-12; board accepted for v1, D-064]`

M5 gives the archive its third axis, location. Section 8 says how a trip is curated and
section 17 what `map.html` shows; this section is how geo gets in, where it lives and
what the export makes of it. The code is copied from wayword, never shared.

**What a trip carries.** A trip collection may carry four kinds of geo:
- route lines, one or more per day (a ferry splits a day into two lines);
- points of interest (POIs): a named point, a town, a camp, a border crossing;
- moments: a point tied to a video at a time ("day 11 starts" = video X at 0:50:21);
- track points: GPS fixes tied to video times, the spine that places a word occurrence
  on its day's line (wayword's `track.json`).

**Files are the truth (D-057).** `vodlore geo import <slug> <file>...` checks each file
and copies it into `data/geo/<slug>/`; it never writes the geo tables itself. Every
`update` and `index` re-reads `data/geo/` into the tables, as collection TOMLs are
re-read (`collections.import_all`): a broken file is skipped with a warning and its trip
keeps its previous geo; a change shows in the trip's `geo_sha1`. Formats:
- GPX (primary, section 8): tracks and routes become lines, waypoints become POIs;
- KML (Google My Maps): LineString placemarks become lines, Point placemarks POIs;
- GeoJSON (`.geojson` or `.json`): LineString and MultiLineString features become lines,
  Point features POIs;
- a CSV of anchors, `lat,lng,youtube_id,timestamp,label`, the hand-placed moments
  (wayword's `video_stem` header is read as `youtube_id`: its stems are YouTube ids);
- a CSV of track points, `youtube_id,t_seconds,lat,lng`. A CSV is told by its header.

No reader for the oldest trip's own format: wayword already converted it to GeoJSON,
and that is what the migration imports.

A line's day comes from `days.toml` beside the files (`[lines]` by the line's name,
`[files]` for every line of a file), else from the number in its name (`Day N`, `day3`:
wayword's rule; gpx.studio names a track after its file). A line with no day fails the
import and is named: wayword skipped such a line with a warning, and the route lost it.
A `data/geo/` directory whose slug no collection TOML names is skipped with a warning.
Coordinate order is each parser's job: the CSVs are `lat,lng`, GeoJSON and KML are
`lon,lat`, GPX is attributes; inside the code a position is always (lat, lng). A test
reads one known point through every format and expects one position, and a latitude
past 90 fails as "swapped" (the footgun in CLAUDE.md). The backup matrix (section 7)
gains `data/geo/`.

**A map that a fan made (D-146, T-098)** `[built 2026-12-28]`. A KML whose pins carry a
YouTube link and a time in their description is read by `fanmap.py`: such a pin is a moment
(`geo_anchors.pin` = 1), with its name, place, stream and second. A pin with a time and no
link takes the stream of its folder, because these maps have one folder for each stream.
Pins of one name within 50 m of each other are one place with several moments. A
pin without a time is a place. A second that has a place already keeps it, and one after
the end of its stream is left out; both are said. `geo import` takes the link of the map
too: only the map's id is read out of it, `curl` asks google.com once (https only, 60 s, 8
MB), and the file is kept as it came, as `map-<id>.kml`. `--new "TITLE"` writes the
collection from the streams that the pins name, each date a day, parts by the number in
their titles ("Part 9"), or in the order of the map when one has none. A map file with a
DOCTYPE is refused. A trip with such a map has at most 2,000 pins and places, since each is
held against every other one, and at most 20,000 positions of lines, since each is looked up
in the outlines of the countries, 0.3 to 0.7 ms. Both are counted before that work begins.

Maps sold in mainland China use a shifted grid (GCJ-02), and Google draws its street map
there in it: five landmarks of a real map lay 496 to 560 m from where OpenStreetMap has
them, and 6 to 64 m after the correction. So every position of such a file inside mainland
China is moved back at reading; Hong Kong, Macau and Taiwan are not shifted. `china_shift =
false` in `days.toml` turns it off for a trip.

*On the desk.* The page "Map" lists where somebody seems to have slept. An open place has
"Slept here" and "Not a bed", which write the key `bed` of `by-hand.toml`, and says why
visitors do not see it.

*The way between the pins.* No line (D-278, section 36; until 2027-01-02 it was dashed).
`guess: [days]` in trips.json names the days without a recorded way: they have no
kilometres on any page, no country counted under them, no street tiles between their
places. Where a second lies comes from the seconds of the two pins around it. The pages
say "Places marked by a fan"; `marked_by = "NAME"` in the collection file says the name
instead.

**Places wait (D-107).** `[site] place_delay_days` (14) holds back every route day and place
whose stream is younger. A day without a stream is dated from the nearest day before it that
has one, so a route planned ahead never shows early; a trip without any dated stream shows
nothing. A place belongs to its nearest day. While a trip is incomplete its street tiles
stay off the site too: the shape of the corridor would give the rest away. The days that may
show are part of `geo_rev`, so `update` exports on the day the next one is due.
A corridor is cut from what the site shows, so its outline tells nothing more. At every
export each cell of its region has to be one that the trip needs as it shows then (D-200).
One that was cut before a private place was named, before nights were hidden, or before a
stretch was taken out of a route is left out with a warning until it is cut again. A file
without its region is asked by its bounds, and only for what a zone hides: four numbers of a
box say no more. A line across 180 degrees is hidden like any other.

**Nights and private places (D-123; T-058, T-064, T-066)** `[built 2026-12-25]`. On a
route one day ends where the next begins: within 300 m on 64 of 70 nights of the practice
archive. That is a list of beds. Cutting the same distance off every line does not help:
"A Run a Day Won't Keep the Hacker Away" (CCS 2022) found the hidden spot behind such zones
in up to 85 % of 1.4 million Strava activities, above all because the true distance was
still shown. So:

- **Zones.** Every start and end of a day's line is a night spot. Around it lies a circle of
  1.4 to 2 km whose centre is moved at random, so that the spot can be anywhere in it up to
  500 m from its edge. The circle is drawn once and kept in the archive (`hidden_zones`):
  the same spot (within 500 m) has the same circle in every export and on every trip, so
  nothing averages out, and two old copies of the site say no more than one.
- **What goes:** every line inside a zone, on any day; a point named only "Day 5"; a place
  named like a bed, anywhere; a place in a zone that is tied to the first or last 30
  minutes of a day; GPS points in a zone. `geo.build` does it once, before routes,
  markers, track and the small trip file are made from what is left. A line ends up to 2 km
  before the zone, by a length that stays the same too: a road points at the bed it leads
  to, and without that a guess along the last 500 m was a quarter better than a blind one
  (measured on 1,600 made-up nights). **What stays:** other
  places in a zone. 30 % of all places of the practice archive lie within 1 km of a night,
  and an old temple gives nobody away.
- **Beds on a fan's map (D-146).** Pins have no route whose ends are beds. A pin is a bed
  when its name says so (a weak word like "inn" is enough here, "night market" is none), or
  when two streams begin or end within 500 m of it, in their first or last 30 minutes; so
  is the same name pinned again there. `geo_beds` keeps them, and each gets a circle like
  every night. In a circle a pin also goes when it lies within 30 minutes of a bed's second
  or of either end of any stream. A stream cut in two in a park looks the same as a night:
  doubt hides, and `bed = false` in `by-hand.toml` says no, `bed = true` says yes, for a
  place of any trip. How long a stay was nobody can tell from pins, so without a route the
  whole trip waits until its newest stream is `place_delay_days` old.
- **Kilometres.** A day's are those that are drawn. A trip's total stays the true one, to
  the nearest 10, when at least five days have a route; else it is what is drawn. Time runs
  along the drawn part only. A recorded GPS track still says when the first point outside
  was reached, so how long the way out took, not where it began.
- **Private places** (`data/private.toml`: a name, a position, a radius): home, family.
  The same circles, on every day of every trip, and inside them nothing at all is shown.
  Neither the name nor the circle is ever written to the site; an export stops while the
  file can not be read. A confirmed town that lies in one is on no page either, like one
  with a blocked word in its name: `takeout.shut_towns` is what every reader of the towns
  asks, and the desk says it beside the town.
- **A stay counts as one.** While the streamer sleeps in one place for days, every day
  that belongs to the stay waits until `place_delay_days` after its last night. While
  nobody knows where the next day began, the days at the last spot wait for the trip's
  newest stream.
- `[site] hide_nights = false` turns the zones off (not the private places). It is strongly
  advised against: the wizard, the export and `status` say what it shows.

Honest limits: a zone over a village holds one hotel, and whoever watches the stream sees
the door. The price on the practice archive: a trip loses between a tenth and more
than a quarter of its kilometres, and nearly one place in five is gone. `scripts/stalker.py`
attacks the exported files of made-up trips with the study's method; the zones hold when its
guess is no better than a blind one inside the circle.

**Schema v17 (D-146).** `geo_anchors.pin`, `collections.marked_by` (who made the map, NULL
until they said yes) and `geo_beds (collection_id, name, lat, lng, bed)`: 1 where somebody
slept, 0 where a person said that nobody did. A trip without pins keeps its `geo_sha1`.

**Schema v4 (D-058).** v1 created `geo_routes` and `geo_anchors`, and no code ever wrote
them. v4 adds `geo_pois (collection_id, seq, name, lat, lng, PRIMARY KEY (collection_id,
seq))`: a POI no video is tied to yet had no row to live in, since `geo_anchors` needs a
`video_id`; it is keyed by its order because names repeat (lake-2023 repeats nearly a
third of them). v4 also adds `collections.geo_sha1`, the fingerprint of the trip's
parsed files, so the export can tell a geo-only change. `geo_routes.geojson` holds a
MultiLineString per (trip, day), so a split day needs no second key. `geo_anchors` keeps
its two kinds: `poi` (a moment) and `track`.

**Moments.** Ported from wayword's `markers`: a hand-placed anchor wins; then a POI named
`Day N` links that day's part-1 video at 0:00; then a POI named like a chapter links the
chapter's start, the chapters of the POI's nearest day searched first. A POI that
nothing links is still drawn, without a video. An anchor whose label names several POIs
goes to the nearest of them; one whose label names none is its own marker, one per
(label, position). Hidden videos link nothing, as everywhere in the export.

**Export.** Per trip with geo, `geo/<slug>/routes.geojson`, `markers.json` and
`track.json` (section 15), in `export_state` with the sha gate like every file (D-047).
They are rebuilt on every export (wayword's three trips: 0.25 s, 6.3 MB of files), so a
change of membership, chapters or hidden flags reaches them with no tracking of its own.
`collections.json` gains `has_geo`, the bounding box and `geo_rev`, the first 12 hex
digits of `geo_sha1`, and is written after the geo files. A geo-only edit marks no video
dirty (that would sweep every word of the trip's videos again), so `update` also exports
when a trip's `geo_rev` in the last `collections.json` differs from its `geo_sha1`; a
crash between the geo files and `collections.json` still reads as a difference. The page
can use `geo_rev` as its cache key. The route lines in the file are thinned to 5 m
(D-089): 253, 187 and 213 KB for the three trips, 55 to 67 KB gzipped, against 2.6, 1.7
and 2.3 MB at the source files' precision. Distances, places and corridors use the full
lines from the tables.

The nearest-day search behind rule 3 and the track cuts each day's line into boxes of
64 segments and skips the boxes farther than the best spot so far. Testing every segment
cost 25 s per export for lake-2023 (hundreds of POIs, 100,000 vertices); the boxes make it
0.04 s, the same answer (a test compares both on random lines).

**Tiles (D-060).** The basemap comes from the archive's own host
(D-004): Protomaps builds of OpenStreetMap, cut by the `pmtiles` tool (Arch package
`pmtiles`, 1.31.2 installed): one whole-globe file to a low zoom (wayword's
`world.pmtiles` is 43 MB) and one corridor file per trip to street zoom. The corridor is
the route buffered plus every POI and moment buffered, so every marked place has street
tiles; the export checks it and fails loudly on a point outside (section 17). The cost
is disk: wayword's three corridors at zoom 13 are 44 MB, 717 MB and 1.5 GB. Tiles live
in `data/tiles/` (rebuildable from the build, outside the backup) and the export
hard-links them into `site/data/tiles/`, copying only when the site is on another file
system; they are tracked in `export_state`, so the deletion pass removes a dropped one.
On the site a map carries eight letters of its sum in its name, so one that changes is
another file (D-219): browsers and the server in front keep pieces of a map for a day, and
a page that got the old list of tiles with new tiles, or the other way round, had no
picture. `meta.json` and `collections.json` carry the names. A map that was on a site
before this rule keeps its name until it changes, since a new name is a new upload. The old
file is named by the export, and stays on the server for a day for the pages that are open;
when a place was hidden since, it goes at once, because its shape tells the place (D-200).
A page that meets a changed file all the same, by an upload of another tool, reads it anew
by itself.
The owner ruled (2026-12-12): the three wayword trips keep wayword's corridors and its
globe base, copied (2.3 GB, no download, OpenStreetMap as of June 2026); a new trip is
cut at zoom 12, which should be a third to a quarter of zoom 13 (UNVERIFIED, the first
cut measures it). Cutting is the owner's run (`build.protomaps.com` is an outbound host
vodlore has never contacted; D-039); tests use a synthetic file. The map credits
OpenStreetMap and Protomaps, as the data's licence asks.

**Corridors as cells (D-068, T-023).** `vodlore tiles <slug> --source <build>` builds a
trip's corridor from zoom-11 cells (about 14 km at 45N): every cell a route line
crosses (walked in steps of under half a cell) and every marker's cell, plus one ring
of neighbours as the buffer. Rows of adjacent cells merge into rectangles, written to
`data/tiles/<slug>.region.geojson` and passed to `pmtiles extract --region` with
`--maxzoom=12`; the cut goes to a `.part` name and replaces the old corridor, region
beside it, only when `pmtiles` succeeds. `--world` cuts the globe base to zoom 6.
`--dry-run` prints the box, the cell count and the exact command, and needs no source.
For wayword's trips: between 100 and 350 cells, against corridors that were whole
bounding boxes. **The check** runs at the start of every export, before any write:
every marker of a trip with a corridor file lies inside its region rectangles (or,
for a corridor cut elsewhere, inside the PMTiles header bounds), and the corridor
reaches zoom 12; otherwise the export stops and names the trip and places. It found a
real gap at once: wayword's river-2025 corridor ends short of the
trip's last places. That trip now has its own cut (D-071, O-13): 73.1 MB at
zoom 12 against wayword's 717 MB at zoom 13. Its map date (OSM of 2026-12-12) differs
from the other two trips', which keep wayword's cuts. A trip with no corridor file
ships with the globe only (a note, no failure). **Links**: `Writer.link` tracks a tile
file by its inode, size and mtime, never its sha (D-047 avoids reading GBs per export);
`collections.json` gains `has_tiles` and `meta.json` `world_tiles`.

**The map stack (D-059).** `map.html` needs a map library that reads PMTiles in the
browser. The owner ruled (2026-12-12) for wayword's: MapLibre GL 5.24.0, pmtiles.js
4.4.1 and Protomaps basemaps 5.7.2 (all BSD-3, 1.1 MB of JS) plus fonts and sprites
(1.7 MB), copied at those versions into the page shell and loaded by `map.html` alone.
D-018's "the site stays dependency-free" keeps holding for every other page. Against
it, and accepted: three upstream projects to keep patched, a page that needs WebGL,
and the heaviest page of the site. Section 19's globe colours draw on this same map.

**Words on the map.** `track.json` lets a page put a word occurrence on its day's line
(wayword's word map). M5 exports it; the Words page shows it in an "On the route" pane,
an SVG of the trip's day lines that loads no map stack (D-064).

**The small trip file (D-087).** `data/trips.json` is what the home and Words pages load,
so neither reads a route file: per trip collection its videos with day and part, and, when
the trip has a route, its km, each day's line thinned to a pixel of a small map with the km
at every vertex, the country outlines around it, and per video `a: [[second, km], ...]`.
`by` says what placed the video: `gps` (track points), `places` (moments and matched
chapters within 10 km of the day's line) or `time` (nothing but the clock). The day's
videos are laid end to end, the day's line starts and ends with them, places that would
run backward are dropped (longest rising run), and the way between two pins is spread
evenly. wayword's three trips have no track points at all; places cover 113 of the 117
videos on a route day. 182 KB, 60 KB gzipped, 0.2 s per export. It is written before
`collections.json`, as the geo files are, and only when a trip collection exists.

The outlines are Natural Earth 5.1.1, 1:50 million, public domain (D-088), packaged as
`src/vodlore/countries.json` by `scripts/countries.py` from a pinned checksum.

**Pages.** `map.html` and the home page the map reshapes (D-028) are drawn on one
`/design` board before any markup: the house style offers a board for a new page or a
new look, and drawing the map before the home page would write the home page twice.
The data side above was built while the owner judged the board; the owner accepted it
for v1 as drawn (D-064).

## 23. The setup wizard (D-111) `[built 2026-12-24]`

`vodlore setup` opens a page in the browser of the operator's own computer. It is short
and optional: "Start setup" and "Skip setup" stand side by side, every step can be
skipped, and a skipped step writes nothing. It can be run again at any time and then shows
today's answers. `vodlore init` names it in its last lines and never starts it.

| Step | Asks | Writes |
|---|---|---|
| 1 Channel | the links; whether a date in the title is the stream's day | `[channel] urls`, `title_date` |
| 2 Private | days until places appear, and until hotel talk can be found; whether a deleted stream leaves the site; words that never appear | `[site] place_delay_days`, `hold_days`, `keep_removed`; `blocked_words` in `data/overrides.toml` |
| 3 Looks | name, the line at the bottom, one colour, with a live preview | `[site] title`, `footer`, `[site.colors] accent` |
| 4 Visitors | Play here, random moment and the words it never draws, suggest; own clips | `[features]`, `[site] never_random`, `[clips] on_page` |
| 5 Trips and challenges | whether failed challenges are counted (D-109) | `[features] count_failed` |
| 6 Translation | into which languages, and for each every stream or single trips, with the time it takes | `[[translate.into]]` |

What can not be answered in one sentence (rate limits, parsing, cookies) is not asked. The
last page lists every answer and the commands that bring them to the site: `discover` and
`update` on a new archive, else those the changed answers need. `export` is always among
the latter, because `update` leaves it out when only a setting changed.

**Taking a channel link away takes streams away.** At the next `discover` every stream that
no remaining link lists leaves the site. The page says so with the number, "up to" because
only YouTube knows which link lists what, and saves on a second press. With no link left
nothing is taken away, because `discover` then stops.

**It writes little.** Only a key whose answer changed is written, and every other line keeps
its bytes, comments too. Before anything is replaced the new text is read back: it must hold
the old settings with exactly the asked change, and pass the checks every command makes. A
file that changed on the disk since the page read it is not overwritten; the page shows it
as it is now. The file as it was is kept as `vodlore.toml.before-setup`. A line the page
does not ask about, the cookies line above all, is neither sent to the browser nor named
there.

**A page that writes is a door**, so: it listens on 127.0.0.1 alone, its address carries a
key made for this one run, a request with another `Host` or `Origin` or without the key
gets nothing, and it ends when setup is closed or after half an hour without a press. On a
server without a screen the operator forwards the port (`ssh -L`), so `Host` may name this
computer with any port; the manual shows the line. The key never stands on a command line:
the browser is started with a small file of mode 0600 that leads to the address. The door
takes its port of `::1` too and never answers there, or does not open at all (D-171).

**One colour, two themes.** An accent that is too pale on white gets a darker tone for the
light theme until text in it reads (4.5 to 1), one too dark on black a lighter one for the
dark theme, and the preview shows both.

**A language is a promise of work.** Every stream of the practice archive into Korean is 28
days of a graphics card, one trip is 4 to 25 hours, so D-094 allows it for named trips only.
The page counts what is still to be done, with the list `vodlore translate` itself uses. A
new language that takes more than a day starts at "only these trips", and "every stream" is
then saved on a second press. The last page says how long the command will run.

**Whose settings these are** stands on every page: the archive's folder and how many videos
it holds. The last page has "Undo all of this": both files as they were before this run,
byte for byte, unless somebody changed one on the disk meanwhile.

**The writer** is `tomlkit` (D-116, spike S5). The page is `setup_page/`, packed beside the
site's shell and never exported; it uses the site's own stylesheet.

**Known gap:** the questions are in English only.

## 24. The desk, the helper, the fan's own list (D-124) `[built 2026-12-25]`

Three kinds of people, and only one of them can change the archive.

**The admin** has `vodlore admin`: one page on their own computer, on the wizard's door
(`door.py`, section 23). Its menu has five words (T-200, D-234): **Start**, **Check**
(section 26), **Streams**, **Site** and **People**; the last three have a second row with
their pages. An address from before leads to the page that took its place. How it is built
was drawn first, and the owner chose the drawings:

- **Start** says what comes next: one picture, one sentence with a number, one button. Below
  it stand the other kinds of questions and everything else that waits; beside it how far
  the checks are, year by year, what people sent, what is not on the site yet, what was done
  today.
- **One stream is one page**: the video, where it was and from when, the title, the day and
  the trip, its chapters and moments, and the seven points of the checklist with one press
  each. The streams before and after it are one press away.
- **The bar on top** says on every page how many changes are not on the site yet, with the
  button that puts them there.

What the parts do, the first three built 2026-12-25 as drawn then (D-129):

- **Waiting.** Everything that waits for a person: streams of the last 60 days in no trip,
  with a link to the page that sorts them; corrections that do not fit any more; minutes
  that are held back, and until when; minutes in which somebody asked to keep something out,
  each with "Take it out" and "Leave it"; a file of the operator's that can not be read.
  Beside it stands what is protected, in the colour of an error when it is switched off, and
  everything done today, each with "Undo". "Put them on the site" runs `index` and `export`
  as programs of their own and shows what they said when they fail.
- **Subtitles.** The stream line by line beside the video; one line is open at a time,
  Enter saves it and opens the next. Words that nobody said can be taken out. The words
  that a line corrects are looked for in the whole archive, and one press corrects them in
  up to 200 streams. In more than that they are surely right somewhere.
- **Counters** (T-093, D-143): makes the counters of section 19 and shows the places that
  wait for "Counts" or "No", with "Play here" beside each. A challenge of a trip is written
  on the same page. Both write the files of `data/diary/` as a person would: a changed
  block stays in its place, with its comments.
- **Map.** A trip as it was, with the hidden zones hatched over it. A day's line is drawn by
  pressing along the way, or by typing positions; places are added, moved, renamed and
  hidden; a private place is a circle on every trip. After saving the page says how many
  kilometres of the day a visitor sees.

**Corrections are a layer.** Caption files are the truth (D-001) and are never changed. A
correction is an entry in `data/fixes/<youtube id>.toml`: the second, what stands there,
what was said.

```toml
[[fix]]
at = "1:12:43.2"
was = "cove lens"
now = "Koblenz"
```

The indexer puts them over the words right after reading the file, before anything is
taken out (section 15) or held back: a corrected "hotel" waits like any other. A
correction is used only where its old words stand within 2 seconds of its time. When the
captions change so that they do not, it is named by `index`, `status` and the desk, and
not applied. A file that can not be read changes nothing: what the index read from it
before still holds (`videos.fixes`).

**A file of its own for what a hand drew.** `data/geo/<slug>/by-hand.geojson` holds the
drawn days; a drawn day replaces the lines that other files have for that day. It also
holds the stops of a day and the way between two of them (section 36).
`by-hand.toml` holds places: a new one, or a change that names the place by its old name
and position. A moment goes where the place of its name goes. The files somebody imported
keep their bytes, and leaving out the two files gives the old map.

**Undo is exact.** Every change is kept with the entries that went and came and the text
of its files from before, of a long file only the lines that changed (`data/desk.json`,
readable by the operator alone, the last 300 changes of each kind of page). While nobody
wrote the file since, taking a change back restores that text byte for byte; after that
it takes out only what the change had put in, and refuses when something newer stands on
it. A text is written only when it can be read back and holds exactly the asked change;
every line it does not concern keeps its bytes.

**YouTube's player is steered without its script (D-130).** A page that writes files runs
no code from outside, so the desk loads the bare player into a frame, after a press, and
talks to it in the messages that YouTube's own script uses. Those are not a promise of
YouTube's. A player that stays silent for five seconds is started again at the line's
second instead; then "pause", "speed" and "stop after each line" can not be pressed.
The owner tried the real player on 2026-12-25 (H-23): it paused at the end of a line on
the desk, and a list on the site went on by itself.

**Real size (2026-12-25, a copy of the practice archive):** a stream of 3,772 lines
opens in 0.3 s, a trip of hundreds of places in 1.1 s, a drawn day is saved and read
back in 2 s, two words are looked for in 67 streams in 2.5 s.

**Streams** (built 2026-12-25, D-137). The list opens on what is new; ticked streams go into
a trip, a tag or a new one with one press, and out again. A day is counted the way the trip
counts so far: every day of the calendar, or only days with a stream. A stream between two
days that leave no number free becomes another part of the day before. The page of one
stream has its title, its date, its day and part, its chapters and its moments beside the
player; "A chapter begins here" and "This is a moment" take the second from it.

**Chapters by hand** are a file with every chapter of the stream:

```toml
[[chapter]]
t = "1:02:30"
title = "The ferry"
```

It stands in the place of YouTube's, also after the next `fetch` (`videos.chapters_sha1`,
schema 14). Without the file YouTube's come back from `data/info/`.

**Moments to choose from** (D-138). `proposals.py` takes the 250 streams with the most
laughter, screams and "wow" an hour, and of each the chapter whose name is the most
unusual, at its loudest minute. Unusual is a name whose words stand in a few other names:
a word of every tenth name says nothing, and one of a single name is mostly a place. What
the site hides is never proposed: cuts, held minutes, blocked words, names of a bed. "No"
is remembered. The first look takes about seven seconds on some thousand streams. A minute
in which somebody asks to keep it out (`takeout.asks`) is never proposed, not even one that
the operator left on the site.

**The year** (T-095, D-144; `yearly.py`). The page "Year" shows what only a person can say
about a year: its months with the number of chosen moments, five proposals of the open
month, one of each stream and after a "No" the next one of that stream; the words of the
year to press on and off, one `[[words]]` block in `trips.toml`; and what is missing, with
the command that helps. A word is listed when it is said at least three times as often as in
other years, those said most often first: one that stands in one year alone is mostly
misheard. Proposals and words are read again only when their sources change, never because
something was kept. The pins of a fan's map (D-146) are proposals too, every one of them and
ranked by how loud the ten minutes after it get; one that is hidden, or lies in a minute
that stays out, is none. The bar "changes are not on the site yet" stands on every page of
the desk: thirty moments were chosen here once, and the site that was uploaded had five.

**Clips of viewers** (T-080, D-127, D-141). `vodlore twitch CHANNEL` asks for the public
list of the most watched clips, without account or key, and hears each new one with
`vid2text`. Three words in a row that a stream of the same three days has too vote for one
shift between the clip and the published video; 30 % of the clip and at least five such runs
have to agree. The first day wins, because a streamer watches the best clips again later. A
minute that was cut out has no words and finds nothing. The clip is deleted, its words stay
in `data/twitch/`. On the desk the most watched ones come first, with the viewers' name for
them beside an empty field: a stranger's words are never offered as the site's.

**The answer to a helper** (D-138) appears when the last change of a file is answered. It
names what was taken and counts the rest, in the same words whatever the reason was.

**What it does not do:** work for two people at once. The last one to save sees that the
file changed, nothing is merged.

**The helper** (built 2026-12-25) needs nothing but the site. With `[features]
suggest_changes = true` (off by default) a page offers "Suggest a change" beside a line on
the Words page, in the player of a chosen moment and at a place on the map, and "Suggest
this moment" in the player asks for a name instead of copying a line. There the helper can
also say "once more" for a counter that people confirm (its name is in `meta.json` then), or
write down a challenge, which has a button of its own on the trip's page (D-143). Changes
collect in the browser (at most 200) and are saved as one small file, which the helper sends
in whatever way the two of them use. No account, no server, nothing stored about anybody
(D-004). Without the switch the script for it is never loaded.

```json
{"file": "suggestions", "version": 1, "from": "Ana", "made": "2026-12-24",
 "changes": [
  {"kind": "subtitle", "video": "<id>", "t": 4363.2, "was": "cove lens",
   "now": "Koblenz", "note": "each of them may have a note"},
  {"kind": "moment", "video": "<id>", "t": 2467, "title": "", "seconds": 25,
   "tags": []},
  {"kind": "place", "trip": "<slug>", "of": "", "at": [33.2, 134.1], "name": "",
   "lat": 33.2, "lng": 134.1},
  {"kind": "count", "video": "<id>", "t": 2467, "counter": "cats-petted"},
  {"kind": "challenge", "trip": "<slug>", "title": "", "status": "open",
   "have": 470, "of": 500, "unit": "km", "video": null, "t": null}]}
```

**The admin accepts or refuses** each change on the page "Start", with what stands there
now beside it. The file comes from outside (`suggestions.py`), so it is data: at most 256
KB, known fields with known types and lengths, no signs that can not be seen. One wrong
field and the whole file is refused, because the site never writes such a file. The page
shows its words as text, and nothing is applied before the press. An accepted change is
written the same way as the admin's own, so it has the same undo; a refusal has one too.
An answer is remembered by what the change says, so a later file that repeats it does not
ask again.

**What can only be refused (D-131):** a subtitle whose old words do not stand there any
more; a change in a minute that is taken out or held back; a place that would lie in a
hidden zone, or whose name says that somebody slept there; a count within a minute of one
that is counted; a challenge whose name the trip has already. The desk says why, and that
the helper is better not told: "it lies near a night" gives the night away. A place that
the site shows already may get another name where it stands, also inside a zone, because
that tells nobody anything new.

**The fan's own list** (built 2026-12-25). "Keep" on a moment, in the player and in the
random moment puts it into a list in the fan's browser. On top of the Moments page the
list is named, ordered, cut to length and played one after another. `[features] my_list =
false` removes it.

- **The link carries the list** (D-132):
  `moments.html#list=<name>&m=<id>.<second>.<length>,...`, at most 100 moments. The part
  after `#` is never sent to the server. Names of moments are not in it: the page looks
  them up, so a link can not put a stranger's words on the streamer's site except for the
  list's name, and the page says whose words that is.
- A line that was kept from the Words page is named by what was said, in this browser and in
  the saved file; the chapter stands below it (round 12). Its link does not carry the words,
  for the reason above, so its reader sees the chapter.
- A list from a link never touches the reader's own; one press adds it.
- "Play all" uses the player of D-130: it says when the seconds are over. One that stays
  silent stops there by itself (`end=`), and "Next" goes on.
- "Save as a file" writes what `vodlore super --list` reads (T-077, D-139): one video, in
  the order of the list, each moment as long as the list says. A minute that is cut out or
  held back, and a stream that is off the site, are left out and named to the operator.

**Cut and order** (D-279, built 2027-01-02). Who was here as one of the team has one more
button above their list. It turns the list into a row of pieces with a player, a bar with
two ends and the words that were said around the piece. Order by pulling or by day, length
or chance; an end by pulling, by a word, by the keys, or where the video stands; cut in two;
take out; undo for each step. It changes the same list, so its link and its file are as
before, in whole seconds, at most 100 pieces of 1 to 120 seconds.

- The button shows by the same sign in the browser as the tab "Team". It guards nothing:
  the list is the visitor's own, and nobody but them sees what they cut.
- An end stays where it is let go, at the whole second that cuts off no half word. The
  first draft held the ends at words: in a silence of 7 s a pull by 3 s became one of 7.
- The row and the bar are two parts of another program of the same author
  (`site/vendor/clipparts.js`, 34 KB, unchanged), loaded by the press. `cutorder.js` gives
  them words, pictures, player and language.

**A feed and "On this day"** (T-078, D-139). `feed.xml` is an Atom file of the 30 newest
streams, written only when `[site] address` says where the site is, because a feed needs
whole addresses. A feed reader keeps what it once loaded, so an entry holds a title, a date
and a link to that day on the site; a new stream whose title names a hotel waits like its
minutes. The first page names streams of today's day in other years, one of each year; the
visitor's own browser says what day it is.

An inbox with personal invitation links, for a team that wants changes without files, was
considered and left out: a program open to the internet has to be guarded for years.

## 25. Words for streams without captions (D-126, D-133) `[built 2026-12-25]`

More than a quarter of the practice archive's videos have no captions on YouTube, most of
them from its first years. Nobody can search them.
Speech recognition on the operator's own graphics card can give them words: the sound
alone is loaded, one stream at a time, without cookies, recognised by the external tool
`vid2text`, and deleted.

What S7 has to show on three such streams and one that has captions, to compare: words that
are right, sentences nobody said, the second of each word, hours of sound per hour, the size
of the download. Pass: on the stream with captions at least 85 % of the words agree, no
invented sentence is repeated more than five times in a row, 95 % of the words lie within
two seconds, and the whole rest fits into 400 GB of downloads and three weeks of the card.
The owner decides about the rest after reading the numbers (T-069).

**What S7 showed (2026-12-25).** The words read as well as the captions (79 % agree, two
machines), 93 % lie within two seconds, and all of the rest costs 63 hours of the card and
138 GB of sound. It fails on one line: in noise the model repeats a phrase up to twenty
times. The voice detector against that loses a fifth of the speech, so it stays off; the
loops are folded in `vid2text` (asked 2026-12-25, done in its 0.4.0 the same day). Then the
rest can run at 40 streams a night.

**`vodlore listen`** (built 2026-12-25) takes the streams that YouTube has no captions for,
the newest first, after the days in which captions may still come. For each one:

1. The disk is looked at: 5 GB stay free besides what the stream needs, 140 MB an hour.
2. The sound is loaded without cookies and without yt-dlp's own settings. A refusal is
   asked again after 20 and 60 seconds; three refused streams in a row end the run.
3. `vid2text` hears it at the lowest priority. The sound stays for a while (below).
4. The words go to `data/heard/<youtube id>.<language>.srt`, then the database names that
   file as the stream's captions. Everything after that is as for captions: corrections,
   takeouts, held minutes, search, supercuts.

What will have no words (an age gate, a stream where nobody speaks) is written to
`data/heard/left-out.json` and asked again after 30 days. The run has a lock of its own, so
`update` may run beside it. On the site each line of such a stream says "heard by a
program". `fetch --retry-none` still asks YouTube for captions of heard streams.

**The sound stays until the words are checked** (T-092, D-142, built 2026-12-26). A person
who wants to know whether the words are right has to hear them, and each jump in YouTube's
player takes seconds. So the sound moves to `data/heard/sound/`, and the desk's Subtitles
page plays it: a jump took 170 to 320 ms in a stream of six hours, in Chromium and in
Firefox. It goes when the operator presses "Checked"; when all sounds take more than
`[listen] keep_sound_gb`, 5 by default, the oldest first; before a run would stop because
the disk is low; and when its stream leaves the site. `sound.js` answers to the same names
as `player.js`, so the page does not know which of the two plays. `listen --sound` loads a
sound again, with a lock of its own, beside a run of many hours. `door.py` sends files in
pieces: a sound of twelve hours is 264 MB, and a player asks for all of it.

**What the first five cost (T-090, 2026-12-25):** 47.9 hours of stream in 39.0 minutes, 33.4
of them the card, the rest loading; 1.05 GB loaded and deleted; 217,407 words, 9.6 MB on the
disk. The card took 202 W on average while it worked and reached 56 degrees. A thousand
hours of stream are so 14 hours of the computer, 12 of them the card, 22 GB and 1.3 kWh. How
far it goes is the owner's to say (H-24).

## 26. What somebody has checked (D-159) `[first part built 2026-12-29: T-112]`

**Why.** Days after the release, readers said that "for the first time" is wrong for some
countries. They were right, and it could not have been otherwise. A country that is noted
proves itself. "First" is a statement about every stream before it, and most streams had no
country at all, the oldest ones above all.

**A tick.** `data/checks/<point>.toml` holds one line for each stream that a person
looked at:

```toml
"dQw4w9WgXcQ" = ["2026-12-29", "Ana", "JP"]  # 2024-03-01 Fish market
```

The day, who, and what was true then: the countries, sorted, a layover with a star. "" is an
answer, too: checked, and it was in no country. The tick holds as long as that text is still
true. When the stream gets another country, the tick does not vouch for it and asks for
another look. A country that a program took from a flag in the title is no tick: nobody
looked. A broken file is named, and its last good state stays.

**What the site may claim.** `checks.sure_until` is the day of the oldest stream on the site
that nobody checked. Before that day everything is known; from it on nothing is said about
"first". A stream without a date may be the oldest, so one that is not checked stops every
claim. From this one place come:

| page | proven | not proven |
|---|---|---|
| a year, its show, its picture | "for the first time", "been there before" | the countries and their number |
| a trip | "number 31 in this archive", "one of them new" | the names |
| the globe | "In order of the first visit" | "In order of the oldest stream found so far" |
| achievements | the stream that completed it, with its day | the name and "10 of 10" |

The globe and the Stats page say how many videos have a country, as long as some have none.
In the files a number of -1 means "nobody knows yet", beside 0 for "been there before".

### Stays (T-113, D-160) `[built 2026-12-29]`

Nobody looks through thousands of streams. But a streamer is somewhere for days or months,
so the archive is a few hundred stays, and a person says yes or no to a stay.

`stays.propose` adds up what speaks for each country in each stream, and finds the one way
through all streams that has the most for it. Every border costs something, so one odd day
does not make a journey.

| evidence | weight |
|---|---|
| a trip's route runs through it | 200 |
| the local model is sure / finds it likely / guesses | 80 / 25 / 3 |
| somebody noted it, and the title does not say so | 60 |
| the title names it, by flag or by word; several share it | 45 |
| chapters name it: 20 for each, at most 60, less when others are named beside it | up to 60 |
| it is named more often than usual in this archive | up to 12 |
| a border between two stays | -50 (B-7) |
| somebody checked the stream | fixed, whatever speaks against it |

**Talk is the weakest evidence**, and it misleads: at home people talk about the last
trip. By words alone a long time at home becomes a stay in the country of the last trip.
Spike S9: the count of words was right for 27 of 59 streams, the local model for 52, and
for 40 of the 41 where it was sure.

**Chapters (T-122)** `[built 2026-12-29]`. People wrote their names, and in the practice
archive they name a country in about 1,100 streams, 700 of them without one. The 59
labelled streams: 55 right instead of 53. The harder test takes title and note away from
the streams with a known country: 88 % found again instead of 65 %. But a day at home
has "talking about Japan", too, so chapters turn the way and never make a stay clear;
when they did, 30 streams in clear stays were wrong in that test, without it a handful.

**Named, and in no stay.** An hour in a small country ends no stay. The page "Countries"
lists the countries that a title, a sure answer of the model or a chapter names and that
nobody was in so far, the best told first: "was there, and in Italy", or "was not there".

**Far away (T-138)** `[measured 2026-12-30, not built]`. A country far from the days before
and after was thought to be a sign of a wrong one. On the 2,800 checked streams of the
practice archive the distance found nothing that the price of a border does not find. So a
border costs 50 now instead of 40: 49 streams come out wrong instead of 77. The distance
changes nothing.

A stay is **clear** when at least one stream in eight names the country by itself (a
title, a route, a sure model) and none names another. All others say how many are for
and against.

**The local model** (`vodlore places read`, `reading.py`) gets the title, the titles of
up to ten days around, and at most 32 lines: the start, lines that name a place, the
end. It answers with a country, how sure it is, and the number of the line that shows
it. A line that does not exist makes the answer a guess. The answers wait in the table
`read_where` (schema v19); no file of the site is made from them, because a line can
name a hotel. A stream is asked again only when its question changed. The call is the
one of section 20.

### "Check": one question at a time (T-199, D-233) `[built 2026-12-30]`

Before, four lists stood in four places: stays, towns, another list that says something
else, streams without a town. Somebody had to know which one matters, and one page alone had
hundreds of buttons. Now one queue (`questions.py`) asks them all, in this order:

| kind | the question | why here |
|---|---|---|
| `border` | two countries, and from when? | the game leaves the stream out until then |
| `land` | was a stream without a video in this country? | it does not count for "first" |
| `stay` | was this stay in Japan? the most doubtful first | the map and "first" stand on it |
| `differ` | yours or the other list's? (section 31) | one of the two is wrong |
| `town` | was it Osaka? | on the site already, checked by nobody |
| `bare` | in which town was it? (T-147, D-196) | what it says about hotels stays hidden |

A question has its days, up to four pictures and the lines that speak for the answer, each
with "Play here". There are three answers: **Right**, **Change**, **Later**. "Change" is one
panel for all kinds: the countries, from which second on, the towns, and for which of the
streams. "Later" puts a question at the end; `data/desk.json` keeps that, so it is still
later tomorrow. The next two questions are read ahead, so an answer shows the next one at
once. Single keys do the same and can be switched off.

An answer is one change with one "Undo", and it writes the files that were written before:
the countries in `places.toml`, the towns in `towns.toml`, a border beside them, and a tick
with a name for each stream. In a stay of several streams, one that was noted with this
country and another keeps both, and an airport stays; a stream asked alone gets exactly the
answer. `places confirm` leaves checked streams alone. For a stream without a town the
program sends the first and the last day in each town, so the page says before the press
whether talk about hotels shows again.

**The page "Countries"** keeps what is no question: how far the checks are, the goal and the
own count, the countries that are named and in no stay, and the sheet of a year.

**The sheet of a year (T-132, D-168)** `[built 2026-12-29]`. All clear stays of one
year, and those whose country is checked and whose towns are not, one row each: days, a
picture, three titles, the towns. A person takes ticks away or writes another country,
and one press answers the rest. All rows are checked before the first is written; each
is a change of its own. The archive is read once for the whole sheet, 2 s for about 60
stays. A stay that is not clear is never on it.

### Border days (T-197, D-232) `[built 2026-12-30]`

A day at a border is in two countries, and a picture of it belongs to one of them. A block
`[[border]]` in `places.toml` says from which second on a stream was in the other one:

```toml
[[border]]
video = "dQw4w9WgXcQ"
t = "2:09:18"
from = "SE"
to = "NO"
```

A stream can have more than one, and they have to fit together: each begins where the one
before ended, and both countries are noted for the stream. When the countries change later,
a border that does not fit goes with that change, in the same "Undo".

`places.parts` gives each stream its parts and `places.code_at` the country at a second. The
game, the pages of the countries and their pictures ask there. A picture counts for the part
in which it was taken, not for the chapter it was taken for: that can be four minutes
earlier. None is taken within two minutes of a border, because nobody hits it to the second.

**What nobody has said** (`borders.unseen`), the most certain first: streams with two
countries and no second; those in which the local model read an arrival in a second country;
those in which somebody talks about crossing a border. The game leaves all of them out until
a person has answered. "There was no border" is an answer, too, kept as a tick
(`data/checks/border.toml`) that holds as long as the countries stay the same. The second
that is proposed comes from a chapter ("Crossing into Norway"), otherwise from the words
"cross the border", and otherwise none is.

**What stays unseen:** a border that no chapter, no model and no word names. An archive that
was made without the full-text index knows only the first two kinds.

### Corrections from home (T-119, D-235, D-240) `[built 2026-12-31]`

Who knows where a stream was is seldom the one who has the archive. "Where was it?" is in
the player and on the page of each stream, for everybody. It is in no list (D-256).
It asks for the country and its towns, and for a day at a border from when on it was in
another country. It goes the way of the other corrections (section 27), as a change of the
kind `where`: the countries with their seconds, the towns, and which countries the page
showed.

**From a trusted person of the team it counts at once**, and so does a corrected subtitle,
with an Undo on the desk and the name of who said it. What a new one says waits on the desk.
Everybody begins as new; the owner ticks "Trusted" on the page "The team". The server knows
somebody of the team by their account at Discord and not by the name they gave, and it tells
the desk the number of whose yes a correction has: everybody can call themselves "Ana". A
server from before tells no number, and then all of it waits.

A yes of the owner for each correction would be pressed without looking; so for a trusted
person the desk asks only where looking changes something, and shows both sides:

- somebody checked the countries of that stream, and said other ones; or looked at the
  border, and said another second; or said a town that would go;
- a chapter names a country that is not in the correction;
- the local model is sure of another country;
- a town is not in the list of towns. It is left out, and the others can be taken;
- the owner corrected that line of the subtitles. What the team corrected, the team may
  correct again.

From everybody else a correction waits for the team first, and then goes the way of who said
yes. A file that was opened on the desk by hand had no yes of the team, so it always waits.
A minute that is held back takes no correction, whoever sends it.

**All of it can be taken back.** The log of the desk keeps the last 5,000 changes of each
person of the team, by the number of the account. The page "The team" lists them on any day,
each with "Undo", and has "Take back everything of Ana". The newest goes first. Where
somebody changed the same thing later, that stays and is named. Nobody is asked about any of
it again, and there is no button that brings it back. Who is taken off the list can lose
their changes with the same press, or keep them; as long as there are some, the person stays
on the page. 40 changes of countries that others wrote between take 5 seconds.

**A server that was taken over** can send corrections in the name of the team. One look at
the server takes twenty of them at most, and a hundred subtitles, none that contradicts
what somebody checked, and all of a person goes with one press.

The questions of "Check" themselves stay on the desk for now (T-201).

### The checklist (T-115) `[built 2026-12-29]`

Seven points for every stream, each with a tick of its own: countries; towns; date, day
and trip; challenges; moments and chapters; subtitles; private places. One "checked" for
a whole stream would not say what was looked at. A tick holds a name, a day and what was
true when it was made:

| Point | What the tick remembers |
|---|---|
| Countries | the countries, with the airports marked |
| Towns | the towns with their country (section 28) |
| Date, day and trip | the date, and the day and part in each trip |
| Challenges | how each one went and its name |
| Moments and chapters | how many, and a sum over their times and names |
| Subtitles | the sum of the caption file; a corrected word is no new file |
| Private places | the seconds that are taken out |

When that is not true any more, the tick asks for another look. It is never moved along by a
program. An empty text is an answer, too: "there is none".

The ticks are in `data/checks/<point>.toml`, one line per stream. The desk shows the seven
points on the page of a stream and, on its first page, how many of each year are checked for
one point, with a link to the next one: for countries and towns the oldest, because the
beginning proves the rest, for all others the newest. Countries and towns are only ticked on
"Check", where the evidence is; "Change" on the page of a stream leads there. The button
"Checked" of a heard stream (D-142) is the tick for subtitles; its old list,
`data/heard/checked.json`, is still read.

### What happened, read by the local model (T-116) `[built 2026-12-29]`

Moments and challenges are found by watching, and nobody watches 15,000 hours. So the model
of section 20 reads what was said, 55 minutes at a time, and answers with at most four
things that happened and two challenges, each with the number of its line. The program gives
each its second. About one line in seven is wrong (S9, and 16 lines read again with the
final question), so a line is only a place to look at.

The page of a stream shows the lines beside the player. "Play" jumps there, the name can be
changed, "Moment" or "Challenge" keeps it with one press, "No" hides it for good, also when
the stream is read again. A line near a kept moment is not shown; taking the moment back
shows it again. The same thing told twice is one line with two times. Lines in minutes that
are taken out or held back are not shown.

It takes about 17 seconds for an hour of stream, days for a large archive. So it is
asked for one stream on the desk, or with `vodlore read --limit N` for the newest N. A
stream is kept when all of it is read. **No export reads these two tables**: a line can
name a hotel. What a person makes of one goes the way of every moment.

## 27. Sending with a login (D-161, D-178, D-189, D-190) `[built 2026-12-29: T-118]`

On no server yet: it waits for the security review (D-180).

A helper saves a file and hands it over (section 24). That is one step too many for most
people, and the file does not say who made it. So a button sends, and a login with Discord
says who sends. Spike S10 tried it against a made-up Discord; `receive.py` is written anew,
and every attempt of the spike is a test.

Searched on 2026-12-29 for something that does this already: feedback boards with a
Discord login (Feedbase) and forums (Discourse with suggested edits). Both bring
accounts, a database and pages of their own, and neither knows a second in a stream.

**What it is not:** an account on this site, a comment, a chat. The site stays files that
any web server can give out. When the program is down, the pages show what the last export
wrote into them, and only the buttons are missing. `[features] send = true` switches it on;
without it no page asks for the program.

**Four kinds of people**, told apart by what Discord says at the login, without a bot:

| Kind | Who | What happens with what they send |
|---|---|---|
| not on the server | Discord knows no membership | nothing is sent; changes stay in the browser, or are saved as a file |
| new | on the server for less than 7 days, or an account younger than 30, or the server's rules not accepted | waits behind all others, 3 times a day, at most 300 of them |
| member | everybody else | waits for the team (D-167), 20 times a day |
| team | stands on the list that the owner keeps (D-166) | has the yes already; for countries, towns and subtitles D-240 says more |

**What can be sent:** an idea for a country, the list of changes of section 24, one press "I
want to see this" for each person and idea, and a report, which tells the team and hides
nothing. Who sent something sees it as "waiting", and nobody else does. A no is not
explained and not announced. The team reads who sent an idea; visitors read it only when
the sender ticked "Show my name beside it" (D-190).

**The list of the team** is a page of the site, `team.html`. The bottom of every page leads
there, and the top, too, in a browser in which somebody of the team was. Who is not on the
team reads their own Discord number there, to give it to the owner. The team can correct the
text of an idea before the yes, take an answer back while the page is open, and ignore a
person: what they sent goes, what they send comes to nobody, and they are not told. Their
presses and reports stay in the database and count for nobody but themselves.

**The way of an idea:**

1. The browser sends it to `send/` below the address of the site. nginx hands that to the
   program on the same computer.
2. Somebody of the team says yes. Every visitor sees it from then on: the page of the
   country asks the program and puts its ideas beside those of the export.
3. The owner's computer asks the program (`vodlore receive sync`, each `update`, and "Put
   them on the site"), and writes it into `data/diary/ideas.toml`, with an Undo. From then
   on the archive is what counts: an idea that is taken away there goes on the server, too.
4. The next export writes it into the page. The number of those who want it comes with it.

A yes to changes brings them to the desk like a file of a helper, where each of them is
asked about once more (section 24).

**Who asks whom (D-178).** The owner's computer asks, the server answers. It can not
reach the archive. It proves itself with a key of 43 letters; the server knows only what
the key adds up to. What the server says is read like a stranger's file. Is it taken
over, it can put ideas on the list, and take back a few of those it had sent, each with an
Undo, and nothing else.

**What the team may take away (D-189).** A sync takes at most 5 ideas away, and only
ones that came from the server; `came` in `data/sending/state.json` knows them. For all
others, those typed on the desk above all, the desk asks the owner: "Take it away" or
"Keep it". These changes have a group of their own in the log, so new ideas push none of
them out.

- The server does not know which words are hidden on the site, or it would hold the list of
  them. An idea with such a word is on the page from the yes until the next sync, which
  tells the server to let go of it. The person who says yes is who looks for it.
- An idea has an id. One that was typed on the desk gets it from its country, its name
  and the secret of the archive (as counters do), and keeps it when its name is changed.
  Nobody can work a hidden name out from it. Of what the site hides, the server hears
  only the ids that came from it.
- A sync that is cut off is repeated by the next one. The archive writes the idea first
  and then writes down that it has it. Cut off after any single write, nothing is lost,
  nothing comes twice, and nothing that was taken away is back (a test does it).
- What the archive can not read at all it names with the next sync. The server sends it no
  more, and the team sees it on its list. The size of a file is asked of the text that the
  archive will read, which is a little longer than what was sent.
- One idea that can not be written costs only itself: it stays on the server, and the
  run says so. One that can not be taken out becomes a question on the desk. Nothing of
  this, and no full disk, keeps `update` from fetching. `diary.visible` is the one rule
  for signs that can not be seen; a joined emoji passes it everywhere.
- A sync has 90 seconds for everything, and 20 for one answer, also when the server
  sends one byte now and then. The desk says when "Put them on the site" did not reach
  the server, and when the server does not know the list of the team as it is now.

**What is kept on the server:** for each thing that was sent the text, the name at Discord,
since when, the kind, and a mark in the place of the number. The secret that makes the
marks lies in a file of its own, `salt`, so whoever has only the database can not try out
the numbers of all members. 90 days after a yes the mark and "since when" go. What nobody
answered in 180 days goes whole, a no after one day. No mail address, no list of servers, no
address of a computer. Who only logs in leaves nothing: who they are stands in a signed
cookie of their own browser, for an hour. Discord's key is given back before the page
answers. The cookie comes only after a press, so the site still needs no banner (D-004).
The numbers of the team stand on the server and in `data/sending/` of the archive, which git
does not take.

**One file (D-179).** `vodlore receive setup` writes `receive.pyz`: the program and the
reader of suggestions, together under 50 KB, for the Python of the server, with nothing to
install. It listens on 127.0.0.1 alone. systemd gives it a user of its own, one folder, 128
MB of memory, and no way to the rest of the server.

**Room for all (D-189).** What lies there is counted in bytes: 1 MB of one person, half
of that of a new one, 8 MB of one on the team, 50 MB of all together. Who is ignored
counts in 50 MB apart from those, and the team is stopped by its own limit alone. The
list of the team and the answer to a sync stop at 2 MB and say that there is more; a sync
asks again at once, up to 10 times. At most 4 files are read at the same time, and
stored text goes out without being read, since Python takes four bytes a letter for a
text with one emoji. Measured with a full server, 32 people who look, 32 who send the
largest file, the list and a sync at once: 60 MB.

**What somebody can try**, and what stands against it (each row is a test):

| Attempt | Against it |
|---|---|
| a login link sent to somebody of the team, a stolen code, the same link twice | a login counts only in the browser that began it: `state` and a one-time proof (PKCE) |
| a changed or copied cookie | signed; not for scripts; only over TLS; over after an hour |
| a form on another site that sends in my name | the request has to come from this site (`Origin`), and the cookie does not travel from others |
| an address to land on after the login that leads elsewhere | only pages of this site |
| a file that is too large, without a length, or no suggestions | at most 256 KB, read by the same strict reader as a file (section 24) |
| many new accounts | behind all others, 3 times a day each, and room is kept for the others |
| many old accounts, or a member who sends nonsense | 20 times a day; ignore, which takes back everything of that person |
| a member who sends the largest files until nothing works | 1 MB of one person, 50 MB of all, lists that stop at 2 MB |
| a link that no browser can open, so that the page breaks, or one so long that reading it takes minutes | its length is asked first, then its form, then host and port; the page leaves out what it can not read |
| somebody of the team who turns, or whose Discord is stolen | off the list, and it ends with the next sync; everything they changed goes with one press (D-240) |
| somebody who wants to know where a night was | a refusal is never explained, and only the team sees the list |
| a flood of connections | nginx in front, 32 requests at a time, 10 seconds for a silent one |
| Discord down, slow or endless | 5 seconds and 64 KB, then "try again later"; 8 logins at a time, others do not wait |
| the server is taken over | it holds what waits and the application's secret, and nothing of the archive; it takes at most 5 ideas away in a sync, all of them its own |
| a full disk | the write that fails is taken back whole, and the next one works |

**Proven on 2026-12-30:** the login works with the real Discord on the owner's server, and
the site has `send = true`.

**From the first page (D-222)** `[built 2026-12-30: T-181]`. *Send an idea* stands below the
search, on a phone as "Ideas" in the row with "Start here", and at the bottom of every page;
only with `send = true` and at least one country. It leads to `country.html?idea`, the list
of all countries with its field, which then asks "An idea for which country?" and has those
that are wanted most on top. Each country there leads to `country.html?c=XX#have-idea`: the
form is open for somebody who is logged in, and for others the button that leads to Discord
has the keyboard. Nobody is sent to Discord without a press. A country that takes no ideas
(D-169) is not in the list. There is no second form: an idea belongs to a country, and its
page shows what is there already.

**Feedback, without a login (D-225)** `[built 2026-12-30: T-185]`. *Feedback* stands in the
header of every page, which stays in sight, so the button covers nothing. It opens a small
box below it: up to 1,000 letters, and the address of the page goes with them. The page
stays usable beside it. The owner reads it on the desk, page "Feedback", and the team on
`team.html`. It is on no page of the site until the owner answers it (section 32), and the
archive learns only how many there are.
`[features] feedback = true` switches it on, and the program takes nothing before a sync has
told it so. A page of its own below `extra/` may send to it, too, with the address
`extra/<folder>/` and what stands behind its `?`; it brings its own box.

It needs no application at Discord. With `client` and `server` empty the program starts for
feedback alone and has no login. With `send = true` the box offers one, for who wants the
team to write to them.

| Against a flood | How |
|---|---|
| each text costs a calculation | SHA-256 with 14 zero bits over the hour and the text itself: 0.05 s on a computer, 0.3 s on a slow phone; good for this text and for two hours; who is logged in needs none |
| programs that fill in every field | a field that no person sees; the answer is the same, and nothing is kept |
| many from one address | nginx: 6 a minute, 5 at once. The program never learns an address |
| many from many addresses | 300 wait without a login and 1,000 with one, in two heaps, so the first can not fill the second |
| the same text again | kept once, also after it was put away |
| advertisements by hand | read by a person. A text with an address in it stands last, and the address is no link |

Who has a login stands first, then who has none. "Delete" has an Undo, and is final
after a day; "Delete all without a login" takes what was there when the list was read, and
nothing that came later. What nobody reads goes after 180 days. The desk asks with its key,
through the door of the sync, and reads the answer like a stranger's file.

It runs on the owner's server since 2026-12-30. There the limits count a home and not an
address, since with IPv6 one person has a whole network of them; and a refusal by the limit
is a page of the web server, so the box says "Too many at once" by the status alone.

## 28. Countries, towns and ideas (D-164 to D-188) `[built 2026-12-29, without what
members send]`

The globe looks back and counts. This section is about two questions it does not answer:
what happened in one country, and what could happen there next. Asked by the owner on
2026-12-29, read by the panel (round 10), drawn on the design board.

Searched on 2026-12-29: a map of streamers by country (Streams Charts) reads titles and
knows no towns and no ideas; an extension in which viewers choose a direction (Sandbox
IRL) works during a stream and keeps nothing.

**The page of a country**, `country.html?c=XX`. From top to bottom: how many streams and
hours, the first and the last time; its towns in the order of the visits, each with an
address of its own; moments that a person chose, then chapters, with "Play here"; trips
and challenges there; what the streamer said they still want to do there; ideas; all its
streams. A country nobody was in has the page, too (below), and it has to look finished
without a wish and without an idea. One gets there from the globe, the first page, the
list of countries, and by typing its name. Chapters pass the same filter as "Random
moment" (D-114). A town where somebody lives gets no more weight than any other.

**A country still to go (D-209)** `[built 2026-12-30: T-164]`. "Not yet. 59 countries to go
until 100.", its outline dashed on the map, and how often its name was said: the number, the
three newest lines of different streams, and a link to all of them on the Words page. It
counts the word and not the meaning, so a state or a person of that name counts as well; the
page says so. The search is the English name of the country and the name the site gives it,
joined with `|`. Above 2,000 times only the newest years are loaded, until three streams are
found. Below it are the ideas and the nearest countries with a stream, with their distance.

**Towns (D-164).** The country of a stream is known before its towns are looked for, so
only the towns of that country count: "Nice" is a town in France and a word elsewhere.

- The list is GeoNames `cities500`, CC BY 4.0, shortened to 184,706 towns of at least
  1,000 people and packaged (3.4 MB, `scripts/towns.py`). The site credits it.
- Titles and names of chapters propose. Talk only adds weight. A town below 15,000 people
  needs a near one on the same days; "to X" in the titles of four days is the goal of a
  trip and no visit; of several towns with one name the one near the others is meant.
- Measured by S11: 84 % right on the routes of trips, 81 % on 35 streams labelled before.
  The strong ones, 88 % right, are ticked beforehand; the weak ones, 46 %, only offered.
- `data/diary/towns.toml` holds what a person said, and only that reaches the site. On the
  desk's page "Check" one press takes the country and its towns; towns are a point of the
  checklist of their own (section 26), so a stay that was confirmed before asks once more.
- A town waits like its country does (`place_delay_days`). No point on the site is finer
  than the town, and nights and private places stay as they are (section 21).

**How the page is built (D-173)** `[built 2026-12-29: T-125]`. Each country has one data
file, `data/country/<XX>.json`, so the page of Austria does not load Italy. The picture
and the numbers stand beside a map of 3 to 2.

- The map is lines out of the outlines that the globe has already, no tiles and no
  library. It shows the largest part of the country and what lies near: France without
  Guiana, unless a stream was there. A town is a mark with its number, a place a small one
  where a route or a fan map knows its spot; all others stand under their town.
- It can be zoomed by buttons, by dragging and with two fingers. The wheel stays with the
  page. A tooltip says what a mark is; under a finger it stays and has the link
  (`site/zoom.js`, for every map that is a picture of lines). The map of a year has both,
  and the globe, which has a zoom of its own, has the tooltip (D-174).
- A place stands under the town that a chapter named last before it, else under the only
  town of that stream, else under "Elsewhere". On a day in two countries a place without a
  spot of its own is left out, because nothing says in which of them it is.
- A place that was seen again is one card with its other visits below. "9th country"
  stands only where every stream before it was checked (D-157).
- On the desk, "Places" lists them with the picture. One in the wrong list is moved, and
  what is no place is taken away, by its name and so for every stream:
  `data/diary/sights.toml`.

**Places** `[read and shown since 2026-12-29]`. A park, a temple, a
market inside a country. Nobody writes them down: the chapters name them, and `sights.py`
reads the kind from the last word of the name (a mountain temple is a temple). Lines about
the way there, a plan, a game or a bed are no places. The lists are English.

**A picture of the exact moment (D-172).** YouTube keeps a small frame of every ten
seconds or so for its seek bar, nine to a sheet, and `data/info/` already has the
addresses. For each place, town and chosen moment `vodlore pictures` asks for the one
sheet, once, without cookies, and keeps one frame. Which one was measured on three
samples of 30 places:

| where the frame is taken | shows what the name says |
|---|---|
| at the start of the chapter, a fixed second | 19 of 30, many of them faces |
| the first 90 seconds, the frame with the most detail | 16 of 30 |
| 90 seconds from the fourth minute on, the most detail | 24 of the same 30, then 20 of 30 new ones (5 more show only the surroundings) |

"The most detail" is the largest file: a face before a wall is a small one. Frames of
160 x 90, which streams before 2024 have, are too coarse; the page shows the picture of
the stream there. Nothing within 20 seconds of a minute that is taken out or waits is asked
for or shown, and `picture = false` holds here, too.

The frame lies up to some minutes after its place, and a new chapter moves the stretch that
it would be looked for in today. So the name of the file has the second of the frame itself,
and that second is asked against the cuts at every export (D-192). A file from before that
has none: it stays as long as nothing is taken out in all the time that it can be from, and
is fetched anew otherwise.

**Wishes** `[on the desk since 2026-12-29: T-127]`. Sentences like "next time I come to",
found by words alone and kept by `index`; S11 showed that the model does not sort them well
enough. The desk's page "Ideas" shows them by country, those not on the globe first, each
with "Play here". A yes is a sentence that somebody wrote who listened, with the second in
which it was said, in `data/diary/wishes.toml`; the page of the country shows it. Captions
do not say who speaks, so nothing goes there without that person.

**Ideas (D-165).** An idea is a name, one or two sentences, and links that begin with
`https://`. No uploads, and no field for a date: "I am there on Friday" is what a stranger
must not read. The team takes a date out of the text.

- An idea is open or done. Done has a stream and a second, and the name of whose idea it
  was. There is no deadline and no count of ideas that were not done.
- "I want to see this" is one press for each person. It sorts the list and nothing else.
- The name of the place can be shown large, in the letters of the country, for a driver.
- **They live in the archive (D-176, D-178)**, like everything else (D-009). What was sent
  is on the page from the yes of the team on, since the page asks the program on the server;
  the next sync writes it into the archive, and the export into the page. Is the program
  down, the pages show that copy and only the buttons are missing.
- **Nobody sees what was sent before somebody of the team said yes (D-167)**, a place as
  well as a challenge; only the sender sees their own, as "waiting". What the owner types on
  the desk has that yes. A report tells the team and hides nothing.
- **Not going there (D-169).** A country on this list is not among those that are left,
  takes no ideas, and what was said about it is not offered as a wish. The site does not
  say why.

**Ideas on the desk (D-176)** `[built 2026-12-29: T-128]`. The desk's page "Ideas" takes one
idea after the other, typed or pasted from a chat. Each is a block in
`data/diary/ideas.toml` with its Undo, and that file is what the site shows. What members
send later comes into the same file with the yes of the team.

- From a pasted message the page takes the sender, the first country that is named in full,
  and the links. The name of the idea stays empty: a program that guesses it makes a bad
  title that nobody corrects.
- An idea with a word that is taken out of the site is not shown at all. A gap in one
  sentence says more than it hides.
- "Done" needs a second that may be seen. Is that minute taken out later, or its stream, the
  idea is open again on the site, and the file keeps what it says.
- In a country nobody was in, the ideas come first on the page. In one that was visited they
  stand beside the towns, as "Ideas for the next time".
- The name in the letters of the country is typed by a person. The browser names countries
  in most languages, but has no Georgian, Khmer or Lao, where a driver needs it most.

**The team (D-166)** is a list that the owner keeps on the desk, on the page "Ideas", the
streamer first: a name, and the number of the account at Discord. Not the name of the
account: a name can be given up, and somebody else takes it. A role on the Discord server
counts for nothing.

**The way to the goal (D-175, D-211)** `[built 2026-12-29: T-126, the map again since
T-171]`. Beside the search of the first page: the visited countries on a small flat map, "40
of 50 countries, the goal" and a bar; all of it opens the globe. Who searches does not see
it. The newest and the most wanted country are on the globe behind it.

- The small map has a file of its own, `data/world.json`: 9 KB on the wire, where the
  outlines of the globe are 1.4 MB. A country too small to see is a dot. Without the file
  the number and the bar stay.

- "Where next?", behind "59 to go" beside the globe, lists the countries that are left and
  that somebody wants to see, those with the most first, each with the reason. Without a
  goal and without a wish it is not there. It counts from today, so an earlier year on the
  slider hides it.
- `[site] first_page = "globe"` opens the globe instead. `index.html` stays the page of the
  streams, because every link to a stream, a day or a country leads there: only without
  anything behind it that address leads on.
- A country of "not going there" is left out of `places.json`, has no page, and its shape
  on the globe has a name and nothing else. One with a stream stays. "193 UN members" does
  not change with it.

**The first page shows what else there is (D-188, D-211)** `[built 2026-12-29: T-141,
changed 2026-12-30: T-161, T-171]`. Beside the list stand the doors of section 17, and below
them help for somebody new. The archive chooses, nobody keeps a list. The
row of four numbers is gone: they are numbers of the years.

**About the places (D-184, D-259)** `[built 2026-12-29: T-130, changed 2026-12-31: T-222]`.
Most people open the map for a moment that was fun; some want to know where they are. For
those one closed line stands last: "About NAME", for each town of a stream or of a country,
and for the country itself. What no search gives comes first, and that is the streams there.
| Part | From |
|---|---|
| what happened there on other days, each with "Play here" | chapters and moments |
| sights: those that a stream was at, with the day, then up to three others | the guide, compared by name and town |
| two or three sentences, what people eat, a photo; for a country also what is polite, hello and thank you, capital, money, languages | the guide, Wikimedia Commons, Wikidata |
| towns near by with a stream, where the name is said, the article | the archive |
- **Closed until a press.** A page asks for nothing of it before: no text, no photo, no
  script. The export writes one file for each country, `data/guide/XX.json`.
- **The lists.** `scripts/guide.py` reads the monthly download of Wikivoyage (English, CC
  BY-SA 4.0) once and makes `guide.tsv.gz` (64,000 sights with one sentence) and
  `guide-about.tsv.gz` (27,800 towns and countries), 7.3 MB together. A town finds its
  article by its name within 30 km, or by the first words of the text within 5 km ("Cologne
  (German: ...)"). Sentences for adults only and all about hotels are never read.
- **The photo** is the one that Wikidata chose for the place, not the first of the article:
  that was a gravestone once. `vodlore update` fetches it from Wikimedia Commons, once, 500
  pixels wide, 100 in a run, with the pauses they ask for, and only for a town with a
  stream. Only CC0, CC BY and CC BY-SA with the name of the author; a "public domain"
  without a licence is none. It lies in `data/guide/` and on the site, so no visitor asks
  them (D-004).
- **Always named as what it is**: out of the travel guide, not from the streams, with the
  article and the licence. It is English on the Korean pages, too. Where a sight only may
  have been seen, it is not called new.
- A place that waits and a word that never appears keep it away. `guide = false` takes all
  of it off, the files too.
- "Suggest this" stands beside each sight where the program for ideas runs, also on the page
  of a stream; it opens the form of the country with the name and the link filled in. The
  reason stays empty: a person has to have one.
- The desk looks through all 64,000, also for towns nobody was in. The lists are as old as
  their first line says; new ones are a new run of the script.

**The states of the US (D-185)** `[built 2026-12-29: T-131]`. "n of 50 states" with a
map on the page of the United States, out of the towns that are known, and never out of
a title. Outlines: Natural Earth, 1:50 million, public domain, `scripts/states.py` from
a pinned checksum; only the code, the name and the kind are read. Washington DC is told
apart, as those who collect states do. A stream that only passed through counts for no
state. The map is drawn once by the script, with Alaska smaller and Hawaii moved, so a
page needs no map library.

**A fan's map without a terminal (D-187)** `[built 2026-12-29: T-099]`. The desk's page
"Map" takes the link (section 21, D-146), shows the pins and the beds it found, and
writes nothing until "Take it". It uses the same check as `geo import`. A map comes and
goes as a whole file with its Undo; the log keeps only the checksum, because the places
of a stranger's map do not belong into a log. A trip that is made of a map never writes
over another one.

**No invented stories (T-129).** The local model wrote ten, a goal, an obstacle and an
ending for one place each, in 88 seconds. They were one story ten times: something hidden is
looked for and mostly not found, and a friendly stranger has tea. Five led into rain or fog
on a path, which the question forbade, and one into a country nobody would go to. The owner
read them on 2026-12-29 and does not want such missions.

## 29. Another computer, another host, another person `[designed 2026-12-29, only the
package is built]`

Owner, 2026-12-29: somebody else may look after the site one day. They bring their own
computer, maybe with Windows, and maybe another host. What each of the three needs:

### Every morning by itself (D-244) `[built 2026-12-31]`

`vodlore update` is made for a timer: it asks nothing, goes on where it stopped, and ends
with an error when somebody has to look. The upload is not part of vodlore, so the timer is
not either; `docs/MANUAL.md` shows one for systemd.


### The program on another Linux

`uv tool install .` from a checkout, or the Arch package (D-195, `dist/PKGBUILD`). Both need
yt-dlp, ffmpeg and curl beside them. `pmtiles` and gdal are for street maps and the
satellite globe, a graphics card for `listen` and `translate`; without them these commands
say what is missing, and all others work.

### Windows

Nothing was tried there. Read from the code, this is what stops it:

| What | Where | What it takes |
|---|---|---|
| the program does not start: `fcntl` exists on Unix only | `archive.py`, `edits.py` | a lock of its own for Windows (`msvcrt.locking`), behind the same two functions |
| `O_NOFOLLOW` does not exist | `archive.py`, the lock file | leave the flag out there |
| files are for their owner alone by umask and mode, which do nothing there | `archive.py`, `db.py`, `edits.py` | the folder of a user is closed to others already; `check` warns when the archive lies elsewhere |
| a line ends with two signs when a text is written | 19 places that write text | `newline="\n"`, or the export differs from the one made on Linux |
| a path is written with the other slash | 10 places that keep a path in the database or in a page | `as_posix()`, or an archive can not move between the two |
| a file that somebody reads can not be replaced | `os.replace` in the export, while the preview serves the file | ask again a few times, then say which file |
| the upload needs bash and rsync | a script outside of this repo | `rclone copy` over SSH: it sends only what changed and deletes nothing |

Two ways, in this order:
1. **WSL**, the Linux that Windows brings along. No line of the program changes, and the
   browser on Windows opens the desk at `localhost`. It costs one evening of trying and a
   page in the manual. Against it: the archive lies in a disk image that the file manager
   shows only in a corner, and it is one more thing to keep up to date.
2. **The program itself**, by the table above, with the tests run on a Windows computer. It
   is worth it when somebody without any Linux looks after an archive for months.

Before either: a run there with what `make demo` makes, never with the real archive.

### Another host

The site is files and nothing else. A host fits when it can hold them (one archive here:
about 230,000 files, 5 GB; free plans often stop at 20,000 files), answers with a part of
a file when asked for one (the street maps need that), and compresses JSON and JavaScript.
A password for all is the host's own affair, and so is the limit that an open site needs: a
search asks for about 70 small files at once, and a map file has up to 1.6 GB and is read in
pieces (manual, "An open link"). Every address inside the site is relative, so
it runs in any folder, and old links keep working when the old address points to the new
one. The program that takes what people send (section 27) needs more: Python 3.12, a
service that runs all the time, and a line in the web server. Without it the site is
whole, and changes come as files.

### Another person

| What goes over | How | What does not |
|---|---|---|
| the archive | the whole folder, stopped timers first (manual, "Moving an archive") | the cookies file: it is the login of one person, and the next one makes their own |
| the program | a checkout or the package | |
| the server | an account of their own on it, then the old one is closed; or a new host | the private key of the one before |
| the password for visitors, if there is one | a new one, and the old one stops | |
| the login with Discord | a new application of their own: two values in the settings of the server | the secret of the old one |
| the list of the team | goes along in `data/sending/`, the new person puts their own id on it | |

**One archive has one desk.** Two copies that are both edited can not be put together
again. While somebody only helps, they use the desk of the one who has the archive through
an SSH tunnel (the manual says how for `setup`, `admin` takes the same), and T-119 makes
that easier. The archive moves once, on one day, and the old copy is then only a backup.

A person who only changes pages and code needs no archive: `make demo` makes one.

## 30. Live now (D-218, D-246, D-248) `[built: T-177, T-178, T-211, T-215]`

The pages say that the channel is live, on Twitch, Kick or YouTube, and since when. The
first page has one line above the search with a link to each, every other page a small badge
beside the name of the site, with the sign of each as its link. Where there is no room for
three signs the badge is one word, which leads to the line of the first page.

**Visitors ask only the site.** A page that asked Twitch itself would tell Twitch who reads
the site (D-004). So `src/vodlore/live.py` runs on the server, looks at each place every two
minutes and writes `live.json`: for each when it could read it, and since when the channel
is live. It is one file of Python alone, like the program that takes what people send
(D-179), it opens no port, and `vodlore live setup` writes it with its settings, a unit for
systemd and one location for nginx. The file lies in `/run`, outside of the site, so an
upload never meets it.

**It reads the public pages, without a login or a key.** Nobody has to register anything:

| place | what it reads | what says that the channel is live |
|---|---|---|
| Twitch | the page of the channel | the object for search engines has a broadcast of this channel |
| Kick | what the channel's page asks for, `api/v2/channels/NAME` | `livestream` with `is_live` and its start |
| YouTube | `@NAME/live`, which is the page of the stream that runs | `liveBroadcastDetails` with its start |

It says who it is (`live-now`) and takes the pages packed, 0.4 MB for all three, which is
about 300 MB a day. The channel at YouTube can be another one than that of the archive;
none of its videos comes into the archive.

**What never leaves the program: the title of the stream.** It can name tonight's hotel, and
the site hides what is said about hotels (section 15). Neither the file nor the log has it.

**Not known is not said.** A page is read like the text of a stranger: 4 MB, 20 seconds, no
other address, the name has to be the one that was asked for, the start has to lie in the
last week. A page that looks different from what the program knows is no answer, and not
"not live". What people write into a title stands in these pages with a sign before each
quote, so it can not look like the words that decide. After an error nothing is written, and
the next question comes later each time, up to 15 minutes. A page of the site shows nothing
when the file is missing, broken or older than five minutes. It takes the server's clock
from the answer, since a visitor's may be wrong, asks again every two minutes, and only
while somebody looks.

**A place without an answer stays while the same stream runs elsewhere (D-248).** A site
refuses the server now and then, and its link was gone in the middle of a stream. So a place
whose last answer was "live" stays in the line as long as another place is live, with a
fresh answer, and the two began within ten minutes of each other. The page decides this;
the file of the server says what it always said.

**Each link has the sign of its place and its name (D-248).** The signs stand unchanged, in
their own colours, 20 pixels high, and only as links to the channel. The shapes are part of
`site/live.js`, so no page asks another site for them (D-004).

**What can go wrong.** The three sites can change their pages or refuse the server's
address, and the terms of such sites do not like programs that read them. Then that place is
missing in the line, and the log says why. The others go on.

**It says when, never where.** That somebody is live is what their channel says to everybody
at this moment. No place is beside it, and the newest stream on the site is still the one of
an earlier day.

## 31. Streams that YouTube does not have (D-227 to D-230) `[built: T-188 to T-192]`

An archive that knows only the videos of a YouTube channel misses what was never uploaded:
the first years, and the stream of last night. Two sources know more. VODFrogs
(<https://vodfrogs.com>) keeps for some streamers a list of every stream with its day, its
length, its country and its town, written by the people who use it. Twitch and Kick list the
recordings that they still have.

**An entry without a YouTube video** is a row of `videos` like every other, so the list, the
calendar, the years and the search in titles have it without a second way through the code.
In the place of YouTube's id it has a key of its own, `170628.k3f9`: the day and four signs
made from the second it began. The dot is what tells them apart, since YouTube's ids have
none, and both are 11 signs long. Such a row is never asked for at YouTube, has no picture,
and is in no game, no playlist and no "Random moment", because all of these need a second to
play.

Those that come from VODFrogs stand in `data/diary/streams.toml`. A block that is deleted
there takes its stream off the site; its number stays taken (D-010).

**When the video appears on YouTube**, the scan knows it by its day and its title, and the
entry gets the id of the video. It keeps its number, so nothing that points to it breaks,
and its key is replaced in the diary files. A stream in two parts gives its entry to the
first part; the second is a new one, as today.

**`vodlore compare`** reads the list of VODFrogs, which is one file, and says in numbers
what it would change. `--write` does it, as one change of the desk with one Undo:

| here | there | what happens |
|---|---|---|
| no such stream | a stream without a YouTube video | a new entry |
| no country | a country | it is written down, and waits for a tick like every other |
| a country, no town | the same country and a town | the town is written down with `from = "vodfrogs"` |
| a country, a town or a day | another one | nothing; "Check" asks which is right |

Two things are asked instead of filled. A stream of theirs without a video that looks like a
video here, by its title and its day, is that video, when the list does not know the video
or has it without a beginning: it would count twice. And their list says the home country at
every stream that nobody looked at, so a "home" that our own streams of the three days
around it deny is a question.

A day that differs by one is no difference: one side says the day in the title, the other
the day of the clock at the place. A town less than 30 km away is the same place. A name
that means several towns of a country is the one nearest to the towns of the days around it,
and without such a town it is not taken.

**A town from there opens nothing.** What is said about hotels stays hidden for a stream
whose town nobody wrote down (D-196). A town with `from` counts as not written down until
somebody on the desk says that it is right. In the other direction it counts at once: two
stays in a town that only VODFrogs knows are a return, and hide more.

**Twitch and Kick.** With `[recordings] twitch = "NAME"` and `kick = "NAME"`, `vodlore
fetch` asks the public list of each, without a login. A recording belongs to the stream that
began within a quarter of an hour of it. A stream that is over and that nobody knows becomes
an entry with its link and without a country and a town. The table `recordings` says for
each pair how a second of the video becomes a second of the recording, in pieces, because a
video on YouTube can lack parts; no piece means that nobody knows it, and the link opens the
beginning. A recording that two lists in a row do not have is gone,
and so is its link. Kick may keep recordings for subscribers; the link says so.

**Words before YouTube has the video** (T-192): `vodlore listen` takes the sound of a Twitch
recording. These words are filtered like all others, and they go when the subtitles of
YouTube come, because the streamer may cut out of the video what they do not want to keep.
They go at once when the video on YouTube is more than three minutes shorter or longer.

## Scope ladder

Docs gate applies throughout: each milestone updates `docs/MANUAL.md` (and the tutorial
where its commands appear) before it counts as done.

- **M0 bootstrap** (done): repo, copied primitives + tests green, this doc.
- **M1 metadata + subs on disk** (done, smoked on a real ~2700-video channel):
  archive.py + db.py + `init` (archive layout +
  vodlore.toml + .gitignore); fetch.py discover + combined `fetch` (one call =
  info.json + auto-subs; full subs_status machine incl. young-'none' retry,
  halt-on-429 pacing); ingest.py; `status`; `check` doctor; overrides.toml
  import; **`vodlore videos`** - the acceptance surface: `--title` (LIKE over
  title/title_override/chapter columns), `--year`, `--date A..B`, `--undated`.
  Smoke: discover a real channel (~3000 rows); title+time axes answer from the
  CLI; tokenized word search is M2.
- **M2 words** (done, smoked: 10 real videos -> 384 k tokens, 12 k vocab,
  timestamped search hits): tokenizer.py + tokens.py + indexer.py (+ optional FTS);
  DB-backed `search` (REPLACES the flat `--subs` mode - archive-first; `subs`/
  `super` keep flat inputs until M4). `status` index-dirty counts only
  subs-fetched rows (rev 8). **Parity gate** (= scripted acceptance test, kept
  as a fixture test):
  index wayword's river-2025 subs through the DB pipeline; (a) counts+slugs
  byte-identical to a flat same-tokenizer computation (full corpus), (b)
  identical to the old `WORD_RE` rule on the ASCII-only subset (see Tokenizer
  section - the corpus turned out NOT pure ASCII). M2 doesn't ship until it
  passes.
- **M3 export + site v1** (done, smoked on the real archive: 12,348-file
  export, both pages served, seed->curate->export loop, dry-run zero after):
  export.py (+`--dry-run`, `--full`, `--gzip`
  siblings - nginx-only; serve.py already gzips dynamically); home
  timeline+facets; words page; **`vodlore serve`** (operators have no
  Makefile; pages need HTTP); `collection seed`
  (--playlist/--date-range/--title-match) + toml import (facet source -
  moved up from M5; geo import stays M5); `update`; `status` curation stats;
  `todo` scoreboard; `suggestions import` [draft]; site shell + stopwords
  packaged into the wheel; CLI==page count parity test.
- **M4 supercut on the DB store** (done, tag `v0.4.0`; smoked: a 2-clip bake from
  fetched ranges, exact section bounds, cache hit on rerun): `super` collects clips
  from tokens blobs (`--collection`/`--year`/`--date` filters replace the
  `--subs/--videos/--vids/--trips` dialect); on-demand clip-range fetch into the
  `data/clips/` cache (`--download-sections` + `--force-keyframes-at-cuts`, `[clips]
  max_height`, >25-clip prompt guard); `.mp4` bake needs no VODs on disk (section 18).
  The same tag carries cookies (D-032) and original-language captions (D-033, D-034).
- **Recording dates** (done, journal 0006): title dates, D-038; the first real channel
  is fully dated before its backlog is fetched.
- **Translation** (its own milestone, after the map page, D-084): section 20, T-031 to
  T-033.
- **M5 geo/collections**: import the 3 wayword instances as collections; map.html.
  Planned in section 21 (D-057 to D-060); the `/design` board accepted for v1 (D-064).
- **UI/UX phase** (after M5, D-028): scope ruled by D-064 (house look, calendar squares,
  Trips panel, language filter, "On the route" pane).
- **M6 extras** (designed 2026-12-23, section 17 "The next phase"): play here, the satellite
  globe, stats, chapter hits, own clips (T-036, T-037, T-040, T-041, T-043).
- **M7 diary/engagement** (designed 2026-12-23, section 19; T-038, T-039, T-042, T-044,
  T-045): places/visits/challenges/moments (TOML -> DB -> JSON),
  places and achievements (section 19, D-050 to D-052),
  stats-page extension (country counter, per-country view, choropleth),
  challenges + moments pages, diary templates, supercut tie-in. M6 stats page is
  the host.

Rev-2 items go in with their milestone: date fallbacks/overrides + re-hash re-dirty +
`yt_removed_at` -> M1; unicode tokenizer + parse_fp + `dirty_words` + FTS
(contentless_delete, normalized doc) -> M2; deletion pass + plain-JSON-first hosting
(gz opt-in) -> M3. Rev-3: archive layout/config -> M1; `update` -> M3; clip-range
fetch -> M4. Rev-5: young-'none' retry + 'unavailable' -> M1 (rev 6); collection
curation workflow -> M3 (geo part M5).

Each milestone is planned separately before building: at least two self-run
adversarial scan passes over this document and the current code, decisions
confirmed with the owner and recorded as `D-nnn` rows here, then code with its
journal entry. Features that ride along only when a milestone needs them: a language
facet (O-4), a plugin story (section 2).

## Walkthroughs

Groups of features the owner asked to walk by hand, on test copies the session prepares
(rule 38). Status: `waits on T-nnn, ...` / `ready` / `walking H-n` / `passed YYYY-MM-DD` /
`failed YYYY-MM-DD, waits on T-nnn, ...` / `dropped YYYY-MM-DD (D-nnn)`. Each group's jobs
(rule 4's steps: the action first, the text to type alone in a fenced block, "you should
see:") and its pass line go below the table. None asked for yet.

| id | status | what it walks | test copies and config |
|---|---|---|---|

## 32. What's new, and answers to feedback (D-231) `[built: T-194]`
`news.html` says what changed on the site, day by day, and beside it what people asked, with
the answers. `data/diary/news.toml` is the truth: `[[change]]` with a day, a title, a text
and a link to a page of the site, and `[[answer]]` with what was asked in the place of the
title. A site without an entry has no link to the page.

The desk writes both. "Answer" stands at each text of the page "Feedback", with the words of
the visitor in the form already; when the answer is kept, the text goes from the server. The
box in which people write says that a text can stand on the page, without a name. Nobody is
told by a message: without a login there is nowhere to send one.

`robot = true` stands at what a program wrote, and the page shows a robot beside it. When a
person changes the text on the desk, the line goes. An entry with a word that never appears
on the site is left out.

## 33. The page of a stream (D-241) `[built 2026-12-31: T-205]`
`stream.html?v=<YouTube id, or the number here>&t=<second>`. Every title and every time of
the site leads there, in the same tab; from the game in a tab of its own. "Play here" stays
for a quick look, and its player leads to the page.

- **On a computer** the video is on the left. Below it are the day, the country, the towns,
  the trips, the chosen moments, the pictures and the chapters. On the right are the
  subtitles. **On a phone** the video stays on top, and one of three lists is below it.
- **Nothing is asked of YouTube before the press** on the video (D-004). The player says
  where it is by messages (D-130), and the line of that second is marked and kept in sight.
  Whoever scrolls is left alone until "Back to where it plays".
- **A press on a line** goes to its second and shows what can be done with it: a change to
  suggest, keep, copy, a moment to suggest. The search looks in this stream only.
- **Where a line ends** is the rule of `subs.group_cues`, which `groupLines` repeats; one
  fixture pins both.
- **A stream without a video** says so, with the way to Twitch or Kick. Its times are links
  to there. Where `[features] play_here` is off they lead to YouTube.
- **The words come from `data/tokens/`**, as for the search, so what is cut, blocked or held
  back is not there. The page does not say that something is missing, because that would
  show where to look.

**Pictures from all over it (D-243).** `frames.through` parts a stream without its ends in
up to six, each ten minutes or longer. The middle of a part gives one frame of the sheets
that YouTube keeps for its seek bar (D-172): of 90 seconds the one with the most detail.
What is cut or waits is passed by, with twenty seconds around it. A part that has the
picture of a place needs none. A press plays from the second of the frame. `[[picture]]` in
`data/diary/game.toml` with `off = "site"` and that second takes one away, `picture = false`
all of a stream. A stream without good frames, mostly from before 2024, keeps the picture
that YouTube shows. `vodlore pictures` gets all; `vodlore update` sixty at a time, the
newest streams first.

`data/streams/<id>.json` is written for each stream on the site at every export: `chapters`,
`shots` (the seconds of its own pictures), `moments`, `said` (it has words), and `fixed`
`[[second, the old words, the new ones], ...]`. The last one is for "Put it back": the line
says what the captions had, and a press fills the form of a suggestion with it. It lists
only corrections of the team (D-240) that hold. The owner's own are never in it, nor one
that left no word, because a name goes out of the subtitles that way.

## 34. Ideas, guests, one press, one box (D-265 to D-274) `[built 2027-01-01: T-243]`
**One list of what the site can do.** `site/features.js` has each feature once: a sentence,
the steps, when it is there, and examples out of this archive. The page "Ideas" shows the
sentences, `help.html` the whole of it. A test holds the list against the pages and against
every switch that a page asks for, so a new one without its words fails.

**The manual has five readers** (D-268): viewers, moderators, the streamer, whoever cuts
videos, whoever runs the site. What a visitor can not open is shown in pictures, taken by
`scripts/manual_pictures.py` of the made-up streamer. It never says how minutes about hotels
are held back or found, because that tells somebody where to look. A test reads for it.

**A suggestion goes with one press** (D-269). `openChange` in `site/suggest.js` asks who
reads the page while the form is open, and the button says what the press will do. Without a
login the change goes into the list of the browser, and `toLogin({ send })` remembers which
one it was. `mountPage` takes that out before anything else reads it, so a reload sends
nothing twice, and sends it. What fails stays in the list, with the reason beside it.

**"Refresh" on the desk** (D-270) runs a sync, asks for the feedback, reads the state and
the suggestions, and draws the open page. A page with a field that somebody typed into is
not drawn; a silent server costs only its own part.

**An idea for the site** is an idea of the country `XX` (D-265), a code that no country will
ever get. So the login, the yes of the team, "I want to see this", the report, the undo and
the desk are those of section 28. Only such an idea has a size, what it needs, a page to
look at, words in a second language, and `robot = true`. `data/next.json` carries the cards;
it is there only with `[features] ideas = true`, and the sync tells the server of them only
then.

**The pick** (D-266). `picks = true` of a person in `team.toml` goes to the server with the
team. `POST /pick {id, pick}` takes "yes", "later", "no" or "" from them and from nobody
else. The sync brings a pick home as a change of `ideas.toml` with its undo. What the desk
says goes the other way: after each sync the server shows the picks of the archive. A card
with a no is in no file of the site.

**Guests** (D-267). `data/diary/people.toml`: name, link, other ways to write them, `here`,
`not_here`. A title that names somebody counts by itself. A chapter only asks on the desk,
because it often names who is not there. `data/people.json` has the ids of the streams for
each name; the lists, the search and the page of a stream read the same file, so they count
the same. A suggestion `with` comes from the page of a stream.

**One box for everything** (D-272), in `site/find.js`, for the first page and for Words. A
name is a kind, a text and a set of streams; kinds are streamer, country, town, trip, year
and language. What fits the longest end of the text stands below the field with its kind and
the number of streams that would be left. A press puts it into the field, where it is taken
off alone. Guests add up, and all of them have to be there; of every other kind there is
one, and a week of the calendar is a kind of year. Nothing is marked at first, so Enter
always asks for the text. `@` lists guests alone. The empty field shows the kinds; on a
phone "Filters" does, because the keyboard would cover them. All names are in files that the
page has loaded, so typing one asks the server for nothing. The address is the state: `who=`
may stand there several times, and every address from before opens what it opened.

**Notes of other people** (D-273). `data/diary/notes.tsv` has a line for a stream: its id, a
tab, a text. The desk reads it like a chapter: a note that names a guest asks. "With",
"and", a comma before the name or "POV" behind it make it plain, unless a word like "call"
or "without" stands in the same part; the plain ones of a person are one press. Only the
answer is kept.

**What did not change is not done again** (D-274). `index` reads the caption files whose
size or times are new, counts the words only when some changed, and says both before it
begins. `fetch` marks a stream for the export when something that a page shows is new, not
because it was asked once more.

**An older program on the server** knows none of it. The sync writes down which kinds of
suggestions the server takes, and the page offers no button for the others.

## 35. What a stranger needs (D-275 to D-277) `[built 2027-01-01: T-249 to T-256]`

**How the captions write a name** (D-275). `data/diary/spellings.toml`: a name and the other
ways in which the captions have it, one word each, folded as the search folds them. The
export writes `data/spellings.json`: for each name what was `said` in this archive and what
was `not`. A search on Words for any of them says "The captions also write ...", and "Search
for all" puts them into the field with `|` between them, also inside of a phrase. A word
that is in `not` finds nothing, so the others are looked for at once, what was typed stays
in the field, and the page says both: "No caption writes ... These are the places with ...".
No caption changes (D-001).

**Streams and parts.** A stream in two videos is one stream and two parts. Where the numbers
differ the first page says both: "8 streams since 2023, in 9 parts", above the list "9
parts, 1 of them without a video". Without a part that has no video it says "videos".

**The name first** (D-277). With `[site] title` the largest line of the first page is the
site's name, and below it stands its address, both above the sentence about the streams. On
a phone they share a line, and the newest stream stays on the first screen. The export
writes the name into the top of every page, so it is there before the scripts are.

**Without JavaScript** (D-276) each page says what it is, and with `made_by` that it is
unofficial and whom to tell. The description of the first page, which a chat shows below a
link, names the streamer.

**What should go** (D-276). With `made_by` and `feedback = true` the line at the bottom of
each page has a button. It opens the box of "Feedback" with another question and another
promise: only the team reads it, and it never stands on the site. Such a text begins with
"Should go away: ", and the desk offers no answer to it.

## 36. Where a stream was, and how it went on (D-278, D-280) `[built: T-262, T-167]`

**One place, one press** (D-280). The page of a stream on the desk has the country, its
towns and the buttons "Right, next one", "Later" and "Undo", with the keys R, L and U.
"Right" answers country and towns together and opens the nearest stream that nobody has
checked. There is no second page for the towns, and the queue under "Check" has the same
row. Beside each town stands what speaks for it: another list, the title, a chapter, how
often it was said, or who wrote it. Each with a time plays from there.

**Of several places with one name** the program takes the one that the trip's map or the
confirmed towns of the days around it point to, and without such help the largest. The same
name on another day helps nobody: it is the same question again. The desk shows how many
kilometres a town lies from the day before, offers the other places of that name, and warns
when a town would mean at least 600 km there and back between two days that are near each
other. Of the 2,500 towns of the first archive that warning names eight, and one is right.

**A line only where the way is known** (D-278). The map shows places. A line stands where
somebody recorded the way or drew it. Between two other places stands an icon in the list
of the day, and nothing on the map: plane, train, bus, car, scooter, bike, boat, on foot. A
trip with recorded routes is as it was, byte for byte.

*The stops of a day* (`ways.py`) are the pins of a marked map on that day, else its
confirmed towns. Each is at the second of its pin, or of the first chapter that names the
town; "Flying to Lisbon" counts only when no other chapter names Lisbon. Towns without a
second take the nearer one first. A day begins where the day before ended.

*How it went on* is decided in this order, and the desk says by what:

1. what was said on the desk,
2. both names: from airport to airport, from station to station,
3. the words of the chapters between the two seconds, when they fit the distance: nobody
   walks 300 km. A chapter that names another town says nothing of this way, nor does one
   that leads back ("Train back to Bonn" on the way from Bonn), a boat tour, a museum of
   trains, or a stream more than three days away,
4. more than 1,500 km is a flight, and 800 km across a border, too.

Otherwise it stays open and the site shows a dash. An archive of 60 stops on seven days had
two flights, three train rides and a boat named without a press.

*By hand.* On the desk a day opens into its stops. One press says how it went on, "Draw it"
draws only the piece between two stops, and a stop can be moved up or down, added or taken
out. That lies in `by-hand.geojson`, as `{day, stops}` and `{day, from, to, by, line}`, and
in the table `geo_ways`. A piece belongs to two stops that lie within 1 km of its ends. When
the stops change so that it has none, the desk says that it does not fit any more, and the
site leaves it out. Only a drawn line adds kilometres.

*What the site gets.* `trips.json` has `places` (name, position, days), `ways` for each day
and `drawn`. Both are made from the stops that visitors may see: a hidden place is neither
a stop nor the end of a way, and the icon goes from the stop before it to the one after it.
What a chapter says in a minute that was cut out is not used. Stops within 45 km are one
place under the name of its town, and a button for each place moves the map there. A trip
without any map file has the map of its towns, with street tiles around each town and none
between them.

## 37. What was really seen, and unmarked trips (D-282 to D-288) `[built: T-260, T-263]`

**A guess shows, and says that it is one** (D-282). Nobody has the time to confirm every
trip, town and way of ten years. What the program is sure enough about goes on the site at
once, with a sign that the program found it and a button for whoever knows better. Two
things stay out of this: what hides a private place, and a country for the first time, which
counts only after somebody looked.

**Trips are found** (D-283, `found.py`). `index` looks at the streams that no marked trip
has. Two things make a trip: titles in a row that count ("Day 3", "Part 2"), or days in a
row in countries away from home. A short piece is joined to the series beside it when both
are in one country or when the titles count on. What may still go on is no trip yet: it
waits until the streamer was home or elsewhere. Each one is written once into
`data/diary/found.toml`, with its name and its two days; from then on that file is the
truth, and the program never writes over it. `no = true` in a block is an answer, too. A
trip in `data/collections/` always goes first. In the database a found trip has `found = 1`
and no file of its own, so the desk never changes its streams one by one. On the page
"Trips" the trips that somebody knows stand on top as tiles; the calendar of all of them and
the list of its year are folded below, until most are confirmed.

"Is that right?" on the page of such a trip sends a name, two days, or "this is no trip".
From a trusted person it counts at once.

**Every town is a dot** (D-284) on the map of the countries, as large as the number of its
streams asks for. The names of other towns are left out there, so that each name is one the
streamer was in.

**What a title says against a yes is asked again** (D-285, `doubts.py`). One yes for a stay
of weeks covers the day on which the streamer was elsewhere. So a flag, a country in the
title, a country in a chapter that nobody has counted so far, or two towns of another
country bring one stream back as a question. Words of a way ("tomorrow", "before") and of
things ("food", "vs") do not. One "No" ends it for good, and it is kept with the code of the
country, so another doubt about the same stream still comes.

**The count stays, the marker tells the rest** (D-286, `marker.py`, `marker.js`). One day in
one town is one country, as everybody counts. "Really seen" answers the other question: of a
black and white world it paints only the land within 60 km of each town and stop, and along
the ways over land between them, or within 1 km of each town. A way is painted only up to
120 km, where the circles of its two ends touch: of a longer one nobody knows where the
rails ran, and a straight line of 800 km looks like a walk. Flights and ways nobody knows
paint nothing. The share of each country is counted at the export on a grid of a third of
the radius, each piece of land once; the shapes are made in the browser, so that a year and
the journey paint with it. A town that the coarse outline puts into a river counts whole at
1 km. What a country has far off, islands or land over the sea, stands as small pictures
beside its map.

**Travelled by** (D-287, `travel.py`, `rides.py`, `travel.js`). `data/travel.json` is made
from what the site shows anyway, its towns and its titles, so a hidden town can not get into
it. A flight lies between the towns of two streams at most three days apart when a chapter
names it, from 1,500 km on, and from 800 km on across a border. A ride is a line of a
chapter, at the town where the streamer was at that second. Between 600 km and that, the
desk asks. The file is loaded with the first press on a switch. Answers lie in
`data/diary/travel.toml`.

**A town that comes tomorrow is not where the streamer is** (D-288, `towns._other_day`). A
name right after "tomorrow", "tmr", "before" or "after", or in "See you in ...", does not
propose that town. Measured on 2,529 confirmed towns: none of the right ones is lost, ten
wrong ones are. The questions about long ways found most of them, since a wrong town is
nearly always far away.

## Risk register -> spike targets

Blocks is a milestone id from the scope ladder or `-`, never prose; a spike that blocks a
milestone has a PASS before that milestone's tag is cut. What a risk would cost stays in
the Risk column.

| Risk | Spike | Who runs | Blocks |
|---|---|---|---|
| Neither translation source delivers usable timing, quality and rate | S1 | session on 3 videos; owner judges quality | Translation |
| Other-language speech missing from captions cannot be recovered per moment (the outburst feature). It came true: S2 failed twice, the feature is dropped (D-108) | S2, T-034 | session, moments found from the index and the caption confidence (Q-2) | - |
| Index and export do not hold at full backlog size (RAM, time, file count); gates publishing the full site | S3 | session, on a copy (2026-12-23): six budgets of seven held; the seventh, the memory of a full export, holds since D-085 (B-6) | - |
| Original-language tracks throttle at backlog volume; costs a complete word index | none: measured by H-1 (2026-12-12), 12 refusals in 1319 asks, none 3 in a row | owner | - |
| yt-dlp section bounds stop being exact in a later version; costs supercuts from fetched clips | none: duration probe, task T-005 | session | - |
| The title-date guard misreads titles on another channel | none: 0 false alarms in 20,488 titles of 3471 channels (O-5, journal 0031) | - | - |
| A place suggested from a title is wrong (a plan, a route, a homonym); costs a wrong pin on the public globe | none: D-052 keeps every suggestion off the site until the operator confirms it | operator | - |
| The setup wizard changes one answer and the operator's file loses a comment, a line, or its cookies line | S5 (PASS 2026-12-24); the app compares old and new before it writes | session | - |
| Speech recognition gives wrong words, invented sentences or wrong seconds, or costs more than the owner's disk, line and card allow | S7 | session, four streams without cookies | - |
| A clip made live is placed at the wrong second of the published video, where things were cut out | S8 (PASS 2026-12-25: 8 of 20 found, none wrongly) | session, 20 public clips | - |
| The hidden zones around nights can be undone from the published files, as the published attack did with a tracker's zones | none: `scripts/stalker.py` attacks made-up trips in the test suite | session | - |
| A country or a moment that the local model proposes is wrong and is waved through; costs a wrong claim on the globe | S9 (PASS 2026-12-29: 7 mistakes in 59 streams, 12 in 92 lines) | session, 60 and 24 streams of a copy, labelled first | - |
| The program that takes suggestions lets somebody act as a moderator, gives away who sent what, or takes the server down | S10 (PASS 2026-12-29, against a made-up Discord) | session, on this computer | T-118 |
| Tokenizer fold differs in some browser; costs page == CLI counts | none: parity fixture + real-browser suite | session | - |

## Research program

None scheduled. `RESEARCH_travel_trackers.md` (2026-11-10) covers travel trackers and
country-counting clubs for section 19. One claim in section 1 is marked (R): that fan VOD
archive sites have no spoken-word index. It needs a `RESEARCH_<tool>.md` only if a
decision ever leans on it.

## Open questions ledger (LIVING)

Owner questions:
- **Q-9 RESOLVED 2026-12-29** Minutes with hotel talk stay out for good in towns that the
  streamer came back to, and in streams without a town. On from the start, with a tick on
  the setup page (D-196).
- **Q-10 RESOLVED 2026-12-29** Browser tests run while another project only runs checks,
  never beside a timed run (D-054).

Design questions:

- **O-2 RESOLVED 2026-12-23 (S2, second run)** Outburst retranscription: no. 12 s cuts give
  the speech back where there is some (3 of 3), but only 3 of 9 marks had any; the lone
  "foreign" is not a sign to build on. The feature is dropped (D-108).
- **O-3 RESOLVED 2026-12-23 (S3)** Does the pipeline hold at full backlog size. Yes in
  time and file count, and the from-nothing build equals the archive built in pieces.
  Memory held only after `ngrams.json` was dropped: 0.74 GB against a budget of 2 (D-085).
- **O-10 RESOLVED 2026-12-12 (D-075)** Archive size against the owner's disk. Caption
  files are 55% of the archive (json3, about 3.4 MB per video) and compress well;
  storing them gzipped would change the "caption files are the truth, readable in
  place" property (D-001). With every video asked the archive is 14 GB and the disk
  has room for it (section 3), so they stay as they are.
- **O-11 RESOLVED 2026-12-23 (D-102)** Which lists the achievements start with:
  countries (10, 25, 50, 100), continents and the 193 UN members, and nothing smaller until
  those are on the site. States, prefectures, cities and parks each need a data file, a
  licence and somebody who confirms the visits.
- **O-12 RESOLVED 2026-12-23 (D-077)** Dubbed caption tracks cost fetch requests.
  `--sub-langs .*-orig` downloads one `-orig` track per auto-dubbed audio language
  (practice: one stream with 7, one with 2), and subtitle requests are what YouTube
  throttles (D-034). The pick (D-065) indexes the right one. Measured again after H-1
  (2026-12-12): 6 of the 1291 videos with `-orig` files carry several, 65 files in all,
  so about 59 extra requests in about 1300: 4%. That cost is accepted; asking for the
  original track alone is not looked for.
- **O-13 RESOLVED 2026-12-12 (D-071)** Wayword's river-2025 corridor stops
  short of the last places, so the export check (D-068) refused it.
  The owner handed the choice to the session, which took (a): a new zoom-12 corridor
  cut from the Protomaps build of 2026-12-12. The cut was 73.1 MB in 25.6 s, from 155
  range requests and 77 MB transferred. It passes the check.
  Rejected: (b) the globe only, which drops street detail from the whole
  trip; (c) per-trip places allowed outside the corridor, which brings back the silent
  blur.

Resolved (kept so the reasoning is not lost):

- **Q-1 RESOLVED 2026-12-23 (D-084)** Translation comes after the map page.
- **Q-2 RESOLVED 2026-12-23** Real outburst moments: found in the index, not by the owner's
  memory (S2, D-091).
- **O-1 RESOLVED 2026-12-23 (D-074, D-094)** Translation source: the local model, both ways;
  English to Korean only for trips the operator names.
- **O-9 RESOLVED 2026-12-23 (D-093)** Storage and indexing of translated tracks.
- **O-5 RESOLVED 2026-12-23** Title-date false positives on other channels: none. Over
  20,488 titles of 3471 channels the reader took 62 dates, all at most 30 days before the
  upload and none after it (journal 0031). The guard (D-038) stays.
- **O-6 RESOLVED 2026-12-23 (D-086)** Metadata when only the caption download fails: one
  second call, for the metadata alone.
- **Q-3 RESOLVED 2026-10-01** Streams not spoken in English: index the original
  language (D-033). A fixed `en` fetched machine translations, which YouTube throttles
  and which are not what was said.
- **Q-4 RESOLVED 2026-10-01** Recording dates: the title date, on by default and guarded
  (D-038). Opt-in and a configurable pattern were rejected as more to get wrong.
- **Q-5 RESOLVED 2026-10-01** ASCII scope (D-036).
- **Q-6 RESOLVED 2026-10-01** Who runs the backlog fetch: the owner (D-039).
- **Q-7 RESOLVED 2026-10-01** `practice/` is not the final archive; the real one is made
  by moving the folder (D-040).
- **Q-8 RESOLVED 2026-10-01** Translation purposes and directions (D-041, D-042); source
  by spike (D-043); outbursts by per-moment retranscription (D-044).
- **O-7 RESOLVED 2026-12-12** Scope of the UI/UX phase after M5 (D-028): the `/design`
  board's pages and its four items, in the house look (D-064).
- **O-8 RESOLVED 2026-12-12** Which caption file wins (D-065): hand edit, original
  language, `-orig` track. Not tied to O-9 after all: whatever O-9 decides about
  storing translations, the index reads the original language (D-033), and a
  translated track loses the pick by the same rule.
- **O-4 RESOLVED 2026-12-12** A per-video language record and a language facet
  (D-066): the record is the tag of the caption file the index reads, so it needs no
  column; `videos.json` carries it, the Words page and `search --lang` filter by it.

## Decisions ledger (LIVING, append only)

One row per ruling; ids never reused. Superseded rows stay, marked `superseded by D-mmm`.
Rows D-001 to D-034 are backfilled from the revision history (Appendix A); their dates are
the dates of the revision that locked them.

| id | date | decision (one line) | section | from |
|----|------|---------------------|---------|------|
| D-001 | 2026-08-15 | SQLite is the canonical build-side store; caption files on disk stay the source of truth, token blobs are cache | 14 | rev 2 |
| D-002 | 2026-08-15 | Publish side is a static site: vanilla HTML/CSS/JS, no framework, bundler or npm, no backend; libraries vendored | 17 | rev 2 |
| D-003 | 2026-08-15 | White-label: the tool's name never appears in a generated site | 17 | rev 2 |
| D-004 | 2026-08-15 | No consent banner: zero third-party runtime requests, YouTube as links not embeds, no cookies or analytics; satellite basemaps rejected | 17 | rev 2 |
| D-005 | 2026-08-15 | Flat archive plus collections (kind trip or tag); day/part are per-collection fields; trips are collections with geo | 8 | rev 2 |
| D-006 | 2026-08-15 | Time axis is the stream date, not the upload date; a manual override wins; undated videos are surfaced (refined by D-038) | 14 | rev 2 |
| D-007 | 2026-08-15 | yt-dlp is a wrapper over file ingest: both write the same rows | 12 | rev 3 |
| D-008 | 2026-08-15 | No bulk VOD download, ever; supercut fetches only matched clip ranges; a `local_path` file wins | 18 | rev 3 |
| D-009 | 2026-08-15 | The working directory is the archive; `-C DIR` is the only escape; no parent walking | 7 | rev 3 |
| D-010 | 2026-08-15 | `archive.db` is permanent; integer `videos.id` is the export-wide key; never rebuild from scratch | 14 | rev 2 |
| D-011 | 2026-08-15 | Search servers rejected; FTS5 is an optional accelerator over the required `postings` table | 14 | rev 2 |
| D-012 | 2026-08-15 | Tokenizer is defined by Unicode category, mirrored in JS, pinned by one shared fixture; a rule change bumps REV and forces a full re-export | 13 | rev 3 |
| D-013 | 2026-08-16 | Fold uses `lower()`, not `casefold()` (JS parity on U+00DF); U+2019 maps to the apostrophe; NFC recompose after stripping marks | 13 | rev 8 |
| D-014 | 2026-08-15 | No Microsoft-proprietary formats; license AGPLv3 | conventions | owner |
| D-015 | 2026-08-16 | Collections are operator-curated TOML files; seed and sync only suggest, never remove or reorder curated entries | 8 | rev 5 |
| D-016 | 2026-08-16 | vodlore never runs git; `init` writes a `.gitignore` and nothing more | 9 | rev 5.3 |
| D-017 | 2026-08-16 | One combined yt-dlp call per video fetches metadata and captions | 12 | rev 6 |
| D-018 | 2026-08-16 | Build-side dependencies are allowed when maintained and useful (rich, playwright), never for their own sake; the site stays dependency-free | conventions | rev 7, rev 10 |
| D-019 | 2026-08-16 | Caption status machine: pending, fetched, none, error, unavailable; young 'none' rows auto-retry; N consecutive rate limits halt the run | 12 | rev 5, rev 6 |
| D-020 | 2026-08-16 | DB-backed `search` replaces the flat `--subs` mode | 12 | rev 8 |
| D-021 | 2026-08-18 | Export change tracking by `dirty_words` and `export_snapshot`; deterministic JSON; deletion pass over tracked paths | 15 | rev 9 |
| D-022 | 2026-08-18 | `ngrams.json` is rebuilt only on `--full` or when missing. SUPERSEDED by D-085 | 15 | rev 9, owner |
| D-023 | 2026-08-18 | URL parameters `q`, `y`, `c`, `t` are the permalink API and are never renamed | 16 | rev 9 |
| D-024 | 2026-08-18 | `vodlore serve` exists because pages never work from `file://` | 17 | rev 9 |
| D-025 | 2026-08-18 | Site v1 is functional only; polish comes later | 17 | rev 9, owner |
| D-026 | 2026-09-01 | Journal and postmortem adopted; no scheduled rewrite; the trigger for considering one is a postmortem that reopens a locked decision | 10 | rev 10 |
| D-027 | 2026-09-01 | `tidy` is the hard HTML gate; a real-browser suite gates third-party requests, white-label and page == CLI counts | 17 | rev 10 |
| D-028 | 2026-09-01 | UI/UX polish is its own phase after M5; the scale test waits for more milestones | scope ladder | rev 10 |
| D-029 | 2026-09-01 | `super` runs on the DB store with `--collection`, `--year`, `--date`; order modes are chrono, reverse, and strict id lists | 18 | rev 11 |
| D-030 | 2026-09-01 | Clip cache key is youtube id plus an integer-second window; `--force-keyframes-at-cuts` is mandatory | 18 | rev 11 |
| D-031 | 2026-09-01 | Fetched clips are capped at 1080 lines by default; more than 25 clips to fetch prompts unless `--yes` | 18 | rev 11, owner |
| D-032 | 2026-09-21 | `[ytdlp] cookies` (Netscape file, archive-relative) with a `--cookies` override; a missing file is a hard error; `check` validates the format | 12 | rev 11.1 |
| D-033 | 2026-10-01 | The caption track is the original spoken language (`sub_lang = ".*-orig"`); the archive is multilingual | 12 | rev 12, Q-3 |
| D-034 | 2026-10-01 | A 429 on the caption download alone is its own failure class; the fetch queue orders by `fetch_attempts, id` so failed rows cannot block it | 12 | rev 12 |
| D-035 | 2026-10-01 | The owner's documentation standard (version stamped in `CLAUDE.md`) is adopted in full, existing-codebase path | conventions | owner |
| D-036 | 2026-10-01 | ASCII: the standard's artifacts, and punctuation and messages in code, are ASCII; tokenizer characters, Unicode test vectors and site UI glyphs stay real Unicode | conventions | Q-5 |
| D-037 | 2026-10-01 | A journal entry ships in the same commit as the code it describes; tier 1 changes need none | conventions | owner |
| D-038 | 2026-10-01 | Recording date chain: `date_override`, then the title date (on by default, guarded), then `release_timestamp`, then upload time as `upload-approx`; refines D-006 | 14 | Q-4 |
| D-039 | 2026-10-01 | Full-scale real-data runs are the owner's (`TODO_human.md`); sessions run only small local smokes | conventions | Q-6 |
| D-040 | 2026-10-01 | `practice/` is not the final archive; an archive is relocatable and the real one is made by moving the folder, never by refetching | 7 | Q-7 |
| D-041 | 2026-10-01 | Translation is in scope as its own milestone: cross-language search, translated context on the site, translated subtitle files, supercut captions; supersedes the one-track-per-video non-goal of rev 3 | 20 | Q-8 |
| D-042 | 2026-10-01 | Translation directions for v1: Korean and Chinese speech to English, English speech to Korean; any-to-any is post v1 and must stay possible | 20 | Q-8 |
| D-043 | 2026-10-01 | The translation source is decided by spike S1, not by preference | 20 | Q-8 |
| D-044 | 2026-10-01 | Other-language speech missing from captions is recovered per moment: an audio range through the clip cache plus an external speech-recognition tool, validated by S2; no bulk audio download | 20 | Q-8 |
| D-045 | 2026-10-01 | Tag `v0.4.0` = M4 plus cookies plus the rev 12 fetch fix; it is the pre-adoption revert point | scope ladder | owner |
| D-046 | 2026-10-01 | Word slug = at most 40 chars of the cleaned word + `_` + 12 hex of SHA-1; `words.slug` is UNIQUE; a rule change is a schema migration that marks every word dirty, and export deletes word files whose slug no word owns | 14, 15 | defects D8, D9 |
| D-047 | 2026-10-01 | Export writes are gated on the `export_state` sha plus file existence (disk content re-read only under `--full`); state rows commit in batches, never before their files; stopword word files are not exported | 15 | defects D10 to D13 |
| D-048 | 2026-10-01 | A command handed to the owner in an `H-n` item is first run by the session on a scratch copy of the real database; refines D-039 | conventions | defect D8 |
| D-049 | 2026-11-10 | Release class: public, published under the owner's public account (AGPLv3 per D-014; the archive data and `practice/` stay local per D-040). The owner's ruling through the label map (public_release_standard D-012), not a session pick; recorded in `reeve.toml` as `release = "public"`, which a session edits only on the owner's ask | conventions | standard 2.17.1 upgrade, journal 0010 |
| D-050 | 2026-11-10 | Visit rule: a stream from a place counts as a visit; a stream from an airport layover is a transit visit, recorded and shown apart, outside every main count | 19 | owner ruling, `RESEARCH_travel_trackers.md` section 2 |
| D-051 | 2026-11-10 | Every place count is "x of y" against a pinned list file it names; the country count uses Natural Earth's countries (public domain, outlines, continent fields, Taiwan and Kosovo included); a separate achievement counts UN members, x of 193 | 19 | owner ruling, `RESEARCH_travel_trackers.md` sections 1 and 6 |
| D-052 | 2026-11-10 | Places taken from titles are suggestions only: the operator confirms them into `data/diary/places.toml` (single-flag titles may be confirmed in bulk); nothing from a title reaches the site unconfirmed | 19 | owner ruling; more than a third of the titles name a country, one in nine two or more |
| D-053 | 2026-12-12 | The browser test gate launches the system Chromium binary `/usr/lib/chromium/chromium` (Arch package, Chromium 159 on this date), not Playwright's downloaded build and not the `/usr/bin/chromium` launcher, which reads the owner's flags file; Playwright stays a dev dependency (D-018) at the version `uv.lock` pins (1.62.0) | 17 | owner ruling |
| D-054 | 2026-12-12 | The browser test gate runs the bench marker (`python -I`, path from `VODLORE_BENCH_MARKER`, default `tools/marker.py` of a `bench_kit` checkout beside this repo) before any browser starts and starts one only on exit 0; any other exit fails the gate with the exit code. Changed 2026-12-25: where the variable is not set and no bench_kit lies beside the repo, nothing is timed on that machine and the tests run. Changed 2026-12-29 (Q-10): exit 4, other projects only run checks, starts them too, and `make test` and `make test-browser` set the kit's own mark for others (`scripts/busy.py`) | 17 | owner ruling |
| D-055 | 2026-12-12 | The browser test gate reaches loopback only: Playwright's proxy is a socket bound on 127.0.0.1 that never listens, bypass `localhost,127.0.0.0/8,[::1]`; a test proves a TEST-NET-1 address fails with `net::ERR_PROXY_CONNECTION_FAILED` | 17 | a proxy that never listens needs no rule in a firewall |
| D-056 | 2026-12-12 | The browser test gate fails, never skips: a missing browser, a launch error or a refused marker is a failure with its reason | 17 | a gate that skips in silence was found in another project |
| D-057 | 2026-12-12 | Geo is files-canonical: `geo import` checks a file and copies it into `data/geo/<slug>/`; every `update`/`index` re-reads those files into the geo tables, a broken file keeps its trip's previous geo; `data/geo/` joins the backup matrix | 21, 7, 8 | the collection TOML pattern (section 8); a DB-only import would lose the operator's route files |
| D-058 | 2026-12-12 | Schema v4 adds `geo_pois` (a POI no video is tied to yet, keyed by its order since names repeat) and `collections.geo_sha1` (the trip's geo fingerprint); `geo_routes.geojson` holds a MultiLineString per trip and day | 21, 14 | v1 tables never written; `geo_anchors.video_id` is NOT NULL, a ferry splits a day, nearly a third of lake-2023's point names repeat |
| D-059 | 2026-12-12 | `map.html` vendors wayword's map stack (MapLibre GL 5.24.0, pmtiles.js 4.4.1, Protomaps basemaps 5.7.2, all BSD-3, plus fonts and sprites); no other page loads it, and D-018's dependency-free site holds for every other page | 21, 17 | owner ruling over a dependency-free SVG map and an SVG-then-MapLibre split |
| D-060 | 2026-12-12 | Basemap tiles: wayword's three corridors and globe base are copied as they are (2.3 GB, no download); a new trip's corridor is cut at zoom 12; tiles live in `data/tiles/` and the export hard-links them into `site/data/tiles/` | 21, 15 | owner ruling over a fresh zoom-13 cut and a globe-only map; wayword's zoom-13 corridors are 44 MB, 717 MB, 1.5 GB |
| D-061 | 2026-12-12 | Clip fetch shares the caption fetch's rate-limit policy: a refused clip is counted, `halt_after_consecutive_rate_limits` refusals in a row halt the run, and a run with any refused clip renders nothing and exits nonzero | 18 | defect D3, T-004, journal 0016; a cut with holes a rerun would fill is not worth its re-encode; owner accepted 2026-12-12 |
| D-062 | 2026-12-12 | A fetched or cached clip must last its window within 0.5 s (up to 1 s short where the window is clamped at the video's end); one that does not is renamed `<name>.rejected`, skipped, and fetched again on the next run | 18 | T-005, journal 0016; measured on loopback clips only, so a real YouTube clip may prove it tight (journal 0016 ledger); owner accepted 2026-12-12 |
| D-063 | 2026-12-12 | `routes.geojson` ships at the source files' precision (wayword's trips 1.6 to 2.6 MB before gzip); fewer decimals or simplified lines are decided at `map.html` (T-024) with the page's cost measured | 21, 15 | journal 0015 ledger; owner accepted 2026-12-12 |
| D-064 | 2026-12-12 | The M5 `/design` board is accepted for v1 as drawn: `map.html` (a trip's days as lines, moments that open a video at their time, a day list), the home page (stream calendar with fixed squares, trip weeks edged, a Trips panel that filters the list), the Words page (a language filter, an "On the route" SVG pane that loads no map stack); the house look (dark colours, 14 px system font) becomes the site's default look, operator config still overriding it (white-label); the UI/UX phase (O-7) takes all four items | 17, 21 | owner ruling on H-6; journal 0017 |
| D-065 | 2026-12-12 | One caption-file pick rule (`subs.pick_sub`) for fetch, ingest, the folder tools and every `index` run: `.srt` first, then the original language from info.json `language`, then an `-orig` track, json3 before vtt, then the name; a guess among several `-orig` tracks warns; `index` moves a row to the pick | 12 | defect D2, O-8, T-003, journal 0018; practice: an auto-dubbed English stream indexed from its German dub |
| D-066 | 2026-12-12 | A video's language is the base of the tag of the caption file the index reads (`ko-orig` -> `ko`; untagged -> none), derived where needed, never stored; `videos.json` gains `lang`, the Words page a Language filter (`l=`) and `search` a `--lang` with the same answer | 15, 17 | O-4, T-015, journal 0019; D-001 (files are the truth): a column would be a second copy of the file name |
| D-067 | 2026-12-12 | A split index shard keys a word by `slug[:2]` (`a_` for a one-char word), except that the `w_` words (no ASCII letter or digit) go by their first code point's 256-block (`w_c5`); `export.shard_names` and the page's `shardNames` compute it from the word, pinned by one shared fixture; the 1 MB split threshold is unchanged | 15, 16 | defect D14, T-018, journal 0020; a hash key would need SHA-1 in the page, which a plain-HTTP host does not offer (`crypto.subtle` is secure-context only) |
| D-068 | 2026-12-12 | A trip corridor is zoom-11 cells (route crossings and marker cells) plus one ring, written as `data/tiles/<slug>.region.geojson` for `pmtiles extract --region --maxzoom=12`; the export checks every marker against the region (or the PMTiles header bounds for a corridor cut elsewhere) and a zoom-12 floor before any write, and fails naming trip and places; tile files are hard-linked (copied across file systems) and tracked by inode, size and mtime, never hashed | 15, 21 | T-023, journal 0021, O-13; a bounding-box corridor was ruled out: wayword's are whole boxes (717 MB and 1.5 GB at zoom 13) for routes a few cells wide |
| D-069 | 2026-12-12 | wayword parity is a chain of one-cause steps (site, wayword's rule today, its filter, vodlore's reader, vodlore's tokenizer, the archive per video), so every word's difference is attributed exactly; a stale site, a tokenizer "other" or a same-file difference fails the report; `collection seed --wayword` keeps ids the archive lacks | 21 | T-026, journal 0022; a word-level diff without steps was ruled out: it cannot tell a tokenizer change from a different caption file |
| D-070 | 2026-12-12 | An exit-0 fetch answer with no playable format (an empty `formats` list, or storyboard images only: no format with a video or audio codec) and no caption file is a refused player request, never "no captions": the row is parked `error` without counting an attempt and the refusal counts toward the consecutive-refusal halt; an `availability` of `needs_auth`, `subscriber_only` or `premium_only` makes it `unavailable` | 12 | defect D15, T-029, journal 0023; dropping `--ignore-no-formats-error` was ruled out: it is there so a missing-format failure does not fail the whole call, captions included (the reason recorded in the tool fetch was copied from) |
| D-071 | 2026-12-12 | river-2025's street tiles are a new zoom-12 corridor cut from `https://build.protomaps.com/20261212.pmtiles` (basemap 4.15.2, OSM of 2026-12-12), not wayword's zoom-13 file, which ends too early; the other two trips keep wayword's cuts (basemap 4.14.9, OSM of 2026-03 to 2026-06), so trips may differ in map date and by one zoom level | 21 | O-13, H-8 handed to the session; 73.1 MB against wayword's 717 MB; the globe only and a per-trip allow-list were rejected (O-13) |
| D-072 | 2026-12-12 | An `H-n` the owner hands over is run by the session on the real archive, after a backup and after the same commands passed on a scratch copy; a run that goes to YouTube with the owner's cookies stays the owner's; refines D-039 and D-048 | conventions | the owner handed over H-7 and H-8, journal 0024; keeping every real run with the owner was ruled out: H-7 is six minutes of offline commands with a scripted backup, and the hand-over costs the owner a round trip |
| D-073 | 2026-12-12 | The session judges translation quality: the owner reads no Korean. It grades a systematic sample of lines against a bar written before grading (ok, minor, wrong, untranslated, added, garbage-in; usable at most 10% wrong + untranslated + added, no systematic error in names, negation or numbers) and keeps every grade in the spike folder; amends D-043's "the owner judges" | 20 | H-5 as written asked the owner to judge Korean; the owner ruled it out on 2026-12-12; a native reader was not available; the limit (one model grading another) is stated in the results |
| D-074 | 2026-12-12 | Korean speech is translated to English by the local model (`gemma4-vk` through ollama, under section 20's checklist); English to Korean has no source yet | 20 | spike S1 (`spikes/s1_translation_source/RESULTS.md`), O-1 narrowed; English to Korean failed rate (38 GPU days against 14) and completeness (3.4% lost) as run; YouTube's track was never measured |
| D-075 | 2026-12-12 | Caption files stay uncompressed in `data/subs/`, so D-001's "readable in place" holds. Revisit when free space on the archive's file system falls under 15 GB | 3 | journal 0026, O-10 resolved: 14 GB archive with every video asked, and room for it. Against it: the archive shares its disk with other data, which can take that room. Against gzip: every reader (index, supercut, the pick) changes, for about 5.7 GB saved (gzip shrinks every 20th caption file to 7.5%) |
| D-076 | 2026-12-12 | YouTube's auto-translated caption track is dropped as a translation source; English to Korean has only the local model left | 20 | H-5: the owner's retry, with a yt-dlp updated that day and the owner's cookies, got HTTP 429 on the first request (October: refused after 2). Against dropping: English to Korean then fits the 14-day GPU budget only with a faster local setup or a narrower scope (T-009) |
| D-077 | 2026-12-23 | The extra `-orig` tracks of auto-dubbed videos are fetched and their cost accepted; `--sub-langs .*-orig` stays | 12 | O-12: 6 of 1291 videos, about 59 extra requests in about 1300 (journal 0026), paid once per video. Against it: caption requests are what YouTube throttles (D-034), and a channel that dubs every stream would pay several requests per video; that would reopen it |
| D-078 | 2026-12-23 | `[site.colors]` in `vodlore.toml` replaces any colour token of the pages, in both themes or in one (`[site.colors.dark]`, `[site.colors.light]`); hex values only; an unknown name or a bad value stops the export before it writes. The export writes them as `theme.css`, loaded after `app.css` | 7, 17 | D-064 promised that config overrides the look, and no setting existed. Against it: one more file per page load, and a token renamed in `app.css` stops the export of an archive that sets it. Ruled out: colours in `meta.json` applied by script (the default colours would flash first), and generating `app.css` per archive (its bytes would differ per site) |
| D-079 | 2026-12-23 | The stream calendar counts seven-day weeks from January 1st (53 columns in every year) and shades a week by quarters of the archive's own weeks | 17 | Board (D-064): one square a week. On the practice archive three weeks in four are above 35 hours, so fixed steps paint one flat colour. Against it: the same shade means different hours on two archives (the tooltip has the hours), and a column is not a Monday-to-Sunday week. Ruled out: ISO weeks, whose first days belong to the year before, so a January stream would sit in the wrong row |
| D-080 | 2026-12-23 | The globe is one MapLibre globe (D-059's stack) with a satellite picture served from the archive's own host, slow turning, visited countries and the countries left. Satellite is allowed when it is self-hosted; D-004's zero third-party requests stands | 17, 19, 21 | owner's word. D-004 rejected satellite only because every known source was a third party. Against it: NASA's Blue Marble is sharp to about zoom 8, a region and not a street, and its size on disk is unmeasured (spike S4). Ruled out: WorldShift's globe (no streets, a second drawing engine), CesiumJS (heavier, made for 3D terrain), globe.gl (no street map) |
| D-081 | 2026-12-23 | A moment's link opens YouTube in a new tab, as before. A "Play here" button beside it opens the YouTube player in the page; nothing loads from YouTube before that press, and an operator's setting removes the button. Narrows D-004's "links not embeds" | 17 | owner's word. Against it: after the press the visitor's browser talks to Google, so the button has to say so. Ruled out: a player that is there from the start |
| D-082 | 2026-12-23 | Clips on the page, played from the archive's own host, exist as a setting that is off by default: the operator makes the clips and switches it on. A clip of a stream deleted from YouTube is never published. Narrows the "media never re-hosted" line | 17, 19 | owner's word. Against it: it re-hosts the streamer's footage, and disk is the operator's to pay |
| D-083 | 2026-12-23 | Not built: playing moments in mpv from the preview server, and richer supercuts (burned-in captions, map inset, day titles) | 17, 18 | owner's word. For it: both serve only the operator's own machine, never a visitor |
| D-084 | 2026-12-23 | The map page and its panels come before translation | 20, 21 | H-4, Q-1: the owner approved the plan that orders them so. Against it: translated text reaches the site later. For it: translation's design waits on spike S2 |
| D-085 | 2026-12-23 | `ngrams.json` is no longer written; the next export deletes an old copy. Replaces D-022 | 15 | Owner, with the plan of 2026-12-23. Its phrase counters took 2 GB of the 2.86 GB a full export needed (D17) and no page read the file. Ruled out: bounding the counters, work for a file without a reader. A page that wants phrase suggestions brings its own design |
| D-086 | 2026-12-23 | When only the caption download fails, `fetch` asks once more for the metadata alone, if the video has none yet; never on a bot check and never when the run halts. The row stays `error` | 12 | O-6: `yt-dlp` writes no info.json when the captions fail. Against it: one more request while YouTube is already refusing captions. Ruled out: metadata and captions as two calls for every video, which doubles the first load |
| D-087 | 2026-12-23 | The export writes `data/trips.json` for the home and Words pages; a video is placed on its day's line by GPS fixes, else by places tied to a second, else by time alone, and the file says which | 21 | No trip has GPS fixes, so `track.json` alone would draw nothing. Against it: a long stop shifts the words around it, which the page says. Ruled out: loading the 1.6 to 2.6 MB route files on those pages; placing in the browser, a second copy of the rules |
| D-088 | 2026-12-23 | Country outlines are Natural Earth 5.1.1 at 1:50 million, packaged in the repo (1.5 MB), made by `scripts/countries.py` from a pinned checksum | 21, 19 | Public domain, and the list section 19 already counts countries by. Ruled out: the 1:110 million file wayword ships, too coarse for a map of one trip; the 1:10 million one, 10 times the size for a backdrop |
| D-089 | 2026-12-23 | `routes.geojson` is thinned: a drawn line stays within about 5 m of the source line. Everything that measures uses the full line. Settles what D-063 left open | 21 | Nine times smaller on the wire (67 KB instead of 589 for the longest), and 5 m is under a pixel at the corridors' deepest zoom. Ruled out: fewer decimals alone, which keeps every vertex; 10 m, smaller by a third but visible close up |
| D-090 | 2026-12-23 | The map is a globe below zoom 8 and flat from there on, switched at once | 17 | Measured: the library's globe drawing sits 5, 10 and 20 px beside its own coordinates at zoom 9, 10 and 11 on the owner's GPU; flat is exact. Against it: a small jump at zoom 8. Ruled out: the library's own blend at zoom 10 to 12, inside the bad range |
| D-091 | 2026-12-23 | Superseded by D-108. Other-language moments are found by the caption word "foreign" standing alone, and recognized in 12 s cuts around it with the language found by the program, never forced | 20 | Spike S2: some 38,000 such marks in 1255 tracks. A minute at a time got one language per piece and lost the rest; a forced language invents text. Against it: the 12 s cuts were chosen after the first result, so T-034 repeats them on fresh pieces. Ruled out: misheard words, which stand in English sentences the caption already has |
| D-092 | 2026-12-23 | Supercut captions in a chosen language leave the translation milestone; narrows D-041 | 20 | The owner ruled richer supercuts out (D-083). A translated subtitle file stays, and an editor can load it beside a supercut's `.edl` |
| D-093 | 2026-12-23 | Translated tracks are `data/translated/<id>.<lang>.srt`, recovered moments `data/heard/<id>.json`, with tables, search flag and export folder of their own | 20 | O-9. Derived text must never reach the original word index (principle 1) or the pick rule (D-065). Against it: a second, smaller index to keep. Ruled out: one index with a "translated" flag, where one forgotten filter turns a translation into something said |
| D-094 | 2026-12-23 | English is translated to Korean only for collections named in `[translate]`; the list starts empty | 20 | 28 GPU days for the whole archive against 12 hours for a trip. Against it: a Korean viewer finds little at first. Ruled out: the newest streams first, which never ends |
| D-095 | 2026-12-23 | Corrects the reason of D-090: the globe's drawing is off only where the browser draws on the processor (5.5, 11.5 and 22.5 px at zoom 9, 10 and 11); on a graphics card it is exact. The rule stays, flat from zoom 8 | 17 | Spike S4, `offset.py`. D-090 blamed the owner's card, which a test browser without a window never used. For keeping it: visitors without a card. Against it: a small jump for everybody else |
| D-096 | 2026-12-23 | The satellite picture is NASA's Blue Marble of July 2004, zoom 0 to 6 from the 500 m edition, WebP, about 40 MB, served by the archive; the page names NASA as the source | 17 | Spike S4: NASA allows it with the source named; zoom 5 is soft from 6.5 on, and the street maps start at 7. Ruled out: zoom 7, another 90 MB under the street maps; sharper commercial pictures, whose terms or hosts break D-004 |
| D-097 | 2026-12-23 | The globe is a view of the map page (Trips or Countries, Map or Satellite), not a page of its own; it turns only while the computer keeps 30 frames a second | 17, 19 | One library, one set of clicks and links. Against it: the page grows. Ruled out: a separate page with a second copy of the map code; turning always, which a computer without a card shows at 20 frames a second |
| D-098 | 2026-12-23 | "Play here" opens one player per page, from `youtube-nocookie.com`, and says that YouTube sees the visit | 17 | Carries out D-081. Ruled out: a frame in every row, each a connection to Google; YouTube's script interface, third-party code on the page |
| D-099 | 2026-12-23 | No chapter page and no admin page. Matching chapters show in the title filter with their times; commands write the TOML files | 8, 17 | 24,000 different chapter names make a list of everything. A page that writes files needs a writing server. Against it: choosing by eye is easier than by command; `places suggest` prints the titles for that |
| D-100 | 2026-12-23 | Own clips exist only for confirmed moments, 720p, at most 60 s | 17, 19 | Carries out D-082. 100 moments of 20 s are 0.6 GB; a clip per search result would be terabytes |
| D-101 | 2026-12-23 | The four drawn pages are built as drawn: countries on the satellite globe, stats, chapter hits with "Play here", moments | 17, 19 | Owner. Against it: five tabs instead of three |
| D-102 | 2026-12-23 | Achievements start with countries (10, 25, 50, 100), continents and the 193 UN members, nothing smaller (O-11) | 19 | Owner. Titles seldom name a state or prefecture, so nearly every such visit would be confirmed by hand |
| D-103 | 2026-12-23 | A standing panel of seven seats reads each new system before its code, after `PANEL.md` v0.2. The streamer's seat speaks first; its objection stops an item when it rests on a checked quote. What all seats agree on is built, a split stops for the owner | 22 | Owner. Against it: the session writes the streamer's reading and can be wrong about a real person, so only words really said carry that weight. Ruled out: all seats equal (a fan's wish would weigh as much as the wish to be forgotten); the real streamer rules (only the owner can ask them, and everything would wait) |
| D-104 | 2026-12-23 | A video gone from the channel leaves the site at the next export: title, words, places, moments, clips. The archive keeps it, and `[site] keep_removed = true` brings it back. Supersedes "entries and contexts stay, links dead" (rev 2, section 15) | 11, 15, 19 | Owner. A streamer deletes a stream for a reason, and it can be somebody's safety. Against it: a stream taken down for a copyright claim goes too |
| D-105 | 2026-12-23 | The streamer of the practice archive is named in no text that can become public; examples say "the streamer" and use made-up trips. When the owner says so, vodlore goes public as a fresh repo beside this one (`vodlore_public`), one filtered first commit, and this repo stays private | scope ladder | Owner; the shape is public_release_standard D-065, as auditer did it. The name is in two old commit messages and trip names are in 18 files. Against it: two repos to keep in step, and the public history does not show how the tool came to be |
| D-106 | 2026-12-23 | A stretch of a stream and single words can be taken out: `cut` per video and `blocked_words` in `overrides.toml`, applied where captions become tokens, so search, pages, clips and supercuts agree. The caption file stays as it is | 8, 14, 22 | Round 1: 18 streams have somebody ask for no clips of a minute, and only whole streams could be hidden. Against it: a cut is found by hand, `takeout suggest` finds only what was said aloud |
| D-107 | 2026-12-23 | Routes, day markers and places of a stream appear on the site 14 days after its date, `[site] place_delay_days`, 0 for at once | 15, 21, 22 | Round 1, safety: a fresh route says where somebody is. Against it: a viewer who follows a trip sees its map late. The title still names the city at once, as YouTube does |
| D-108 | 2026-12-23 | Outbursts in another language are not recovered: no `vodlore hear`, no `data/heard/` | 20 | S2, second run: 3 of 9 fresh marked minutes held such speech, 6 were asked; the rule "fail means dropped" was written before the run and approved. Against it: where there is speech the cuts get it, so a moment somebody already knows could still be read by hand with `vid2text`. Ruled out: a third method chosen after seeing the second fail |
| D-109 | 2026-12-24 | A trip's page counts its challenges, failed ones too ("4 of 6, one failed, one not finished"); `[features] count_failed = false` takes the number of failures off every page. A failed one that was written down stays in the list either way | 19 | owner's word, H-14. Settles the split of round 2. Against it: by default the numbers add up a streamer's failures |
| D-110 | 2026-12-24 | The player opens small; a button in it makes it 720 pixels wide over the page, for this one moment, and nothing is remembered | 17 | Owner, H-13. Against it: whoever always wants it big presses the button every time. Ruled out: a page that makes room for it, because then every table moves |
| D-111 | 2026-12-24 | Settings are chosen in a setup wizard, `vodlore setup`: a page in the browser of the operator's own computer, short, skippable, run again at any time. It writes `vodlore.toml` and `overrides.toml` and nothing else | 9, 23 | Owner. Narrows D-099: sorting videos and places stays with commands, and `vodlore serve` stays read-only; only this one command opens a page that writes. Against it: more work than questions in a terminal, and a page that writes files needs protection of its own. Ruled out: a terminal wizard, where a streamer sees neither a colour nor a choice |
| D-112 | 2026-12-24 | What a trip's page can not count stands in one file, `data/diary/trips.toml`: `[[challenge]]` and `[[words]]` | 19 | Drawing A is accepted (H-14). Two files of a few lines each would be one more to look for. Against it: the draft of section 19 named `challenges.toml` |
| D-113 | 2026-12-24 | The panel gets seats built from real streamers' public words, chosen by the operator. Names, quotes and links stay in the archive, a quote is checked against its video or page, and the operator reads the panel on one page. Against it: a guess with a real name on it is easily taken for that person's opinion, so every guess is marked at the guess | 22 | Owner, who chose the four people. Ruled out: seats invented by the session, which is what the panel had |
| D-114 | 2026-12-24 | "Random moment" passes by chapters that name a stalker, a creep, harassment, an assault, a threat or a break-in; `[site] never_random` replaces the words. They stay on the site and in the search, because hiding an hour is the streamer's choice. Against it: a list of English words misses cases and hits harmless ones | 17, 22 | Round 4 of the panel. Ruled out: taking such chapters off the site, because a recording can be wanted later |
| D-115 | 2026-12-24 | `vodlore serve` answers this computer only; `--lan` opens it to the network. It is a preview, and the site in it can hold places and routes that are not public yet. Against it: a look from the phone needs the word | 17 | Session, approved with the plan. Ruled out: a login, because this is a preview and not a host |
| D-116 | 2026-12-24 | `tomlkit` writes the operator's settings; MIT, no dependencies of its own, packaged in Arch | 23 | Spike S5. Python only reads TOML, and a writer of our own would have to know every way to write a value. Against it: a second build-side dependency (D-018), and one that says nothing when it changes more than asked, so the app compares before it writes |
| D-117 | 2026-12-24 | The Words page finds a sentence from the moments of its rarest word, which the site holds already; each moment carries at least 3 words and 0.75 s on each side, and says which one it is when its word stands there twice | 15, 16 | Spike S6. Opening streams found 1 of 2 and stopped at 200. Against it: the word files grow by 4.7 %, a sentence of five words or more may open the streams where four of them fit, and one of only very common words is still looked for stream by stream, newest first, some at a time |
| D-118 | 2026-12-24 | The export writes each page's name, one sentence and an icon in the accent colour into its HTML head; the picture of a shared link is the operator's own, by its public address in `[site] preview` | 17 | Plan of 2026-12-24, row 5: a chat program runs no JavaScript and showed only "Archive". Against it: the pages are no plain copies of the shell any more, and the sentences are English |
| D-119 | 2026-12-24 | The site shows YouTube's own small picture (320 x 180) of each video. `vodlore pictures` and `update` download it once, without cookies, and stop when YouTube refuses; `picture = false` in overrides.toml takes one off, and it leaves with its video | 9, 15 | Operator, 2026-12-24: yes to small pictures. Against it: a picture can show a face or a door and no program checks that; one more thing asked of YouTube, once per video |
| D-120 | 2026-12-24 | A title date may stand in brackets, name its month in English and be followed by a part number; `1/8/2024` is not read; "since" is only said when nine videos in ten have a day | 14 | Three test archives, journal 0072. Against it: a wider pattern can take a date that is not the stream's; only the start and end count, and never one after the upload |
| D-121 | 2026-12-24 | A press on a day of a trip shows its chapters on the trip's page. The page opens on the first day, never on the last; a day's address is its date; chapters that never come up by chance (D-114) are not shown there | 17 | Round 6 and the owner's yes to the drawing (option 1). Against it: chapter names are uneven, and a day without them says only its title; the list of streams is one press further away |
| D-122 | 2026-12-24 | "Said most" on the Words page: of the words outside the stopword list, those that at least 5 % and under half of the streams say; under 20 streams there are no limits. The example sentence is the one said in most of the newest 40 streams. `[site] not_said_most` keeps words out of both | 15, 17 | The 120 most common words were "I'm, thank, know, don't" in every archive. Tried on four archives in two languages. Against it: a subject that comes up in most streams counts as a small word, and a companion's first name can be among the 24 until the operator takes it out |
| D-123 | 2026-12-25 | Nights, stays, private places and the minutes about a hotel are protected by default: hidden zones on the map, a stay counts as one and waits as a whole, risky minutes of a new stream wait together with random ones. Each can be switched off, and wizard, export and `status` advise strongly against it. Extends D-107 | 15, 21 | owner's word, 2026-12-25; not enforced. Ruled out: a fixed cut of 1 km with true kilometres (H-18, option 1), which the CCS 2022 attack undoes; holding a new stream back as a whole, because fans come for the newest one. Against it: lines have gaps, days at one place appear late, and YouTube's own transcript stays open to everybody |
| D-124 | 2026-12-25 | Three roles: fan, admin, helper. A helper's change travels as a file and applies only after the admin's click; no accounts, no server. Replaces "teams are non-goals" and "no community editing" | 2, 19, 24 | Owner, 2026-12-25. Ruled out: an inbox with invitation links now, because it is the first thing on the internet that can be attacked. Against it: the file is sent by hand and nothing appears until somebody looked |
| D-125 | 2026-12-25 | The tool stays under the AGPL, version 3 or later. A website made with it carries no conditions and needs no notice of the tool (an additional permission under section 7); the map page's libraries keep their own notices, which every export now carries | 2, 15 | Owner, 2026-12-25. Without it every streamer's site would have to offer the source and so name the tool, against D-003. Modelled on the Software Freedom Conservancy's draft for web template output. Against it: somebody can take the look of a site and give nothing back. Built 2026-12-25: `LICENSE-EXCEPTION`, `site/vendor/LICENSES.txt` |
| D-126 | 2026-12-25 | Streams without captions get words by speech recognition on the operator's computer, after trial S7: sound only, without cookies, one stream at a time, deleted after use. Narrows D-008 and D-044 | 25 | owner's word, 2026-12-25, with their own `vid2text`. 29 % of the hours can not be searched. Against it: weeks of a graphics card, hundreds of GB of downloads, and words a machine heard wrong stand beside YouTube's |
| D-127 | 2026-12-25 | Data of the streaming platforms is optional, off by default and never live. Twitch clips may become proposals for moments when their minute is also in the published video. Kick: nothing to take, its official interface has no past videos, clips or captions | 19 | owner's word, 2026-12-25. A clip is made live and can show what was cut out later. Against it: the cut also shifts the time, so a clip has to be matched first (T-080), and a key from the streamer is needed |
| D-128 | 2026-12-25 | The browser tests carry axe-core 4.14.1 (`tests/vendor/axe.min.js`, MPL-2.0, 640 KB, unchanged, its sha512 checked against the registry's). It is never on a site or in the package | 17 | An accessibility rule somebody has to remember is broken by the next page. Ruled out: a wrapper package from PyPI (one more maintainer for the same file), a download at test time (tests without a network). Against it: a checker finds about half of what a blind person would, so no finding is not the same as good |
| D-129 | 2026-12-25 | The five drawings are built as drawn: the admin's desk, subtitles beside the video, the map drawn by hand, the helper's suggestion, the fan's list. What a hand changes lies in files of its own (`data/fixes/`, `by-hand.geojson`, `by-hand.toml`, `data/private.toml`), each change can be taken back byte for byte, and nothing is on the site before a press | 24 | owner's word, 2026-12-25, all five. Ruled out: editing caption and route files in place (D-001; the next fetch or import would eat the work), corrections in the database (lost with it, and no text editor can mend them), exporting after each change (half a minute of waiting for each word) |
| D-130 | 2026-12-25 | The desk steers YouTube's player with the messages of YouTube's own script, without loading that script; a player that does not answer is started again at the line | 24 | A page that writes files runs no code from outside. Against it: the messages are not documented, so they may stop working; then the lines still play, without pause and speed. Ruled out: loading `iframe_api` (code from outside beside the key of the door), the sound of the stream on the disk (D-008) |
| D-131 | 2026-12-25 | A helper's file is refused whole when one field is not as the site writes it. A change that would show what is hidden can only be refused, and the desk tells the admin not to say why. A place the site shows already may be renamed where it stands | 24 | The file comes from a stranger, and a tool that repairs strangers' files has to guess. Ruled out: refusing every place within a zone (30 % of all places lie within 1 km of a night, D-123), leaving the refusal without a reason (the admin would try again by hand) |
| D-132 | 2026-12-25 | A fan's list travels in its link as YouTube ids, seconds and lengths; the names come from the site. The list lives in the browser, on by default | 24 | No server, no account. Ruled out: names in the link (anybody could make the streamer's own site say anything), numbers of this archive instead of YouTube ids (shorter, but a saved list would mean nothing elsewhere) |
| D-133 | 2026-12-25 | `vodlore listen`: heard words lie in `data/heard/`, apart from the captions, and where the file lies is the only mark of a heard stream. Captions of YouTube's win whenever they come; the site says "heard by a program". No cookies, whatever the settings say | 25 | owner's word, 2026-12-25; the rest waits for their yes to the numbers. Ruled out: `data/subs/`, where an `.srt` counts as written by hand and would beat YouTube's own (D-065); a column in the database for it, which could disagree with the file. Against it: a heard word that is wrong stands beside captions, only a small note tells them apart |
| D-134 | 2026-12-25 | (its password is gone since D-213) The streamer's team gets the finished site behind a password, never the archive's folder | 2, 15 | owner's word, 2026-12-25. The videos are public, the folder is not: it holds cookies and the exact nights that the site hides (D-123). Against it: they can look and not change anything |
| D-135 | 2026-12-25 | The site speaks English and Korean first, one file of texts per language, the browser's language with a switch. The operator's own pages stay English | 17 | owner's word, 2026-12-25. Against it: nobody here reads Korean, so the team has to correct it once |
| D-136 | 2026-12-25 | The public copy is a fresh repo with the code, the tests, the manuals and a cleaned design record; the journal and this history stay private. A script copies it by a fixed list and refuses a list of private words that lies outside both repos | 2 | Owner, 2026-12-25; D-105. Ruled out: the journal cleaned by hand (82 entries, each about one real archive). Against it: a stranger who carries it on sees the reasons only in the decisions |
| D-137 | 2026-12-25 | The desk sorts streams: it writes `data/collections/`, `data/overrides.toml` and `data/diary/moments.toml` as a person would. Chapters corrected by hand are a whole list in `data/chapters/<id>.toml` that stands in the place of YouTube's. A stream put into a trip gets its day the way the trip counts so far, and no other day gets another number | 24 | Row T-073. Ruled out: a layer of single chapter corrections, because a renamed and moved chapter has nothing left to be known by; a button that numbers a trip anew, because its route is told by day. Against it: when YouTube's chapters change later, the list by hand still wins |
| D-138 | 2026-12-25 | Moments are proposed from the streams in which it gets loud most often: the chapter with the most unusual name, at its loudest minute, one of each stream, ten at a time, after a press. The answer to a helper names what was taken; what was not is a number | 24 | Rows T-079, T-089. Read by the session, 17 of the first 30 proposals of the practice archive are worth keeping. The first rule, unusual names alone, proposed museums. Against it: the loud words are English and Korean ones, and YouTube's marks; naming what was refused would help the helper, and it would tell where a night is hidden |
| D-139 | 2026-12-25 | A saved list becomes one video in its order (`super --list`), without what the site hides. A feed of new streams holds title, date and link only, and only with `[site] address`; the first page names streams of the same day in other years | 24 | Rows T-077, T-078. The list is a stranger's file and read like a helper's. Ruled out: words or moments in the feed, a reader keeps what the site later takes away. Against it: the operator can not put a hidden minute into a video by a list, only by a word search |
| D-140 | 2026-12-25 | English stays in the scripts and pages and is the key; another language is one file of `{English: its words}`. A test reads every text out of the code and fails on a missing, a left-over or an untranslated one; a browser test shows every page in a made-up language and fails on a text that nobody can translate | 17 | Narrows D-135. Ruled out: short names as keys with a file for English too: every text would then be read in two places, and the pages would show nothing without their file. Against it: whoever changes an English sentence has to change its key in the other file; the test names it |
| D-141 | 2026-12-25 | A viewer's clip is placed by its words, not by its clock: 30 % of its runs of three words and at least five of them agree on one shift, on the first of three days that does. `vodlore twitch` runs only when it is called; its places are proposals, and the viewers' name for a clip is never offered as the moment's | 24 | S8; narrows D-127: no key is needed, the list is public. Ruled out: comparing the sound itself, which needs the sound of every stream. Against it: a clip without talk is never found, and Twitch may close the list any day |
| D-142 | 2026-12-26 | The sound of a heard stream stays on the operator's computer until its words are checked on the desk, at most 5 GB of all together, never on the site. Changes "deleted after use" of D-126 | 25 | owner's word, 2026-12-26: both, a press on "Checked" and the newest 5 GB when it is forgotten. Against it: a stream that is not checked in time has to be loaded again, and minutes cut from the site are still in the sound on that computer. Ruled out: keeping the video, 30 times as large; only on request, each check would begin with a wait |
| D-143 | 2026-12-26 | A counter counts every mention, or only what a person confirms; a new one is off the site until it is switched on. Counters lie in `data/diary/counters.toml` with every answer, and the desk makes them; challenges get a form there too, and helpers can send both | 19, 24 | Owner, 2026-12-26: anything a team wants to count. Two kinds, because in the practice archive a word falls 65 times as often as somebody says that it happened. Ruled out: counting from sentences like "I petted", which finds jokes and old stories; a time of day, which no upload has. Against it: a confirmed counter is work, a press for each place |
| D-144 | 2026-12-28 | One page tells one year (`year.html?y=`), and "Show it" turns it into a full-screen show for a stream, one thing at a time. It counts with what counts for trips and for Stats, shows only moments and words that a person chose, and never compares a year with the one before. No tab: the first line of the first page leads to it, and Stats | 17, 19, 24 | Owner, 2026-12-28. Ruled out: a collection that holds all streams of a year, which makes 272 bars and no months; a video first, which needs the chosen moments anyway and can not be corrected. Against it: the show is a second way to draw the same numbers, and it has to be tested as one |
| D-145 | 2026-12-28 | Before vodlore is public, the public copy stands where only chosen people can read it. `LICENSE-EXCEPTION` stands as it is. From the first push on the copy gets commits on top (D-156: it is renewed once, before that day); their messages are read by strangers | 2 | Owner, 2026-12-28. Ruled out: this repo with its history, which names the streamer and cannot be taken back once cloned. Against it: they see no history, and links to the public pages are dead until then |
| D-146 | 2026-12-28 | A map that a fan made on Google My Maps can become a trip: its pins name a stream and a second. `geo import` takes the link (one download with `curl` from google.com, on request only) or the file. Pins in mainland China are moved back by the known shift of Chinese maps. A pin where somebody slept is hidden like a night of a route, and doubt hides. The way between pins is dashed and has no kilometres. The site says "marked by a fan", a name only when that person wants it | 21 | Owner, 2026-12-28 (dashed lines; "marked by a fan"; one command now, moderators later). Ruled out: pins only, because the order is lost; a link to the map, because it shows the hotels. Against it: a bed that was pinned once, under a name that does not say so, shows until a person marks it |
| D-147 | 2026-12-28 | `[[site.links]]`: links of the operator behind the tabs of the site, a title and an address (a path inside the site or `https://`). None by default, and then the menu keeps its bytes | 17 | an open game alternatives catalogue, 2026-12-28, for a page that lies beside an archive. Ruled out: naming that page in the program. Against it: the menu is full on a phone |
| D-148 | 2026-12-28 | A tab "Years" on every page, for an archive with a dated stream; D-144 had none on purpose. It is called "Years" and not by a number, because a name that changes at New Year needs the day of the export, and the same data has to give the same bytes | 17 | The page was hard to find on the day it was uploaded. Against it: seven tabs, which on a phone of 360 pixels are two lines |
| D-149 | 2026-12-28 | `[site] made_by = "NAME"` writes "Unofficial, made by a fan. Should something go away? Tell NAME." at the bottom of every page, in the language of the page. Without it there is no line; `footer` stays the operator's own text above it | 17 | Owner, 2026-12-28, before showing the site to people who do not know it. Ruled out: `footer` alone, which stands in one language. Against it: everybody knows whom to write to |
| D-150 | 2026-12-28 | A picture that a page shows over the whole screen is asked for in 1280 x 720, too (`maxresdefault`, `data/pictures/large/`): of each chosen moment, the longest stream of a month and of a trip, the longest of a year, and one for each country that was new. No other video. The rules of D-119 hold for both sizes: once, no cookies, stop at a refusal, `picture = false` takes both away. A country that still waits (D-107) asks for none, because a large picture would tell of it | 9, 17 | Owner, 2026-12-28, with the drawings of the show. Ruled out: large ones for every video (2,800 of them, about 400 MB). Against it: 191 more files, 25 MB, and a face in 1280 pixels |
| D-151 | 2026-12-28 | A card of the show that tells of a month, a trip or the new countries is a picture, or a map, over the whole screen, with the words on it (section 17) | 17 | Owner, 2026-12-28, accepted the drawings of T-102. Ruled out: a card for each new country (14 more cards), and a picture that moves slowly, which costs a weak computer its frames. Against it: a face can be cut on a tall phone, because nobody knows where it is in a picture |
| D-152 | 2026-12-28 | The page of a year begins with its best moments, and its months are cards of one height (section 17). Changes the order of D-144 and its picture for each week | 17 | Owner, 2026-12-28, accepted the drawings of T-102. The moments began after 900 pixels, and two months without one left holes. Ruled out: months without moments left out, because a year has twelve. Against it: four of five pictures of a week are gone; the show and the list of streams have them |
| D-153 | 2026-12-28 | The first page says what the site is and has one field for titles and for what was said. The year is a picture there, the calendar stands beside the list (section 17). Changes the place of the calendar of D-079 | 17 | Owner, 2026-12-28, accepted the drawings of T-102. A visitor saw a calendar and a list; nothing said that every word can be searched, and that search was a tab further. Ruled out: results of the words on the first page itself, a second Words page to keep; a number for a sentence, up to 4 MB for one key press. Against it: the first stream begins lower than before, on a desktop at the lower edge of the first screen |
| D-154 | 2026-12-28 | A year is saved as one picture to post, made by the browser, and a moment is copied as title and link (section 17) | 17 | Owner, 2026-12-28, chose both and accepted the drawing. The site stands behind a login; a picture and a link go where people talk. Ruled out: a picture made by the export, one more file for each year and language; sharing buttons of other sites (D-004). Against it: what is posted cannot be taken back, so it holds less than the page does |
| D-155 | 2026-12-28 | A game on the site: which country is this? Ten pictures a day, the same for everybody (section 17). Changed by D-197: who draws them, and how one answers | 17 | Owner, 2026-12-28, chose it and accepted the drawing. It gives somebody who does not know the streamer something to do, and people in a chat something to compare. Ruled out: a table of the best, which needs a server and names; a question written by hand each day. Against it: the ten change when the site is exported in the middle of a day, and a photo may show a sign with the name of the place |
| D-156 | 2026-12-28 | The public copy is searched for the names of private projects and for the names in the archive, too, and so are the files that are written there by hand. Its three commits are rewritten once, before a stranger has them, and it goes to GitHub as a private repo first. Changes D-145, "never renewed" | 2 | Owner, 2026-12-28: the privacy checks first, then private, then public; the name out of the history, too. The name of a private project stood in this ledger, and the list of private words knew no project and no new trip. Ruled out: a new commit on top, which leaves the name readable below it; a longer list, which nobody keeps. Against it: who cloned the copy clones it again, and everybody invited to a private repo of a personal GitHub account can write to it |
| D-157 | 2026-12-28 | The public copy is searched for the title and the YouTube id of every stream in the archive, too. Examples in code, tests and papers are made up, and a count of the real archive is written round where the exact one proves nothing more. The README of the copy has a logo; a generated site does not (D-003) | 2 | Owner, 2026-12-28, after the reading: two titles of real streams stood in tests and in the manual, and one title typed into YouTube finds the channel. Ruled out: searching for the names of places, which are ordinary words too often. Against it: a title of fewer than four words is not searched for, and a reader of the numbers has to take some of them on trust |
| D-158 | 2026-12-28 | A page asks for at most six data files at a time and waits when the server says 429, with one line that says so; 503 with `Retry-After` is a closed site | 17 | Owner, 2026-12-28: a queue, and a page that goes on by itself. Ruled out: a queue on the server, which would hold a connection for each person who waits; a place in the queue as a number, which nobody can know without a program on the server. Against it: a page with many small files loads them in more rounds, and a server that answers 429 for another reason makes visitors wait who could be told |
| D-159 | 2026-12-29 | "First" is said only when a person has checked every stream before it. Checks are lines in `data/checks/<point>.toml`: stream, day, who, what was true; a check whose stream changed since does not count (section 26) | 19, 26 | Readers, 2026-12-28: first visits are wrong. Owner, 2026-12-29: a checklist for each stream. Ruled out: "first" among the known streams with a note beside it, which nobody reads; a country from a flag in the title as a check, because no person saw it. Against it: until the oldest streams are checked, the site loses its nicest sentence |
| D-160 | 2026-12-29 | Where the streamer was is proposed as stays, from when to when, and a person confirms a stay. The local model reads for it and never writes a visit (section 26) | 26, 20 | Owner, 2026-12-29: the local model shall read what was said and find out what happened; spike S9: 7 mistakes in 59 against 32 of a word count. Ruled out: one stream after the other, thousands of looks; words alone, which took a long time at home for another country; the model's answer as a visit when it is sure, because one in forty would stand on the globe unseen. Against it: a day trip over a border is easily swallowed by the stay around it |
| D-161 | 2026-12-29 | Suggestions may be sent with a Discord login to a small program on the owner's server; what a moderator sends counts without waiting, everybody else's waits for the team. Changes D-124 ("no accounts, no server") and D-004 (no sign-ins) for this one part; the site itself stays files (section 27) | 27, 24, 2 | Owner, 2026-12-29: people should add suggestions easily, with accounts against bots; Discord is enough, no bot; moderators count at once, with undo. Spike S10. Ruled out: YouTube accounts, 100 users for an app that Google has not verified; Kick, which says nothing about an account's age; Twitch now (T-120); a ready-made forum or feedback board, which knows nothing of a second in a stream; names and passwords of our own. Against it: the first thing of this project that strangers can reach, and people without Discord are left with the file |
| D-162 | 2026-12-29 | Minutes about hotels have a wait of their own, `[site] hold_days` (14), and it holds although `place_delay_days = 0` shows countries, places and moments at once. Changes D-107 and D-123, where one number held both | 15, 21 | Owner, 2026-12-29: whoever streams the whole day is found anyway, so 14 days without a country are for nothing; hotels and beds stay hidden. The default for a new archive stays 14 for both, because not everybody streams that way. Ruled out: `place_delay_days = 0` as it was, which showed tonight's hotel as well. Against it: the map is live now, and a random minute that waits can hide a moment for two weeks |
| D-163 | 2026-12-29 | The streamer's own count of countries stands above the number that was found, with the second in which it was said, and so does the goal: `data/diary/goal.toml`, `[[goal]]` and `[[own]]` | 19 | Owner: both numbers; the gap shows what is missing in the archive. Ruled out: the found number alone, which was far too low and is what people complained about; the own count alone, which nobody could check. Against it: two numbers need a sentence each |
| D-164 | 2026-12-29 | The towns of a stream are proposed from titles and chapters inside its known country, confirmed on "Where", and kept in `data/diary/towns.toml`. The list is GeoNames, packaged (section 28) | 28, 26 | Owner: which towns were visited; spike S11. Ruled out: towns out of what is said, 64 % right; asking a service on the net for each name (D-004, and it would learn where the streamer was); a point finer than the town. Against it: 3.4 MB more in the package |
| D-165 | 2026-12-29 | Ideas for places live on the owner's server and nowhere else first; the archive keeps a copy. A member's idea shows at once, two reports hide it, a new account waits. Changes D-009 for ideas alone (section 28) | 28, 27, 9 | Owner: visible to everybody, always, since the Discord shows them already. Ruled out: ideas in the archive alone, which show up a day later; uploads; a field for a date. Against it: a program that has to run, and words of strangers on the site before anybody read them |
| D-166 | 2026-12-29 | The team is a list of people that the owner names one by one on the desk, not a role on the Discord server. Changes D-161 | 28, 27 | Whoever runs an archive may have no rights on that server, so nobody asks it for a role. Against it: a moderator who leaves has to be taken off by hand |
| D-167 | 2026-12-29 | Everything that people send, a place as well as a challenge, is seen by nobody else before somebody of the team said yes. A report tells the team and hides nothing. Changes D-165 | 28, 27 | Owner: nobody shall read a dare that the streamer would never take. Ruled out: only challenges wait, since a dare fits into the text of a place; shown with "not looked at yet", since it is read all the same. Against it: an idea shows up hours later, and somebody has to look every day |
| D-168 | 2026-12-29 | The clear stays of a year are confirmed on one sheet with one press; each row is a change of its own, with its own Undo (section 26) | 26 | Owner: one sheet; a year is about 60 rows. Against it: a mistake in a long list is easier to miss |
| D-169 | 2026-12-29 | A country can stand on a list "not going there": it is not among those that are left, takes no ideas, and its lines are not in "Wishes" (section 28) | 28 | Owner: some countries are out of the question. The list is short and written by a person; the site does not say why |
| D-170 | 2026-12-29 | A mistake in `data/overrides.toml` stops the export; every other command goes on with what was known before. A counter has another id on the site than in the archive, a sum with a random value that stays in the database (section 15) | 15, 21 | Owner: the export stops. The file says what the site must not show, and nobody knows what a broken one says. Against it: a nightly `update` publishes nothing until somebody reads its message |
| D-171 | 2026-12-29 | Everything an archive writes is for its owner alone (umask 077), only `site/` and files asked for by name are made as usual; `connect` closes an archive from before. `data/private.toml`, `data/desk.json` and `data/suggestions/` are in `.gitignore`, and `update` warns when git holds one. The browser gets the desk's address in a file, and the desk takes its port of `::1` too (sections 7, 23) | 7, 23 | The database holds every place the site hides. Ruled out: rights for each file by hand, which the next new file forgets; a key for one use, which another user could take first. Against it: two people who share an archive by a group of the system have to open it again |
| D-172 | 2026-12-29 | Each place, town and chosen moment on the site gets a frame of its own second, cut out of the sheets that YouTube keeps for its seek bar: one request for each sheet, no cookies, the copy in `data/pictures/at/`. Of 90 seconds from the fourth minute on the frame with the most detail is taken. The page falls back to the picture of the stream | 9, 28 | Owner, 2026-12-29: a picture of that very second. Ruled out: a clip of each place, which downloads video; a model that looks at the frames, for a third of wrong ones. Against it: 20 of 30 show the place, so one in three does not |
| D-173 | 2026-12-29 | The page of a country is `country.html?c=XX` with a data file of its own for each of the 237 countries, visited or not. Its map is drawn from the outlines of the globe, as lines. Places are sorted by their name and corrected by their name (`data/diary/sights.toml`), never confirmed one by one | 28 | Owner, 2026-12-29: one country with its towns, its places and what to see next, each linked to its second in the stream, with a picture. Ruled out: a page file for each country, 237 copies of one page; the map library, 270 KB more for one outline; a list of sights from Wikidata, which wants contact data, or GeoNames, which knew a handful of places in some 80 streams. Against it: a place stands under a town because it was named after it, and that can be wrong |
| D-174 | 2026-12-29 | On the globe and on the map of a year the mouse gets a tooltip and a press opens the page of the country. A finger, which can not hover, gets the text first and the link in it. The map of a year zooms by buttons, dragging and two fingers, never by the wheel | 28 | Owner, 2026-12-29: zoom, and a tooltip on each country, which a visitor had asked for on the page of the year. Ruled out: the card on every press, as before, since the page of the country says all of it and more; the wheel, which would hold a visitor who only scrolls past the map. Against it: who used the card for the streams of a country has one page in between |
| D-175 | 2026-12-29 | The first page begins with the way to the goal: the number, a bar, a small map that opens the globe. Which page opens first is `[site] first_page`, and the address of the streams does not change. The links of the operator stand on the right, in a menu of their own | 28, 17 | Owner, 2026-12-29: one line and a small map, the globe as first page only as a setting, the extra tabs on the right; drawn on the board and approved. Ruled out: the globe as first page for everybody, 270 KB of map library for somebody who looks for a stream; a second address for the streams, which breaks every link that was ever shared. Against it: the search field stands 230 pixels lower |
| D-176 | 2026-12-29 | What the site shows of ideas is one file of the archive, `data/diary/ideas.toml`. The desk writes it, and what members send joins it after a yes. An idea with a hidden word is left out whole; one that was done in a minute that may not be seen is open | 28 | Two stores would have to agree with each other; a file is seen, corrected and kept like all others |
| D-177 | 2026-12-29 | A scan of the channel that comes back empty, or that misses more than a tenth of the archive and more than five videos, marks nothing as removed. The run goes on and warns; `discover --many-removed` marks them | 9 | One empty answer that ends without an error would take every stream off the site with the next export, unattended. Ruled out: stopping the run, since the new videos of a short scan are real; asking each video, thousands of requests. Against it: who really deletes many streams at once has to say so, and until then they stay on the site |
| D-178 | 2026-12-29 | The owner's computer asks the program on the server and never the other way round; the archive is what counts, and the server's answer is read like a stranger's file. The key goes in a header of its own, `X-Key` | 27, 28 | The server can be taken over, and the archive must not go with it. `Authorization` belongs to the password that a site can stand behind. Ruled out: the server writes into a folder that is copied, since then it decides what the archive reads; ideas only on the server (D-165), since a page without it would be empty. Against it: an idea that a hidden word should stop is on the page until the next sync |
| D-179 | 2026-12-29 | The program on the server is one file for Python alone, written by `vodlore receive setup` with its settings, its systemd unit and the lines for nginx. A yes and a no can be taken back for a day; who sent something is known for 90 days after a yes; what nobody answers goes after 180 | 27 | Nothing to install and nothing to update but one file. Ruled out: a web framework, whose updates somebody would have to follow on a server that strangers reach. Against it: the owner copies files as root |
| D-180 | 2026-12-29 | The program on the server goes online only after a security review by somebody who did not write it (owner). Until then `[features] send` stays off, and the site shows nothing of it |
| D-181 | 2026-12-29 | A session may push the public copy, but only a commit that carries a valid stamp of the security review; everything else waits on this computer. Changes "a session never pushes" for that repo alone | 2 | Owner, 2026-12-29. The stamp says that every commit up to it was read and that nothing is open. Ruled out: the owner pushes each time, who then has to know what was read. Against it: a small correction of a text waits as long as a new program |
| D-182 | 2026-12-29 | Every new stream is marked as new by its date when the index runs, also without captions or without a date; an export refuses while one has no mark | 9 | Found by the security review, 2026-12-29: the mark came with the captions. Ruled out: asking the date at every place that shows something, since one of them would be forgotten |
| D-183 | 2026-12-29 | Nothing warns about `place_delay_days = 0` any more; the desk names it among the protections as it stands. A new archive still starts with 14 days | 21, 24 | Owner, 2026-12-29: a place that was on a public stream is known, and what matters is where somebody sleeps, again and again. Hotels, nights and private places keep their own protection |
| D-184 | 2026-12-29 | The free travel guide is packaged as a shortened list, `guide.tsv.gz`, under its own licence CC BY-SA 4.0, and always shown apart from what was seen on a stream | 28 | Owner, 2026-12-29: sights of the visited towns, and a help for suggestions. Ruled out: asking its server from the page (D-004) or at each export; the whole text, 130 MB; pictures, whose licences differ one by one |
| D-185 | 2026-12-29 | The states of the US are counted from the known towns, x of 50, Washington DC apart; outlines from Natural Earth | 19, 28 | Section 19 planned it. Ruled out: states from titles, which name plans; other countries at once, since nobody asked |
| D-186 | 2026-12-29 | A word can be shown on the map of a trip, `map.html?c=&d=&q=`: heat from far away, dots near by, the count of each day beside it | 21 | Owner, 2026-12-29: the old tool had it. Ruled out: the heat on the small map of the Words page, which is too small for 1,600 km |
| D-187 | 2026-12-29 | The desk takes a fan's map by its link: look first, then take, with Undo; the log keeps no text of it | 21, 24 | Owner, 2026-12-28 and 2026-12-29. Ruled out: a second check beside the one of `geo import` |
| D-188 | 2026-12-29 | Between the search and the list the first page has one row that the archive fills by itself: newest trip with a drawn way, the game, the newest country; and four numbers. Help for somebody new stands in the sidebar | 28, 17 | Owner, 2026-12-29: more of what the site can do. Ruled out: a list of news that somebody has to keep; a trip of points alone, which shows no way |
| D-189 | 2026-12-29 | What the server program holds has a limit in bytes, for one person and for all; an answer stops at 2 MB and the rest is asked for again. A sync takes away at most 5 ideas, all of them ones that came from the server; about the others the desk asks | 27 | Security review, 2026-12-29. Ruled out: a larger memory limit, which only moves the end; a limit in things, since one thing has up to 256 KB; that the team removes what the owner wrote |
| D-190 | 2026-12-29 | The name of a sender stands beside an idea only when they ticked it, and the box is empty at the start. The team always sees who sent it | 27 | Security review, 2026-12-29: nobody was told that the name becomes public. Ruled out: a line that says so, which people do not read |
| D-191 | 2026-12-29 | What a doubtful scan does not list on three different days in a row counts as removed, each video for itself; an empty scan never counts; until then `update` ends with an error after everything else is done | 9 | Security review, 2026-12-29: D-177 alone kept deleted streams on the site for as long as nobody read a warning. Ruled out: counting empty scans, since three days of a broken downloader would empty the site; three runs instead of three days, which an hour of failures fills. Against it: a list that is cut short for three days takes streams off that are still there; the first good scan brings them back |
| D-192 | 2026-12-29 | The second of a frame is part of its file name and is asked against the cuts at every export | 28 | Security review, 2026-12-29. Ruled out: fetching the old ones again, hundreds of requests for pictures that nothing is wrong with; a table in the database, which a copied folder does not bring along |
| D-193 | 2026-12-29 | A street map whose shape has cells only because of a hidden night is left out like one with a private place; without a region file its bounds are asked | 21 | Security review, 2026-12-29. Ruled out: cutting it again by itself, which needs a map of the planet and minutes. Against it: one cell of 14 km says little about a bed, and the map of that trip is gone until somebody cuts it |
| D-194 | 2026-12-29 | A change on the desk may write and take back only the files of its kind, by a list in the program; rows of the export that lead out of `site/` are never deleted | 9, 23 | Security review, 2026-12-29: both lists lie in the archive, and an archive can come from somebody else. Ruled out: asking only whether a path stays below the archive, which still lets a log rewrite the settings and with them the arguments for the downloader |
| D-195 | 2026-12-29 | An Arch package, built from the checkout with the system's Python, its tests run on the installed program; version 0.6.0.dev1 until 0.6.0 is published | 29 | Owner, 2026-12-29. Ruled out: uv inside of the package (a missing file would stay hidden); the version 0.6.0 now (two different programs would have one number) |
| D-196 | 2026-12-29 | What is said about hotels stays hidden for good in towns that the streamer came back to (more than 30 days between two streams within 10 km), and in streams whose town nobody wrote down. `[site] hold_returns`, on from the start | 15 | Owner, 2026-12-29 (Q-9): the same bed may be booked again, and a town that nobody knows can not be called safe. Against it: a tenth of the words leave the search, and the video on YouTube still has them. Ruled out: hiding only the later visits, since the first one names the same place; a list of towns kept by hand |
| D-197 | 2026-12-29 | The game draws its ten in the export, for 30 days ahead, and a day once drawn never changes; one answers by a tap on a map, with points by distance, once a day | 17 | Owner, 2026-12-29: one set for everybody, people compare results, no endless game, and the tap. Ruled out: drawing in the page, because every export changed the ten; a table of the best, which needs a server; four names to choose from, which leaves nothing to compare but right and wrong. Against it: the answers of 30 days lie in a file that anybody can open |
| D-198 | 2026-12-29 | An export removes the pictures on the page for the team only when something was taken out since they were made; the record of what they show is numbers in the database | 15 | With one sum over the whole site the first new stream removed them. Ruled out: a list beside the pictures, where a guess could be proved; keeping them for a number of days, which shows what was taken out |
| D-199 | 2026-12-30 | Before the first command that fetches, writes or deletes, and before the desk opens, one question for each archive on each computer: is it yours, or from somebody you trust? | 9 | Owner, 2026-12-30, after the security review of 2026-12-29. Ruled out: a list of the options of yt-dlp that may pass and a look for links at every write, because the list ages and one place is forgotten; to forbid both, since an owner needs them. Against it: one yes for every archive, and a timer that runs before it ends with an error; another archive put in the same place is not asked about |
| D-200 | 2026-12-30 | A street map goes to the site only when every cell of its region is one that the trip needs as it shows now. Takes the place of D-193 for files with a region | 21 | Security review, 2026-12-29: D-193 compared two builds of today, and a way that was taken out of its file is in neither. Ruled out: a list of what each file was cut for, one more thing to keep in step. Against it: a route that somebody corrects by one cell loses its street map until it is cut again |
| D-201 | 2026-12-30 | The text to share of the game has the points of each answer, each with a sign of our own that goes with the number, and the total as their sum; no list of winners. The result names each stream with its day, town and trip | 17 | Owner, 2026-12-30: people should not just type another number. Ruled out: a code that proves a result, which nobody in a chat would check; a list of winners, by the owner. Against it: whoever wants to can still change three things that fit |
| D-202 | 2026-12-30 | The site has a name and the streamer has one: `[site] streamer` with `streamer_page`. The first sentence and the author of the feed name the streamer; without the setting the sentence names nobody | 17 | Owner, 2026-12-30: the sentence said the name of the page. Ruled out: a guess from the channel's name, which can be a name of a page as well. Against it: one more setting, and an older archive names nobody until it is set |
| D-203 | 2026-12-30 | A week holds 168 hours at most: a day takes 24 hours of a stream, and the rest lies on the days after it. A week in which no stream began is not lit | 17 | Round 11 of the panel: "Busiest week 217 h". Ruled out: the exact times of each part, which YouTube does not have for uploaded files; a cap at 168, which loses hours. Against it: two streams at the same time push each other apart |
| D-204 | 2026-12-30 | The game asks with two or three pictures of the place, on the satellite globe, and its result is on a flat map. What somebody takes out on the desk is out; nobody has to look before a picture is asked | 17 | Owner, 2026-12-30: one picture often shows only a face. 739 streams in 64 countries have two such pictures, enough for 73 days. Ruled out: a yes to each picture first (900 at the start, 30 a day); a local model that sorts them first, which can come later. Against it: a sign with the country's name or a child's face can come up when nobody looked |
| D-205 | 2026-12-30 | Each example of the Words page has a line that plays; `[site] try` replaces the examples | 14 | Round 11: three examples as text showed nothing of what the page does. Ruled out: a number for a sentence, which takes minutes to count for "thank you so much". Against it: the line is chosen by a program, so it can be a dull one |
| D-206 | 2026-12-30 | The first page has the newest stream large on top and doors with pictures: the year, the newest trip, the game, and each link of the operator that has a picture. Links without one stand at the bottom of every page, not in the bar. "Stats" leaves the bar where there are pages of years. Changes D-147, D-153, D-175 and D-188 | 17 | Owner, 2026-12-30, chose the drawing of round 11 (F1). Two of the panel's seats looked for the newest stream and found the year; the bar had nine entries. Ruled out: a card for a link without a picture, which looks broken. Against it: who comes for the numbers finds them one press further, and the small map that some liked is gone |
| D-207 | 2026-12-30 | The map has the whole window, and its switches, lists and years lie on it; on a phone they are a sheet from below. The tab opens the countries. Changes D-080 | 17 | Owner, 2026-12-30, chose the drawing (M1). The header had two rows of buttons, and on a phone the map was a box above a long page. Ruled out: a pane beside the map, as it was; a drop-down for the trips. Against it: on a small computer the pane covers a third of the globe, and the order of the first visit is only in "Play the years" now |
| D-208 | 2026-12-30 | Trips and Years open with all of them on one page; one has arrows, a row of pictures and no drop-down. The numbers of Stats are on the page of the years, `stats.html` leads there. Changes D-121 and D-144 | 17, 28 | Owner, 2026-12-30: no drop-down to go to another trip, and the choice of the drawings (T1, T2, Y1, Y2). Ruled out: the newest trip first with the others below, as it was. Against it: one press more to the newest trip, and the bars with the hours of each day are gone |
| D-209 | 2026-12-30 | What was found can be played one after another and kept with ticks; a moment plays from its picture and has two small signs; a country nobody was in says how often its name was said. Changes D-154 and T-076: the card has no "Open at", "Play here" and "Suggest a change" any more | 17, 24, 28 | Owner, 2026-12-30, chose the drawings (W1, W2, C1, K1). 33 cards had five things to press each, and a page of an unseen country was empty. Ruled out: all lines in a row, a quarter of an hour for a common word; guessing which Georgia is meant, which a count cannot know. Against it: 8 seconds can stop in the middle of a sentence, and the way to correct a moment is one press longer |
| D-210 | 2026-12-30 | `super -o x.xml` works without the whole streams: each moment is a file of its own beside the timeline, with 5 seconds more on both sides and with its sound. `.edl` stays with local streams | 18 | Owner, 2026-12-30, asked who can make a compilation and edit it later. The archive holds no stream, so the timeline was empty, and it had no sound in any case. Ruled out: pointing to the clip cache, whose `.webm` files open in neither program and whose names say nothing; the whole streams, 10 GB each (D-008). Against it: each moment is encoded once more, and a folder has to travel with the timeline |
| D-211 | 2026-12-30 | The first page has the small map beside the search again, and right under both the list, which begins with the newest stream; the doors stand beside the list, two by two. Changes D-206 | 17, 28 | Owner, 2026-12-30, on the page of D-206: the countries were only a bar, and the newest stream stood beside the search while the list below began with the second one. They looked at the real page with their own data before it was finished. Ruled out: the newest stream large and in the list as well, which is one stream twice; the doors between search and list, which push the list off the first screen. The first line of the list rises from 787 to 440 px at 1366 x 768, from 886 to 650 on a phone. Against it: the doors are smaller, and who came for the large picture finds a line |
| D-212 | 2026-12-30 | The bottom of every page is a site map of what the archive has, and one page says how the site works: the idea in five steps, then a part for each page with examples to press | 17 | Owner, 2026-12-30, asked for a manual of the site and a site map at the bottom. Ruled out: help in a window that opens by itself, by the owner; a page of help for each page, which nobody keeps true; the operator's manual on the site, which is for somebody else. Against it: one more page whose sentences can become untrue, and a test finds only a dead example |
| D-213 | 2026-12-30 | The site is open to everybody who has the link: no password, `noindex` stays, and data files are counted for everybody together and for each address. Before that the page for the team and the minutes in which somebody asks to keep something out leave the site. Changes D-134 | 15, 28 | Owner, 2026-12-30: the password is a huge blocker for the people the site is made for. Ruled out: the password gone and nothing else, since the limit counted the name of the login, so there would be none; a login for each person, which is the blocker again; search engines let in, which nobody asked for. Against it: what is open once can not be taken back, a home that nobody named has only the general rules, and people behind one address share a limit |
| D-214 | 2026-12-30 | yt-dlp takes its options from `[ytdlp]` of the archive and from nowhere else: `--ignore-config` in the two functions that start it | 12 | Security review, 2026-12-30: it also reads a `yt-dlp.conf` in the folder it is started in, and people work inside the archive. Ruled out: the option in each call, which the next call forgets; a line about that file in the question, since a file that is not read needs none. Against it: who keeps a proxy in their own settings of yt-dlp has to write it into `extra_args`, or name that file there with `--config-locations` |
| D-215 | 2026-12-30 | A command that only reads changes nothing in an archive without a yes, and asks where opening alone would change something. `init --force` in a folder with files is no yes. Extends D-199 | 12 | Security review, 2026-12-30: `status` in somebody else's archive brought the database up to date, also through a link to another program's. Ruled out: a question before every reading command, which is a question that people learn to press away. Against it: an older archive of one's own from another computer asks at `status` already |
| D-216 | 2026-12-30 | A push of the public copy needs no stamp of the security review. It goes out when the owner says so and all tests have passed; the review reads this program when the owner asks for it. Changes D-181 | 2 | Owner, 2026-12-30. Six reads found and closed what they found, the last two were low and none could be reached from a site. Ruled out: waiting for the stamp, which needs parts of other projects that are not finished. Against it: a later change of the two programs for the server is read by nobody but its author and the tests |
| D-217 | 2026-12-30 | A streamer came back to a town when a stream somewhere else lies between two in it, or more than 30 days. Another country counts as somewhere else also when its town is not known. Changes D-196 | 15 | Owner, 2026-12-30, after a security review: two nights in a town with one elsewhere between them are two visits, and most likely one bed. Against it: a day trip counts too, so on the practice archive 44 more streams keep their minutes for good, 2,399 of 2,831. Ruled out: only nights elsewhere, since no stream says where somebody slept; fewer days than 30, which does not see a visit of two days |
| D-218 | 2026-12-30 | (the public pages every two minutes since D-246) A program on the server asks Twitch and Kick once a minute whether the channel is live, and the pages read its answer from a small file of the site: that it is live, since when, and a link. Never the title | 30 | Owner, 2026-12-30: the pages should say that the streamer is live, from YouTube, Twitch and Kick, others later. Against it: one more program and two secrets on the server. Ruled out: the visitor's browser asks (D-004); an embedded player, for the same reason; asking at each export, which is hours old; the title, which can name a hotel |
| D-219 | 2026-12-30 | A map on the site is named after its content: `<name>.<8 letters of its sha256>.pmtiles`. One that is there already and is the same keeps its name | 20 | The project of the server, 2026-12-30, measured with a map that was replaced under an open page: the picture was missing and nothing said so. A dot stands before the sum, since a trip's slug can end in eight letters of its own but has no dot. Against it: the old file stays on the server until somebody removes it. Ruled out: new names for all maps at once, 1.7 GB to upload for nothing; a number that counts up, which a lost database would start again |
| D-220 | 2026-12-30 | The page of the years says how much of all time since the first stream was live: a share, its months as columns against a whole month, days in a row, the longest pause, words on a day, and saves it as a picture | 17 | Owner, 2026-12-30, asked for the hours of a life that were live, and for numbers such as words on a day. A stream counts on every day that it ran, or a stream of eight days would be one day and a pause of seven. Against it: a share of time says something about a person, so the box is only on the page of the years, and says "in this archive", since streams that are gone are not counted. Ruled out: "hours until today", which would grow on a site that nobody updates |
| D-221 | 2026-12-30 | A database with a trigger, a view or a virtual table that is not word for word in the schema of this program, or with a column that is computed from others, is not opened, whoever said yes to it. Extends D-199 | 12 | Security review, 2026-12-30: a trigger runs with the first write, so the paths and addresses that the question showed can be others a moment later; a computed column does the same (found the same day, journal 0167). Ruled out: to name it in the question, since nobody can judge what such a text does; `PRAGMA trusted_schema`, which only forbids functions. Costs: who added a view of their own takes it out, and the message says how |
| D-222 | 2026-12-30 | "Send an idea" on the first page asks for the country in the list of all countries, and the form stays on the page of the country | 27 | Owner, 2026-12-30, asked where people suggest something for a country and where the login is: both were only on a country's page, and nothing on the first page said so. Ruled out: a form of its own on the first page, which would not show what is there already; a login button without a purpose |
| D-223 | 2026-12-30 | "Most visited" colours the countries of the globe from cold to hot by their number of streams, in five fixed steps from 1, 3, 10, 30 and 100, with an address of its own and a picture to save | 17 | A viewer asked for a heatmap, 2026-12-30. The first draft had five shades of the site's orange, which the owner did not read as heat. Ruled out: steps that follow the largest number, because then a colour changes its meaning from year to year; a scale with green, which one man in twelve does not tell from red |
| D-224 | 2026-12-30 | "Play the journey" replaces "Play the years": from country to country in the order of the streams, with the picture of each arrival, one second a stop and a slider for the speed | 17 | Owner, 2026-12-30: the streamer should appear in one country after another. The first draft went five times faster in late years, which nobody could follow. Ruled out: a turn of the globe at each stop; a stop for each stream, which is 2,000 stops and mostly the same country |
| D-225 | 2026-12-30 | A button "Feedback" on every page, for everybody and without a login; the owner reads it on the desk. It works without an application at Discord. Changes D-161 (only who has a login sends something) for this one part | 27 | Owner, 2026-12-30: anybody can send, and what filters the spam is what another project of theirs does. Ruled out: a login for all, which most people with one sentence to say would not make; a picture riddle, which comes from a third party (D-004); the list on `team.html` alone, since the owner would need a login to read it. Against it: a door without a login is open to programs, and nobody can be answered |
| D-226 | 2026-12-30 | The tests run side by side: `pytest-xdist` hands single tests to 12 workers under one limit of memory, and the browser of the tests draws with the graphics card. All tests run once before a commit, and in the public copy once before a push; while something is made, only its own. A measurement of another project (D-054) is waited for, up to ten minutes, and ends no run any more | 17 | The owner, 2026-12-30: the tests took too long and loaded the computer. Ruled out: more files at once, since the longest file alone took 91 s; a script of our own that splits files, which is what xdist is. Against it: one more dependency for development, and a test that writes to a fixed place now fails by chance |
| D-227 | 2026-12-30 | A stream without a YouTube video is an entry like every other, with a key of its own (`170628.k3f9`) in the place of YouTube's id; when its video appears, the entry gets that id and keeps its number | 31 | Owner, 2026-12-30: the streams of the first years have no recording and have to be counted, and can be removed again. Ruled out: a second table beside `videos`, which every page and every number would have to ask as well; an id that looks like YouTube's, which would be asked for there. Against it: hundreds of entries that nobody can open |
| D-228 | 2026-12-30 | `vodlore compare` fills what is missing from the list of VODFrogs and changes nothing that is there; what differs is a list on the desk. A town from there opens no minute about a hotel until somebody confirms it. The site names the source | 31 | Owner, 2026-12-30: fill the gaps, list the disputes, publish with credit. Its towns were written by its users, nobody was asked first, and the list has mistakes. Ruled out: their word above ours; everything through the list, more than 1,500 presses. Against it: a wrong town can come in unseen |
| D-229 | 2026-12-30 | `vodlore fetch` asks the public lists of Twitch and Kick for recordings, when `[recordings]` names the channel. A new stream becomes an entry with a link and without a place. Changes D-127 ("never live") for a stream that is over | 31 | Owner, 2026-12-30: the newest stream should be there before YouTube has it. No place, because D-127 is right about that: it is where somebody was hours ago. Ruled out: the official interfaces, which need a key from the streamer; asking VODFrogs each time. Against it: Twitch deletes a recording after weeks, so links go again |
| D-230 | 2026-12-30 | `vodlore listen` takes the sound from Twitch for a stream that YouTube does not have yet; YouTube's subtitles replace its words. Changes D-127 | 31 | Owner, 2026-12-30: words the same day. Kick is left out: its recordings are for subscribers. Against it: what the streamer cuts out of the video later can be found until the subtitles come; the filters for hotels and blocked words are the same as everywhere, and such a stream has no town, so all of its minutes about hotels are hidden |
| D-231 | 2026-12-30 | A page "What's new": what changed, and answers to feedback in the words of who asked, without a name. The box says so before somebody writes. What a program wrote has a robot beside it. Changes D-225 (a text was for the team alone) |
| D-232 | 2026-12-30 | A stream can be in one country up to a second and in another one after it (`[[border]]` in `places.toml`). The game and the pages of the countries take pictures from one part only, none within two minutes of a border, and leave a stream out while nobody has answered | 26 | A visitor, 2026-12-30: the game asked for Italy with a picture of France. Owner, 2026-12-30: one part of the video is in this country, the other part in another one. Ruled out: leaving out every stream with two countries, because a wrong note with one country stays in the game; guessing the second without a person. Against it: a border that nothing names stays unseen |
| D-233 | 2026-12-30 | "Check" asks one question at a time, out of one queue of six kinds, in the place of "Where", "Differences", "No town yet" and a new list for border days. Changes the pages of D-160 and D-196; the files stay the same | 26 | Owner, 2026-12-30: too many buttons, and "Where" is the most important page. 929 controls became 10. Ruled out: a better sorted list, which still asks where to begin. Against it: many rows that are clearly right take more presses, so the sheet of a year stays (D-168); "Confirm all" of the other list is gone on purpose |
| D-234 | 2026-12-30 | The menu of the desk has five words instead of eleven, its first page says what is next, and a stream has one page | 24 | Owner, 2026-12-30, chose the drawings. Ruled out: a menu on the side, which takes the width that the pictures and the map need. Against it: who knew the old places searches for some days |
| D-235 | 2026-12-30 | (only for trusted people since D-240) What somebody of the team says about the countries, towns and borders of a stream counts at once; the desk asks only when a check, a chapter or the local model says something else | 26 | Owner, 2026-12-30. Ruled out: a yes for each correction, which would be given by the name of the sender without looking; and counting everything at once, which would let one wrong press undo what somebody had checked. Against it: a mistake is on the site with the next export, and somebody has to notice it |
| D-236 | 2026-12-30 | A second game each day, "Where exactly was this?", with ten other streams, where the kilometres to the place count; the result of the country game leads to it | 17 | Owner, 2026-12-30, after a visitor asked for it. Ruled out: a choice of two modes at the start, which asks before anybody knows the difference; and the same pictures, whose town the first game has told already. Against it: a town is one point, so a right tap at the edge of a large city loses some points |
| D-237 | 2026-12-30 | The exact place comes only after the ten countries of the day; and on a phone the globe has the screen, with small pictures, a small card and no zoom of the page | 17 | Owner, 2026-12-30, after playing on a phone with text of 130 %: everything was too large, and the button for the answer was outside the zoomed page. Ruled out: a link to the exact place at the start, as D-236 had it; and small pictures from the beginning, which show too little to guess. Against it: who gets a shared result of the exact place has to play the countries first, and who played them on another device plays them again |
| D-238 | 2026-12-31 | The chosen moments come in an order of chance at each visit, on the page of the moments and in the three on the first page; those under "Start here" stay first | 5, 17 | Owner, 2026-12-31: everybody who opened the page saw the same ones. Ruled out: one order for each day, which still shows everybody the same. Against it: who looks for a moment of last time has to use the tags, the trip or the search |
| D-239 | 2026-12-31 | The game says when the next one comes: a countdown to the second, the hour of the visitor and 00:00 UTC, under the result and on the door of the first page | 17 | Owner, 2026-12-31, who looked for the ten of the 31st half an hour after midnight and found those of the 30th. Ruled out: a day of the visitor's own, because people could not compare then, and those in Asia would tell the answers. Against it: something moves on the first page every second |
| D-240 | 2026-12-31 | What the team says about countries, towns and subtitles counts at once only from people whom the owner marked as trusted; everybody begins as new and waits. All changes of one person can be taken back, one by one or together. Changes D-235 | 26, 27 | Owner, 2026-12-31: a new moderator could change anything, and only the changes of the same day had an Undo. Ruled out: a second yes of another moderator, which a small team does not have; and going back to a copy of the archive, which takes the work of the others along. Against it: the owner has to press once for each person, and "trusted" is a judgement about somebody |
| D-241 | 2026-12-31 | Every title and every time of the site leads to a page of that stream: its video, what is known about it, and all that was said, running along; YouTube is one link there | 17, 33 | Owner, 2026-12-31, who missed what another tool of theirs has for each video. Ruled out: a larger player on each page, which has no address to share; and all chapters in one file, almost 1 MB for one stream. Against it: YouTube is one press further away, and a whole day can be read at once, which makes a hotel that the filter missed easier to find |
| D-242 | 2026-12-31 | A press on the large picture of the game shows it across the whole window | 17 | Owner, 2026-12-31, who used the zoom of the browser while playing. Ruled out: a larger panel, which takes the room of the globe; and larger files, which YouTube does not give without a login. Against it: the pictures have 320 x 180 points and look soft at that size |
| D-243 | 2026-12-31 | The page of a stream shows up to six pictures from all over it, one of each part, beside those of its places; the game never asks with them | 33 | Owner, 2026-12-31. Ruled out: frames cut out of the video, which YouTube refuses without a login; and these pictures in the game, because most of them show no place. Against it: nobody looks at all of them before they are on the site |
| D-244 | 2026-12-31 | On the owner's computer a timer gets the new streams at seven every morning, makes the site and uploads it; a run that stops uploads nothing and shows a notification | 29 | Owner, 2026-12-31. Ruled out: a timer inside of the package, because the upload belongs to one owner; cron, which does not make up for a morning on which the computer was off. Against it: what stands half finished on the desk goes out, too |
| D-245 | 2026-12-31 | (without a key since D-246) "Live now" asks YouTube, too: with a key of Google, once a minute, two questions of one unit each, and without the title. The channel that is live is named on its own and nothing else of it is read | 30 | Owner, 2026-12-31. Ruled out: the search of YouTube (100 questions a day); reading its public page (135 KB a minute, breaks with each change of the page, and servers are often refused there); a link to YouTube whenever Twitch or Kick is live, since nobody would know whether it is true. Against it: Google wants that visitors agree to a privacy policy, and the site has no such window (D-004), so the key can be taken away |
| D-246 | 2026-12-31 | "Live now" reads the public pages of Twitch, Kick and YouTube every two minutes, without a login, a registration or a key | 30 | Owner, 2026-12-31. Twitch wants an identity card before it lets somebody register an application. Ruled out: the logins of applications and the key of D-218 and D-245, which are gone from the code. Against it: a site can change its page or refuse the server's address, and their terms do not like programs that read them; then that place is missing and the others go on |
| D-247 | 2026-12-31 | The globe shows one year alone, chosen in one field, and its journey goes from town to town; the slider "by the end of" is gone, and so is the footer in the panel of the map | 17 | Owner, 2026-12-31, after two globes by fans: the page of a year led to a globe with all countries. Ruled out: a slider with two ends for two dates, since a year does the same with one press; a button for each year, eleven for a choice that is made once; a card above the globe with all of it, since eyes go from it to the picture and back; a line of the year to drag, whose stops are too near to each other to hit. Against it: the order of the towns within one stream is a guess, and an old address with `y=` now means that year alone |
| D-248 | 2026-12-31 | "Live now" keeps a place that gives no answer while the same stream (a start within ten minutes) is live at another place, and each link has the sign of its place beside the name | 30 | Owner, 2026-12-31: the link to YouTube was missing in the middle of a stream. Ruled out: a longer patience for every place, which would say "live" long after the end; signs without names, which not everybody knows. YouTube allows its sign as a link to a channel, unchanged and at least 20 pixels high; for the two others no page with such a rule was found. Against it: when a stream ends at one place alone and that place gives no answer, its link stays until the others end; and a company can ask to take its sign away |
| D-249 | 2026-12-31 | `vodlore --help` is one screen of everyday commands, `--help all` has every command in groups, and there is a manual page; one table and the parser make all three | 10 | Owner, 2026-12-31: the list of 36 commands in one block helped nobody. Ruled out: a manual page written by hand, which is wrong after the next option; a program that makes manual pages, one more dependency for 100 lines. Against it: the manual page is a file in the repo that has to be written again with `make man` after each change of an option; a test says so |
| D-250 | 2026-12-31 | Buttons and links that do or open something have an icon before their words; 24 own drawings in one file, no icon font and no download | 17 | Owner, 2026-12-31: another project of theirs has it on nearly every button. Ruled out: icons without words, which have to be learned; a set from the web, one more licence for 24 small shapes. Against it: on a screen below 1,340 pixels the page names lose theirs while the channel is live, since there is no room |
| D-251 | 2026-12-31 | One button opens a box with the settings of the map: background, colours, stops of a year, turning | 17 | Owner, 2026-12-31, after a draft with their own data. Ruled out: the speed in the box, since it is used while something plays. Against it: "Most visited" is one press further away |
| D-252 | 2026-12-31 | A trip plays on the map day by day: each day draws its road, and the picture of its stream travels along | 17 | Owner, 2026-12-31, after a draft with two of their trips. Ruled out: a day number for a day without a stream, since the titles of the streams count without it and chapters say the same number; a film of all roads at once, which shows no day. Against it: trips without a road have nothing to play yet |
| D-253 | 2026-12-31 | The badge "Live now" has a link to each place that is live, by its sign, and the first page has only its line | 30 | Owner, 2026-12-31: the badge led to one place while the line below had three. Ruled out: a menu that opens, one more press than a sign; both on the first page, since they say the same. Against it: below 840 pixels it is one word and leads to the first page, so a phone needs two presses |
| D-254 | 2026-12-31 | The operator can write "Made with NAME" to the bottom of every page, with the sign of each place that has its code; nothing says it without the setting, so D-003 holds | 17 | Owner, 2026-12-31: their site should lead to the program. Ruled out: the line on every site, which D-003 and D-125 rule out; a link of their own (D-147), a long text for two places. Against it: the repo explains which words hide a minute, and the line leads the viewers there; those minutes stay hidden all the same |
| D-255 | 2026-12-31 | Every link to the map page says "map"; "globe" is only the ball on it | 17 | Owner, 2026-12-31: two words for one page. Ruled out: "globe" everywhere, since a trip with its roads is a flat map, and a browser without WebGL or a site without countries has no globe |
| D-256 | 2026-12-31 | "Where was it?" is in no list any more; it stands on the page of a stream and in the player | 20 | Owner, 2026-12-31: in each row it was in the way of the team, on a line of its own beside the chapters. Ruled out: only the drawing without words, which D-250 rules out. Changes the place that D-235 gave it. Against it: one press more for whoever corrects many streams |
| D-257 | 2026-12-31 | The lists of words, streams and countries can be ordered: by day, by place from east to west, by how often or how long; a second press turns the order around | 17 | Owner, 2026-12-31: words from the newest to the oldest was the only order. Ruled out: a drop-down, which hides that there is a choice; the time zone as the order, since China is one zone; one long list by place, which needs all moments of a frequent word at once (49 MB for the largest). Against it: a word that is said everywhere mostly shows where most streams were |
| D-258 | 2026-12-31 | On a phone "Suggest a change" at the lines of the Words page is a pencil without words, beside "play". An exception to D-250 | 17 | Owner, 2026-12-31, on a question of the panel (round 13): four lines filled a phone, and each gave its lower third to correcting it. Against it: a pencil alone does not say what it does; it is the most common sign for it, and the form says the rest. Ruled out: no button in the lines, since that is where somebody sees the mistake |
| D-259 | 2026-12-31 | What a free travel guide says about a town or a country stands on the pages of streams and countries, closed until a press; what the streams have about the place comes first. With a photo from Wikimedia Commons, kept on the own site. Changes D-184, which showed three sights open and no picture | 17 | Owner, 2026-12-31, after a draft with real pages: people explore the world through the streams, and it must not be in everybody's face. 387 sights of the guide are places a stream stood at, and D-184 hid exactly those. Ruled out: the text of Wikipedia (20 GB, not written for somebody who wants to go there), the World Factbook (ended in 2026), weather and prices (old the day they are written), a chat with a model, a translation by a model. Against it: written by strangers, it can be old or wrong, so it is always named as theirs |
| D-260 | 2026-12-31 | The countries of a year have flags and a button that copies them as a list; a font brings the flags where the system has none | 17 | Owner, 2026-12-31: they typed such a list by hand. Ruled out: pictures for 250 flags; a font for every page, since only a flag asks for it. Against it: 78 KB more for whoever opens a year |
| D-261 | 2026-12-31 | A challenge can belong to no trip: `trip` is left out in the file, the lists and the wire call it "0" | 19 | Owner, 2026-12-31: a goal for everything had no place. Ruled out: a trip that holds all streams, which would be in every list of trips; a word such as "all", which can be the name of a trip, and which the program on the server would refuse until it is renewed. Changes D-112 |
| D-262 | 2026-12-31 | While the server is away (502, 504, no answer) a page waits and goes on by itself, with one friendly line; a script that did not come loads the page again when the server is back | 17 | 2026-12-31: a restart of the machine with the files left "did not load" on an open page, and it never went on. The words are the owner's choice. Ruled out: a service worker with copies, which would show data that was taken away since; asking again for what is sent, which can write it twice. Against it: a real fault of the server now looks like a pause for ten minutes |
| D-263 | 2026-12-31 | Every line of the first page has a small play sign on its picture, the newest stream the same as the others | 17 | Owner, 2026-12-31: one line with a button and hundreds without it look like a fault. Ruled out: the words "Play here" on every line, a button in each of them that few press; no sign at all, since the first page then plays nothing. Changes D-211. Against it: a finger beside the sign opens the page of the stream, which is what the picture did before |
| D-264 | 2026-12-31 | The three numbers of a challenge are folded, and only "out of how many" is needed for a bar: how far is then 0, or all of it when it is done | 19 | Owner, 2026-12-31: a driver's license can not be counted, and the form said "both or none" about a field that looked needed. Ruled out: a kind to choose first (yes or no, a number, a list), which is T-227 and needs its own drawing. Against it: "failed" with an empty first number says 0, and nobody said that |
| D-265 | 2026-12-31 | A page "Ideas" in the top bar: what the site can do today, what could be next, and a form for one's own. An idea for the site itself goes the way of an idea for a country, as country `XX` | 34 | Owner, 2026-12-31: a place where ideas are recorded and the streamer can see what is possible. Ruled out: two pages, "Ideas" and "Possibilities", whose names nobody can tell apart; a table of its own for them, which doubles the login, the yes, the report and the undo. Against it: an idea is read as a promise, so the page says that it is none, and no card has a date |
| D-266 | 2026-12-31 | Only people whom the owner ticks can pick: "Yes, do it", "Later", "No". A no takes the card off the page | 34 | Owner, 2026-12-31: the streamer picks. Ruled out: showing what got a no, which embarrasses whoever had the idea; a right for the whole team, since the site is about one person. Against it: one more right to explain, and nobody has it until the owner gives it |
| D-267 | 2026-12-31 | Who else is in a stream is a list with a link to a channel for each name; a title counts by itself, a chapter only asks | 34 | Owner, 2026-12-31: only people who stream in public, never family. Ruled out: names out of the subtitles, which are misheard; a face or a voice recognised by a program, which is data about a body; a name without a channel. Against it: whom no title and no chapter names is missing until somebody says so |
| D-268 | 2026-12-31 | One list of features feeds the page "Ideas" and the manual on the site, which has a part for each of five readers. Changes D-212, which had one short part for each page | 34 | Owner, 2026-12-31: the page hardly described what there is, and whoever cuts videos needs a manual. Ruled out: `docs/MANUAL.md` as a page, 2,600 lines about commands; screenshots of the real archive, which show real people. Against it: about 200 more sentences to translate and to keep true |
| D-269 | 2026-12-31 | On a site with a login a suggestion is sent with the press under its form, on the page where it was typed; the login brings the reader back and sends it. The list in the browser is for many at once, and for what could not be sent. Changes D-124 and D-261 for such a site | 34 | Owner, 2026-12-31: a challenge "kept" on one page had to be sent from another one, and nobody could know that. Ruled out: a better word on the old button, since the second page stays; sending the whole list with each press, which sends what somebody had not decided yet. Against it: more small sendings for the team to answer, and 20 a day for a member |
| D-270 | 2026-12-31 | "Refresh" in the head of the desk asks the server for everything and draws the open page anew; no page has a button of its own for that | 34 | Owner, 2026-12-31: one button for everything. Before, one asked for feedback alone, the other hid under "The team", and the first page kept its old list even after it. Ruled out: asking by itself every few minutes, which would move a page while somebody reads it, and send a list of the team that is half changed. Against it: whoever was just put on the list gets in with a press that says nothing about it |
| D-271 | 2026-12-31 | An export writes its version beside the database, and the run of the morning stops when the installed program is older | 29 | A page that was uploaded by hand from a newer version was put back by the next morning unless the package was installed in time. Ruled out: the version in the pages, which are for everybody; a warning alone, since nobody reads it at 7:00. Against it: a day without new streams when the package is forgotten |
| D-272 | 2027-01-01 | One field takes names of every kind and the text; what is picked stays in it. The lists Year, Trip, Country, With and Language are gone from the first page and from Words. Changes D-209 and D-267 for the filters | 34 | Owner, 2026-12-31: the sister project searches so, and each new kind had meant one more list on two pages. Ruled out: the signs of that project for "not" and "or", since a visitor does not know them; a list of the browser (`<datalist>`), which Firefox compares with the whole field; the first match marked, since Enter would then take a name that nobody asked for. Against it: whoever looked for the list of years has to press the field first |
| D-273 | 2027-01-01 | Notes that other people keep about the streams are asked about on the desk, and none of their text is ever in a file of the site | 34 | A community's list names guests in about 650 streams where no title does. Ruled out: taking all of them without a person, since "a call with" names who is not there; showing the notes, which are somebody else's text. Against it: the operator has to ask whoever wrote them, and no program can check that |
| D-274 | 2027-01-01 | A caption file is read again when its size, mtime or ctime changed; the three stand in `archive.db.captions`, which may be deleted at any time | 7, 14 | Owner, 2026-12-31: `update` was silent for a long time. 2,037 files, 6.3 GB: 13.9 s before, 0.02 s now. Ruled out: a column in the database, which is a migration for something that can be rebuilt; mtime alone, which `cp -p` sets back. Against it: a disk that lies about its times hides a change, and deleting the file is the way out |
| D-275 | 2027-01-01 | A list of names says how the captions write them. A search for one spelling offers all of them; no caption is changed by it | 35 | Measured in the practice archive: one name in seven spellings, 36,000 times in 2,013 streams, and a search for the right one finds 1,153. Ruled out: correcting the captions by the list, since another spelling can be another person; searching for all without asking, since then nobody finds that other person. Changed the same day: a spelling that no caption has is not searched for, the others are, without a press: nobody is hidden by that, and the right spelling of the streamer's own name was such a word. Against it: the operator has to think of the spellings |
| D-276 | 2027-01-01 | Each page says without JavaScript what it is, whose streams these are and that a fan made it; a button behind "Tell NAME" opens the box of D-225 and asks what should go. Such a text never stands on the site, and the desk offers no answer to it. Adds to D-149 | 35 | A look from outside: a name without a way to it helps nobody who wants to be gone. Ruled out: an address for mail, which the operator does not want to give out; a page of its own, which nobody would look for |
| D-277 | 2027-01-01 | The largest line of the first page is the site's name, with its address below; the sentence about the streams is smaller. The export writes the name into the top of each page | 35 | Somebody showed the site to an audience, read the largest line aloud and called the site by another name. Ruled out: a larger name in the bar of every page, which has no room for it on a phone; the name inside of the sentence, which D-202 took out. Against it: what the site is stands in smaller letters now. Changes D-153 |
| D-278 | 2027-01-02 | A line on a map stands only where somebody recorded or drew the way; between two other places an icon says how it went on. A trip without a map file has a map of its confirmed towns | 36, 16, 17 | Owner. A map that a fan made had 2,800 km of dashes, which said only that nobody knew; each further trip would have added its own. Ruled out: a line along the railway or the road, which looks recorded and is not (T-261, parked); an icon in the middle of the map between two places, which lies on top of other towns; asking for each way, since names and chapters answer most. Against it: a trip of towns alone has nothing on the map that leads the eye, so its places carry their days. Changes D-146 |
| D-279 | 2027-01-02 | "Cut and order" on the list of moments is for the team, not for every visitor. An end stays at the second where it is let go | 24 | Owner, after a try of the draft. Ruled out: the editor for everybody, since a visitor keeps three moments and needs no desk for that; ends that hold at words, which jump over a silence; an own editor, when a tested one of the same author is there. Against it: whoever runs a site without a server for logins has no team, and so no button |
| D-280 | 2027-01-02 | The desk asks once where a stream was: country and towns on the page of the stream, with one press for both, what speaks for each town, and its distance from the day before. Of several places with one name the days around decide, then the size; a name does not help itself on another day | 36 | In the first archive both ticks always came together, so the second page was for nothing. 82 towns stood at a wrong place of the right name, villages for cities, and the desk had shown only the name. Ruled out: asking for each doubtful town in a queue of its own, which is one more page; a smaller list without villages, because the streamer goes to villages. Against it: the page of a stream is longer. Changes D-221 |
| D-281 | 2027-01-02 | `export`, `update` and the desk stop when a newer version wrote the site, before they fetch or write anything; deleting `archive.db.made-by` goes back on purpose | 29 | On 2027-01-01 an older package wrote its pages over those of the newer one, and the mark went with it, so the check of the morning run saw nothing. Ruled out: a question, which a timer can not answer; a mark that only grows, which locks out who goes back. Changes D-271 |
| D-282 | 2027-01-02 | A guess of the program shows on the site at once, marked as one, with a button to correct it; not for what hides a private place, and not for a country for the first time | 37 | Owner: who is no perfectionist can figure out everything. With seven trips marked by hand, 190 more stood nowhere. Ruled out: a list to confirm first, which nobody would finish |
| D-283 | 2027-01-02 | Trips are found by titles that count and by days away from home, written once into `data/diary/found.toml`, and that file is the truth from then on | 37 | 30 of 193 read against their titles: none wrong, two are more living there than a trip. Ruled out: a language model, which has to read everything again at each change and can not say why; finding them anew at each run, which changes addresses that people have sent to each other |
| D-284 | 2027-01-02 | On the map of the countries every town is a dot, and the towns of the background have no names there | 37 | Owner: the towns are known, so they can be shown. Ruled out: a line between them, which D-278 took away |
| D-285 | 2027-01-02 | A stream that somebody confirmed is asked about again when its title, a flag or a chapter names another country | 37 | A visitor missed a country. 35 streams were counted wrong, each below a yes for a whole stay. It finds 15 of 37 such stretches; the others have no title or chapter that says it. Ruled out: leaving such streams out of a yes silently, which nobody would notice |
| D-286 | 2027-01-02 | The number of countries stays; "Really seen" paints what lies within 60 km or 1 km of the streamer | 37 | Owner: the streamer is a marker on a black and white map. Ruled out: provinces, which are as large as countries in some places and as small as towns in others; a number of "countries really seen", which nobody could compare |
| D-287 | 2027-01-02 | "Travelled by" draws flights as bows and shows trains, buses, cars, scooters, bikes and boats at their town, out of what the site shows anyway | 37 | Owner, after a draft with the real data. Ruled out: lines for the rides, whose way nobody knows (D-278); asking about each flight of 800 km across a border, 41 questions that all had the same answer |
| D-288 | 2027-01-02 | A town named as tomorrow, before, after or "see you in" is not proposed | 37 | 31 streams had a town out of such a line, out of a street, a market or a game. Ruled out: "zoo" and "market" in the list of streets, since those lie in the town they are named after |

## Benchmarks by id (LIVING, append only)
One row per recorded benchmark, oldest first (rule 16 of the standard). Cited `B-n` in
this repo and `vodlore:B-n` elsewhere. The machine is the owner's workstation of
section 3 unless a row says otherwise.

| id | date | builds compared | machines | result | journal |
|---|---|---|---|---|---|
| B-1 | 2026-10-01 | `export` at f6bfd91 (T-016) on a scratch copy of the practice DB, 726 videos, 123,000 words | NVMe ext4 vs memory-backed `/tmp` | 511.2 s, 2.69 GB peak on the disk; 108.8 s in `/tmp`: four fifths of the export was fsync | 0009 |
| B-2 | 2026-10-01 | SQLite commit batching micro-bench: 400 rows as 400 commits vs one commit | NVMe ext4 | 1.48 s vs 0.004 s (3.69 ms per fsync) | 0009 |
| B-3 | 2026-10-01 | `export` at 69bda7c (T-017, D-047) vs B-1, same database | NVMe ext4 | 58.0 s, 0.64 GB peak, 128,083 files, 1.4 GB; second export 1.1 s; dry-run 1.0 s; files byte-identical to B-1 except 1382 stopword files that no longer exist | 0009 |
| B-4 | 2026-10-02 | Spike S1 source B: `gemma4-vk` through ollama, `think` off, 30 lines per request, densest 30 minutes of four videos | Radeon RX 9070, 16 GB VRAM | Korean to English 58.7 to 73.3 chars/s at 65 to 66 output tokens/s, 0 to 0.4% lines lost; English to Korean 126.7 chars/s, 3.4% lost | `spikes/s1_translation_source/RUN.md` |
| B-5 | 2026-12-23 | Spike S3: `index` and `export --full` at e47a398 from an emptied copy, 1968 videos; `export --full` with and without the phrase counters | NVMe ext4, load average 6 to 18 | index 642 s, 0.16 GB; export 317 s, 2.86 GB; without the counters 259 s, 0.81 GB | 0028 |
| B-6 | 2026-12-23 | `export --full` and a clean `export` after D-085 on a copy of the practice DB, 1968 videos, index kept, export state emptied | NVMe ext4, 8 GB cap | full 221 s, 0.74 GB, 217,240 files; clean 3.5 s, 0.22 GB | 0032 |
| B-7 | 2026-12-30 | The proposed country of a stay with a border that costs 40 and one that costs 50 (`stays.MOVE`), and with the distance to the days around as a further cost, on the 2,800 checked streams of the practice archive, each asked as if nobody had checked it | any | 40: 77 streams wrong in 28 pieces; 50: 49 wrong in 25 pieces (37 put right, 9 made wrong); the distance finds nothing that the price does not | 0176 |

## Parity verdicts (from RESEARCH_*.md)

From `RESEARCH_travel_trackers.md` (2026-11-10): visit rule D-050, place lists D-051,
places from titles D-052; continent achievements D-102; admin-1, cities and parks wait.

## Conventions

ASCII per D-036; no invented abbreviations; commits carry a `Reasoning:` body with the
labels `What was wrong:`, `Evidence:`, `Ruled out:` and a `Tier:` line; a journal entry
ships with tier 2 and tier 3 code (D-037); tests ship with logic; docs-sync in the same
commit and `make docs-check` before a commit that touches docs (the pre-commit hook runs
it); decisions are cited by `D-nnn`, benchmarks by `B-n`; the Makefile default target is
`help`. The owner's documentation standard is stamped in `CLAUDE.md`
(D-035). This file never names the tooling that wrote the code.

