"""Read-only inspection commands (M1) - status counts, videos listing, check doctor.

The videos listing is the M1 acceptance surface: title (LIKE over effective
title + chapters) x time (effective stream_date) queries from the CLI.
Effective values: COALESCE(title_override, title), COALESCE(date_override,
stream_date) - overrides win everywhere, including here.
"""

import collections, concurrent.futures, contextlib, gc, json, os, shutil, subprocess, sys, zlib
from pathlib import Path

from . import fixes, geo, nights, translate, trust
from .ui import warn

EFF_DATE = "COALESCE(date_override, stream_date)"
EFF_TITLE = "COALESCE(title_override, title)"
MANY = 60  # streams to look through before helper processes are worth their start
HELPERS = 6
NOTHING = zlib.compress(b"[]")  # the words of a stream that has none stored


def status(conn, root=None, cfg=None):
    """Pipeline + date-source counts per DESIGN.md (curation stats land M3)."""
    def one(cond):
        return conn.execute(f"SELECT count(*) FROM videos WHERE {cond}").fetchone()[0]

    print(f"videos: {one('1=1')} total, {one('yt_removed_at IS NOT NULL')} removed "
          f"from YouTube, {one('hidden=1')} hidden, "
          f"{one('local_path IS NOT NULL')} with local VODs")
    print(f"meta:   {one('meta_fetched_at IS NOT NULL')} fetched, "
          f"{one('meta_fetched_at IS NULL')} pending")
    counts = dict(conn.execute("SELECT subs_status, count(*) FROM videos GROUP BY 1"))
    print("subs:   " + ", ".join(f"{counts.get(s, 0)} {s}" for s in
                                 ("fetched", "pending", "none", "error", "unavailable")))
    heard, hours = conn.execute("SELECT count(*) FILTER (WHERE subs_path LIKE 'data/heard/%' AND subs_status='fetched'), "
                                "sum(duration) FILTER (WHERE subs_status='none' AND off_site=0) FROM videos").fetchone()
    if heard:
        print(f"heard:  {heard} of the fetched have their words from `vodlore listen`; {(hours or 0) / 3600:,.0f} hours without words are left")
    n_title = one("date_override IS NULL AND date_source='title'")
    n_stream = one("date_override IS NULL AND date_source='stream'")
    n_approx = one("date_override IS NULL AND date_source='upload-approx'")
    print(f"dates:  {one('date_override IS NOT NULL')} override, {n_title} title, "
          f"{n_stream} stream, {n_approx} upload-approx, "
          f"{one(EFF_DATE + ' IS NULL')} undated")
    # index-dirty only counts rows that actually HAVE subs to index (rev 8)
    n_idx = one("index_dirty=1 AND subs_status='fetched'")
    print(f"index:  {n_idx} dirty; export: {one('export_dirty=1')} dirty")

    if root is not None and (n := translate.counts(conn, root)):
        words = {"made": "made", "stale": "with a changed original", "hand": "edited by hand",
                 "unknown": "of a video not in the archive"}
        print("translated: " + ", ".join(f"{n[k]} {w}" for k, w in words.items() if k in n))

    trips, tags = (conn.execute(
        "SELECT count(*) FROM collections WHERE kind=?", (k,)).fetchone()[0]
        for k in ("trip", "tag"))
    in_col = one("id IN (SELECT video_id FROM video_collections)")
    n_rev = one("reviewed=1 AND id NOT IN (SELECT video_id FROM video_collections)")
    n_todo = one(TODO_WHERE)
    print(f"curate: {trips} trips + {tags} tags; {in_col} in collections, "
          f"{n_rev} reviewed-only, {n_todo} todo (see `vodlore todo`)")
    if n_todo:
        by_year = conn.execute(
            f"SELECT COALESCE(substr({EFF_DATE}, 1, 4), 'undated') y, count(*) "
            f"FROM videos WHERE {TODO_WHERE} GROUP BY y ORDER BY y='undated', y DESC"
        ).fetchall()
        print("        todo by year: " + " | ".join(f"{y}: {n}" for y, n in by_year))
    for yid, title, _, f in fixes.lost(conn):
        warn(f"{fixes.DIR}/{yid}.toml: \"{f.was}\" does not stand at {fixes.clock(f.at)} any more - not corrected ({title})")
    if cfg is not None:
        _safety(conn, cfg)


def _safety(conn, cfg):
    """What the site keeps back now, and what it does not because somebody switched it off."""
    zones = dict(conn.execute("SELECT kind, count(*) FROM hidden_zones WHERE used=1 GROUP BY kind"))
    waiting = geo.fresh(conn, geo.place_limit(cfg))
    hold, held = geo.held(conn, cfg), {vid for vid, h in conn.execute("SELECT id, held FROM videos WHERE held IS NOT NULL") if json.loads(h)["spans"]}
    print(f"safety: {zones.get('night', 0) if nights.on(cfg) else 0} nights and {zones.get('private', 0)} private places "
          f"hidden; places of {len(waiting)} streams wait; what is said about hotels waits in {len(held - hold.stay)} and stays hidden in {len(held & hold.stay)}")
    for sentence in geo.loud(cfg):
        warn(sentence)


TODO_WHERE = ("hidden=0 AND reviewed=0 "
              "AND id NOT IN (SELECT video_id FROM video_collections)")


def todo(conn, year=None):
    """The cleanup scoreboard: unreviewed videos, effective-year -> month, newest
    first. Done-state = empty todo, NOT everything-in-a-collection ('reviewed =
    true' in overrides.toml marks \"seen, deliberately in no collection\")."""
    where, params = [TODO_WHERE], []
    if year:
        where.append(f"{EFF_DATE} LIKE ?")
        params.append(f"{year}-%")
    rows = conn.execute(
        f"SELECT youtube_id, {EFF_DATE} AS d, {EFF_TITLE}, duration FROM videos "
        f"WHERE {' AND '.join(where)} ORDER BY d IS NULL, d DESC, id", params).fetchall()
    last_month = object()
    for yid, date, title, dur in rows:
        month = (date or "undated")[:7]
        if month != last_month:
            n = sum(1 for _, d2, *_ in rows if (d2 or "undated")[:7] == month)
            print(f"\n{month}  ({n} unreviewed)")
            last_month = month
        d = int(dur or 0)
        print(f"  {yid} {date or 'undated':<10} {d // 3600}:{d % 3600 // 60:02d}  "
              f"{title or '(no title)'}")
    print(f"\n{len(rows)} video(s) to review - add to a collection toml, or mark "
          f"reviewed=true in data/overrides.toml", file=sys.stderr)
    return len(rows)


def videos(conn, title=None, year=None, date_range=None, undated=False, limit=None):
    """List videos filtered on the title/time axes; newest first, undated last."""
    where, params = [], []
    if title:
        where.append(f"({EFF_TITLE} LIKE ? OR EXISTS (SELECT 1 FROM chapters c "
                     f"WHERE c.video_id = videos.id AND c.title LIKE ?))")
        params += [f"%{title}%"] * 2
    if year:
        where.append(f"{EFF_DATE} LIKE ?")
        params.append(f"{year}-%")
    if date_range:
        a, _, b = date_range.partition("..")
        if not (a and b):
            raise SystemExit(f"--date wants A..B (e.g. 2024-03-01..2024-03-21), got {date_range!r}")
        where.append(f"{EFF_DATE} BETWEEN ? AND ?")
        params += [a, b]
    if undated:
        where.append(f"{EFF_DATE} IS NULL")
    sql = (f"SELECT id, {EFF_DATE}, {EFF_TITLE}, duration, hidden, yt_removed_at "
           f"FROM videos" + (" WHERE " + " AND ".join(where) if where else "")
           + f" ORDER BY {EFF_DATE} IS NULL, {EFF_DATE} DESC, id"
           + (f" LIMIT {int(limit)}" if limit else ""))
    rows = conn.execute(sql, params).fetchall()
    for vid, date, tit, dur, hidden, removed in rows:
        d = int(dur or 0)
        mark = ("H" if hidden else "") + ("R" if removed else "")
        print(f"{vid:>6} {date or 'undated':<10} {d // 3600}:{d % 3600 // 60:02d} "
              f"{mark:<2} {tit or '(no title)'}")
    print(f"{len(rows)} video(s)", file=sys.stderr)
    return len(rows)


def _of_time(conn, ids, year, date_range):
    """[(id, youtube_id, date, subs_path)] of those videos in the year or range, oldest first."""
    where, params = ["id IN (%s)" % ",".join("?" * len(ids))], list(ids)
    if year:
        where.append(f"{EFF_DATE} LIKE ?")
        params.append(f"{year}-%")
    if date_range:
        a, _, b = date_range.partition("..")
        if not (a and b):
            raise SystemExit(f"--date wants A..B, got {date_range!r}")
        where.append(f"{EFF_DATE} BETWEEN ? AND ?")
        params += [a, b]
    return conn.execute(
        f"SELECT id, youtube_id, {EFF_DATE}, subs_path FROM videos WHERE {' AND '.join(where)} "
        f"ORDER BY {EFF_DATE} IS NULL, {EFF_DATE}, id", params).fetchall()


def search_translated(conn, cfg, query, year=None, date_range=None, limit=None, lang=None):
    """Like `search`, over the translated tracks (D-093): a line per hit, its original under
    it. `lang` is the language that was spoken."""
    from . import translated
    from .subs import base_lang, fmt_ts, track_lang

    total = 0
    for (into,) in conn.execute("SELECT DISTINCT lang FROM tr_tokens ORDER BY lang").fetchall():
        ids = translated.candidates(conn, into, query)
        for vid, yid, date, subs_path in _of_time(conn, ids, year, date_range) if ids else ():
            spoken = track_lang(subs_path)
            if lang and spoken != base_lang(lang):
                continue
            for t, text, original in translated.matches(conn, vid, into, query):
                if limit and total >= limit:
                    break
                print(f"{yid} {date or 'undated':<10} {fmt_ts(t)}  [{into}] {text}\n"
                      f"{'':<37}[{spoken or '?'}] {original}")
                total += 1
    print(f"\n{total} line(s), translated by a program, not said"
          + (" (limit reached)" if limit and total >= limit else ""), file=sys.stderr)
    return total


def _said_in(job):
    """[(time, the words around)] of a query in one stored stream; runs in a helper process too."""
    from . import tokens as tokens_mod
    from .search import context, occurrences
    blob, query, pad = job
    words = tokens_mod.decode(blob)
    starts = [t for t, _ in words]
    return [(s, context(words, s, e, pad, starts)) for s, e in occurrences(words, query)]


def _look_in(jobs, many):
    """_said_in of every job, in order. Reading a stream is all arithmetic, so many of them go
    to a few processes, which are never far ahead of what was asked for (--limit)."""
    if not many:
        yield from map(_said_in, jobs)
        return
    helpers = min(HELPERS, os.cpu_count() or 1)
    with concurrent.futures.ProcessPoolExecutor(helpers, initializer=gc.disable) as pool:
        ahead = collections.deque()
        for job in jobs:
            ahead.append(pool.submit(_said_in, job))
            if len(ahead) >= 4 * helpers:
                yield ahead.popleft().result()
        while ahead:
            yield ahead.popleft().result()


def search(conn, cfg, query, year=None, date_range=None, limit=None, lang=None):
    """DB-backed word/phrase/alternation search: prefilter -> decode -> exact.
    Prints youtube_id / date / timestamp / context per occurrence. `lang` keeps
    videos whose indexed track is in that language (D-066), as the page's filter."""
    from .search import candidates
    from .subs import base_lang, fmt_ts, track_lang

    ids = candidates(conn, query)
    total = 0
    if ids:
        rows = [(vid, yid, date) for vid, yid, date, subs_path in _of_time(conn, ids, year, date_range)
                if not lang or track_lang(subs_path) == base_lang(lang)]

        def blobs():
            for vid, *_ in rows:
                found = conn.execute("SELECT blob FROM tokens WHERE video_id=?", (vid,)).fetchone()
                yield (found[0] if found else NOTHING, query, cfg.ctx_pad)     # none: not indexed yet (mid-pipeline)
        with contextlib.closing(_look_in(blobs(), len(rows) > MANY)) as said:
            for (_, yid, date), hits in zip(rows, said):
                for t, around in hits[:limit - total] if limit else hits:
                    print(f"{yid} {date or 'undated':<10} {fmt_ts(t)}  {around}")
                    total += 1
                if limit and total >= limit:
                    break
    print(f"\n{total} occurrence(s)" + (" (limit reached)" if limit and total >= limit
                                        else ""), file=sys.stderr)
    return total


def check(root, cfg=None, connect=None):
    """Doctor: config, overrides, DB, dirs, external tools, lock. `connect` opens the database. Returns the
    number of hard failures (CLI exit code) - warnings don't fail."""
    from . import archive, db, export, overrides
    root = Path(root)
    fails = 0

    def ok(topic, detail=""):
        print(f"  ok    {topic}" + (f": {detail}" if detail else ""))

    def warn(topic, detail):
        print(f"  WARN  {topic}: {detail}")

    def fail(topic, detail):
        nonlocal fails
        fails += 1
        print(f"  FAIL  {topic}: {detail}")

    try:
        cfg = cfg or archive.load_config(root / archive.CONFIG_NAME)
        export.site_colours(cfg)
        export.preview.links(cfg.site)
        export.preview.names(cfg.site)
        ok("vodlore.toml", "valid" + ("" if cfg.urls else " (no [channel] urls yet)"))
        if "orig" not in cfg.sub_lang:
            warn("sub_lang", f"{cfg.sub_lang!r} is a fixed language - streams spoken in "
                 f"another language get a machine TRANSLATION (throttled by YouTube: "
                 f"fetch halts on 429, and it is not what was said). Use \".*-orig\" "
                 f"for the original spoken language")
    except SystemExit as e:
        fail("vodlore.toml", str(e))

    ov = root / overrides.FILE
    if ov.exists():
        try:
            overrides._parse(ov)
            ok("overrides.toml", "valid")
        except overrides._Broken as e:
            fail("overrides.toml", str(e))
    else:
        ok("overrides.toml", "absent (fine)")

    from . import collections as collections_mod
    ctomls = sorted((root / collections_mod.DIR).glob("*.toml")) \
        if (root / collections_mod.DIR).is_dir() else []
    bad = 0
    for f in ctomls:
        try:
            if not collections_mod.SLUG_RE.match(f.stem):
                raise collections_mod._Broken("file name (the slug) must match "
                                              "[a-z0-9-]{1,64}")
            collections_mod._parse(f)
        except collections_mod._Broken as e:
            bad += 1
            fail(f"collections/{f.name}", str(e))
    if not bad:
        ok("collections", f"{len(ctomls)} toml(s) valid" if ctomls else "none (fine)")

    dbp = root / "archive.db"
    if not dbp.exists():
        fail("archive.db", "missing - run `vodlore init .` (in an EMPTY dir; "
                           "never rebuild an existing archive's DB)")
    else:
        try:
            conn = (connect or db.connect)(dbp)
            (integrity,) = conn.execute("PRAGMA integrity_check").fetchone()
            if integrity == "ok":
                ok("archive.db", f"schema v{db.SCHEMA_VERSION}, integrity ok, FTS "
                                 + ("on" if db.has_fts(conn) else "off"))
            else:
                fail("archive.db", f"integrity_check: {integrity} - restore from backup")
            for f in ctomls if not bad else ():
                data = collections_mod._parse(f)
                days = {e["youtube_id"]: e.get("day") for e in data.get("videos", [])}
                for yid, twin in collections_mod.absent_of(conn, data).items():
                    warn(f"collections/{f.name}", f"https://youtu.be/{yid} is not in the archive. " + (
                        f"Day {days[yid]} has https://youtu.be/{twin}, so this is probably an older upload of it: "
                        "delete its lines, and put the new id into the trip's places if they name the old one"
                        if twin else "Unlisted or private videos are not found by `discover`; one of another channel "
                        "is added with `collection seed --playlist ... --adopt`; or the id has a typo"))
            conn.close()
        except SystemExit as e:
            fail("archive.db", str(e))

    missing = [d for d in archive.DATA_DIRS if not (root / d).is_dir()]
    if missing:
        fail("data dirs", f"missing {', '.join(missing)}")
    else:
        ok("data dirs")

    if cfg and cfg.cookies:
        p = Path(cfg.cookies)
        if not p.is_file():
            fail("cookies", f"{p} missing - [ytdlp] cookies points nowhere")
        else:
            with p.open("rb") as f:                      # the settings name it, so it can be any file, however large
                head = f.read(200).lstrip()
            first = head.splitlines()[0].decode("utf-8", "replace") if head else ""
            if head[:1] in (b"[", b"{"):
                fail("cookies", f"{p} looks like a browser JSON export - yt-dlp needs "
                     f"Netscape format ('Get cookies.txt LOCALLY' extension, or "
                     f"yt-dlp --cookies-from-browser firefox)")
            elif first not in ("# Netscape HTTP Cookie File", "# HTTP Cookie File"):
                fail("cookies", f"{p} lacks the '# Netscape HTTP Cookie File' header "
                     f"yt-dlp requires - re-export in Netscape format")
            elif p.stat().st_mode & 0o077:
                warn("cookies", f"{p} readable by group/other - chmod 600 "
                     f"(these are live account tokens)")
            else:
                ok("cookies", f"{p.name} (Netscape)")

    for sentence in archive.git_tells(root):
        warn("git", sentence)
    if not trust.known(root):
        warn("trust", "not opened on this computer yet: the first command that writes asks whether it is yours, and a timer stops there. `vodlore trust` says it before")

    for tool, needed_for in (("yt-dlp", "discover/fetch + clip fetch"),
                             ("ffmpeg", "supercut")):
        path = shutil.which(tool)
        if not path:
            warn(tool, f"not on PATH - {needed_for} won't work until installed")
        else:
            v = subprocess.run([tool, "--version"], capture_output=True, text=True)
            ok(tool, v.stdout.split("\n")[0][:60] or path)

    lock = archive.Lock(root)
    if lock.path.exists() and lock.busy():
        warn("lock", f"held by running pid {lock.holder()} (a vodlore command is active)")

    print("check: all good" if fails == 0 else f"check: {fails} problem(s)")
    return fails
