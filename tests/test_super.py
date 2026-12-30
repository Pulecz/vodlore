"""Supercut (M4, DB store): merge/_srt_ts/EDL/FCPXML primitives, DB clip
collection (filters, ordering, resolution, guard), and real-ffmpeg smokes of
build() and the fetch fallback."""

import argparse
import json
import subprocess
import xml.etree.ElementTree as ET

import pytest

from vodlore import fetch, supercut
from vodlore.subs import _srt_ts
from vodlore.supercut import cmd_super, file_name, has_video, merge, probe_media, with_room, write_fcpxml, write_mpv_edl

from tests.helpers import A, B, C, make_clip, requires_ffmpeg, seed_archive


# ---- pure logic -------------------------------------------------------------
def test_merge_overlap():
    assert merge([(0, 2), (1, 3), (5, 6)]) == [(0, 3), (5, 6)]


def test_merge_sorts():
    assert merge([(5, 6), (0, 1)]) == [(0, 1), (5, 6)]


def test_srt_ts():
    assert _srt_ts(0) == "00:00:00,000"
    assert _srt_ts(65.5) == "00:01:05,500"
    assert _srt_ts(3661.25) == "01:01:01,250"


# ---- DB clip collection -----------------------------------------------------
# seed_archive(collection=True): A "hello world"@1s + "hello again"@10s
# (2024-03-01), B "bear world"@2s (2024-03-05), C "old bear"@3s (2023-06-01);
# trip1 = A (day 1) + C (day 2). No local_path anywhere until a test sets one.

@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch", collection=True)
    cfg.sleep_max = 0.0  # no pacing naps in tests
    yield root, cfg, conn
    conn.close()


def ns(**kw):
    base = dict(query="bear", list=None, collection=None, year=None, date=None,
                pre=0.5, post=0.5, gap=0.0, captions=False,
                order="chrono", order_ids=None, order_file=None,
                local_only=False, yes=False, out=None, demo=False, keep=False)
    base.update(kw)
    return argparse.Namespace(**base)


def set_local(conn, yid, path):
    conn.execute("UPDATE videos SET local_path=? WHERE youtube_id=?", (str(path), yid))
    conn.commit()


def demo_ids(capsys):
    return [ln.split()[0] for ln in capsys.readouterr().out.splitlines() if ln.strip()]


def test_demo_lists_matches_chrono_with_links(arch, capsys):
    root, cfg, conn = arch
    cmd_super(conn, cfg, root, ns(demo=True))
    out = capsys.readouterr().out
    lines = [ln for ln in out.splitlines() if ln.strip()]
    assert [ln.split()[0] for ln in lines] == [C, B]  # chrono: 2023 before 2024
    assert f"https://youtu.be/{B}?t=1" in out  # padded start 1.5s -> t=1
    assert "bear" in out  # demo prints the spoken context


def test_year_and_date_filters(arch, capsys):
    root, cfg, conn = arch
    cmd_super(conn, cfg, root, ns(year=2024, demo=True))
    assert demo_ids(capsys) == [B]
    cmd_super(conn, cfg, root, ns(date="2023-01-01..2023-12-31", demo=True))
    assert demo_ids(capsys) == [C]


def test_collection_filter_day_order(arch, capsys):
    root, cfg, conn = arch
    # hello|bear matches A+B+C; trip1 keeps A (day 1) + C (day 2), in day order
    cmd_super(conn, cfg, root, ns(query="hello|bear", collection="trip1", demo=True))
    ids = demo_ids(capsys)
    assert ids == [A, A, C]  # A has two 'hello' clips, then C; B excluded


def test_collection_unknown_slug_exits(arch):
    root, cfg, conn = arch
    with pytest.raises(SystemExit, match="no collection"):
        cmd_super(conn, cfg, root, ns(collection="nope", demo=True))


def test_order_ids_strict_and_warns(arch, capsys):
    root, cfg, conn = arch
    cmd_super(conn, cfg, root, ns(order_ids=f"{B},NOPE,{C}", demo=True))
    captured = capsys.readouterr()
    ids = [ln.split()[0] for ln in captured.out.splitlines() if ln.strip()]
    assert ids == [B, C]  # listed order beats chrono; NOPE skipped
    assert "NOPE" in captured.err


def test_order_reverse(arch, capsys):
    root, cfg, conn = arch
    cmd_super(conn, cfg, root, ns(order="reverse", demo=True))
    assert demo_ids(capsys) == [B, C]


def test_order_ids_and_file_conflict(arch, tmp_path):
    root, cfg, conn = arch
    f = tmp_path / "order.txt"
    f.write_text(f"{B}\n")
    with pytest.raises(SystemExit, match="only one of"):
        cmd_super(conn, cfg, root, ns(order_ids=B, order_file=str(f), demo=True))


def cut(conn, yid, *spans, held=None, off=0):
    import json
    conn.execute("UPDATE videos SET cuts=?, held=?, off_site=? WHERE youtube_id=?",
                 (json.dumps(list(spans)) if spans else None, held and json.dumps({"rev": "x", "spans": held}), off, yid))
    conn.commit()


def test_what_is_taken_out_is_in_no_video(arch, capsys):
    root, cfg, conn = arch

    def ends():
        return [round(b, 1) for r in supercut._matches(conn, root, ns(query="hello", post=3.0)) if r[0] == A for _, b, _ in r[-1]]
    first = ends()[0]                                        # a word, 0.4 s, and the three seconds after it
    s = int(first) - 1
    cut(conn, A, [s, s + 60])
    assert ends() == [s] and s < first, "the room after the word ends where the cut begins"
    cut(conn, A, held=[[s, s + 60]])
    assert ends() == [s], "a minute that waits is no different"
    cut(conn, A, off=1)
    capsys.readouterr()
    assert not ends() and "1 video(s) with matches are not on the site" in capsys.readouterr().err


def test_two_words_that_a_cut_brought_together_are_no_phrase(arch):
    from vodlore import tokens
    root, _, conn = arch
    words = [(1, "eat"), (2, "green"), (300, "apples"), (400, "green"), (401, "apples")]
    conn.execute("UPDATE tokens SET blob=? WHERE video_id=1", (tokens.encode(words),))
    conn.execute("UPDATE videos SET subs_sha1=NULL")
    cut(conn, A, [10, 290])
    conn.execute("INSERT OR IGNORE INTO words (word, slug) VALUES (\"green\", \"green-x\"), (\"apples\", \"apples-x\")")
    conn.execute("INSERT INTO postings SELECT id, 1, 2 FROM words WHERE word IN (\"green\", \"apples\")")
    conn.commit()
    (row,) = supercut._matches(conn, root, ns(query="green apples"))
    assert [(a, round(b, 1)) for a, b, _ in row[-1]] == [(399.5, 401.9)]


def test_no_out_without_demo_exits(arch):
    root, cfg, conn = arch
    with pytest.raises(SystemExit, match="-o OUT"):
        cmd_super(conn, cfg, root, ns())


def test_no_matches_exits(arch):
    root, cfg, conn = arch
    with pytest.raises(SystemExit, match="no matches"):
        cmd_super(conn, cfg, root, ns(query="zebra", demo=True))


def test_removed_video_skipped_without_network(arch, tmp_path, capsys, monkeypatch):
    root, cfg, conn = arch
    conn.execute("UPDATE videos SET yt_removed_at=1 WHERE youtube_id=?", (B,))
    conn.commit()
    monkeypatch.setattr(fetch, "fetch_clip",
                        lambda *a, **kw: pytest.fail("network call for a removed video"))
    with pytest.raises(SystemExit, match="no clips could be resolved"):
        cmd_super(conn, cfg, root, ns(year=2024, out=str(tmp_path / "cut.mp4")))
    assert "removed from YouTube" in capsys.readouterr().err


def test_local_only_skips_fetchable(arch, tmp_path, capsys):
    root, cfg, conn = arch
    with pytest.raises(SystemExit, match="no clips could be resolved"):
        cmd_super(conn, cfg, root,
                  ns(local_only=True, out=str(tmp_path / "cut.mp4")))
    assert "no local VOD" in capsys.readouterr().err


def test_missing_local_path_falls_back_to_fetch(arch, tmp_path, capsys, monkeypatch):
    root, cfg, conn = arch
    set_local(conn, B, tmp_path / "gone.mp4")  # points nowhere
    calls = []
    monkeypatch.setattr(fetch, "fetch_clip",
                        lambda cfg_, root_, yid, a, b, **kw: calls.append(yid) or (_ for _ in ()).throw(
                            fetch.ClipUnavailable("stub")))
    with pytest.raises(SystemExit):
        cmd_super(conn, cfg, root, ns(year=2024, out=str(tmp_path / "cut.mp4")))
    assert calls == [B]
    assert "missing on disk" in capsys.readouterr().err


def test_guard_prompts_and_aborts(arch, tmp_path, monkeypatch):
    root, cfg, conn = arch
    monkeypatch.setattr(supercut, "FETCH_PROMPT_AT", 0)
    monkeypatch.setattr("builtins.input", lambda *a: "n")
    with pytest.raises(SystemExit, match="aborted"):
        cmd_super(conn, cfg, root, ns(out=str(tmp_path / "cut.mp4")))


def test_guard_yes_skips_prompt(arch, tmp_path, monkeypatch):
    root, cfg, conn = arch
    monkeypatch.setattr(supercut, "FETCH_PROMPT_AT", 0)
    monkeypatch.setattr("builtins.input",
                        lambda *a: pytest.fail("--yes must skip the prompt"))
    monkeypatch.setattr(fetch, "fetch_clip",
                        lambda *a, **kw: (_ for _ in ()).throw(fetch.ClipUnavailable("stub")))
    with pytest.raises(SystemExit, match="no clips could be resolved"):
        cmd_super(conn, cfg, root, ns(yes=True, out=str(tmp_path / "cut.mp4")))


def test_stale_blob_warns(arch, capsys):
    root, cfg, conn = arch
    p = root / "data" / "subs" / f"{A}.en.srt"
    p.write_text(p.read_text() + "\n3\n00:01:00,000 --> 00:01:01,000\nedited\n")
    cmd_super(conn, cfg, root, ns(query="hello", demo=True))
    assert "changed since last index" in capsys.readouterr().err


def test_unindexed_videos_warn(arch, capsys):
    root, cfg, conn = arch
    conn.execute("INSERT INTO videos (youtube_id, subs_status, index_dirty) "
                 "VALUES ('D'||substr(?,1,10), 'fetched', 1)", (A,))
    conn.commit()
    cmd_super(conn, cfg, root, ns(demo=True))
    assert "not indexed yet" in capsys.readouterr().err


# ---- ffmpeg smokes ----------------------------------------------------------
@requires_ffmpeg
def test_bake_from_local_vod_with_captions(arch, tmp_path):
    root, cfg, conn = arch
    set_local(conn, B, make_clip(tmp_path / "b.mp4", dur=5))
    out = tmp_path / "cut.mp4"
    cmd_super(conn, cfg, root, ns(year=2024, captions=True, out=str(out)))
    assert out.exists()
    types = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name",
         "-of", "csv=p=0", str(out)],
        capture_output=True, text=True, check=True).stdout
    assert "h264,video" in types and "aac,audio" in types
    assert "mov_text,subtitle" in types  # --captions -> soft track


@requires_ffmpeg
def test_bake_without_captions_has_no_subtitle_stream(arch, tmp_path):
    root, cfg, conn = arch
    set_local(conn, B, make_clip(tmp_path / "b.mp4", dur=5))
    out = tmp_path / "cut.mp4"
    cmd_super(conn, cfg, root, ns(year=2024, out=str(out)))
    types = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
         "-of", "csv=p=0", str(out)],
        capture_output=True, text=True, check=True).stdout
    assert "video" in types and "subtitle" not in types


@requires_ffmpeg
def test_fetch_fallback_bakes_and_uses_cache(arch, tmp_path, monkeypatch):
    root, cfg, conn = arch
    calls = []

    def fake_fetch(cfg_, root_, yid, a, b, **kw):
        calls.append((yid, a, b))
        return make_clip(root_ / "data" / "clips" / f"{yid}_{a}-{b}.mp4", dur=b - a)

    monkeypatch.setattr(fetch, "fetch_clip", fake_fetch)
    out = tmp_path / "cut.mp4"
    cmd_super(conn, cfg, root, ns(out=str(out)))
    assert out.exists()
    # padded bear ranges: B (1.5, 2.9) -> window (0, 4); C (2.5, 3.9) -> (1, 5)
    assert set(calls) == {(B, 0, 4), (C, 1, 5)}
    # second run: everything cached -> zero fetch calls, still bakes
    calls.clear()
    out2 = tmp_path / "cut2.mp4"
    cmd_super(conn, cfg, root, ns(out=str(out2)))
    assert out2.exists() and calls == []


def test_refused_clips_render_nothing_and_keep_the_rest(arch, tmp_path, monkeypatch):
    """One policy with the caption fetch (D3): a refusal is counted, not a halt; a
    run with a refused clip renders nothing, and the clips it did fetch stay cached."""
    root, cfg, conn = arch
    cfg.halt_after_consecutive_rate_limits = 2
    got = []

    def fake_fetch(cfg_, root_, yid, a, b, **kw):
        if yid == B:
            raise fetch.ClipRefused(f"{yid} [{a}-{b}s]: refused by YouTube")
        got.append(yid)
        return root_ / "data" / "clips" / f"{yid}_{a}-{b}.mp4"

    monkeypatch.setattr(fetch, "fetch_clip", fake_fetch)
    out = tmp_path / "cut.mp4"
    with pytest.raises(SystemExit, match="1 clip.s. refused .* nothing rendered"):
        cmd_super(conn, cfg, root, ns(out=str(out)))
    assert got == [C] and not out.exists()       # the run went on past the refusal


def test_refusals_in_a_row_halt_at_the_ceiling(arch, tmp_path, monkeypatch):
    root, cfg, conn = arch
    cfg.halt_after_consecutive_rate_limits = 2

    def refuse(cfg_, root_, yid, a, b, **kw):
        raise fetch.ClipRefused(f"{yid}: refused")

    monkeypatch.setattr(fetch, "fetch_clip", refuse)
    with pytest.raises(fetch.RateLimitHalt, match="2 consecutive"):
        cmd_super(conn, cfg, root, ns(out=str(tmp_path / "cut.mp4")))


@requires_ffmpeg
def test_a_short_fetched_clip_is_rejected_and_fetched_again(arch, tmp_path, monkeypatch,
                                                           capsys):
    """T-005: a clip 2 s shorter than its window would cut the wrong words."""
    root, cfg, conn = arch
    calls = []

    def fake_fetch(cfg_, root_, yid, a, b, **kw):
        calls.append(yid)
        short = 2 if yid == B else 0
        return make_clip(root_ / "data" / "clips" / f"{yid}_{a}-{b}.mp4", dur=b - a - short)

    monkeypatch.setattr(fetch, "fetch_clip", fake_fetch)
    out = tmp_path / "cut.mp4"
    cmd_super(conn, cfg, root, ns(out=str(out)))
    err = capsys.readouterr().err
    assert f"{B}_0-4.mp4 is 2.00 s long where its window 0-4 is 4 s" in err
    assert out.exists()                                    # C alone still bakes
    assert (root / "data" / "clips" / f"{B}_0-4.mp4.rejected").exists()
    assert fetch.clip_path(root, B, 0, 4) is None          # forgotten by the cache
    calls.clear()
    cmd_super(conn, cfg, root, ns(out=str(tmp_path / "cut2.mp4")))
    assert calls == [B]                                    # fetched again, C cached


@requires_ffmpeg
def test_audio_only_local_vod_skipped(arch, tmp_path, capsys):
    root, cfg, conn = arch
    ao = tmp_path / "b.m4a"
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                    "-t", "3", "-c:a", "aac", str(ao)],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    set_local(conn, B, ao)
    with pytest.raises(SystemExit, match="no clips could be resolved"):
        cmd_super(conn, cfg, root, ns(year=2024, out=str(tmp_path / "cut.mp4")))
    assert "no video stream" in capsys.readouterr().err


@requires_ffmpeg
def test_has_video_true_false(tmp_path):
    make_clip(tmp_path / "av.mp4", dur=1)
    ao = tmp_path / "ao.m4a"
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                    "-t", "1", "-c:a", "aac", str(ao)],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    assert has_video(tmp_path / "av.mp4") is True
    assert has_video(ao) is False  # audio-only -> the guard trips


@requires_ffmpeg
def test_edl_output_references_local_vod(arch, tmp_path, capsys):
    root, cfg, conn = arch
    vod = make_clip(tmp_path / "b.mp4", dur=5)
    set_local(conn, B, vod)
    out = tmp_path / "cut.edl"
    # C has no local file -> skipped (edl never fetches); B lands in the EDL
    cmd_super(conn, cfg, root, ns(out=str(out)))
    err = capsys.readouterr().err
    assert "references original VODs" in err and f"{C}: no local VOD" in err
    lines = out.read_text().splitlines()
    assert lines[0] == "# mpv EDL v0"
    assert str(vod.resolve()) in lines[1] and ",1.500," in lines[1]  # VOD-absolute start


# ---- review/export writers (pure) -------------------------------------------
def test_write_mpv_edl(tmp_path):
    clips = [("s1", tmp_path / "a.mp4", 1.0, 3.5, "hi"), ("s2", tmp_path / "b.mp4", 0.0, 2.0, "")]
    out = tmp_path / "cut.edl"
    write_mpv_edl(clips, out)
    lines = out.read_text().splitlines()
    assert lines[0] == "# mpv EDL v0"
    p = str((tmp_path / "a.mp4").resolve())
    assert lines[1] == f"%{len(p.encode())}%{p},1.000,2.500"  # path,start,LENGTH(=ce-cs)
    assert len(lines) == 3


def test_write_fcpxml_structure(tmp_path):
    # fake paths -> probe_wh_fps fails -> 30fps/1920x1080 fallback; same source twice -> one <file>
    clips = [("s1", tmp_path / "a.mp4", 1.0, 3.0, "one"),
             ("s1", tmp_path / "a.mp4", 5.0, 6.0, "two"),
             ("s2", tmp_path / "b.mp4", 0.0, 2.0, "three")]
    out = tmp_path / "cut.xml"
    write_fcpxml(clips, out)
    root = ET.parse(out).getroot()
    assert root.tag == "xmeml" and root.get("version") == "5"
    items = root.findall("./sequence/media/video/track/clipitem")
    assert len(items) == 3
    starts = [int(ci.findtext("start")) for ci in items]
    assert starts == sorted(starts) and starts[0] == 0  # monotonic timeline
    defined = [f for f in root.findall(".//file") if f.find("pathurl") is not None]
    assert len(defined) == 2  # one <file> per unique source, referenced thereafter


def timeline(path):
    """[(name, start, end, in, out, file, linked)] of each track of a timeline: the picture first, then the sound."""
    root = ET.parse(path).getroot()
    files = {f.get("id"): f.findtext("pathurl") for f in root.iter("file") if f.find("pathurl") is not None}
    return [[(c.findtext("name"), *(int(c.findtext(x)) for x in ("start", "end", "in", "out")), files[c.find("file").get("id")], [x.findtext("linkclipref") for x in c.findall("link")])
             for c in track.findall("clipitem")] for track in root.findall("./sequence/media/*/track")]


def a_list(path, *moments):
    path.write_text(json.dumps({"file": "list", "version": 1, "name": "Mine", "moments": [
        {"video": yid, "t": t, "seconds": n, "title": title} for yid, t, n, title in moments]}), encoding="utf-8")
    return str(path)


@requires_ffmpeg
def test_a_list_becomes_a_timeline_of_files_with_room_to_cut(arch, tmp_path, monkeypatch, capsys):
    """D-210: nothing of the streams is on the disk. Each moment is loaded with five seconds more on both sides."""
    root, cfg, conn = arch
    calls = []

    def fake_fetch(cfg_, root_, yid, a, b, **kw):
        calls.append((yid, a, b))
        return make_clip(root_ / "data" / "clips" / f"{yid}_{a}-{b}.mp4", dur=b - a)

    monkeypatch.setattr(fetch, "fetch_clip", fake_fetch)
    wanted = a_list(tmp_path / "mine.json", (A, "0:00:20", 6, "Soup: hot / cold?"), (B, "0:00:02", 4, ""), (A, "0:00:22", 5, "Again"))
    out = tmp_path / "mine.xml"
    cmd_super(conn, cfg, root, ns(query=None, list=wanted, out=str(out), pre=None, post=None))
    assert calls == [(A, 14, 32), (B, 0, 12), (A, 16, 33)]
    folder = tmp_path / "mine clips"
    assert sorted(f.name for f in folder.iterdir()) == ["01 Soup hot cold.mp4", f"02 {B} 00.00.02.mp4", "03 Again.mp4"]
    assert str(folder) in capsys.readouterr().err
    picture, *sound = timeline(out)
    width, height, fps, seconds, channels = probe_media(folder / "01 Soup hot cold.mp4")
    assert abs(seconds - 16) < 0.2 and channels == len(sound) == 2, "six seconds, and five before and after them"
    assert [(name, round((b - a) / fps), round(i / fps), round(o / fps)) for name, a, b, i, o, _, _ in picture] == [
        ("Soup: hot / cold?", 6, 5, 11), (B, 4, 2, 6), ("Again", 5, 5, 10)], "the second one begins two seconds into its stream"
    assert [c[1] for c in picture] == [0, picture[0][2], picture[1][2]], "one after another, without a gap"
    for track in sound:
        assert [c[:6] for c in track] == [c[:6] for c in picture], "the sound lies under its picture"
    assert picture[1][6] == sound[0][1][6] == sound[1][1][6] == ["clip2", "clip2a1", "clip2a2"], "and moves with it"
    assert picture[0][5] == (folder / "01 Soup hot cold.mp4").as_uri()
    calls.clear()
    cmd_super(conn, cfg, root, ns(query=None, list=wanted, out=str(tmp_path / "again.xml"), pre=None, post=None))
    assert calls == [] and len(list((tmp_path / "again clips").iterdir())) == 3, "what is loaded is not loaded twice"


@requires_ffmpeg
def test_the_room_around_a_moment_shows_no_minute_that_is_hidden(arch, tmp_path, monkeypatch):
    root, cfg, conn = arch
    conn.execute("UPDATE videos SET cuts='[[10, 18]]', held='{\"spans\": [[28, 90]]}' WHERE youtube_id=?", (A,))
    conn.commit()
    monkeypatch.setattr(fetch, "fetch_clip", lambda c, r, yid, a, b, **kw: make_clip(r / "data" / "clips" / f"{yid}_{a}-{b}.mp4", dur=b - a))
    cmd_super(conn, cfg, root, ns(query=None, list=a_list(tmp_path / "l.json", (A, "0:00:20", 6, "Soup")), out=str(tmp_path / "l.xml")))
    assert abs(probe_media(tmp_path / "l clips" / "01 Soup.mp4")[3] - 10) < 0.2, "from 18 to 28, though whole seconds around it are loaded"


def test_room_ends_with_the_stream_and_at_what_is_hidden():
    assert with_room(20, 26, 100, []) == (15, 31)
    assert with_room(2, 6, 9, []) == (0, 9)
    assert with_room(2, 6, None, []) == (0, 11)
    assert with_room(20, 26, 100, [[0, 17], [29, 40]]) == (17, 29)
    assert with_room(20, 26, 100, [[0, 20], [26, 40]]) == (20, 26)


def test_a_file_name_that_every_system_takes():
    assert file_name(7, 'a/b\\c: "x" <y>|?*  50% z...') == "07 a b c x y 50 z.mp4"
    assert file_name(1, "..") == "01.mp4" and len(file_name(1, "x" * 300)) == 67
    assert file_name(12, "\u202egpj.exe") == "12 gpj.exe.mp4", "a sign that turns the letters around is none to see"


def test_a_rate_that_is_no_whole_number(tmp_path, monkeypatch):
    """29.97 pictures a second: an hour into a stream, counting 30 would be 3.6 seconds off."""
    monkeypatch.setattr(supercut, "probe_media", lambda path: (1280, 720, 30000 / 1001, 7200.0, 2))
    write_fcpxml([("s", tmp_path / "a.mp4", 3600.0, 3610.0, "one")], tmp_path / "cut.xml")
    root = ET.parse(tmp_path / "cut.xml").getroot()
    assert {(r.findtext("timebase"), r.findtext("ntsc")) for r in root.iter("rate")} == {("30", "TRUE")}
    clip = root.find(".//clipitem")
    assert (clip.findtext("in"), clip.findtext("out"), clip.findtext("end"), clip.findtext("duration")) == ("107892", "108192", "300", "215784")


def test_a_silent_source_has_no_sound_in_the_timeline(tmp_path, monkeypatch):
    monkeypatch.setattr(supercut, "probe_media", lambda path: (1280, 720, 30.0, 60.0, {"a.mp4": 2, "b.mp4": 0, "c.mp4": 1}[path.name]))
    write_fcpxml([(n, tmp_path / f"{n}.mp4", 1.0, 3.0, "") for n in "abc"], tmp_path / "cut.xml")
    picture, left, right = timeline(tmp_path / "cut.xml")
    assert ([c[0] for c in picture], [c[0] for c in left], [c[0] for c in right]) == (["a", "b", "c"], ["a", "c"], ["a"])
    links = [[(x.findtext("linkclipref"), x.findtext("clipindex")) for x in c.findall("link")] for c in ET.parse(tmp_path / "cut.xml").getroot().findall("./sequence/media/video/track/clipitem")]
    assert links == [[("clip1", "1"), ("clip1a1", "1"), ("clip1a2", "1")], [], [("clip3", "3"), ("clip3a1", "2")]]
