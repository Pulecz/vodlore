"""The help on one screen, all of it in groups, and the manual page: one table and the parser (D-249)."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from vodlore import cli, usage

ROOT = Path(__file__).resolve().parent.parent
NAMES = [name for _, rows in usage.GROUPS for name, _ in rows]


def said(capsys, *words):
    with pytest.raises(SystemExit) as e:
        cli.main(list(words))
    out = capsys.readouterr()
    return e.value.code, out.out, out.err


def test_every_command_stands_in_the_table_once():
    assert sorted(NAMES) == sorted(usage.commands(cli.parser())) and len(set(NAMES)) == len(NAMES)


def test_the_help_is_one_screen_and_all_of_it_has_every_command(capsys):
    code, short, _ = said(capsys, "--help")
    assert code == 0 and len(short.splitlines()) <= 40
    code, every, _ = said(capsys, "--help", "all")
    assert code == 0 and [m[1] for m in re.finditer(r"^  ([a-z]+) ", every, re.M)] == NAMES
    for text in (short, every):
        assert max(map(len, text.splitlines())) <= 100
        assert not re.search(r"\\b[A-Z]{1,2}-\\d", text)                    # no number of a decision or a task


@pytest.mark.parametrize("words, first, second", [
    (["fetc"], "vodlore: invalid choice: 'fetc', maybe you meant 'fetch'?", usage.MORE),
    (["--helo"], "vodlore: ", usage.MORE),
    (["--help", "fetc"], "vodlore: no command is named 'fetc'", usage.MORE),
    (["fetch", "--limt", "3"], "vodlore: unrecognized arguments: --limt 3", usage.MORE),
    (["fetch", "--limit", "x"], "vodlore fetch: argument --limit: invalid int value: 'x'", "vodlore fetch --help")])
def test_a_wrong_word_gets_two_lines(capsys, words, first, second):
    code, out, err = said(capsys, *words)
    lines = err.splitlines()
    assert code == 2 and out == "" and len(lines) == 2 and lines[0].startswith(first) and lines[1] == second


def test_no_command_shows_the_help(capsys):
    code, out, err = said(capsys)
    assert code == 2 and out == "" and err == usage.text(cli.parser())


def test_one_command_says_what_it_does(capsys):
    _, one, _ = said(capsys, "--help", "clips")
    assert "make the own clips that chosen moments ask for" in one and "--dry-run" in one
    assert said(capsys, "clips", "--help")[1] == one
    assert "write a STARTER toml" in said(capsys, "collection", "seed", "--help")[1]


def test_the_manual_page_is_the_written_one():
    page = usage.manual(cli.parser())
    assert (ROOT / "docs/vodlore.1").read_text(encoding="utf-8") == page, "run `make man`"
    assert all(f".SS\nvodlore {name}\n" in page for name in NAMES)


@pytest.mark.skipif(not shutil.which("man"), reason="no man here")
def test_the_manual_page_has_no_fault():
    run = subprocess.run(["man", "--warnings", "-E", "UTF-8", "-l", "-Tutf8", "docs/vodlore.1"], cwd=ROOT, capture_output=True, text=True, env={"PATH": "/usr/bin", "MANWIDTH": "100", "LANG": "C.UTF-8"})
    assert run.returncode == 0 and run.stderr == "" and "vodlore search" in run.stdout
