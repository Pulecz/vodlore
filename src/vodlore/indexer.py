"""Indexer (M2) - dirty video -> tokens blob / postings / words / optional fts.

Contracts from DESIGN.md "Data store":
- old-word capture + postings replace + dirty_words insert = ONE transaction per
  video (export must never see half-replaced state; the archive lock keeps
  export and index from overlapping).
- fts (when present) stores the NORMALIZED token stream, never raw text - the
  prefilter can only diverge from our tokenizer if we feed it different bytes.
- words.total is recomputed FROM postings after every batch that changed any, never patched;
  zero-total words keep their row (slug stability).
"""

import datetime, hashlib, json, os, time
from collections import Counter
from pathlib import Path

from . import archive, db, fixes, geo, takeout, tokens, translated, wishes
from .search import slugify
from .subs import BadSubs, info_language, parse_sub, pick_sub
from .tokenizer import REV, tokenize
from .ui import console, escape, progress, trunc, warn


SEEN = "archive.db.captions"       # what each caption file was when it was last read; without it all of them are read again (D-274)
FRESH_NS = 2 * 10 ** 9             # a file so young may change once more within the same tick of its disk's clock


def parse_fp(cfg):
    """Everything that shapes a token blob (format pinned in DESIGN.md rev 8)."""
    return f"cg={cfg.collapse_gap};next=1;ct={cfg.censor_token};tok={REV}"      # next: only neighbours collapse


def index(conn, cfg, root, limit=None, now=None):
    root, began = Path(root), time.time()
    now = int(now if now is not None else time.time())
    fp = parse_fp(cfg)
    moved = _repick_pass(conn, root)
    if moved:
        console.print(f"index: {moved} video(s) moved to another caption file "
                      f"(the pick rule: hand edit, original language, -orig track)",
                      soft_wrap=True)
    sha_cache = _rehash_pass(conn, root, fp)
    corrected = fixes.sync(conn, root, warn)
    blocked = takeout.blocked_of(conn)
    changed = takeout.pending(conn)
    today = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).date()
    hold = geo.held(conn, cfg, today)
    with conn:
        hold.mark(conn)
        look, free = hold.due(conn)
        conn.executemany("UPDATE videos SET index_dirty=1 WHERE id=?", ((v,) for v in {*changed, *look, *free}))
    if changed:
        console.print(f"index: {len(changed)} video(s) with a changed takeout", soft_wrap=True)
    if free:
        console.print(f"index: the minutes that {len(free)} video(s) kept back may show now", soft_wrap=True)

    rows = conn.execute(
        "SELECT id, youtube_id, subs_path, COALESCE(title_override, title), cuts, held, duration FROM videos "
        "WHERE index_dirty=1 AND subs_status='fetched' ORDER BY id"
        + (f" LIMIT {int(limit)}" if limit else "")).fetchall()
    use_fts = db.has_fts(conn)
    console.print(f"index: {len(rows)} video(s) to (re)index"
                  + ("" if use_fts else " (no FTS accelerator)"), soft_wrap=True)
    n_tokens_total = waiting = staying = 0
    with progress() as prog:
        task = prog.add_task("index", total=len(rows))
        for vid, yid, subs_path, title, cuts, held, duration in rows:
            prog.update(task, description=f"{yid} {trunc(title, 45)}")
            wrong = None
            try:
                path = archive.own_file(root, subs_path)
                words = parse_sub(path, cfg.collapse_gap, cfg.censor_token)
            except FileNotFoundError:
                wrong = "missing"
            except OSError as e:
                wrong = f"can not be read: {e.strerror}"
            except BadSubs as e:
                wrong = str(e)
            if wrong:
                prog.console.print(f"  {yid}  [red]subs file {escape(wrong)}[/] ({escape(subs_path)}) "
                                   f"- keeping its existing index", soft_wrap=True)
                old = conn.execute("SELECT blob FROM tokens WHERE video_id=?", (vid,)).fetchone() if vid in changed or vid in look else None
                if old is None:
                    prog.advance(task)
                    continue
                words = tokens.decode(old[0])          # what is taken out now goes, whatever became of the file
            cuts = json.loads(cuts or "[]")
            by_hand = None
            if wrong:
                (by_hand,) = conn.execute("SELECT fixes FROM videos WHERE id=?", (vid,)).fetchone()
            elif vid in corrected:
                sha, asked = corrected[vid]
                words, lost = fixes.apply(words, asked)
                by_hand = fixes.record(sha, asked, lost)
                for f in lost:
                    warn(f"{fixes.DIR}/{yid}.toml: \"{f.was}\" does not stand at {fixes.clock(f.at)} any more - not corrected")
            held = hold.make(vid, words, duration, held)
            if held and json.loads(held)["spans"]:
                waiting, staying = waiting + (vid not in hold.stay), staying + (vid in hold.stay)
            words, found = takeout.apply(words, json.loads(takeout.spans(json.dumps(cuts), held)), blocked)
            stream = [tok for _, raw in words for tok in tokenize(raw)]
            counts = Counter(stream)
            n_tokens_total += len(stream)
            with conn:  # ONE transaction per video
                # it reads before it writes, and the desk may write at the same time (counters)
                conn.execute("BEGIN IMMEDIATE")
                old_ids = [r[0] for r in conn.execute(
                    "SELECT word_id FROM postings WHERE video_id=?", (vid,))]
                ids = _word_ids(conn, counts)
                conn.execute("DELETE FROM postings WHERE video_id=?", (vid,))
                conn.executemany(
                    "INSERT INTO postings (word_id, video_id, n) VALUES (?,?,?)",
                    ((ids[w], vid, n) for w, n in counts.items()))
                conn.executemany(
                    "INSERT OR IGNORE INTO dirty_words (word_id) VALUES (?)",
                    ((i,) for i in {*old_ids, *ids.values()}))
                conn.execute(
                    "INSERT OR REPLACE INTO tokens (video_id, n_tokens, parse_fp, blob) "
                    "VALUES (?,?,?,?)", (vid, len(stream), fp, tokens.encode(words)))
                if use_fts:
                    conn.execute("DELETE FROM fts WHERE rowid=?", (vid,))
                    conn.execute("INSERT INTO fts (rowid, text) VALUES (?,?)",
                                 (vid, " ".join(stream)))
                conn.execute(
                    "UPDATE videos SET indexed_at=?, subs_sha1=COALESCE(?, subs_sha1), index_dirty=?, "
                    "taken_out=?, held=?, fixes=?, export_dirty=1 WHERE id=?",
                    (now, None if wrong else sha_cache.get(vid) or _sha1(path), int(bool(wrong)),
                     takeout.record(cuts, blocked, found, counts), held, by_hand, vid))
            prog.advance(task)

    if rows or conn.execute("SELECT EXISTS (SELECT 1 FROM dirty_words)").fetchone()[0]:       # a stream that went, or a run that broke off, left these
        console.print("index: counting the words again", soft_wrap=True)
        with conn:
            conn.execute("UPDATE words SET total = COALESCE((SELECT SUM(n) FROM postings p "
                         "WHERE p.word_id = words.id), 0)")
    (vocab,) = conn.execute("SELECT count(*) FROM words WHERE total > 0").fetchone()
    console.print(f"index: {len(rows)} video(s) done, vocabulary {vocab} words, "
                  f"{n_tokens_total} tokens this run", soft_wrap=True)
    if waiting:
        console.print(f"index: {waiting} new video(s) keep back the minutes around \"hotel\" and the like, and twice as "
                      f"many random ones, until the stay is over", soft_wrap=True)
    if staying:
        console.print(f"index: what {staying} video(s) say about hotels stays hidden: the streamer came back to these towns, or no "
                      f"town is written down (\"Where\" in `vodlore admin`). [site] hold_returns = false turns it off", soft_wrap=True, markup=False)
        if lost := sum(takeout.in_cut(t, json.loads(held)["spans"]) for t, held in conn.execute("SELECT m.t, v.held FROM moments m JOIN videos v ON v.id=m.video_id WHERE v.held IS NOT NULL")):
            console.print(f"index: {lost} moment(s) that you chose lie less than a minute from such talk and stay off the site with it", soft_wrap=True)
    translated.import_all(conn, cfg, root)
    wishes.refresh(conn)
    if not limit:
        db.ran(conn, "index", began)
    return len(rows)


def forget(conn, vid):
    """The words of a stream go, and the next export takes them off the site."""
    conn.execute("INSERT OR IGNORE INTO dirty_words (word_id) SELECT word_id FROM postings WHERE video_id=?", (vid,))
    for table, key in (("postings", "video_id"), ("tokens", "video_id"), *([("fts", "rowid")] if db.has_fts(conn) else [])):
        conn.execute(f"DELETE FROM {table} WHERE {key}=?", (vid,))
    conn.execute("UPDATE videos SET subs_path=NULL, subs_sha1=NULL, indexed_at=NULL, taken_out=NULL, held=NULL, fixes=NULL, index_dirty=0, export_dirty=1 WHERE id=?", (vid,))


def _repick_pass(conn, root):
    """Caption files are the truth (D-001): the file a fetched video is indexed from
    is whatever `pick_sub` chooses among its files in data/subs now (D-065), so a
    hand-edited SRT dropped in later, or a stale track deleted, moves the row. A
    moved row is re-dirtied; `_rehash_pass` then sees the new file's sha.
    Returns how many rows moved."""
    subs_dir = root / "data" / "subs"
    if not subs_dir.is_dir():
        return 0
    groups = {}
    for f in subs_dir.iterdir():
        groups.setdefault(f.name.split(".", 1)[0], []).append(f)
    rows = conn.execute("SELECT id, youtube_id, subs_path FROM videos "
                        "WHERE subs_status='fetched'").fetchall()
    moved = 0
    with conn:
        for vid, yid, subs_path in rows:
            files = groups.get(yid)
            if not files:
                continue  # reported per video in the main loop if it was dirty
            orig = (info_language(root / "data" / "info" / f"{yid}.info.json")
                    if len(files) > 1 else None)
            best = pick_sub(files, orig, lambda msg, y=yid: console.print(
                f"  {y}  [yellow]warning[/]: {escape(msg)}", soft_wrap=True))
            if best is None:
                continue
            rel = str(best.relative_to(root))
            if rel != subs_path:
                conn.execute("UPDATE videos SET subs_path=?, index_dirty=1 WHERE id=?",
                             (rel, vid))
                moved += 1
    return moved


def _rehash_pass(conn, root, fp):
    """Sha1 of every fetched sub file; mismatch vs stored subs_sha1 OR a stale
    parse_fp re-dirties the row (the whole 'drop a polished SRT in and it just
    reprocesses' mechanism). A file is read only when its size or one of its times
    is another one than last time (D-274). Returns {video_id: sha1} to skip double hashing."""
    rows = conn.execute(
        "SELECT v.id, v.subs_path, v.subs_sha1, t.parse_fp FROM videos v "
        "LEFT JOIN tokens t ON t.video_id = v.id "
        "WHERE v.subs_status='fetched' AND v.subs_path IS NOT NULL").fetchall()
    seen, kept, cache, to_read = _seen(root), {}, {}, []
    for vid, subs_path, _, _ in rows:
        try:
            path = archive.own_file(root, subs_path)
            if not path.is_file():
                continue  # reported per-video in the main loop if it was dirty
            if (old := seen.get(subs_path)) and old[:3] == _stamp(path):
                kept[subs_path], cache[vid] = old, old[3]
            else:
                to_read.append((vid, subs_path, path))
        except OSError:
            cache[vid] = None  # the main loop says it
    if to_read:
        console.print(f"index: reading {len(to_read)} of {len(rows)} caption file(s), new or changed since the last time", soft_wrap=True)
    with progress() as prog:
        task = prog.add_task("caption files", total=len(to_read), visible=bool(to_read))
        for vid, subs_path, path in to_read:
            try:
                before = _stamp(path)
                cache[vid] = _sha1(path)
                if before == _stamp(path) and time.time_ns() - max(before[1:]) > FRESH_NS:
                    kept[subs_path] = [*before, cache[vid]]
            except OSError:
                cache[vid] = None
            prog.advance(task)
    with conn:
        conn.executemany("UPDATE videos SET index_dirty=1 WHERE id=?",
                         ((vid,) for vid, _, sha, row_fp in rows if vid in cache and (cache[vid] != sha or row_fp != fp)))
    if kept != seen:
        new = root / f"{SEEN}.new"
        new.write_text(json.dumps(kept), encoding="utf-8")
        os.replace(new, root / SEEN)
    return cache


def _stamp(path):
    """Size and times of a file. The second time changes also when somebody sets the first one back (`cp -p`)."""
    st = path.stat()
    return [st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def _seen(root):
    """{caption file: [size, two times, sha1]}; a file with anything else in it counts as none."""
    try:
        seen = json.loads((root / SEEN).read_text(encoding="utf-8"))
        return {k: v for k, v in seen.items() if isinstance(v, list) and len(v) == 4 and isinstance(v[3], str)}
    except (OSError, ValueError, AttributeError):
        return {}


def _word_ids(conn, counts):
    """{word_key: words.id}, inserting new words (with slug) as needed."""
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS batch_words (word TEXT PRIMARY KEY)")
    conn.execute("DELETE FROM batch_words")
    conn.executemany("INSERT OR IGNORE INTO batch_words VALUES (?)",
                     ((w,) for w in counts))
    ids = dict(conn.execute(
        "SELECT w.word, w.id FROM words w JOIN batch_words b ON b.word = w.word"))
    for w in counts.keys() - ids.keys():
        cur = conn.execute("INSERT INTO words (word, slug) VALUES (?,?)",
                           (w, slugify(w)))
        ids[w] = cur.lastrowid
    return ids


def _sha1(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha1").hexdigest()
