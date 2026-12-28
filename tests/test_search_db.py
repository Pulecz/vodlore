"""DB-backed search (M2) - prefilter + exact matching; FTS and no-FTS identical."""

import pytest

from tests.test_indexer import write_srt
from vodlore import archive, db, indexer, report
from vodlore.search import candidates

NOW = 1_700_000_000
FTS_MODES = [False] + ([True] if db.fts_supported() else [])


@pytest.fixture(params=FTS_MODES, ids=lambda p: "fts" if p else "no-fts")
def arch(request, tmp_path):
    root = archive.init_archive(tmp_path / "arch", fts=request.param)
    conn = db.connect(root / "archive.db")
    cfg = archive.Config()
    data = {
        "A" * 11: ("2024-03-01", [(1, "bear spray"), (10, "big bear"), (20, "wonder")]),
        "B" * 11: ("2024-03-05", [(2, "bear country ahead"), (9, "Über alles")]),
        "C" * 11: ("2019-06-01", [(3, "no animals here")]),
    }
    for yid, (date, entries) in data.items():
        sub = root / "data" / "subs" / f"{yid}.en.srt"
        write_srt(sub, entries)
        conn.execute(
            "INSERT INTO videos (youtube_id, title, stream_date, subs_path, subs_status)"
            " VALUES (?,?,?,?,'fetched')", (yid, yid[:2], date, f"data/subs/{yid}.en.srt"))
    conn.commit()
    indexer.index(conn, cfg, root, now=NOW)
    yield root, cfg, conn
    conn.close()


def vids(conn, ids):
    return {yid for (yid,) in conn.execute(
        "SELECT youtube_id FROM videos WHERE id IN (%s)" % ",".join("?" * len(ids)),
        list(ids))} if ids else set()


def test_candidates_word_and_phrase(arch):
    root, cfg, conn = arch
    assert vids(conn, candidates(conn, "bear")) == {"A" * 11, "B" * 11}
    assert vids(conn, candidates(conn, "bear spray")) == {"A" * 11}
    assert vids(conn, candidates(conn, "unknownword")) == set()


def test_candidates_alternation_union(arch):
    root, cfg, conn = arch
    assert vids(conn, candidates(conn, "wonder|animals")) == {"A" * 11, "C" * 11}


def test_search_prints_occurrences_in_date_order(arch, capsys):
    root, cfg, conn = arch
    assert report.search(conn, cfg, "bear") == 3
    out = capsys.readouterr().out.splitlines()
    assert [ln.split()[0] for ln in out if ln.strip()] == ["A" * 11, "A" * 11, "B" * 11]
    assert "bear spray" in out[0]  # context text present


def test_search_facets_and_limit(arch, capsys):
    root, cfg, conn = arch
    assert report.search(conn, cfg, "bear", date_range="2024-03-04..2024-03-06") == 1
    capsys.readouterr()
    assert report.search(conn, cfg, "bear", year=2024, limit=1) == 1
    assert "limit reached" in capsys.readouterr().err


def test_search_with_helpers_says_the_same(arch, capsys, monkeypatch):
    """Many streams are read by a few processes: same lines, same order, same limit."""
    root, cfg, conn = arch
    alone = report.search(conn, cfg, "bear|animals"), capsys.readouterr()
    monkeypatch.setattr(report, "MANY", 0)
    assert (report.search(conn, cfg, "bear|animals"), capsys.readouterr()) == alone
    assert report.search(conn, cfg, "bear", limit=2) == 2
    assert "limit reached" in capsys.readouterr().err
    conn.execute("DELETE FROM tokens WHERE video_id=1")          # found, but its words are not stored
    assert report.search(conn, cfg, "bear") == 1


def test_search_unicode_query_folds(arch, capsys):
    root, cfg, conn = arch
    assert report.search(conn, cfg, "uber") == 1     # Über indexed as uber
    capsys.readouterr()
    assert report.search(conn, cfg, "Über") == 1     # query folds the same way


def test_search_no_match(arch, capsys):
    root, cfg, conn = arch
    assert report.search(conn, cfg, "zebra") == 0
    assert "0 occurrence(s)" in capsys.readouterr().err
