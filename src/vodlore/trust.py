"""Whether an archive was opened on this computer before (D-199). An archive is more than data: its settings go to
yt-dlp, which has options that start programs, and a link in it leads the export wherever it points. For an own
archive all of that is wanted. So nothing of it is forbidden; the first command that fetches, writes or deletes asks
once whose archive this is.

The yes lies outside of the archive, or whoever packed it could pack the yes, too: one file for each archive in
~/.local/state/vodlore/trusted/, with its path in it."""

import contextlib
import hashlib
import os
import re
import shlex
import sqlite3
import sys
from pathlib import Path

from . import archive, db, ui

MOST = 10                        # lines of one kind in the question, where every one of them is as bad as the next
WIDE = 160                       # signs of one line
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
    """Words of the archive in the question: without signs that do something on a screen. Nothing is cut off, for the
    part that is left out is where somebody would hide something."""
    return "".join(c if c.isprintable() else "?" for c in str(text))


def _folded(line):
    """A long line of the question over several lines, so that no terminal leaves out its end."""
    return "\n      ".join(line[i:i + WIDE] for i in range(0, len(line), WIDE))


def _leads_out(root):
    """(every link in this folder that ends outside of it, every folder in it that can not be listed). Such a
    folder still opens what is in it to whoever knows the name, so a link there is there."""
    top, out, shut = os.path.realpath(root), [], []
    left = [top]
    while left:
        here = left.pop()
        try:
            entries = list(os.scandir(here))
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError:
            shut.append(os.path.relpath(here, top))
            continue
        for e in entries:
            if e.is_symlink():
                to = os.path.realpath(e.path)
                if os.path.commonpath([top, to]) != top:
                    out.append(f"{os.path.relpath(e.path, top)} leads to {to}")
            elif e.is_dir(follow_symlinks=False):
                left.append(e.path)
    return sorted(out), sorted(shut)


def stands_out(root):
    """[sentence]: what an archive of somebody else would hardly need, and what does something here."""
    try:
        raw = archive.read_settings(Path(root) / archive.CONFIG_NAME)
    except (OSError, ValueError):
        raw = {}                                             # load_config says what is wrong with it
    def get(section, key):
        """The values of one setting: one, or those of a list."""
        value = raw.get(section).get(key) if isinstance(raw.get(section), dict) else None
        return value if isinstance(value, list) else [value] if value else []
    top = os.path.realpath(root)
    links, shut = _leads_out(root)
    words = [w for w in get("parse", "stopwords") if os.path.commonpath([top, os.path.realpath(os.path.join(top, str(w).replace("\0", "?")))]) != top]
    videos, unread = _videos(root)
    # every option and every folder: whoever wrote them chose the order, too
    return [*_lines("yt-dlp gets this option of its settings, and some options start programs", get("ytdlp", "extra_args"), None),
            *(["its settings name a file with cookies, and yt-dlp sends what stands in it"] if get("ytdlp", "cookies") else []),
            *_lines("yt-dlp opens an address that is not YouTube's", [u for u in get("channel", "urls") if not YOUTUBE.fullmatch(str(u))]),
            *_lines("what was said goes to another computer to be translated", [u for u in get("translate", "url") if not HERE.fullmatch(str(u))]),
            *_lines("a file outside of the folder is its list of words, and the site shows what stands in it", words),
            *_lines("the list of the team and the ideas go to this address", _team(root)),
            *_lines("clips are cut out of videos in a folder outside of this one", videos, None),
            *_lines("nobody could look where its videos lie", [unread] if unread else []),
            *_lines("a folder that can not be listed, so nobody knows whether a link in it leads out", shut),
            *_lines("a link that leads out of the folder", links)]


def _lines(kind, found, most=MOST):
    more = [f"{kind}: {len(found) - most} more"] if most and len(found) > most else []
    return [*(f"{kind}: {_shown(x)}" for x in found[:most]), *more]


def _videos(root):
    """([folder outside of this one that has a video of it], why the database could not be asked). A clip is cut out of
    such a file, and a clip can be on the site. The database is read as it lies there, of whatever version it is."""
    top, found, why = os.path.realpath(root), [], None
    try:
        of = archive.read_settings(Path(root) / "data/overrides.toml").get("videos", {})
        found += [o["local_path"] for o in of.values() if isinstance(o, dict) and isinstance(o.get("local_path"), str)] if isinstance(of, dict) else []
    except (OSError, ValueError):
        pass                                                 # every command says what is wrong with it
    path = Path(root) / "archive.db"
    try:
        if path.is_file():
            with contextlib.closing(db._still(path)[0]) as conn:
                found += [p for (p,) in conn.execute("SELECT DISTINCT local_path FROM videos WHERE local_path IS NOT NULL")]
            why = "archive.db was not closed the last time" if db.unfinished(path) else None
    except (SystemExit, sqlite3.Error) as e:
        why = _shown(e)
    real = (os.path.realpath(archive.video_file(top, str(p).replace("\0", "?"))) for p in found)
    return sorted({os.path.dirname(p) for p in real if os.path.commonpath([top, p]) != top}), why


def _team(root):
    """[the address that gets the list of the team and the ideas]"""
    try:
        site = archive.read_settings(Path(root) / "data/sending/key.toml").get("site")
    except (OSError, ValueError):                            # sending says what is wrong with it, and goes nowhere
        return []
    return [site] if site else []


def out_of_site(root):
    """[sentence] for the links by which a web server would hand out more than the site; nothing for an archive with a yes."""
    if known(root):
        return []
    site = Path(root) / "site"
    out = [f"site leads to {os.path.realpath(site)}"] if site.is_symlink() else []
    links, shut = _leads_out(site)
    return [*_lines("a folder of the site that can not be listed, and every program on this computer could read what a link in it leads to", [os.path.normpath(f"site/{x}") for x in shut]),
            *_lines("every program on this computer could read what a link in the site leads to", [*out, *(f"site/{x}" for x in links)])]


def ask(root, why=()):
    """Goes on when this archive was opened here before, or when a person says yes now; ends the program otherwise.
    `why`: sentences for a command that only reads and asks all the same."""
    if known(root):
        return
    where = os.path.realpath(root)
    said = [f"This archive was not opened on this computer yet: {_shown(where)}", *(f"  - {_folded(_shown(line))}" for line in (*why, *stands_out(root)))]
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
        print(f"  - {_folded(line)}")
