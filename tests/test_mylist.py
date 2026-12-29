
"""`vodlore super --list` (T-077): the file that a visitor's own list saves becomes one video."""

import json

import pytest

from vodlore import fetch, mylist
from vodlore.supercut import cmd_super, probe_duration

from tests.helpers import A, B, C, make_clip, requires_ffmpeg
from tests.test_super import arch, demo_ids, ns, set_local  # noqa: F401


def moment(video, t="0:05", seconds=3, title="x"):
    return {"video": video, "t": t, "seconds": seconds, "title": title}


def saved(tmp_path, *rows, **more):
    path = tmp_path / "list.json"
    path.write_text(json.dumps({"file": "list", "version": 1, "name": "Soup", "moments": list(rows)} | more), encoding="utf-8")
    return str(path)


def of_list(path, **kw):
    return ns(query=None, list=path, pre=None, post=None, **kw)


def test_the_order_is_that_of_the_list_and_a_stream_may_come_twice(arch, tmp_path, capsys):  # noqa: F811
    root, cfg, conn = arch
    cmd_super(conn, cfg, root, of_list(saved(tmp_path, moment(B, "0:20"), moment(C, "1:05"), moment(B, "0:02", 5, "goats")), demo=True))
    said = capsys.readouterr()
    rows = said.out.splitlines()
    assert [r.split()[0] for r in rows] == [B, C, B]
    assert "?t=20" in rows[0] and "?t=65" in rows[1] and rows[2].endswith("goats") and "5.0s" in rows[2], "no room added"
    assert "3 clip(s) across 2 video(s)" in said.err


def test_room_around_a_moment_only_when_asked(arch, tmp_path, capsys):  # noqa: F811
    root, cfg, conn = arch
    asked = of_list(saved(tmp_path, moment(B, "0:20", 4)), demo=True)
    asked.pre, asked.post = 2.0, 1.0
    cmd_super(conn, cfg, root, asked)
    assert "7.0s" in capsys.readouterr().out


@pytest.mark.parametrize("sql, value", [
    ("UPDATE videos SET cuts=? WHERE youtube_id=?", "[[6, 7]]"),
    ("UPDATE videos SET held=? WHERE youtube_id=?", json.dumps({"spans": [[0, 6]], "rev": "x"})),
    ("UPDATE videos SET off_site=? WHERE youtube_id=?", 1),
])
def test_what_the_site_hides_is_in_no_video(arch, tmp_path, capsys, sql, value):  # noqa: F811
    root, cfg, conn = arch
    conn.execute(sql, (value, B))
    cmd_super(conn, cfg, root, of_list(saved(tmp_path, moment(B), moment(A)), demo=True))
    said = capsys.readouterr()
    assert [r.split()[0] for r in said.out.splitlines()] == [A] and "does not show this minute" in said.err


def test_a_title_of_the_list_is_cleaned(arch, tmp_path, capsys):  # noqa: F811
    root, cfg, conn = arch
    conn.execute("INSERT INTO blocked_words (word) VALUES ('harald')")
    cmd_super(conn, cfg, root, of_list(saved(tmp_path, moment(B, "0:20", 4, "Dinner with HARALD")), demo=True))
    out = capsys.readouterr().out
    assert "Dinner with" in out and "arald" not in out.lower()


def test_a_stream_nobody_knows_and_a_time_after_the_end(arch, tmp_path, capsys):  # noqa: F811
    root, cfg, conn = arch
    conn.execute("UPDATE videos SET duration=30")
    cmd_super(conn, cfg, root, of_list(saved(tmp_path, moment("Q" * 11), moment(A, "0:31"), moment(B, "0:28", 20)), demo=True))
    said = capsys.readouterr()
    assert demo_rows(said.out) == [(B, "2.0s")], "ends with its stream"
    assert "no such stream" in said.err and "over before that" in said.err
    with pytest.raises(SystemExit, match="nothing of this list"):
        cmd_super(conn, cfg, root, of_list(saved(tmp_path, moment("Q" * 11)), demo=True))


def demo_rows(out):
    return [(r.split()[0], next(w for w in r.split() if w.endswith("s") and w[0].isdigit())) for r in out.splitlines()]


GOOD = {"file": "list", "version": 1, "name": "", "moments": [moment(A)]}


@pytest.mark.parametrize("text, why", [
    ("{", "not a file that the site wrote"),
    ("[]", "no list of moments"),
    (json.dumps(GOOD | {"file": "suggestions"}), "no list of moments"),
    (json.dumps(GOOD | {"version": 2}), "newer version"),
    (json.dumps(GOOD | {"version": True}), "newer version"),
    (json.dumps(GOOD | {"moments": []}), "1 to 100"),
    (json.dumps(GOOD | {"moments": [moment(A)] * 101}), "1 to 100"),
    (json.dumps(GOOD | {"run": "x"}), "no site writes: run"),
    (json.dumps(GOOD | {"name": 5}), "the name has a text that is none"),
    (json.dumps(GOOD | {"moments": ["x"]}), "moment 1 is none"),
    (json.dumps(GOOD | {"moments": [moment("../../etc/pw")]}), "names no stream"),
    (json.dumps(GOOD | {"moments": [moment("--exec=abcd")]}), "names no stream"),
    (json.dumps(GOOD | {"moments": [moment(A, "soon")]}), "a time that is none: soon"),
    (json.dumps(GOOD | {"moments": [moment(A, seconds=0)]}), "1 to 120 seconds"),
    (json.dumps(GOOD | {"moments": [moment(A, seconds=121)]}), "1 to 120 seconds"),
    (json.dumps(GOOD | {"moments": [moment(A, seconds=True)]}), "1 to 120 seconds"),
    (json.dumps(GOOD | {"moments": [{"video": A, "t": "1:00"}]}), "no 'seconds'"),
    (" " * (mylist.MAX_BYTES + 1), "larger than"),
])
def test_a_file_that_the_site_did_not_write_is_refused(text, why):
    with pytest.raises(mylist.Broken) as e:
        mylist.parse(text)
    assert why in str(e.value)


def test_signs_in_a_title_that_turn_text_around_are_dropped():
    got = mylist.parse(json.dumps(GOOD | {"moments": [moment(A, title="a\u202eb\nc")]}))
    assert got["moments"][0][3] == "ab c"


@pytest.mark.parametrize("kw, why", [
    ({"query": "bear"}, "one of the two"), ({"list": None}, "one of the two"),
    ({"year": 2024}, "its own order"), ({"order": "reverse"}, "its own order"),
])
def test_one_way_to_choose(arch, tmp_path, kw, why):  # noqa: F811
    root, cfg, conn = arch
    asked = of_list(saved(tmp_path, moment(A)), demo=True)
    vars(asked).update(kw)
    with pytest.raises(SystemExit, match=why):
        cmd_super(conn, cfg, root, asked)


def test_no_such_file(arch, tmp_path):  # noqa: F811
    root, cfg, conn = arch
    with pytest.raises(SystemExit, match="No such file"):
        cmd_super(conn, cfg, root, of_list(str(tmp_path / "none.json"), demo=True))


@requires_ffmpeg
def test_three_moments_are_one_video_in_their_order(arch, tmp_path, capsys, monkeypatch):  # noqa: F811
    root, cfg, conn = arch
    first, second = make_clip(tmp_path / "a.mp4", 6, size="160x120"), make_clip(tmp_path / "b.mp4", 6, size="320x240")
    set_local(conn, A, first)
    set_local(conn, B, second)
    conn.execute("UPDATE videos SET duration=6")
    monkeypatch.setattr(fetch, "fetch_clip", lambda *a, **kw: pytest.fail("everything lies here"))
    out = tmp_path / "cut.mp4"
    cmd_super(conn, cfg, root, of_list(saved(tmp_path, moment(B, "0:01", 2), moment(A, "0:00", 1), moment(B, "0:03", 1)), out=str(out)))
    assert abs(probe_duration(out) - 4) < 0.35
    edl = tmp_path / "cut.edl"
    cmd_super(conn, cfg, root, of_list(saved(tmp_path, moment(B, "0:01", 2), moment(A, "0:00", 1), moment(B, "0:03", 1)), out=str(edl)))
    names = [line for line in edl.read_text().splitlines() if ".mp4" in line]
    assert [("b.mp4" in n) for n in names] == [True, False, True]


@pytest.mark.parametrize("t, fits", [("999999", True), ("1000000", False), ("1" + "0" * 400, False), ('"' + "9" * 5000 + '"', False), ('"9999999h"', False)])
def test_a_time_in_a_list_has_a_limit(t, fits):
    text = json.dumps({"file": "list", "version": 1, "name": "x", "moments": [{"video": A, "t": 123454321, "seconds": 5}]}).replace("123454321", t)
    if fits:
        assert mylist.parse(text)["moments"][0][1] == 999999
        return
    with pytest.raises(mylist.Broken, match="a time that is none"):
        mylist.parse(text)
