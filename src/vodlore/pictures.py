"""The small picture of every video (D-119): YouTube's own, 320 x 180, asked for once, no cookies.

`data/pictures/<youtube_id>.jpg` is the archive's copy; the export places it beside the page, so
a visitor never asks YouTube. An empty file says that YouTube had none: delete it to ask
again. `picture = false` in overrides.toml keeps one video's picture off the site, and a
video that leaves the site takes its picture with it.
"""

import random, re, shutil, subprocess, time
from pathlib import Path

from . import ui

DIR = "data/pictures"
URL = "https://i.ytimg.com/vi/{}/mqdefault.jpg"
MAX_BYTES = 200_000         # one is 5 to 20 KB
PAUSE = (0.1, 0.3)          # seconds between two
IN_A_ROW = 3                # so many failures one after another end the run
YID_RE = re.compile(r"[A-Za-z0-9_-]{11}")


def ready(conn, root):
    """{video id: file} of the pictures the site shows."""
    folder = Path(root) / DIR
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


def _get(yid, tmp):
    """The HTTP status of one download into `tmp`; 0 when no answer came. curl keeps the limits
    on size and on the whole time, and follows no redirect."""
    url = URL.format(yid)
    r = subprocess.run(["curl", "--silent", "--proto", f"={url.split(':')[0]}", "--max-time", "20",
                        "--max-filesize", str(MAX_BYTES), "--output", str(tmp),
                        "--write-out", "%{http_code}", "--", url],
                       capture_output=True, text=True)
    return int(r.stdout) if r.returncode == 0 and r.stdout.isdigit() else 0


def _is_jpeg(path):
    with open(path, "rb") as f:
        return f.read(3) == b"\xff\xd8\xff"


def fetch(conn, root, limit=None, dry=False):
    """Get the missing ones. False when the run ended early: YouTube refused, or no answer came."""
    todo = wanted(conn, root)[:limit]
    if dry or not todo:
        print(f"pictures: {len(todo)} to get" if todo else "pictures: none missing")
        return True
    if not shutil.which("curl"):
        ui.warn("pictures: not installed: curl. The site gets no new pictures without it.")
        return False
    folder = Path(root) / DIR
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / "download.part"
    got = none = failed = row = 0
    why = ""
    with ui.progress() as bar:
        for yid in bar.track(todo, description="pictures"):
            tmp.unlink(missing_ok=True)
            code = _get(yid, tmp)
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
    print(f"pictures: {got} new" + (f", {none} that YouTube does not have" if none else "")
          + (f", {failed} failed" if failed else "")
          + (f", {len(todo) - got - none - failed} not asked for" if why else ""))
    if why:
        ui.warn(f"pictures: stopped, {why}. What is here stays; the next run goes on.")
    return not why
