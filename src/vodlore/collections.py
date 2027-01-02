"""Collections (M3) - data/collections/<slug>.toml import, seed, sync, suggestions.

Files-canonical, same safety contract as overrides.py: a broken toml is skipped
LOUDLY as a whole file (its collection keeps its previous DB state - never
deleted because of a parse error) and nothing is half-applied. Membership is
operator-curated; every seed variant writes SUGGESTIONS the operator edits -
sync appends commented lines and never touches curated entries.
"""

import datetime, difflib, json, re, time, tomllib
from pathlib import Path

from . import archive, db, diary, ui
from .fetch import RateLimitHalt, is_bot_challenge, run_ytdlp
from .tokenizer import fold

DIR = "data/collections"
SLUG_RE = re.compile(r"^[a-z0-9-]{1,64}$")
KNOWN_KEYS = {"title", "kind", "color", "sort", "sync", "playlist", "videos", "marked_by"}
VIDEO_KEYS = {"youtube_id", "day", "part"}
YID_RE = re.compile(r"[A-Za-z0-9_-]{11}")


class _Broken(Exception):
    pass


# --- import -------------------------------------------------------------------------

def import_all(conn, root, missing=None):
    """Sync all collection tomls into collections/video_collections.
    Returns (n_collections, n_memberships, n_broken). The set `missing` gets the ids the
    archive does not have, so that a trip's places do not report them again."""
    from . import found               # it reads the routes and the reports, which read this
    cdir = Path(root) / DIR
    files = sorted(cdir.glob("*.toml")) if cdir.is_dir() else []
    parsed, broken_slugs = {}, set()
    for f in files:
        slug = f.stem
        if not SLUG_RE.match(slug):
            ui.warn(f"{DIR}/{f.name}: file name is the slug and must match [a-z0-9-]{{1,64}} - "
                    f"rename the file; SKIPPED")
            broken_slugs.add(slug)
            continue
        try:
            parsed[slug] = _parse(f)
        except _Broken as e:
            ui.warn(f"{DIR}/{f.name}: {e} - file SKIPPED, its collection keeps its previous state")
            broken_slugs.add(slug)
    own = len(parsed)
    try:
        parsed |= _found(conn, root, parsed, broken_slugs)
    except diary.Broken as e:
        ui.warn(f"{found.FILE}: {e} - file SKIPPED, the trips of the last good file are kept")
        broken_slugs |= {s for (s,) in conn.execute("SELECT slug FROM collections WHERE found>0")} - set(parsed)

    with conn:
        # upsert valid collections by slug; delete only slugs neither valid nor
        # broken (a broken file must NOT delete its collection)
        for slug, data in parsed.items():
            conn.execute(
                """INSERT INTO collections (slug, title, kind, color, sort, marked_by, found, ko, auto)
                   VALUES (?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(slug) DO UPDATE SET title=excluded.title,
                     kind=excluded.kind, color=excluded.color, sort=excluded.sort,
                     marked_by=excluded.marked_by, found=excluded.found, ko=excluded.ko, auto=excluded.auto""",
                (slug, data.get("title") or slug, data.get("kind", "tag"),
                 data.get("color"), data.get("sort"), data.get("marked_by") or None,
                 data.get("found", 0), data.get("ko") or None, data.get("auto")))
        keep = list(parsed) + list(broken_slugs)
        gone = conn.execute(
            "SELECT id FROM collections WHERE slug NOT IN (%s)" % ",".join("?" * len(keep))
            if keep else "SELECT id FROM collections", keep).fetchall()
        for (cid,) in gone:
            conn.execute("UPDATE videos SET export_dirty=1 WHERE id IN "
                         "(SELECT video_id FROM video_collections WHERE collection_id=?)",
                         (cid,))
            conn.execute("DELETE FROM video_collections WHERE collection_id=?", (cid,))
            for table in ("geo_routes", "geo_ways", "geo_pois", "geo_anchors", "geo_beds"):  # no orphaned geo
                conn.execute(f"DELETE FROM {table} WHERE collection_id=?", (cid,))
            conn.execute("DELETE FROM collections WHERE id=?", (cid,))

        valid_cids = {slug: cid for slug, cid in conn.execute(
            "SELECT slug, id FROM collections WHERE slug IN (%s)"
            % ",".join("?" * len(parsed)), list(parsed))} if parsed else {}
        # diff scope = valid collections only - broken files' rows stay untouched
        old = {(v, c): (d, p) for v, c, d, p in conn.execute(
            "SELECT video_id, collection_id, day, part FROM video_collections")
            if c in set(valid_cids.values())}
        new = {}
        for slug, data in parsed.items():
            cid = valid_cids[slug]
            for entry in data.get("videos", []):
                row = conn.execute("SELECT id FROM videos WHERE youtube_id=?",
                                   (entry["youtube_id"],)).fetchone()
                if row is None:
                    continue
                new[(row[0], cid)] = (entry.get("day"), entry.get("part"))
            conn.execute("DELETE FROM video_collections WHERE collection_id=?", (cid,))
            if data.get("found"):
                continue                      # it is made of streams that are there
            absent = absent_of(conn, data)
            if missing is not None:
                missing.update(absent)
            twins = sum(1 for twin in absent.values() if twin)
            ui.warn_missing(f"{DIR}/{slug}.toml", absent, (
                f"{twins} probably an older upload, because another video of the same day is there: "
                f"delete the lines. " if twins else "")
                + "`vodlore check` says more about each")
        conn.executemany(
            "INSERT INTO video_collections (video_id, collection_id, day, part) "
            "VALUES (?,?,?,?)", ((v, c, d, p) for (v, c), (d, p) in new.items()))
        n_members = len(new)
        # dirty every video whose membership/day/part changed, either direction
        changed = {v for (v, _) in set(old) ^ set(new)}
        changed |= {v for k in set(old) & set(new) if old[k] != new[k] for v in (k[0],)}
        conn.executemany("UPDATE videos SET export_dirty=1 WHERE id=?",
                         ((v,) for v in changed))
    if parsed or broken_slugs:
        print(f"collections: {own} file(s), " + (f"{len(parsed) - own} found trips, " if len(parsed) > own else "") + f"{n_members} memberships"
              + (f", {len(broken_slugs)} SKIPPED" if broken_slugs else ""))
    return len(parsed), n_members, len(broken_slugs)


def _found(conn, root, files, broken):
    """{slug: what a file of it would say} for the trips of found.toml (D-283). A file of the same name takes its
    place, and a stream that somebody put into a trip is in no found one."""
    from . import found, takeout
    have = [b for b in found.read(root) if not b.get("no") and b["slug"] not in files and b["slug"] not in broken]
    if not have:
        return {}
    ids = dict(conn.execute("SELECT youtube_id, id FROM videos"))
    marked = {ids.get(e["youtube_id"]) for data in files.values() if data.get("kind") == "trip" for e in data.get("videos", [])}
    blocked = takeout.blocked_of(conn)
    return {b["slug"]: {"title": takeout.clean(found.title_of(b), blocked), "kind": "trip", "videos": mine, "found": 2 if b.get("checked") else 1,
                        "ko": takeout.clean(b.get("ko"), blocked), "auto": None if b.get("title") else f"{b['country']} {b['from'][:7]}"}
            for b in have if (mine := found.members(conn, b, marked))}


def absent_of(conn, data):
    """{youtube id: the video that seems to have replaced it, or None} for the entries of one
    collection file whose video the archive does not have. A stream that was uploaded again
    leaves its first upload behind, unlisted: same day and part, another id."""
    have = {y for (y,) in conn.execute("SELECT youtube_id FROM videos")}
    videos = data.get("videos", [])
    there = [e for e in videos if e["youtube_id"] in have and e.get("day") is not None]

    def same(a, b):
        parts = a.get("part"), b.get("part")
        return a["day"] == b.get("day") and (parts[0] == parts[1] or None in parts)

    return {e["youtube_id"]: next((t["youtube_id"] for t in there if same(t, e)), None)
            for e in videos if e["youtube_id"] not in have}


def _parse(path):
    try:
        return parse_text(archive.plain_bytes(path, archive.MAX_SETTINGS).decode("utf-8"))        # `check` reads it without a yes
    except ValueError as e:
        raise _Broken(f"invalid TOML - {e}")


def parse_text(text):
    try:
        raw = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, RecursionError) as e:
        raise _Broken(f"invalid TOML - {e}")
    for k in raw:
        if k not in KNOWN_KEYS:
            hint = difflib.get_close_matches(k, KNOWN_KEYS, 1)
            raise _Broken(f"unknown key '{k}'"
                          + (f" - did you mean '{hint[0]}'?" if hint else ""))
    if raw.get("kind", "tag") not in ("trip", "tag"):
        raise _Broken(f"kind must be 'trip' or 'tag', got {raw.get('kind')!r}")
    if not isinstance(raw.get("marked_by", ""), str):
        raise _Broken("marked_by is the name of who made the map, in quotes")
    for i, entry in enumerate(raw.get("videos", [])):
        if not isinstance(entry, dict):
            raise _Broken(f"videos[{i}] is not a [[videos]] table")
        for k in entry:
            if k not in VIDEO_KEYS:
                hint = difflib.get_close_matches(k, VIDEO_KEYS, 1)
                raise _Broken(f"videos[{i}] unknown key '{k}'"
                              + (f" - did you mean '{hint[0]}'?" if hint else ""))
        yid = entry.get("youtube_id")
        if not (isinstance(yid, str) and diary.KEY_RE.fullmatch(yid)):
            raise _Broken(f"videos[{i}] youtube_id must be the 11-char id, got {yid!r}")
        for k in ("day", "part"):
            if k in entry and not isinstance(entry[k], int):
                raise _Broken(f"videos[{i}] {k} must be an integer, got {entry[k]!r}")
    return raw


# --- seed / sync --------------------------------------------------------------------

def seed(conn, cfg, root, slug, playlist=None, date_range=None, title_match=None,
         adopt=False, ytdlp="yt-dlp", now=None, wayword=None):
    """Write (or sync) a STARTER toml - suggestions only, the operator curates."""
    if not SLUG_RE.match(slug):
        raise SystemExit(f"slug {slug!r} must match [a-z0-9-]{{1,64}} "
                         f"(it names files and URLs)")
    if sum(x is not None for x in (playlist, date_range, title_match, wayword)) != 1:
        raise SystemExit("pick exactly one source: --playlist URL | "
                         "--date-range A..B | --title-match STR | --wayword VIDEOS_TOML")
    now = int(now if now is not None else time.time())
    cdir = Path(root) / DIR
    cdir.mkdir(parents=True, exist_ok=True)
    path = cdir / f"{slug}.toml"

    days = None
    if playlist:
        cands = _playlist_candidates(conn, playlist, adopt, ytdlp, cfg, now)
    elif wayword:
        cands, days, missing = _wayword_candidates(conn, wayword)
    elif date_range:
        a, _, b = date_range.partition("..")
        if not (a and b):
            raise SystemExit(f"--date-range wants A..B, got {date_range!r}")
        cands = conn.execute(
            "SELECT youtube_id, COALESCE(title_override, title), "
            "COALESCE(date_override, stream_date) AS d, stream_ts FROM videos "
            "WHERE hidden=0 AND d BETWEEN ? AND ? ORDER BY d, stream_ts, id",
            (a, b)).fetchall()
    else:
        pat = fold(title_match)
        cands = [r for r in conn.execute(
            "SELECT youtube_id, COALESCE(title_override, title), "
            "COALESCE(date_override, stream_date), stream_ts FROM videos "
            "WHERE hidden=0 ORDER BY COALESCE(date_override, stream_date), stream_ts, id")
            if pat in fold(r[1] or "")]

    if not cands:
        raise SystemExit("seed found no matching videos - check the source "
                         "(discover/fetch run yet?)")
    if path.exists():
        return _sync(path, slug, cands, playlist, now)

    if days is None:
        days = _day_numbers(cands)
        missing = set()
    lines = [
        f'title = "{slug}"',
        'kind = "trip"      # or "tag"; trips can carry geo (M5)',
        "# color = \"#4ea1ff\"   # optional accent on the site",
        "# sync = false          # stop `collection seed` from appending suggestions",
    ]
    if playlist:
        lines.append(f'playlist = "{playlist}"  # provenance; re-running seed syncs from it')
    if wayword:
        lines.append(f"# from wayword: {wayword} (day and part as wayword had them)")
    lines += ["", "# Starter entries - SUGGESTIONS in source order. Prune freely, fix",
              "# day/part by hand (day gaps are fine - rest days exist)."]
    for (yid, title, date, _), (day, part) in zip(cands, days):
        lines += ["", "[[videos]]", f'youtube_id = "{yid}"'
                  + ("  # not in the archive yet" if yid in missing else "")]
        if day is not None:
            lines.append(f"day = {day}" + (f"\npart = {part}" if part else ""))
        lines.append("# " + diary.comment(date, (title or "")[:70]))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"seeded {path} with {len(cands)} video(s) - edit it, then run "
          f"`vodlore index` (or `update`) to apply")
    return path


def _playlist_candidates(conn, url, adopt, ytdlp, cfg, now):
    code, out, err = run_ytdlp(["--flat-playlist", "--dump-json",
                                *cfg.extra_args, "--", url], ytdlp)
    if code != 0:
        if is_bot_challenge(err):
            raise RateLimitHalt(1)
        raise SystemExit(f"playlist scan failed (yt-dlp exit {code}):\n  "
                         f"{err.strip().splitlines()[-1] if err.strip() else '(none)'}")
    cands = []
    for line in out.splitlines():
        if not line.strip():
            continue
        e = json.loads(line)
        yid = e.get("id") if isinstance(e, dict) else None
        if not isinstance(yid, str) or not YID_RE.fullmatch(yid):          # it becomes the name of files
            if yid:
                ui.warn(f"playlist: {str(yid)[:40]!r} is no id of a video, left out")
            continue
        title, _, channel, _ = db.of_info(e)
        if title in ("[Private video]", "[Deleted video]"):
            ui.warn(f"playlist entry {yid} is {title} - skipped")
            continue
        row = conn.execute("SELECT COALESCE(title_override, title), "
                           "COALESCE(date_override, stream_date), stream_ts "
                           "FROM videos WHERE youtube_id=?", (yid,)).fetchone()
        if row is None:
            if not adopt:
                ui.warn(f"{yid} ({title!r}) is not in the archive - out-of-channel "
                        f"collab? re-run with --adopt to add it, or `discover` first")
                continue
            conn.execute("INSERT INTO videos (youtube_id, title, channel_name, "
                         "first_seen_at) VALUES (?,?,?,?)",
                         (yid, title, channel, now))
            conn.commit()
            row = (title, None, None)
        cands.append((yid, row[0], row[1], row[2]))
    return cands


def _wayword_candidates(conn, path):
    """(candidates, [(day, part)], ids not in the archive) from a wayword instance's
    `data/videos.toml`: one table per video (its key is the YouTube id), with `day` and
    `part`. Ordered by day, part, upload time. An id the archive lacks is KEPT: wayword's
    list was curated, and an entry applies once `discover` (or `--adopt`) adds the
    video."""
    try:
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, RecursionError) as e:
        raise SystemExit(f"--wayword {path}: cannot read it ({e})")
    rows, missing = [], set()
    for key, e in data.items():
        if not isinstance(e, dict):
            continue
        yid = e.get("youtube_id", key)
        if not (isinstance(yid, str) and YID_RE.fullmatch(yid)):
            raise SystemExit(f"--wayword {path}: [{key}] has no YouTube id")
        day, part = e.get("day"), e.get("part")
        for name, v in (("day", day), ("part", part)):
            if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 1):
                raise SystemExit(f"--wayword {path}: [{key}] {name} = {v!r} is not a "
                                 f"whole number from 1")
        row = conn.execute("SELECT COALESCE(title_override, title), "
                           "COALESCE(date_override, stream_date), stream_ts "
                           "FROM videos WHERE youtube_id=?", (yid,)).fetchone()
        if row is None:
            missing.add(yid)
            row = (e.get("title"), None, None)
        rows.append(((day is None, day or 0, part or 0, e.get("upload_ts") or 0, yid),
                     (yid, *row), (day, part)))
    rows.sort(key=lambda r: r[0])
    if missing:
        ui.warn(f"--wayword: {len(missing)} of {len(rows)} video(s) are not in the archive "
                f"yet ({', '.join(sorted(missing)[:5])}{' ...' if len(missing) > 5 else ''})"
                f" - written as they are; each applies once `discover` (own channel) or "
                f"`collection seed --playlist ... --adopt` (collab video) adds it")
    return [r[1] for r in rows], [r[2] for r in rows], missing


def _day_numbers(cands):
    """Consecutive effective dates -> day 1..N; same-date videos get parts.
    Dated candidates only; undated -> no suggestion."""
    dates = sorted({d for _, _, d, _ in cands if d})
    day_of = {d: i + 1 for i, d in enumerate(dates)}
    per_date = {}
    out = []
    for yid, _, d, _ in cands:
        if not d:
            out.append((None, None))
            continue
        per_date[d] = per_date.get(d, 0) + 1
        out.append((day_of[d], None))
    # second pass: only multi-video days get part numbers
    seen = {}
    final = []
    for (day, _), (yid, _, d, _) in zip(out, cands):
        if day is None or per_date[d] < 2:
            final.append((day, None))
        else:
            seen[d] = seen.get(d, 0) + 1
            final.append((day, seen[d]))
    return final


def _sync(path, slug, cands, playlist, now):
    text = path.read_text(encoding="utf-8")
    if re.search(r"^\s*sync\s*=\s*false", text, re.M):
        print(f"{path}: sync = false - leaving the file alone")
        return path
    known = set(diary.KEY_RE.findall(text))  # curated AND commented suggestions count
    fresh = [(yid, t, d) for yid, t, d, _ in cands if yid not in known]
    if not fresh:
        print(f"{path}: in sync, nothing new")
        return path
    stamp = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).strftime("%Y-%m-%d")
    block = [f"\n# --- {len(fresh)} new suggestion(s) from seed sync {stamp} - "
             f"uncomment to adopt ---"]
    for yid, title, date in fresh:
        block += ["# [[videos]]", f'# youtube_id = "{yid}"',
                  f"# # {diary.comment(date, (title or '')[:70])}"]
    path.write_text(text.rstrip("\n") + "\n" + "\n".join(block) + "\n", encoding="utf-8")
    print(f"{path}: appended {len(fresh)} commented suggestion(s) - curated entries "
          f"untouched")
    return path


# --- suggestions import (external categorization interop, [draft]) ------------------

def import_suggestions(root, file):
    """JSONL rows {youtube_id, collection, confidence?, note?} -> commented
    suggestion blocks in the target collection tomls. Re-running is a no-op for
    ids already present in the file (curated or commented)."""
    rows = []
    for i, line in enumerate(Path(file).read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
            yid, col = r["youtube_id"], r["collection"]
        except (ValueError, KeyError, TypeError, RecursionError) as e:
            raise SystemExit(f"{file}:{i + 1}: bad row ({e}) - need "
                             f'{{"youtube_id": ..., "collection": ...}} per line')
        # both go into a path and into a file of settings: a row that is more than two names is no row (D-171)
        if not isinstance(yid, str) or not YID_RE.fullmatch(yid):
            raise SystemExit(f"{file}:{i + 1}: youtube_id is no id of a video (nothing written)")
        if not isinstance(col, str) or not SLUG_RE.fullmatch(col):
            raise SystemExit(f"{file}:{i + 1}: collection is no name of a file in {DIR}/ (small letters, digits, '-'; nothing written)")
        rows.append((yid, col, r.get("confidence"), r.get("note")))
    added = 0
    by_col = {}
    for yid, col, conf, note in rows:
        by_col.setdefault(col, []).append((yid, conf, note))
    for col, entries in by_col.items():
        path = Path(root) / DIR / f"{col}.toml"
        if not path.exists():
            ui.warn(f"{path} does not exist - create the collection first "
                    f"(`vodlore collection seed {col} ...`); {len(entries)} row(s) skipped")
            continue
        text = path.read_text(encoding="utf-8")
        known = set(diary.KEY_RE.findall(text))
        fresh = [e for e in entries if e[0] not in known]
        if not fresh:
            continue
        block = [f"\n# --- {len(fresh)} imported suggestion(s) - uncomment to adopt ---"]
        for yid, conf, note in fresh:
            hint = " ".join(x for x in (f"confidence={conf}" if conf is not None else "", str(note or "")) if x)
            hint = "".join(c for c in hint if c.isprintable())          # one line, or its rest is no comment
            block += ["# [[videos]]", f'# youtube_id = "{yid}"']
            if hint:
                block.append(f"# # {hint[:90]}")
        path.write_text(text.rstrip("\n") + "\n" + "\n".join(block) + "\n",
                        encoding="utf-8")
        added += len(fresh)
    print(f"suggestions: {added} appended, "
          f"{sum(len(v) for v in by_col.values()) - added} already present/skipped")
    return added
