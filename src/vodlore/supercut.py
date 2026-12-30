"""Supercut: ffmpeg machinery (copied from wayword, pinned) + DB clip collection (M4).

Pinned semantics: concat RE-ENCODES, never -c copy (make_zero-reset PTS corrupt the global
clock at scale); has_video() skips audio-only/incomplete VODs loudly; .edl/.xml reference
the ORIGINAL VODs with in/out times (no re-encode). Without the VOD an .xml points to each
moment as a file of its own, with ROOM on both sides (D-210).

M4: clips are collected from the SQLite store (candidates prefilter -> tokens blob ->
occurrences), filtered by --collection/--year/--date; per clip a local_path VOD wins,
else the padded range is fetched into the data/clips/ cache (fetch.fetch_clip -
--force-keyframes-at-cuts makes clip-relative trim times exact).
"""

import hashlib, json, shutil, subprocess, sys, tempfile, time
from pathlib import Path

from . import archive, fetch as fetch_mod, tokens as tokens_mod
from .search import context, occurrences
from .subs import _srt_ts, fmt_ts
from .ui import human_size, progress

ENCV = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
ENCA = ["-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2"]
# ffmpeg looks into a file to see what it is, and there are kinds that only name other files. So it is told what a
# video of ours can be: mp4, mov and m4v, mkv and webm, and the stream that a cut-off download leaves in an mp4.
KINDS = ("-format_whitelist", "mov,matroska,mpegts")


def as_input(path):
    """This video as an input of ffmpeg or ffprobe: a file, whatever its name begins with, and of a kind in KINDS."""
    return [*KINDS, "-i", f"file:{path}"]


# ---------- ffmpeg -----------------------------------------------------------
def run(cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_progress(cmd, total, label="re-encoding"):
    """Run an ffmpeg cmd with -progress, printing ONE updating percent/elapsed line to
    stderr (the final concat pass is otherwise silent for minutes). cmd is the normal
    ffmpeg argv (no -progress/-nostats); `total` = expected output seconds. Raises on
    failure. Degrades gracefully if the build doesn't emit out_time_us (percent stays 0)."""
    full = [cmd[0], "-nostats", "-progress", "pipe:1", *cmd[1:]]
    proc = subprocess.Popen(full, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    start, enc = time.monotonic(), 0.0

    def mmss(x):
        return f"{int(x // 60)}:{int(x % 60):02d}"

    for line in proc.stdout:
        line = line.strip()
        if line.startswith("out_time_us="):
            v = line.split("=", 1)[1]
            if v.isdigit():
                enc = int(v) / 1e6
        elif line.startswith("progress="):
            done = line.endswith("end")
            pct = 100 if done else (min(99, int(enc / total * 100)) if total > 0 else 0)
            print(f"\r  {label} {pct:3d}%  {mmss(enc)}/{mmss(total)}  {int(time.monotonic() - start)}s   ",
                  end="\n" if done else "", file=sys.stderr, flush=True)
    rc = proc.wait()
    if rc != 0:
        raise subprocess.CalledProcessError(rc, full)


def probe_wh_fps(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate", "-of", "csv=p=0", *as_input(path)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    w, h, rate = out.split(",")
    num, den = (rate.split("/") + ["1"])[:2]
    fps = float(num) / float(den) if float(den) else 25.0
    return int(w), int(h), fps


def has_video(path):
    """True iff the file has a video stream. Guards `super` against audio-only / incomplete
    VODs (e.g. a split-DASH `.f251.webm`) that would punch a silent hole into the concat."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_type",
         "-of", "csv=p=0", *as_input(path)],
        capture_output=True, text=True,
    ).stdout.strip()
    return out.startswith("video")


def probe_duration(path):
    """Container duration in seconds, or None."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", *as_input(path)],
        capture_output=True, text=True,
    ).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return None


DRIFT = 0.5  # seconds a fetched clip may differ from its window (T-005)


def clip_drift(path, a, b, duration=None):
    """Why a fetched clip does not span its window a..b, or None when it does. Trim
    times inside a clip are t - a, so a clip that starts early or late cuts the wrong
    words (D-030); a loopback fetch with --force-keyframes-at-cuts measured exactly
    the window. At the end of a video the window is clamped to the whole second after
    `duration`, so there the clip may end up to a second early."""
    got = probe_duration(path)
    if got is None:
        return "has no readable duration"
    want, low = b - a, b - a - DRIFT
    if duration and b >= duration:
        low = min(low, duration - a - 1.0)
    if got < low or got > want + DRIFT:
        return f"is {got:.2f} s long where its window {a}-{b} is {want} s"
    return None


def make_spacer(dst, w, h, fps, dur):
    run(
        ["ffmpeg", "-y",
         "-f", "lavfi", "-i", f"color=c=black:s={w}x{h}:r={fps}:d={dur}",
         "-f", "lavfi", "-i", "anullsrc=cl=stereo:r=48000",
         "-shortest", *ENCV, *ENCA, "-movflags", "+faststart", str(dst)]
    )


def extract(src, start, end, dst):
    preroll = min(start, 12.0)  # fast input-seek to ~12s before...
    run(
        ["ffmpeg", "-y",
         "-ss", f"{start - preroll:.3f}", *as_input(src),
         "-ss", f"{preroll:.3f}", "-t", f"{end - start:.3f}",  # ...then accurate trim
         *ENCV, *ENCA, "-avoid_negative_ts", "make_zero", str(dst)]
    )


def merge(intervals):
    out = []
    for s, e in sorted(intervals):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def build(clips, out, gap, keep, subs=False):
    tmp = Path(tempfile.mkdtemp(prefix="vodlore_"))
    try:
        spacer = None
        if gap and gap > 0:
            w, h, fps = probe_wh_fps(clips[0][1])
            spacer = tmp / "spacer.mp4"
            make_spacer(spacer, w, h, fps, gap)
        lines = []
        cues, pos = [], 0.0  # (start, end, text) in OUTPUT time, for the soft subtitle track
        for i, (stem, src, cs, ce, text) in enumerate(clips):
            seg = tmp / f"seg{i:04d}.mp4"
            print(f"  [{i + 1}/{len(clips)}] {stem} {fmt_ts(cs)}-{fmt_ts(ce)}", file=sys.stderr)
            extract(src, cs, ce, seg)
            if spacer and i > 0:
                lines.append(f"file '{spacer.as_posix()}'")
                pos += gap
            lines.append(f"file '{seg.as_posix()}'")
            dur = ce - cs
            if subs and text:
                cues.append((pos, pos + dur, text))
            pos += dur
        (tmp / "concat.txt").write_text("\n".join(lines) + "\n")
        out.parent.mkdir(parents=True, exist_ok=True)

        sub_args = []
        if subs and cues:
            srt = tmp / "subs.srt"
            srt.write_text(
                "\n".join(
                    f"{n}\n{_srt_ts(a)} --> {_srt_ts(b)}\n{t}\n"
                    for n, (a, b, t) in enumerate(cues, 1)
                ),
                encoding="utf-8",
            )
            # Mux the generated SRT as a soft mov_text track (toggleable in players).
            sub_args = ["-i", str(srt), "-map", "0:v:0", "-map", "0:a:0", "-map", "1:0",
                        "-c:s", "mov_text", "-metadata:s:s:0", "language=eng"]

        # Re-encode the concat (NOT -c copy): segments are extracted with
        # -avoid_negative_ts make_zero, so stream-copying them lets one segment's
        # reset PTS corrupt the global clock at scale (a single PTS jump -> playback
        # races then freezes). A real re-encode + genpts lays down clean monotonic
        # timestamps. Segments are already ENCV/ENCA, so this pass is consistent.
        print(f"\n{len(clips)} clips collected - re-encoding {fmt_ts(pos)} of video...", file=sys.stderr)
        run_progress(
            ["ffmpeg", "-y", "-fflags", "+genpts", "-f", "concat", "-safe", "0",
             "-i", str(tmp / "concat.txt"), *sub_args, *ENCV, *ENCA,
             "-movflags", "+faststart", str(out)],
            pos,
        )
        print(f"wrote {out}", file=sys.stderr)
    finally:
        if keep:
            print(f"temp kept: {tmp}", file=sys.stderr)
        else:
            shutil.rmtree(tmp, ignore_errors=True)


def write_mpv_edl(clips, out):
    """mpv EDL: play only the matched segments straight from the source VODs - no re-encode.
    Each line is `%<bytelen>%<abs-path>,<start>,<length>` (percent-quoting survives commas/spaces)."""
    lines = ["# mpv EDL v0"]
    for _stem, src, cs, ce, _text in clips:
        p = str(Path(src).resolve())
        lines.append(f"%{len(p.encode())}%{p},{cs:.3f},{ce - cs:.3f}")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def probe_media(path):
    """(width, height, frames per second, seconds, sound channels) of a file."""
    got = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate,channels:format=duration", "-of", "json", *as_input(path)],
        capture_output=True, text=True, check=True).stdout)
    video = next(x for x in got["streams"] if x["codec_type"] == "video")
    sound = next((x for x in got["streams"] if x["codec_type"] == "audio"), {})
    num, den = (video["r_frame_rate"].split("/") + ["1"])[:2]
    return video["width"], video["height"], float(num) / float(den) if float(den) else 25.0, float(got["format"]["duration"]), sound.get("channels", 0)


def write_fcpxml(clips, out, name="supercut"):
    """Final Cut Pro 7 (xmeml v5) timeline: a picture and its sound for each clip, linked, pointing to its file with
    frame in/out - imports into Premiere/Resolve/FCP to cull/trim in a GUI. No re-encode. Sound is one track per
    channel, as the format has it. Mixed-fps sources share the sequence timebase (clips of other fps may need conform)."""
    import xml.etree.ElementTree as ET

    meta = {}  # src path -> probe_media; once per unique source (fallback if no ffprobe)
    for _stem, src, _cs, _ce, _text in clips:
        if str(src) not in meta:
            try:
                meta[str(src)] = probe_media(src)
            except Exception:
                meta[str(src)] = (1920, 1080, 30.0, None, 2)

    def put(parent, **values):
        for tag, value in values.items():
            ET.SubElement(parent, tag).text = str(value)

    def rate_el(parent, fps):      # 29.97 is timebase 30 with ntsc: without it a cut an hour into a stream is 3.6 s off
        put(ET.SubElement(parent, "rate"), timebase=max(1, round(fps)), ntsc="TRUE" if abs(fps - round(fps)) > 0.005 else "FALSE")

    def deep(parent, *tags):
        for tag in tags:
            parent = ET.SubElement(parent, tag)
        return parent

    width, height, base, _dur, _n = meta[str(clips[0][1])]      # the sequence is as its first clip
    channels = min(2, max(m[4] for m in meta.values()))
    xmeml = ET.Element("xmeml", version="5")
    seq = ET.SubElement(xmeml, "sequence")
    put(seq, name=name, duration=0)  # filled after the loop
    rate_el(seq, base)
    media = ET.SubElement(seq, "media")
    video = ET.SubElement(media, "video")
    look = deep(video, "format", "samplecharacteristics")
    put(look, width=width, height=height)
    rate_el(look, base)
    tracks = [ET.SubElement(video, "track")]
    if channels:
        audio = ET.SubElement(media, "audio")
        put(audio, numOutputChannels=channels)
        put(deep(audio, "format", "samplecharacteristics"), depth=16, samplerate=48000)
        tracks += [ET.SubElement(audio, "track") for _ in range(channels)]

    file_ids, filled, tl = {}, [0] * len(tracks), 0  # tl = running timeline position (frames at seq timebase)
    for i, (stem, src, cs, ce, text) in enumerate(clips, 1):
        w, h, fps, dur, n = meta[str(src)]
        in_f, out_f = round(cs * fps), round(ce * fps)
        nframes = max(1, round((ce - cs) * base))
        own = [(f"clip{i}" + (f"a{k}" if k else ""), k) for k in range(1 + min(channels, n))]
        for _id, k in own:
            filled[k] += 1
        for cid, k in own:
            clip = ET.SubElement(tracks[k], "clipitem", id=cid)
            put(clip, name=text or stem, duration=round(dur * fps) if dur else out_f - in_f)      # of the whole file: that far a cut can be pulled
            rate_el(clip, fps)
            put(clip, start=tl, end=tl + nframes, **{"in": in_f, "out": out_f})
            known = str(src) in file_ids
            fe = ET.SubElement(clip, "file", id=file_ids.setdefault(str(src), f"file{len(file_ids) + 1}"))
            if not known:  # define the <file> once, reference it thereafter
                put(fe, name=Path(src).name, pathurl=Path(src).resolve().as_uri())
                rate_el(fe, fps)
                if dur:
                    put(fe, duration=round(dur * fps))
                inside = ET.SubElement(fe, "media")
                put(deep(inside, "video", "samplecharacteristics"), width=w, height=h)
                if n:
                    sound = ET.SubElement(inside, "audio")
                    put(ET.SubElement(sound, "samplecharacteristics"), depth=16, samplerate=48000)
                    put(sound, channelcount=n)
            if k:
                put(ET.SubElement(clip, "sourcetrack"), mediatype="audio", trackindex=k)
            for other, j in own if len(own) > 1 else ():      # moved or cut together
                put(ET.SubElement(clip, "link"), linkclipref=other, mediatype="audio" if j else "video", trackindex=j or 1, clipindex=filled[j])
        tl += nframes
    seq.find("duration").text = str(tl)

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(xmeml).write(str(out), encoding="utf-8", xml_declaration=True)


ROOM = 5.0  # seconds more on both sides of a moment that was loaded for a timeline: its cut can be moved


def with_room(cs, ce, duration, gaps):
    """The moment and ROOM around it, as far as the stream goes and up to what the site keeps to itself."""
    a, b = max(0.0, cs - ROOM), ce + ROOM
    if duration:
        b = max(ce, min(b, float(duration)))
    for x, y in gaps:
        a, b = max(a, y) if y <= cs else a, min(b, x) if x >= ce else b
    return a, b


def file_name(n, text):
    """The name of the n-th moment as a file, one that every system takes."""
    plain = " ".join("".join(" " if ch in '<>:"/\\|?*%' or not ch.isprintable() else ch for ch in text).split())
    return f"{n:02d} {plain[:60].strip(' .')}".strip() + ".mp4"


# ---------- DB clip collection (M4) ------------------------------------------
FETCH_PROMPT_AT = 25  # clips-to-fetch above this prompt unless --yes (rev 11)

EFF_DATE = "COALESCE(v.date_override, v.stream_date)"
COLS = (f"v.id, v.youtube_id, {EFF_DATE}, v.duration, v.local_path, "
        f"v.yt_removed_at, v.subs_path, v.subs_sha1, v.cuts, v.held, v.off_site")


def _video_rows(conn, ids, slugs, year, date_range):
    """Candidate video rows in supercut play order: collection-major (slug order
    as given) -> day/part -> effective date -> id; a video in several selected
    collections appears once (first wins). Without --collection: date -> id."""
    if not ids:
        return []
    where = [f"v.id IN ({','.join('?' * len(ids))})"]
    params = list(ids)
    if year:
        where.append(f"{EFF_DATE} LIKE ?")
        params.append(f"{year}-%")
    if date_range:
        a, _, b = date_range.partition("..")
        if not (a and b):
            raise SystemExit(f"--date wants A..B (e.g. 2024-03-01..2024-03-21), "
                             f"got {date_range!r}")
        where.append(f"{EFF_DATE} BETWEEN ? AND ?")
        params += [a, b]
    cond = " AND ".join(where)
    tail = f"{EFF_DATE} IS NULL, {EFF_DATE}, v.id"
    if slugs:
        rows, seen = [], set()
        for slug in slugs:
            if conn.execute("SELECT 1 FROM collections WHERE slug=?",
                            (slug,)).fetchone() is None:
                raise SystemExit(f"no collection {slug!r} - slugs are the file names "
                                 f"under data/collections/")
            for r in conn.execute(
                    f"SELECT {COLS} FROM videos v "
                    f"JOIN video_collections vc ON vc.video_id = v.id "
                    f"JOIN collections c ON c.id = vc.collection_id AND c.slug = ? "
                    f"WHERE {cond} ORDER BY vc.day IS NULL, vc.day, "
                    f"vc.part IS NULL, vc.part, {tail}", [slug, *params]):
                if r[0] not in seen:
                    seen.add(r[0])
                    rows.append(r)
        return rows
    return conn.execute(f"SELECT {COLS} FROM videos v WHERE {cond} "
                        f"ORDER BY {tail}", params).fetchall()


def _apply_order(rows, order, order_ids, order_file):
    """--order-ids/--order-file are STRICT (only listed youtube_ids, in that
    order); else chrono as queried, or reversed."""
    if order_ids and order_file:
        raise SystemExit("pass only one of --order-ids / --order-file")
    custom = None
    if order_file:
        custom = [ln.strip() for ln in Path(order_file).read_text(encoding="utf-8").splitlines()
                  if ln.strip() and not ln.lstrip().startswith("#")]
    elif order_ids:
        custom = [i.strip() for i in order_ids.split(",") if i.strip()]
    if custom is not None:
        by_yid = {r[1]: r for r in rows}
        for yid in custom:
            if yid not in by_yid:
                print(f"! --order id {yid!r} matched no clip, skipping", file=sys.stderr)
        return [by_yid[y] for y in custom if y in by_yid]
    return list(reversed(rows)) if order == "reverse" else rows


def _stale_blob_warn(root, yid, subs_path, subs_sha1):
    """Hand-edited sub file awaiting re-index: the clip uses the OLD text."""
    if not (subs_path and subs_sha1):
        return
    try:
        actual = hashlib.sha1(archive.own_file(root, subs_path).read_bytes()).hexdigest()
    except OSError:
        return
    if actual != subs_sha1:
        print(f"! {yid}: sub file changed since last index - clips use the old "
              f"text/timing; run `vodlore index`", file=sys.stderr)


def _matches(conn, root, args):
    """[(yid, date, duration, local_path, removed, ranges)] for the query, in
    play order; ranges = [(cs, ce, context_text)] padded + merged."""
    from . import mylist, takeout
    from .search import candidates

    # seconds of a word drift, so it needs room around it; a moment has its own length
    pre, post = (d if x is None else x for x, d in ((args.pre, 0.0 if args.list else 1.0), (args.post, 0.0 if args.list else 1.0)))
    if args.list:
        return mylist.matched(conn, args.list, pre, post)
    (n_unindexed,) = conn.execute(
        "SELECT count(*) FROM videos WHERE index_dirty=1 "
        "AND subs_status='fetched'").fetchone()
    if n_unindexed:
        print(f"! {n_unindexed} video(s) with subs not indexed yet - matches there "
              f"are invisible to super; run `vodlore index`", file=sys.stderr)
    slugs = [s.strip() for s in (args.collection or "").split(",") if s.strip()]
    rows = _apply_order(
        _video_rows(conn, candidates(conn, args.query), slugs, args.year, args.date),
        args.order, args.order_ids, args.order_file)
    want_text = args.captions or args.demo
    out, hidden = [], 0
    for vid, yid, date, duration, local_path, removed, subs_path, subs_sha1, cuts, held, off_site in rows:
        blob = conn.execute("SELECT blob FROM tokens WHERE video_id=?",
                            (vid,)).fetchone()
        if blob is None:
            continue  # candidate not indexed yet (mid-pipeline)
        words = tokens_mod.decode(blob[0])
        # What the site keeps to itself is in no video either (D-106): two words that a cut has brought
        # together are no phrase, and the room around a word ends where the cut begins
        gaps = json.loads(takeout.spans(cuts, held) or "[]")
        found = [(s, e) for s, e in occurrences(words, args.query) if not any(a < e and s < b for a, b in gaps)]
        if not found:
            continue
        if off_site:
            hidden += 1
            continue
        _stale_blob_warn(root, yid, subs_path, subs_sha1)
        ranges = [(cs, ce, context(words, cs, ce) if want_text else "")
                  for cs, ce in takeout.less(merge([(max(0.0, s - pre), e + post) for s, e in found]), gaps)
                  if any(cs <= s < ce for s, _ in found)]
        out.append((yid, date, duration, local_path, removed, ranges))
    if hidden:
        print(f"! {hidden} video(s) with matches are not on the site (hidden, or gone from YouTube without [site] keep_removed) - left out", file=sys.stderr)
    return out


def cmd_super(conn, cfg, root, args, ytdlp="yt-dlp"):
    """The `super` command over an open archive: match -> resolve/fetch -> render."""
    if not args.demo and not args.out:
        raise SystemExit("super: -o OUT is required (or use --demo)")
    if bool(args.query) == bool(args.list):
        raise SystemExit("super: a word to look for, or --list FILE, one of the two")
    if args.list and (args.collection or args.year or args.date or args.order_ids or args.order_file or args.order != "chrono"):
        raise SystemExit("super: --list has its own streams and its own order; leave the filters and orders out")
    matched = _matches(conn, root, args)
    if not matched:
        raise SystemExit("nothing of this list can be cut" if args.list else
                         "no matches; nothing to cut (try `vodlore search` / --demo)")

    if args.demo:  # list matches, render nothing, touch no media
        for yid, date, _dur, _lp, _rm, ranges in matched:
            for cs, ce, text in ranges:
                line = (f"{yid}  {date or 'undated':<10}  {fmt_ts(cs)}-{fmt_ts(ce)}  "
                        f"{ce - cs:.1f}s  https://youtu.be/{yid}?t={int(max(0.0, cs))}")
                print(f"{line}  {text}".rstrip() if text else line)
        n = sum(len(r[5]) for r in matched)
        print(f"{n} clip(s) across {len({r[0] for r in matched})} video(s)", file=sys.stderr)
        return

    ext = Path(args.out).suffix.lower()
    local_only = args.local_only or ext == ".edl"
    if ext == ".edl" and not args.local_only:
        print(f"note: {ext} references original VODs - videos without a local file "
              f"are skipped (no clip fetch)", file=sys.stderr)

    from . import takeout

    def window(yid, cs, ce, duration):
        """(from, to) in the stream of what a clip shows, and the whole seconds to load for it."""
        lo, hi = cs, ce
        if ext == ".xml":
            hidden = conn.execute("SELECT cuts, held FROM videos WHERE youtube_id=?", (yid,)).fetchone()
            lo, hi = with_room(cs, ce, duration, json.loads(takeout.spans(*hidden) or "[]"))
        return lo, hi, *fetch_mod.clip_window(lo, hi, duration)

    # resolve each video: local VOD wins; else plan a cache lookup / fetch
    plans, skipped = [], 0  # (yid, ranges, src|None, duration); src=None -> clip cache
    for yid, _date, duration, local_path, removed, ranges in matched:
        lp = archive.video_file(root, local_path) if local_path else None
        if lp and not lp.exists():
            print(f"! {yid}: local_path {lp} missing on disk - "
                  + ("skipping" if local_only else "falling back to clip fetch"),
                  file=sys.stderr)
            lp = None
        if lp is not None:
            if not has_video(lp):
                print(f"! {yid}: {lp.name} has no video stream (audio-only / "
                      f"incomplete download) - skipping its clips", file=sys.stderr)
                skipped += 1
                continue
            if duration:
                dur = probe_duration(lp)
                if dur and dur < 0.9 * duration:
                    print(f"! {yid}: local video {dur:.0f}s is well under the expected "
                          f"{duration:.0f}s - possibly an incomplete download",
                          file=sys.stderr)
            plans.append((yid, ranges, lp, duration))
        elif local_only:
            print(f"! {yid}: no local VOD - skipping ({ext or '--local-only'})",
                  file=sys.stderr)
            skipped += 1
        elif removed:
            print(f"! {yid}: removed from YouTube and no local file - skipping",
                  file=sys.stderr)
            skipped += 1
        else:
            plans.append((yid, ranges, None, duration))

    # cache pass + runaway-fetch guard (owner-confirmed: prompt over threshold)
    to_fetch, n_local, n_cached = [], 0, 0
    for yid, ranges, src, duration in plans:
        for cs, ce, _text in ranges:
            if src is not None:
                n_local += 1
            else:
                *_, a, b = window(yid, cs, ce, duration)
                if fetch_mod.clip_path(root, yid, a, b):
                    n_cached += 1
                else:
                    to_fetch.append((yid, a, b))
    n_clips = sum(len(p[1]) for p in plans)
    fetch_secs = sum(b - a for _, a, b in to_fetch)
    extra = f"; {skipped} video(s) skipped" if skipped else ""
    print(f"{n_clips} clip(s) across {len({p[0] for p in plans})} video(s): {n_local} local, "
          f"{n_cached} cached, {len(to_fetch)} to fetch (~{fetch_secs}s of video)"
          f"{extra}", file=sys.stderr)
    if len(to_fetch) > FETCH_PROMPT_AT and not args.yes:
        ans = input(f"fetch {len(to_fetch)} clips from YouTube? [y/N] ")
        if ans.strip().lower() not in ("y", "yes"):
            raise SystemExit("aborted - narrow the query (--collection/--year/--date), "
                             "check it with --demo, or pass --yes")

    # fetch pass - the clip cache is the checkpoint: a halt loses nothing. Refusals
    # count like the caption fetch's rate limits (D3): the same ceiling in a row halts.
    fetched, refused = {}, 0
    if to_fetch:
        ceiling, in_a_row = cfg.halt_after_consecutive_rate_limits, 0
        with progress() as prog:
            task = prog.add_task("clips", total=len(to_fetch))
            for i, (yid, a, b) in enumerate(to_fetch):
                label = f"{yid} {a}-{b}s"
                prog.update(task, description=label)
                if i:
                    fetch_mod._sleep_between(cfg)

                def moved(secs, size, label=label, span=b - a):  # ffmpeg's stats (D4)
                    prog.update(task, description=f"{label} {min(secs, span):.0f}/{span}s "
                                                  f"{human_size(size)}")
                try:
                    fetched[(yid, a, b)] = fetch_mod.fetch_clip(
                        cfg, root, yid, a, b, ytdlp=ytdlp, on_progress=moved)
                    in_a_row = 0
                except fetch_mod.ClipRefused as e:
                    in_a_row += 1
                    refused += 1
                    prog.console.print(f"  ! {e} ({in_a_row}/{ceiling} before halt)",
                                       soft_wrap=True)
                    if in_a_row >= ceiling:
                        raise fetch_mod.RateLimitHalt(in_a_row)
                except fetch_mod.ClipUnavailable as e:
                    in_a_row = 0
                    prog.console.print(f"  ! {e} - skipping clip", soft_wrap=True)
                prog.advance(task)
    if refused:  # a cut with holes that a rerun fills is not worth a re-encode now
        raise SystemExit(f"{refused} clip(s) refused by YouTube (rate limit) - nothing "
                         f"rendered; run the same command again later, the "
                         f"{len(fetched)} clip(s) fetched now are cached")

    # assemble final clips: local sources keep VOD-absolute times; fetched clips
    # span exactly [a, b] (--force-keyframes-at-cuts), so times shift by -a
    clips, moments = [], Path(args.out).with_name(Path(args.out).stem + " clips")
    for yid, ranges, src, duration in plans:
        for cs, ce, text in ranges:
            if src is not None:
                clips.append((yid, src, cs, ce, text))
                continue
            lo, hi, a, b = window(yid, cs, ce, duration)
            clip = fetched.get((yid, a, b)) or fetch_mod.clip_path(root, yid, a, b)
            if clip is None:
                continue  # fetch failed; already warned
            if not has_video(clip):
                print(f"! {yid}: fetched clip {clip.name} has no video stream - "
                      f"skipping", file=sys.stderr)
                continue
            bad = clip_drift(clip, a, b, duration)
            if bad:  # moved aside, never deleted: the evidence stays, the cache forgets it
                aside = clip.with_name(clip.name + fetch_mod.REJECTED)
                clip.replace(aside)
                print(f"! {yid}: fetched clip {clip.name} {bad} - its cut times would be "
                      f"wrong; moved aside to {aside.name} and skipped (the next run "
                      f"fetches it again)", file=sys.stderr)
                continue
            if ext == ".xml":      # what YouTube sends (.webm) opens in no such program, and it reaches a second past what may be shown
                moments.mkdir(parents=True, exist_ok=True)
                own = moments / file_name(len(clips) + 1, text or f"{yid} {fmt_ts(cs).split('.')[0].replace(':', '.')}")
                print(f"  {own.name}", file=sys.stderr)
                extract(clip, lo - a, min(hi, b) - a, own)
                clips.append((yid, own, cs - lo, min(ce, b) - lo, text))
                continue
            clips.append((yid, clip, cs - a, min(ce, b) - a, text))
    if not clips:
        raise SystemExit("no clips could be resolved; nothing to cut")
    print(f"{len(clips)} clip(s) across {len({c[0] for c in clips})} video(s) resolved",
          file=sys.stderr)

    # -o extension drives the output: .mp4 bakes (re-encode); .edl/.xml reference
    # the original VODs with in/out times (NO re-encode) for mpv / NLE hand-cull.
    if ext == ".edl":
        write_mpv_edl(clips, args.out)
        print(f"wrote {args.out} ({len(clips)} clips) - preview: mpv {args.out}",
              file=sys.stderr)
    elif ext == ".xml":
        write_fcpxml(clips, args.out)
        print(f"wrote {args.out} ({len(clips)} clips) - import into Premiere/Resolve/FCP", file=sys.stderr)
        if any(Path(c[1]).parent == moments for c in clips):
            print(f"its videos are in {moments}: keep both together", file=sys.stderr)
    else:
        # mixed resolutions make the concat bake glitch - warn for ANY source mix
        # (local VODs x fetched clips included); .edl/.xml don't care
        seen = {}
        for _yid, srcp, _cs, _ce, _t in clips:
            k = str(srcp)
            if k not in seen:
                try:
                    seen[k] = tuple(probe_wh_fps(srcp)[:2])
                except Exception:
                    seen[k] = None
        sizes = {s for s in seen.values() if s}
        if len(sizes) > 1:
            print(f"! mixed resolutions ({', '.join(f'{w}x{h}' for w, h in sorted(sizes))})"
                  f" - the bake may glitch; prefer .edl/.xml output", file=sys.stderr)
        build(clips, Path(args.out), gap=args.gap, keep=args.keep, subs=args.captions)
