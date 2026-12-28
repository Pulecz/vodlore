"""scripts/team_page.py (T-088): every number comes from the archive, and nothing is promised that is switched off."""

import html
import re
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

from tests.helpers import seed_archive
from vodlore import export

SCRIPT = Path(__file__).resolve().parent.parent / "scripts/team_page.py"


def run(root, *args):
    return subprocess.run([sys.executable, "-I", str(SCRIPT), str(root), "--no-pictures", *args], capture_output=True, text=True)


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("team") / "arch", collection=True)
    conn.execute("UPDATE videos SET subs_status='none', subs_path=NULL WHERE id=3")
    conn.execute("DELETE FROM tokens WHERE video_id=3")
    conn.commit()
    export.export(conn, cfg, root)
    conn.close()
    return root


def test_the_page(root):
    done = run(root, "--name", "A <b>name</b>", "--contact", "somebody on Discord")
    assert done.returncode == 0, done.stderr
    page = (root / "site/extra/team/index.html").read_text(encoding="utf-8")
    assert re.findall("<script[^>]*>", page) == ["<script src=\"team.js\">"] and "speak(" in (root / "site/extra/team/team.js").read_text(encoding="utf-8")
    assert "<b>name" not in page and "A &lt;b&gt;name" in page
    said = {lang: [html.unescape(t) for t in re.findall(rf"<(?:p|li|h1|h2) class=\"(?:first )?{lang}\"[^>]*>(.*?)</", page)] for lang in ("en", "ko")}
    assert len(said["en"]) == len(said["ko"]) > 20
    for en, ko in zip(said["en"][1:], said["ko"][1:]):
        assert re.search("[\uac00-\ud7a3]", ko) and sorted(re.findall(r"\d[\d,.]*\d|\d", en)) == sorted(re.findall(r"\d[\d,.]*\d|\d", ko)), en
    text = " ".join(said["en"])
    assert "covers 3 streams since 2023" in text and "write to somebody on Discord" in text and "1 of 3 videos have no captions" in text
    assert "0 of 1 trips have a route" in text and "{" not in text
    assert "tell us a rough area around it, not the address" in text


@pytest.mark.parametrize("line", ["hide_nights = false", "place_delay_days = 0", "hold_minutes = false", "keep_removed = true"])
def test_a_page_that_would_promise_too_much_is_not_written(root, line):
    conf = root / "vodlore.toml"
    before = conf.read_text(encoding="utf-8")
    page = root / "site/extra/team/index.html"
    old = page.read_text(encoding="utf-8") if page.exists() else None
    try:
        conf.write_text(re.sub(r"(?m)^\[site\].*$", f"[site]\n{line}", before), encoding="utf-8")
        done = run(root)
        assert done.returncode == 1 and "team_page:" in done.stderr, done.stderr
        assert (page.read_text(encoding="utf-8") if page.exists() else None) == old
    finally:
        conf.write_text(before, encoding="utf-8")


def test_the_picture_of_a_trip_shows_one_with_a_route():
    shown = runpy.run_path(str(SCRIPT))["shown"]
    old, new, bare = ("2", {"slug": "old", "has_geo": 1}), ("10", {"slug": "new", "has_geo": 1}), ("11", {"slug": "bare"})
    assert shown([old, new, bare]) == "new" and shown([bare]) == "bare" and shown([]) == ""
