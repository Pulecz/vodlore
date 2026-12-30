"""Whether an archive was opened on this computer before (D-199). An archive is more than data: its settings go to
yt-dlp, which has options that start programs, and a link in it leads the export wherever it points. For an own
archive all of that is wanted. So nothing of it is forbidden; the first command that fetches, writes or deletes asks
once whose archive this is.

The yes lies outside of the archive, or whoever packed it could pack the yes, too: one file for each archive in
~/.local/state/vodlore/trusted/, with its path in it."""

import hashlib
import os
import re
import shlex
import sys
import tomllib
from pathlib import Path

from . import archive, ui

MOST = 10                        # lines of one kind in the question
# What needs no line, from the first sign to the last. A program that reads addresses in its own way finds no other host in one of these.
YOUTUBE = re.compile(r"https://(((www|m|music)\.)?youtube\.com|youtu\.be)/[^\s\\]*")
HERE = re.compile(r"https?://(localhost|127\.0\.0\.1|\[::1\])(:[0-9]{1,5})?(/[^\s\\]*)?")
# The settings that do something with a file, a program or an address; a test holds this against archive.KNOWN_KEYS.
ASKED = {"ytdlp": {"extra_args", "cookies"}, "channel": {"urls"}, "translate": {"url"}, "parse": {"stopwords"}}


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
    def get(section, key):
        """The values of one setting: one, or those of a list."""
        value = raw.get(section).get(key) if isinstance(raw.get(section), dict) else None
        return value if isinstance(value, list) else [value] if value else []
    top = os.path.realpath(root)
    words = [w for w in get("parse", "stopwords") if os.path.commonpath([top, os.path.realpath(os.path.join(top, str(w).replace("\0", "?")))]) != top]
    return [*_lines("yt-dlp gets this option of its settings, and some options start programs", get("ytdlp", "extra_args")),
            *(["its settings name a file with cookies, and yt-dlp sends what stands in it"] if get("ytdlp", "cookies") else []),
            *_lines("yt-dlp opens an address that is not YouTube's", [u for u in get("channel", "urls") if not YOUTUBE.fullmatch(str(u))]),
            *_lines("what was said goes to another computer to be translated", [u for u in get("translate", "url") if not HERE.fullmatch(str(u))]),
            *_lines("a file outside of the folder is its list of words, and the site shows what stands in it", words),
            *_lines("a link that leads out of the folder", _leads_out(root))]


def _lines(kind, found):
    more = [f"{kind}: {len(found) - MOST} more"] if len(found) > MOST else []
    return [*(f"{kind}: {_shown(x)}" for x in found[:MOST]), *more]


def out_of_site(root):
    """[sentence] for the links by which a web server would hand out more than the site; nothing for an archive with a yes."""
    if known(root):
        return []
    site = Path(root) / "site"
    out = [f"site leads to {os.path.realpath(site)}"] if site.is_symlink() else []
    return _lines("every program on this computer could read what a link in the site leads to", [*out, *(f"site/{x}" for x in _leads_out(site))])


def ask(root, why=()):
    """Goes on when this archive was opened here before, or when a person says yes now; ends the program otherwise.
    `why`: sentences for a command that only reads and asks all the same."""
    if known(root):
        return
    where = os.path.realpath(root)
    said = [f"This archive was not opened on this computer yet: {_shown(where)}", *(f"  - {_shown(line)}" for line in why), *(f"  - {line}" for line in stands_out(root))]
    if not _terminal():
        raise SystemExit("\n".join([*said, "It can start programs and write files as you. If it is yours, or from somebody you trust, say so once:",
                                    f"  vodlore -C {_shown(shlex.quote(where))} trust"]))
    print("\n".join([*said, "It can start programs and write files as you. Is it yours, or from somebody you trust?"]), flush=True)
    try:
        answer = input("yes or no: ")
    except EOFError:
        answer = ""
    if answer.strip().lower() not in ("y", "yes"):
        raise SystemExit("Nothing was done." + ("" if why else " `vodlore search`, `status` and `serve` work without a yes."))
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
