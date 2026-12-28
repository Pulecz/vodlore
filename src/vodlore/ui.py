"""CLI output helpers (rich) - console singleton + progress factory.

The Console auto-degrades: piped / cron / NO_COLOR output is plain text, and
the Progress bar simply doesn't render off-TTY (the per-item lines printed via
progress.console still do), so logs stay clean without any gating here.
"""

from rich.console import Console
from rich.markup import escape  # noqa: F401 - re-exported for callers
from rich.progress import (BarColumn, MofNCompleteColumn, Progress, TextColumn,
                           TimeElapsedColumn, TimeRemainingColumn)
from rich.text import Text

console = Console()
_errors = Console(stderr=True)


def warn(msg):
    """One warning on stderr; its first word is yellow on a terminal, plain anywhere else."""
    _errors.print(Text.assemble(("warning:", "bold yellow"), f" {msg}"), soft_wrap=True)


def warn_missing(where, ids, then):
    """One line for all the videos a file names and the archive does not have."""
    ids = sorted(ids)
    if ids:
        warn(f"{where}: {len(ids)} video(s) not in the archive: {', '.join(ids[:5])}"
             f"{' ...' if len(ids) > 5 else ''}; {then}")


def progress():
    return Progress(
        TextColumn("{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
        console=console,
        disable=not console.is_terminal,  # piped/cron: per-item lines only, no bar frame
    )


def trunc(s, n=55):
    s = s or ""
    return s if len(s) <= n else s[: n - 3] + "..."


def human_size(nbytes):
    for unit in ("B", "KB", "MB", "GB"):
        if nbytes < 1024 or unit == "GB":
            return f"{nbytes:.0f} {unit}" if unit == "B" else f"{nbytes:.1f} {unit}"
        nbytes /= 1024
