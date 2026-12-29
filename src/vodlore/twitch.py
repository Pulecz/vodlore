"""`vodlore twitch CHANNEL` - what viewers clipped live, as proposals for chosen moments
(T-080, D-127, D-141, DESIGN section 19).

A clip's second in the live video is not its second in the published one, where things were cut
out. So nothing is counted: the clip is recognised by `vid2text` like a stream without captions,
and three words in a row that a stream of those days has too vote for one shift between the two
clocks. What was cut out has no words there and finds nothing, as it should.

The clip itself is deleted at once. Its words and its name stay in `data/twitch/`, so nothing is
loaded twice, and a clip without a place is looked for again when more streams have words.
"""

import datetime, json, os, re, shutil, tempfile
from collections import defaultdict
from pathlib import Path

from . import listen, tokens
from .fetch import run_ytdlp
from .report import EFF_DATE
from .subs import parse_sub
from .tokenizer import tokenize
from .ui import console, escape, trunc

DIR = "data/twitch"
LIST = f"{DIR}/clips.json"
RANGES = ("24hr", "7d", "30d", "all")
CHANNEL_RE = re.compile(r"[A-Za-z0-9_]{2,25}")
CLIP_RE = re.compile(r"https://(?:www\.|clips\.)?twitch\.tv/[\w/-]{1,200}")
LOOKED_AT = 100              # the most watched clips that a run asks for
RUN, WITHIN = 3, 3.0         # words in a row; seconds that two clocks may differ
SHARE, LEAST = 0.3, 5        # of a clip's runs that agree on one shift, and how many at least (S8)


def read(root):
    """{clip id: {"title", "views", "at", "seconds", "video", "t"}}; `video` is None without a place. `deaf`: how
    often it could not be heard."""
    try:
        return json.loads((Path(root) / LIST).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def runs(words):
    """[(second, three words in a row)]"""
    flat = [(t, w) for t, raw in words for w in tokenize(raw)]
    return [(flat[i][0], tuple(w for _, w in flat[i:i + RUN])) for i in range(len(flat) - RUN + 1)]


def agree(said, words):
    """(how many runs of the clip agree on one shift, the shift in seconds)"""
    at, wanted = defaultdict(list), {r for _, r in said}
    for t, r in runs(words):
        if r in wanted:
            at[r].append(t)
    shifts = sorted((t - tc, i) for i, (tc, r) in enumerate(said) for t in at[r])
    best, first, inside = (0, 0.0), 0, defaultdict(int)
    for shift, i in shifts:
        inside[i] += 1
        while shift - shifts[first][0] > WITHIN:
            old = shifts[first][1]
            inside[old] -= 1
            if not inside[old]:
                del inside[old]
            first += 1
        if len(inside) > best[0]:
            best = len(inside), shifts[first][0]
    return best


def place(said, days):
    """(stream, second) or None. `days`: for each day, the oldest first, {stream: its words}. The
    first day wins: a streamer watches the best clips again on a later one."""
    if len(said) < LEAST:
        return None
    for streams in days:
        votes, shift, yid = max(((*agree(said, words), yid) for yid, words in streams.items()), default=(0, 0, None))
        if votes >= LEAST and votes / len(said) >= SHARE:
            return yid, max(0, int(shift))
    return None


def _days(conn, at):
    """The streams with words of the day before, the day and the day after, one day at a time."""
    day = datetime.datetime.fromtimestamp(at, datetime.UTC).date()
    for n in (-1, 0, 1):
        yield {yid: tokens.decode(blob) for yid, blob in conn.execute(
            f"SELECT youtube_id, blob FROM videos JOIN tokens ON video_id=videos.id WHERE off_site=0 AND {EFF_DATE}=?",
            ((day + datetime.timedelta(days=n)).isoformat(),))}


def _ask(channel, since, ytdlp):
    """[{"id", "url", "title", "views", "at", "seconds"}], the most watched first."""
    code, out, err = run_ytdlp(["--ignore-config", "--flat-playlist", "--playlist-end", str(LOOKED_AT), "-J",
                                f"https://www.twitch.tv/{channel}/clips?filter=clips&range={since}"], ytdlp)
    try:
        rows = json.loads(out)["entries"] if code == 0 else None
    except (ValueError, KeyError, TypeError):
        rows = None
    if rows is None:
        raise SystemExit(f"twitch: no list of clips: {next((ln for ln in reversed(err.splitlines()) if ln.strip()), 'no answer')[-160:]}")
    return [{"id": str(e["id"]), "url": e["url"], "title": " ".join(str(e.get("title") or "").split())[:200],
             "views": int(e.get("view_count") or 0), "at": int(e["timestamp"]), "seconds": int(e.get("duration") or 0)}
            for e in rows if e.get("timestamp") and re.fullmatch(r"[\w-]{1,100}", str(e.get("id"))) and CLIP_RE.fullmatch(str(e.get("url")))]


CLIP_BYTES, CLIP_TIME = 200_000_000, 600        # of one clip, which is a minute long; seconds
IN_A_ROW = 3                 # clips without an answer from vid2text that end a run; so often one clip is tried


class Unheard(Exception):
    """The clip is here and has no words; the message says why."""


def _words(clip, home, lang, ytdlp, vid2text):
    """Load one clip, hear it, delete it; its words stay as `<id>.srt`. False when Twitch refused."""
    with tempfile.TemporaryDirectory(prefix=".clip-", dir=home) as d:
        code, _, _ = run_ytdlp(["--ignore-config", "--no-playlist", "--no-progress", "-f", "worst", "--max-filesize", str(CLIP_BYTES),
                                "-o", str(Path(d) / "clip.%(ext)s"), clip["url"]], ytdlp, timeout=CLIP_TIME)
        files = [f for f in Path(d).glob("clip.*") if f.suffix not in (".part", ".ytdl")]
        if code or len(files) != 1 or files[0].stat().st_size > CLIP_BYTES:         # yt-dlp knows the size only when it is told one
            return False
        try:
            srt, _, _ = listen.hear(files[0], lang, vid2text)
        except SystemExit as e:
            raise Unheard(str(e).splitlines()[0])
        os.replace(srt, home / f"{clip['id']}.srt")
    return True


def run(conn, cfg, root, channel, limit=20, since="all", lang=None, dry=False, ytdlp="yt-dlp", vid2text="vid2text"):
    """Hear up to `limit` new clips and look for the place of each. Returns {"heard", "found", "why"}."""
    root, home = Path(root), Path(root) / DIR
    if not CHANNEL_RE.fullmatch(channel):
        raise SystemExit(f"twitch: {channel!r} is not the name of a channel; it is the last part of twitch.tv/NAME")
    known = read(root)
    deaf = {cid: c["deaf"] for cid, c in known.items() if "deaf" in c}
    new = [c for c in _ask(channel, since, ytdlp) if c["id"] not in known or deaf.get(c["id"], IN_A_ROW) < IN_A_ROW]
    new.sort(key=lambda c: deaf.get(c["id"], 0))            # what could not be heard stands behind, or it would end every run
    print(f"twitch: {len(new)} new clip(s) among the {LOOKED_AT} most watched; {len(new[:limit])} in this run")
    done = {"heard": 0, "found": 0, "why": ""}
    if dry:
        for c in new[:limit]:
            print(f"  {datetime.datetime.fromtimestamp(c['at'], datetime.UTC):%Y-%m-%d}  {c['seconds']:3} s  {c['views']:9,} views  {trunc(c['title'])}")
        return done
    if new[:limit]:
        listen.tool(vid2text)
        home.mkdir(parents=True, exist_ok=True)
        for old in home.glob(".clip-*"):       # of a run that was killed; the lock says nobody uses it
            shutil.rmtree(old)
    refused = unheard = 0
    for c in new[:limit]:
        try:
            came = _words(c, home, lang, ytdlp, vid2text)
        except Unheard as e:
            unheard += 1
            known[c["id"]] = _row(c) | {"deaf": deaf.get(c["id"], 0) + 1}
            _write(root, known)
            console.print(f"  {c['id']}  [red]not heard[/]  {escape(str(e))}", soft_wrap=True)
            if unheard == IN_A_ROW:
                done["why"] = f"{IN_A_ROW} clips in a row could not be heard: {e}"
                break
            continue
        if not came:
            refused += 1
            console.print(f"  {c['id']}  [red]refused[/]", soft_wrap=True)
            if refused >= cfg.halt_after_consecutive_rate_limits:
                done["why"] = f"Twitch refused {refused} clips in a row; try again later"
                break
            continue
        refused = unheard = 0
        done["heard"] += 1
        known[c["id"]] = _row(c)
        _write(root, known)
    for cid, c in known.items():
        if c["video"] or not (home / f"{cid}.srt").is_file():
            continue
        if at := place(runs(parse_sub(home / f"{cid}.srt", cfg.collapse_gap, cfg.censor_token)), _days(conn, c["at"])):
            c["video"], c["t"] = at
            done["found"] += 1
            console.print(f"  {cid}  [green]found[/]  {c['video']} at {c['t']} s  {escape(trunc(c['title']))}", soft_wrap=True)
    _write(root, known) if known else None
    print(f"twitch: {done['heard']} heard, {done['found']} found in the published videos; "
          f"{sum(not c['video'] for c in known.values())} without a place" + (f" - STOPPED: {done['why']}" if done["why"] else ""))
    if done["found"]:
        print("`vodlore admin` proposes them under \"Moments to choose from\"; nothing is on the site by itself.")
    return done


def _row(clip):
    return {k: clip[k] for k in ("title", "views", "at", "seconds")} | {"video": None, "t": None}


def _write(root, known):
    tmp = root / (LIST + ".tmp")
    tmp.write_text(json.dumps(known, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, root / LIST)

