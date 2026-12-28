"""What a warning looks like, and that one line stands for many videos (T-055)."""

import io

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
