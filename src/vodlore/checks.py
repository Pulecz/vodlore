"""What a person has checked about each stream (D-159, D-160).

`data/checks/<point>.toml` holds one line for each stream that somebody looked at:

    "<youtube id>" = ["2026-12-29", "Ana", "JP"]  # 2024-03-01 Fish market

the day, who, and what was true then. A tick holds as long as that last text is still true; when
the stream gets another country, the tick asks for another look instead of vouching for it.
Without a tick nobody has looked, however certain the data seems.
"""

import hashlib
import json
import re
import tomllib
from pathlib import Path

from . import diary, ui
from .diary import Broken
from .report import EFF_DATE

DIR = Path("data") / "checks"
FIRST = "# {what} Delete a line to undo it."
DAY = re.compile(r"\d{4}-\d\d-\d\d")
LINE = re.compile(rf'[ \t]*"({diary.KEY_RE.pattern})"[ \t]*=')


def _countries(conn):
    """{video id: "JP KR"}; a layover has a star: "HK* JP"."""
    out = {}
    for vid, code, kind in conn.execute("SELECT video_id, country, kind FROM visits"):
        out.setdefault(vid, {})[code] = kind
    return {vid: countries(codes) for vid, codes in out.items()}


def countries(codes):
    """{code: "stream" or "transit"} as the text of a tick."""
    return " ".join(code + ("*" if kind == "transit" else "") for code, kind in sorted(codes.items()))


def _towns(conn):
    """{video id: "Bergen NO; Oslo NO"}"""
    out = {}
    for vid, name, code in conn.execute("SELECT video_id, name, country FROM towns"):
        out.setdefault(vid, []).append((name, code))
    return {vid: towns(names) for vid, names in out.items()}


def towns(names):
    """[(name, code), ...] of one stream as the text of a tick."""
    return "; ".join(f"{name} {code}" for name, code in sorted(names))


def _borders(conn):
    """{video id: "SE 2:09:18 NO"}, the countries of a stream with the seconds between them."""
    out = {}
    for vid, t, gone, came in conn.execute("SELECT video_id, t, gone, came FROM borders ORDER BY video_id, t"):
        out.setdefault(vid, []).append((t, gone, came))
    return {vid: borders(rows) for vid, rows in out.items()}


def borders(rows):
    """[(second, code before, code after), ...] of one stream as the text of a tick; "" for no border."""
    return "".join(f"{gone} {t // 3600}:{t // 60 % 60:02}:{t % 60:02} " for t, gone, _ in rows) + (rows[-1][2] if rows else "")


def _days(conn):
    """{video id: "2024-03-01 river:3.1"}: the date, and the day and part in each trip that somebody marked; one that the
    program found changes with the next stream, and nobody has to look again because of it."""
    out = {vid: date or "undated" for vid, date in conn.execute(f"SELECT id, {EFF_DATE} FROM videos")}
    for vid, slug, day, part in conn.execute("SELECT m.video_id, c.slug, m.day, m.part FROM video_collections m JOIN collections c ON c.id=m.collection_id "
                                             "WHERE c.kind='trip' AND c.found=0 ORDER BY c.slug"):
        out[vid] += f" {slug}:{'' if day is None else day}{'' if part is None else f'.{part}'}"
    return out


def _challenges(conn):
    """{video id: "done Eat ten; open Walk home"}"""
    out = {}
    for vid, status, title in conn.execute("SELECT video_id, status, title FROM challenges WHERE video_id IS NOT NULL ORDER BY video_id, title, status"):
        out.setdefault(vid, []).append(f"{status} {''.join(c for c in title if c.isprintable())}")
    return {vid: "; ".join(said) for vid, said in out.items()}


def _moments(conn):
    """{video id: "2 moments, 14 chapters, 1f2e3d4c"}; the last part changes with any time or name."""
    out = {}
    for which, sql in enumerate(("SELECT video_id, t, title FROM moments ORDER BY 1, 2", "SELECT video_id, t, title FROM chapters ORDER BY 1, 2, 3")):
        for vid, t, title in conn.execute(sql):
            out.setdefault(vid, ([], []))[which].append((round(t), title))
    return {vid: f"{len(m)} moments, {len(c)} chapters, {hashlib.sha1(json.dumps([m, c]).encode()).hexdigest()[:8]}" for vid, (m, c) in out.items()}


def _subtitles(conn):
    """{video id: the first letters of the sum of its caption file}: new captions, another look. A
    correction by hand is none."""
    return {vid: sha[:12] for vid, sha in conn.execute("SELECT id, subs_sha1 FROM videos WHERE subs_status='fetched' AND subs_sha1 IS NOT NULL")}


def _private(conn):
    """{video id: "600-720 3000-3060"}: the seconds that are taken out."""
    return {vid: " ".join(f"{a:g}-{b:g}" for a, b in json.loads(cuts)) for vid, cuts in conn.execute("SELECT id, cuts FROM videos WHERE cuts IS NOT NULL")}


# point -> (what its file is called in words, what is true now: {video id: text}, "" for the rest)
POINTS = {"countries": ("Streams whose countries somebody checked.", _countries),
          "towns": ("Streams whose towns somebody checked.", _towns),
          "border": ("Streams of which somebody said where they cross a border, or that they do not.", _borders),
          "day": ("Streams whose date, day and trip somebody checked.", _days),
          "challenges": ("Streams that somebody searched for challenges.", _challenges),
          "moments": ("Streams whose moments and chapters somebody checked.", _moments),
          "subtitles": ("Streams whose subtitles somebody checked.", _subtitles),
          "private": ("Streams that somebody searched for private places.", _private)}


def told(point, now):
    """What is true now, for a person to read; "" for nothing."""
    if point == "moments":
        return ", ".join(x[:-1] if x.startswith("1 ") else x for x in now.split(", ")[:2] if not x.startswith("0 "))
    if point == "private" and now:
        n = len(now.split())
        return f"{n} stretch{'' if n == 1 else 'es'} taken out"
    return "there are captions" if point == "subtitles" and now else now


def first(point):
    """The first line of a new file."""
    return FIRST.format(what=POINTS[point][0])


def path_of(root, point):
    return Path(root) / DIR / f"{point}.toml"


def parse(text):
    """{youtube id: (day, who, what was true)}; raises Broken."""
    try:
        raw = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, RecursionError) as e:
        raise Broken(f"invalid TOML - {e}")
    for yid, row in raw.items():
        if not diary.KEY_RE.fullmatch(yid):
            raise Broken(f"{yid!r} is no YouTube id")
        if not (isinstance(row, list) and len(row) == 3 and all(isinstance(x, str) for x in row) and DAY.fullmatch(row[0])):
            raise Broken(f'{yid}: write ["2026-12-29", "who", "what was true"]')
    return {yid: tuple(row) for yid, row in raw.items()}


def changed(text, point, ticks, titles, drop=()):
    """The text of a file with `ticks` {youtube id: (day, who, what is true)} in it and without the
    streams `drop`. `titles` {youtube id: (date, title)}, or the comment itself. Every other line
    keeps its bytes."""
    lines = text.splitlines(keepends=True) or [first(point) + "\n"]
    if not lines[-1].endswith("\n"):
        lines[-1] += "\n"                            # a hand edit left the last line open
    def note(yid):
        about = titles.get(yid, (None, ""))
        about = about if isinstance(about, str) else diary.comment(*about)
        return about and f"  # {about}"
    new = {yid: f'"{yid}" = [{", ".join(diary.quoted(x) for x in row)}]{note(yid)}\n'
           for yid, row in ticks.items()}
    out = []
    for line in lines:
        yid = m.group(1) if (m := LINE.match(line)) else None
        if yid not in drop:
            out.append(new.pop(yid, line))
    return "".join(out + list(new.values()))


def apply(conn, root):
    """Bring the files into the table `checks`. A broken file is skipped loudly, and what it said
    before still holds."""
    ids, whole = dict(conn.execute("SELECT youtube_id, id FROM videos")), True
    for point in POINTS:
        path = path_of(root, point)
        try:
            have = parse(path.read_text(encoding="utf-8")) if path.exists() else {}
        except (Broken, UnicodeDecodeError) as e:
            ui.warn(f"{DIR / path.name}: {e} - file SKIPPED, the ticks of the last good file are kept")
            whole = False
            continue
        rows = {(ids[y], point, *row) for y, row in have.items() if y in ids}
        if rows != set(conn.execute("SELECT * FROM checks WHERE point=?", (point,))):
            with conn:
                conn.execute("DELETE FROM checks WHERE point=?", (point,))
                conn.executemany("INSERT INTO checks VALUES (?,?,?,?,?)", sorted(rows))
    return whole


def holding(conn, point):
    """{video id: (day, who)} of the ticks that still say what is true."""
    now = POINTS[point][1](conn)
    return {vid: (day, by) for vid, day, by, was in conn.execute(
        "SELECT video_id, day, by, was FROM checks WHERE point=?", (point,)) if was == now.get(vid, "")}


def sure_until(conn, point="countries"):
    """The date of the first stream on the site that nobody checked: whatever is said about the
    streams before that day is certain. None when all of them are checked; "" when one without a
    date is not, because it may be the oldest. A stream that YouTube does not have says nothing
    here until somebody looked at it (D-227)."""
    have = holding(conn, point)
    left = [date or "" for vid, date in conn.execute(f"SELECT id, {EFF_DATE} FROM videos WHERE off_site=0 AND youtube_id NOT GLOB '*.*'") if vid not in have]
    return min(left, default=None)


def sure(date, until):
    """Whether nothing unknown lies before `date` (or on it)."""
    return until is None or bool(date) and date < until
