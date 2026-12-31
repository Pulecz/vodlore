"""What `vodlore --help`, `vodlore --help all` and the manual page say (D-249). One table has all of the commands, each with one
line; the options come from the parser itself. `python -m vodlore.usage` prints the manual page."""

import argparse
import re
import sys
import textwrap

from . import __version__

GROUPS = (
    ("Every day", (
        ("update", "get what is new, index it and make the site"),
        ("status", "how far the archive is, in numbers"),
        ("admin", "correct and add things on a page in your browser"),
        ("export", "make the site again, after a change"),
        ("serve", "look at the site on this computer"))),
    ("Find and cut", (
        ("search", "every place where a word was said, with its second"),
        ("videos", "list the videos by title and time"),
        ("super", "one video of all the places where a word was said"),
        ("subs", "clean subtitle files, SRT or VTT"))),
    ("Begin", (
        ("init", "make a new archive in an empty folder"),
        ("setup", "choose channel, looks and buttons on a page in your browser"),
        ("check", "is everything in order: settings, files, database, tools"),
        ("trust", "say that this archive is yours; asked once on each computer"))),
    ("The steps of update, one at a time", (
        ("discover", "look at the channel for new and removed videos"),
        ("fetch", "get the details and subtitles of new videos"),
        ("index", "read the subtitles into the word store"))),
    ("More to read and to see", (
        ("ingest", "take in videos that lie in a folder already"),
        ("listen", "write down what is said in streams without subtitles"),
        ("translate", "translate subtitles with a local model"),
        ("pictures", "get the small picture of each video"),
        ("compare", "what VODFrogs knows and this archive does not"))),
    ("Countries, trips and the map", (
        ("places", "the countries that were visited"),
        ("collection", "trips, series and tags"),
        ("geo", "routes and places of a trip"),
        ("tiles", "cut the tiles of the map"),
        ("recap", "what the page of a trip tells"))),
    ("Moments", (
        ("moments", "add a chosen moment"),
        ("clips", "make the own clips of chosen moments"),
        ("twitch", "find what viewers clipped, as proposals"),
        ("read", "let a local model find what happened in a stream"))),
    ("Care", (
        ("todo", "which videos nobody has looked at yet"),
        ("takeout", "find what should not be on the site"),
        ("suggestions", "take in suggestions from another program"))),
    ("Programs for your server", (
        ("receive", "what people send to the site"),
        ("live", "say on the site when the channel is live"))),
)
SHORT = ("Every day", "Find and cut", "Begin")           # what `--help` shows
WHAT = "the streams of one channel as a site: every video, every word said, every place"
MORE = "vodlore --help, or vodlore --help all for every command"
WIDE = 100
FILES = (("vodlore.toml", "the settings; `vodlore check` says what is wrong in them"),
         ("archive.db", "the videos and their words; keep a copy of it"),
         ("data/", "subtitles, pictures, and what was written by hand"),
         ("site/", "the site, made new by `vodlore export`"))


class Parser(argparse.ArgumentParser):
    """A wrong word or option gets one line that says what is wrong, and one that names the help."""

    def __init__(self, *args, **more):
        super().__init__(*args, **{"suggest_on_error": True} | more)

    def error(self, message):
        what = re.sub(r"^argument cmd: ", "", re.sub(r" ?\(choose from .*\)$", "", message)) if self.prog == "vodlore" else message
        self.exit(2, f"{self.prog}: {what}\n{MORE if self.prog == 'vodlore' else f'{self.prog} --help'}\n")


class Help(argparse.Action):
    """`--help`, `--help all`, `--help COMMAND`."""

    def __call__(self, parser, _, about, __=None):
        if about in (None, "all"):
            print(text(parser, about == "all"), end="")
        elif about in (every := commands(parser)):
            every[about].print_help()
        else:
            parser.error(f"no command is named {about!r}")
        parser.exit()


def parser():
    """The parser of the program itself, without its commands."""
    ap = Parser(prog="vodlore", add_help=False)
    ap.add_argument("-h", "--help", action=Help, nargs="?", metavar="all|COMMAND", help="the everyday commands; all of them; or one with its options")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}", help="which version this is")
    ap.add_argument("-C", metavar="DIR", dest="chdir", help="the folder of the archive, when you are not in it")
    return ap


def commands(ap):
    """{name: its parser}, in the order in which they were made."""
    return next((a.choices for a in ap._actions if isinstance(a, argparse._SubParsersAction)), {})


def described(ap):
    """Each command says at the top of its own help what the list above it says."""
    for a in ap._actions:
        if isinstance(a, argparse._SubParsersAction):
            for one in a._choices_actions:
                a.choices[one.dest].description = a.choices[one.dest].description or one.help
            for below in a.choices.values():
                described(below)
    return ap


def _line(name, what, room=13):
    return textwrap.fill(what, WIDE, initial_indent=f"  {name:<{room - 2}} ", subsequent_indent=" " * (room + 1))


def text(ap, every=False):
    """The everyday commands on one screen, or all of them in their groups."""
    out = [f"vodlore {__version__}: {WHAT}", "", "vodlore [-C DIR] COMMAND [...]"]
    for group, rows in GROUPS:
        if every or group in SHORT:
            out += ["", group]
            for name, what in rows:
                below = list(commands(commands(ap)[name])) if every and name in commands(ap) else []
                out.append(_line(name, f"{what}: {', '.join(below)}" if below else what))
    out += ["", "Options", _line("-C DIR", "the folder of the archive, when you are not in it"), _line("--version", "which version this is")]
    if not every:
        out.append(_line("--help all", "every command"))
    out += [_line("--help NAME", "one command with its options, for example: vodlore --help search"), "", "The whole manual: man vodlore, and /usr/share/doc/vodlore/MANUAL.md"]
    return "\n".join(out) + "\n"


def _roff(s):
    s = " ".join(str(s).split()).replace("\\", "\\e").replace("-", "\\-")
    return re.sub(r"`([^`]*)`", r"\\fB\1\\fR", f"\\&{s}" if s[:1] in ".'" else s)


def _options(ap):
    out = []
    for a in ap._actions:
        if a.help == argparse.SUPPRESS or isinstance(a, (argparse._SubParsersAction, argparse._HelpAction)):
            continue
        name = a.metavar or ("|".join(map(str, a.choices)) if a.choices else a.dest.upper() if a.option_strings else a.dest)
        takes = "" if a.nargs == 0 else f" {name}" if a.option_strings else name
        head = ", ".join(f"\\fB{_roff(o)}\\fR" for o in a.option_strings) + (f"\\fI{_roff(takes.strip())}\\fR" if not a.option_strings else f" \\fI{_roff(takes.strip())}\\fR" if takes else "")
        out += [".TP", head, _roff((a.help or "") % {**vars(a), "prog": ap.prog}) or "\\&"]
    return out


def _command(name, what, ap):
    """A command with its options, then each of those below it."""
    out = [".SS", f"vodlore {_roff(name)}"] if what is None else [".SS", f"vodlore {_roff(name)}", _roff(what[0].upper() + what[1:] + ".")]
    if ap.description and ap.description != what:
        out += [".PP", _roff(ap.description[0].upper() + ap.description[1:].rstrip(".") + ".")]
    out += _options(ap)
    for below, one in commands(ap).items():
        out += _command(f"{name} {below}", None, one)
    return out


def manual(ap):
    """The manual page. It has no version and no date in it, so it changes only when a command does."""
    out = ['.\\" Written by `make man` out of src/vodlore/usage.py and the parser: change those.', '.TH VODLORE 1 "" "vodlore" "User Commands"',
           ".SH NAME", f"vodlore \\- {_roff(WHAT)}", ".SH SYNOPSIS", ".B vodlore", "[\\fB\\-C\\fR \\fIDIR\\fR] \\fICOMMAND\\fR [...]", ".SH DESCRIPTION",
           _roff("vodlore keeps the streams of one YouTube channel in a folder: their titles, their subtitles, where they were, and a site that finds every word in them. "
                 "`vodlore update` does the daily work. Every other command is one part of it, or something that you do by hand."), ".SH OPTIONS", *_options(ap), ".SH COMMANDS"]
    for group, rows in GROUPS:
        out += [".SS", _roff(group)]
        for name, what in rows:
            out += [".TP", f"\\fB{name}\\fR", _roff(what[0].upper() + what[1:] + ".")]
    out.append(".SH THE COMMANDS WITH THEIR OPTIONS")
    every = commands(ap)
    for _, rows in GROUPS:
        for name, what in rows:
            out += _command(name, what, every[name])
    out.append(".SH FILES")
    for name, what in FILES:
        out += [".TP", f"\\fI{_roff(name)}\\fR", _roff(what[0].upper() + what[1:] + ".")]
    return "\n".join([*out, ".SH SEE ALSO", _roff("The whole manual with its examples: /usr/share/doc/vodlore/MANUAL.md. The first steps: /usr/share/doc/vodlore/TUTORIAL.md."), ""])


if __name__ == "__main__":
    from .cli import parser as whole
    sys.stdout.write(manual(whole()))
