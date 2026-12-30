"""`vodlore setup`: the settings a streamer should see before choosing, as a page (D-111).

A small server for this computer only shows `setup_page/` and writes the answers into
`vodlore.toml` and `data/overrides.toml`. What it promises:

- It writes little: only a setting whose answer changed. Every other line keeps its bytes.
- It never writes a file it can not read back: the new text must hold the old settings with
  exactly the asked change, and must pass the checks every other command makes.
- It never shows the page a setting the page does not ask about; the cookies line stays here.
- It is a door for one person: 127.0.0.1, a key made for this run in the address, and no
  answer to a request that another site sent.
"""

import contextlib
import copy
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import tomllib
import urllib.request
from collections import Counter
from pathlib import Path

import tomlkit
from tomlkit.items import Array

from . import archive, diary, door, overrides, takeout, theme, translate
from .door import Refused
from .export import data_dir_resolver, site_colours
from .subs import track_lang

GPU = 0.046               # hours of a graphics card for an hour of speech (DESIGN section 20)
LONG = 24                 # hours of it, above which the page asks once more
BACKUP = archive.CONFIG_NAME + ".before-setup"
FIRST = "# Corrections and what never appears on the site: see \"The overrides file\" in the manual.\n"
CHANNEL = re.compile(r"(https?://(?:www\.|m\.)?youtube\.com/(?:@[^/?#\s]+|(?:channel|c|user)/[^/?#\s]+))/?$")

# step -> answer -> (where it stands in vodlore.toml, what holds without the line)
SETTINGS = {
    "channel": {"urls": (("channel", "urls"), []), "title_date": (("channel", "title_date"), True)},
    "private": {"place_delay_days": (("site", "place_delay_days"), 14),
                "hide_nights": (("site", "hide_nights"), True), "hold_minutes": (("site", "hold_minutes"), True), "hold_days": (("site", "hold_days"), 14),
                "hold_returns": (("site", "hold_returns"), True),
                "keep_removed": (("site", "keep_removed"), False)},
    "looks": {"title": (("site", "title"), ""), "streamer": (("site", "streamer"), ""),
              "streamer_page": (("site", "streamer_page"), ""), "footer": (("site", "footer"), "")},
    "visitors": {"play_here": (("features", "play_here"), True), "random": (("features", "random"), True),
                 "never_random": (("site", "never_random"), list(takeout.NEVER_RANDOM)),
                 "my_list": (("features", "my_list"), True), "suggest": (("features", "suggest"), True),
                 "suggest_changes": (("features", "suggest_changes"), False), "on_page": (("clips", "on_page"), False)},
    "trips": {"count_failed": (("features", "count_failed"), True)},
    "translation": {},
}


# ---------- reading ----------------------------------------------------------------------

def _files(root):
    return {"config": Path(root) / archive.CONFIG_NAME, "overrides": Path(root) / overrides.FILE}


def _bytes(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return b""


def revision(root):
    """Changes when one of the two files does."""
    return hashlib.sha256(b"\0".join(_bytes(p) for p in _files(root).values())).hexdigest()[:16]


def _raw(path):
    try:
        return tomllib.loads(_bytes(path).decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise Refused(409, f"{path.name} can not be read any more: {e}. Correct it, then load this page again.")


def _at(raw, path, default):
    for key in path:
        if not isinstance(raw, dict) or key not in raw:
            return default
        raw = raw[key]
    return raw


def themes():
    """The site's own colours, {"dark": {token: "#rrggbb"}, "light": ...}."""
    css = (data_dir_resolver("site") / "app.css").read_text(encoding="utf-8")
    blocks = theme.BLOCK_RE.findall(theme.strip_comments(css))[:2]
    return {name: dict(re.findall(r"--([a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{6})", body))
            for name, (_, body) in zip(("dark", "light"), blocks)}


def _tones():
    """({theme: its own accent}, {theme: the surface text in an accent is hardest to read on})."""
    both = themes()
    return {t: both[t]["accent"] for t in both}, {"dark": both["dark"]["panel"], "light": both["light"]["field"]}


def answers(root):
    """Today's answers, {step: {name: value}}. Nothing else of the two files is in it."""
    files = _files(root)
    raw, over = _raw(files["config"]), _raw(files["overrides"])
    out = {step: {name: _at(raw, path, default) for name, (path, default) in names.items()}
           for step, names in SETTINGS.items()}
    out["private"]["blocked_words"] = over.get("blocked_words", [])
    out["looks"]["accent"] = _at(raw, ("site", "colors", "accent"),
                                 _at(raw, ("site", "colors", "dark", "accent"), _tones()[0]["dark"]))
    out["translation"]["languages"] = [{"lang": e.get("lang"), "trips": e.get("collections") or None}
                                       for e in _at(raw, ("translate", "into"), [])]
    return out


def facts(root):
    """What the page tells besides: counts, and the languages spoken in the archive."""
    spoken = Counter(track_lang(p) for (p,) in _look(
        root, "SELECT subs_path FROM videos WHERE subs_status='fetched' AND subs_path IS NOT NULL"))
    return {"videos": sum(n for (n,) in _look(root, "SELECT count(*) FROM videos")),
            "spoken": [lang for lang, _ in spoken.most_common(3) if lang]}


def _read(root, ask, none):
    """ask(conn) on the archive's database, opened for reading only; `none` when it can not be read."""
    path = Path(root).resolve() / "archive.db"
    if not path.exists():
        return none
    try:
        with contextlib.closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
            return ask(conn)
    except sqlite3.Error:
        return none


def _look(root, sql):
    return _read(root, lambda conn: conn.execute(sql).fetchall(), [])


def _todo(root, lang):
    """({video id: hours of a graphics card} still to be translated into `lang`,
    [(slug, title, ids of its videos)] of the trips that have a stream in another language)."""
    cfg = _config(_files(root)["config"])
    cfg.translate_into = [{"lang": lang}]

    def ask(conn):
        [(_, rows)] = translate.wanted(conn, cfg)
        spoken = {r[0] for r in rows}
        hours = {v: (d or 0) / 3600 * GPU for v, d in conn.execute("SELECT id, duration FROM videos")}
        todo = {r[0]: hours[r[0]] for r in rows if translate.state(conn, root, r[0], r[1], lang, r[4]) == "none"}
        trips = [(slug, title, {v for (v,) in conn.execute(
                    "SELECT video_id FROM video_collections WHERE collection_id=?", (c,))})
                 for c, slug, title in conn.execute("SELECT id, slug, title FROM collections ORDER BY slug").fetchall()]
        return todo, [t for t in trips if t[2] & spoken]
    return _read(root, ask, ({}, []))


def _time(hours):
    if hours < 1:
        return "under an hour" if hours else "nothing left to do"
    n, unit = (round(hours), "hour") if hours < 48 else (round(hours / 24), "day")
    return f"about {n} {unit}{'' if n == 1 else 's'}"


def work(root, lang):
    """What translating into `lang` still takes: every stream, and each trip alone."""
    if not re.fullmatch(r"[a-z]{2,3}", lang):
        raise Refused(422, "A language is two or three small letters, like en.", "languages")
    todo, trips = _todo(root, lang)

    def told(ids):
        hours = sum(todo[v] for v in ids if v in todo)
        return {"streams": sum(v in todo for v in ids), "time": _time(hours), "long": hours > LONG}
    return {"all": told(todo), "trips": [{"slug": s, "title": t or s, **told(ids)} for s, t, ids in trips]}


def _wait(root, languages):
    """How long `vodlore translate` will run with these answers."""
    hours = 0
    for e in languages:
        todo, trips = _todo(root, e["lang"])
        ids = set(todo) if e["trips"] is None else {v for s, _, vids in trips if s in e["trips"] for v in vids}
        hours += sum(todo.get(v, 0) for v in ids)
    return _time(hours)


def model(root):
    """Whether the translation model of the settings answers on this computer."""
    cfg = _config(_files(root)["config"])
    try:
        with urllib.request.urlopen(cfg.translate_url.rstrip("/") + "/api/tags", timeout=2) as r:
            names = [m.get("name", "") for m in json.loads(r.read(1_000_000)).get("models", [])]
    except (OSError, ValueError, AttributeError):
        names = []
    return {"name": cfg.translate_model,
            "found": any(n.removesuffix(":latest") == cfg.translate_model.removesuffix(":latest") for n in names)}


# ---------- one colour, two themes ---------------------------------------------------------

def _light(colour):
    """Relative luminance of '#rrggbb' (WCAG 2)."""
    parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    hi, lo = sorted((_light(a), _light(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def tones(accent):
    """{'dark': ..., 'light': ...}: the accent, moved towards white or black in the theme
    where text in it would not read (4.5 to 1)."""
    default, surface = _tones()
    if accent.lower() == default["dark"].lower():
        return default
    if len(accent) == 4:
        accent = "#" + "".join(c * 2 for c in accent[1:])
    out = {}
    for name, end in (("dark", 255), ("light", 0)):
        for step in range(101):
            tone = "#" + "".join(f"{round(int(accent[i:i + 2], 16) + (end - int(accent[i:i + 2], 16)) * step / 100):02x}"
                                 for i in (1, 3, 5))
            if contrast(tone, surface[name]) >= 4.5:
                break
        out[name] = tone
    return out


# ---------- checking an answer -------------------------------------------------------------

def _text(value, field, what):
    if not isinstance(value, str) or len(value) > 200 or re.search(r"[\x00-\x1f\x7f]", value):
        raise Refused(422, f"{what} is one line of at most 200 letters.", field)
    return value.strip()


def _words(value, field):
    if not isinstance(value, list) or len(value) > 500:
        raise Refused(422, "This is a list of words.", field)
    out = []
    for w in value:
        w = _text(w, field, "A word")
        if not takeout.phrases([w]):
            raise Refused(422, f"\"{w}\" holds no word.", field)
        if w not in out:
            out.append(w)
    return out


def _link(value):
    """A channel's link as `discover` needs it: with its tab, or it lists tabs, not streams."""
    v = _text(value, "urls", "A link")
    if re.fullmatch(r"@[^/\s]+", v):
        v = f"https://www.youtube.com/{v}"
    elif re.match(r"(?:www\.|m\.)?youtube\.com/", v):
        v = f"https://{v}"
    if not re.fullmatch(r"https?://[^\s/]+/\S+", v):
        raise Refused(422, f"\"{v}\" is not a link. It looks like https://www.youtube.com/@name/streams", "urls")
    if re.search(r"youtu\.be/|/watch\?|/shorts/|/live/", v) and "list=" not in v:
        raise Refused(422, f"\"{v}\" is one video. The link of the channel is needed.", "urls")
    m = CHANNEL.match(v)
    return m[1] + "/streams" if m else v


def checked(step, given):
    """The answers of one step in the form they are stored. Refused names the field."""
    if step not in SETTINGS or not isinstance(given, dict):
        raise Refused(400, "no such step")
    out = {}
    for name, value in given.items():
        if step == "channel" and name == "urls":
            if not isinstance(value, list) or len(value) > 50:
                raise Refused(422, "One link per line.", name)
            out[name] = list(dict.fromkeys(_link(v) for v in value if v != ""))
        elif step == "private" and name in ("place_delay_days", "hold_days"):
            least = int(name == "hold_days")
            if isinstance(value, bool) or not isinstance(value, int) or not least <= value <= 3650:
                raise Refused(422, f"A whole number of days, from {least} to 3650.", name)
            out[name] = value
        elif (step, name) in (("private", "blocked_words"), ("visitors", "never_random")):
            out[name] = _words(value, name)
        elif step == "looks" and name in ("title", "footer"):
            out[name] = _text(value, name, "This")
        elif step == "looks" and name == "streamer":
            out[name] = _text(value, name, "This")
            if len(out[name]) > 60 or not out[name].isprintable():
                raise Refused(422, "One name of at most 60 letters.", name)
        elif step == "looks" and name == "streamer_page":
            out[name] = _text(value, name, "This")
            if out[name] and not diary.OUTSIDE_RE.fullmatch(out[name]):
                raise Refused(422, "An address begins with https://.", name)
            if out[name] and not given.get("streamer"):
                raise Refused(422, "Their name is needed, too: it is what leads there.", "streamer")
        elif step == "looks" and name == "accent":
            if not isinstance(value, str) or not theme.HEX_RE.fullmatch(value):
                raise Refused(422, "A colour looks like #4ea1ff.", name)
            out[name] = value.lower()
        elif step == "translation" and name == "languages":
            out[name] = _languages(value)
        elif name in SETTINGS[step] and isinstance(SETTINGS[step][name][1], bool):
            if not isinstance(value, bool):
                raise Refused(422, "Yes or no.", name)
            out[name] = value
        else:
            raise Refused(400, "no such answer")
    return out


def _languages(value):
    """[{lang, trips}]; trips None is every stream, else the slugs of the trips (D-094)."""
    out = {}
    for e in value if isinstance(value, list) else [None]:
        lang, trips = (e.get("lang"), e.get("trips")) if isinstance(e, dict) else (None, None)
        if not isinstance(lang, str) or not re.fullmatch(r"[a-z]{2,3}", lang):
            raise Refused(422, "A language is two or three small letters, like en.", "languages")
        if trips is not None:
            if not isinstance(trips, list) or not all(isinstance(t, str) for t in trips):
                raise Refused(400, "no such answer")
            if not trips:
                raise Refused(422, "Choose a trip, or every stream.", f"trips-{lang}")
        out[lang] = {"lang": lang, "trips": trips and list(dict.fromkeys(trips))}
    return list(out.values())


# ---------- writing ------------------------------------------------------------------------

DROP = object()           # "take this line out"


def _changes(new):
    """{answer: value} of one step -> {file: {path: value or DROP}}."""
    out = {"config": {}, "overrides": {}}
    where = {name: path for names in SETTINGS.values() for name, (path, _) in names.items()}
    for name, value in new.items():
        if name == "blocked_words":
            out["overrides"][("blocked_words",)] = value
        elif name == "accent":
            both = tones(value)
            own = both != _tones()[0]
            out["config"][("site", "colors", "accent")] = value if own else DROP
            for t, tone in both.items():
                full = value if len(value) == 7 else "#" + "".join(c * 2 for c in value[1:])
                out["config"][("site", "colors", t, "accent")] = tone if own and tone != full else DROP
        elif name == "languages":
            out["config"][("translate", "into")] = value
        else:
            out["config"][where[name]] = value
    return out


def _into(old, asked):
    """The blocks of the languages asked for; one that is there keeps its place and comments."""
    have = {e.get("lang"): e for e in old}
    out = []
    for a in asked:
        e, trips = have.get(a["lang"], {"lang": a["lang"]}), a["trips"]
        now = e.get("collections")
        if trips is None:
            e.pop("collections", None)
        elif now != trips and not (isinstance(now, Array) and _edit_list(now, trips)):
            e["collections"] = list(trips)
        out.append(e)
    return out


def _merge(raw, changes):
    """What the file must hold afterwards, as plain data."""
    raw = copy.deepcopy(raw)
    for path, value in changes.items():
        if path == ("translate", "into"):
            value = _into(_at(raw, path, []), value) or DROP
        if value is DROP and _at(raw, path, DROP) is DROP:
            continue
        at = raw
        for key in path[:-1]:
            at = at.setdefault(key, {})
        if value is DROP:
            del at[path[-1]]
        else:
            at[path[-1]] = value
    return raw


def _same_data(a, b):
    """Equal, an empty table counting as none: `[site.colors]` stays when its last key went."""
    def bare(d):
        if not isinstance(d, dict):
            return d
        return {k: v for k, v in ((k, bare(v)) for k, v in d.items()) if v != {}}
    return bare(a) == bare(b)


def edited(text, changes):
    """`text` with the changes, every other line as it was."""
    doc = tomlkit.parse(text)
    tables = []
    for path, value in changes.items():
        if value is DROP and _at(doc, path, DROP) is DROP:
            continue
        at = doc
        for i, key in enumerate(path[:-1]):
            if key not in at:
                at[key] = tomlkit.table()
                tables.append(f"[{'.'.join(path[:i + 1])}]")
            at = at[key]
        key = path[-1]
        old = at.get(key)
        if value is DROP:
            del at[key]
        elif path == ("translate", "into"):
            blocks = tomlkit.aot()
            for e in _into(old or [], value):
                if not hasattr(e, "as_string"):
                    e = tomlkit.item(e)
                blocks.append(e)
            if value:
                at[key] = blocks
            elif old is not None:
                del at[key]
        elif isinstance(old, Array) and isinstance(value, list) and _edit_list(old, value):
            pass
        else:
            at[key] = value
    new = tomlkit.dumps(doc)
    if "\r\n" in text and not re.search(r"(?<!\r)\n", text):
        new = re.sub(r"(?<!\r)\n", "\r\n", new)                # a Windows file stays one
    for t in tables:                      # an empty line above a new table
        new = re.sub(rf"(?<=[^\r\n])(\r?\n)({re.escape(t)}\s)", r"\1\1\2", new, count=1)
    return new


def _edit_list(array, want):
    """Take out and add single entries, so the comments beside the others stay."""
    for i in range(len(array) - 1, -1, -1):
        if array[i] not in want:
            del array[i]
    if list(array) != want[:len(array)]:
        return False
    for v in want[len(array):]:
        array.append(v)
    return True


def _config(path):
    """load_config without its warnings: they were said when the command started."""
    with contextlib.redirect_stderr(io.StringIO()):
        return archive.load_config(path)


def _proven(name, path, old, new, changes):
    """Refuse a text that does not hold exactly what was asked, or that no command would take."""
    try:
        same = _same_data(tomllib.loads(new), _merge(tomllib.loads(old), changes))
    except tomllib.TOMLDecodeError:
        same = False
    if not same:
        raise Refused(409, f"{path.name} is written in a way this page can not change safely. Nothing was changed; "
                           f"edit the file by hand.")
    tmp = path.with_name(f".{path.name}.setup-{os.getpid()}")
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with open(fd, "wb") as f:
            f.write(new.encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        if name == "config":
            cfg = _config(tmp)
            site_colours(cfg)
            takeout.never_random(cfg)
        else:
            overrides._parse(tmp)
    except (SystemExit, overrides._Broken) as e:
        tmp.unlink(missing_ok=True)
        raise Refused(409, f"Nothing was changed: {str(e).replace(str(tmp), path.name)}")
    except OSError as e:
        tmp.unlink(missing_ok=True)
        raise Refused(409, f"Nothing was changed: {path.name} can not be written ({e.strerror}).")
    return tmp


def _leaving(root, old, new):
    """How many streams the next update may take off the site because their link went."""
    if not set(old) - set(new) or not new or _config(_files(root)["config"]).site.get("keep_removed"):
        return 0          # without any link `discover` stops and takes nothing away
    return sum(n for (n,) in _look(root, "SELECT count(*) FROM videos WHERE discovered_at IS NOT NULL "
                                         "AND yt_removed_at IS NULL"))


class Settings:
    """The two files of one archive during one run of setup."""

    def __init__(self, root, command="vodlore"):
        self.root, self.command = Path(root), command
        self.before = {}                  # file: its bytes before this run wrote it, None = there was none
        self.wrote = {}                   # file: the bytes this run wrote last
        self.keys = {}                    # file: {what this run changed in it: the value it wrote}
        self.shared = set()               # files that somebody else, the desk for example, wrote in between
        self.changed = set()

    def state(self):
        now, told = answers(self.root), facts(self.root)
        follow = self._next(now, told["videos"])
        root = self.root.resolve()
        return {"rev": revision(self.root), "answers": now, "facts": told, "changed": sorted(self.changed),
                "archive": {"name": root.name, "path": str(root)},
                "next": [f"{self.command} {c}" for c in follow],
                "wait": _wait(self.root, now["translation"]["languages"]) if "translate" in follow else None,
                "themes": {t: {k: v for k, v in c.items() if k in ("bg", "panel", "fg", "muted", "line", "field")}
                           for t, c in themes().items()}}

    def _next(self, now, videos):
        """The commands that bring the answers to the site."""
        if not now["channel"]["urls"]:
            return []
        if not videos:
            return ["discover", "update"]
        if not self.changed:
            return []
        steps = {"update"} if "channel" in self.changed else set()
        if "translation" in self.changed and now["translation"]["languages"]:
            steps |= {"translate", "index"}               # the index reads the new translations
        if "private" in self.changed:
            steps.add("index")
        # `update` skips the export when only a setting changed, so the export is always named
        return [c for c in ("update", "translate", "index") if c in steps] + ["export"]

    def _same(self, rev):
        if rev != revision(self.root):
            raise Refused(409, "A file changed on the disk since this page read it. The page shows it as it is now: "
                               "look again, then save.")

    def _own(self, path, old):
        """The file without what this run changed in it. The desk may have cut a minute out since, and that stays."""
        name = next(n for n, p in _files(self.root).items() if p.resolve() == path)
        now, was = _bytes(path).decode("utf-8"), tomllib.loads((old or b"").decode("utf-8"))
        raw = tomllib.loads(now)
        if [k for k, v in self.keys[path].items() if _at(raw, k, DROP) != v]:
            raise Refused(409, f"{path.name} was changed by something else since, in the same lines. Nothing was taken back; "
                               f"correct it by hand.")
        changes = {k: _at(was, k, DROP) for k in self.keys[path]}
        if ("translate", "into") in changes:
            changes["translate", "into"] = [{"lang": e.get("lang"), "trips": e.get("collections") or None} for e in _at(was, ("translate", "into"), [])]
        return _proven(name, path, now, edited(now, changes), changes)

    def undo(self, rev):
        """Both files as they were before this run, byte for byte; one that somebody else wrote into
        meanwhile only without what this run changed."""
        self._same(rev)
        ready, whole = [], {}
        try:
            for path, old in self.before.items():
                if path in self.shared or _bytes(path) != self.wrote[path]:
                    ready.append((self._own(path, old), path))
                else:
                    whole[path] = old
            for path, old in whole.items():
                if old is not None:
                    tmp = path.with_name(path.name + ".part")
                    shutil.copy2(path, tmp)          # its mode
                    tmp.write_bytes(old)
                    ready.append((tmp, path))
            for tmp, path in ready:
                os.replace(tmp, path)
            for path, old in whole.items():
                if old is None:
                    path.unlink(missing_ok=True)     # setup made it
        except OSError as e:
            raise Refused(409, f"Not everything was put back: {e.strerror}. The old settings stand in {BACKUP}.")
        finally:
            for tmp, _ in ready:
                tmp.unlink(missing_ok=True)
        for kept in (self.before, self.wrote, self.keys, self.shared, self.changed):
            kept.clear()

    def save(self, step, given, rev, sure=False):
        self._same(rev)
        now = answers(self.root).get(step, {})
        new = {k: v for k, v in checked(step, given).items() if v != now[k]}
        if not new:
            return
        gone = _leaving(self.root, now["urls"], new["urls"]) if "urls" in new else 0
        if gone and not sure:
            raise Refused(409, f"You take a link away. At the next update every stream that is only there leaves the site: "
                               f"up to {gone:,}. Their text stays on this computer and comes back with the link.",
                          "urls", ask="Take it away and save")
        for e in new.get("languages", []):
            self._check_trips(e)
            if e["trips"] is None and e not in now["languages"] and not sure and (w := work(self.root, e["lang"])["all"])["long"]:
                raise Refused(409, f"Every stream into this language ({e['lang']}) is {w['streams']:,} stream(s): {w['time']} of a "
                                   f"graphics card. Nothing starts before you run the command, and it can be stopped at any "
                                   f"time. For less, choose single trips under the language.", ask="Save it for every stream")
        ready = []
        try:
            for name, changes in _changes(new).items():
                if not changes:
                    continue
                path = _files(self.root)[name].resolve()
                old = _bytes(path).decode("utf-8")
                text = edited(old or (FIRST if name == "overrides" else ""), changes)
                if text != old:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    ready.append((_proven(name, path, old, text, changes), path, name, text, changes))
            if any(name == "config" and path not in self.before for _, path, name, *_ in ready):
                shutil.copy2(_files(self.root)["config"], self.root / BACKUP)
            for tmp, path, _, text, changes in ready:
                self.before.setdefault(path, path.read_bytes() if path.exists() else None)
                if path in self.wrote and _bytes(path) != self.wrote[path]:
                    self.shared.add(path)
                os.replace(tmp, path)
                self.wrote[path], raw = text.encode("utf-8"), tomllib.loads(text)
                self.keys.setdefault(path, {}).update({k: _at(raw, k, DROP) for k in changes})
        except OSError as e:
            raise Refused(409, f"The answers were not saved: {e.strerror}.")
        finally:
            for tmp, *_ in ready:
                tmp.unlink(missing_ok=True)
        self.changed.add(step)

    def _check_trips(self, e):
        known = {s for s, _, _ in _todo(self.root, e["lang"])[1]}
        for t in e["trips"] or ():
            if t not in known and e not in answers(self.root)["translation"]["languages"]:
                raise Refused(422, f"There is no trip \"{t}\" with a stream in another language.", f"trips-{e['lang']}")


# ---------- the door -----------------------------------------------------------------------

PAGES = {"": ("setup_page", "index.html", "text/html"), "setup.js": ("setup_page", "setup.js", "text/javascript"),
         "door.js": ("setup_page", "door.js", "text/javascript"),
         "setup.css": ("setup_page", "setup.css", "text/css"), "app.css": ("site", "app.css", "text/css")}


class Server(door.Server):
    def __init__(self, root, port=0, command="vodlore"):
        super().__init__(Handler, port)
        self.settings = Settings(root, command)


class Handler(door.Handler):
    def page(self, name):
        if name in PAGES:
            folder, file, kind = PAGES[name]
            return data_dir_resolver(folder) / file, kind + "; charset=utf-8"

    def get(self, name, query):
        s = self.server.settings
        if name == "state":
            return s.state, True
        if name == "model":
            return lambda: model(s.root), False          # may wait 2 s for nobody
        if name.startswith("work/"):
            return lambda: work(s.root, name[5:]), False
        if name.startswith("tones/"):
            return lambda: tones(checked("looks", {"accent": "#" + name[6:]})["accent"]), True

    def post(self, name, asked):
        s = self.server.settings

        def save():
            s.save(asked.get("step"), asked.get("answers"), asked.get("rev"), asked.get("sure") is True)
            return s.state()

        def undo():
            s.undo(asked.get("rev"))
            return s.state()
        return {"save": save, "undo": undo}.get(name)


def run(root, port=0, browser=True, idle=door.IDLE, chdir=None):
    """Serve the page until it is closed, Ctrl-C, or `idle` seconds without a request."""
    root = Path(root)
    archive.load_config(root / archive.CONFIG_NAME)     # a broken file is said here, not in the page
    try:
        server = Server(root, port, door.started_as(chdir))
    except OSError as e:
        raise SystemExit(f"setup: port {port} can not be used ({e.strerror}) - leave --port away, or name another")
    said = door.stay(server, "Setup", root, browser, idle)
    n = len(server.settings.changed)
    print(f"Setup {said}. " + (f"{n} step(s) saved in {root.resolve()}." if n else "Nothing was changed."))
    if (root / archive.CONFIG_NAME).resolve() in server.settings.before:
        print(f"The settings from before are in {root.resolve() / BACKUP}.")
