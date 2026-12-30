"""What a warning looks like, and that one line stands for many videos (T-055)."""

import contextlib
import io
import sqlite3
import subprocess
import sys

import pytest
from rich.console import Console

from tests.helpers import A, B, seed_archive
from tests.test_geo import write
from vodlore import cli, ui

OLD, OTHER, LONE = "o" * 11, "p" * 11, "q" * 11


@pytest.fixture
def arch(tmp_path):
    """Trip `trip1`: day 1 is A; day 2 is B in two parts. `OLD` is an earlier upload of day 1,
    `OTHER` of part 2 of day 2, `LONE` belongs to a day nothing else has. All have places."""
    root, _, conn = seed_archive(tmp_path / "arch", collection=True)
    conn.close()
    entries = [(A, 1, None), (OLD, 1, 1), (B, 2, 2), (OTHER, 2, 2), (LONE, 3, None)]
    write(root / "data/collections/trip1.toml", 'title = "Trip One"\nkind = "trip"\n' + "".join(
        f'[[videos]]\nyoutube_id = "{y}"\nday = {d}\n' + (f"part = {p}\n" if p else "") for y, d, p in entries))
    write(root / "data/geo/trip1/anchors.csv", "lat,lng,youtube_id,timestamp,label\n" + "".join(
        f"48.{n},16.1,{y},1:00,Place {n}\n" for n, y in enumerate((A, OLD, OTHER, LONE))))
    return root


def test_the_word_warning_has_a_colour_on_a_terminal_only(monkeypatch, capsys):
    msg = "data/[x].toml: :smile: " + "long " * 60
    ui.warn(msg)
    assert capsys.readouterr().err == f"warning: {msg}\n"
    screen = io.StringIO()
    monkeypatch.setattr(ui, "_errors", Console(file=screen, force_terminal=True, color_system="standard", width=40))
    ui.warn(msg)
    assert screen.getvalue() == f"\x1b[1;33mwarning:\x1b[0m {msg}\n"


def test_missing_videos_are_one_line_and_told_once(arch, capsys):
    cli.main(["-C", str(arch), "export", "--dry-run"])
    said = [x for x in capsys.readouterr().err.splitlines() if x.startswith("warning")]
    assert len(said) == 1, said
    assert f"data/collections/trip1.toml: 3 video(s) not in the archive: {OLD}, {OTHER}, {LONE};" in said[0]
    assert "2 probably an older upload, because another video of the same day" in said[0] and "`vodlore check`" in said[0]


def test_check_says_what_to_do_about_each_missing_video(arch, capsys):
    with pytest.raises(SystemExit) as end:
        cli.main(["-C", str(arch), "check"])
    assert not end.value.code
    out = capsys.readouterr().out
    assert f"https://youtu.be/{OLD} is not in the archive. Day 1 has https://youtu.be/{A}, so this is" in out
    assert f"https://youtu.be/{OTHER} is not in the archive. Day 2 has https://youtu.be/{B}, so" in out
    assert f"https://youtu.be/{LONE} is not in the archive. Unlisted or private" in out


@pytest.mark.parametrize("what, mine", [((0o644, 0o755), True), ((0o664, 0o755), False), ((0o646, 0o755), False), ((0o644, 0o777), False)])
def test_a_marker_that_others_can_write_is_not_run(tmp_path, monkeypatch, what, mine):
    from tests import test_browser
    tool = tmp_path / "tools/marker.py"
    tool.parent.mkdir()
    tool.write_text("print(1)")
    tool.chmod(what[0])
    tool.parent.chmod(what[1])
    assert test_browser.busy.mine(tool) == (tool.resolve() if mine else None)
    if mine:                                                    # a folder further up, and a link to a tool of somebody else
        tmp_path.chmod(0o777)
        assert not test_browser.busy.mine(tool)
        tmp_path.chmod(0o755)
        (tmp_path / "open").mkdir()
        (tmp_path / "open/marker.py").write_text("print(1)")
        (tmp_path / "open").chmod(0o777)
        (tmp_path / "link.py").symlink_to(tmp_path / "open/marker.py")
        assert not test_browser.busy.mine(tmp_path / "link.py")
    monkeypatch.setenv(test_browser.MARKER_ENV, str(tool))
    if mine:
        test_browser._check_bench_marker()
    else:
        with pytest.raises(pytest.fail.Exception, match="it is not run"):
            test_browser._check_bench_marker()


@pytest.mark.parametrize("code,runs", [(0, True), (4, True), (3, False), (5, False), (1, False)])
def test_browsers_run_beside_checks_and_never_beside_a_measurement(tmp_path, monkeypatch, code, runs):
    """D-054: 4 says that other projects only build or test."""
    from tests import test_browser
    (tmp_path / "tools").mkdir(mode=0o755)
    (tool := tmp_path / "tools/marker.py").write_text(f"raise SystemExit({code})")
    monkeypatch.setenv(test_browser.MARKER_ENV, str(tool))
    monkeypatch.setattr(test_browser, "MARKER_WAIT", 0)
    with contextlib.nullcontext() if runs else pytest.raises(pytest.fail.Exception, match=f"exit {code}"):
        test_browser._check_bench_marker()


def test_a_browser_waits_for_the_end_of_a_measurement(tmp_path, monkeypatch):
    """D-226: one that begins in the middle of a run holds it up and does not end it."""
    from tests import test_browser
    (tmp_path / "tools").mkdir(mode=0o755)
    (tool := tmp_path / "tools/marker.py").write_text(f"import pathlib; p = pathlib.Path({str(tmp_path / 'asked')!r}); n = len(p.read_text()) if p.exists() else 0; p.write_text('x' * (n + 1)); raise SystemExit([3, 5, 0][n])")
    monkeypatch.setenv(test_browser.MARKER_ENV, str(tool))
    monkeypatch.setattr(test_browser.time, "sleep", lambda s: None)
    test_browser._check_bench_marker()
    assert (tmp_path / "asked").read_text() == "xxx"


def test_a_suite_runs_under_the_mark_of_the_kit_where_there_is_one(tmp_path, monkeypatch):
    from tests import test_browser
    busy = test_browser.busy
    (tmp_path / "tools").mkdir(mode=0o755)
    monkeypatch.setenv(busy.MARKER_ENV, str(tmp_path / "tools/marker.py"))
    assert busy.command(["make", "x"]) == ["make", "x"], "no kit there"
    (tool := tmp_path / "tools/busy.py").write_text("import sys; print(sys.argv[1:]); raise SystemExit(3)")
    tool.chmod(0o644)
    r = subprocess.run([sys.executable, "-I", busy.__file__, "make", "x"], capture_output=True, text=True)
    assert (r.returncode, r.stdout.strip()) == (3, "['--project', 'vodlore', '--wait-min', '10', '--', 'make', 'x']"), "its refusal is ours"
    tool.chmod(0o666)
    with pytest.raises(SystemExit, match="it is not run"):
        busy.command(["make", "x"])


def test_the_tool_that_was_asked_about_is_the_one_that_runs(tmp_path, monkeypatch):
    """The link leads somewhere else as soon as the question is answered."""
    from tests import test_browser
    busy, real_mine = test_browser.busy, test_browser.busy.mine

    def link(name, d):
        (tmp_path / "next").symlink_to(tmp_path / d / name)
        (tmp_path / "next").replace(tmp_path / "tools" / name)

    def then_moved(path):
        said = real_mine(path)
        link(str(path).rsplit("/", 1)[-1], "bad")
        return said
    for d, code in (("tools", 1), ("good", 0), ("bad", 9)):
        (tmp_path / d).mkdir(mode=0o755)
        for name in ("marker.py", "busy.py"):
            (f := tmp_path / d / name).write_text(f"raise SystemExit({code})")
            f.chmod(0o644)
            link(name, "good")
    monkeypatch.setenv(busy.MARKER_ENV, str(tmp_path / "tools/marker.py"))
    monkeypatch.setattr(busy, "mine", then_moved)
    test_browser._check_bench_marker()
    assert subprocess.run(busy.command(["make", "x"])).returncode == 0
    assert (tmp_path / "tools/busy.py").resolve().parent.name == "bad"


SAID = "\x1b]0;mine\x07\x1b[2Ka \u202ewalk\x9b1m \r[red]home[/red]"
PLAIN = "]0;mine[2Ka walk1m [red]home[/red]"


def test_the_terminal_obeys_no_title(arch, capsys, monkeypatch):
    with sqlite3.connect(arch / "archive.db") as conn:
        conn.execute("UPDATE videos SET title=? WHERE youtube_id=?", (SAID, A))
    cli.main(["-C", str(arch), "videos"])
    out = capsys.readouterr().out
    assert "walk" in out and not any(ord(c) < 32 and c != "\n" or 127 <= ord(c) < 160 or c == "\u202e" for c in out)
    assert ui.plain(SAID) == PLAIN and ui.plain("a\tb\n\ud55c\uad6d\uc5b4 \u200d") == "a\tb\n\ud55c\uad6d\uc5b4 \u200d"


def test_the_colours_of_the_program_itself_stay(monkeypatch):
    screen = io.StringIO()
    screen.isatty = lambda: True
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr(sys, "stdout", screen)
    with ui.plain_output():
        ui._Console(force_terminal=True, highlight=False).print(f"[red]refused[/] {ui.escape(SAID)}", soft_wrap=True)
        print(SAID)
        print("\r  50%", end="")
    assert sys.stdout is screen
    first, second = screen.getvalue().split("\n", 1)
    assert first == f"\x1b[31mrefused\x1b[0m {PLAIN}" and second == PLAIN + "\n\r  50%"


def test_a_bar_takes_a_title_as_it_is(monkeypatch):
    screen = io.StringIO()
    monkeypatch.setattr(ui, "console", ui._Console(file=screen, force_terminal=True, width=200))
    with ui.progress() as bar:
        bar.add_task("[bold]loud[/bold] [/nothing] " + ui.trunc("\x1b[2J" + "x" * 9), total=1)
    assert "[bold]loud[/bold] [/nothing] [2Jxxxxxxxxx" in screen.getvalue()


def test_the_last_words_of_a_command_are_cleaned_too():
    with pytest.raises(SystemExit) as end, ui.plain_output():
        raise SystemExit(SAID)
    assert end.value.code == PLAIN and str(end.value) == PLAIN
    with pytest.raises(SystemExit) as end, ui.plain_output():
        raise SystemExit(3)
    assert end.value.code == 3
