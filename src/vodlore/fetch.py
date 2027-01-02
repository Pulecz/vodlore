"""yt-dlp subprocess wrapper (M1) - discover + combined fetch (meta+subs).

Error classification COPIED from an older tool of the owner's
(proven against real YouTube throttling). Order matters and is pinned by tests:
bot-challenge/rate-limit ("HTTP Error 429" lives in BOTH the bot and transient
lists) wins over age-gate, which wins over gone, which wins over transient.
A rate-limit HALTS the whole run (cooldowns are minutes-to-hours; backoff just
burns quota); everything else parks the single row and the batch moves on.
"""

import datetime, json, hashlib, math, random, re, subprocess, sys, threading, time
from pathlib import Path

from . import db, elsewhere
from .diary import YID_RE
from .subs import pick_sub
from .ui import console, escape, human_size, progress, trunc, warn

# --- classification (copied from yt_triage.retrying, trimmed to vodlore's needs) ---

_BOT_MARKERS = (
    "sign in to confirm you're not a bot",
    "sign in to confirm you are not a bot",
    "sign in to confirm",
    "you're not a bot",
    "http error 429",
    "too many requests",
    "temporarily blocked",
    "captcha",
    "use --cookies-from-browser",
)

_AGE_GATE_MARKERS = (
    "sign in to confirm your age",
    "this video may be inappropriate",
    "confirm your age",
    "this video is age-restricted",
    "video is age restricted",
    "only available on youtube",
    "age-restricted and only available",
)

_GONE_MARKERS = (
    "video unavailable",
    "this video has been removed",
    "this video is no longer available",
    "private video",
    "this video is private",
    "members-only",
    "join this channel to get access",
    "account associated with this video has been terminated",
    "this channel does not exist",
)


def is_bot_challenge(msg):
    m = (msg or "").lower()
    # The broad "sign in to confirm" marker would also true-match the age-gate
    # phrase "Sign in to confirm your age" - age gates park a row, never halt.
    if "confirm your age" in m or "confirm you are old enough" in m:
        return False
    return any(t in m for t in _BOT_MARKERS)


def is_age_gate(msg):
    m = (msg or "").lower()
    if "you're not a bot" in m or "you are not a bot" in m:
        return False
    return any(t in m for t in _AGE_GATE_MARKERS)


def is_gone(msg):
    """Upstream permanently gone/blocked for us: removed, private, members-only.
    Checked AFTER is_bot_challenge/is_age_gate - some challenge pages also say
    "video unavailable", and a bot challenge must halt, not tombstone the row."""
    m = (msg or "").lower()
    if is_bot_challenge(m) or is_age_gate(m):
        return False
    return any(t in m for t in _GONE_MARKERS)


def is_subs_throttle(msg):
    """Only the subtitle DOWNLOAD was refused (429) - the player API answered, so
    the client is not blocked. In practice the requested track is an auto-
    TRANSLATION (yt-dlp #13831: YouTube throttles those, never original-language
    tracks). Must be checked BEFORE is_bot_challenge, whose 'http error 429'
    marker would otherwise claim it and leave the row unparked at the queue head."""
    return is_subs_failure(msg) and "429" in msg


def is_subs_failure(msg):
    """The video answered, its caption download did not (any reason)."""
    return "unable to download video subtitles" in (msg or "").lower()


class RateLimitHalt(SystemExit):
    """Raised when consecutive rate-limits hit the config ceiling; exits nonzero.
    Status columns are the checkpoint - the next run resumes where this one died."""

    def __init__(self, n, subs=False, refused=False):
        if refused:
            msg = (f"halting: {n} consecutive answers without video formats or caption "
                   f"tracks - YouTube is refusing the player request without saying so "
                   f"(a quiet bot check). Re-run later; the rows are parked as errors "
                   f"and retried, nothing is lost")
        elif subs:
            msg = (f"halting: {n} consecutive subtitle downloads refused (HTTP 429) "
                   f"while YouTube's player API still answers - the requested caption "
                   f"track is most likely an auto-TRANSLATION, which YouTube throttles. "
                   f"Set [channel] sub_lang = \".*-orig\" (original spoken language) in "
                   f"vodlore.toml; if it already is, the subtitle endpoint itself is "
                   f"throttling - re-run later (rows are parked, nothing is lost)")
        else:
            msg = (f"halting: {n} consecutive rate-limits / bot challenges from "
                   f"YouTube - cooldowns run minutes-to-hours; re-run later (cron just "
                   f"retries next tick), or attach cookies via [ytdlp] cookies "
                   f"(MANUAL \"Rate limits\")")
        super().__init__(msg)


# --- subprocess boundary (injectable for tests) -----------------------------------

# yt-dlp also takes options from a file yt-dlp.conf in the folder it is started in, so in the archive, which can be
# somebody else's, and from the operator's own settings, which can hold a cookies line. Its options come from here alone (D-214).
OURS = "--ignore-config"


def run_ytdlp(argv, ytdlp="yt-dlp", timeout=None):
    """Run yt-dlp, capture output. Returns (returncode, stdout, stderr); with `timeout` (seconds) it is ended then, as a failure."""
    try:
        p = subprocess.run([ytdlp, OURS, *argv], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 1, "", f"no end after {timeout} s"
    except FileNotFoundError:
        raise SystemExit(f"{ytdlp}: not found - install yt-dlp (see docs/MANUAL.md "
                         f"prerequisites) or put it on PATH")
    return p.returncode, p.stdout, p.stderr


def run_ytdlp_live(argv, on_line, ytdlp="yt-dlp"):
    """run_ytdlp, but every stderr line goes to on_line(str) as it arrives (ffmpeg
    ends its stats lines with a carriage return, so both \\r and \\n split). stdout
    is read on a thread so neither pipe can fill up and stall the child."""
    try:
        p = subprocess.Popen([ytdlp, OURS, *argv], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE)
    except FileNotFoundError:
        raise SystemExit(f"{ytdlp}: not found - install yt-dlp (see docs/MANUAL.md "
                         f"prerequisites) or put it on PATH")
    out = []
    reader = threading.Thread(target=lambda: out.append(p.stdout.read()))
    reader.start()
    err, buf = [], b""
    while chunk := p.stderr.read1(65536):
        err.append(chunk)
        *lines, buf = re.split(rb"[\r\n]", buf + chunk)
        for line in lines:
            if line.strip():
                on_line(line.decode("utf-8", "replace"))
    if buf.strip():
        on_line(buf.decode("utf-8", "replace"))
    reader.join()
    code = p.wait()
    return (code, b"".join(out).decode("utf-8", "replace"),
            b"".join(err).decode("utf-8", "replace"))


STATS_RE = re.compile(r"\bL?size=\s*(\d+)\s*(KiB|kB|MiB|MB|B)?\b.*?"
                      r"\btime=(\d+):(\d\d):(\d\d(?:\.\d+)?)")
UNITS = {"B": 1, "kB": 1000, "KiB": 1024, "MB": 1000 ** 2, "MiB": 1024 ** 2}


def ffmpeg_stats(line):
    """(seconds of output done, bytes written) from one ffmpeg stats line, or None.
    yt-dlp hands a --download-sections fetch to ffmpeg; its own progress hook fires
    once, at the end, while ffmpeg's stats line reaches stderr about twice a second
    (journal 0016, measured on a loopback download)."""
    m = STATS_RE.search(line)
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2) or "B"
    secs = int(m.group(3)) * 3600 + int(m.group(4)) * 60 + float(m.group(5))
    return secs, n * UNITS[unit]


def _sleep_between(cfg, sleeper=time.sleep):
    if cfg.sleep_max > 0:
        sleeper(random.uniform(min(cfg.sleep_min, cfg.sleep_max), cfg.sleep_max))


def _cookie_args(cfg):
    """--cookies argv for a configured cookie file. A configured-but-missing
    file is a hard error - silently fetching cookieless would burn quota and
    look exactly like the rate-limiting cookies were meant to fix."""
    if not cfg.cookies:
        return []
    p = Path(cfg.cookies)
    if not p.is_file():
        raise SystemExit(f"{p}: [ytdlp] cookies file missing - fix the path in "
                         f"vodlore.toml (or the --cookies flag), or unset it")
    return ["--cookies", str(p)]


FEW_GONE = 5          # so many can go at once without a question, in an archive of any size
DAYS_GONE = 3         # on so many different days a scan has to miss more than that before it is believed
MISSING = "discovered_at IS NOT NULL AND yt_removed_at IS NULL AND youtube_id NOT IN (SELECT id FROM seen_ids)"
DAYS = "json_array_length(COALESCE(missed, '[]'))"


# --- discover ----------------------------------------------------------------------

def _videos_of_entries(conn, root, rows, now):
    """A stream that had no video may have one in this scan; the oldest first, so that of two parts the first gets it."""
    for e in reversed(rows):
        yid = e.get("id") if isinstance(e, dict) else None
        if not isinstance(yid, str) or not YID_RE.fullmatch(yid) or conn.execute("SELECT 1 FROM videos WHERE youtube_id=?", (yid,)).fetchone():
            continue
        title, _, _, duration = db.of_info(e)
        at = db.number_of(e.get("release_timestamp") or e.get("timestamp"), below=1 << 33) or now       # what is new in a scan came up about now
        if found := elsewhere.twin(conn, title, db.title_date(title) or datetime.datetime.fromtimestamp(at, datetime.UTC).date().isoformat()):
            elsewhere.became(conn, root, found[1], yid, duration or 0)
            conn.commit()


def discover(conn, cfg, root=None, ytdlp="yt-dlp", now=None, many=False):
    """Flat-scan every [channel] url, upsert rows, stamp/clear yt_removed_at.

    Discover owns metadata columns and never touches ingest-owned local_path/
    subs_path. Stamping runs only after EVERY scan succeeded (a failed scan must
    not mass-tombstone the archive) and only over discovered_at rows (ingest-only
    videos need not be on the channel). A scan that comes back empty, or without more than a tenth of what was
    there, is more likely wrong than true, and the next export would take all of it off the site: nothing is
    stamped then, unless `many` says that it is so. But who takes many streams away at once wants them gone: what is
    missing on DAYS_GONE different days in a row counts as gone, and `in_doubt` has the number until then. An empty
    scan never counts: it says nothing about any of them.
    """
    if not cfg.urls:
        raise SystemExit("vodlore.toml [channel] urls is empty - add the channel, e.g.\n"
                         '  urls = ["https://www.youtube.com/@streamer/streams"]')
    now = int(now if now is not None else time.time())
    cookie_args = _cookie_args(cfg)
    seen, n_new, empty = [], 0, False
    for url in cfg.urls:
        before = len(seen)
        with console.status(f"discover: scanning {escape(url)} ..."):
            code, out, err = run_ytdlp(
                ["--flat-playlist", "--dump-json", *cfg.extra_args, *cookie_args, "--", url],
                ytdlp)
        if code != 0:
            if is_bot_challenge(err):
                raise RateLimitHalt(1)
            raise SystemExit(f"discover failed for {url} (yt-dlp exit {code}) - "
                             f"nothing stamped as removed. Last error line:\n"
                             f"  {err.strip().splitlines()[-1] if err.strip() else '(none)'}")
        rows = [json.loads(line) for line in out.splitlines() if line.strip()]
        if root is not None and conn.execute(f"SELECT 1 FROM videos WHERE youtube_id {elsewhere.OWN} AND unlisted=0").fetchone():
            _videos_of_entries(conn, root, rows, now)
        for e in rows:
            yid = e.get("id") if isinstance(e, dict) else None
            if not isinstance(yid, str) or not YID_RE.fullmatch(yid):          # it becomes the name of files
                if yid:
                    warn(f"discover: {str(yid)[:40]!r} is no id of a video, left out")
                continue
            title, channel, name, duration = db.of_info(e)
            if title in ("[Private video]", "[Deleted video]"):
                continue
            known = conn.execute("SELECT 1 FROM videos WHERE youtube_id=?",
                                 (yid,)).fetchone() is not None
            conn.execute(
                """INSERT INTO videos (youtube_id, title, channel_id, channel_name,
                                       duration, first_seen_at, discovered_at)
                   VALUES (?,?,?,?,?,?,?)
                   ON CONFLICT(youtube_id) DO UPDATE SET
                     title         = COALESCE(excluded.title, title),
                     channel_id    = COALESCE(excluded.channel_id, channel_id),
                     channel_name  = COALESCE(excluded.channel_name, channel_name),
                     duration      = COALESCE(excluded.duration, duration),
                     discovered_at = COALESCE(discovered_at, excluded.discovered_at),
                     yt_removed_at = NULL, missed = NULL""",
                (yid, title, channel, name, duration, now, now))
            n_new += not known
            seen.append(yid)
        console.print(f"  {escape(url)}: {len(seen) - before} videos", soft_wrap=True)
        empty = empty or len(seen) == before

    conn.execute("CREATE TEMP TABLE IF NOT EXISTS seen_ids (id TEXT PRIMARY KEY)")
    conn.execute("DELETE FROM seen_ids")
    conn.executemany("INSERT OR IGNORE INTO seen_ids VALUES (?)", ((i,) for i in seen))
    there, gone = conn.execute("SELECT COUNT(*), COALESCE(SUM(youtube_id NOT IN (SELECT id FROM seen_ids)), 0) FROM videos "
                               "WHERE discovered_at IS NOT NULL AND yt_removed_at IS NULL").fetchone()
    doubt = gone and not many and (empty or gone > max(FEW_GONE, there // 10))
    if doubt and not empty:
        _note_missed(conn, now)
    removed = conn.execute(f"UPDATE videos SET yt_removed_at=?, missed=NULL WHERE {MISSING}" + (f" AND {DAYS} >= {DAYS_GONE}" if doubt else "") + " RETURNING youtube_id", (now,)).fetchall()
    if left := gone - len(removed):
        days = conn.execute(f"SELECT MAX({DAYS}) FROM videos WHERE {MISSING}").fetchone()[0]
        wait = "An empty scan is never believed." if empty else f"Day {days} of {DAYS_GONE}: what is missing on {DAYS_GONE} different days in a row counts as removed."
        warn(f"discover: {left} of {there} videos are not in this scan. That is more likely a scan that went wrong than the truth, so NONE of them is noted as "
             f"removed. {wait} Did they really go? `vodlore discover --many-removed` notes them now, and the next export takes them off the site")
    conn.commit()
    print(f"discover: {len(seen)} on channel, {n_new} new, {len(removed)} newly removed")
    for (yid,) in removed:
        print(f"  removed from channel: {yid} (kept in the archive; leaves the site at the next export unless [site] keep_removed)")
    return len(seen), n_new, len(removed)


def _note_missed(conn, now):
    day = datetime.date.fromtimestamp(now).isoformat()
    for vid, missed in conn.execute(f"SELECT id, missed FROM videos WHERE {MISSING}").fetchall():
        conn.execute("UPDATE videos SET missed=? WHERE id=?", (json.dumps(sorted({*json.loads(missed or "[]"), day})), vid))


def in_doubt(conn):
    """How many videos the last scan of this run did not list although they still count as there."""
    return conn.execute(f"SELECT COUNT(*) FROM videos WHERE {MISSING}").fetchone()[0]


# --- combined fetch (meta + subs, ONE yt-dlp call per video) ------------------------

BATCH_SQL = """
SELECT id, youtube_id, COALESCE(title_override, title) FROM videos
WHERE yt_removed_at IS NULL AND youtube_id NOT GLOB '*.*'
  AND (subs_status != 'unavailable' OR :retry_unavailable)
  AND (
    meta_fetched_at IS NULL
    OR subs_status IN ('pending', 'error')
    OR (subs_status = 'none'
        AND (:retry_none OR COALESCE(stream_ts, first_seen_at) > :none_cutoff))
    OR (subs_path LIKE 'data/heard/%' AND (:retry_none OR COALESCE(stream_ts, first_seen_at) > :none_cutoff))
    OR (subs_status = 'unavailable' AND :retry_unavailable)
  )
ORDER BY fetch_attempts, id
"""
# fetch_attempts first: rows that failed sink behind untried rows, so a few
# persistently failing videos can never block the queue head (rev 12).


def _park_error(conn, cfg, vid):
    """Count one failed attempt; 'error' until error_attempts, then 'unavailable'."""
    (attempts,) = conn.execute(
        "SELECT fetch_attempts FROM videos WHERE id=?", (vid,)).fetchone()
    attempts += 1
    status = "unavailable" if attempts >= cfg.error_attempts else "error"
    conn.execute("UPDATE videos SET subs_status=?, fetch_attempts=? WHERE id=?",
                 (status, attempts, vid))
    return status, attempts


def fetch(conn, cfg, root, limit=None, retry_none=False, retry_unavailable=False,
          ytdlp="yt-dlp", now=None, sleeper=time.sleep):
    """One yt-dlp call per pending video: info.json into data/info/, auto-subs into
    data/subs/. Commits per video (a halt loses nothing; status columns are the
    checkpoint). Transitions per DESIGN.md "Pipeline" - 'fetched' is final here;
    later sub-file edits re-dirty via the index-time re-hash, never a status change.
    """
    from . import listen  # local: it uses this module
    now = int(now if now is not None else time.time())
    root = Path(root)
    cookie_args = _cookie_args(cfg)  # fail fast, before any row is touched
    listen.keep_heard(conn)
    params = {"retry_none": retry_none, "retry_unavailable": retry_unavailable,
              "none_cutoff": now - cfg.retry_none_days * 86400}
    rows = conn.execute(BATCH_SQL + (f" LIMIT {int(limit)}" if limit else ""),
                        params).fetchall()
    (pending,) = conn.execute(
        f"SELECT count(*) FROM ({BATCH_SQL})", params).fetchone()
    console.print(f"fetch: {len(rows)} video(s) this run, "
                  f"{pending - len(rows)} more pending", soft_wrap=True)
    stats = {"fetched": 0, "none": 0, "error": 0, "unavailable": 0}
    consecutive_rl = 0
    with progress() as prog:
        task = prog.add_task("fetch", total=len(rows))

        def say(yid, title, outcome):
            prog.console.print(f"  {yid}  {outcome}  {escape(trunc(title))}",
                               soft_wrap=True)

        for i, (vid, yid, title) in enumerate(rows):
            prog.update(task, description=f"{yid} {trunc(title, 45)}")
            if i:
                _sleep_between(cfg, sleeper)
            info_args = ["--skip-download", "--write-info-json",
                         "--ignore-no-formats-error", "--no-progress",
                         "-P", f"infojson:{root / 'data' / 'info'}",
                         "-P", f"subtitle:{root / 'data' / 'subs'}",
                         "-o", "%(id)s.%(ext)s", *cfg.extra_args, *cookie_args, "--",
                         f"https://www.youtube.com/watch?v={yid}"]
            code, out, err = run_ytdlp(
                ["--write-auto-subs", "--sub-langs", cfg.sub_lang,
                 "--sub-format", "json3/best", *info_args], ytdlp)
            blob = err + "\n" + out

            def salvage(v=vid, y=yid, t=title, args=info_args):
                """Only the captions failed: yt-dlp then writes no info.json at all, so
                ask once more for the metadata alone (D-086)."""
                path = root / "data" / "info" / f"{y}.info.json"
                (known,) = conn.execute("SELECT meta_fetched_at FROM videos WHERE id=?",
                                        (v,)).fetchone()
                if known is not None:
                    return
                if not path.exists():
                    _sleep_between(cfg, sleeper)
                    run_ytdlp(args, ytdlp)
                if path.exists():
                    _apply_info(conn, cfg, root, v, path, now)
                    say(y, t, "[green]metadata[/] (title, date, chapters; the captions "
                        "are asked for again on a later run)")
                else:
                    say(y, t, "[yellow]no metadata either[/]")
            if code != 0 and is_subs_throttle(blob):
                consecutive_rl += 1
                status, attempts = _park_error(conn, cfg, vid)
                stats["error" if status == "error" else "unavailable"] += 1
                say(yid, title, f"[red]subtitles throttled[/] (attempt {attempts}/"
                    f"{cfg.error_attempts}; {consecutive_rl}/"
                    f"{cfg.halt_after_consecutive_rate_limits} before halt) - "
                    f"auto-translated track? see [channel] sub_lang")
                conn.commit()
                if consecutive_rl >= cfg.halt_after_consecutive_rate_limits:
                    _report(stats, halted=True)
                    raise RateLimitHalt(consecutive_rl, subs=True)
                salvage()  # not when halting: a halt sends nothing more
                conn.commit()
                prog.advance(task)
                continue
            if code != 0 and is_bot_challenge(blob):
                consecutive_rl += 1
                say(yid, title, f"[red]rate-limited[/] "
                    f"({consecutive_rl}/{cfg.halt_after_consecutive_rate_limits} before halt)")
                if consecutive_rl >= cfg.halt_after_consecutive_rate_limits:
                    conn.commit()
                    _report(stats, halted=True)
                    raise RateLimitHalt(consecutive_rl)
                prog.advance(task)
                continue  # row untouched - not this video's fault
            if code != 0 and (is_age_gate(blob) or is_gone(blob)):
                consecutive_rl = 0
                conn.execute("UPDATE videos SET subs_status='unavailable' WHERE id=?",
                             (vid,))
                stats["unavailable"] += 1
                say(yid, title, "[yellow]unavailable[/] (age-gated/members-only/"
                    "private; --retry-unavailable forces another try)")
            elif code != 0:
                consecutive_rl = 0
                status, attempts = _park_error(conn, cfg, vid)
                stats["error" if status == "error" else "unavailable"] += 1
                last = blob.strip().splitlines()[-1] if blob.strip() else "(no output)"
                say(yid, title, f"[red]error[/] (attempt {attempts}/{cfg.error_attempts}): "
                    f"{escape(last[:100])}")
                if is_subs_failure(blob):
                    salvage()
            elif _apply_success(conn, cfg, root, vid, yid, now, stats,
                                lambda outcome, t=title, y=yid: say(y, t, outcome)):
                # exit 0, yet no formats and no captions: a refused player request
                # (--ignore-no-formats-error hides it). Not "no captions" (D-070).
                consecutive_rl += 1
                say(yid, title, f"[red]refused[/] (answer without formats or captions; "
                    f"{consecutive_rl}/{cfg.halt_after_consecutive_rate_limits} "
                    f"before halt)")
                if consecutive_rl >= cfg.halt_after_consecutive_rate_limits:
                    conn.commit()
                    _report(stats, halted=True)
                    raise RateLimitHalt(consecutive_rl, refused=True)
            else:
                consecutive_rl = 0
            conn.commit()
            prog.advance(task)
    listen.keep_heard(conn)
    _report(stats)
    return stats


AUTH_ONLY = ("needs_auth", "subscriber_only", "premium_only")


def _playable(formats):
    """True if any format carries video or audio; storyboards (mhtml) carry neither."""
    return any(f.get("vcodec") not in (None, "none") or f.get("acodec") not in (None, "none")
               for f in formats or [])


def _apply_info(conn, cfg, root, vid, info_path, now):
    """Fill one video's metadata and chapters from its info.json; returns the dict. The site is written again only when
    something that it shows is new: a stream asked once more for its captions mostly says what it said before."""
    from . import chapters, db  # local: avoid import cycle at module load
    info = db.read_info(info_path)
    (known, waits), before = conn.execute("SELECT meta_fetched_at, export_dirty FROM videos WHERE id=?", (vid,)).fetchone(), _said(conn, vid)
    ts, date, src = db.stream_date_from_info(info)
    conn.execute(
        """UPDATE videos SET title=COALESCE(?, title), channel_id=COALESCE(?, channel_id),
           channel_name=COALESCE(?, channel_name), duration=COALESCE(?, duration),
           stream_ts=?, stream_date=?, date_source=?,
           info_path=?, meta_fetched_at=? WHERE id=?""",
        (*db.of_info(info),
         ts, date, src, str(info_path.relative_to(root)), now, vid))
    db.apply_title_dates(conn, cfg, root, only_id=vid)  # title date outranks upload time
    if conn.execute("SELECT chapters_sha1 FROM videos WHERE id=?", (vid,)).fetchone()[0] is None:
        chapters.write(conn, vid, chapters.of_info(info))       # else the operator's own stay (D-137)
    conn.execute("UPDATE videos SET export_dirty=? WHERE id=?", (int(waits or known is None or _said(conn, vid) != before), vid))
    return info


def _said(conn, vid):
    """What YouTube said about a stream, as far as a page shows it."""
    return (conn.execute("SELECT title, channel_id, channel_name, duration, stream_ts, stream_date, date_source FROM videos WHERE id=?", (vid,)).fetchone(),
            conn.execute("SELECT t, title FROM chapters WHERE video_id=? ORDER BY seq", (vid,)).fetchall())


def _apply_success(conn, cfg, root, vid, yid, now, stats, say):
    """Apply one exit-0 answer. Returns True when YouTube refused the player request
    without an error (a refusal the caller counts toward the halt), else None."""
    info_path = root / "data" / "info" / f"{yid}.info.json"
    if not info_path.exists():
        # exit 0 but no info.json = yt-dlp surprise; park as transient error
        conn.execute("UPDATE videos SET subs_status='error', "
                     "fetch_attempts=fetch_attempts+1 WHERE id=?", (vid,))
        stats["error"] += 1
        say("[red]error[/]: yt-dlp exit 0 but no info.json written - parked as error")
        return
    info = _apply_info(conn, cfg, root, vid, info_path, now)

    sub = _pick_sub(root / "data" / "subs", yid, info.get("language"),
                    lambda msg: say(f"[yellow]warning[/]: {escape(msg)}"))
    if sub:
        conn.execute(
            """UPDATE videos SET subs_path=?, subs_sha1=?, subs_status='fetched',
               subs_fetched_at=?, fetch_attempts=0, index_dirty=1 WHERE id=?""",
            (str(sub.relative_to(root)), hashlib.sha1(sub.read_bytes()).hexdigest(),
             now, vid))
        stats["fetched"] += 1
        say(f"[green]subs[/] ({human_size(sub.stat().st_size)})")
    elif "formats" in info and not _playable(info["formats"]):
        # No playable format and no caption track: on 2026-11-10, 895 answers like this
        # (763 empty lists, 132 storyboard images only) were stored as "no captions"
        # (journal 0023). A real video always has a stream; only an auth wall explains
        # its absence.
        if info.get("availability") in AUTH_ONLY:
            conn.execute("UPDATE videos SET subs_status='unavailable' WHERE id=?", (vid,))
            stats["unavailable"] += 1
            say(f"[yellow]unavailable[/] ({escape(info['availability'])}; "
                f"--retry-unavailable forces another try)")
            return None
        # parked without counting an attempt: a long refusal must never turn a good
        # video 'unavailable'; 'error' rows re-enter the next batch
        conn.execute("UPDATE videos SET subs_status='error' WHERE id=?", (vid,))
        stats["error"] += 1
        return True
    else:
        conn.execute("UPDATE videos SET subs_status='none', subs_fetched_at=?, "
                     "fetch_attempts=0 WHERE id=?", (now, vid))
        stats["none"] += 1
        say("[yellow]no captions[/]")


def _pick_sub(subs_dir, yid, orig_lang=None, warn=None):
    """Best sub file for a video by the shared rule (subs.pick_sub, D-065): a
    hand-edited SRT dropped next to a fetched auto-sub wins, then the original
    spoken language over a dubbed track's."""
    cands = sorted(subs_dir.glob(f"{yid}.*"))
    return pick_sub(cands, orig_lang, warn) or (cands[0] if cands else None)


# --- clip-range fetch (M4) - the data/clips/ cache behind `super` -------------------

class ClipUnavailable(Exception):
    """This one clip can't be fetched (gone/age-gated/transient error) - the
    supercut skips it loudly and moves on. Never touches subs_status."""


class ClipRefused(Exception):
    """YouTube refused this clip (429 / bot challenge): not the clip's fault and not
    final. The supercut counts these like the caption fetch counts its rate limits
    (one policy, defect D3): `halt_after_consecutive_rate_limits` in a row halts, and
    a run with any refused clip renders nothing, so a rerun gets the whole cut."""


def clip_window(cs, ce, duration=None):
    """Padded int-second fetch window [a, b] for a merged clip range - the cache
    key. Rounds OUTWARD by 1s (margin for extract()'s precise trim), clamped to
    the video duration when known."""
    a = max(0, math.floor(cs) - 1)
    b = math.ceil(ce) + 1
    if duration:
        b = min(b, math.ceil(duration))
    return a, max(b, a + 1)


def clip_format(max_height):
    """yt-dlp -f selector from [clips] max_height (0 = source resolution)."""
    return f"bv*[height<={int(max_height)}]+ba/b" if max_height else "bv*+ba/b"


REJECTED = ".rejected"  # a clip that failed the duration check, moved aside (T-005)


def clip_path(root, yid, a, b):
    """Cached clip file for (youtube_id, window), or None. Skips yt-dlp
    leftovers (.part/.ytdl) with a warning - an interrupted download must not
    pass for a clip - and, quietly, clips already rejected and warned about."""
    for p in sorted(Path(root).glob(f"data/clips/{yid}_{a}-{b}.*")):
        if p.suffix == REJECTED:
            continue
        if p.suffix in (".part", ".ytdl") or ".part" in p.name:
            print(f"! {p.name}: incomplete clip download leftover - delete it "
                  f"(the clip refetches)", file=sys.stderr)
            continue
        return p
    return None


def fetch_clip(cfg, root, yid, a, b, ytdlp="yt-dlp", on_progress=None):
    """Download seconds [a, b] of a video into data/clips/ (cache keyed by
    youtube_id + window); returns the clip Path.

    --force-keyframes-at-cuts is LOAD-BEARING: it re-encodes the section edges
    so the file spans exactly a..b, making clip-relative trim times (t - a)
    correct. Without it yt-dlp cuts on keyframes and the clip's true start in
    VOD time is unknowable - the precise trim would mis-cut.

    on_progress(seconds done, bytes done) is called from ffmpeg's stats lines.
    Raises ClipRefused on a bot challenge/429 (the caller counts them like the
    caption fetch does and halts at the same ceiling), ClipUnavailable otherwise.
    """
    root = Path(root)
    cached = clip_path(root, yid, a, b)
    if cached:
        return cached

    def on_line(line):
        stats = ffmpeg_stats(line)
        if stats and on_progress:
            on_progress(*stats)

    code, out, err = run_ytdlp_live(
        ["--download-sections", f"*{a}-{b}", "--force-keyframes-at-cuts",
         "-f", clip_format(cfg.max_height), "--no-progress",
         "-P", str(root / "data" / "clips"), "-o", f"{yid}_{a}-{b}.%(ext)s",
         *cfg.extra_args, *_cookie_args(cfg), "--",
         f"https://www.youtube.com/watch?v={yid}"], on_line, ytdlp)
    blob = err + "\n" + out
    if code != 0:
        if is_bot_challenge(blob):
            raise ClipRefused(f"{yid} [{a}-{b}s]: refused by YouTube (rate limit or "
                              f"bot challenge)")
        if is_age_gate(blob) or is_gone(blob):
            raise ClipUnavailable(f"{yid} [{a}-{b}s]: unavailable "
                                  f"(age-gated/members-only/private/removed)")
        last = blob.strip().splitlines()[-1] if blob.strip() else "(no output)"
        raise ClipUnavailable(f"{yid} [{a}-{b}s]: {last[:120]}")
    clip = clip_path(root, yid, a, b)
    if clip is None:
        raise ClipUnavailable(f"{yid} [{a}-{b}s]: yt-dlp exit 0 but no clip file written")
    return clip


def _report(stats, halted=False):
    print(f"fetch: {stats['fetched']} with subs, {stats['none']} no captions, "
          f"{stats['error']} errors (retry next run), {stats['unavailable']} unavailable"
          + (" - HALTED on rate limit" if halted else ""))
