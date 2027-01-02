"""SQLite canonical store (M1) - schema, migrations, fts probe, write_if_changed.

DESIGN.md "Data store" is the contract. Migrations are stepwise via PRAGMA
user_version and run automatically at connect(); v1 creates the FULL designed
schema (M2+ tables included - they're already specced, real migrations start
from future changes). The optional fts table is created only by `init` after a
successful probe (contentless_delete needs SQLite >= 3.43); consumers check
has_fts() once per connection.
"""

import contextlib, hashlib, json, os, re, secrets, sqlite3, stat, sys, zlib
from datetime import date as _date, datetime, timedelta, timezone
from pathlib import Path

from . import archive, nights
from .diary import JOINERS

SCHEMA_V1 = """
CREATE TABLE videos (
  id            INTEGER PRIMARY KEY,           -- int id used in ALL exports (permanent)
  youtube_id    TEXT NOT NULL UNIQUE,
  title         TEXT, channel_id TEXT, channel_name TEXT,
  stream_ts     INTEGER,   -- release_timestamp ?? timestamp (NOT upload date), UTC
  stream_date   TEXT,      -- 'YYYY-MM-DD' - the calendar/time-axis key
  date_source   TEXT,      -- 'title' | 'stream' | 'upload-approx' | NULL (undated)
  date_override TEXT,      -- manual 'YYYY-MM-DD' fix from overrides.toml; always wins
  yt_removed_at INTEGER,   -- video vanished from the channel; row + site entry stay
  duration      REAL,
  hidden        INTEGER NOT NULL DEFAULT 0,  -- overrides.toml: excluded from export, still indexed
  reviewed      INTEGER NOT NULL DEFAULT 0,  -- overrides.toml: seen, deliberately uncategorized
  title_override TEXT,     -- overrides.toml manual title; wins in exports/listings
  note          TEXT,      -- overrides.toml operator note (never exported)
  local_path    TEXT,      -- local VOD; NULL = supercut fetches clips on demand (M4)
  info_path     TEXT, subs_path TEXT, subs_sha1 TEXT,
  meta_fetched_at INTEGER, subs_fetched_at INTEGER,
  subs_status   TEXT NOT NULL DEFAULT 'pending'
                CHECK (subs_status IN ('pending','fetched','none','error','unavailable')),
  fetch_attempts INTEGER NOT NULL DEFAULT 0,  -- consecutive failures; N -> 'unavailable'
  first_seen_at INTEGER,   -- discover/ingest upsert time; young-'none' retry window key
  discovered_at INTEGER,   -- set by channel discover only; removed-stamping ignores
                           -- ingest-only rows (a local file need not be on the channel)
  indexed_at    INTEGER,
  index_dirty   INTEGER NOT NULL DEFAULT 1,
  export_dirty  INTEGER NOT NULL DEFAULT 1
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

CREATE TABLE words (id INTEGER PRIMARY KEY, word TEXT NOT NULL UNIQUE,
  slug TEXT NOT NULL, total INTEGER NOT NULL DEFAULT 0);
CREATE TABLE tokens (video_id INTEGER PRIMARY KEY, n_tokens INTEGER NOT NULL,
  parse_fp TEXT NOT NULL,       -- fingerprint(collapse_gap, censor_token, tokenizer rev)
  blob BLOB NOT NULL);                                     -- zlib(json [[t_ms,raw],...])
CREATE TABLE postings (word_id INTEGER NOT NULL, video_id INTEGER NOT NULL,
  n INTEGER NOT NULL, PRIMARY KEY (word_id, video_id)) WITHOUT ROWID;
CREATE INDEX postings_by_video ON postings(video_id);

CREATE TABLE dirty_words (word_id INTEGER PRIMARY KEY) WITHOUT ROWID;

CREATE TABLE export_state (path TEXT PRIMARY KEY, sha1 TEXT NOT NULL,
  exported_at INTEGER NOT NULL);
"""

# v2 (rev 9): export writes {y: effective year, h: hidden} per video; the diff on
# the NEXT export finds the old year/state a date-override move or hidden flip
# must also regenerate.
SCHEMA_V2 = "ALTER TABLE videos ADD COLUMN export_snapshot TEXT;"

def _schema_v3(conn):
    """v3 (D-046): the slug rule changed (bounded length, 48-bit hash), so every
    stored slug is recomputed and every word re-exported under its new file name;
    the export's orphan rule deletes the files of the old names. The UNIQUE index
    turns a slug collision into a loud failure at index time instead of two words
    silently sharing one file."""
    from .search import slugify  # function-level: search imports db lazily too
    rows = conn.execute("SELECT id, word FROM words").fetchall()
    conn.executemany("UPDATE words SET slug=? WHERE id=?",
                     ((slugify(word), wid) for wid, word in rows))
    conn.execute("CREATE UNIQUE INDEX words_slug ON words(slug)")
    conn.execute("INSERT OR IGNORE INTO dirty_words (word_id) SELECT id FROM words")


# v4 (D-058, M5): points of interest no video is tied to yet had no table (geo_anchors
# needs a video_id); names repeat in real trips (a third of them in one), so a point is keyed
# by its order. geo_sha1 = fingerprint of the trip's parsed geo files (NULL: none), so
# the export can tell a geo-only change. geo_routes.geojson holds a MultiLineString.
SCHEMA_V4 = """
CREATE TABLE geo_pois (collection_id INTEGER NOT NULL, seq INTEGER NOT NULL,
  name TEXT NOT NULL, lat REAL NOT NULL, lng REAL NOT NULL,
  PRIMARY KEY (collection_id, seq)) WITHOUT ROWID;
ALTER TABLE collections ADD COLUMN geo_sha1 TEXT;
"""

# v5 (D-093): which translated files `vodlore translate` wrote, and from what. A file whose
# sha1 is not file_sha1 was edited by hand; source_sha1 != videos.subs_sha1 means stale.
SCHEMA_V5 = """
CREATE TABLE translations (video_id INTEGER NOT NULL, lang TEXT NOT NULL,
  source_lang TEXT NOT NULL, file_sha1 TEXT NOT NULL, source_sha1 TEXT,
  maker TEXT NOT NULL, made_at TEXT NOT NULL, lines INTEGER NOT NULL, lost INTEGER NOT NULL,
  PRIMARY KEY (video_id, lang)) WITHOUT ROWID;
"""

# v6: off_site = hidden by hand, or removed from YouTube and not kept (D-104), settled before
# every export by apply_visibility; every exported count and file reads this column. cuts and
# blocked_words are the takeouts of overrides.toml, taken_out what the index carries (D-106).
SCHEMA_V6 = """
ALTER TABLE videos ADD COLUMN off_site INTEGER NOT NULL DEFAULT 0;
ALTER TABLE videos ADD COLUMN cuts TEXT;
ALTER TABLE videos ADD COLUMN taken_out TEXT;
UPDATE videos SET off_site=hidden;
CREATE TABLE blocked_words (word TEXT PRIMARY KEY) WITHOUT ROWID;
"""

# v7: countries visited, from data/diary/places.toml (D-050, D-052); rebuilt when it changes
SCHEMA_V7 = """
CREATE TABLE visits (video_id INTEGER NOT NULL, country TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('stream','transit')),
  PRIMARY KEY (video_id, country)) WITHOUT ROWID;
"""

# v8: chosen moments, from data/diary/moments.toml; rebuilt when it changes
SCHEMA_V8 = """
CREATE TABLE moments (video_id INTEGER NOT NULL, t INTEGER NOT NULL, title TEXT NOT NULL,
  tags TEXT NOT NULL,              -- JSON list
  start INTEGER NOT NULL,          -- 1: also under "Start here"
  clip INTEGER,                    -- seconds of an own clip, NULL for none (D-100)
  PRIMARY KEY (video_id, t)) WITHOUT ROWID;
"""

# v9: translated tracks, beside the word index and never in it (D-093); translated.py
SCHEMA_V9 = """
CREATE TABLE tr_tokens (video_id INTEGER NOT NULL, lang TEXT NOT NULL,
  file_sha1 TEXT NOT NULL, state TEXT NOT NULL, lines INTEGER NOT NULL, blob BLOB NOT NULL,
  PRIMARY KEY (video_id, lang));
CREATE TABLE tr_postings (lang TEXT NOT NULL, word TEXT NOT NULL, video_id INTEGER NOT NULL,
  n INTEGER NOT NULL,              -- lines of the video with the word
  PRIMARY KEY (lang, word, video_id)) WITHOUT ROWID;
"""

# v10: what a trip's page can not count, from data/diary/trips.toml (D-112); recap.py
SCHEMA_V10 = """
CREATE TABLE challenges (seq INTEGER PRIMARY KEY, collection_id INTEGER NOT NULL,
  title TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('done','failed','open')),
  have NUMERIC, target NUMERIC, unit TEXT, note TEXT,
  video_id INTEGER, t INTEGER);    -- its moment, NULL for none
CREATE TABLE trip_words (collection_id INTEGER NOT NULL, key TEXT NOT NULL,
  word TEXT NOT NULL,              -- as it was written; key: as the search folds it
  PRIMARY KEY (collection_id, key)) WITHOUT ROWID;
"""

# v11: `picture = false` in overrides.toml (D-119); pictures.py
SCHEMA_V11 = "ALTER TABLE videos ADD COLUMN no_picture INTEGER NOT NULL DEFAULT 0;"

# v12 (D-123): the zones that hide a night or a private place, with the true spot (nights.py;
# this file never leaves the computer); where each day of a route starts and ends, so nobody
# unpacks a line to know it; the minutes of a new stream that wait, JSON [[from, to], ...],
# NULL while none has to (takeout.py).
SCHEMA_V12 = """
CREATE TABLE hidden_zones (id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('night','private')),
  spot_lng REAL NOT NULL, spot_lat REAL NOT NULL,
  reach REAL NOT NULL,             -- km around the spot that are surely inside
  lng REAL NOT NULL, lat REAL NOT NULL, km REAL NOT NULL,
  used INTEGER NOT NULL DEFAULT 1);
ALTER TABLE geo_routes ADD COLUMN ends TEXT;
ALTER TABLE videos ADD COLUMN held TEXT;
"""

# v13 (D-129): the corrections the index put over the captions of a video, JSON (fixes.py); and
# when `index` and `export` last began, so the admin's desk knows what the site already shows.
SCHEMA_V13 = """
ALTER TABLE videos ADD COLUMN fixes TEXT;
CREATE TABLE runs (what TEXT PRIMARY KEY, began REAL NOT NULL, of_index REAL) WITHOUT ROWID;
"""

# v14 (D-137): fingerprint of the chapters that a file in data/chapters/ gave this video
# (chapters.py); NULL: the chapters are YouTube's.
SCHEMA_V14 = "ALTER TABLE videos ADD COLUMN chapters_sha1 TEXT;"


# v15 (D-143): counters, from data/diary/counters.toml; `counts` holds what a person confirmed.
# `counted` keeps where the words of a counter stand, as JSON seconds, for each stream that was
# read; a stream whose words change is read again, so a trigger forgets what was found in it.
SCHEMA_V15 = """
CREATE TABLE counters (seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  words TEXT NOT NULL,             -- JSON list, as written
  every INTEGER NOT NULL,          -- 1: each mention counts
  collection_id INTEGER,           -- NULL: all streams
  show INTEGER NOT NULL);          -- 1: on the site
CREATE TABLE counts (counter TEXT NOT NULL, video_id INTEGER NOT NULL, t INTEGER NOT NULL,
  PRIMARY KEY (counter, video_id, t)) WITHOUT ROWID;
CREATE TABLE counted (query TEXT NOT NULL, video_id INTEGER NOT NULL, at TEXT NOT NULL,
  PRIMARY KEY (query, video_id)) WITHOUT ROWID;
CREATE INDEX counted_by_video ON counted(video_id);
CREATE TRIGGER counted_new AFTER INSERT ON tokens BEGIN
  DELETE FROM counted WHERE video_id=NEW.video_id; END;
CREATE TRIGGER counted_other AFTER UPDATE ON tokens BEGIN
  DELETE FROM counted WHERE video_id=NEW.video_id; END;
CREATE TRIGGER counted_gone AFTER DELETE ON tokens BEGIN
  DELETE FROM counted WHERE video_id=OLD.video_id; END;
"""

# v16 (D-144): the words that a year's page shows, from data/diary/trips.toml (recap.py)
SCHEMA_V16 = """
CREATE TABLE year_words (year TEXT NOT NULL, key TEXT NOT NULL, word TEXT NOT NULL,
  PRIMARY KEY (year, key)) WITHOUT ROWID;
"""


# v17 (D-146): a fan's map. pin = 1: the moment came from one, so its trip can have a dashed
# way; geo_beds = the places where somebody slept (1) or a person said that nobody did (0);
# marked_by = who made the map, NULL when nobody asked them
SCHEMA_V17 = """
ALTER TABLE geo_anchors ADD COLUMN pin INTEGER NOT NULL DEFAULT 0;
ALTER TABLE collections ADD COLUMN marked_by TEXT;
CREATE TABLE geo_beds (collection_id INTEGER NOT NULL, name TEXT NOT NULL, lat REAL NOT NULL,
  lng REAL NOT NULL, bed INTEGER NOT NULL, PRIMARY KEY (collection_id, name, lat, lng)) WITHOUT ROWID;
"""

# v18 (D-159): what a person checked about a stream, from data/checks/ (checks.py)
SCHEMA_V18 = """
CREATE TABLE checks (video_id INTEGER NOT NULL, point TEXT NOT NULL, day TEXT NOT NULL,
  by TEXT NOT NULL, was TEXT NOT NULL, PRIMARY KEY (point, video_id)) WITHOUT ROWID;
"""

# v19 (D-160): where the local model thinks a stream was (reading.py). A proposal: no export reads it
SCHEMA_V19 = """
CREATE TABLE read_where (video_id INTEGER PRIMARY KEY, country TEXT NOT NULL, crossed TEXT NOT NULL,
  certainty TEXT NOT NULL, t INTEGER, said TEXT, asked TEXT NOT NULL, maker TEXT NOT NULL);
"""

# v20 (T-116): what the local model says happened in a stream (happened.py), for the desk alone. A
# line can name a hotel: no export reads these tables
SCHEMA_V20 = """
CREATE TABLE happened (video_id INTEGER NOT NULL, t INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('happened','challenges')), what TEXT NOT NULL,
  status TEXT NOT NULL,            -- of a challenge: done, failed or open; else ''
  said TEXT NOT NULL,              -- the captions there
  refused INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (video_id, t, kind, what)) WITHOUT ROWID;
CREATE TABLE read_happened (video_id INTEGER PRIMARY KEY, day TEXT NOT NULL, parts INTEGER NOT NULL,
  asked TEXT NOT NULL, maker TEXT NOT NULL);
"""

# v21 (D-164): the towns of each stream, from data/diary/towns.toml
SCHEMA_V21 = """
CREATE TABLE towns (video_id INTEGER NOT NULL, country TEXT NOT NULL, name TEXT NOT NULL,
  lat REAL NOT NULL, lon REAL NOT NULL, PRIMARY KEY (video_id, country, name)) WITHOUT ROWID;
"""

# v22 (T-127): the lines in which somebody may say what they want to do one day (wishes.py), for the
# desk alone, and what was read of each stream. No export reads these tables
SCHEMA_V22 = """
CREATE TABLE wished (video_id INTEGER NOT NULL, t INTEGER NOT NULL, country TEXT NOT NULL, text TEXT NOT NULL,
  strong INTEGER NOT NULL, PRIMARY KEY (video_id, t)) WITHOUT ROWID;
CREATE TABLE read_wished (video_id INTEGER PRIMARY KEY, seen TEXT NOT NULL);
"""


# v23 (D-170): a random value that never leaves this computer; the site's ids of counters are made with it
def _schema_v23(conn):
    conn.execute("CREATE TABLE site_secret (value TEXT NOT NULL)")
    conn.execute("INSERT INTO site_secret VALUES (?)", (secrets.token_hex(16),))


# v24 (D-191): the days on which a scan that nobody trusts did not list a video, as JSON; a scan that lists it empties them
SCHEMA_V24 = "ALTER TABLE videos ADD COLUMN missed TEXT;"

# v25 (D-197, D-198): the ten pictures of each day of the game (guess.py), a day that was drawn stays as it is, with 10 to 19 for the game by distance (D-236); and
# what the site showed (0) and kept back (1) when the pictures of the team page were made (shots.py)
SCHEMA_V25 = """
CREATE TABLE guess_days (day TEXT NOT NULL, n INTEGER NOT NULL, video_id INTEGER NOT NULL, country TEXT NOT NULL,
  PRIMARY KEY (day, n)) WITHOUT ROWID;
CREATE TABLE team_pictures (number INTEGER PRIMARY KEY, back INTEGER NOT NULL);
"""

# v26 (D-227 to D-229): streams that YouTube does not have. `unlisted`: the file that brought such a stream does not name
# it any more. `source`: who said a town, "" for a person here. `recordings`: a stream at Twitch or Kick; `began`: its
# first second, since 1970; `shifts`: how a second of the video becomes one of the recording, [] when nobody knows; `closed`: for subscribers; `missed`: lists in a row without it
SCHEMA_V26 = """
ALTER TABLE videos ADD COLUMN unlisted INTEGER NOT NULL DEFAULT 0;
ALTER TABLE towns ADD COLUMN source TEXT NOT NULL DEFAULT '';
CREATE TABLE recordings (place TEXT NOT NULL CHECK (place IN ('twitch','kick')), native TEXT NOT NULL, video_id INTEGER NOT NULL,
  began INTEGER, shifts TEXT NOT NULL, closed INTEGER NOT NULL DEFAULT 0, missed INTEGER NOT NULL DEFAULT 0, gone INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (place, native, video_id)) WITHOUT ROWID;
"""

# v27 (D-232): the borders that a stream crosses, each from its second, out of places.toml
SCHEMA_V27 = """
CREATE TABLE borders (video_id INTEGER NOT NULL, t INTEGER NOT NULL, gone TEXT NOT NULL, came TEXT NOT NULL,
  PRIMARY KEY (video_id, t)) WITHOUT ROWID;
"""

# v28 (D-278): what was said and drawn by hand about the way between the stops of a day, out of
# by-hand.geojson; a route that was drawn by hand as a whole day is marked as such
SCHEMA_V28 = """
ALTER TABLE geo_routes ADD COLUMN hand INTEGER NOT NULL DEFAULT 0;
CREATE TABLE geo_ways (collection_id INTEGER NOT NULL, day INTEGER NOT NULL, hand TEXT NOT NULL,
  PRIMARY KEY (collection_id, day)) WITHOUT ROWID;
"""

# v29 (D-283): the trips that nobody marked, out of found.toml: 1 = found, 2 = and somebody said it is right;
# `ko` is the name in Korean, `auto` the country of a trip that nobody named
SCHEMA_V29 = """
ALTER TABLE collections ADD COLUMN found INTEGER NOT NULL DEFAULT 0;
ALTER TABLE collections ADD COLUMN ko TEXT;
ALTER TABLE collections ADD COLUMN auto TEXT;
"""


def ran(conn, what, began):
    """Note that `what` ('index' or 'export') went through; `began` = time.time() at its start."""
    with conn:
        conn.execute("INSERT OR REPLACE INTO runs (what, began, of_index) VALUES (?, ?, "
                     "(SELECT began FROM runs WHERE what='index'))", (what, began))


def _schema_v12(conn):
    for statement in SCHEMA_V12.split(";\n"):      # executescript would end the transaction
        conn.execute(statement)
    for cid, day, blob in conn.execute("SELECT collection_id, day, geojson FROM geo_routes").fetchall():
        lines = json.loads(zlib.decompress(blob))["coordinates"]
        conn.execute("UPDATE geo_routes SET ends=? WHERE collection_id=? AND day=?",
                     (json.dumps(nights.ends_of(lines)), cid, day))


# MIGRATIONS[n] takes user_version n -> n+1; a step is a SQL script or a callable(conn)
MIGRATIONS = [SCHEMA_V1, SCHEMA_V2, _schema_v3, SCHEMA_V4, SCHEMA_V5, SCHEMA_V6,
              SCHEMA_V7, SCHEMA_V8, SCHEMA_V9, SCHEMA_V10, SCHEMA_V11,
              _schema_v12, SCHEMA_V13, SCHEMA_V14, SCHEMA_V15, SCHEMA_V16, SCHEMA_V17, SCHEMA_V18, SCHEMA_V19,
              SCHEMA_V20, SCHEMA_V21, SCHEMA_V22, _schema_v23, SCHEMA_V24, SCHEMA_V25, SCHEMA_V26, SCHEMA_V27, SCHEMA_V28, SCHEMA_V29]
SCHEMA_VERSION = len(MIGRATIONS)

FTS_DDL = ("CREATE VIRTUAL TABLE fts USING fts5(text, content='', contentless_delete=1,"
           " tokenize = \"unicode61 tokenchars ''''\")")


def _alone(path):
    """The database and data/ beside it are for their owner (D-171). An archive from before has them open;
    a link is left alone, for what it leads to may be meant for others."""
    path, opened = Path(path), []
    for p in (*sorted(path.parent.glob(path.name + "*")), *sorted(path.parent.glob("vodlore.toml*")), path.parent / "data"):
        try:
            mode = p.lstat().st_mode
            if not stat.S_ISLNK(mode) and mode & 0o077:
                p.chmod(mode & 0o700)
                opened.append(p.name)
        except OSError:                       # gone since, or another user's: then it is theirs to close
            continue
    if opened:
        own = [n for n in opened if not any(n.startswith(f"{x}{c}") for x in opened for c in ".-")]
        copies = f" and {len(opened) - len(own)} copies or side files of them" if len(own) < len(opened) else ""
        print(f"{path.parent}: other users of this computer could read {', '.join(own)}{copies}, where every private place stands; "
              f"now only you can", file=sys.stderr)


def connect(path):
    """Open (and auto-migrate) an archive DB."""
    new = not Path(path).exists()
    conn = sqlite3.connect(path)
    if new:
        os.chmod(path, 0o600)
    else:
        _alone(path)
        _own_parts(conn, path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    migrate(conn)
    return _checked(conn, path)


# What SQLite writes in front of the text of a table or an index, whoever made it.
TABLE = re.compile(r"CREATE (TABLE|INDEX|UNIQUE INDEX) ")


def _own_parts(conn, path):
    """A trigger runs with the first write, so after a yes to what the question showed that can be something else a
    moment later (D-221), and so can a column that is computed from the others. Only the triggers in MIGRATIONS and the word
    index may be there, word for word, and no such column. The text of a part is asked and not the kind that
    stands beside it, which whoever made the file can write as they like."""
    for name, sql in conn.execute("SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL").fetchall():
        if not TABLE.match(str(sql)) and sql != FTS_DDL and not any(str(sql) in step for step in MIGRATIONS if isinstance(step, str)):
            conn.close()
            what, drop = ("a virtual table", "DROP TABLE") if str(sql).startswith("CREATE VIRTUAL TABLE ") else ("a trigger or a view", "DROP TRIGGER or DROP VIEW")
            raise SystemExit(f"{path}: it has {what} that this program does not make: {str(name)[:80]!r}. Such a part changes what stands in the "
                             f"database while it is used. Is this archive from somebody else? In your own one, take it out with sqlite3: {drop}")
    computed = conn.execute("SELECT t.name, x.name FROM pragma_table_list t, pragma_table_xinfo(t.name) x "
                            "WHERE t.schema='main' AND t.type<>'virtual' AND x.hidden IN (2, 3)").fetchone()
    if computed:
        conn.close()
        raise SystemExit(f"{path}: the table {str(computed[0])[:80]!r} has a column that is computed from the others: {str(computed[1])[:80]!r}. This program makes none, and "
                         "it can say something else after each change. Is this archive from somebody else? In your own one, take it out with sqlite3: ALTER TABLE ... DROP COLUMN")


def _checked(conn, path):
    """An id becomes the name of files. SQLite's length() and GLOB end at a zero byte, so the bytes are counted, and none may be zero."""
    (strange,) = conn.execute("SELECT COUNT(*) FROM videos WHERE LENGTH(CAST(youtube_id AS BLOB)) IS NOT 11 OR (youtube_id GLOB '*[^-A-Za-z0-9_]*' "
                              "AND youtube_id NOT GLOB '[0-9][0-9][0-9][0-9][0-9][0-9].[a-z0-9][a-z0-9][a-z0-9][a-z0-9]') "
                              "OR instr(CAST(youtube_id AS BLOB), x'00')").fetchone()
    if strange:
        conn.close()
        raise SystemExit(f"{path}: {strange} stream(s) with an id that YouTube does not give. This program writes none. Is this archive from somebody else?")
    return conn


def _still(path):
    """The database as it lies there: SQLite makes no file beside it and changes nothing."""
    try:
        conn = sqlite3.connect(f"{Path(path).absolute().as_uri()}?mode=ro&immutable=1", uri=True)
        conn.execute("PRAGMA trusted_schema=OFF")
        return conn, conn.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.DatabaseError as e:
        raise SystemExit(f"{path}: {e}")


def unfinished(path):
    """The program that wrote this database last did not close it, so a part of it still lies in a file beside it."""
    return any(p.is_symlink() or p.exists() and p.stat().st_size for p in (path.with_name(path.name + end) for end in ("-wal", "-journal")))


def touched(path):
    """Why connect() would change something at `path`, as a sentence; None where look() can read it as it is."""
    path = Path(path)
    if path.is_symlink():
        return f"{path.name} is a link to {os.path.realpath(path)}, and to open it changes that file"
    if not path.is_file():
        return None
    if unfinished(path):
        return f"{path.name} was not closed the last time, and to open it finishes that"
    conn, version = _still(path)
    conn.close()
    return f"{path.name} is of version {version}, and to open it makes version {SCHEMA_VERSION} of it" if version < SCHEMA_VERSION else None


def look(path):
    """connect() for an archive that nobody said yes to (D-199): it is read and nothing of it is changed."""
    if not Path(path).is_file():
        raise SystemExit(f"{path}: there is no such database")
    conn, version = _still(path)
    if version > SCHEMA_VERSION:
        conn.close()
        raise SystemExit(f"archive.db is schema v{version}, this vodlore knows only v{SCHEMA_VERSION} - upgrade vodlore, never downgrade the DB")
    _own_parts(conn, path)
    return _checked(conn, path)


def migrate(conn):
    (version,) = conn.execute("PRAGMA user_version").fetchone()
    if version > SCHEMA_VERSION:
        raise SystemExit(f"archive.db is schema v{version}, this vodlore knows only "
                         f"v{SCHEMA_VERSION} - upgrade vodlore, never downgrade the DB")
    for v in range(version, SCHEMA_VERSION):
        step = MIGRATIONS[v]
        with conn:  # one transaction per migration step
            if callable(step):
                step(conn)
            else:
                conn.executescript(step)
            conn.execute(f"PRAGMA user_version = {v + 1}")


def apply_visibility(conn, cfg):
    """Settle `off_site` for every video (D-104). A change marks the video for export, so a
    stream deleted on YouTube leaves the site, and comes back when it returns or when
    `[site] keep_removed` is set. Returns the number of videos that changed."""
    want = "(hidden=1 OR unlisted=1" + ("" if cfg.site.get("keep_removed") else
                          " OR yt_removed_at IS NOT NULL") + ")"
    with conn:
        return conn.execute(f"UPDATE videos SET off_site={want}, export_dirty=1 "
                            f"WHERE off_site IS NOT {want}").rowcount


def fts_supported():
    """Probe: FTS5 with contentless_delete (SQLite >= 3.43). Trial-create in memory -
    version check alone misses builds compiled without FTS5."""
    if sqlite3.sqlite_version_info < (3, 43, 0):
        return False
    try:
        probe = sqlite3.connect(":memory:")
        probe.execute(FTS_DDL)
        probe.close()
        return True
    except sqlite3.OperationalError:
        return False


def create_fts(conn):
    conn.execute(FTS_DDL)
    conn.commit()


def has_fts(conn):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='fts'").fetchone() is not None


def write_if_changed(path, data):
    """Write bytes only when content differs; returns True if written.
    The export sha gate (M3) - kept here so init/docs can rely on it early."""
    path = Path(path)
    if path.exists() and hashlib.sha1(path.read_bytes()).digest() == hashlib.sha1(data).digest():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return True


_LIVE = ("was_live", "is_live", "post_live")


def text_of(v, most=300):
    """A text of an info.json as one line without signs that do something; None when it is no text."""
    return " ".join("".join(c for c in v if c.isprintable() or c.isspace() or c in JOINERS).split())[:most] if isinstance(v, str) else None


def number_of(v, below=10 ** 6):
    """A number of an info.json from 0 to `below`, None for all else: NaN, a word, 400 digits."""
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < below else None


MAX_INFO = 64 << 20                   # bytes of an info.json; one of a long stream has about 10 MB


def read_info(path):
    """The object in an info.json. It can come from anybody: no pipe, nothing endless, and an object, or a ValueError."""
    try:
        info = json.loads(archive.plain_bytes(path, MAX_INFO))
    except RecursionError as e:
        raise ValueError("it is nested without an end") from e
    if not isinstance(info, dict):
        raise ValueError("it is no object")
    return info


def of_info(info):
    """(title, channel_id, channel_name, duration) of an info.json or of a line of a scan."""
    return (text_of(info.get("title")) or None, text_of(info.get("channel_id")), text_of(info.get("channel") or info.get("uploader")), number_of(info.get("duration")))


def stream_date_from_info(info):
    """(stream_ts, stream_date, date_source) from a yt-dlp info dict - the part of
    the date chain that needs metadata (D-038; the title date ranks above it and is
    applied by apply_title_dates).

    release_timestamp, or a timestamp on a video that was a live stream -> 'stream'.
    A bare timestamp on an UPLOADED file is the upload time -> 'upload-approx': a
    VOD re-upload channel would otherwise date every stream to its upload day.
    upload_date alone -> 'upload-approx'; nothing -> all-NULL ("undated" bucket).
    Dates are UTC; a stream crossing midnight dates to its START timestamp.
    stream_ts is kept either way (age basis for the young-'none' caption retry).
    date_override is NOT applied here - it lives in its own column and wins at
    query/export time (COALESCE), so removing an override needs no re-derive.
    """
    rel, ts = (number_of(info.get(k), below=2 ** 32) for k in ("release_timestamp", "timestamp"))      # until 2106
    if rel is not None or ts is not None:
        t = int(rel if rel is not None else ts)
        live = (rel is not None or info.get("was_live")
                or info.get("live_status") in _LIVE)
        day = datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d")
        return t, day, "stream" if live else "upload-approx"
    upload = info.get("upload_date")  # 'YYYYMMDD'
    if isinstance(upload, str) and re.fullmatch(r"[0-9]{8}", upload):
        with contextlib.suppress(ValueError):          # no such day
            return None, _date.fromisoformat(upload).isoformat(), "upload-approx"
    return None, None, None


# A date leads or ends the title, separators required: "2017 05 14 - Lake walk",
# "BACK AT THE HARBOUR 2023 08 14", also in brackets, with the month's English name, or
# before "Part 2" (D-120). A date in the middle is not trusted, and "1/8/2024" is not read:
# it is January in one country and August in another.
_MONTHS = ("jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
           "sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?")
_SHORT = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_DAY = r"(?P<d>\d{1,2})(?:st|nd|rd|th)?"
_YMD = r"(?P<y>20\d\d)[ ._/-](?P<m>\d\d)[ ._/-](?P<d>\d\d)(?!\d)"
_END = r"\s*[\])\u3011]?(?:[\s\-,|]*[\[(]?\s*part\s*\d+(?:\s*(?:/|of)\s*\d+)?\s*[\])]?)?\s*$"
_TITLE_DATES = [re.compile(x, re.I) for x in (
    r"^\s*[\[(\u3010]?\s*" + _YMD,
    r"(?<!\d)" + _YMD + _END,
    rf"(?<![a-z])(?P<m>{_MONTHS})\.?\s+{_DAY},?\s+(?P<y>20\d\d)" + _END,
    rf"(?<!\d){_DAY}\s+(?P<m>{_MONTHS})\.?,?\s+(?P<y>20\d\d)" + _END)]
_TITLE_DATE_MIN_YEAR = 2005  # YouTube's first year; older is not a recording date


def title_date(title):
    """Recording date ('YYYY-MM-DD') written at the start or end of a title, or
    None. Must be a real calendar date; no guessing from partial dates."""
    m = next(filter(None, (x.search(title or "") for x in _TITLE_DATES)), None)
    if not m:
        return None
    month = m["m"] if m["m"].isdigit() else _SHORT.index(m["m"][:3].lower()) + 1
    try:
        d = _date(int(m["y"]), int(month), int(m["d"]))
    except ValueError:
        return None
    return d.isoformat() if d.year >= _TITLE_DATE_MIN_YEAR else None


def apply_title_dates(conn, cfg, root, only_id=None, today=None):
    """Make the title date the recording date wherever a title carries a plausible
    one (D-038: date_override > title > stream > upload-approx). Idempotent; runs
    beside overrides.apply in every mutating command, so unfetched rows get dates
    with no network call. Returns the number of rows changed.

    Guard: a recording cannot be dated after its upload (one day of slack for the
    streamer's timezone running ahead of UTC), nor after tomorrow when the upload
    time is unknown. A row that WAS title-dated and no longer qualifies (title
    edited, feature switched off) falls back to its info.json, else to undated."""
    today = today or datetime.now(timezone.utc).date()
    rows = conn.execute(
        "SELECT id, title, stream_ts, stream_date, date_source, info_path FROM videos WHERE youtube_id NOT GLOB '*.*'"     # D-227: those have their day from the file
        + (" AND id=?" if only_id is not None else ""),
        (only_id,) if only_id is not None else ()).fetchall()
    changed = 0
    for vid, title, stream_ts, cur_date, cur_src, info_path in rows:
        td = title_date(title) if cfg.title_date else None
        if td:
            uploaded = (datetime.fromtimestamp(stream_ts, tz=timezone.utc).date()
                        if stream_ts is not None else today)
            if _date.fromisoformat(td) > uploaded + timedelta(days=1):
                td = None
        if td:
            want = (td, "title")
        elif cur_src == "title":
            want = (None, None)
            if info_path:
                try:
                    info = read_info(archive.own_file(root, info_path))
                    want = stream_date_from_info(info)[1:]
                except (OSError, ValueError):
                    pass
        else:
            continue
        if (cur_date, cur_src) != want:
            conn.execute("UPDATE videos SET stream_date=?, date_source=?, export_dirty=1 "
                         "WHERE id=?", (*want, vid))
            changed += 1
    if changed:
        conn.commit()
    return changed
