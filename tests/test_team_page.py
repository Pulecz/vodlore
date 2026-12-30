"""scripts/team_page.py (T-088): every number comes from the archive, and nothing is promised that is switched off."""

import html
import json
import re
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

from tests.helpers import give_pictures, seed_archive
from vodlore import archive, export, indexer, overrides, places, shots as shots_mod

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
    said = " ".join(capsys.readouterr().out.split())
    assert "site/extra/team/words-en.png still showed what was taken out since. It is NOT on the site any more; if it was uploaded, take extra/team/words-en.png off the server" in said
    page = lambda: re.findall(r"<img src=\"([^\"]+)\"", (team / "index.html").read_text(encoding="utf-8"))  # noqa: E731
    assert page() == [], "and the page has no frame for a picture that is gone"
    (team / "trip-en.png").write_bytes(b"png")
    with conn:
        conn.execute("DELETE FROM team_pictures")
    export.export(conn, archive.load_config(conf), root)
    assert names() == ["mine.png"], "one from before anybody wrote down what it shows"
    conn.close()


def test_the_picture_of_a_trip_shows_one_with_a_route():
    shown = runpy.run_path(str(SCRIPT))["shown"]
    old, new, bare = ("2", {"slug": "old", "has_geo": 1}), ("10", {"slug": "new", "has_geo": 1}), ("11", {"slug": "bare"})
    assert shown([old, new, bare]) == "new" and shown([bare]) == "bare" and shown([]) == ""
    ways = {"2": {"days": {"1": [], "2": []}, "guess": [2]}, "10": {"days": {"1": []}, "guess": [1]}}
    assert shown([old, new, bare], ways) == "old", "the other has only lines between its places"


def test_an_export_knows_every_picture_that_the_script_takes():
    shots = runpy.run_path(str(SCRIPT))["SHOTS"]
    assert {name for name, _ in shots} == set(shots_mod.PICTURES), "a picture that no export removes keeps what was taken out"
    assert all(shots_mod.PICTURE.fullmatch(f"{name}-ko.png") for name, _ in shots)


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


@pytest.fixture
def taken(tmp_path):
    """An archive whose pictures were just made: (root, cfg, conn, what is left of them after `export`)."""
    root, cfg, conn = seed_archive(tmp_path / "arch", collection=True)
    yids = [y for (y,) in conn.execute("SELECT youtube_id FROM videos ORDER BY id")]
    places.add(conn, root, "NO", yids[:1])
    give_pictures(root, *yids[:2])
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    picture = root / shots_mod.TEAM / "home-en.png"
    picture.parent.mkdir(parents=True)
    picture.write_bytes(b"png")
    shots_mod.noted(conn, root)

    def after(read=True):
        if read:
            indexer.index(conn, cfg, root)
        export.export(conn, cfg, root)
        return picture.exists()
    yield root, cfg, conn, after
    conn.close()


def test_what_is_new_leaves_the_pictures_alone(taken):
    root, cfg, conn, after = taken
    assert after()
    conn.execute("INSERT INTO videos (youtube_id, title, duration, stream_date, subs_status) VALUES ('newone00001', 'A new stream', 60, date('now'), 'none')")
    conn.commit()
    places.add(conn, root, "CH", ["newone00001", conn.execute("SELECT youtube_id FROM videos WHERE id=2").fetchone()[0]])
    give_pictures(root, "newone00001")
    assert after() and "A new stream" in (root / "site/data/videos.json").read_text()
    (vid,) = conn.execute("SELECT id FROM videos WHERE youtube_id='newone00001'").fetchone()
    conn.execute("UPDATE videos SET cuts='[[1,5]]' WHERE id=?", (vid,))
    conn.commit()
    assert after(read=False), "a cut in a stream that no picture shows"


@pytest.mark.parametrize("what", [
    "blocked_words = [\"bear\"]", "[videos.vid00000001]\ncut = [\"0:00:01-0:00:02\"]", "[videos.vid00000001]\nhidden = true",
    "[videos.vid00000001]\npicture = false", "[videos.vid00000001]\ntitle = \"Another title\""])
def test_what_is_taken_out_takes_the_pictures_with_it(taken, what):
    root, cfg, conn, after = taken
    first = conn.execute("SELECT youtube_id FROM videos WHERE id=1").fetchone()[0]
    (root / "data/overrides.toml").write_text(what.replace("vid00000001", first) + "\n", encoding="utf-8")
    overrides.apply(conn, root)
    assert not after()


def test_a_hotel_that_is_hidden_now_and_a_country_that_was_wrong(taken):
    root, cfg, conn, after = taken
    conn.execute("UPDATE videos SET held=json_set(held, '$.spans', json('[[1,2]]')) WHERE held IS NOT NULL")
    if not conn.total_changes:
        conn.execute("UPDATE videos SET held='{\"rev\":\"\",\"spans\":[[1,2]]}' WHERE id=1")
    assert shots_mod._taken_out(conn, root / "site"), "minutes that were on the site are kept back"
    conn.rollback()
    conn.execute("DELETE FROM visits")
    conn.commit()
    assert not after(read=False), "the country page is gone"


def test_what_the_pictures_showed_is_written_down_without_a_word_of_it(taken):
    conn = taken[2]
    assert {type(x) for row in conn.execute("SELECT * FROM team_pictures") for x in row} == {int}


def test_the_page_says_what_stays_hidden(root):
    conf, page = root / "vodlore.toml", root / "site/extra/team/index.html"
    before = conf.read_text(encoding="utf-8")
    try:
        assert run(root).returncode == 0
        assert "In a town you came back to they stay hidden for good" in page.read_text(encoding="utf-8")
        conf.write_text(re.sub(r"(?m)^\[site\].*$", "[site]\nhold_returns = false", before), encoding="utf-8")
        assert run(root).returncode == 0
        assert "stay hidden for good" not in page.read_text(encoding="utf-8")
    finally:
        conf.write_text(before, encoding="utf-8")
