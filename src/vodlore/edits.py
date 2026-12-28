"""What the admin's desk writes, and how each change is taken back (D-129, DESIGN section 24).

Every change is made of entries: a block of a TOML file, a drawn line, a cut. The log
(`data/desk.json`, for this computer only) keeps for each change the entries that went and
came, and the text of its files from before. Taking a change back restores that text, byte for
byte, while nobody wrote the file since; after that it takes out what came and puts back what
went, and leaves everything else in the file as it is.

A text is written only when it can be read back and holds exactly what was asked.
"""

import contextlib, hashlib, json, os, re, time, tomllib
from datetime import datetime
from pathlib import Path

from . import chapters, collections, counters, diary, fixes, geo, moments, nights, overrides, recap, setup
from .door import Refused

LOG = "data/desk.json"
KEEP = 300                       # changes the log remembers
LONG = 20_000                    # letters: a longer file is not copied into the log with each change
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
        return [f"[[{self.section}]]", *(f"{k} = {_value(v)}" for k, v in entry.items())]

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


class Lines:
    """The days drawn by hand, a GeoJSON file that only this page writes."""

    first, check = "", staticmethod(lambda text: None)

    def entries(self, text):
        return [{"day": f["properties"]["day"], "line": f["geometry"]["coordinates"]}
                for f in json.loads(text)["features"]] if text else []

    def add(self, text, entry):
        return self._text(sorted([*self.entries(text), entry], key=lambda e: e["day"]))

    def take(self, text, entry):
        have = self.entries(text)
        have.remove(entry)
        return self._text(have)

    @staticmethod
    def _text(entries):
        rows = [json.dumps({"type": "Feature", "properties": {"name": f"Day {e['day']}", "day": e["day"]},
                            "geometry": {"type": "LineString", "coordinates": e["line"]}}) for e in entries]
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
        return diary.quoted(v)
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
    "line": Lines(), "cut": Cuts(), "member": Members(), **{k: Field(k) for k in ("title", "date", "hidden")},
}
BROKEN = (collections._Broken, diary.Broken, geo.GeoError, nights.PrivateError, overrides._Broken, ValueError, KeyError, TypeError)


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
        for e in add:
            text = k.add(text, e)
            want.append(plain(e))
        k.check(text)
        have = json.loads(json.dumps(k.entries(text)))
    except BROKEN as e:
        raise Refused(409, f"{name}: {e}. Nothing was changed." if str(e) else UNSAFE.format(name))
    if sorted(map(_key, have)) != sorted(map(_key, want)):
        raise Refused(409, UNSAFE.format(name))
    if not have and text.strip() == k.first.strip():     # only the line that this page once put on top
        return None
    return text or None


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
            mode = path.stat().st_mode & 0o777 if path.exists() else 0o600 if path.name in ("desk.json", "private.toml") else 0o644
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


class Edits:
    """The changes of one archive."""

    def __init__(self, root):
        self.root = Path(root)

    def log(self):
        return self._read()["changes"]

    def left(self):
        """The questions the operator put aside, for example "video:second" of takeout.asks."""
        return self._read()["left"]

    def leave(self, key, aside=True):
        have = self._read()
        self._keep({}, have["changes"], [*(k for k in have["left"] if k != key), *([key] if aside else [])])

    def _read(self):
        try:
            return {"changes": [], "left": [], "settled": []} | json.loads((self.root / LOG).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"changes": [], "left": [], "settled": []}
        except (OSError, ValueError, TypeError):
            raise Refused(409, f"{LOG} can not be read. Move it away: your changes stay, only taking them back is lost.")

    def _keep(self, files, log, left=None):
        have = self._read()
        # an answer to a suggestion outlives the change it was, or it would be asked again
        settled = [*have["settled"], *(i["answer"] for i in log[:-KEEP] if i.get("answer") and not i["undone"])]
        said = {"changes": log[-KEEP:], "left": have["left"] if left is None else left, "settled": settled}
        _put({**files, self.root / LOG: json.dumps(said, ensure_ascii=False, indent=0) + "\n"})

    def answered(self):
        """The keys of the suggestions that were accepted or refused (inbox.py)."""
        have = self._read()
        return {*have["settled"], *(i["answer"] for i in have["changes"] if i.get("answer") and not i["undone"])}

    def make(self, what, changes, index=False, answer=None):
        """Write `changes` = [(kind, path below the archive, [entries that go], [that come])] as
        one change that is called `what`. `index`: the site shows it only after an index.
        `answer`: the suggestion it answers; one that is refused changes no file."""
        files, told = {}, []
        for kind, name, drop, add in changes:
            path = self.root / name
            old = files[path] if path in files else _text(path)
            files[path] = _changed(kind, name, old, drop, add)
            # `before` False: too long to keep. Then taking back works entry by entry.
            told.append({"kind": kind, "path": str(name), "before": False if old and len(old) > LONG else old, "after": _sha(files[path]), "drop": drop, "add": add})
        log = self.log()
        item = {"id": 1 + max((i["id"] for i in log), default=0), "at": time.time(), "undone": None, "what": what,
                "index": index, "files": told} | ({"answer": answer} if answer else {})
        self._keep(files, [*log, item])
        return item

    def undo(self, ids):
        """Take these changes back, the newest first: all of them or none."""
        log = self.log()
        files = {}
        for item in sorted((i for i in log if i["id"] in ids and not i["undone"]), key=lambda i: -i["id"]):
            for f in reversed(item["files"]):               # one change may write a file twice
                path = self.root / f["path"]
                now = files[path] if path in files else _text(path)
                if f["before"] is not False and _sha(now) == f["after"]:
                    files[path] = f["before"]
                    continue
                try:
                    files[path] = _changed(f["kind"], f["path"], now, f["add"], f["drop"])
                except Refused:
                    raise Refused(409, f"\"{item['what']}\" can not be taken back alone: something newer stands in its place "
                                       f"in {f['path']}. Take the newer change back first.")
            item["undone"] = time.time()
        self._keep(files, log)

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

