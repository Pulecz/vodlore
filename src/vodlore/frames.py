"""A picture of the exact second (D-172): the small frames that YouTube keeps for its seek bar.

YouTube has a frame for every ten seconds or so of a stream, nine to a sheet, and `fetch` left the
addresses of the sheets in data/info/. For each place, town and chosen moment that a page may show
the sheet is asked for once, without cookies, and one frame is cut out of it and kept as
`data/pictures/at/<youtube_id>_<second>.jpg`. The export places it beside the page, so a visitor never
asks YouTube. The frame is looked for four minutes after the place is named, and of a minute and a half
the one with the most detail is taken: a face alone shows no place. An empty file says that there is none; delete it to ask again. The page then
shows the picture of the stream.

A frame of a second that is taken out or waits is not asked for and not shown, and `picture =
false` in overrides.toml holds for it, too.
"""

import json, random, re, shutil, subprocess, time
from collections import defaultdict
from pathlib import Path

from . import moments, pictures, sights, takeout, ui

DIR = f"{pictures.DIR}/at"
WIDE = 320                        # half of that is what older streams have, and too coarse to know anything on it
THERE = 240                       # seconds after a place is named: a chapter begins while they are on the way in
OPENING = 600                     # so long the picture says that the stream is about to start
LONG, SHORT = 90, 30              # seconds in which its frame may be; from a chosen moment on, which begins where it is worth looking
AROUND = 10                       # seconds: so far a frame may be from the second that it is asked for
MAX_BYTES = 3_000_000             # a sheet has 40 to 200 KB
BLANK = 2_500                     # bytes; a frame of one colour is smaller
IN_A_ROW = 3                      # so many streams refused or failed one after another end the run
SHEET = re.compile(r"https://i\.ytimg\.com/sb/[A-Za-z0-9_-]{11}/storyboard3_L[0-9]/(?:M[0-9]+|default)\.jpg\?[!-~]+")
MAGIC = {b"\xff\xd8\xff": "jpeg_pipe", b"RIFF": "webp_pipe"}


def board(info):
    """{rows, columns, width, height, step, sheets} of the frames of one info.json, None without good ones."""
    for f in info.get("formats") or ():
        try:
            if f.get("format_note") == "storyboard" and f["width"] == WIDE:
                sheets = [x["url"] for x in f["fragments"]]
                out = {k: int(f[k]) for k in ("rows", "columns", "width", "height")} | {"step": 1 / float(f["fps"]), "sheets": sheets}
                if (0 < out["rows"] <= 25 and 0 < out["columns"] <= 25 and 0 < out["height"] <= 640 and 1 <= out["step"] <= 2 * AROUND
                        and all(isinstance(u, str) and SHEET.fullmatch(u) for u in sheets)):
                    return out
        except (AttributeError, KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError):
            continue
    return None


def on_sheet(b, begin, end):
    """(number of a sheet, [places on it]) of the frames from second `begin` to `end`; of two sheets the
    one with more of them, None past the end. Places are counted from the left, row by row."""
    each = b["rows"] * b["columns"]
    of = defaultdict(list)
    for n in range(max(0, -int(-begin // b["step"])), min(each * len(b["sheets"]), int(end / b["step"]) + 1)):
        of[n // each].append(n % each)
    return max(of.items(), key=lambda x: (len(x[1]), -x[0])) if of else None


def spots(conn, never=(), waiting=(), quiet=(), other=None):
    """{video id: {second: (from, to)}} of what a page may show with a picture of its own, and between which
    seconds the frame may be: the places and towns that chapters name in a country that is known, and
    the chosen moments. `other`: sights.moved()."""
    out, begins = defaultdict(dict), defaultdict(list)
    known = {v for (v,) in conn.execute("SELECT DISTINCT video_id FROM visits")}
    for vid, t in conn.execute("SELECT video_id, t FROM chapters ORDER BY video_id, t"):
        begins[vid].append(int(t))
    named = [(vid, t) for vid, found in sights.find(conn, never, waiting, quiet, other).items() for t, _, _ in found]
    named += [(vid, t) for (vid, _, _), t in sights.towns(conn, never, waiting, quiet).items()]
    codes = defaultdict(list)
    for vid, code in conn.execute("SELECT video_id, country FROM visits WHERE kind='stream'"):
        codes[vid].append(code)
    named += [(vid, t) for rows in sights.best(conn, codes, never, waiting, quiet).values() for vid, t, _ in rows]
    for vid, t in named:
        if vid in known:
            end = next((x for x in begins[vid] if x > t), t + THERE + LONG)
            begin = t + max(0, min(THERE, (end - t - LONG) // 2))              # a short chapter: its middle
            begin = max(begin, min(OPENING, end - LONG))
            out[vid][t] = begin, min(begin + LONG, max(begin + AROUND, end - AROUND))
    for m in moments.build(conn, waiting, quiet=quiet) or ():
        out[m["v"]].setdefault(m["t"], (m["t"], m["t"] + SHORT))
    # a frame is near its second and not on it: none of what is around may be taken out or wait
    for vid, cuts, held in conn.execute("SELECT id, cuts, held FROM videos").fetchall():
        if vid in out and (cuts or held):
            out[vid] = {t: (a, b) for t, (a, b) in out[vid].items()
                        if not any(takeout.shut(x, cuts, held) for x in range(a - 2 * AROUND, b + 2 * AROUND + 1))}
    return {vid: at for vid, at in sorted(out.items()) if at}


def _asked(root):
    folder = Path(root) / DIR
    return {p.stem: p for p in folder.glob("*.jpg")} if folder.is_dir() else {}


def ready(conn, root, found):
    """{(video id, second): file} of those of `spots` that are here."""
    have = {k: p for k, p in _asked(root).items() if p.stat().st_size}
    return {(vid, t): have[f"{yid}_{t}"] for vid, yid in conn.execute("SELECT id, youtube_id FROM videos WHERE off_site=0 AND no_picture=0 ORDER BY id")
            for t in found.get(vid, ()) if f"{yid}_{t}" in have}


def wanted(conn, root, found):
    """([(youtube id, address of a sheet, (width, height), [(file, [places on the sheet]), ...]), ...], [file, ...]
    of those without a good frame) of what nobody asked about yet, the newest stream first."""
    root, sheets, none, have = Path(root), {}, [], _asked(root)
    for vid, yid, path in conn.execute("SELECT id, youtube_id, info_path FROM videos WHERE off_site=0 AND no_picture=0 AND yt_removed_at IS NULL "
                                       "ORDER BY COALESCE(date_override, stream_date) DESC, id DESC").fetchall():
        todo = {f"{yid}_{t}": at for t, at in found.get(vid, {}).items() if f"{yid}_{t}" not in have}
        if not todo or not pictures.YID_RE.fullmatch(yid):
            continue
        try:
            b = board(json.loads((root / path).read_text(encoding="utf-8"))) if path else None
        except (OSError, ValueError, AttributeError, RecursionError):
            b = None
        for name, at in todo.items():
            if here := b and on_sheet(b, *at):
                sheets.setdefault((yid, b["sheets"][here[0]], (b["width"], b["height"])), []).append((name, here[1]))
            else:
                none.append(name)
    return [(*k, v) for k, v in sheets.items()], none


def cut(sheet, size, frames, folder):
    """Cut the frames out of a sheet and keep the best for each file; -> how many are pictures, None when
    it is no sheet. A frame without detail is a small file: one of one colour is no picture at all."""
    head = sheet.read_bytes()[:4]
    kind = next((v for k, v in MAGIC.items() if head.startswith(k)), None)
    said = kind and subprocess.run(["ffprobe", "-v", "error", "-f", kind, "-show_entries", "stream=width,height", "-of", "csv=p=0", f"file:{sheet}"],
                                   stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20).stdout.strip().split(",")
    if not said or len(said) != 2 or not all(x.isdecimal() and int(x) for x in said):
        return None
    across, down = int(said[0]) // size[0], int(said[1]) // size[1]          # the last sheet of a stream has fewer rows
    parts = [folder / f"frame{n + 1}.part" for n in range(min(across * down, 625))]
    if parts:
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", kind, "-i", f"file:{sheet}", "-vf", f"crop={across * size[0]}:{down * size[1]}:0:0,untile={across}x{down}",
                        "-q:v", "4", "-map_metadata", "-1", "-c:v", "mjpeg", "-f", "image2", f"file:{folder}/frame%d.part"], stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    detail = [p.stat().st_size if p.exists() else 0 for p in parts]
    if parts and not any(detail):
        return None                          # it broke off on the way
    got = 0
    for name, places in frames:
        best = max((n for n in places if n < len(parts)), key=lambda n: detail[n], default=None)
        if best is not None and detail[best] >= BLANK:
            shutil.copyfile(parts[best], folder / f"{name}.part")
            (folder / f"{name}.part").replace(folder / f"{name}.jpg")
            got += 1
        else:
            (folder / f"{name}.jpg").touch()
    for p in parts:
        p.unlink(missing_ok=True)
    return got


def fetch(conn, root, found, limit=None, dry=False):
    """Get the missing ones, `limit` sheets at most. False when the run ended early."""
    todo, none = wanted(conn, root, found)
    todo = todo[:limit]
    if dry:
        print(f"places: {sum(len(f) for *_, f in todo)} picture(s) to get, from {len(todo)} sheet(s) of frames" + (f"; {len(none)} have none" if none else ""))
        return True
    if (todo or none) and tools():
        return False
    folder = Path(root) / DIR
    folder.mkdir(parents=True, exist_ok=True)
    for name in none:
        (folder / f"{name}.jpg").touch()
    if not todo:
        return True
    tmp, got, blank, why = folder / "sheet.part", 0, 0, ""
    refused = {}                 # {youtube id: its files, None when no answer came}; if it is only this stream shows with the next one
    with ui.progress() as bar:
        for yid, url, size, frames in bar.track(todo, description="places"):
            if yid in refused:
                if refused[yid] is not None:
                    refused[yid] += [f[0] for f in frames]
                continue
            tmp.unlink(missing_ok=True)
            code = pictures.get(url, tmp, MAX_BYTES)
            if code == 429:
                why = "YouTube refuses (429); try again tomorrow"
                break
            new = cut(tmp, size, frames, folder) if code == 200 else None
            if new is None:
                refused[yid] = [f[0] for f in frames] if code in (403, 404, 410) else None
                if len(refused) == IN_A_ROW:
                    why = f"{IN_A_ROW} streams in a row failed (last answer: {code or 'none'})"
                    break
            else:
                got, blank = got + new, blank + len(frames) - new
                for name in (x for names in refused.values() for x in names or ()):
                    (folder / f"{name}.jpg").touch()             # others are answered: the address of these is too old
                    blank += 1
                refused = {}
            time.sleep(random.uniform(*pictures.PAUSE))
    tmp.unlink(missing_ok=True)
    print(f"places: {got} new picture(s)" + (f", {blank + len(none)} without one" if blank or none else ""))
    if why:
        ui.warn(f"places: stopped, {why}. What is here stays; the next run goes on.")
    return not why


def tools():
    """The names of what is missing for this."""
    missing = [x for x in ("curl", "ffmpeg", "ffprobe") if not shutil.which(x)]
    if missing:
        ui.warn(f"pictures: not installed: {', '.join(missing)}. The places on the site get no pictures of their own without it.")
    return missing

