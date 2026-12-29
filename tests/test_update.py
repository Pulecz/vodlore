"""`vodlore update` - the cron loop: full chain, skip-when-clean, halt honesty."""

import json
import os

import pytest

from tests.helpers import FakeYtdlp
from vodlore import archive, cli, pictures

NOW = 1_700_000_000
CONFIG = """\
[channel]
urls = ["https://example.test/@s/streams"]

[ytdlp]
sleep_max = 0.0
halt_after_consecutive_rate_limits = 2
"""


@pytest.fixture
def env(tmp_path, monkeypatch):
    yt = FakeYtdlp(tmp_path)
    monkeypatch.setenv("PATH", str(yt.bin.parent) + os.pathsep + os.environ["PATH"])
    root = tmp_path / "arch"
    cli.main(["init", str(root), "--no-fts"])
    (root / "vodlore.toml").write_text(CONFIG)
    return root, yt


def flat(*ids):
    return "".join(json.dumps({"id": i, "title": f"t-{i[:2]}"}) + "\n" for i in ids)


def expect_video(yt, root, yid, text="hello world"):
    srt = f"1\n00:00:01,000 --> 00:00:02,000\n{text}\n"
    yt.expect(files={
        root / "data" / "info" / f"{yid}.info.json": json.dumps(
            {"id": yid, "title": f"t-{yid[:2]}", "release_timestamp": NOW}),
        root / "data" / "subs" / f"{yid}.en.srt": srt})


def test_update_full_chain_then_skip(env, capsys):
    root, yt = env
    yt.expect(stdout=flat("A" * 11))     # discover
    expect_video(yt, root, "A" * 11)     # fetch
    cli.main(["-C", str(root), "update"])
    out = capsys.readouterr().out
    assert "export:" in out and "file(s) written" in out
    assert json.loads((root / "site" / "data" / "videos.json").read_text())

    yt.expect(stdout=flat("A" * 11))     # tick 2: channel unchanged
    cli.main(["-C", str(root), "update"])
    assert "export skipped" in capsys.readouterr().out
    assert not archive.Lock(root).busy()


@pytest.mark.parametrize("curl", [True, False])
def test_update_gets_pictures_within_its_limit_and_exports_without_them(env, capsys, monkeypatch, curl):
    root, yt = env
    asked = []
    monkeypatch.setattr(pictures, "get", lambda url, tmp, most: asked.append(url.split("/")[-2]) or 429)
    monkeypatch.setattr(pictures, "URL", "https://i.ytimg.com/vi/{}/{}.jpg")
    if not curl:
        which = pictures.shutil.which
        monkeypatch.setattr(pictures.shutil, "which", lambda name: None if name == "curl" else which(name))
    monkeypatch.setattr(pictures, "wanted", lambda conn, root: ["A" * 11, "B" * 11])
    limits = []
    fetch = pictures.fetch
    monkeypatch.setattr(pictures, "fetch", lambda conn, root, limit=None, dry=False, waiting=(): limits.append(limit) or fetch(conn, root, limit))
    yt.expect(stdout=flat("A" * 11, "B" * 11))
    expect_video(yt, root, "A" * 11)
    cli.main(["-C", str(root), "update", "--limit", "1"])
    said = capsys.readouterr()
    assert asked == (["A" * 11] if curl else []) and limits == [1]
    assert ("YouTube refuses" if curl else "not installed: curl") in said.out + said.err
    assert (root / "site/data/videos.json").exists(), "the site is built all the same"


def test_update_exports_a_geo_only_edit(env, capsys):
    """A route edit marks no video dirty, and this trip has no videos at all;
    `update` still has to export it (geo.export_pending)."""
    root, yt = env
    (root / "vodlore.toml").write_text(CONFIG + "[site]\nplace_delay_days = 0\n")
    (root / "data" / "collections").mkdir(parents=True, exist_ok=True)
    (root / "data" / "collections" / "loop.toml").write_text('title = "Loop"\nkind = "trip"\n')
    gpx = root / "data" / "geo" / "loop" / "r.gpx"
    gpx.parent.mkdir(parents=True)
    line = ('<gpx><trk><name>Day {d}</name><trkseg><trkpt lat="48.0" lon="16.0"></trkpt>'
            '<trkpt lat="48.1" lon="16.1"></trkpt></trkseg></trk></gpx>')
    gpx.write_text(line.format(d=1))
    yt.expect(stdout=flat())
    cli.main(["-C", str(root), "update"])
    assert "file(s) written" in capsys.readouterr().out
    routes = root / "site" / "data" / "geo" / "loop" / "routes.geojson"
    assert json.loads(routes.read_text())["features"][0]["properties"]["day"] == 1

    yt.expect(stdout=flat())
    cli.main(["-C", str(root), "update"])
    assert "export skipped" in capsys.readouterr().out

    gpx.write_text(line.format(d=2))
    yt.expect(stdout=flat())
    cli.main(["-C", str(root), "update"])
    assert "file(s) written" in capsys.readouterr().out
    assert json.loads(routes.read_text())["features"][0]["properties"]["day"] == 2


def test_update_ends_with_an_error_while_streams_are_in_doubt(env, capsys):
    """A timer shows a warning to nobody. All the rest is done first."""
    root, yt = env
    ids = [c * 11 for c in "ABCDEFGHJK"]
    yt.expect(stdout=flat(*ids))
    for y in ids:
        expect_video(yt, root, y)
    cli.main(["-C", str(root), "update"])
    yt.expect(stdout=flat(*ids[:3], "Z" * 11))
    expect_video(yt, root, "Z" * 11, text="bear spray")
    with pytest.raises(SystemExit, match="everything else is done. 7 video"):
        cli.main(["-C", str(root), "update"])
    assert len(json.loads((root / "site/data/videos.json").read_text())) == 11 and not archive.Lock(root).busy()
    yt.expect(stdout=flat(*ids, "Z" * 11))
    cli.main(["-C", str(root), "update"])


def test_update_halt_exits_nonzero_lock_released(env, capsys):
    root, yt = env
    yt.expect(stdout=flat("A" * 11, "B" * 11))
    yt.expect(stderr="ERROR: HTTP Error 429", code=1)
    yt.expect(stderr="ERROR: HTTP Error 429", code=1)   # 2nd consecutive -> halt
    with pytest.raises(SystemExit, match="halting"):
        cli.main(["-C", str(root), "update"])
    assert not archive.Lock(root).busy()      # lock never left behind

    # next tick resumes: discover again, both videos still pending -> fetched
    yt.expect(stdout=flat("A" * 11, "B" * 11))
    expect_video(yt, root, "A" * 11)
    expect_video(yt, root, "B" * 11, text="bear spray")
    cli.main(["-C", str(root), "update"])
    videos = json.loads((root / "site" / "data" / "videos.json").read_text())
    assert len(videos) == 2
