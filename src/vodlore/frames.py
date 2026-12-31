"""A picture of the exact second (D-172): the small frames that YouTube keeps for its seek bar.

YouTube has a frame for every ten seconds or so of a stream, nine to a sheet, and `fetch` left the
addresses of the sheets in data/info/. For each place, town and chosen moment that a page may show
the sheet is asked for once, without cookies, and one frame is cut out of it and kept as
`data/pictures/at/<youtube_id>_<second>_<second of the frame>.jpg`. The export places it beside the page, so a visitor never
asks YouTube. The frame is looked for four minutes after the place is named, and of a minute and a half
the one with the most detail is taken: a face alone shows no place. An empty file says that there is none; delete it to ask again. The page then
shows the picture of the stream.

A frame of a second that is taken out or waits is not asked for and not shown, and `picture =
false` in overrides.toml holds for it, too. The frame lies up to some minutes after its place, and where
depends on the chapters of that day: so the second of the frame itself is asked against the cuts each time.

The page of a stream shows some from all over it, too (`through`, D-243). They are no pictures of a place, so the game never asks with them.
"""

import random, re, shutil, subprocess, time
from collections import defaultdict
from pathlib import Path

from . import archive, db, guess, moments, pictures, sights, takeout, ui

DIR = f"{pictures.DIR}/at"
WIDE = 320                        # half of that is what older streams have, and too coarse to know anything on it
THERE = 240                       # seconds after a place is named: a chapter begins while they are on the way in
OPENING = 600                     # so long the picture says that the stream is about to start
LONG, SHORT = 90, 30              # seconds in which its frame may be; from a chosen moment on, which begins where it is worth looking
AROUND = 10                       # seconds: so far a frame may be from the second that it is asked for
MAX_BYTES = 3_000_000             # a sheet has 40 to 200 KB
SHEETS = 5_000                    # of one stream; a day has about 1,000
BLANK = 2_500                     # bytes; a frame of one colour is smaller
PARTS, PART = 6, 600              # a stream shows one of each of its parts, and none of them is shorter than this
IN_A_ROW = 3                      # so many streams refused or failed one after another end the run
SHEET = re.compile(r"https://i\.ytimg\.com/sb/[A-Za-z0-9_-]{11}/storyboard3_L[0-9]/(?:M[0-9]+|default)\.jpg\?[!-~]+")
KEPT = re.compile(r"([A-Za-z0-9_-]{11})_([0-9]{1,9})(?:_([0-9]{1,9}))?")
MAGIC = {b"\xff\xd8\xff": "jpeg_pipe", b"RIFF": "webp_pipe"}


def board(info):
    """{rows, columns, width, height, step, sheets} of the frames of one info.json, None without good ones."""
    for f in info.get("formats") or ():
        try:
            if f.get("format_note") == "storyboard" and f["width"] == WIDE:
                sheets = [x["url"] for x in f["fragments"]]
                out = {k: int(f[k]) for k in ("rows", "columns", "width", "height")} | {"step": 1 / float(f["fps"]), "sheets": sheets}
                if (0 < out["rows"] <= 25 and 0 < out["columns"] <= 25 and 0 < out["height"] <= 640 and 1 <= out["step"] <= 2 * AROUND and len(sheets) <= SHEETS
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
                        if not takeout.shut_between(a - 2 * AROUND, b + 2 * AROUND, cuts, held)}
    return {vid: at for vid, at in sorted(out.items()) if at}


def through(conn, own=(), waiting=()):
    """{video id: {second: (from, to)}} of pictures from all over a stream: one of each of its parts, from the middle of
    it or, when that is taken out or waits, from before or after. A part that shows one of `own` = the (video id, second)
    of own_pictures needs none. A stream in `waiting` gets them when its places do not wait any more."""
    out, have = {}, defaultdict(list)
    for vid, t in own:
        have[vid].append(t)
    for vid, dur, cuts, held in conn.execute("SELECT id, duration, cuts, held FROM videos WHERE off_site=0 AND no_picture=0 AND duration >= ? ORDER BY id", (PART,)).fetchall():
        edge = min(OPENING, dur // 10)                                         # both ends are screens that say so
        parts = 0 if vid in waiting else min(PARTS, max(1, int(dur - 2 * edge) // PART))
        for i in range(parts):
            long = (dur - 2 * edge) / parts
            begin = edge + i * long
            if any(begin <= t < begin + long for t in have[vid]):
                continue
            for share in (.5, .25, .75):
                t = int(begin + long * share) - LONG // 2
                if not takeout.shut_between(t - 2 * AROUND, t + LONG + 2 * AROUND, cuts, held):
                    out.setdefault(vid, {})[t] = t, t + LONG
                    break
    return out


def _asked(root):
    """{(youtube id, second): (second of the frame, file)}; None for the second of an empty file, and of one from
    before it was kept."""
    folder, out = Path(root) / DIR, {}
    for p in sorted(folder.glob("*.jpg")) if folder.is_dir() else ():
        if m := KEPT.fullmatch(p.stem):
            key = m[1], int(m[2])
            if m[3] or key not in out:
                out[key] = m[3] and int(m[3]), p
    return out


def files(root):
    """{(youtube id, second): file} of the frames that are here."""
    return {k: path for k, (_, path) in _asked(root).items() if path.stat().st_size}


def _open(t, second, cuts, held):
    """Whether nothing around a frame is taken out or waits. Without its second: around every one it can be."""
    a, b = (t, max(t + THERE, OPENING) + LONG) if second is None else (second, second)
    return not takeout.shut_between(a - 2 * AROUND, b + 2 * AROUND, cuts, held)


def _none(folder, name):
    """Note that there is no picture."""
    _others(folder, name)
    (folder / f"{name}.jpg").write_bytes(b"")


def _others(folder, name, but=None):
    for p in (folder / f"{name}.jpg", *folder.glob(f"{name}_*.jpg")):
        if p != but:
            p.unlink(missing_ok=True)


def ready(conn, root, found, exact=False):
    """{(video id, second): file} of those of `spots` or `through` that are here, without what the desk took off the site.
    `exact`: the second is that of the frame and not the one it was looked for at."""
    out = {k for k, off in guess.taken_out(root).items() if off == "site"}
    have = {k: x for k, x in _asked(root).items() if x[1].stat().st_size and (k[0], x[0] if exact else k[1]) not in out}
    return {(vid, have[yid, t][0] if exact else t): have[yid, t][1] for vid, yid, cuts, held in conn.execute("SELECT id, youtube_id, cuts, held FROM videos WHERE off_site=0 AND no_picture=0 ORDER BY id").fetchall()
            for t in found.get(vid, ()) if (yid, t) in have and _open(t, have[yid, t][0], cuts, held)}


def wanted(conn, root, found, whole=False):
    """([(youtube id, address of a sheet, (width, height), [(file, {place on the sheet: its second}), ...]), ...], [file, ...]
    of those without a good frame) of what nobody asked about yet, the newest stream first. A picture from a
    minute that is taken out now is asked for anew: its place may show another one. `whole`: a stream without good
    frames gets one empty file for all, by which the next run knows it."""
    root, sheets, none, have = Path(root), {}, [], _asked(root)
    for vid, yid, path, cuts, held in conn.execute("SELECT id, youtube_id, info_path, cuts, held FROM videos WHERE off_site=0 AND no_picture=0 AND yt_removed_at IS NULL "
                                       "ORDER BY COALESCE(date_override, stream_date) DESC, id DESC").fetchall():
        todo = {f"{yid}_{t}": at for t, at in found.get(vid, {}).items()
                if (yid, t) not in have or have[yid, t][1].stat().st_size and not _open(t, have[yid, t][0], cuts, held)}
        first = whole and todo and (yid, min(found[vid]))
        if not todo or not pictures.YID_RE.fullmatch(yid) or first in have and have[first][0] is None:
            continue
        try:
            b = board(db.read_info(archive.own_file(root, path))) if path else None
        except (OSError, ValueError):
            b = None
        if whole and not b:
            none.append(f"{yid}_{first[1]}")
            continue
        for name, at in todo.items():
            if here := b and on_sheet(b, *at):
                sheets.setdefault((yid, b["sheets"][here[0]], (b["width"], b["height"])), []).append(
                    (name, {n: int((here[0] * b["rows"] * b["columns"] + n) * b["step"]) for n in here[1]}))
            else:
                none.append(name)
    return [(*k, v) for k, v in sheets.items()], none


def cut(sheet, size, frames, folder):
    """Cut the frames out of a sheet and keep the best for each file; -> how many are pictures, None when
    it is no sheet, or one that takes too long. A frame without detail is a small file: one of one colour is no picture at all."""
    head = sheet.read_bytes()[:4]
    kind = next((v for k, v in MAGIC.items() if head.startswith(k)), None)
    try:
        said = kind and subprocess.run(["ffprobe", "-v", "error", "-f", kind, "-show_entries", "stream=width,height", "-of", "csv=p=0", f"file:{sheet}"],
                                       stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20).stdout.strip().split(",")
        # a small file can say that it is huge, and unpacking it takes the memory for that
        if not said or len(said) != 2 or not all(x.isdecimal() and len(x) < 6 and 0 < int(x) <= 25 * most for x, most in zip(said, size)):
            return None
        across, down = int(said[0]) // size[0], int(said[1]) // size[1]          # the last sheet of a stream has fewer rows
        parts = [folder / f"frame{n + 1}.part" for n in range(across * down)]
        if parts:
            subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", kind, "-i", f"file:{sheet}", "-vf", f"crop={across * size[0]}:{down * size[1]}:0:0,untile={across}x{down}",
                            "-frames:v", str(len(parts)), "-q:v", "4", "-map_metadata", "-1", "-c:v", "mjpeg", "-f", "image2", f"file:{folder}/frame%d.part"], stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    except subprocess.TimeoutExpired:
        for p in folder.glob("frame*.part"):
            p.unlink()
        return None
    detail = [p.stat().st_size if p.exists() else 0 for p in parts]
    if parts and not any(detail):
        return None                          # it broke off on the way
    got = 0
    for name, places in frames:
        best = max((n for n in places if n < len(parts)), key=lambda n: detail[n], default=None)
        if best is not None and detail[best] >= BLANK:
            shutil.copyfile(parts[best], folder / f"{name}.part")
            made = folder / f"{name}_{places[best]}.jpg"
            (folder / f"{name}.part").replace(made)
            _others(folder, name, made)
            got += 1
        else:
            _none(folder, name)
    for p in parts:
        p.unlink(missing_ok=True)
    return got


def fetch(conn, root, found, limit=None, dry=False, what="places"):
    """Get the missing ones, `limit` sheets at most. False when the run ended early. `what`: "places" of `spots`, or
    "streams" of `through`."""
    todo, none = wanted(conn, root, found, what == "streams")
    todo = todo[:limit]
    if dry:
        print(f"{what}: {sum(len(f) for *_, f in todo)} picture(s) to get, from {len(todo)} sheet(s) of frames" + (f"; {len(none)} have none" if none else ""))
        return True
    if (todo or none) and tools():
        return False
    folder = Path(root) / DIR
    folder.mkdir(parents=True, exist_ok=True)
    for name in none:
        _none(folder, name)
    if not todo:
        return True
    tmp, got, blank, why = folder / "sheet.part", 0, 0, ""
    refused = {}                 # {youtube id: its files, None when no answer came}; if it is only this stream shows with the next one
    with ui.progress() as bar:
        for yid, url, size, frames in bar.track(todo, description=what):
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
                    _none(folder, name)                          # others are answered: the address of these is too old
                    blank += 1
                refused = {}
            time.sleep(random.uniform(*pictures.PAUSE))
    tmp.unlink(missing_ok=True)
    print(f"{what}: {got} new picture(s)" + (f", {blank + len(none)} without one" if blank or none else ""))
    if why:
        ui.warn(f"{what}: stopped, {why}. What is here stays; the next run goes on.")
    return not why


def tools():
    """The names of what is missing for this."""
    missing = [x for x in ("curl", "ffmpeg", "ffprobe") if not shutil.which(x)]
    if missing:
        ui.warn(f"pictures: not installed: {', '.join(missing)}. The places on the site get no pictures of their own without it.")
    return missing

