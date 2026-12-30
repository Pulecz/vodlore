"""The small picture of every video (D-119): YouTube's own, 320 x 180, asked for once, no cookies.
The few that a page shows large come in large, too (D-150): 1280 x 720, for the whole screen of
a year, for the newest stream on the first page, and for the days of the game that have no pictures of the
place (frames.py).

`data/pictures/<youtube_id>.jpg` is the archive's copy, `data/pictures/large/` holds the large
ones; the export places them beside the page, so a visitor never asks YouTube. An empty file
says that YouTube had none: delete it to ask again. `picture = false` in overrides.toml keeps
one video's pictures off the site, and a video that leaves the site takes them with it.
"""

import datetime, random, re, shutil, subprocess, time
from collections import Counter
from pathlib import Path

from . import guess, ui, year

DIR = "data/pictures"
LARGE = f"{DIR}/large"
URL = "https://i.ytimg.com/vi/{}/{}.jpg"
NAMES = {DIR: "mqdefault", LARGE: "maxresdefault"}
MAX_BYTES = {DIR: 200_000, LARGE: 800_000}         # a small one is 5 to 20 KB, a large one 60 to 250
PAUSE = (0.1, 0.3)          # seconds between two
IN_A_ROW = 3                # so many failures one after another end the run
YID_RE = re.compile(r"[A-Za-z0-9_-]{11}")


def ready(conn, root, where=DIR):
    """{video id: file} of the pictures the site shows; LARGE: of the large ones."""
    folder = Path(root) / where
    have = {p.stem: p for p in folder.glob("*.jpg") if p.stat().st_size} if folder.is_dir() else {}
    return {vid: have[yid] for vid, yid in conn.execute(
        "SELECT id, youtube_id FROM videos WHERE off_site=0 AND no_picture=0 ORDER BY id") if yid in have}


def wanted(conn, root):
    """Videos nobody asked YouTube about yet, the newest first."""
    have = {p.stem for p in (Path(root) / DIR).glob("*.jpg")}
    return [yid for (yid,) in conn.execute(
        "SELECT youtube_id FROM videos WHERE off_site=0 AND no_picture=0 AND yt_removed_at IS NULL "
        "ORDER BY COALESCE(date_override, stream_date) DESC, id DESC")
        if yid not in have and YID_RE.fullmatch(yid)]


def wanted_large(conn, root, waiting=()):
    """Those a page shows large and nobody asked about yet. Only of a video that has a small one,
    so a video without a picture, or one that the operator took off, is never asked for again."""
    have, small = {p.stem for p in (Path(root) / LARGE).glob("*.jpg")}, ready(conn, root)
    # the game's days are drawn weeks ahead (D-197), so a picture is here before its day
    today = datetime.datetime.now(datetime.UTC).date().isoformat()
    seen = Counter(p.name[:11] for p in (Path(root) / DIR / "at").glob("*.jpg") if p.stat().st_size)
    asked = [vid for (vid,) in conn.execute("SELECT video_id FROM guess_days WHERE day >= ? ORDER BY day, n", (today,))
             if vid in small and vid not in waiting and seen[small[vid].stem] < guess.FEWEST]
    newest = [vid for (vid,) in conn.execute("SELECT id FROM videos WHERE COALESCE(date_override, stream_date) IS NOT NULL "
                                             "ORDER BY COALESCE(date_override, stream_date) DESC, id DESC") if vid in small and vid not in waiting][:1]
    return [small[vid].stem for vid in dict.fromkeys([*newest, *year.pictured(conn, small, waiting), *asked]) if small[vid].stem not in have]


def get(url, tmp, most):
    """The HTTP status of one download into `tmp`; 0 when no answer came. curl keeps the limits
    on size and on the whole time, and follows no redirect."""
    r = subprocess.run(["curl", "-q", "--silent", "--globoff", "--proto", f"={url.split(':')[0]}", "--max-time", "20",
                        "--max-filesize", str(most), "--output", str(tmp),
                        "--write-out", "%{http_code}", "--", url],
                       capture_output=True, text=True)
    # an older curl keeps the limit only when the server says a size
    return int(r.stdout) if r.returncode == 0 and r.stdout.isdecimal() and (not Path(tmp).exists() or Path(tmp).stat().st_size <= most) else 0


def _is_jpeg(path):
    with open(path, "rb") as f:
        return f.read(3) == b"\xff\xd8\xff"


def fetch(conn, root, limit=None, dry=False, waiting=()):
    """Get the missing ones, the large after the small: which are wanted large depends on those.
    `waiting`: videos whose places may not show yet; a large picture would tell of a new country.
    False when the run ended early: YouTube refused, or no answer came."""
    small = wanted(conn, root)[:limit]
    if dry:
        large = wanted_large(conn, root, waiting)[:None if limit is None else limit - len(small)]
        print(f"pictures: {len(small)} to get" + (f", and {len(large)} large" if large else "")
              if small or large else "pictures: none missing")
        return True
    if small and not _all(root, DIR, small):
        return False
    large = wanted_large(conn, root, waiting)[:None if limit is None else limit - len(small)]
    if not small and not large:
        print("pictures: none missing")
    return not large or _all(root, LARGE, large)


def _all(root, where, todo):
    if not shutil.which("curl"):
        ui.warn("pictures: not installed: curl. The site gets no new pictures without it.")
        return False
    folder = Path(root) / where
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / "download.part"
    got = none = failed = row = 0
    why = ""
    with ui.progress() as bar:
        for yid in bar.track(todo, description="pictures"):
            tmp.unlink(missing_ok=True)
            code = get(URL.format(yid, NAMES[where]), tmp, MAX_BYTES[where])
            if code == 200 and _is_jpeg(tmp):
                tmp.replace(folder / f"{yid}.jpg")
                got, row = got + 1, 0
            elif code == 404:
                (folder / f"{yid}.jpg").touch()
                none, row = none + 1, 0
            elif code in (403, 429):
                why = f"YouTube refuses ({code}); try again tomorrow"
                break
            else:
                failed, row = failed + 1, row + 1
                if row == IN_A_ROW:
                    why = f"{row} in a row failed (last answer: {code or 'none'})"
                    break
            time.sleep(random.uniform(*PAUSE))
    tmp.unlink(missing_ok=True)
    print(f"pictures: {got} new{', large' if where == LARGE else ''}" + (f", {none} that YouTube does not have" if none else "")
          + (f", {failed} failed" if failed else "")
          + (f", {len(todo) - got - none - failed} not asked for" if why else ""))
    if why:
        ui.warn(f"pictures: stopped, {why}. What is here stays; the next run goes on.")
    return not why
