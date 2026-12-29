"""CLI output helpers (rich) - console singleton + progress factory.

The Console auto-degrades: piped / cron / NO_COLOR output is plain text, and
the Progress bar simply doesn't render off-TTY (the per-item lines printed via
progress.console still do), so logs stay clean without any gating here.
"""

import contextlib
import sys

from rich.console import Console
from rich.markup import escape as _marks
from rich.progress import (BarColumn, MofNCompleteColumn, Progress, TextColumn,
                           TimeElapsedColumn, TimeRemainingColumn)
from rich.text import Text

# Titles, captions and answers of other programs are printed as they came, and a terminal obeys some signs: they
# rename its window, hide a line or turn text around. A tab and a new line stay.
SIGNS = {c: None for c in (*range(32), *range(127, 160), *range(0x202A, 0x202F), *range(0x2066, 0x206A)) if chr(c) not in "\t\n"}


def plain(text):
    """A text from outside without the signs that a terminal obeys."""
    return text.translate(SIGNS)


def escape(text):
    """A text from outside, to stand between the marks of rich. The signs go first: one of them in the middle of
    a mark would hide it from the function that makes marks safe, and `print` takes it out afterwards."""
    return _marks(plain(text))


class Plain:
    """stdout or stderr of a command: what `print` writes goes through `plain`. The colours of this program are written
    by rich, which takes `raw` and gets its texts cleaned before (_Console)."""

    def __init__(self, raw):
        self.raw = raw

    def write(self, text):
        self.raw.write("\r" + plain(text) if text.startswith("\r") else plain(text))          # the line of a render is written over itself
        return len(text)

    def __getattr__(self, name):
        return getattr(self.raw, name)


@contextlib.contextmanager
def plain_output():
    out, err = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = Plain(out), Plain(err)
    try:
        yield
    except SystemExit as e:             # Python prints its text after this
        if isinstance(e.code, str):
            e.code = plain(e.code)
            e.args = (e.code,)
        raise
    finally:
        sys.stdout, sys.stderr = out, err


class _Console(Console):
    @property
    def file(self):
        f = super().file
        return getattr(f, "raw", f) if isinstance(f, Plain) else f

    @file.setter
    def file(self, new):
        self._file = new

    def print(self, *objects, **how):
        super().print(*(plain(o) if isinstance(o, str) else self._cleaned(o) for o in objects), **how)

    @staticmethod
    def _cleaned(o):
        if isinstance(o, Text) and plain(o.plain) != o.plain:         # what `print` writes below a bar comes as one
            o = o.copy()
            o.plain = plain(o.plain)
        return o


console = _Console()
_errors = _Console(stderr=True)


def warn(msg):
    """One warning on stderr; its first word is yellow on a terminal, plain anywhere else."""
    _errors.print(Text.assemble(("warning:", "bold yellow"), plain(f" {msg}")), soft_wrap=True)


def warn_missing(where, ids, then):
    """One line for all the videos a file names and the archive does not have."""
    ids = sorted(ids)
    if ids:
        warn(f"{where}: {len(ids)} video(s) not in the archive: {', '.join(ids[:5])}"
             f"{' ...' if len(ids) > 5 else ''}; {then}")


def progress():
    return Progress(
        TextColumn("{task.description}", markup=False),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
        console=console,
        disable=not console.is_terminal,  # piped/cron: per-item lines only, no bar frame
    )


def trunc(s, n=55):
    s = plain(s or "")
    return s if len(s) <= n else s[: n - 3] + "..."


def human_size(nbytes):
    for unit in ("B", "KB", "MB", "GB"):
        if nbytes < 1024 or unit == "GB":
            return f"{nbytes:.0f} {unit}" if unit == "B" else f"{nbytes:.1f} {unit}"
        nbytes /= 1024
