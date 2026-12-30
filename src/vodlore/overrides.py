"""data/overrides.toml import (M1) - files-canonical per-video manual fields.

Full sync every mutating run: mentioned videos get their override columns set,
unmentioned videos get them RESET - the toml is the single source of truth, so
deleting an entry (or the whole file) cleanly undoes it. Exception: local_path
is only ever SET (ingest owns it otherwise; resetting would clobber ingested
paths). A broken file is skipped LOUDLY and applies nothing - the DB keeps the
previous good state; you cannot break the archive by editing tomls. Only the export stops
then (`check`, D-170): the file says what the site must not show.
"""

import datetime, difflib, json, re, tomllib
from pathlib import Path

from . import archive, takeout, ui

FILE = "data/overrides.toml"
KNOWN_KEYS = {"hidden", "reviewed", "date", "title", "local_path", "note", "cut", "picture"}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def apply(conn, root):
    """Sync overrides into the videos table. Returns True if applied (even if
    empty), False if the file was broken and skipped."""
    path = Path(root) / FILE
    entries, blocked = {}, []
    if path.exists():
        try:
            entries, blocked = _parse(path)
        except SystemExit:
            raise
        except _Broken as e:
            ui.warn(f"{FILE}: {e} - file SKIPPED, previous overrides kept; "
                    f"nothing else was affected")
            return False

    changed, missing = 0, []
    with conn:
        old = {w for (w,) in conn.execute("SELECT word FROM blocked_words")}
        if old != set(blocked):  # titles and chapter names: any video may hold one
            conn.execute("DELETE FROM blocked_words")
            conn.executemany("INSERT INTO blocked_words VALUES (?)", ((w,) for w in set(blocked)))
        for yid, o in entries.items():
            known = conn.execute("SELECT 1 FROM videos WHERE youtube_id=?",
                                 (yid,)).fetchone()
            if not known:
                missing.append(yid)
                continue
            cur = conn.execute(
                """UPDATE videos SET hidden=:hidden, reviewed=:reviewed,
                   title_override=:title, note=:note, date_override=:date, cuts=:cuts,
                   no_picture=:no_picture, export_dirty=1
                   WHERE youtube_id=:yid AND (hidden IS NOT :hidden
                     OR reviewed IS NOT :reviewed OR title_override IS NOT :title
                     OR note IS NOT :note OR date_override IS NOT :date
                     OR cuts IS NOT :cuts OR no_picture IS NOT :no_picture)""",
                {"yid": yid, **{k: o.get(k) for k in ("title", "note", "date")},
                 "cuts": json.dumps(o["cut"]) if o.get("cut") else None,
                 "no_picture": int(not o.get("picture", True)),
                 "hidden": int(o.get("hidden", False)),
                 "reviewed": int(o.get("reviewed", False))})
            changed += cur.rowcount
            if "local_path" in o:
                cur = conn.execute(
                    "UPDATE videos SET local_path=?, export_dirty=1 "
                    "WHERE youtube_id=? AND local_path IS NOT ?",
                    (o["local_path"], yid, o["local_path"]))
                changed += cur.rowcount
        # reset override columns on every video the file no longer mentions
        not_in = (f"youtube_id NOT IN ({','.join('?' * len(entries))}) AND "
                  if entries else "")
        cur = conn.execute(
            f"""UPDATE videos SET hidden=0, reviewed=0, title_override=NULL,
                note=NULL, date_override=NULL, cuts=NULL, no_picture=0, export_dirty=1
                WHERE {not_in}(hidden != 0 OR reviewed != 0
                  OR title_override IS NOT NULL OR note IS NOT NULL
                  OR date_override IS NOT NULL OR cuts IS NOT NULL OR no_picture != 0)""", tuple(entries))
        changed += cur.rowcount
    ui.warn_missing(FILE, missing, "their entries wait until it has them")
    if entries or changed:
        print(f"overrides: {len(entries)} entries, {changed} videos updated")
    return True


def check(root):
    """The export asks this before it writes: with a mistake in the file nobody knows what is taken out."""
    path = Path(root) / FILE
    try:
        if path.exists():
            _parse(path)
    except (_Broken, OSError) as e:
        raise SystemExit(f"export: {FILE}: {e} - correct it first: the file says what the site must not show (nothing written)")


class _Broken(Exception):
    pass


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
    for section in raw:
        if section not in ("videos", "blocked_words"):
            hint = difflib.get_close_matches(section, ["videos", "blocked_words"], 1)
            raise _Broken(f"unknown section [{section}]"
                          + (f" - did you mean [{hint[0]}]?" if hint else
                             "; entries look like [videos.<youtube_id>]"))
    blocked = raw.get("blocked_words", [])
    if not isinstance(blocked, list) or not all(isinstance(w, str) for w in blocked):
        raise _Broken('blocked_words must be a list of words, as in blocked_words = ["Jane Doe"]')
    for w in blocked:
        if not takeout.phrases([w]):
            raise _Broken(f"blocked_words: {w!r} holds no word")
    entries = {}
    for yid, o in raw.get("videos", {}).items():
        if not isinstance(o, dict):
            raise _Broken(f"videos.{yid} = ... is not a table - write [videos.{yid}] "
                          f"with keys on their own lines")
        for k, v in o.items():
            if k not in KNOWN_KEYS:
                hint = difflib.get_close_matches(k, KNOWN_KEYS, 1)
                raise _Broken(f"[videos.{yid}] unknown key '{k}'"
                              + (f" - did you mean '{hint[0]}'?" if hint else
                                 f" (known: {', '.join(sorted(KNOWN_KEYS))})"))
            if k in ("hidden", "reviewed", "picture") and not isinstance(v, bool):
                raise _Broken(f"[videos.{yid}] {k} must be true/false, got {v!r}")
            if k == "date":
                if isinstance(v, datetime.date):  # bare 2024-03-02 is a TOML date
                    o[k] = v = v.isoformat()
                if not isinstance(v, str) or not DATE_RE.match(v):
                    raise _Broken(f"[videos.{yid}] date must be YYYY-MM-DD, got {v!r}")
            if k == "cut":
                try:
                    o[k] = sorted(takeout.parse_span(x) for x in (v if isinstance(v, list) else [v]))
                except ValueError as e:
                    raise _Broken(f"[videos.{yid}] {e}")
            if k in ("title", "local_path", "note") and not isinstance(v, str):
                raise _Broken(f"[videos.{yid}] {k} must be a string, got {v!r}")
        entries[yid] = o
    return entries, blocked
