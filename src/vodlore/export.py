"""Static-site export (M3) - DESIGN.md "Export" is the contract.

Key mechanics:
- Deterministic JSON (sort_keys, compact, ensure_ascii=False) + sha-gated writes
  (export_state rows commit in batches, never before their file is written);
  deletion pass runs LAST, only after a clean sweep, scoped to the regenerated
  prefixes.
- Incremental scope (rev 9): dirty words = dirty_words + words of export_dirty
  videos; affected years = effective years of export_dirty videos + their
  export_snapshot OLD years + years of dirty words' videos.
- Per-year sweep bounds RAM: occurrences accumulate as JSON byte fragments, not
  Python objects; COLD words spool per-year partials to one file
  (site/.export-tmp) and assemble at the end - never an all-years accumulator.
- Stopwords get no per-word files (the page cannot reach them, D-047).
- Videos off the site (hidden, or removed from YouTube, D-104) are excluded from every
  artifact and count (postings JOIN videos, never words.total); with `[site] keep_removed`
  removed videos export with rm:1.
- Takeouts (D-106) are out of the token blobs already; titles and chapters are cleaned here.
- Routes, days and places younger than `[site] place_delay_days` are withheld (D-107).
"""

import errno, gzip, hashlib, json, os, re, shutil, time, zlib
from collections import defaultdict
from pathlib import Path

from . import __version__, archive, db, geo as geo_mod, theme, tiles as tiles_mod, tokens as tokens_mod
from . import achievements as achievements_mod, borders, travel, clips as clips_mod, counters as counters_mod, landing, listen, marker
from . import country as country_mod, elsewhere, feed, fixes, frames, goal as goal_mod, guess, moments as moments_mod, nights, photos, pictures, places as places_mod, preview, recap as recap_mod
from . import ideas, news, overrides, people, shots, sights, spellings, stats as stats_mod, takeout, team, ui
from . import translated, trips as trips_mod, world, year as year_mod
from .door import Refused
from .search import Around, read_stopwords, slugify
from .subs import track_lang
from .tokenizer import REV, keys
from .ui import console, progress, warn

COLD_MAX = 2000          # occurrences; above = hot (v.json + year pages)
PAGE_OCC = 10_000        # max occurrences per hot year page
SHARD_SPLIT = 1 << 20    # gz bytes; larger 1-char shards split into 2-char
MADE_BY = "archive.db.made-by"      # the version that wrote the pages: scripts/daily/daily.sh lets no older one write them again (D-271)
STATE_BATCH = 500        # export_state rows per commit (a commit is an fsync)
EFF_DATE = "COALESCE(date_override, stream_date)"
EFF_TITLE = "COALESCE(title_override, title)"
EFF_YEAR = f"COALESCE(substr({EFF_DATE}, 1, 4), 'undated')"


def dumps(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def occ_fragment(vid, t, ctx, nth=0):
    """One occurrence as the exact bytes dumps([vid, round(t * 10), ctx]) gives, with `nth`
    behind when the word stands in ctx before: it is the one after that many equal ones.
    Fragments are joined with commas into pages and cold-word files, so a year
    of occurrences is held as bytes instead of millions of lists and strings."""
    return b"[%d,%d,%s%s]" % (vid, round(t * 10), json.dumps(ctx, ensure_ascii=False).encode("utf-8"),
                              b",%d" % nth if nth else b"")


def cold_word_bytes(word, total, parts):
    """The exact bytes of dumps({"w": word, "n": total, "occ": [...]}), built from
    comma-joined fragment runs (sort_keys order: n, occ, w)."""
    return (b'{"n":%d,"occ":[' % total + b",".join(parts) + b'],"w":'
            + json.dumps(word, ensure_ascii=False).encode("utf-8") + b"}")


class Spool:
    """Cold words' per-year fragment runs: one append-only file plus an in-memory
    {word_id: [(offset, length), ...]} index. RAM holds only the index; one file
    replaces a file per cold word (120 k of them at practice size)."""

    def __init__(self, path):
        self.f = open(path, "w+b")
        self.index, self.pos = defaultdict(list), 0

    def add(self, wid, data):
        self.f.write(data)
        self.index[wid].append((self.pos, len(data)))
        self.pos += len(data)

    def parts(self, wid):
        out = []
        for off, n in self.index.get(wid, ()):
            self.f.seek(off)
            out.append(self.f.read(n))
        return out

    def close(self):
        self.f.close()


def data_dir_resolver(name):
    """Packaged resource dir/file ('site' shell, 'stopwords.txt') with a
    repo-checkout fallback for editable installs."""
    pkg = Path(__file__).resolve().parent / name       # wheel: force-included here
    if pkg.exists():
        return pkg
    repo = Path(__file__).resolve().parents[2] / name  # src/vodlore/../../<name>
    if repo.exists():
        return repo
    raise SystemExit(f"packaged {name!r} not found - broken install?")


def _holds(path, data):
    """Whether a .gz unpacks to these bytes."""
    try:
        return gzip.decompress(path.read_bytes()) == data
    except (OSError, EOFError, zlib.error):
        return False


def is_name(rel):
    """Whether this is a name of a file below site/. Names are made of words, languages and numbers of the database."""
    return isinstance(rel, str) and bool(rel) and not {"", ".", ".."} & set(rel.split("/")) and "\0" not in rel


class Writer:
    """sha-gated emit + export_state bookkeeping + optional .gz siblings + dry-run.

    The gate is the stored sha plus the file's existence (D-047): an unchanged
    file is neither read nor rewritten. `verify` (--full) compares with the bytes
    on disk instead. State rows are queued and committed in batches, always
    AFTER their files exist; a crash loses at most one batch of rows, which the
    next run repairs by comparing those files once."""

    def __init__(self, conn, site_dir, gz=False, dry=False, verify=False):
        self.conn, self.site, self.gz, self.dry = conn, Path(site_dir), gz, dry
        self.verify = verify
        self.state, strange = {}, []
        for path, sha in conn.execute("SELECT path, sha1 FROM export_state").fetchall():
            if is_name(path):
                self.state[path] = sha
            else:                          # an archive from somebody else: its rows say which files may be deleted
                strange.append(path)
        if strange:
            ui.warn(f"archive.db: {len(strange)} row(s) of what the export wrote lead out of site/ and are left alone; this program writes no such row")
        self.generated, self.wrote, self.would = set(), 0, []
        self.pending = []

    def _named(self, rel):
        if not is_name(rel):
            raise SystemExit(f"archive.db: {str(rel)[:80]!r} would lead out of site/. This program writes no such name. Is this archive from somebody else?")
        self.generated.add(rel)

    def emit(self, rel, data):
        if isinstance(data, str):
            data = data.encode("utf-8")
        self._named(rel)
        sha = hashlib.sha1(data).hexdigest()
        if self.gz:
            self.generated.add(rel + ".gz")
        if self.dry:
            if self.state.get(rel) != sha:
                self.would.append(("write", rel))
            return
        path = self.site / rel
        known = self.state.get(rel) == sha
        wrote = False
        if self.verify or not known or not path.exists():
            wrote = db.write_if_changed(path, data)
        self.wrote += wrote
        gz_rel = rel + ".gz"
        # The sum of the .gz is asked for itself: a run that was killed between the two files left the old one.
        if self.gz and (wrote or self.state.get(gz_rel) != sha or not (self.site / gz_rel).exists()
                        or self.verify and not _holds(self.site / gz_rel, data)):
            part = self.site / (gz_rel + ".part")
            with open(part, "wb") as raw:
                # mtime=0: deterministic bytes, or every export re-rsyncs the world
                with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as z:
                    z.write(data)
            os.replace(part, self.site / gz_rel)
        now = int(time.time())
        for p in ([rel, gz_rel] if self.gz else [rel]):
            if self.state.get(p) != sha:
                self.state[p] = sha
                self.pending.append((p, sha, now))
        if len(self.pending) >= STATE_BATCH:
            self.flush()

    def link(self, rel, src):
        """Place a large immutable file (map tiles) by hard link, or by copy when the
        site is on another file system (D-068). Tracked by the source's identity
        (inode, size, mtime), never hashed: reading a 1.5 GB corridor on every export
        is the cost the sha gate exists to avoid (D-047). No .gz sibling."""
        st = Path(src).stat()
        ident = tiles_mod.identity(st)
        self._named(rel)
        if self.dry:
            if self.state.get(rel) != ident:
                self.would.append(("write", rel))
            return
        path = self.site / rel
        if self.state.get(rel) == ident and path.exists() and not (
                self.verify and not _placed(path, st)):
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        tmp.unlink(missing_ok=True)
        try:
            os.link(src, tmp)
        except OSError as e:
            if e.errno != errno.EXDEV:
                raise
            shutil.copyfile(src, tmp)
        archive.show(tmp)                     # by a link it is one file with the one in data/, whose folder stays shut
        os.replace(tmp, path)
        self.wrote += 1
        self.state[rel] = ident
        self.pending.append((rel, ident, int(time.time())))

    def flush(self):
        """Commit the queued state rows; their files are already on disk."""
        if self.pending:
            with self.conn:
                self.conn.executemany("INSERT OR REPLACE INTO export_state (path, sha1, "
                                      "exported_at) VALUES (?,?,?)", self.pending)
            self.pending.clear()

    def delete_stale(self, in_scope):
        """Remove state-tracked paths that are in the regenerated scope but were
        not produced this run. Runs LAST, only after a clean sweep."""
        stale = [p for p in self.state if p not in self.generated and in_scope(p)]
        if self.dry:
            self.would.extend(("delete", rel) for rel in stale)
            return stale
        self.flush()
        for rel in stale:
            (self.site / rel).unlink(missing_ok=True)
        with self.conn:  # rows go after the files: a crash here re-deletes, harmlessly
            self.conn.executemany("DELETE FROM export_state WHERE path=?",
                                  ((rel,) for rel in stale))
        return stale


def _placed(path, st):
    """--full's check of a linked file, without reading it: the same inode as its
    source, or (a copy on another file system) the same size."""
    p = path.stat()
    return (p.st_dev, p.st_ino) == (st.st_dev, st.st_ino) or p.st_size == st.st_size


def _age(version):
    """0.6.0.dev21 comes before 0.6.0, and that before 0.6.1. None for what is no version."""
    m = re.fullmatch(r"(\d+(?:\.\d+){0,3})(?:\.?dev(\d+))?", version.strip())
    return m and ([int(n) for n in m[1].split(".")], int(m[2]) if m[2] else float("inf"))


def not_older(root):
    """Stop when a newer version wrote the pages: this one would write its older pages over them (D-281). On 2027-01-01 the
    desk of an older package did that, and the mark went with it, so the run of the morning would have put them online."""
    try:
        made = (Path(root) / MADE_BY).read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return
    by, own = _age(made), _age(__version__)
    if by and own and own < by:
        raise SystemExit(f"export: a newer version, {made}, wrote this site, and this is {__version__}. Nothing was written. Install the newer one. "
                         f"To go back to this one on purpose, delete {MADE_BY}.")


def export(conn, cfg, root, full=False, gz=None, dry=False, today=None):
    """Write the site; -> the paths that went. It alone is for others to read."""
    if not dry:
        not_older(root)
    with archive.public():
        stale = _written(conn, cfg, root, full, gz, dry, today)
    if not dry:
        (Path(root) / MADE_BY).write_text(__version__ + "\n", encoding="utf-8")
    return stale


def _written(conn, cfg, root, full, gz, dry, today):
    root, began = Path(root), time.time()
    db.apply_visibility(conn, cfg)
    nights.refresh(conn, root)               # an archive from before has no zones yet; a broken private.toml stops here (D-123)
    overrides.check(root)                    # and so does a mistake in the file with the takeouts (D-170)
    if waiting := takeout.pending(conn):
        raise SystemExit(f"export: {len(waiting)} video(s) still show what overrides.toml takes "
                         f"out - run `vodlore index` first (nothing written)")
    limit = geo_mod.place_limit(cfg, today)
    hold = geo_mod.held(conn, cfg, today)
    if look := hold.due(conn, shows=True)[0] | hold.unmarked(conn):
        raise SystemExit(f"export: {len(look)} video(s) still show what is said about hotels "
                         f"- run `vodlore index` first (nothing written)")
    if n := translated.pending(conn):
        raise SystemExit(f"export: {n} translated track(s) are older than overrides.toml or "
                         f"their original - run `vodlore index` first (nothing written)")
    site = root / "site"
    w = Writer(conn, site, gz=cfg.gzip if gz is None else gz, dry=dry, verify=full)
    try:
        stale = _export(conn, cfg, root, w, full, dry, limit, hold, today)
    finally:
        w.flush()  # a crashed run still records the files it wrote
    if not dry:
        for old in shots.outdated(conn, root):
            console.print(f"export: site/{old} still showed what was taken out since. It is NOT on the site any more; if it was uploaded, take {old} off the server "
                          f"(scripts/team_page.py makes a new one)", soft_wrap=True)
        db.ran(conn, "export", began)
    for sentence in geo_mod.loud(cfg):
        warn(sentence)
    return stale


def stopwords(cfg, root):
    return set(read_stopwords(Path(root) / cfg.stopwords if cfg.stopwords
                              else data_dir_resolver("stopwords.txt")))


def _export(conn, cfg, root, w, full, dry, limit, hold, today=None):
    console.print("export: looking at what the pages show", soft_wrap=True)
    trips = geo_mod.build(conn, limit, nights.on(cfg))  # rebuilt every run: a few sha-gated files per trip
    tiles = tiles_mod.coverage(root, trips, conn, nights.on(cfg))  # fails before anything is written
    maps = tiles_mod.names(tiles, root, w.state, w.site)
    colours = site_colours(cfg)  # so does a bad [site.colors]
    preview.picture(cfg.site)
    feed.address(cfg.site)
    preview.names(cfg.site)
    tries = landing.own_tries(cfg.site)
    if cfg.features.get("send") is True and not (root / team.DIR / "key.toml").exists():
        ui.warn("vodlore.toml: [features] send is on, and `vodlore receive setup` was never run: the pages offer to send something, and nothing is there that takes it")
    if cfg.features.get("feedback") is True and not (root / team.DIR / "key.toml").exists():
        ui.warn("vodlore.toml: [features] feedback is on, and `vodlore receive setup` was never run: the pages have the button, and nothing is there that takes what people write")
    for what, path in preview.own_files(cfg.site):
        if not (root / "site" / re.split("[?#]", path)[0]).exists():
            print(f"export: {what} is {path}, which is not in site/ yet")
    _copy_shell(w, conn, cfg.site, places_mod.build(conn, geo_mod.fresh(conn, limit)) is not None)
    w.emit("theme.css", colours)
    stopset = stopwords(cfg, root)
    shown, large = pictures.ready(conn, root), pictures.ready(conn, root, pictures.LARGE)
    never, unasked = takeout.never_random(cfg), takeout.not_said_most(cfg)
    chapters, legs, listed = _emit_singles(conn, w, trips, tiles, maps, root / tiles_mod.TILES, never, {v: 2 if v in large else 1 for v in shown}, hold, cfg.site)
    for vid, path in shown.items():
        w.link(f"data/pictures/{vid}.jpg", path)
    for vid, path in large.items():
        w.link(f"data/pictures/large/{vid}.jpg", path)

    own = own_pictures(conn, limit, cfg, root)
    for (vid, t), path in own.items():
        w.link(f"data/pictures/at/{vid}_{t}.jpg", path)
    through = _through(conn, limit, cfg, root, own)
    for (vid, t), path in through.items():
        w.link(f"data/pictures/at/{vid}_{t}.jpg", path)
    diary = _diary(conn, limit, cfg, root, own)
    for m in diary.get("data/moments.json", ()):      # files before the list that names them
        for end in (".jpg", ".mp4") if "clip" in m else ():
            w.link(f"data/clips/{m['clip']}{end}", root / clips_mod.DIR / f"{m['clip']}{end}")
    for cid in diary.get("data/recap.json", {}).keys() - {recap_mod.NO_TRIP}:      # what a day of a trip shows (T-059)
        w.emit(f"data/chapters/{cid}.json", dumps(_chapters_of(conn, cid, chapters)))
    for name, obj in diary.items():
        w.emit(name, dumps(obj))
    abouts, rides = {}, None
    if "data/places.json" in diary:
        w.emit("data/countries.geojson", dumps(places_mod.outlines({r[0] for r in diary["data/places.json"]["countries"]})))
        w.emit(world.NAME, dumps(world.small()))
        seen = marker.build(diary["data/places.json"], legs)
        w.emit(marker.NAME, dumps(seen))
        if rides := travel.site(diary["data/places.json"], chapters, listed, root):
            w.emit(travel.NAME, dumps(rides))
        pages = country_mod.build(conn, root, diary["data/places.json"], trips, never, geo_mod.fresh(conn, limit), takeout.hotel_words(cfg), own)
        if cfg is None or cfg.features.get("guide") is not False:
            abouts = _emit_guide(conn, w, root, diary["data/places.json"], pages)
        for code, page in pages.items():
            w.emit(f"{country_mod.FOLDER}/{code}.json", dumps(page | ({"seen": seen["seen"][code]} if code in seen["seen"] else {})))

    _emit_streams(conn, w, chapters, own | through, diary.get("data/moments.json", ()), _corrected(conn, root, takeout.hotel_words(cfg)), abouts)
    game = guess.build(conn, diary["data/places.json"]["countries"], set(shown), set(large), today, dry, guess.shots(own, guess.taken_out(root), places_mod.parts(conn)), borders.waiting(conn),
                       guess.spots(conn, diary["data/places.json"], trips, own, guess.taken_out(root))) if "data/places.json" in diary and cfg.features.get("guess") is not False else None
    if game:
        w.emit(guess.NAME, dumps(game))
    if told := news.shown(conn, root):
        w.emit(news.NAME, dumps(told))

    totals, spread = _nonhidden_totals(conn)
    # a word that entered or left the stopword list gains or loses its files
    flipped = stopset ^ _exported_stopwords(w.site, stopset)
    dirty_words, dirty_vids, years = _scope(conn, full, totals, flipped)
    console.print(f"export: {len(dirty_words)} dirty word(s), {len(dirty_vids)} dirty "
                  f"video(s), years: {', '.join(sorted(years)) or '(none)'}"
                  + (" [dry-run]" if dry else ""), soft_wrap=True)
    stats = stats_mod.build(conn, len(totals))
    w.emit(stats_mod.NAME, dumps(stats))
    _sweep(conn, cfg, w, root, dirty_words, dirty_vids, years, stopset)
    index = {}                                   # {folder: the letters that have a file}: a page asks for no other
    def shards(w, base, entries, slugs=None):
        index[base.removeprefix("data/")] = _emit_shards(w, base, entries, slugs)
    # a word that waits or is hidden near a bed is no example to try; whoever types it finds the rest (D-196)
    _emit_word_index(conn, w, stopset, totals, spread, stats, [*never, *unasked, *takeout.hotel_words(cfg)], shards, tries, set(shown))
    into = translated.emit(conn, w, stopset, shards)
    # meta.json carries the stopword list and goes LAST: a crash before this line
    # leaves the old list on disk, so the next run still sees which words flipped
    site = {k: v for k, v in cfg.site.items() if k in archive.SITE_SHOWN}
    meta = {"site": site, "features": cfg.features, "stopwords": sorted(stopset),
            "ctx_pad": cfg.ctx_pad, "tokenizer_rev": REV, "page_occ": PAGE_OCC, "index": index}
    if doors := preview.doors(cfg.site):
        meta["doors"] = doors
    if cfg.live:
        meta["live"] = cfg.live  # where the channel is live; whether it is now stands in live.json, which the server writes (D-218)
    if cfg.recordings.get("kick"):
        meta["kick"] = cfg.recordings["kick"]     # Kick's address of a recording has the channel in it
    if theirs := elsewhere.credit(conn, root):
        meta["from"] = theirs
    if tiles["world"]:
        meta["world_tiles"] = maps[tiles["world"]]  # the globe base under data/tiles/ (D-068)
    if tiles["satellite"]:
        meta["satellite_tiles"] = maps[tiles["satellite"]]  # D-096
    if shown:
        meta["pictures"] = len(shown)
    if large:
        meta["large_pictures"] = len(large)
    if through:
        meta["through"] = len(through)            # pictures from all over the streams; for diary_pending
    if feed.address(cfg.site):
        meta["feed"] = feed.NAME
    if drawn := sum(1 for _, found in chapters if any(len(c) == 2 for c in found)):
        meta["chapters"] = drawn  # videos with chapters: the random button has something
    if into:
        meta["tr"], meta["tr_rev"] = into, translated.rev(conn)  # languages under data/tr/ (D-093)
    if diary:
        meta["diary_rev"] = _diary_rev(diary)
    if "data/places.json" in diary:
        meta["countries"] = sum(1 for c in diary["data/places.json"]["countries"] if c[4])
    if game:
        meta["guess"] = len(game["days"])         # there is a game: the first page leads to it
    if told:
        meta["news"] = len(told["changes"]) + len(told["answers"])
    if "data/moments.json" in diary:
        meta["moments"] = len(diary["data/moments.json"])
    if "data/recap.json" in diary:
        meta["recap"] = len(diary["data/recap.json"].keys() - {recap_mod.NO_TRIP})  # collections with a page of their own
    if year_mod.NAME in diary:
        meta["years"] = len(diary[year_mod.NAME])     # each has a page (D-144)
    if "data/counters.json" in diary:             # the ones a helper may count for, by name
        meta["counters"] = [[c["id"], c["name"], c.get("trip")] for c in diary["data/counters.json"] if "every" not in c]
    if people.NAME in diary:
        meta["people"] = len(diary[people.NAME])
        # to say that somebody else is there, too: a file can say it, and the server's program from before can not read that (D-267)
        meta["with"] = cfg.features.get("send") is not True or "with" in team.state(root)["kinds"]
    if conn.execute("SELECT 1 FROM collections WHERE found>0").fetchone():         # "Is that right?" on such a trip, as with `with`
        meta["ask_trips"] = cfg.features.get("send") is not True or "trip" in team.state(root)["kinds"]
    if rides:
        meta["travel"] = {kind: len(rides[kind]) for kind in travel.KINDS if rides[kind]}
    if spellings.NAME in diary:
        meta["spellings"] = len(diary[spellings.NAME])
    if "data/achievements.json" in diary:
        meta["achievements"] = len(diary["data/achievements.json"])
    w.emit("data/meta.json", dumps(meta))

    stale = w.delete_stale(_scope_matcher(conn, dirty_words, dirty_vids))
    if dry:
        for op, rel in w.would:
            print(f"  would {op}: {rel}")
        print(f"export --dry-run: {sum(1 for o, _ in w.would if o == 'write')} write(s), "
              f"{sum(1 for o, _ in w.would if o == 'delete')} delete(s)")
        return w.would
    with conn:
        for vid, y, h in conn.execute(
                f"SELECT id, {EFF_YEAR}, off_site FROM videos").fetchall():
            snap = dumps({"h": h, "y": y})
            conn.execute("UPDATE videos SET export_snapshot=? WHERE id=? "
                         "AND export_snapshot IS NOT ?", (snap, vid, snap))
        conn.execute("DELETE FROM dirty_words")
        conn.execute("UPDATE videos SET export_dirty=0")
    console.print(f"export: {w.wrote} file(s) written, {len(stale)} deleted, "
                  f"{len(w.generated)} tracked", soft_wrap=True)
    return w.wrote


def _corrected(conn, root, quiet):
    """{video: [[second, what the captions had, what stands there now], ...]}: the subtitles that the team corrected, so that
    anybody can ask for the old words (D-241). Only the team's: the owner takes a name out of the subtitles with a correction,
    and it would stand here. Nothing with a blocked word, and nothing of a minute that is cut or waits."""
    from . import edits                          # it knows every file, setup.py too, and that one reads this module
    try:
        theirs = edits.Edits(root).team_fixes()
    except Refused as e:                         # the subtitles are right without it, only nobody sees what stood there
        warn(str(e))
        return {}
    out, blocked = {}, takeout.blocked_of(conn)
    for vid, yid, cuts, held, carried in conn.execute("SELECT id, youtube_id, cuts, held, fixes FROM videos WHERE fixes IS NOT NULL AND off_site=0").fetchall():
        has = json.loads(carried)
        lost = {fixes.Fix(*f) for f in has["lost"]}
        rows = [[f.at, f.was, f.now] for f in sorted(fixes.Fix(*x) for x in has["fixes"]) if f in theirs.get(yid, ()) and f not in lost and f.now
                and all(takeout.clean(x, blocked) == x for x in (f.was, f.now)) and not takeout.shut(f.at, cuts, held, quiet, f.was, f.now)]
        if rows:
            out[vid] = rows
    return out


def _emit_guide(conn, w, root, visited, pages):
    """What the travel guide says, a file for each country, and its photos (D-259). -> {video id: [which rows of `towns` in
    places.json have something to tell]}, so that the page of a stream offers no fold with nothing in it."""
    shots, blocked, out, told = photos.known(root), takeout.blocked_of(conn), defaultdict(list), set()
    been = {c[0] for c in visited["countries"] if c[4]}
    for code, page in pages.items():
        if found := country_mod.about(code, page, blocked, shots if code in been else None):
            w.emit(f"{country_mod.GUIDE}/{code}.json", dumps(found))
            for x in (found.get("land", {}), *found.get("towns", ())):
                if shot := x.get("photo"):
                    w.link(f"{country_mod.GUIDE}/{shot['file']}", root / photos.DIR / shot["file"])
        told |= {(code, t["name"], *t["at"]) for t in page.get("towns", ()) if t.get("about")}
    for i, (code, name, lat, lon, vids) in enumerate(visited.get("towns", ())):
        for vid in vids if (code, name, lat, lon) in told else ():
            out[vid].append(i)
    return out


def _emit_streams(conn, w, titles, own, chosen, corrected, abouts):
    """data/streams/<id>.json for the page of each stream (D-241): what the site shows of it anyway, in one small file. Its
    words are in data/tokens/, and `said` says whether there are any, so that the page asks for no file that is not there."""
    chapters, shots, best = {vid: [c[:2] for c in found] for vid, found in titles}, defaultdict(list), defaultdict(list)
    for vid, t in own:
        shots[vid].append(t)
    for m in chosen:
        best[m["v"]].append([m["t"], m["title"]])
    for vid, said in conn.execute("SELECT id, EXISTS (SELECT 1 FROM tokens t WHERE t.video_id=v.id) FROM videos v WHERE off_site=0 ORDER BY id").fetchall():
        found = {"chapters": chapters.get(vid), "shots": sorted(shots[vid]), "moments": sorted(best[vid]), "said": said, "fixed": corrected.get(vid), "about": abouts.get(vid)}
        w.emit(f"data/streams/{vid}.json", dumps({k: x for k, x in found.items() if x}))


def _chapters_of(conn, cid, titles):
    """{video: [[seconds, name], ...]} of a collection, without what never comes up by chance
    (D-114). titles.json has it too, with every other stream: 1 MB for one day of a trip."""
    mine = {v for (v,) in conn.execute("SELECT video_id FROM video_collections WHERE collection_id=?", (cid,))}
    return {str(vid): plain for vid, marked in titles if vid in mine
            and (plain := [c for c in marked if len(c) == 2])}


def _exported_stopwords(site, default):
    """The stopword list of the last finished export (from its meta.json);
    `default` when there is none to compare with."""
    try:
        return set(json.loads((site / "data" / "meta.json").read_text(
            encoding="utf-8"))["stopwords"])
    except (OSError, ValueError, KeyError, TypeError):
        return default


def site_colours(cfg):
    """theme.css for this archive's `[site.colors]`; SystemExit on a bad entry (D-078)."""
    app = (data_dir_resolver("site") / "app.css").read_text(encoding="utf-8")
    return theme.theme_css(cfg.site, theme.tokens(app))


def _copy_shell(w, conn, site, seen):
    """`seen`: a country may be shown. A visit that waits is none, and nothing says that there is one."""
    shell = data_dir_resolver("site")
    # one in ten without a day: the archive is young, and the oldest day known is not its first
    n, since = conn.execute(f"SELECT COUNT(*), CASE WHEN COUNT({EFF_DATE}) * 10 >= COUNT(*) * 9 THEN "
                            f"substr(MIN({EFF_DATE}), 1, 4) END FROM videos WHERE off_site=0").fetchone()
    said = conn.execute("SELECT 1 FROM words WHERE total>0 LIMIT 1").fetchone() is not None
    for f in sorted(shell.iterdir()):
        if f.suffix == ".html":
            page = preview.head(f.name, f.read_text(encoding="utf-8"), site, n, since, said)
            w.emit(f.name, preview.first(f.name, preview.menu(f.name, page, preview.links(site)), site, seen))
        elif f.suffix in (".js", ".css", ".jpg"):
            w.emit(f.name, f.read_bytes())
    for f in sorted((shell / "lang").glob("*.json")):          # the words of the other languages (D-140)
        w.emit(f"lang/{f.name}", f.read_bytes())
    w.emit("icon.svg", preview.icon(site))
    for name, data in preview.icons(site).items():
        w.emit(name, data)
    # the map page's library, fonts and icons, unchanged (D-059); no other page loads them
    for f in sorted((shell / "vendor").rglob("*")):
        if f.is_file():
            w.emit(f.relative_to(shell).as_posix(), f.read_bytes())


def own_pictures(conn, limit, cfg, root):
    """{(video, second): file} of the places, towns and chosen moments with a picture of that second."""
    return frames.ready(conn, root, frames.spots(conn, takeout.never_random(cfg), geo_mod.fresh(conn, limit), takeout.hotel_words(cfg), sights.moved(root))) if cfg else {}


def _through(conn, limit, cfg, root, own):
    """{(video, second): file} of the pictures from all over a stream, for its page alone (D-243)."""
    found = frames.ready(conn, root, frames.through(conn, own, geo_mod.fresh(conn, limit)), exact=True) if cfg else {}
    return {k: path for k, path in found.items() if k not in own}


def _diary(conn, limit, cfg, root, own=None):
    """What the diary files put on the site: {file name: object}. Built the same way by the
    export and by `diary_pending`; a place waits like a route does (D-107)."""
    out = {}
    waiting, quiet = geo_mod.fresh(conn, limit), takeout.hotel_words(cfg)
    clips = clips_mod.ready(conn, cfg, root, waiting) if cfg else {}
    own = own_pictures(conn, limit, cfg, root) if own is None else own
    if visited := places_mod.build(conn, waiting):
        visited |= goal_mod.build(conn, root, waiting, visited["countries"]) | {"pages": country_mod.rev(conn, root, waiting, quiet, own)}
        if wanted := country_mod.wanted(conn, root, visited["countries"], waiting, quiet):
            visited["next"] = wanted
    for name, found in (("data/places.json", visited),
                        ("data/moments.json", moments_mod.build(conn, waiting, clips, quiet, own)),
                        ("data/achievements.json", achievements_mod.build(conn, root, waiting)),
                        ("data/recap.json", recap_mod.build(conn, waiting, quiet)),
                        ("data/counters.json", counters_mod.build(conn, waiting)),
                        (year_mod.NAME, year_mod.build(conn, waiting, quiet))):
        if found:
            out[name] = found
    if cfg and cfg.features.get("ideas") is True:
        out[ideas.NAME] = ideas.cards(conn, root)          # also without a card: the page has a form for one
    if guests := people.build(conn, root):
        out[people.NAME] = guests
    if ways := spellings.build(conn, root):
        out[spellings.NAME] = ways
    return out


def _diary_rev(diary):
    return hashlib.sha1("".join(k + dumps(v) for k, v in sorted(diary.items()))
                        .encode("utf-8")).hexdigest()[:12] if diary else None


def diary_pending(conn, site_dir, limit, cfg=None):
    """True when the site shows another diary than the files say. `update` runs the export
    then: a new visit marks no video dirty, and a place may only have grown old enough."""
    try:
        meta = json.loads((Path(site_dir) / "data" / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    own = own_pictures(conn, limit, cfg, Path(site_dir).parent)
    return (meta.get("tr_rev") != translated.rev(conn)
            or [meta.get("pictures", 0), meta.get("large_pictures", 0)] != [len(pictures.ready(conn, Path(site_dir).parent, x)) for x in (pictures.DIR, pictures.LARGE)]
            or meta.get("through", 0) != len(_through(conn, limit, cfg, Path(site_dir).parent, own))
            or meta.get("diary_rev") != _diary_rev(_diary(conn, limit, cfg, Path(site_dir).parent, own)))


def _emit_singles(conn, w, trips, tiles, maps, tdir, quiet, shown, hold, site):
    videos, timeline, titles, blocked = {}, {}, [], takeout.blocked_of(conn)
    into, at = translated.of_site(conn), elsewhere.of_site(conn)
    for vid, yid, title, date, dur, rm, subs_path, cuts, held in conn.execute(
            f"SELECT id, youtube_id, {EFF_TITLE}, {EFF_DATE}, duration, "
            f"yt_removed_at IS NOT NULL, "
            f"CASE WHEN subs_status='fetched' THEN subs_path END, cuts, held "
            f"FROM videos WHERE off_site=0 ORDER BY id"):
        cols = [c for (c,) in conn.execute(
            "SELECT collection_id FROM video_collections WHERE video_id=? "
            "ORDER BY collection_id", (vid,))]
        entry = {} if elsewhere.is_own(yid) else {"yt": yid}       # without: YouTube does not have it (D-227)
        entry |= {"title": takeout.clean(title, blocked), "date": date, "dur": int(dur or 0),
                 "cols": cols}
        if rm:
            entry["rm"] = 1
        if vid in at:
            entry["at"] = at[vid]
        if vid in shown:
            entry["pic"] = shown[vid]     # 2: there is a large one, too (D-150)
        lang = track_lang(subs_path)  # the indexed track's language (D-066)
        if lang:
            entry["lang"] = lang
        if listen.is_heard(subs_path):
            entry["heard"] = 1               # words by a program at home, the page says so (D-133)
        if tr := [to for to, vids in into.items() if vid in vids]:
            entry["tr"] = tr
        videos[str(vid)] = entry
        day = date or "undated"
        t = timeline.setdefault(day, {"n": 0, "hours": 0, "ids": []})
        t["n"] += 1
        t["hours"] += (dur or 0) / 3600
        t["ids"].append(vid)
        cuts, wait = json.loads(takeout.spans(cuts, held) or "[]"), hold.words if vid in hold.fresh else ()
        chapters = [[int(t), c] for t, c in ((t, takeout.clean(c, blocked)) for t, c in conn.execute(
            "SELECT t, title FROM chapters WHERE video_id=? ORDER BY seq", (vid,)))
            if c and not takeout.in_cut(t, cuts) and not takeout.names(c, wait)]
        if chapters:
            whole = takeout.names(title, quiet)
            for c in chapters:  # a third entry: the random button passes it by (D-114)
                if whole or takeout.names(c[1], quiet):
                    c.append(1)
            titles.append([vid, chapters])
    for t in timeline.values():
        t["hours"] = round(t["hours"], 2)
    w.emit("data/videos.json", dumps(videos))
    if feed.address(site):
        w.emit(feed.NAME, feed.atom(site, videos, hold))
    w.emit("data/timeline.json", dumps(timeline))
    w.emit("data/titles.json", dumps(titles))

    for trip in trips.values():  # before collections.json: see geo.export_pending
        base = f"data/geo/{trip['slug']}/"
        w.emit(base + "routes.geojson", dumps(trip["routes"]))
        w.emit(base + "markers.json", dumps(trip["markers"]))
        w.emit(base + "track.json", dumps(trip["track"]))
    small = trips_mod.build(conn, trips)  # the home and Words pages' own trip file (D-087)
    legs = marker.ways(small, {int(vid): v["date"] for vid, v in videos.items() if v.get("date")})
    for cid, trip in (small or {}).pop("apart", {}).items():
        w.emit(f"{trips_mod.FOLDER}/{cid}.json", dumps(trip))
    if small:
        w.emit("data/trips.json", dumps(small))
    for name, public in maps.items():  # also before it
        w.link(f"data/tiles/{public}", tdir / name)
    collections = {}
    for cid, slug, title, kind, color, sort, by_program, ko, auto in conn.execute(
            "SELECT id, slug, title, kind, color, sort, found, ko, auto FROM collections ORDER BY id"):
        (n,) = conn.execute(
            "SELECT count(*) FROM video_collections vc JOIN videos v ON v.id=vc.video_id"
            " WHERE vc.collection_id=? AND v.off_site=0", (cid,)).fetchone()
        entry = {"slug": slug, "title": title, "kind": kind, "color": color, "sort": sort,
                 "n": n}
        if by_program:                 # 1 = found, 2 = and somebody said that it is right (D-283)
            entry |= {"found": by_program} | ({"ko": ko} if ko else {}) | ({"auto": auto} if auto else {})
        if cid in trips:  # only trips with geo: other archives' bytes stay the same
            entry["has_geo"] = 1
            entry["bbox"] = trips[cid]["bbox"]
            entry["geo_rev"] = trips[cid]["rev"]  # also a cache key for the map page
            if cid in tiles["corridors"]:
                entry["has_tiles"] = 1
                entry["tiles"] = maps[tiles["corridors"][cid]]  # below data/tiles/ (D-068, D-219)
        collections[str(cid)] = entry
    w.emit("data/collections.json", dumps(collections))
    return titles, legs, videos


def _scope(conn, full, totals, flipped=()):
    """(dirty word rows {id: (word, slug, nonhidden_total)}, export_dirty video ids,
    affected year keys). The dirty word ids sit in a TEMP table, never in a
    `IN (?,?,...)` list: one SQL variable per word hits SQLite's variable limit
    (250,000 here) on a large vocabulary."""
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS scope_words "
                 "(word_id INTEGER PRIMARY KEY)")
    conn.execute("DELETE FROM scope_words")
    if full:
        conn.execute("INSERT INTO scope_words SELECT id FROM words")
        vids = [v for (v,) in conn.execute("SELECT id FROM videos")]
        years = {y for (y,) in conn.execute(f"SELECT DISTINCT {EFF_YEAR} FROM videos "
                                            f"WHERE off_site=0 AND indexed_at IS NOT NULL")}
    else:
        conn.execute(
            """INSERT OR IGNORE INTO scope_words
                 SELECT word_id FROM dirty_words
                 UNION SELECT word_id FROM postings WHERE video_id IN
                   (SELECT id FROM videos WHERE export_dirty=1)""")
        conn.executemany("INSERT OR IGNORE INTO scope_words "
                         "SELECT id FROM words WHERE word=?", ((x,) for x in flipped))
        vids = [v for (v,) in conn.execute("SELECT id FROM videos WHERE export_dirty=1")]
        years = set()
        for (y,) in conn.execute(f"SELECT {EFF_YEAR} FROM videos WHERE export_dirty=1"):
            years.add(y)
        for (snap,) in conn.execute(
                "SELECT export_snapshot FROM videos WHERE export_dirty=1 "
                "AND export_snapshot IS NOT NULL"):
            years.add(json.loads(snap)["y"])  # the OLD year a moved video vacated
        for (y,) in conn.execute(
                f"SELECT DISTINCT {EFF_YEAR} FROM videos v JOIN postings p "
                f"ON p.video_id=v.id WHERE v.off_site=0 AND p.word_id IN "
                f"(SELECT word_id FROM scope_words)"):
            years.add(y)  # cold words' single files span all their years
    word_rows = conn.execute("SELECT id, word, slug FROM words WHERE id IN "
                             "(SELECT word_id FROM scope_words)").fetchall()
    conn.commit()  # closes the implicit transaction; TEMP rows are not archive data
    return ({wid: (word, slug, totals.get(wid, 0)) for wid, word, slug in word_rows},
            vids, years)


def _nonhidden_totals(conn):
    """{word_id: occurrences in non-hidden videos} and {word_id: number of these videos}, one pass."""
    totals, spread = {}, {}
    for wid, n, videos in conn.execute(
            "SELECT p.word_id, SUM(p.n), COUNT(*) FROM postings p JOIN videos v ON v.id=p.video_id "
            "WHERE v.off_site=0 GROUP BY p.word_id"):
        totals[wid], spread[wid] = n, videos
    return totals, spread


def _sweep(conn, cfg, w, root, dirty_words, dirty_vids, years, stopset):
    """Per-year decode: emit hot year pages + tokens files; spool cold partials."""
    by_word = {word: (wid, slug, total) for wid, (word, slug, total) in dirty_words.items()}
    dirty_keys = set(by_word) - stopset
    dirty_vidset = set(dirty_vids)
    tmp = root / "site" / ".export-tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    spool = Spool(tmp / "cold.bin")

    try:
        with progress() as prog:
            task = prog.add_task("export sweep", total=len(years))
            for year in sorted(years):
                prog.update(task, description=f"sweep {year}")
                # word -> [bytearray, ...] THIS year only; each bytearray is one
                # page: up to PAGE_OCC comma-joined occurrence fragments
                pages, counts = defaultdict(list), defaultdict(int)
                rows = conn.execute(
                    f"SELECT v.id, t.blob FROM videos v JOIN tokens t ON t.video_id=v.id "
                    f"WHERE v.off_site=0 AND {EFF_YEAR}=? ORDER BY {EFF_DATE}, v.id",
                    (year,)).fetchall()
                for vid, blob in rows:
                    words = tokens_mod.decode(blob)
                    around = Around(words)
                    for i, (t, raw) in enumerate(words):
                        if dirty_keys.isdisjoint(keys(raw)):
                            continue
                        for tok, ctx, nth in around.moments(i):
                            if tok not in dirty_keys:
                                continue
                            frag = occ_fragment(vid, t, ctx, nth)
                            n = counts[tok]
                            if n % PAGE_OCC:
                                page = pages[tok][-1]
                                page += b","
                                page += frag
                            else:
                                pages[tok].append(bytearray(frag))
                            counts[tok] = n + 1
                    if vid in dirty_vidset:
                        w.emit(f"data/tokens/{vid}.json",
                               dumps([[round(t * 10), raw] for t, raw in words]))
                for word, word_pages in pages.items():
                    wid, slug, total = by_word[word]
                    if total > COLD_MAX:  # hot: year pages now, v.json later
                        for i, page in enumerate(word_pages):
                            w.emit(f"data/words/{slug}/{year}-{i}.json",
                                   b"[" + page + b"]")
                    else:  # cold: spool, assemble after all years
                        spool.add(wid, b",".join(word_pages))
                prog.advance(task)

        for wid, (word, slug, total) in dirty_words.items():
            if total == 0 or word in stopset:
                continue  # vanished word or stopword: no file; deletion pass cleans up
            if total > COLD_MAX:
                v = conn.execute(
                    "SELECT p.video_id, p.n FROM postings p JOIN videos vv "
                    "ON vv.id=p.video_id WHERE p.word_id=? AND vv.off_site=0 "
                    "ORDER BY p.video_id", (wid,)).fetchall()
                w.emit(f"data/words/{slug}/v.json", dumps([list(r) for r in v]))
            else:
                w.emit(f"data/words/{slug}.json",
                       cold_word_bytes(word, total, spool.parts(wid)))
    finally:
        spool.close()
        shutil.rmtree(tmp, ignore_errors=True)

    # tokens for export_dirty videos in UNAFFECTED years can't exist (a dirty
    # video's year is always in scope), but a dirty video with no blob (subs
    # pending) generates nothing - deletion scope handles a formerly-exported one.


def _emit_word_index(conn, w, stopset, totals, spread, stats, quiet, shards, tries=None, pictured=()):
    rows = conn.execute("SELECT w.id, w.word, w.slug FROM words w").fetchall()
    entries = [(word, totals.get(wid, 0), slug, wid) for wid, word, slug in rows
               if totals.get(wid, 0) > 0 and word not in stopset]
    w.emit("data/words/top.json", dumps(
        landing.build(conn, [(word, n, wid) for word, n, _, wid in entries], stats, stopset, quiet, tries, pictured)))
    shards(w, "data/words/", {word: [n, slug, spread[wid]] for word, n, slug, wid in entries},
           {word: slug for word, _, slug, _ in entries})


def _emit_shards(w, base, entries, slugs=None):
    """`{word: value}` as index files, by the rule of shard_names; the page's `shardEntry`
    finds a word in them. Returns what stands in their names after `index-`."""
    slugs = slugs or {word: slugify(word) for word in entries}
    shards, names = defaultdict(dict), []
    for word, val in entries.items():
        shards[slugs[word][0]][word] = val
    for c, words in sorted(shards.items()):
        payload = dumps(words)
        if len(gzip.compress(payload.encode("utf-8"))) > SHARD_SPLIT:
            two = defaultdict(dict)
            for word, val in words.items():
                two[shard_names(word, slugs[word])[0]][word] = val
            for c2, sub in sorted(two.items()):
                w.emit(f"{base}index-{c2}.json", dumps(sub))
                names.append(c2)
        else:
            w.emit(f"{base}index-{c}.json", dumps(words))
            names.append(c)
    return names


def shard_names(word, slug):
    """(split, unsplit) index shard keys of a word (D-067); `shardNames` in
    site/wordlib.js mirrors it from the word alone. Unsplit: the slug's first char.
    Split: its first two, except that every word with no ASCII letter or digit has
    the slug prefix `w_` (D-046), which would split into one shard as big as before;
    those go by the 256-code-point block of their first character instead
    (`w_c5` holds Hangul syllables from U+C500), one shard per block."""
    two = slug[:2]
    if two == "w_":
        two = f"w_{ord(word[0]) >> 8:x}"
    return two, slug[0]


def _scope_matcher(conn, dirty_words, dirty_vids):
    """Predicate: is this export_state path inside the regenerated scope?
    A word path is in scope when its slug belongs to a dirty word, or to no word
    at all (an orphan: the leftover of an older slug rule, D-046)."""
    dirty_slugs = {slug for _, slug, _ in dirty_words.values()}
    all_slugs = {slug for (slug,) in conn.execute("SELECT slug FROM words")}
    tok = {f"data/tokens/{v}.json" for v in dirty_vids}
    prefix = "data/words/"

    def in_scope(path):
        if not path.startswith("data/"):
            return True                      # site shell files: always regenerated
        base = path[:-3] if path.endswith(".gz") else path
        if base in tok or base.startswith(("data/geo/", "data/tiles/", "data/clips/", "data/pictures/", "data/tr/",
                                                 "data/chapters/", "data/streams/", f"{trips_mod.FOLDER}/", f"{country_mod.FOLDER}/", f"{country_mod.GUIDE}/")):  # every run
            return True
        if base.startswith(prefix):
            if base.startswith("data/words/index-") or base == "data/words/top.json":
                return True
            # 'data/words/<slug>.json' (cold) or 'data/words/<slug>/...' (hot)
            slug = base[len(prefix):].split("/", 1)[0].removesuffix(".json")
            return slug in dirty_slugs or slug not in all_slugs
        return base in ("data/meta.json", "data/videos.json", "data/timeline.json",
                        "data/titles.json", "data/collections.json", "data/trips.json",
                        "data/places.json", "data/countries.geojson", world.NAME, marker.NAME, travel.NAME, "data/stats.json",
                        "data/moments.json", "data/achievements.json", "data/recap.json", "data/counters.json", year_mod.NAME, guess.NAME, news.NAME, ideas.NAME, people.NAME, spellings.NAME,
                        "data/ngrams.json")  # no longer written (D-085): goes away
    return in_scope
