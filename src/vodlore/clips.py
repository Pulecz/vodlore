"""Own clips of chosen moments (T-043, D-082, D-100): short files on the site itself, for the
card on the Moments page. Off until `[clips] on_page = true`.

`make` cuts `data/own/<id>_<second>_<seconds>.mp4` and a still picture beside it, from the
local video when there is one, else from a fetched range. The export links them into
`data/clips/`; a clip whose stream is gone from YouTube, or whose seconds were taken out
since, is not linked any more and so leaves the site."""

import json
import os
import subprocess
from pathlib import Path

from . import archive, fetch, geo, takeout
from .supercut import as_input, clip_drift, has_video

DIR = Path("data") / "own"
HEIGHT = 720
# 30 pictures a second at most and a cap on the bit rate: 20 s of a walk at 60 pictures were
# 10.6 MB, with these 6.2 MB and no visible difference
SCALE = f"scale=-2:'min({HEIGHT},ih)',fps='min(30,source_fps)'"


def name_of(yid, t, length):
    """Without its ending. The length is in the name: a longer clip is a new address, so no
    browser shows the old one from its cache."""
    return f"{yid}_{t}_{length}"


def wanted(conn, waiting=()):
    """[(video id, youtube id, t, seconds, duration, local path, title)] of the moments that
    ask for a clip and may show one."""
    out = []
    for vid, yid, t, length, title, dur, local, cuts, held in conn.execute(
            "SELECT m.video_id, v.youtube_id, m.t, m.clip, m.title, v.duration, v.local_path, v.cuts, v.held "
            "FROM moments m JOIN videos v ON v.id=m.video_id WHERE m.clip IS NOT NULL "
            "AND v.off_site=0 AND v.yt_removed_at IS NULL ORDER BY m.video_id, m.t"):
        cut = any(a < t + length and t < b for a, b in json.loads(takeout.spans(cuts, held) or "[]"))
        if vid not in waiting and not cut:
            out.append((vid, yid, t, length, dur, local, title))
    return out


def ready(conn, cfg, root, waiting=()):
    """{(video id, t): (name, seconds)} of the clips that are made and may show; {} when the
    setting is off."""
    if not cfg.clips_on_page:
        return {}
    root = Path(root)
    return {(vid, t): (name_of(yid, t, length), length)
            for vid, yid, t, length, *_ in wanted(conn, waiting)
            if all((root / DIR / (name_of(yid, t, length) + end)).exists() for end in (".mp4", ".jpg"))}


def make(conn, cfg, root, dry=False, limit=None, ytdlp="yt-dlp"):
    """Make the clips that are missing. Returns how many failed."""
    root = Path(root)
    asked = wanted(conn, geo.fresh(conn, geo.place_limit(cfg)))
    todo = [w for w in asked if not all((root / DIR / (name_of(*w[1:4]) + end)).exists()
                                        for end in (".mp4", ".jpg"))]
    print(f"clips: {len(asked)} moment(s) ask for one, {len(asked) - len(todo)} made, "
          f"{len(todo)} to make" + ("" if cfg.clips_on_page else
                                    "; the site shows none until [clips] on_page = true"))
    failed = 0
    for n, (_, yid, t, length, dur, local, title) in enumerate(todo):
        if limit is not None and n >= limit:
            break
        local = archive.video_file(root, local) if local else None
        if dry:
            print(f"  {yid} at {t} s, {length} s: {title}"
                  + ("" if local and local.exists() else " (from YouTube)"))
            continue
        try:
            src, start = _source(cfg, root, yid, t, length, dur, local, ytdlp)
            size = _cut(src, start, length, root / DIR / name_of(yid, t, length))
        except fetch.ClipRefused as e:
            raise SystemExit(f"clips: {e}; stopped, {n - failed} made. Try again in some hours")
        except (fetch.ClipUnavailable, subprocess.CalledProcessError, OSError) as e:
            failed += 1
            print(f"  {yid} at {t} s: FAILED - {e}")
            continue
        print(f"  {yid} at {t} s, {length} s: {size / 1e6:.1f} MB  {title}")
    return failed


def _source(cfg, root, yid, t, length, dur, local, ytdlp):
    """(file, second in it where the clip starts)."""
    if local and local.exists() and has_video(local):
        return local, t
    end = t + length
    path = fetch.fetch_clip(cfg, root, yid, t, end, ytdlp=ytdlp)
    wrong = clip_drift(path, t, end, dur)
    if wrong:
        path.replace(path.with_name(path.name + ".rejected"))
        raise fetch.ClipUnavailable(f"the fetched file {wrong}")
    return path, 0


def _cut(src, start, length, out):
    """`out`.mp4 and `out`.jpg. What every browser plays: H.264 with yuv420p, AAC, the index
    at the front. Each file gets its name only when it is whole."""
    out.parent.mkdir(parents=True, exist_ok=True)
    still, clip = Path(f"{out}.part.jpg"), Path(f"{out}.part.mp4")
    cut = ["ffmpeg", "-v", "error", "-y", "-ss", str(start), *as_input(src)]
    subprocess.run([*cut, "-t", str(length), "-map", "0:v:0", "-map", "0:a:0?", "-vf", SCALE,
                    "-c:v", "libx264", "-preset", "medium", "-crf", "24", "-maxrate", "2300k", "-bufsize", "4600k",
                    "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-movflags", "+faststart",
                    "-map_metadata", "-1", str(clip)], check=True, stdin=subprocess.DEVNULL)
    subprocess.run([*cut, "-frames:v", "1", "-vf", "scale=640:-2", "-q:v", "5", str(still)],
                   check=True, stdin=subprocess.DEVNULL)
    os.replace(still, f"{out}.jpg")
    os.replace(clip, f"{out}.mp4")
    return Path(f"{out}.mp4").stat().st_size
