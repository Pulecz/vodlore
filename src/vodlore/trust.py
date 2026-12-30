"""Whether an archive was opened on this computer before (D-199). An archive is more than data: its settings go to
yt-dlp, which has options that start programs, and a link in it leads the export wherever it points. For an own
archive all of that is wanted. So nothing of it is forbidden; the first command that fetches, writes or deletes asks
once whose archive this is.

The yes lies outside of the archive, or whoever packed it could pack the yes, too: one file for each archive in
~/.local/state/vodlore/trusted/, with its path in it."""

import hashlib
import os
import shlex
import sys
import tomllib
from pathlib import Path

from . import archive, ui

MOST = 10                        # lines of one kind in the question


def _file(root):
    state = os.environ.get("XDG_STATE_HOME", "")
    if not os.path.isabs(state):             # as the rule for this variable says; a relative one would lie in the archive
        state = Path.home() / ".local/state"
    return Path(state) / "vodlore/trusted" / hashlib.sha256(os.fsencode(os.path.realpath(root))).hexdigest()


def known(root):
    return _file(root).is_file()


def remember(root):
    path = _file(root)
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.write_bytes(os.fsencode(os.path.realpath(root)) + b"\n")
    except OSError as e:
        ui.warn(f"{path}: the answer could not be kept ({e.strerror}), so the next command asks again")


def forget(root):
    _file(root).unlink(missing_ok=True)


def _terminal():
    return sys.stdin is not None and sys.stdin.isatty()


def _shown(text):
    """Words of the archive in the question: without signs that do something on a screen, and short."""
    text = "".join(c if c.isprintable() else "?" for c in str(text))
    return text if len(text) <= 200 else text[:197] + "..."


def _leads_out(root):
    """Every link in the archive that ends outside of it."""
    top, out = os.path.realpath(root), []
    left = [top]
    while left:
        try:
            entries = list(os.scandir(left.pop()))
        except OSError:
            continue
        for e in entries:
            if e.is_symlink():
                to = os.path.realpath(e.path)
                if os.path.commonpath([top, to]) != top:
                    out.append(f"{os.path.relpath(e.path, top)} leads to {to}")
            elif e.is_dir(follow_symlinks=False):
                left.append(e.path)
    return sorted(out)


def stands_out(root):
    """[sentence]: what an archive of somebody else would hardly need, and what does something here."""
    try:
        raw = tomllib.loads((Path(root) / archive.CONFIG_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}                                             # load_config says what is wrong with it
    part = {k: raw.get(k) if isinstance(raw.get(k), dict) else {} for k in ("ytdlp", "channel", "translate")}
    out = []
    if args := part["ytdlp"].get("extra_args"):
        out.append(f"yt-dlp gets options of its settings, and some options start programs: {_shown(args)}")
    if part["ytdlp"].get("cookies"):
        out.append("its settings name a file with cookies, and yt-dlp sends what stands in it")
    urls = part["channel"].get("urls") or []
    odd = [u for u in (urls if isinstance(urls, list) else [urls]) if not str(u).startswith("https://")]
    if (url := part["translate"].get("url")) and not str(url).startswith(("https://", "http://localhost:", "http://127.0.0.1:")):
        odd.append(url)
    for kind, found in (("an address that does not begin with https://", odd), ("a link that leads out of the folder", _leads_out(root))):
        out += [f"{kind}: {_shown(x)}" for x in found[:MOST]]
        if len(found) > MOST:
            out.append(f"{kind}: {len(found) - MOST} more")
    return out


def ask(root):
    """Goes on when this archive was opened here before, or when a person says yes now; ends the program otherwise."""
    if known(root):
        return
    where = os.path.realpath(root)
    said = [f"This archive was not opened on this computer yet: {_shown(where)}", *(f"  - {line}" for line in stands_out(root))]
    if not _terminal():
        raise SystemExit("\n".join([*said, "It can start programs and write files as you. If it is yours, or from somebody you trust, say so once:",
                                    f"  vodlore -C {_shown(shlex.quote(where))} trust"]))
    print("\n".join([*said, "It can start programs and write files as you. Is it yours, or from somebody you trust?"]), flush=True)
    try:
        answer = input("yes or no: ")
    except EOFError:
        answer = ""
    if answer.strip().lower() not in ("y", "yes"):
        raise SystemExit("Nothing was done. `vodlore search`, `status` and `serve` work without a yes.")
    remember(root)


def command(root, forgotten=False):
    """`vodlore trust`: the same question, asked on purpose; without a terminal the command is the answer."""
    if forgotten:
        forget(root)
        print("Forgotten: the next command that writes asks again.")
        return
    if known(root):
        print("This archive was opened on this computer before.")
    elif _terminal():
        ask(root)
        return
    else:
        remember(root)
        print("Trusted from now on.")
    for line in stands_out(root):
        print(f"  - {line}")
