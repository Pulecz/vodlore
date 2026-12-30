
"""The Atom file of new streams (T-078)."""

import datetime
import xml.etree.ElementTree as ET

import pytest

from vodlore import export, feed, indexer

from tests.helpers import A, B, C, seed_archive

NS = {"a": "http://www.w3.org/2005/Atom"}
HERE = "https://example.org/archive"


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch", collection=True)
    cfg.site |= {"title": "Goats & <more>", "address": HERE}
    yield root, cfg, conn
    conn.close()


def read(root):
    top = ET.parse(root / "site/feed.xml").getroot()
    return top, [{"title": e.findtext("a:title", None, NS), "id": e.findtext("a:id", None, NS), "day": e.findtext("a:updated", None, NS),
                  "link": e.find("a:link", NS).get("href"), "n": len(e)} for e in top.findall("a:entry", NS)]


def test_a_reader_gets_title_date_and_link_and_nothing_else(arch):
    root, cfg, conn = arch
    conn.execute("UPDATE videos SET title=? WHERE youtube_id=?", ("A <b> & a \u0007 bell", B))
    export.export(conn, cfg, root)
    top, rows = read(root)
    assert [r["id"][-11:] for r in rows] == [B, A, C], "the newest first"
    assert rows[0] == {"title": "A <b> & a  bell", "id": f"https://www.youtube.com/watch?v={B}", "day": "2024-03-05T00:00:00Z",
                       "link": f"{HERE}/index.html?y=2024-03-05", "n": 4}
    assert top.findtext("a:title", None, NS) == "Goats & <more>" and top.findtext("a:updated", None, NS) == rows[0]["day"]
    assert "bear" not in (root / "site/feed.xml").read_text(), "no word that was said"
    author = "a:author/a:name"
    assert top.findtext(author, None, NS) == "Goats & <more>"
    assert ET.fromstring(feed.atom(cfg.site | {"streamer": "Mara & <co>"}, {}, None)).findtext(author, None, NS) == "Mara & <co>"
    home = (root / "site/index.html").read_text()
    assert "application/atom+xml" in home and "application/atom+xml" not in (root / "site/words.html").read_text()
    meta = (root / "site/data/meta.json").read_text()
    assert "feed.xml" in meta and "example.org" not in meta


def test_without_an_address_there_is_none_and_an_old_one_goes(arch):
    root, cfg, conn = arch
    export.export(conn, cfg, root)
    assert (root / "site/feed.xml").exists()
    del cfg.site["address"]
    export.export(conn, cfg, root)
    assert not (root / "site/feed.xml").exists() and "atom" not in (root / "site/index.html").read_text()


def test_who_is_not_in_it(arch):
    """Off the site, gone from YouTube, without a day; and a new stream that names a hotel waits."""
    root, cfg, conn = arch
    today = datetime.date.today().isoformat()
    conn.execute("UPDATE videos SET stream_date=?, title='Checking in at the hotel' WHERE youtube_id=?", (today, A))
    conn.execute("UPDATE videos SET stream_date=NULL WHERE youtube_id=?", (B,))
    conn.commit()
    cfg.site["keep_removed"] = True
    conn.execute("UPDATE videos SET yt_removed_at=1 WHERE youtube_id=?", (C,))
    conn.commit()
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    assert read(root)[1] == []
    cfg.site["place_delay_days"] = 0
    export.export(conn, cfg, root)
    assert read(root)[1] == [], "a hotel waits for itself (D-162)"
    cfg.site["hold_minutes"] = False
    export.export(conn, cfg, root)
    assert [r["title"] for r in read(root)[1]] == ["Checking in at the hotel"]


def test_no_more_than_thirty(arch):
    videos = {str(i): {"yt": f"{i:011d}", "title": "t", "date": f"2024-01-{i % 28 + 1:02d}"} for i in range(1, 50)}

    class hold:
        fresh, words = (), ()
    assert feed.atom(arch[1].site, videos, hold).count("<entry>") == feed.MOST == 30


@pytest.mark.parametrize("bad", ["example.org", 5, "https://example.org/a b", "https://example.org/?x=1", "javascript:alert(1)"])
def test_an_address_that_is_none(arch, bad):
    root, cfg, conn = arch
    cfg.site["address"] = bad
    with pytest.raises(SystemExit, match="site.address"):
        export.export(conn, cfg, root)
    assert not (root / "site/app.css").exists(), "before the first file"

