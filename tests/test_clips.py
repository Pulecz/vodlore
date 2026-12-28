"""clips.py - own clips of chosen moments: what is made, what the site may show (T-043, D-082,
D-100)."""

import json
import subprocess

import pytest

from tests.helpers import A, B, C, make_clip, requires_ffmpeg, seed_archive
from tests.test_takeout import settle, write
from vodlore import archive, cli, clips, db, export, fetch, moments

pytestmark = requires_ffmpeg


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    cfg.site, cfg.clips_on_page = {"place_delay_days": 0}, True
    vod = make_clip(tmp_path / "vod.mp4", dur=8, size="320x180")
    conn.execute("UPDATE videos SET local_path=? WHERE youtube_id=?", (str(vod), A))
    moments.add(conn, root, [(f"https://youtu.be/{A}?t=3", "Fish market")], clip=2)
    yield root, cfg, conn
    conn.close()


def streams(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_name,pix_fmt,height",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def on_site(root):
    return sorted(p.name for p in (root / "site/data/clips").glob("*")) if (root / "site/data/clips").exists() else []


def listed(root):
    return json.loads((root / "site/data/moments.json").read_text())


def test_a_clip_plays_in_every_browser_and_comes_with_a_picture(arch):
    root, cfg, conn = arch
    assert clips.make(conn, cfg, root) == 0
    clip = root / clips.DIR / f"{A}_3_2.mp4"
    got = streams(clip)
    assert abs(float(got["format"]["duration"]) - 2) < 0.1
    assert [(s["codec_name"], s.get("pix_fmt"), s.get("height")) for s in got["streams"]] == [
        ("h264", "yuv420p", 180), ("aac", None, None)], "a small picture is not blown up"
    raw = clip.read_bytes()
    assert raw.index(b"moov") < raw.index(b"mdat"), "the index stands at the front"
    assert (root / clips.DIR / f"{A}_3_2.jpg").read_bytes()[:2] == b"\xff\xd8"
    before = clip.stat().st_mtime_ns
    clips.make(conn, cfg, root)
    assert clip.stat().st_mtime_ns == before, "made once"
    assert not list((root / clips.DIR).glob("*.part*"))


def test_a_clip_is_on_the_site_only_while_it_may_be(arch):
    root, cfg, conn = arch
    clips.make(conn, cfg, root)
    both = [f"{A}_3_2.jpg", f"{A}_3_2.mp4"]
    cfg.clips_on_page = False
    export.export(conn, cfg, root)
    assert on_site(root) == [] and "clip" not in listed(root)[0], "off by default"
    cfg.clips_on_page = True
    assert export.diary_pending(conn, root / "site", None, cfg)
    export.export(conn, cfg, root)
    assert on_site(root) == both
    assert (listed(root)[0]["clip"], listed(root)[0]["len"]) == (f"{A}_3_2", 2)
    assert export.export(conn, cfg, root, dry=True) == []

    write(root, f'[videos.{A}]\ncut = ["0:00:04-0:01:00"]\n')               # one second of it
    settle(conn, cfg, root)
    assert on_site(root) == [] and listed(root)[0]["title"] == "Fish market"
    write(root, "")
    settle(conn, cfg, root)
    assert on_site(root) == both

    cfg.site["keep_removed"] = True                       # the text may stay, the picture never
    conn.execute("UPDATE videos SET yt_removed_at=5 WHERE id=1")
    db.apply_visibility(conn, cfg)
    export.export(conn, cfg, root)
    assert on_site(root) == [] and listed(root)[0]["title"] == "Fish market"
    assert (root / clips.DIR / both[1]).exists(), "the archive keeps it"


def test_without_a_local_video_the_range_is_fetched(arch, tmp_path, monkeypatch, capsys):
    root, cfg, conn = arch
    moments.add(conn, root, [(f"https://youtu.be/{B}?t=70", "far away"), (f"https://youtu.be/{C}?t=9", "short")], clip=3)
    asked = []

    def fake(cfg_, root_, yid, a, b, ytdlp=None):
        asked.append((yid, a, b))
        return make_clip(root / "data/clips" / f"{yid}_{a}-{b}.mp4", dur=3 if yid == B else 1)
    monkeypatch.setattr(fetch, "fetch_clip", fake)
    assert clips.make(conn, cfg, root) == 1
    assert asked == [(B, 70, 73), (C, 9, 12)]
    assert "is 1.0" in capsys.readouterr().out, "a clip that misses its seconds is refused"
    assert abs(float(streams(root / clips.DIR / f"{B}_70_3.mp4")["format"]["duration"]) - 3) < 0.1
    assert not (root / clips.DIR / f"{C}_9_3.mp4").exists()
    assert (root / "data/clips" / f"{C}_9-12.mp4.rejected").exists()


def test_the_first_refusal_stops(arch, monkeypatch):
    root, cfg, conn = arch
    moments.add(conn, root, [(f"https://youtu.be/{B}?t=70", "x"), (f"https://youtu.be/{C}?t=9", "y")], clip=3)
    asked = []

    def refuse(*a, **k):
        asked.append(a)
        raise fetch.ClipRefused("refused by YouTube")
    monkeypatch.setattr(fetch, "fetch_clip", refuse)
    with pytest.raises(SystemExit, match="refused by YouTube; stopped, 1 made"):
        clips.make(conn, cfg, root)
    assert len(asked) == 1


def test_the_command_and_the_setting(arch, capsys):
    root, cfg, conn = arch
    cli.main(["-C", str(root), "clips", "--dry-run"])
    said = capsys.readouterr().out
    assert "1 to make; the site shows none until [clips] on_page = true" in said and "Fish market" in said
    assert not (root / clips.DIR).exists() or not list((root / clips.DIR).iterdir())
    toml = root / "vodlore.toml"
    toml.write_text(toml.read_text().replace("# on_page = true ", "on_page = true "))
    assert archive.load_config(toml).clips_on_page is True
    toml.write_text(toml.read_text().replace("on_page = true ", 'on_page = "yes" '))
    with pytest.raises(SystemExit, match="on_page is true or false"):
        archive.load_config(toml)
