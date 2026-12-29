"""File-based ingest (M1) - a second `discover` over local yt-dlp output dirs
('<title> [id].ext'), writing the same DB rows as fetch.py; the always-works
fallback when YouTube fights back.

Guards ported from wayword's ingest (pinned by tests): prefer a MUXED VOD
(no .fNNN. split-DASH infix), warn on .part/.ytdl/split-only downloads - an
audio-only .f251.webm was once a silent video-less hole in a supercut.

Column ownership (DESIGN.md "Data store"): ingest owns local_path (+subs_path
when it finds sub files); discover/fetch own the metadata columns - ingest
fills those only where still NULL and never nulls anything.
"""

import hashlib, json, re, shutil, time
from pathlib import Path

from . import chapters, db, ui
from .subs import SUB_SUFFIX, YT_ID, info_language, pick_sub

VID_EXT = {".mp4", ".mkv", ".webm", ".mov", ".m4v"}  # same set as supercut.py
SUB_EXT = {".srt", ".json3", ".vtt"}
SPLIT_DASH = re.compile(r"\.f\d+\.")


def _id_in(name):
    """The last [id] of a file name: yt-dlp writes it behind the title, and a title can hold one, too."""
    return next(reversed(list(YT_ID.finditer(name))), None)


def title_from_name(name, yid):
    """Filename (minus [id] and sub/video extension) -> a human title."""
    stem = SUB_SUFFIX.sub("", name[: name.rfind(".")] if "." in name else name).removesuffix(".info")
    stem = stem.replace(f"[{yid}]", "")
    return re.sub(r"\s+", " ", stem).strip(" -:–") or None


def ingest(conn, root, src, symlink=False, now=None):
    """Scan a yt-dlp dir; upsert rows; copy (or symlink) sub files into data/subs/
    and info.json sidecars into data/info/. Returns per-kind counts."""
    root, src = Path(root), Path(src)
    if not src.is_dir():
        raise SystemExit(f"{src} is not a directory")
    now = int(now if now is not None else time.time())

    by_id = {}  # yid -> {"subs": [paths], "vods": [paths], "info": path}
    for f in sorted(src.iterdir()):
        m = _id_in(f.name)
        if m and f.is_symlink():               # it can lead to any file of this computer, and what it leads to is copied
            ui.warn(f"{f.name!r} is a link, skipping; ingest the folder that it leads to")
            continue
        if not m:
            if f.suffix.lower() in VID_EXT | SUB_EXT:
                ui.warn(f"no [youtube_id] in {f.name!r}, skipping")
            continue
        slot = by_id.setdefault(m.group(1), {"subs": [], "vods": [], "info": None})
        if f.name.endswith(".info.json"):
            slot["info"] = f
        elif f.suffix.lower() in SUB_EXT:
            slot["subs"].append(f)
        elif f.suffix.lower() in VID_EXT:
            slot["vods"].append(f)

    stats = {"videos": 0, "subs": 0, "vods": 0, "warnings": 0}
    for yid, slot in by_id.items():
        if not (slot["subs"] or slot["vods"] or slot["info"]):
            continue
        stats["videos"] += 1
        conn.execute(
            "INSERT INTO videos (youtube_id, first_seen_at) VALUES (?,?) "
            "ON CONFLICT(youtube_id) DO NOTHING", (yid, now))

        if slot["info"]:
            _apply_info(conn, root, yid, slot["info"], now)
        # filename-derived title is the last resort - info.json / discover win
        title = title_from_name(slot["subs"][0].name if slot["subs"]
                                else (slot["vods"] or [slot["info"]])[0].name, yid)
        conn.execute("UPDATE videos SET title=COALESCE(title, ?) WHERE youtube_id=?",
                     (title, yid))

        if slot["vods"]:
            muxed = [v for v in slot["vods"] if not SPLIT_DASH.search(v.name)]
            vod = (muxed or slot["vods"])[0]
            conn.execute("UPDATE videos SET local_path=? WHERE youtube_id=?",
                         (str(vod.resolve()), yid))
            stats["vods"] += 1
            if not muxed:
                ui.warn(f"{yid}: only a split-DASH stream ({vod.name}), not muxed - "
                        f"re-download a muxed file or a supercut may lack video/audio")
                stats["warnings"] += 1
        incomplete = next((p.name for p in src.iterdir() if yid in p.name and
                           (p.name.endswith((".part", ".ytdl")) or ".part-Frag" in p.name)), None)
        if incomplete:
            ui.warn(f"{yid}: incomplete download ({incomplete}) - finish it; a supercut "
                    f"will have no video for this video")
            stats["warnings"] += 1

        if slot["subs"]:
            # the shared rule (D-065), same as fetch/_pick_sub and collect_subs
            orig = info_language(slot["info"]) if slot["info"] and len(slot["subs"]) > 1 \
                else None
            src_sub = pick_sub(slot["subs"], orig, lambda msg, y=yid: ui.warn(f"{y}: {msg}"))
            m = _id_in(src_sub.name)
            dst = root / "data" / "subs" / (yid + src_sub.name[m.end():])
            if dst.exists() or dst.is_symlink():
                dst.unlink()
            if symlink:
                dst.symlink_to(src_sub.resolve())
            else:
                shutil.copy2(src_sub, dst)
            conn.execute(
                """UPDATE videos SET subs_path=?, subs_sha1=?, subs_status='fetched',
                   subs_fetched_at=?, index_dirty=1 WHERE youtube_id=?""",
                (str(dst.relative_to(root)), hashlib.sha1(dst.read_bytes()).hexdigest(),
                 now, yid))
            stats["subs"] += 1
    conn.commit()
    print(f"ingest: {stats['videos']} videos ({stats['subs']} with subs, "
          f"{stats['vods']} with local VODs, {stats['warnings']} warnings)")
    return stats


def _apply_info(conn, root, yid, info_file, now):
    """Copy the sidecar into data/info/ and fill still-NULL metadata columns.
    A complete yt-dlp dir leaves nothing for `fetch` to do (meta_fetched_at set)."""
    try:
        info = json.loads(info_file.read_text(encoding="utf-8"))
        if not isinstance(info, dict):
            raise ValueError("it is no object")
    except (OSError, ValueError, RecursionError) as e:
        ui.warn(f"{yid}: unreadable info.json ({e}) - metadata left for `fetch`")
        return
    dst = root / "data" / "info" / f"{yid}.info.json"
    shutil.copy2(info_file, dst)
    ts, date, src_ = db.stream_date_from_info(info)
    (vid,) = conn.execute("SELECT id FROM videos WHERE youtube_id=?", (yid,)).fetchone()
    conn.execute(
        """UPDATE videos SET title=COALESCE(title, ?), channel_id=COALESCE(channel_id, ?),
           channel_name=COALESCE(channel_name, ?), duration=COALESCE(duration, ?),
           stream_ts=COALESCE(stream_ts, ?), stream_date=COALESCE(stream_date, ?),
           date_source=COALESCE(date_source, ?), info_path=?,
           meta_fetched_at=COALESCE(meta_fetched_at, ?), export_dirty=1 WHERE id=?""",
        (*db.of_info(info),
         ts, date, src_, str(dst.relative_to(root)), now, vid))
    if info.get("chapters") and not conn.execute(
            "SELECT 1 FROM chapters WHERE video_id=?", (vid,)).fetchone():
        chapters.write(conn, vid, chapters.of_info(info))
