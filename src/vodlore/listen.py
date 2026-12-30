"""`vodlore listen` - words for streams that have no captions, heard by a program at home
(D-126, D-133, DESIGN section 25).

The sound of one stream is loaded without cookies and recognised by the external tool `vid2text`
on this computer's graphics card; then comes the next one. The sound stays for a while, so that a
person can check the words (sounds.py). The words lie in
`data/heard/<youtube id>.<lang>.srt`, never in `data/subs/`: captions that YouTube makes later
win by themselves (indexer._repick). From there on a heard stream goes the way of every
other one: `subs_path` names its file, so corrections, takeouts and held minutes apply.
Where a file lies is also the only mark that a stream was heard: nothing else has to agree.

A run takes hours, so it never holds the archive's lock, and every stream is finished before
the next one begins: stopping it loses at most the stream it works on.
"""

import datetime, hashlib, json, os, re, shutil, subprocess, tempfile, time
from pathlib import Path

from . import elsewhere, recordings, sounds
from .fetch import is_age_gate, is_bot_challenge, is_gone, run_ytdlp
from .report import EFF_DATE, EFF_TITLE
from .subs import parse_sub
from .ui import console, escape, trunc

DIR = "data/heard"
LEFT_OUT = f"{DIR}/left-out.json"   # {youtube id: [day, why]}: asked again after AGAIN days
AGAIN = 30
LOCK = ".vodlore-listen.lock"
LOAD_LOCK = ".vodlore-sound.lock"     # `listen --sound` runs beside a `listen` of many hours
HEARD = f"subs_path LIKE '{DIR}/%'"  # an SQL condition on videos
OLDEST = (0, 4)                      # vid2text: the first that folds a sentence repeated in noise
SOUND = "139/249/233/worstaudio"     # the smallest: 22 MB an hour
SOUND_TWITCH = "Audio_Only/worstaudio/worst"      # 95 MB an hour, and there is nothing smaller
PER_HOUR = 140_000_000               # bytes on the disk while one hour of a stream is worked on
KEEP_FREE = 5_000_000_000
WAITS = (0, 20, 60)                  # YouTube refuses the first ask and takes the same one later (S7)
FEW_WORDS = 10
LANG_RE = re.compile(r"auto-detected language: ([a-z]{2,3}) \(p = ([\d.]+)\)")


def is_heard(subs_path):
    return str(subs_path or "").startswith(DIR + "/")


def tool(vid2text="vid2text"):
    """The version of vid2text, or SystemExit with what to do."""
    try:
        said = subprocess.run([vid2text, "--version"], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout
    except FileNotFoundError:
        raise SystemExit("listen: vid2text is not installed. It recognises speech on this computer; see "
                         "\"Words for streams without captions\" in the manual")
    m = re.search(r"(\d+)\.(\d+)(?:\.\d+)?", said)
    if not m or (int(m[1]), int(m[2])) < OLDEST:
        raise SystemExit(f"listen: vid2text {'.'.join(map(str, OLDEST))} or newer is needed, this is {said.strip() or 'unknown'}: "
                         "an older one writes a sentence twenty times where there was only noise")
    return m[0]


def _left_out(root):
    try:
        return json.loads((root / LEFT_OUT).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def wanted(conn, cfg, root, ids=(), year=None, now=None):
    """[(id, youtube id, title, date, seconds)], newest first: streams on the site without words
    that YouTube had time to caption, and those that only Twitch has yet (D-230). Named ids are taken as they are, a heard one again."""
    now = now or time.time()
    cols = f"id, youtube_id, {EFF_TITLE}, {EFF_DATE} d, duration"
    at_twitch = f"(youtube_id {elsewhere.OWN} AND EXISTS (SELECT 1 FROM recordings r WHERE r.video_id=videos.id AND place='twitch' AND gone=0))"
    if ids:
        rows = [conn.execute(f"SELECT {cols}, subs_status='none' OR {HEARD} OR {at_twitch} FROM videos WHERE youtube_id=?", (y,)).fetchone()
                for y in ids]
        for y, r in zip(ids, rows):
            if r is None or not r[5]:
                raise SystemExit(f"listen: {y} is not in the archive" if r is None else
                                 f"listen: {y} has no video on YouTube, and Twitch has no recording of it" if elsewhere.is_own(y) else
                                 f"listen: {y} has captions of YouTube's, or was not asked for them yet (`vodlore fetch`)")
        return [r[:5] for r in rows]
    day = datetime.date.fromtimestamp(now)
    young = (day - datetime.timedelta(days=cfg.retry_none_days)).isoformat()
    since = (day - datetime.timedelta(days=AGAIN)).isoformat()
    skip = {y for y, (when, _) in _left_out(root).items() if when > since}
    return [r for r in conn.execute(
        f"SELECT {cols} FROM videos WHERE off_site=0 AND yt_removed_at IS NULL AND duration > 0 "
        f"AND (subs_status='none' AND (d IS NULL OR d < ?) OR subs_path IS NULL AND {at_twitch}) AND (? IS NULL OR substr(d, 1, 4) = ?) ORDER BY d DESC, id DESC",
        (young, year, year)) if r[1] not in skip]


def _sound(url, into, ytdlp, sleeper):
    """The file with the sound of a stream at YouTube or Twitch. Raises Refused, or Gone with the reason."""
    for wait in WAITS:
        if wait:
            sleeper(wait)
        code, out, err = run_ytdlp(["--no-playlist", "--no-progress", "-f", SOUND_TWITCH if "twitch.tv/" in url else SOUND,
                                    "-o", str(into / "sound.%(ext)s"), url], ytdlp)
        files = [f for f in into.glob("sound.*") if f.suffix not in (".part", ".ytdl")]
        if code == 0 and len(files) == 1:
            return files[0]
        said = err + "\n" + out
        if not is_bot_challenge(said) and (is_age_gate(said) or is_gone(said)):
            raise Gone("not to be had without cookies (age-gated, for members, or private)")
        for f in into.iterdir():
            f.unlink()
    raise Refused(_reason(err, out))


def _address(conn, yid):
    if not elsewhere.is_own(yid):
        return f"https://www.youtube.com/watch?v={yid}"
    if url := recordings.at_twitch(conn, conn.execute("SELECT id FROM videos WHERE youtube_id=?", (yid,)).fetchone()[0]):
        return url
    raise Gone("Twitch has no recording of it any more")


def _reason(err, out):
    """What YouTube said. The last line of all is mostly yt-dlp telling which format it takes."""
    lines = [ln.strip() for ln in err.splitlines() if ln.strip()]
    errors = [ln for ln in lines if ln.startswith("ERROR")]
    return (errors or lines or [ln.strip() for ln in out.splitlines() if ln.strip()] or ["no answer"])[-1][:200]


class Refused(Exception):
    """YouTube did not give the sound this time."""


class Gone(Exception):
    """This stream will have no words for now; the message says why."""


def hear(sound, lang, vid2text):
    """(path of the SRT, language, probability or None)"""
    cmd = ["nice", "-n", "19", vid2text, str(sound), "-o", str(sound.parent), "-f", "srt", "--words", "--no-vad",
           "--no-auto-prompt", "--no-keep-audio", *(["--lang", lang] if lang else [])]
    # stdout is the live text, with the repeats still in it: never read (vid2text 0.4.0)
    p = subprocess.run(cmd, cwd=sound.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.PIPE, text=True, errors="replace")
    srt = sound.with_suffix(".srt")
    if p.returncode or not srt.exists():
        last = next((ln for ln in reversed(p.stderr.splitlines()) if ln.strip()), "no message")
        raise SystemExit(f"listen: vid2text failed (exit {p.returncode}): {last[-200:]}\nNothing was written for this stream.")
    m = LANG_RE.search(p.stderr)
    if not (lang or m):
        raise SystemExit("listen: vid2text did not say which language it heard; name it with --lang")
    return srt, lang or m[1], float(m[2]) if m and not lang else None


def listen(conn, cfg, root, ids=(), limit=None, year=None, lang=None, dry=False, ytdlp="yt-dlp",
           vid2text="vid2text", sleeper=time.sleep, now=None):
    """Hear up to `limit` streams, one after the other. Returns {"heard", "hours", "bytes", "left", "why"}."""
    root = Path(root)
    rows = wanted(conn, cfg, root, ids, year, now)
    hours = sum(r[4] or 0 for r in rows) / 3600
    todo = rows[:limit]
    print(f"listen: {len(rows)} stream(s) without words, {hours:,.0f} hours; {len(todo)} in this run")
    if dry:
        for _, yid, title, day, dur in todo:
            print(f"  {yid}  {day or 'undated'}  {(dur or 0) / 3600:4.1f} h  {trunc(title or '')}")
        return {"heard": 0, "hours": 0.0, "bytes": 0, "left": len(rows), "why": ""}
    done = {"heard": 0, "hours": 0.0, "bytes": 0, "left": len(rows), "why": ""}
    if not todo:
        return done
    version = tool(vid2text)
    home = root / DIR
    home.mkdir(parents=True, exist_ok=True)
    for old in home.glob(".sound-*"):         # of a run that was killed; the lock says nobody uses it
        shutil.rmtree(old)
    in_a_row = 0
    for vid, yid, title, _, dur in todo:
        need = KEEP_FREE + int((dur or 0) / 3600 * PER_HOUR)
        free = shutil.disk_usage(home).free
        if free < need:                       # what is kept for checking goes before the work stops
            free += sounds.room(root, max(0, sum(size for _, size in sounds.kept(root)) - (need - free)))
        if free < need:
            done["why"] = f"the disk has {free / 1e9:.0f} GB free, this stream needs {need / 1e9:.0f} while it is heard"
            break
        with tempfile.TemporaryDirectory(prefix=".sound-", dir=home) as d:
            began = time.monotonic()
            try:
                sound = _sound(_address(conn, yid), Path(d), ytdlp, sleeper)
                size, loaded = sound.stat().st_size, time.monotonic() - began
                srt, tongue, sure = hear(sound, lang, vid2text)
                words = sum(len(raw.split()) for _, raw in parse_sub(srt, cfg.collapse_gap, cfg.censor_token))
                if words < FEW_WORDS:
                    raise Gone("nobody speaks in it")
            except Refused as e:
                in_a_row += 1
                console.print(f"  {yid}  [red]refused[/]  {escape(str(e))}", soft_wrap=True)
                if in_a_row >= cfg.halt_after_consecutive_rate_limits:
                    done["why"] = f"YouTube refused {in_a_row} streams in a row; try again in some hours"
                    break
                continue
            except Gone as e:
                in_a_row = 0
                _leave(root, yid, str(e), now)
                console.print(f"  {yid}  [yellow]left out[/]  {e}", soft_wrap=True)
                continue
            in_a_row = 0
            if not _keep(conn, root, vid, yid, srt, tongue, now):
                console.print(f"  {yid}  [yellow]captions of YouTube's came meanwhile, they stay[/]", soft_wrap=True)
                continue
            sounds.check(root, yid, False)
            sounds.keep(root, yid, sound, cfg.keep_sound)
        done["heard"] += 1
        done["hours"] += (dur or 0) / 3600
        done["bytes"] += size
        told = f"{tongue}" + (f", only {sure:.0%} sure of the language" if sure is not None and sure < 0.6 else "")
        console.print(f"  {yid}  [green]heard[/]  {(dur or 0) / 3600:.1f} h in {time.monotonic() - began - loaded:.0f} s, "
                      f"{size / 1e6:.0f} MB in {loaded:.0f} s, {words:,} words, {told}  {escape(trunc(title or ''))}", soft_wrap=True)
    done["left"] = len(wanted(conn, cfg, root, (), year, now))
    print(f"listen: {done['heard']} heard ({done['hours']:.1f} hours, {done['bytes'] / 1e9:.2f} GB loaded, "
          f"vid2text {version}); {done['left']} left" + (f" - STOPPED: {done['why']}" if done["why"] else ""))
    if done["heard"]:
        print("The words are on the site after `vodlore index` and `vodlore export`, or the next `vodlore update`.")
        if have := sounds.kept(root):
            print(f"To check them: `vodlore admin`, then Subtitles. The sound of {len(have)} stream(s) is here, "
                  f"{sum(size for _, size in have) / 1e9:.1f} of at most {cfg.keep_sound / 1e9:g} GB.")
    return done


def load_sounds(conn, cfg, root, ids, ytdlp="yt-dlp", sleeper=time.sleep):
    """Only the sound of streams that have words, to check them on the desk. Returns how many came."""
    root = Path(root)
    if not ids:
        raise SystemExit("listen: --sound needs the ids of the streams, the 11 letters of their YouTube address")
    if not cfg.keep_sound:
        raise SystemExit("listen: [listen] keep_sound_gb = 0 in vodlore.toml says that no sound stays here")
    for yid in ids:
        row = conn.execute("SELECT subs_status FROM videos WHERE youtube_id=?", (yid,)).fetchone()
        if not row or row[0] != "fetched":
            raise SystemExit(f"listen: {yid} has no words to check" if row else f"listen: {yid} is not in the archive")
    home = root / DIR
    home.mkdir(parents=True, exist_ok=True)
    for old in home.glob(".load-*"):
        shutil.rmtree(old)
    came = 0
    for yid in ids:
        if (free := shutil.disk_usage(home).free) < KEEP_FREE:
            raise SystemExit(f"listen: the disk has only {free / 1e9:.0f} GB free")
        with tempfile.TemporaryDirectory(prefix=".load-", dir=home) as d:
            began = time.monotonic()
            try:
                sound = _sound(_address(conn, yid), Path(d), ytdlp, sleeper)
            except (Refused, Gone) as e:
                console.print(f"  {yid}  [red]no sound[/]  {escape(str(e))}", soft_wrap=True)
                continue
            size = sound.stat().st_size
            if not sounds.keep(root, yid, sound, cfg.keep_sound):
                console.print(f"  {yid}  [yellow]{size / 1e9:.1f} GB alone are more than keep_sound_gb allows[/]", soft_wrap=True)
                continue
            sounds.check(root, yid, False)
        came += 1
        console.print(f"  {yid}  [green]sound is here[/]  {size / 1e6:.0f} MB in {time.monotonic() - began:.0f} s", soft_wrap=True)
    return came


def _keep(conn, root, vid, yid, srt, lang, now):
    """Put the file in its place, then name it in the database. False when captions came meanwhile."""
    (free,) = conn.execute(f"SELECT subs_status='none' OR {HEARD} OR youtube_id {elsewhere.OWN} FROM videos WHERE id=?", (vid,)).fetchone()
    if not free:
        return False
    path = root / DIR / f"{yid}.{lang}.srt"
    for old in (root / DIR).glob(f"{yid}.*.srt"):
        if old != path:
            old.unlink()                       # heard before, in another language
    os.replace(srt, path)
    with conn:
        conn.execute("UPDATE videos SET subs_path=?, subs_sha1=?, subs_status='fetched', subs_fetched_at=?, index_dirty=1 "
                     "WHERE id=?", (f"{DIR}/{path.name}", hashlib.sha1(path.read_bytes()).hexdigest(),
                                    int(now or time.time()), vid))
    left = _left_out(root)
    if left.pop(yid, None):
        _write(root, left)
    return True


def _leave(root, yid, why, now):
    left = _left_out(root)
    left[yid] = [datetime.date.fromtimestamp(now or time.time()).isoformat(), why]
    _write(root, left)


def _write(root, left):
    tmp = root / (LEFT_OUT + ".tmp")
    tmp.write_text(json.dumps(left, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, root / LEFT_OUT)


def keep_heard(conn):
    """A heard stream whose captions were asked for again, in vain, is still a heard stream.
    Called by every fetch, first and last: a run that was killed is put right by the next."""
    with conn:
        conn.execute(f"UPDATE videos SET subs_status='fetched' WHERE {HEARD} AND subs_status!='fetched'")
