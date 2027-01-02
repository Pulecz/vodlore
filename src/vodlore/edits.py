"""What the admin's desk writes, and how each change is taken back (D-129, DESIGN section 24).

Every change is made of entries: a block of a TOML file, a drawn line, a cut. The log
(`data/desk.json`, for this computer only) keeps for each change the entries that went and
came, and the text of its files from before. Taking a change back restores that text, byte for
byte, while nobody wrote the file since; after that it takes out what came and puts back what
went, and leaves everything else in the file as it is.

A text is written only when it can be read back and holds exactly what was asked.
"""

import contextlib, difflib, fcntl, hashlib, json, os, re, time, tomllib
from datetime import datetime
from pathlib import Path

from . import chapters, checks, collections, counters, diary, elsewhere, fixes, found, geo, goal, guess, ideas, moments, news, nights, overrides, people, places, recap, setup, sights, team, towns, travel, wishes
from .door import Refused

LOG = "data/desk.json"
KEEP = 300                       # changes the log remembers, of each group: hundreds of stays push nothing else out
TEAM, KEEP_TEAM = "team-", 5000   # the group of one person of the team is this and the number of their account; all of it can be taken back
LONG = 20_000                    # letters: of a longer file the log keeps only the lines that changed
UNSAFE = "{} is written in a way this page can not change safely. Nothing was changed; edit the file by hand."


# --- the kinds of files --------------------------------------------------------------------

class Blocks:
    """[[section]] blocks of a TOML file; every other line keeps its bytes."""

    def __init__(self, section, first, check):
        self.section, self.first, self.check = section, first, check
        self.head = re.compile(rf"^[ \t]*\[\[[ \t]*{section}[ \t]*\]\]", re.M)

    def entries(self, text):
        return tomllib.loads(text).get(self.section, [])

    def add(self, text, entry):
        text = text or self.first + "\n"
        return text + ("" if text.endswith("\n") else "\n") + "\n" + "\n".join(self.lines(entry)) + "\n"

    def lines(self, entry):
        return [f"[[{self.section}]]" + (f"  # {entry['#']}" if entry.get("#") else ""), *(f"{k} = {_value(v)}" for k, v in entry.items() if k != "#")]

    def take(self, text, entry):
        return self.takes(text, [entry])

    def takes(self, text, entries):
        """`text` without these blocks; the last one goes first, so the others stay where they are."""
        have, at = self.entries(text), [m.start() for m in self.head.finditer(text)]
        gone = []
        for entry in entries:
            n = next((n for n, e in enumerate(have) if e == entry and n not in gone), None)
            if n is None:
                raise ValueError                          # it is not there
            gone.append(n)
        for n in sorted(gone, reverse=True):
            before, _, rest = self.block(text, at[n])
            text = (before[:-1] if before.endswith("\n\n") else before) + "\n".join(rest)
        return text

    @staticmethod
    def block(text, at):
        """(what stands before the block that begins at `at`, its lines, the lines after it)"""
        body = text[at:].split("\n")
        end = next((i for i, line in enumerate(body[1:], 1) if line.lstrip().startswith("[")), len(body))
        while end > 1 and (not body[end - 1].strip() or body[end - 1].lstrip().startswith("#")):
            end -= 1                                      # a comment below belongs to what follows
        return text[:at], body[:end], body[end:]


class Placed(Blocks):
    """Blocks whose order the page shows: a changed one stays where it is, and so does each of
    its lines that says the same as before."""

    @staticmethod
    def pairs(drop, add):
        return [(drop[0], add[0])] if len(drop) == len(add) == 1 else []

    def swap(self, text, old, new):
        at = [m.start() for m in self.head.finditer(text)][self.entries(text).index(old)]
        before, lines, rest = self.block(text, at)
        out, left = lines[:1], dict(new)
        for line in lines[1:]:
            m = re.match(r"\s*(\w+)\s*=", line)
            if not m:
                out.append(line)
            elif m[1] in left:
                v = left.pop(m[1])
                out.append(line if v == old.get(m[1]) else f"{m[1]} = {_value(v)}")
        return before + "\n".join([*out, *(f"{k} = {_value(v)}" for k, v in left.items()), *rest])


class Members(Blocks):
    """data/collections/<slug>.toml: the trip's name and kind are one entry, each stream another.
    A changed entry stays where it is, with the comments around it. "#" of a new entry is the
    comment beside it and no part of it."""

    takes = None                 # its entries are not all blocks, so they go one by one
    NAMED = re.compile(r"#\s+(\d{4}-\d\d-\d\d|undated)\s")        # what `collection seed` writes below a stream

    def __init__(self):
        super().__init__("videos", "", collections.parse_text)

    def entries(self, text):
        raw = tomllib.loads(text)
        head = {k: raw[k] for k in ("title", "kind") if k in raw}
        return [*([head] if head else []), *raw.get("videos", [])]

    def add(self, text, entry):
        if "youtube_id" not in entry:
            return "".join(f"{k} = {_value(v)}\n" for k, v in entry.items()) + ("\n" + text if text else "")
        note = entry.get("#")
        lines = [f"{k} = {_value(v)}" + (f"  # {note}" if note and k == "youtube_id" else "") for k, v in entry.items() if k != "#"]
        return text.rstrip("\n") + "\n\n[[videos]]\n" + "\n".join(lines) + "\n"

    def _block(self, text, entry):
        n = tomllib.loads(text).get("videos", []).index(entry)
        return self.block(text, [m.start() for m in self.head.finditer(text)][n])

    def take(self, text, entry):
        if "youtube_id" not in entry:
            return setup.edited(text, {(k,): setup.DROP for k in entry})
        before, _, rest = self._block(text, entry)
        if rest and self.NAMED.match(rest[0]):
            rest = rest[1:]
        return (before[:-1] if before.endswith("\n\n") else before) + "\n".join(rest)

    def pairs(self, drop, add):
        return [(a, b) for a in drop for b in add if a.get("youtube_id") == b.get("youtube_id")]

    def swap(self, text, old, new):
        if "youtube_id" not in old:
            return setup.edited(text, {(k,): new.get(k, setup.DROP) for k in {**old, **new}})
        before, lines, rest = self._block(text, old)
        for k in ("day", "part"):
            i = next((i for i, line in enumerate(lines) if re.match(rf"\s*{k}\s*=", line)), None)
            if k not in new:
                if i is not None:
                    del lines[i]
            elif i is not None:
                lines[i] = re.sub(r"=\s*\d+", f"= {new[k]}", lines[i], count=1)
            else:                                     # below the last of the keys before it
                last = max(i for i, line in enumerate(lines) if re.match(r"\s*(youtube_id|day)\s*=", line))
                lines.insert(last + 1, f"{k} = {new[k]}")
        return before + "\n".join([*lines, *rest])


class Visits:
    """data/diary/places.toml: an entry is one country of one stream, {video, country, kind}; the kind
    "reject" is a country that the title names and nobody was in. "#" is the comment beside it."""

    first, check, sections = places.FIRST, staticmethod(places.parse), ("visit", "reject")
    head = re.compile(r"^[ \t]*\[\[[ \t]*(visit|reject)[ \t]*\]\]", re.M)

    def _blocks(self, text):
        """[(where it begins, its section, the block)] in the order of the file."""
        raw = tomllib.loads(text)
        left = {k: iter(raw.get(k, [])) for k in self.sections}
        return [(m.start(), m[1], next(left[m[1]])) for m in self.head.finditer(text)]

    @staticmethod
    def _entries(section, block):
        kind = block.get("kind", "stream") if section == "visit" else "reject"
        return [{"video": yid, "country": block["country"], "kind": kind} for yid in block["videos"]]

    def entries(self, text):
        return [e for _, section, block in self._blocks(text) for e in self._entries(section, block)]

    def takes(self, text, entries):
        gone = {_key(e) for e in entries}
        for at, section, block in reversed(self._blocks(text)):      # the last one first, so the others stay where they are
            have = self._entries(section, block)
            out = [e["video"] for e in have if _key(e) in gone]
            if not out:
                continue
            before, lines, rest = Blocks.block(text, at)
            if len(out) == len(have):
                text = (before[:-1] if before.endswith("\n\n") else before) + "\n".join(rest)
                continue
            body = "\n".join(lines)
            for yid in out:
                body, n = re.subn(rf'^[ \t]*"{yid}"[ \t]*,?[ \t]*(#[^\n]*)?\n', "", body, flags=re.M)
                if not n:                                 # several in one line
                    body = re.sub(rf',[ \t]*"{yid}"(?=[ \t]*\])|"{yid}"[ \t]*,?[ \t]*', "", body)
            text = before + "\n".join([body, *rest])
        return text

    def adds(self, text, entries):
        """One block for each country, as `vodlore places` writes them."""
        text, groups = text or self.first + "\n", {}
        for e in entries:
            groups.setdefault((e["kind"], e["country"]), []).append(e)
        out = [] if text.endswith("\n") else [""]
        for (kind, code), es in sorted(groups.items()):
            out += places.block("reject" if kind == "reject" else "visit", code, [(e["video"], e.get("#", "")) for e in es], "on the desk", kind)
        return text + "\n".join(out) + "\n"


class Towns(Visits):
    """data/diary/towns.toml: an entry is one town of one stream, {video, name, country, at}."""

    first, check, sections = towns.FIRST, staticmethod(towns.parse), ("town",)
    head = re.compile(r"^[ \t]*\[\[[ \t]*(town)[ \t]*\]\]", re.M)

    @staticmethod
    def _entries(_, block):
        return [{"video": yid, "name": block["name"], "country": block["country"], "at": list(map(float, block["at"]))}
                | ({"from": block["from"]} if block.get("from") else {}) for yid in block["videos"]]

    def adds(self, text, entries):
        text, groups = text or self.first + "\n", {}
        for e in entries:
            groups.setdefault((e["country"], e["name"], *e["at"], e.get("from", "")), []).append(e)
        out = [] if text.endswith("\n") else [""]
        for (code, name, *at, source), es in sorted(groups.items()):
            out += towns.block(name, code, at, [(e["video"], e.get("#", "")) for e in es], source or "on the desk", source)
        return text + "\n".join(out) + "\n"


class Ticks:
    """data/checks/<point>.toml: an entry is one stream that somebody looked at, {video, day, by, was}."""

    def __init__(self, point):
        self.point, self.first = point, checks.first(point)

    @staticmethod
    def check(text):
        checks.parse(text)

    @staticmethod
    def entries(text):
        return [{"video": yid, "day": day, "by": by, "was": was} for yid, (day, by, was) in checks.parse(text).items()]

    def takes(self, text, entries):
        return checks.changed(text, self.point, {}, {}, {e["video"] for e in entries})

    def adds(self, text, entries):
        return checks.changed(text, self.point, {e["video"]: (e["day"], e["by"], e["was"]) for e in entries}, {e["video"]: e.get("#", "") for e in entries})


class Lines:
    """What was drawn by hand, a GeoJSON file that only this page writes: the line of a whole day {"day", "line"}, a piece
    between two stops {"day", "from", "to", "by", "line"}, and the stops of a day {"day", "stops"} (D-278)."""

    first, check = "", staticmethod(lambda text: None)

    def entries(self, text):
        out = []
        for f in json.loads(text)["features"] if text else ():
            e = {k: f["properties"][k] for k in ("day", "from", "to", "by", "stops") if k in f["properties"]}
            out.append(e | ({"line": f["geometry"]["coordinates"]} if f["geometry"] else {}))
        return out

    def add(self, text, entry):
        return self._text(sorted([*self.entries(text), entry], key=lambda e: (e["day"], "from" in e, "stops" not in e)))

    def take(self, text, entry):
        have = self.entries(text)
        have.remove(entry)
        return self._text(have)

    @staticmethod
    def _text(entries):
        rows = [json.dumps({"type": "Feature", "properties": {"name": f"Day {e['day']}", **{k: v for k, v in e.items() if k != "line"}},
                            "geometry": {"type": "LineString", "coordinates": e["line"]} if "line" in e else None}) for e in entries]
        return "{\"type\": \"FeatureCollection\", \"features\": [\n" + ",\n".join(rows) + "\n]}\n" if rows else ""


class Cuts:
    """`cut` of the videos in overrides.toml; an entry is one stretch of one stream."""

    first = setup.FIRST

    @staticmethod
    def check(text):
        overrides.parse_text(text)

    def entries(self, text):
        out = []
        for yid, o in tomllib.loads(text).get("videos", {}).items():
            cut = o.get("cut", [])
            out += [{"video": yid, "cut": c} for c in (cut if isinstance(cut, list) else [cut])]
        return out

    def _with(self, text, yid, cuts):
        return setup.edited(text or self.first, {("videos", yid, "cut"): cuts or setup.DROP})

    def add(self, text, entry):
        have = [e["cut"] for e in self.entries(text) if e["video"] == entry["video"]]
        return self._with(text, entry["video"], [*have, entry["cut"]])

    def take(self, text, entry):
        have = [e["cut"] for e in self.entries(text) if e["video"] == entry["video"]]
        have.remove(entry["cut"])
        return self._with(text, entry["video"], have)


class Whole:
    """A file that comes and goes as a whole: a fan's map, or the list of streams that was made of it. The log
    keeps only its checksum; the text waits in `ready` until it is written."""
    first, ready = "\0", {}

    @classmethod
    def entry(cls, text):
        cls.ready[_sha(text)] = text
        return {"sha1": _sha(text)}

    @staticmethod
    def check(text):
        pass

    def entries(self, text):
        return [{"sha1": _sha(text)}] if text else []

    def take(self, text, entry):
        return ""

    def add(self, text, entry):
        if text or entry["sha1"] not in self.ready:
            raise ValueError("it is there already" if text else "this map has to be loaded again")
        return self.ready.pop(entry["sha1"])


class Field:
    """One key of the videos in overrides.toml; an entry is one stream with its value."""

    first, check = setup.FIRST, staticmethod(overrides.parse_text)

    def __init__(self, key):
        self.key = key

    def entries(self, text):
        return [{"video": yid, self.key: o[self.key]} for yid, o in overrides.parse_text(text)[0].items() if self.key in o]

    def add(self, text, entry):
        return setup.edited(text or self.first, {("videos", entry["video"], self.key): entry[self.key]})

    def take(self, text, entry):
        self.entries(text).index(entry)                  # ValueError: it is not there
        return setup.edited(text, {("videos", entry["video"], self.key): setup.DROP})


def _value(v):
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, str):
        return "\"" + "\\n".join(diary.quoted(line)[1:-1] for line in v.split("\n")) + "\""         # a text of the page "What's new" has lines
    return "[" + ", ".join(map(_value, v)) + "]" if isinstance(v, (list, tuple)) else repr(v)


KINDS = {
    "fix": Blocks("fix", "# Subtitles corrected by hand: \"Correcting subtitles\" in the manual.", fixes.parse),
    "private": Blocks("places", "# Private places, for the operator alone: \"Nights and private places\" in the manual.",
                      nights.parse_private),
    "place": Blocks("place", "# Places changed by hand: \"The map, drawn by hand\" in the manual.", geo.parse_hand),
    "moment": Blocks("moment", "# Chosen moments: \"Chosen moments\" in the manual.", moments.parse),
    "chapter": Blocks("chapter", "# Chapters corrected by hand: \"Chapters\" in the manual.", chapters.parse),
    "counter": Placed("counter", counters.FIRST, counters.parse), "count": Blocks("count", counters.FIRST, counters.parse),
    "challenge": Placed("challenge", recap.FIRST, recap.parse), "words": Placed("words", recap.FIRST, recap.parse),
    "goal": Blocks("goal", goal.FIRST, goal.parse), "own": Blocks("own", goal.FIRST, goal.parse), "never": Blocks("never", goal.FIRST, goal.parse),
    "sight": Blocks("sight", sights.FIRST, sights.parse), "picture": Blocks("picture", guess.FIRST, guess.parse),
    "idea": Placed("idea", ideas.FIRST, ideas.parse), "change": Placed("change", news.FIRST, news.parse), "answer": Placed("answer", news.FIRST, news.parse), "stream": Blocks("stream", elsewhere.FIRST, elsewhere.parse),
    "person": Blocks("person", team.FIRST, team.parse_team), "guest": Placed("guest", people.FIRST, people.parse),
    "trip": Placed("trip", found.FIRST, found.parse), "way": Blocks("came", travel.FIRST, travel.parse), "ride": Blocks("not", travel.FIRST, travel.parse), "wish": Blocks("wish", wishes.FIRST, wishes.parse), "visit": Visits(), "border": Blocks("border", places.FIRST, places.parse), "town": Towns(), **{f"tick {p}": Ticks(p) for p in checks.POINTS}, "line": Lines(), "whole": Whole(), "cut": Cuts(), "member": Members(), **{k: Field(k) for k in ("title", "date", "hidden")},
}
_YID, _SLUG = f"(?:{diary.KEY_RE.pattern})", "[a-z0-9-]{1,64}"
# The only files that a change of each kind writes. The log lies in the archive, and an archive can come from
# somebody else: without this, "Undo" writes or deletes whatever file its log names.
WHERE = {k: re.compile(v) for k, v in {
    **{k: re.escape(str(p)) for k, p in {
        "private": nights.FILE, "moment": moments.FILE, "counter": counters.FILE, "count": counters.FILE, "challenge": recap.FILE, "words": recap.FILE,
        "goal": goal.FILE, "own": goal.FILE, "never": goal.FILE, "sight": sights.FILE, "picture": guess.FILE, "idea": ideas.FILE, "change": news.FILE, "answer": news.FILE, "person": team.TEAM, "wish": wishes.FILE, "guest": people.FILE,
        "trip": found.FILE, "way": travel.FILE, "ride": travel.FILE, "visit": places.FILE, "border": places.FILE, "town": towns.FILE, "stream": elsewhere.FILE, "cut": overrides.FILE, "title": overrides.FILE, "date": overrides.FILE, "hidden": overrides.FILE,
        **{f"tick {p}": checks.DIR / f"{p}.toml" for p in checks.POINTS}}.items()},
    "fix": f"{fixes.DIR}/{_YID}[.]toml", "chapter": f"{chapters.DIR}/{_YID}[.]toml", "member": f"{collections.DIR}/{_SLUG}[.]toml",
    "place": f"{geo.DIR}/{_SLUG}/{re.escape(geo.HAND_PLACES)}", "line": f"{geo.DIR}/{_SLUG}/{re.escape(geo.HAND_LINES)}",
    "whole": f"{geo.DIR}/{_SLUG}/map-[A-Za-z0-9_-]{{1,16}}[.]kml|{collections.DIR}/{_SLUG}[.]toml"}.items()}
BROKEN = (collections._Broken, diary.Broken, geo.GeoError, nights.PrivateError, overrides._Broken, ValueError, KeyError, TypeError)


def _may(kind, name):
    """Whether a change of this kind may write this file."""
    return isinstance(kind, str) and isinstance(name, str) and kind in WHERE and WHERE[kind].fullmatch(name) is not None


# --- changing files ------------------------------------------------------------------------

def _text(path):
    try:
        return path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        return None
    except (UnicodeDecodeError, OSError) as e:
        raise Refused(409, f"{path.name} can not be read: {e}")


def _sha(text):
    return None if text is None else hashlib.sha1(text.encode()).hexdigest()


def _changed(kind, name, old, drop, add):
    """The text of a file after the change, None for a file that holds nothing any more."""
    k, text = KINDS[kind], old or ""

    def plain(e):
        return json.loads(json.dumps({x: v for x, v in e.items() if x != "#"}))
    try:
        want, drop, add = [plain(e) for e in k.entries(text)], [plain(e) for e in drop], list(add)
        for a, b in k.pairs(drop, add) if hasattr(k, "pairs") else ():
            text = k.swap(text, a, b)
            drop.remove(a)
            add.remove(b)
            want.remove(a)
            want.append(plain(b))
        for e in drop:
            want.remove(e)
        if getattr(k, "takes", None):
            text = k.takes(text, drop) if drop else text
        else:
            for e in drop:
                text = k.take(text, e)
        if hasattr(k, "adds"):
            text = k.adds(text, add) if add else text
        else:
            for e in add:
                text = k.add(text, e)
        want += [plain(e) for e in add]
        k.check(text)
        have = json.loads(json.dumps(k.entries(text)))
    except BROKEN as e:
        raise Refused(409, f"{name}: {e}. Nothing was changed." if str(e) else UNSAFE.format(name))
    except IndexError:                                   # fewer [[blocks]] than entries: some stand in one line
        raise Refused(409, UNSAFE.format(name))
    if sorted(map(_key, have)) != sorted(map(_key, want)):
        raise Refused(409, UNSAFE.format(name))
    if not have and text.strip() == k.first.strip():     # only the line that this page once put on top
        return None
    return text or None


def _patch(old, new):
    """[[from, to, lines]]: what makes `old` out of `new` again, the last place first."""
    a, b = new.splitlines(keepends=True), old.splitlines(keepends=True)
    # most of a long file is the same at both ends, and looking for it in the middle took half a second
    head = next((n for n, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    tail = next((n for n, (x, y) in enumerate(zip(a[:head - 1 if head else None:-1], b[:head - 1 if head else None:-1])) if x != y), min(len(a), len(b)) - head)
    some = difflib.SequenceMatcher(None, a[head:len(a) - tail], b[head:len(b) - tail], autojunk=False).get_opcodes()
    return [[head + i, head + j, b[head + k:head + n]] for tag, i, j, k, n in reversed(some) if tag != "equal"]


def _before(f, now):
    """The text of a file before the change `f` of the log, while `now` is what the change made of it; else None."""
    if f["before"] is False or _sha(now) != f["after"]:
        return None
    if not isinstance(f["before"], list):
        return f["before"] or ""
    lines = (now or "").splitlines(keepends=True)
    for i, j, old in f["before"]:
        lines[i:j] = old
    return "".join(lines)


def _key(entry):
    return json.dumps(entry, sort_keys=True)


def _put(files):
    """{path: text or None} on the disk; each file is the old one or the new one, never half."""
    ready = []
    try:
        for path, text in files.items():
            if text is None:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f".{path.name}.desk-{os.getpid()}")
            mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
            ready.append((tmp, path))
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
            with open(fd, "wb") as f:
                f.write(text.encode())
                f.flush()
                os.fsync(f.fileno())
        for tmp, path in ready:
            os.replace(tmp, path)
        for path, text in files.items():
            if text is None:
                path.unlink(missing_ok=True)
    except OSError as e:
        raise Refused(409, f"Not everything was saved: {e.strerror} ({e.filename}).")
    finally:
        for tmp, _ in ready:
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)


class Newer(Refused):
    """Something newer stands where the change was."""


class Edits:
    """The changes of one archive."""

    def __init__(self, root):
        self.root = Path(root)

    def log(self):
        return self._read()["changes"]

    def left(self):
        """The questions the operator put aside, for example "video:second" of takeout.asks."""
        return self._read()["left"]

    @contextlib.contextmanager
    def _alone(self):
        """The desk and a command can both write; one after the other, or the log loses a change."""
        (self.root / LOG).parent.mkdir(parents=True, exist_ok=True)
        at = os.open((self.root / LOG).parent, os.O_RDONLY)
        try:
            fcntl.flock(at, fcntl.LOCK_EX)
            yield
        finally:
            os.close(at)

    def leave(self, key, aside=True):
        with self._alone():
            self._leave(key, aside)

    def _leave(self, key, aside):
        have = self._read()
        self._keep({}, have["changes"], [*(k for k in have["left"] if k != key), *([key] if aside else [])])

    def _read(self):
        try:
            return {"changes": [], "left": [], "settled": []} | json.loads((self.root / LOG).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"changes": [], "left": [], "settled": []}
        except (OSError, ValueError, TypeError):
            raise Refused(409, f"{LOG} can not be read. Move it away: your changes stay, only taking them back is lost.")

    def _keep(self, files, log, left=None, settle=()):
        have = self._read()
        # an answer to a suggestion outlives the change it was, or it would be asked again
        stay, count = [], {}
        for i in reversed(log):
            group = count[i.get("group")] = count.get(i.get("group"), 0) + 1
            stay += [i] if group <= (KEEP_TEAM if str(i.get("group")).startswith(TEAM) else KEEP) else []
        kept = {i["id"] for i in stay}
        settled = [*have["settled"], *settle, *(i["answer"] for i in log if i["id"] not in kept and i.get("answer") and not i["undone"])]
        said = {"changes": stay[::-1], "left": have["left"] if left is None else left, "settled": settled}
        _put({**files, self.root / LOG: json.dumps(said, ensure_ascii=False, indent=0) + "\n"})

    def answered(self):
        """The keys of the suggestions that were accepted or refused (inbox.py). One change can answer several."""
        have = self._read()
        return {k for a in (*have["settled"], *(i["answer"] for i in have["changes"] if i.get("answer") and not i["undone"])) for k in a.split("\n")}

    def undone(self):
        """The keys of those whose change was taken back again."""
        return {k for i in self.log() if i.get("answer") and i["undone"] for k in i["answer"].split("\n")}

    def make(self, what, changes, index=False, answer=None, group=None, voice=None):
        """Write `changes` = [(kind, path below the archive, [entries that go], [that come])] as
        one change that is called `what`. `index`: the site shows it only after an index.
        `answer`: the suggestion it answers; one that is refused changes no file. `voice`: the name of whose yes
        of the team it has, for the list of what one person changed; it is right when they are off the team, too."""
        with self._alone():
            return self._make(what, changes, index, answer, group, voice)

    def _make(self, what, changes, index, answer, group, voice):
        files, told = {}, []
        for kind, name, drop, add in changes:
            if not _may(kind, str(name)):
                raise ValueError(f"{kind} writes no file {name}")
            path = self.root / name
            old = files[path] if path in files else _text(path)
            files[path] = _changed(kind, name, old, drop, add)
            before = _patch(old, files[path] or "") if old and len(old) > LONG else old
            told.append({"kind": kind, "path": str(name), "before": before, "after": _sha(files[path]), "drop": drop, "add": add})
        log = self.log()
        item = {"id": 1 + max((i["id"] for i in log), default=0), "at": time.time(), "undone": None, "what": what,
                "index": index, "files": told} | ({"answer": answer} if answer else {}) | ({"group": group} if group else {}) | ({"voice": voice} if voice else {})
        self._keep(files, [*log, item])
        return item

    def undo(self, ids):
        """Take these changes back, the newest first: all of them or none. -> the paths of their files."""
        with self._alone():
            self._undo(ids)
            return {f["path"] for i in self.log() if i["id"] in ids for f in i["files"]}

    def _undo(self, ids):
        log = self.log()
        files = {}
        for item in sorted((i for i in log if i["id"] in ids and not i["undone"]), key=lambda i: -i["id"]):
            self._reverse(item, files)
            item["undone"] = time.time()
        self._keep(files, log)

    def _reverse(self, item, files):
        """`files` = {path: text} as they are without this change."""
        for f in reversed(item["files"]):                   # one change may write a file twice
            if not _may(f["kind"], f["path"]):
                raise Refused(409, f"{LOG} names a file that no change of the desk writes. Nothing was taken back. Is this archive from somebody else?")
            path = self.root / f["path"]
            now = files[path] if path in files else _text(path)
            if f["before"] is None and _sha(now) == f["after"]:
                files[path] = None                          # there was no such file
                continue
            if (old := _before(f, now)) is not None:
                files[path] = old
                continue
            try:
                files[path] = _changed(f["kind"], f["path"], now, f["add"], f["drop"])
            except Refused:
                raise Newer(409, f"\"{item['what']}\" can not be taken back alone: something newer stands in its place "
                                 f"in {f['path']}. Take the newer change back first.")

    def of(self, group):
        """The changes of a group that still hold, the newest first; not those that changed nothing."""
        return [i for i in reversed(self.log()) if i.get("group") == group and i["files"] and not i["undone"]]

    def team_fixes(self):
        """{youtube id: {Fix}} of the corrected subtitles that somebody of the team made and that hold."""
        out = {}
        for f in (f for i in self.log() if str(i.get("group")).startswith(TEAM) and not i["undone"] for f in i["files"] if f["kind"] == "fix"):
            out.setdefault(Path(f["path"]).stem, set()).update(map(fixes.one, f["add"]))
        return out

    def take_back(self, group, ids=None):
        """All of a group, or `ids` of it, the newest first (D-240). What something newer stands on stays as it is, and the
        rest goes. Nobody is asked about any of it again. -> ([what went], [what stayed]), as items of the log."""
        with self._alone():
            log, files, went, stayed = self.log(), {}, [], []
            for item in sorted((i for i in log if i.get("group") == group and not i["undone"] and (ids is None or i["id"] in ids)), key=lambda i: -i["id"]):
                trial = dict(files)                         # a change of three files goes as a whole, or stays
                try:
                    self._reverse(item, trial)
                except Newer:
                    stayed.append(item)
                    continue
                files, item["undone"] = trial, time.time()
                went.append(item)
            self._keep(files, log, settle=[i["answer"] for i in went if i.get("answer")])
        return went, stayed

    def today(self, now=None):
        """The changes of today that still hold, the newest first."""
        day = datetime.fromtimestamp(now or time.time()).date()
        return [i for i in reversed(self.log()) if not i["undone"] and datetime.fromtimestamp(i["at"]).date() == day]

    def waiting(self, runs):
        """The changes the site does not show yet. `runs` = {"index"|"export": (began, began of
        the index before it)}: a change is on the site when an export began after it, and for a
        subtitle an index before that export."""
        began, of_index = runs.get("export", (0, 0))

        def reached(item, t):
            return t is not None and t < ((of_index or 0) if item["index"] else began)
        return [i for i in self.log() if i["files"] and (reached(i, i["at"]) and not reached(i, i["undone"])) == bool(i["undone"])]


def runs(conn):
    return {what: (began, of_index) for what, began, of_index in conn.execute("SELECT what, began, of_index FROM runs")}

