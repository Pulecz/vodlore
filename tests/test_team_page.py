"""scripts/team_page.py (T-088): every number comes from the archive, and nothing is promised that is switched off."""

import html
import json
import re
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

from tests.helpers import seed_archive
from vodlore import archive, export, indexer, overrides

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
    assert "once it was missing on 3 days" in text and "previews that YouTube makes" in text
    assert run(root).returncode == 0          # without the names: they are those of the page that is there
    assert (root / "site/extra/team/index.html").read_text(encoding="utf-8") == page
    assert run(root, "--name", "", "--contact", "").returncode == 0
    assert "Every word of the streams, searchable" in (root / "site/extra/team/index.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("line", ["hide_nights = false", "hold_minutes = false", "keep_removed = true"])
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


def test_without_a_delay_the_page_says_what_waits(root):
    conf = root / "vodlore.toml"
    before = conf.read_text(encoding="utf-8")
    try:
        conf.write_text(re.sub(r"(?m)^\[site\].*$", "[site]\nplace_delay_days = 0\nhold_days = 9", before), encoding="utf-8")
        assert run(root).returncode == 0
        page = (root / "site/extra/team/index.html").read_text(encoding="utf-8")
        assert "appear with the stream. Only what names a hotel or a room waits, 9 days." in page and "for the first 9 days" in page and "0 days" not in page
    finally:
        conf.write_text(before, encoding="utf-8")


def test_an_export_takes_the_pictures_of_an_older_site_away(tmp_path, capsys):
    root, cfg, conn = seed_archive(tmp_path / "arch", collection=True)
    conf, team = root / "vodlore.toml", root / "site/extra/team"
    conf.write_text(re.sub(r"(?m)^title = .*$", "title = \"New\"", conf.read_text(encoding="utf-8")), encoding="utf-8")
    script = runpy.run_path(str(SCRIPT))["main"]
    shown = []

    def pictures(root, out, word):                 # the site is written already when the browser comes
        shown.append(json.loads((root / "site/data/meta.json").read_text(encoding="utf-8"))["site"]["title"])
        for name in ("words-en", "map-ko", "home-en", "country-ko", "mine"):
            (out / f"{name}.png").write_bytes(b"png")
    script.__globals__["pictures"] = pictures
    script([str(root)])
    assert shown == ["New"]
    names = lambda: sorted(p.name for p in team.glob("*.png"))  # noqa: E731
    export.export(conn, archive.load_config(conf), root)
    assert names() == ["country-ko.png", "home-en.png", "map-ko.png", "mine.png", "words-en.png"], "the same site: they stay"
    of = re.findall(r"<img src=\"([^\"]+)\"", (team / "index.html").read_text(encoding="utf-8"))
    assert sorted(of) == [n for n in names() if n != "mine.png"], "a frame for each picture that is there, and no other"
    (root / "data/overrides.toml").write_text("blocked_words = [\"bear\"]\n", encoding="utf-8")
    overrides.apply(conn, root)
    indexer.index(conn, cfg, root)
    capsys.readouterr()
    export.export(conn, archive.load_config(conf), root)
    assert names() == ["mine.png"], "a picture of the operator is not the script's"
    assert "site/extra/team/words-en.png showed the site as it was before" in " ".join(capsys.readouterr().out.split())
    page = lambda: re.findall(r"<img src=\"([^\"]+)\"", (team / "index.html").read_text(encoding="utf-8"))  # noqa: E731
    assert page() == [], "and the page has no frame for a picture that is gone"
    (team / "trip-en.png").write_bytes(b"png")
    (team / export.TEAM_SUM).unlink()
    export.export(conn, archive.load_config(conf), root)
    assert names() == ["mine.png"], "one from before there was a sum"
    conn.close()


def test_the_picture_of_a_trip_shows_one_with_a_route():
    shown = runpy.run_path(str(SCRIPT))["shown"]
    old, new, bare = ("2", {"slug": "old", "has_geo": 1}), ("10", {"slug": "new", "has_geo": 1}), ("11", {"slug": "bare"})
    assert shown([old, new, bare]) == "new" and shown([bare]) == "bare" and shown([]) == ""
    ways = {"2": {"days": {"1": [], "2": []}, "guess": [2]}, "10": {"days": {"1": []}, "guess": [1]}}
    assert shown([old, new, bare], ways) == "old", "the other has only lines between its places"


def test_an_export_knows_every_picture_that_the_script_takes():
    shots = runpy.run_path(str(SCRIPT))["SHOTS"]
    assert {name for name, _ in shots} == set(export.TEAM_PICTURES), "a picture that no export removes keeps what was taken out"
    assert all(export.TEAM_PICTURE.fullmatch(f"{name}-ko.png") for name, _ in shots)


def test_a_new_stream_that_nobody_read_yet_stops_nothing(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch", collection=True)
    conn.execute("UPDATE videos SET stream_date=date('now'), date_override=NULL, held=NULL WHERE id=1")
    conn.commit()
    with pytest.raises(SystemExit, match="run `vodlore index` first"):
        export.export(conn, cfg, root)
    conn.close()
    script = runpy.run_path(str(SCRIPT))["main"]
    script.__globals__["pictures"] = lambda root, out, word: None
    script([str(root)])
    assert (root / "site/extra/team/index.html").is_file() and (root / "site/data/meta.json").is_file()
