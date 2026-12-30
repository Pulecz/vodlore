#!/usr/bin/env python3
"""Runs a test suite while the other projects on this machine see that it is busy (D-054):

    python3 -I scripts/busy.py COMMAND ...

A `bench_kit` checkout beside this repo keeps the marks of what runs: a timed measurement, a plan of
several, or checks only. Its `busy.py` holds a mark while COMMAND runs. While somebody measures it waits, and
refuses with exit 3 or 5 after WAIT minutes. Without such a checkout nothing is timed here, and COMMAND simply runs.
"""
import os
import subprocess
import sys
from pathlib import Path

MARKER_ENV = "VODLORE_BENCH_MARKER"       # tools/marker.py of another checkout
WAIT = "10"                               # minutes for what somebody measures


def marker():
    """tools/marker.py of a bench_kit beside this repo, or beside the one that a worktree belongs to; else None."""
    if given := os.environ.get(MARKER_ENV):
        return given
    root = Path(__file__).resolve().parent.parent
    said = subprocess.run(["git", "-C", str(root), "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True)
    main = Path(said.stdout.strip()).parent if said.returncode == 0 else root
    return next((str(m) for d in (main, root) if (m := d.parent / "bench_kit/tools/marker.py").is_file()), None)


def mine(path):
    """The file to run for `path`, its links followed once, or None when somebody else could change it: beside a
    checkout lies whatever somebody put there. What is asked here is what has to run, never `path` again."""
    real = Path(path).resolve()              # who owns a folder on the way can put another one in its place
    ours = all(s.st_uid in (os.getuid(), 0) and (not s.st_mode & 0o022 or p != real and s.st_mode & 0o1000) for p, s in ((p, p.stat()) for p in (real, *real.parents)))
    return real if ours else None


def command(argv):
    """`argv`, under a mark where there is a kit."""
    tool = (at := marker()) and Path(at).with_name("busy.py")
    if not tool or not tool.is_file():
        return argv
    if not (real := mine(tool)):
        raise SystemExit(f"{tool} belongs to somebody else, or others can write it: it is not run")
    return [sys.executable, "-I", str(real), "--project", "vodlore", "--wait-min", WAIT, "--", *argv]


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("usage: python3 -I scripts/busy.py COMMAND ...")
    run = command(sys.argv[1:])
    os.execvp(run[0], run)
