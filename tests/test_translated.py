"""translated.py - translated tracks in search and export, apart from what was said (T-033,
D-093, D-106)."""

import json

import pytest

from tests.helpers import A, C, seed_archive
from tests.test_takeout import settle, write
from vodlore import cli, export, indexer, subs, translate, translated

KO = [(3, "\uacf0 \uc774\uc57c\uae30"), (10, "\ubbfc\uc9c0 \uc548\ub155"), (20, "\uc2dc\uc7a5 \ubb3c\uace0\uae30"), (30, "okay bye"), (40, "seres have you seen")]
EN = [(3, 8, "an old bear story"), (10, 15, "hi Min-ji"), (20, 25, "fish at the market"), (30, 33, "Okay, bye!"),
      (40, 43, "series, have you seen it")]


def put(root, yid, cues, lang="en"):
    p = root / translate.DIR / f"{yid}.{lang}.srt"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(subs.write_srt(cues), encoding="utf-8")
    return p


@pytest.fixture
def arch(tmp_path):
    """C is spoken in Korean and has a translation; its fourth line was English already."""
    root, cfg, conn = seed_archive(tmp_path)
    (root / f"data/subs/{C}.ko.srt").write_text(
        subs.write_srt([(t, t + 4, text) for t, text in KO]), encoding="utf-8")
    put(root, C, EN)
    settle(conn, cfg, root)
    yield root, cfg, conn
    conn.close()


def data(root, name):
    p = root / "site/data" / name
    return json.loads(p.read_text()) if p.exists() else None


def everything(root):
    return "".join(p.read_text() for p in (root / "site/data").rglob("*.json"))


def test_the_site_gets_lines_with_their_original_and_an_index_of_their_own(arch):
    root, cfg, conn = arch
    assert data(root, "tr/en/3.json") == [
        [30, 80, "an old bear story", "\uacf0 \uc774\uc57c\uae30"], [100, 150, "hi Min-ji", "\ubbfc\uc9c0 \uc548\ub155"],
        [200, 250, "fish at the market", "\uc2dc\uc7a5 \ubb3c\uace0\uae30"]], "what was said in English is not a translation"
    assert data(root, "tr/en/index-b.json") == {"bear": [3]}
    assert "the" not in json.dumps(data(root, "tr/en/index-t.json") or {}), "too common, as in the word index"
    assert data(root, "meta.json")["tr"] == ["en"]
    videos = data(root, "videos.json")
    assert videos["3"]["tr"] == ["en"] and "tr" not in videos["1"]
    assert export.export(conn, cfg, root, dry=True) == []


def test_counts_of_what_was_said_do_not_change(arch):
    root, cfg, conn = arch
    before = (conn.execute("SELECT word, total FROM words ORDER BY word").fetchall(), data(root, "stats.json"),
              data(root, "words/top.json"))
    (root / translate.DIR / f"{C}.en.srt").unlink()
    settle(conn, cfg, root)
    assert not list((root / "site/data/tr").rglob("*.json")) and "tr" not in data(root, "meta.json")
    assert before == (conn.execute("SELECT word, total FROM words ORDER BY word").fetchall(),
                      data(root, "stats.json"), data(root, "words/top.json"))
    assert dict(before[0])["bear"] == 1, "only the one somebody said"


def test_a_cut_minute_and_a_blocked_name_leave_the_translation_too(arch):
    root, cfg, conn = arch
    write(root, f'[videos.{C}]\ncut = ["0:00:22-0:00:23"]\n')        # inside the line at 20 s
    with pytest.raises(SystemExit, match="vodlore index"):
        cli.main(["-C", str(root), "export"])
    settle(conn, cfg, root)
    assert "fish" not in everything(root) and "bear story" in everything(root)
    write(root, 'blocked_words = ["\ubbfc\uc9c0"]\n')
    settle(conn, cfg, root)
    assert "Min-ji" not in everything(root), "the name in its other spelling goes with the original"
    assert "fish" in everything(root), "the cut was taken back"
    write(root, 'blocked_words = ["story"]\n')
    settle(conn, cfg, root)
    assert "bear story" not in everything(root) and "Min-ji" in everything(root)


def test_the_export_refuses_a_track_read_before_a_takeout(arch):
    root, cfg, conn = arch
    assert translated.pending(conn) == 0
    conn.execute("UPDATE videos SET cuts='[[1, 2]]', taken_out='{\"cut\":[[1,2]],\"hit\":[],\"miss\":[]}' WHERE id=3")
    with pytest.raises(SystemExit, match="1 translated track"):
        export.export(conn, cfg, root)


def test_a_hidden_stream_takes_its_translation_along(arch):
    root, cfg, conn = arch
    write(root, f"[videos.{C}]\nhidden = true\n")
    settle(conn, cfg, root)
    assert "bear story" not in everything(root) and "tr" not in data(root, "meta.json")


def test_a_second_language_and_an_edited_file(arch):
    root, cfg, conn = arch
    assert translated.import_all(conn, cfg, root) == 0
    put(root, A, [(1, 3, "ahoj svete")], lang="cs")
    put(root, C, [(3, 8, "a tale of a bear"), (90, 95, "nothing was said here")])
    put(root, "unknown0000", EN)
    assert not export.diary_pending(conn, root / "site", None, cfg)
    assert translated.import_all(conn, cfg, root) == 2
    assert export.diary_pending(conn, root / "site", None, cfg), "`vodlore update` exports it"
    assert conn.execute("SELECT count(*) FROM videos WHERE export_dirty=1").fetchone() == (0,), "no word again"
    export.export(conn, cfg, root)
    assert not export.diary_pending(conn, root / "site", None, cfg)
    assert data(root, "meta.json")["tr"] == ["cs", "en"]
    assert data(root, "tr/cs/1.json") == [[10, 30, "ahoj svete", "hello world"]]
    assert data(root, "tr/en/3.json")[1] == [900, 950, "nothing was said here", ""]


def test_the_command_searches_them_only_when_asked(arch, capsys):
    root, cfg, conn = arch

    def run(*args):
        cli.main(["-C", str(root), "search", *args])
        return capsys.readouterr()
    assert "story" not in run("bear").out
    said = run("bear story|market", "--translated")
    assert said.out.splitlines() == [
        f"{C} 2023-06-01 00:00:03.000  [en] an old bear story", f"{'':<37}[ko] \uacf0 \uc774\uc57c\uae30",
        f"{C} 2023-06-01 00:00:20.000  [en] fish at the market", f"{'':<37}[ko] \uc2dc\uc7a5 \ubb3c\uace0\uae30"]
    assert "2 line(s), translated by a program, not said" in said.err
    assert run("story fish", "--translated").out == "", "a phrase never runs over two lines"
    assert run("bear", "--translated", "--year", "2024").out == ""
    assert run("bear", "--translated", "--lang", "en").out == "", "--lang is what was spoken"
    assert len(run("bear|market", "--translated", "--limit", "1").out.splitlines()) == 2


def test_an_index_run_reads_new_tracks(arch, capsys):
    root, cfg, conn = arch
    put(root, C, EN[:1])
    indexer.index(conn, cfg, root)
    assert "1 translated track(s) changed, 1 lines read" in capsys.readouterr().out
