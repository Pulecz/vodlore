"""fetch.py - error classification, discover (M1). Combined fetch tests join in step 4."""

import json

import pytest

from tests.helpers import FakeYtdlp
from vodlore import archive, db, fetch


# --- classification order (pinned: bot > age-gate > gone > transient) --------------

def test_429_is_bot_challenge_not_gone():
    msg = "ERROR: HTTP Error 429: Too Many Requests"
    assert fetch.is_bot_challenge(msg)
    assert not fetch.is_gone(msg)


def test_bot_challenge_page_saying_unavailable_still_halts():
    msg = "Video unavailable. Sign in to confirm you're not a bot."
    assert fetch.is_bot_challenge(msg)
    assert not fetch.is_gone(msg)


def test_age_gate_is_not_bot_challenge():
    msg = "Sign in to confirm your age. This video may be inappropriate."
    assert fetch.is_age_gate(msg)
    assert not fetch.is_bot_challenge(msg)


def test_gone_variants():
    assert fetch.is_gone("ERROR: [youtube] abc: Private video")
    assert fetch.is_gone("Join this channel to get access to members-only content")
    assert not fetch.is_gone("read timed out")


# --- discover -----------------------------------------------------------------------

@pytest.fixture
def arch(tmp_path):
    root = archive.init_archive(tmp_path / "arch", fts=False)
    conn = db.connect(root / "archive.db")
    yt = FakeYtdlp(tmp_path)
    cfg = archive.Config(urls=["https://example.test/@s/streams"])
    yield root, cfg, conn, yt
    conn.close()


def flat(*entries):
    return "".join(json.dumps(e) + "\n" for e in entries)


def yrow(conn, yid, cols="youtube_id"):
    return conn.execute(f"SELECT {cols} FROM videos WHERE youtube_id=?", (yid,)).fetchone()


def test_discover_upserts(arch):
    root, cfg, conn, yt = arch
    yt.expect(stdout=flat({"id": "A" * 11, "title": "day 1", "channel": "S", "duration": 3600},
                          {"id": "B" * 11, "title": "day 2"}))
    assert fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=1000) == (2, 2, 0)
    ts, disc, dur = yrow(conn, "A" * 11, "first_seen_at, discovered_at, duration")
    assert (ts, disc, dur) == (1000, 1000, 3600)
    args = yt.calls()[0]
    assert "--flat-playlist" in args and cfg.urls[0] in args


def test_discover_removed_stamp_and_clear(arch):
    root, cfg, conn, yt = arch
    yt.expect(stdout=flat({"id": "A" * 11}, {"id": "B" * 11}))
    fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=1000)
    yt.expect(stdout=flat({"id": "A" * 11}))               # B vanished
    assert fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=2000) == (1, 0, 1)
    assert yrow(conn, "B" * 11, "yt_removed_at") == (2000,)
    yt.expect(stdout=flat({"id": "A" * 11}, {"id": "B" * 11}))  # B reappears
    fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=3000)
    assert yrow(conn, "B" * 11, "yt_removed_at") == (None,)


def test_discover_ignores_ingest_only_rows(arch):
    root, cfg, conn, yt = arch
    conn.execute("INSERT INTO videos (youtube_id, local_path, first_seen_at) VALUES (?,?,?)",
                 ("L" * 11, "/vods/x.mp4", 500))  # ingest-only: no discovered_at
    yt.expect(stdout=flat({"id": "A" * 11}))
    fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=1000)
    assert yrow(conn, "L" * 11, "yt_removed_at") == (None,)


def test_discover_never_clobbers_ingest_columns(arch):
    root, cfg, conn, yt = arch
    conn.execute("INSERT INTO videos (youtube_id, local_path, subs_path) VALUES (?,?,?)",
                 ("A" * 11, "/vods/a.mp4", "data/subs/a.srt"))
    yt.expect(stdout=flat({"id": "A" * 11, "title": "fresh title"}))
    fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=1000)
    assert yrow(conn, "A" * 11, "local_path, subs_path, title") == \
        ("/vods/a.mp4", "data/subs/a.srt", "fresh title")


def test_discover_failed_scan_stamps_nothing(arch):
    root, cfg, conn, yt = arch
    yt.expect(stdout=flat({"id": "A" * 11}, {"id": "B" * 11}))
    fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=1000)
    yt.expect(stderr="ERROR: Unable to download API page", code=1)
    with pytest.raises(SystemExit, match="nothing stamped"):
        fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=2000)
    assert conn.execute("SELECT count(*) FROM videos WHERE yt_removed_at IS NOT NULL"
                        ).fetchone() == (0,)


def test_discover_bot_challenge_halts(arch):
    root, cfg, conn, yt = arch
    yt.expect(stderr="ERROR: Sign in to confirm you're not a bot", code=1)
    with pytest.raises(SystemExit, match="halting"):
        fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=1000)


def test_discover_skips_private_deleted_placeholders(arch):
    root, cfg, conn, yt = arch
    yt.expect(stdout=flat({"id": "A" * 11, "title": "[Private video]"},
                          {"id": "B" * 11, "title": "ok"}))
    assert fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=1000) == (1, 1, 0)
    assert yrow(conn, "A" * 11) is None


def test_discover_empty_urls_errors(arch):
    root, cfg, conn, yt = arch
    cfg.urls = []
    with pytest.raises(SystemExit, match=r"\[channel\] urls is empty"):
        fetch.discover(conn, cfg, ytdlp=str(yt.bin))


def test_discover_multiple_urls_union(arch):
    root, cfg, conn, yt = arch
    cfg.urls = ["u1", "u2"]
    yt.expect(stdout=flat({"id": "A" * 11}))
    yt.expect(stdout=flat({"id": "B" * 11}))
    assert fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=1000) == (2, 2, 0)


# --- combined fetch (meta + subs) ----------------------------------------------------

NOW = 1_700_000_000


def seed(conn, yid, **cols):
    cols = {"first_seen_at": NOW, **cols}
    keys = ",".join(cols)
    conn.execute(f"INSERT INTO videos (youtube_id,{keys}) VALUES (?{',?' * len(cols)})",
                 (yid, *cols.values()))
    conn.commit()


def info_json(yid, **kw):
    d = {"id": yid, "title": f"t-{yid[:2]}", "channel": "S", "channel_id": "c1",
         "duration": 100.0, "release_timestamp": NOW - 1000,
         "chapters": [{"start_time": 0.0, "title": "intro"},
                      {"start_time": 60.0, "title": "walk"}]}
    d.update(kw)
    return json.dumps(d)


def expect_ok(yt, root, yid, subs=True, **kw):
    files = {root / "data" / "info" / f"{yid}.info.json": info_json(yid, **kw)}
    if subs:
        files[root / "data" / "subs" / f"{yid}.en.json3"] = '{"events": []}'
    yt.expect(files=files)


def run_fetch(arch, **kw):
    root, cfg, conn, yt = arch
    return fetch.fetch(conn, cfg, root, ytdlp=str(yt.bin), now=NOW,
                       sleeper=lambda s: None, **kw)


def test_fetch_success_meta_and_subs(arch):
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11)
    expect_ok(yt, root, "A" * 11)
    stats = run_fetch(arch)
    assert stats == {"fetched": 1, "none": 0, "error": 0, "unavailable": 0}
    row = yrow(conn, "A" * 11, "title, stream_date, date_source, info_path, subs_path, "
               "subs_sha1, subs_status, meta_fetched_at, index_dirty, fetch_attempts")
    assert row[0] == "t-AA" and row[1] == "2023-11-14" and row[2] == "stream"
    assert row[3] == f"data/info/{'A' * 11}.info.json"      # archive-root-relative
    assert row[4] == f"data/subs/{'A' * 11}.en.json3" and len(row[5]) == 40
    assert row[6:] == ("fetched", NOW, 1, 0)
    chapters = conn.execute("SELECT seq, t, title FROM chapters ORDER BY seq").fetchall()
    assert chapters == [(0, 0.0, "intro"), (1, 60.0, "walk")]
    argv = yt.calls()[0]
    assert "--skip-download" in argv and "--write-auto-subs" in argv


def test_fetch_no_captions_marks_none(arch):
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11)
    expect_ok(yt, root, "A" * 11, subs=False)
    assert run_fetch(arch)["none"] == 1
    assert yrow(conn, "A" * 11, "subs_status, meta_fetched_at") == ("none", NOW)


REFUSED = {"formats": [], "automatic_captions": {}, "subtitles": {}}


def test_fetch_answer_without_formats_is_refused_not_none(arch, capsys):
    # the 2026-11-10 shape: exit 0, info.json written, formats [] and no tracks
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11)
    expect_ok(yt, root, "A" * 11, subs=False, **REFUSED)
    assert run_fetch(arch) == {"fetched": 0, "none": 0, "error": 1, "unavailable": 0}
    assert yrow(conn, "A" * 11, "subs_status, fetch_attempts") == ("error", 0)
    assert "refused" in capsys.readouterr().out
    expect_ok(yt, root, "A" * 11)               # the row re-enters the next batch
    assert run_fetch(arch)["fetched"] == 1


STORYBOARD = {"format_id": "sb0", "protocol": "mhtml", "ext": "mhtml",
              "vcodec": "none", "acodec": "none"}


def test_fetch_storyboards_only_is_refused(arch):
    # the other 2026-11-10 shape: formats listed, but only storyboard images
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11)
    expect_ok(yt, root, "A" * 11, subs=False, **{**REFUSED, "formats": [STORYBOARD]})
    assert run_fetch(arch)["error"] == 1
    assert yrow(conn, "A" * 11, "subs_status") == ("error",)


def test_fetch_playable_formats_without_captions_is_still_none(arch):
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11)
    stream = {"format_id": "18", "vcodec": "avc1.42001E", "acodec": "mp4a.40.2"}
    expect_ok(yt, root, "A" * 11, subs=False, formats=[STORYBOARD, stream],
              automatic_captions={}, subtitles={})
    assert run_fetch(arch)["none"] == 1
    assert yrow(conn, "A" * 11, "subs_status") == ("none",)


def test_fetch_halts_after_consecutive_refused_answers(arch):
    root, cfg, conn, yt = arch
    cfg.halt_after_consecutive_rate_limits = 2
    for c in "ABC":
        seed(conn, c * 11)
    expect_ok(yt, root, "A" * 11, subs=False, **REFUSED)
    expect_ok(yt, root, "B" * 11, subs=False, **REFUSED)
    with pytest.raises(SystemExit, match="2 consecutive answers without video formats"):
        run_fetch(arch)
    assert len(yt.calls()) == 2                 # C never asked
    assert yrow(conn, "B" * 11, "subs_status") == ("error",)   # committed before halt


def test_fetch_auth_wall_without_formats_is_unavailable(arch):
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11)
    expect_ok(yt, root, "A" * 11, subs=False, availability="needs_auth", **REFUSED)
    assert run_fetch(arch)["unavailable"] == 1
    assert yrow(conn, "A" * 11, "subs_status") == ("unavailable",)


def test_fetch_transient_error_parks_then_unavailable(arch):
    root, cfg, conn, yt = arch
    cfg.error_attempts = 2
    seed(conn, "A" * 11)
    yt.expect(stderr="ERROR: read timed out", code=1)
    assert run_fetch(arch)["error"] == 1
    assert yrow(conn, "A" * 11, "subs_status, fetch_attempts") == ("error", 1)
    yt.expect(stderr="ERROR: read timed out", code=1)   # error rows re-enter the batch
    assert run_fetch(arch)["unavailable"] == 1
    assert yrow(conn, "A" * 11, "subs_status, fetch_attempts") == ("unavailable", 2)


def test_fetch_age_gate_immediately_unavailable(arch):
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11)
    yt.expect(stderr="ERROR: Sign in to confirm your age", code=1)
    assert run_fetch(arch)["unavailable"] == 1
    assert yrow(conn, "A" * 11, "subs_status, fetch_attempts") == ("unavailable", 0)


def test_fetch_halts_after_consecutive_rate_limits(arch):
    root, cfg, conn, yt = arch
    cfg.halt_after_consecutive_rate_limits = 3
    for c in "ABCD":
        seed(conn, c * 11)
    for _ in range(3):
        yt.expect(stderr="ERROR: HTTP Error 429: Too Many Requests", code=1)
    with pytest.raises(SystemExit, match="halting: 3 consecutive"):
        run_fetch(arch)
    assert len(yt.calls()) == 3  # 4th video never attempted
    assert conn.execute("SELECT count(*) FROM videos WHERE subs_status='pending'"
                        ).fetchone() == (4,)  # rate-limited rows untouched


def test_fetch_success_resets_rate_limit_counter(arch):
    root, cfg, conn, yt = arch
    cfg.halt_after_consecutive_rate_limits = 2
    for c in "ABCD":
        seed(conn, c * 11)
    yt.expect(stderr="ERROR: HTTP Error 429", code=1)          # A: rl 1
    expect_ok(yt, root, "B" * 11)                              # B: reset
    yt.expect(stderr="ERROR: HTTP Error 429", code=1)          # C: rl 1
    yt.expect(stderr="ERROR: HTTP Error 429", code=1)          # D: rl 2 -> halt
    with pytest.raises(SystemExit, match="halting"):
        run_fetch(arch)
    assert yrow(conn, "B" * 11, "subs_status") == ("fetched",)  # committed before halt


def test_fetch_young_none_retries_old_none_rests(arch):
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11, meta_fetched_at=NOW, subs_status="none",
         stream_ts=NOW - 3 * 86400)   # 3 days old -> auto-retry
    seed(conn, "B" * 11, meta_fetched_at=NOW, subs_status="none",
         stream_ts=NOW - 30 * 86400)  # 30 days old -> rests
    expect_ok(yt, root, "A" * 11)
    assert run_fetch(arch)["fetched"] == 1
    assert len(yt.calls()) == 1
    expect_ok(yt, root, "B" * 11)     # --retry-none pulls the old one in
    assert run_fetch(arch, retry_none=True)["fetched"] == 1


@pytest.mark.parametrize("change, shown", [({}, 0), ({"title": "another"}, 1), ({"duration": 101.0}, 1), ({"chapters": [{"start_time": 0.0, "title": "intro"}]}, 1), ({"view_count": 5}, 0)])
@pytest.mark.parametrize("title", ["t-AA", "a walk 11/13/2023"])
def test_the_same_answer_twice_leaves_nothing_to_export(arch, change, shown, title):
    """A young stream is asked for captions again and again; the pages are written again when something that they show is new."""
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11)
    expect_ok(yt, root, "A" * 11, subs=False, title=title)
    run_fetch(arch)
    assert yrow(conn, "A" * 11, "subs_status, export_dirty") == ("none", 1)
    conn.execute("UPDATE videos SET export_dirty=0")
    conn.commit()
    expect_ok(yt, root, "A" * 11, subs=False, **{"title": title} | change)
    assert run_fetch(arch)["none"] == 1
    assert yrow(conn, "A" * 11, "export_dirty") == (shown,)
    conn.execute("UPDATE videos SET export_dirty=1")
    conn.commit()
    expect_ok(yt, root, "A" * 11, subs=False, **{"title": title} | change)
    run_fetch(arch)
    assert yrow(conn, "A" * 11, "export_dirty") == (1,), "what waits goes on waiting"


def test_fetch_unavailable_excluded_unless_flag(arch):
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11, subs_status="unavailable", meta_fetched_at=NOW)
    assert run_fetch(arch) == {"fetched": 0, "none": 0, "error": 0, "unavailable": 0}
    assert len(yt.calls()) == 0
    expect_ok(yt, root, "A" * 11)
    assert run_fetch(arch, retry_unavailable=True)["fetched"] == 1


def test_fetch_limit_caps_batch(arch):
    root, cfg, conn, yt = arch
    for c in "ABC":
        seed(conn, c * 11)
    expect_ok(yt, root, "A" * 11)
    run_fetch(arch, limit=1)
    assert len(yt.calls()) == 1


def test_fetch_removed_videos_skipped(arch):
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11, yt_removed_at=NOW)
    assert run_fetch(arch)["fetched"] == 0
    assert len(yt.calls()) == 0


def test_fetch_prefers_hand_edited_srt(arch):
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11)
    srt = root / "data" / "subs" / (("A" * 11) + ".en.srt")
    srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n")
    expect_ok(yt, root, "A" * 11)     # fetched json3 lands next to the srt
    run_fetch(arch)
    assert yrow(conn, "A" * 11, "subs_path")[0].endswith(".en.srt")


def test_fetch_picks_the_original_language_among_dubbed_tracks(arch):
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11)
    subs = root / "data" / "subs"
    yt.expect(files={
        root / "data" / "info" / f"{'A' * 11}.info.json": info_json("A" * 11,
                                                                     language="en-US"),
        subs / f"{'A' * 11}.de-DE-orig.json3": '{"events": []}',
        subs / f"{'A' * 11}.en-orig.json3": '{"events": []}'})
    run_fetch(arch)
    assert yrow(conn, "A" * 11, "subs_path")[0].endswith(".en-orig.json3")


def test_fetch_prints_per_video_progress_lines(arch, capsys):
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11, title="DAY 1 [Part 1] KOREA")   # brackets: markup must not choke
    seed(conn, "B" * 11, title="chat qna")
    expect_ok(yt, root, "A" * 11)
    expect_ok(yt, root, "B" * 11, subs=False)
    run_fetch(arch)
    out = capsys.readouterr().out
    assert "fetch: 2 video(s) this run, 0 more pending" in out
    a_line = next(line for line in out.splitlines() if line.strip().startswith("A" * 11))
    assert "subs" in a_line and "DAY 1 [Part 1] KOREA" in a_line
    b_line = next(line for line in out.splitlines() if line.strip().startswith("B" * 11))
    assert "no captions" in b_line
    assert "\033[" not in out   # capsys is not a tty -> plain text (cron/pipe path)


def test_fetch_pending_count_reflects_limit(arch, capsys):
    root, cfg, conn, yt = arch
    for c in "ABC":
        seed(conn, c * 11)
    expect_ok(yt, root, "A" * 11)
    run_fetch(arch, limit=1)
    assert "fetch: 1 video(s) this run, 2 more pending" in capsys.readouterr().out


def test_fetch_sleeps_between_calls_not_after_last(arch):
    root, cfg, conn, yt = arch
    slept = []
    for c in "AB":
        seed(conn, c * 11)
        expect_ok(yt, root, c * 11)
    fetch.fetch(conn, cfg, root, ytdlp=str(yt.bin), now=NOW, sleeper=slept.append)
    assert len(slept) == 1 and cfg.sleep_min <= slept[0] <= cfg.sleep_max


# --- clip-range fetch (M4) ----------------------------------------------------------

def test_clip_window_rounds_outward():
    assert fetch.clip_window(12.3, 15.2) == (11, 17)
    assert fetch.clip_window(10.0, 12.0) == (9, 13)


def test_clip_window_clamps_to_zero_and_duration():
    assert fetch.clip_window(0.4, 1.0) == (0, 2)
    assert fetch.clip_window(3590.5, 3599.8, duration=3600) == (3589, 3600)
    assert fetch.clip_window(5.0, 5.1, duration=5) == (4, 5)


def test_clip_format():
    assert fetch.clip_format(1080) == "bv*[height<=1080]+ba/b"
    assert fetch.clip_format(0) == "bv*+ba/b"


def clips_dir(root):
    return root / "data" / "clips"


def test_clip_path_finds_cached_and_skips_partial(arch, capsys):
    root, _, _, _ = arch
    (clips_dir(root) / f"{'A' * 11}_10-20.mp4").write_bytes(b"x")
    (clips_dir(root) / f"{'B' * 11}_10-20.mp4.part").write_bytes(b"x")
    assert fetch.clip_path(root, "A" * 11, 10, 20).name == f"{'A' * 11}_10-20.mp4"
    assert fetch.clip_path(root, "B" * 11, 10, 20) is None
    assert "incomplete clip download" in capsys.readouterr().err
    assert fetch.clip_path(root, "C" * 11, 10, 20) is None


def test_fetch_clip_cache_hit_skips_ytdlp(arch):
    root, cfg, _, yt = arch  # no yt.expect(): any call would exit 97
    cached = clips_dir(root) / f"{'A' * 11}_10-20.webm"
    cached.write_bytes(b"x")
    assert fetch.fetch_clip(cfg, root, "A" * 11, 10, 20, ytdlp=str(yt.bin)) == cached
    assert yt.calls() == []


def test_fetch_clip_downloads_with_exact_section_args(arch):
    root, cfg, _, yt = arch
    target = clips_dir(root) / f"{'A' * 11}_10-20.mp4"
    yt.expect(files={target: "clipdata"})
    got = fetch.fetch_clip(cfg, root, "A" * 11, 10, 20, ytdlp=str(yt.bin))
    assert got == target
    args = yt.calls()[0]
    assert ["--download-sections", "*10-20"] == args[args.index("--download-sections"):][:2]
    assert "--force-keyframes-at-cuts" in args
    assert args[args.index("-f") + 1] == "bv*[height<=1080]+ba/b"
    assert f"https://www.youtube.com/watch?v={'A' * 11}" in args


def test_fetch_clip_bot_challenge_is_refused_not_a_halt(arch):
    """The caller counts refusals against the caption fetch's ceiling (D3)."""
    root, cfg, _, yt = arch
    yt.expect(code=1, stderr="ERROR: HTTP Error 429: Too Many Requests")
    with pytest.raises(fetch.ClipRefused, match="refused by YouTube"):
        fetch.fetch_clip(cfg, root, "A" * 11, 10, 20, ytdlp=str(yt.bin))


# ffmpeg's stats lines as yt-dlp passed them through in the loopback probe (journal 0016)
STATS = ("frame=   87 fps= 29 q=29.0 size=     256KiB time=00:00:05.20 bitrate= 403.3kbits/s"
         " speed=1.73x elapsed=0:00:03.00",
         "frame=  900 fps=114 q=-1.0 Lsize=    3129KiB time=00:00:30.00 bitrate= 854.3kbits/s"
         " speed= 3.8x elapsed=0:00:07.90")


def test_ffmpeg_stats_reads_seconds_and_bytes():
    assert fetch.ffmpeg_stats(STATS[0]) == (5.2, 256 * 1024)
    assert fetch.ffmpeg_stats(STATS[1]) == (30.0, 3129 * 1024)
    assert fetch.ffmpeg_stats("frame= 1 size=     12kB time=01:02:03.50 bitrate=") == \
        (3723.5, 12_000)                                   # older ffmpeg units
    assert fetch.ffmpeg_stats("frame= 0 size=N/A time=N/A bitrate=N/A") is None
    assert fetch.ffmpeg_stats("[download] Destination: x.mp4") is None


def test_fetch_clip_reports_progress_from_stats_lines(arch):
    root, cfg, _, yt = arch
    target = clips_dir(root) / f"{'A' * 11}_10-40.mp4"
    yt.expect(stderr="[info] x\n" + "\r".join(STATS) + "\n", files={target: "clipdata"})
    seen = []
    fetch.fetch_clip(cfg, root, "A" * 11, 10, 40, ytdlp=str(yt.bin),
                     on_progress=lambda s, n: seen.append((s, n)))
    assert seen == [(5.2, 256 * 1024), (30.0, 3129 * 1024)]


HANDSHAKE = """\
#!/usr/bin/env python3
import os, sys, time
go = sys.argv[-1]
sys.stderr.write("size=     1KiB time=00:00:01.00\\r"); sys.stderr.flush()
deadline = time.monotonic() + 20
while not os.path.exists(go):          # the parent creates it on seeing line one
    if time.monotonic() > deadline:
        sys.stderr.write("never released\\n"); sys.exit(3)
    time.sleep(0.01)
sys.stderr.write("size=     2KiB time=00:00:02.00\\r"); sys.stdout.write("done\\n")
"""


def test_run_ytdlp_live_delivers_lines_while_the_child_runs(tmp_path):
    """The child prints line two only after the parent has seen line one: if lines
    arrived only at exit, this would end in the child's 'never released'."""
    script = tmp_path / "child"
    script.write_text(HANDSHAKE)
    script.chmod(0o755)
    go = tmp_path / "go"
    seen = []

    def on_line(line):
        seen.append(line)
        go.touch()

    code, out, err = fetch.run_ytdlp_live([str(go)], on_line, ytdlp=str(script))
    assert code == 0 and out == "done\n"
    assert seen == ["size=     1KiB time=00:00:01.00", "size=     2KiB time=00:00:02.00"]


def test_fetch_clip_gone_is_unavailable(arch):
    root, cfg, _, yt = arch
    yt.expect(code=1, stderr="ERROR: [youtube] AAA: Private video")
    with pytest.raises(fetch.ClipUnavailable, match="unavailable"):
        fetch.fetch_clip(cfg, root, "A" * 11, 10, 20, ytdlp=str(yt.bin))


def test_fetch_clip_transient_error_names_last_line(arch):
    root, cfg, _, yt = arch
    yt.expect(code=1, stderr="ERROR: read timed out")
    with pytest.raises(fetch.ClipUnavailable, match="read timed out"):
        fetch.fetch_clip(cfg, root, "A" * 11, 10, 20, ytdlp=str(yt.bin))


def test_fetch_clip_exit0_no_file_is_error(arch):
    root, cfg, _, yt = arch
    yt.expect(code=0)
    with pytest.raises(fetch.ClipUnavailable, match="no clip file"):
        fetch.fetch_clip(cfg, root, "A" * 11, 10, 20, ytdlp=str(yt.bin))


# --- cookies ([ytdlp] cookies / --cookies) ------------------------------------------

NETSCAPE = "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tSID\tx\n"


def test_cookie_args_missing_file_exits(tmp_path):
    cfg = archive.Config(cookies=tmp_path / "nope.txt")
    with pytest.raises(SystemExit, match="cookies file missing"):
        fetch._cookie_args(cfg)


def test_discover_passes_cookies(arch):
    root, cfg, conn, yt = arch
    ck = root / "cookies.txt"
    ck.write_text(NETSCAPE)
    cfg.cookies = ck
    yt.expect(stdout=flat({"id": "A" * 11}))
    fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=1000)
    args = yt.calls()[-1]
    assert args[args.index("--cookies") + 1] == str(ck)


def test_fetch_clip_passes_cookies(arch):
    root, cfg, _, yt = arch
    ck = root / "cookies.txt"
    ck.write_text(NETSCAPE)
    cfg.cookies = ck
    target = clips_dir(root) / f"{'A' * 11}_10-20.mp4"
    yt.expect(files={target: "x"})
    fetch.fetch_clip(cfg, root, "A" * 11, 10, 20, ytdlp=str(yt.bin))
    args = yt.calls()[-1]
    assert args[args.index("--cookies") + 1] == str(ck)


# --- subtitle-leg throttle (rev 12): translated tracks 429, originals don't ---------

SUBS_429 = ("[info] AAA: Downloading subtitles: en\n"
            "ERROR: Unable to download video subtitles for 'en': "
            "HTTP Error 429: Too Many Requests")


def test_subs_throttle_classifier():
    assert fetch.is_subs_throttle(SUBS_429)
    # a bare 429 (player API refused) stays a bot challenge, not a subs throttle
    assert not fetch.is_subs_throttle("ERROR: HTTP Error 429: Too Many Requests")
    assert not fetch.is_subs_throttle("ERROR: Unable to download video subtitles for "
                                      "'en': HTTP Error 404: Not Found")


def test_fetch_requests_original_language_track_by_default(arch):
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11)
    expect_ok(yt, root, "A" * 11)
    run_fetch(arch)
    args = yt.calls()[0]
    assert args[args.index("--sub-langs") + 1] == ".*-orig"


def test_fetch_subs_throttle_parks_row_and_continues(arch, capsys):
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11)
    seed(conn, "B" * 11)
    yt.expect(stderr=SUBS_429, code=1)       # A: only the caption download refused
    yt.expect(stderr="ERROR: read timed out", code=1)  # A: its metadata alone, no luck
    expect_ok(yt, root, "B" * 11)            # B: the run moves on
    stats = run_fetch(arch)
    assert yrow(conn, "A" * 11, "subs_status, fetch_attempts") == ("error", 1)
    assert yrow(conn, "B" * 11, "subs_status") == ("fetched",)
    assert stats["error"] == 1 and stats["fetched"] == 1
    out = capsys.readouterr().out
    assert "subtitles throttled" in out and "no metadata either" in out


@pytest.mark.parametrize("error", [SUBS_429, SUBS_429.replace(
    "429: Too Many Requests", "404: Not Found")])
def test_a_failed_caption_download_still_fills_the_metadata(arch, error):
    """D-086: yt-dlp writes no info.json when the captions fail, so the metadata is asked
    for alone, once; the row stays an error and is asked again in full."""
    root, cfg, conn, yt = arch
    a = "A" * 11
    seed(conn, a)
    yt.expect(stderr=error, code=1)
    yt.expect(files={root / "data" / "info" / f"{a}.info.json": json.dumps(
        {"id": a, "title": "2017 05 14 - Lake walk", "duration": 3600, "timestamp": NOW,
         "chapters": [{"start_time": 0, "title": "Start"}]})})
    run_fetch(arch)
    assert yrow(conn, a, "title, duration, stream_date, subs_status, fetch_attempts, "
                "meta_fetched_at IS NOT NULL") == (
        "2017 05 14 - Lake walk", 3600, "2017-05-14", "error", 1, 1)
    assert conn.execute("SELECT title FROM chapters").fetchall() == [("Start",)]
    second = yt.calls()[1]
    assert "--write-info-json" in second and "--write-auto-subs" not in second
    yt.expect(stderr=error, code=1)            # the next run: the metadata is there already
    run_fetch(arch)
    assert len(yt.calls()) == 3
    assert yrow(conn, a, "fetch_attempts") == (2,)


def test_fetch_subs_throttle_halts_with_translation_hint(arch):
    root, cfg, conn, yt = arch
    cfg.halt_after_consecutive_rate_limits = 3
    for c in "ABCD":
        seed(conn, c * 11)
    conn.execute("UPDATE videos SET meta_fetched_at=1 WHERE youtube_id IN (?,?)",
                 ("A" * 11, "B" * 11))
    conn.commit()
    for _ in range(3):
        yt.expect(stderr=SUBS_429, code=1)
    with pytest.raises(SystemExit, match="auto-TRANSLATION"):
        run_fetch(arch)
    # C has no metadata, yet the halt sends no fourth request for it
    assert len(yt.calls()) == 3
    # unlike a bot challenge, the rows ARE parked (attempt counted) ...
    assert conn.execute("SELECT count(*) FROM videos WHERE subs_status='error' "
                        "AND fetch_attempts=1").fetchone() == (3,)


def test_fetch_failed_rows_sink_behind_untried_rows(arch):
    root, cfg, conn, yt = arch
    cfg.halt_after_consecutive_rate_limits = 3
    for c in "ABCDE":
        seed(conn, c * 11)
    conn.execute("UPDATE videos SET meta_fetched_at=1")  # no metadata request in between
    conn.commit()
    for _ in range(3):                        # run 1: A, B, C throttled -> halt
        yt.expect(stderr=SUBS_429, code=1)
    with pytest.raises(SystemExit):
        run_fetch(arch)
    expect_ok(yt, root, "D" * 11)             # run 2 starts with the UNTRIED rows
    expect_ok(yt, root, "E" * 11)
    for c in "ABC":
        expect_ok(yt, root, c * 11)           # ... then retries the parked ones
    run_fetch(arch)
    order = [next(a for a in call if a.startswith("https://"))[-11:]
             for call in yt.calls()[3:]]
    assert order == ["D" * 11, "E" * 11, "A" * 11, "B" * 11, "C" * 11]
    assert conn.execute("SELECT count(*) FROM videos WHERE subs_status='fetched' "
                        "AND fetch_attempts=0").fetchone() == (5,)  # success resets


def test_rate_limit_halt_message_points_at_cookies_key():
    assert "[ytdlp] cookies" in str(fetch.RateLimitHalt(3))
    assert "extra_args" not in str(fetch.RateLimitHalt(3))


# --- recording date from the title (D-038) ------------------------------------------

def test_fetch_title_date_outranks_upload_time(arch):
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11)
    # an uploaded file: no release_timestamp, timestamp = upload time
    expect_ok(yt, root, "A" * 11, title="2017 05 14 - Lake walk",
              release_timestamp=None, timestamp=NOW - 1000)
    run_fetch(arch)
    assert yrow(conn, "A" * 11, "stream_date, date_source, stream_ts") == (
        "2017-05-14", "title", NOW - 1000)


def test_fetch_undated_title_keeps_upload_approx(arch):
    root, cfg, conn, yt = arch
    seed(conn, "A" * 11)
    expect_ok(yt, root, "A" * 11, title="no date here",
              release_timestamp=None, timestamp=NOW - 1000)
    run_fetch(arch)
    assert yrow(conn, "A" * 11, "date_source") == ("upload-approx",)


def test_a_scan_that_lost_most_of_the_channel_removes_nothing(arch, capsys):
    """It ended well and is empty, or short: the next export would take all of that off the site."""
    root, cfg, conn, yt = arch
    ids = [f"{n:011d}" for n in range(100)]
    def scan(some, **kw):
        yt.expect(stdout=flat(*({"id": y} for y in some)))
        return fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=2000, **kw)
    gone = lambda: conn.execute("SELECT COUNT(*) FROM videos WHERE yt_removed_at IS NOT NULL").fetchone()[0]  # noqa: E731
    scan(ids)
    for some in ([], ids[:89]):
        assert scan(some)[2] == 0 == gone()
        err = capsys.readouterr().err
        assert f"{100 - len(some)} of 100 videos are not in this scan" in err and "--many-removed" in err
    assert scan(ids[:90])[2] == 10 == gone(), "a tenth can go in a week"
    assert scan(ids[:20], many=True)[2] == 70 and gone() == 80
    assert scan(ids)[1:] == (0, 0) and gone() == 0


def test_many_that_are_missing_on_three_days_are_gone(arch, capsys):
    """Who takes their streams away wants them off the site, and nobody may read the warning."""
    root, cfg, conn, yt = arch
    ids = [f"{n:011d}" for n in range(100)]

    def scan(day, some):
        yt.expect(stdout=flat(*({"id": y} for y in some)))
        removed = fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=1_700_000_000 + day * 86400)[2]
        return removed, fetch.in_doubt(conn)
    assert scan(0, ids) == (0, 0)
    assert scan(1, ids[:50]) == scan(1, ids[:50]) == (0, 50) and "Day 1 of 3" in capsys.readouterr().err, "twice on one day is one day"
    assert scan(2, ids[:50]) == (0, 50) and "Day 2 of 3" in capsys.readouterr().err
    assert scan(3, []) == (0, 100) and "An empty scan is never believed" in capsys.readouterr().err
    assert scan(4, ids[:30]) == (50, 20), "each for itself: the 20 went later"
    assert scan(5, ids[:30]) == (0, 20) and scan(6, ids[:30]) == (20, 0)
    assert conn.execute("SELECT COUNT(*) FROM videos WHERE missed IS NOT NULL").fetchone() == (0,)
    assert scan(7, ids) == (0, 0) and scan(8, ids[:50]) == scan(9, ids[:50]) == (0, 50)
    assert scan(10, ids) == (0, 0) and scan(11, ids[:50]) == (0, 50), "a good scan starts it anew"


def test_one_channel_of_two_that_comes_back_empty(arch, capsys):
    root, cfg, conn, yt = arch
    cfg.urls = [*cfg.urls, "https://www.youtube.com/@second/streams"]
    yt.expect(stdout=flat({"id": "A" * 11}))
    yt.expect(stdout=flat({"id": "B" * 11}))
    fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=1000)
    yt.expect(stdout=flat({"id": "A" * 11}))
    yt.expect(stdout=flat())
    assert fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=2000)[2] == 0 and yrow(conn, "B" * 11, "yt_removed_at") == (None,)


def test_a_scan_gives_ids_and_plain_titles(arch, capsys):
    root, cfg, conn, yt = arch
    yt.expect(stdout=flat({"id": "../../../etc", "title": "x"}, {"id": 12345678901, "title": "x"}, {"id": "A" * 11 + "\n", "title": "x"},
                          {"id": "A" * 11, "title": "a\nyoutube_id = \"B\" \x1b]0;x\x07", "duration": 10 ** 400, "channel": ["x"]}))
    assert fetch.discover(conn, cfg, ytdlp=str(yt.bin), now=1000)[:2] == (1, 1)
    assert conn.execute("SELECT youtube_id, title, duration, channel_name FROM videos").fetchall() == [("A" * 11, "a youtube_id = \"B\" ]0;x", None, None)]
    assert "is no id of a video" in capsys.readouterr().err


def test_a_program_without_an_end_is_ended(tmp_path):
    slow = tmp_path / "slow"
    slow.write_text("#!/bin/sh\nexec sleep 60\n")
    slow.chmod(0o755)
    code, _, err = fetch.run_ytdlp([], str(slow), timeout=0.2)
    assert code == 1 and "no end after" in err
