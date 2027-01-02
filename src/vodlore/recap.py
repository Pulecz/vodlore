"""What the page of a trip tells (T-045, DESIGN section 19): the counted part, and the part that
only a person can write, `data/diary/trips.toml` (D-112):

    [[challenge]]
    trip = "island-loop"     # the collection's slug; left out for a challenge of no trip (D-261)
    title = "500 km by bicycle"
    status = "open"          # done, failed or open (not finished)
    have = 470               # a bar, with `of`; leave both out for none
    of = 500
    unit = "km"
    note = "The last day was too windy."
    video = "<youtube id>"   # its moment; a challenge goes from the site with it
    t = "3:41:20"

    [[words]]
    trip = "island-loop"
    words = ["lighthouse", "ferry"]

    [[words]]
    year = 2024              # instead of a trip: the page of that year (year.py)
    words = ["mountain"]

No word appears unless it stands here: a trip's most unusual words are often the names of the
people who came along. A broken file is skipped loudly and the last good state stays.
"""

import json
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

from . import checks, diary, elsewhere, found, places, stats, takeout, ui
from .diary import Broken
from .moments import clock, parse_link, seconds
from .report import EFF_DATE, EFF_TITLE
from .tokenizer import tokenize

FILE = diary.DIR / "trips.toml"
FIRST = "# What the pages of the trips tell. Delete a block to undo it."
KNOWN = {"challenge": {"trip", "title", "status", "have", "of", "unit", "note", "video", "t"},
         "words": {"trip", "year", "words"}}
STATUS = diary.STATUS
NO_TRIP = "0"           # in place of a slug and of an id: a challenge for everything, like 100 countries
MIN_TIMES, MIN_RATIO, MIN_STREAMS, LISTED = 20, 5, 3, 40        # what `recap suggest` lists


def _text(b, key, where):
    v = b.get(key)
    if v is not None and (not isinstance(v, str) or not v.strip()):
        raise Broken(f"{where}: {key} is a text")
    return v and " ".join(v.split())


def _number(b, key, where):
    v = b.get(key)
    if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v < 1e12):
        raise Broken(f"{where}: {key} is a number")
    return v


def one_word(text):
    """The search key of a single word; ValueError for none or several."""
    keys = tokenize(text) if isinstance(text, str) else []
    if len(keys) != 1:
        raise ValueError(f"write one word at a time, got {text!r}")
    return keys[0]


def read(root):
    """What parse() says of trips.toml; nothing for a missing file."""
    path = Path(root) / FILE
    try:
        return parse(path.read_text(encoding="utf-8") if path.exists() else "")
    except UnicodeDecodeError as e:
        raise Broken(f"invalid TOML - {e}")


def parse(text):
    """(challenges as [(trip or NO_TRIP, title, status, have, of, unit, note, youtube id, second)], words
    as {(trip, or the year as a number; key): the word as written}) of trips.toml; raises Broken."""
    challenges, words = [], {}
    for section, i, b in diary.sections(text, KNOWN):
        where = f"{section} {i}"
        trip, year = _text(b, "trip", where), b.get("year")
        if section == "words" and year is not None:
            if trip or isinstance(year, bool) or not isinstance(year, int) or not 1990 <= year <= 9999:
                raise Broken(f"{where}: words belong to a trip or to a year, like year = 2024")
            trip = year
        if not trip and section == "challenge" and "trip" not in b:
            trip = NO_TRIP
        if not trip:
            raise Broken(f'{where}: trip is the short name of a collection, like "island-loop"')
        if section == "words":
            if not isinstance(b.get("words"), list) or not b["words"]:
                raise Broken(f'{where}: words look like ["ferry", "tent"]')
            for text in b["words"]:
                try:
                    words[trip, one_word(text)] = text.strip()
                except ValueError as e:
                    raise Broken(f"{where}: {e}")
            continue
        title, status = _text(b, "title", where), b.get("status", "open")
        have, of, yid, t = _number(b, "have", where), _number(b, "of", where), b.get("video"), None
        if not title:
            raise Broken(f"{where}: a challenge needs a title")
        if status not in STATUS:
            raise Broken(f"{where}: status is one of {', '.join(STATUS)}, got {status!r}")
        if (have is None) != (of is None) or of == 0:
            raise Broken(f"{where}: a bar needs both `have` and `of`, and `of` more than 0")
        if yid is not None and (not isinstance(yid, str) or not diary.YID_RE.fullmatch(yid)):
            raise Broken(f"{where}: video must be an 11-letter youtube id")
        if (yid is None) != (b.get("t") is None):
            raise Broken(f"{where}: `video` and `t` go together")
        if yid:
            try:
                t = seconds(b["t"])
            except ValueError as e:
                raise Broken(f"{where}: {e}")
        challenges.append((trip, title, status, have, of, _text(b, "unit", where),
                           _text(b, "note", where), yid, t))
    return challenges, words


def apply(conn, root):
    """Sync the tables `challenges` and `trip_words` with the file; it runs after the
    collections are read. Returns False for a broken file, which changes nothing."""
    try:
        challenges, words = read(root)
    except Broken as e:
        ui.warn(f"{FILE}: {e} - file SKIPPED, the challenges and words of the "
                "last good file are kept")
        return False
    cols = dict(conn.execute("SELECT slug, id FROM collections")) | {NO_TRIP: int(NO_TRIP)}
    ids = dict(conn.execute("SELECT youtube_id, id FROM videos"))
    for trip in sorted(({c[0] for c in challenges} | {trip for trip, _ in words if isinstance(trip, str)}) - set(cols)):
        ui.warn(f"{FILE}: there is no collection {trip!r}; what is written for it is left out")
    ui.warn_missing(FILE, {c[7] for c in challenges} - {None} - set(ids), "their challenges wait until it has them")
    rows = [(i, cols[c[0]], *c[1:7], ids.get(c[7]), c[8]) for i, c in enumerate(challenges, 1)
            if c[0] in cols and (c[7] is None or c[7] in ids)]
    said = {(cols[trip], key, word) for (trip, key), word in words.items() if trip in cols}
    of_year = {(str(year), key, word) for (year, key), word in words.items() if isinstance(year, int)}
    if (rows != conn.execute("SELECT * FROM challenges ORDER BY seq").fetchall()
            or said != set(conn.execute("SELECT * FROM trip_words"))
            or of_year != set(conn.execute("SELECT * FROM year_words"))):
        with conn:
            conn.execute("DELETE FROM challenges")
            conn.execute("DELETE FROM trip_words")
            conn.execute("DELETE FROM year_words")
            conn.executemany("INSERT INTO challenges VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
            conn.executemany("INSERT INTO trip_words VALUES (?,?,?)", sorted(said))
            conn.executemany("INSERT INTO year_words VALUES (?,?,?)", sorted(of_year))
        print(f"trips: {len(rows)} challenge(s) and {len(said) + len(of_year)} confirmed word(s) in the archive")
    return True


# --- the export ----------------------------------------------------------------------

def build(conn, waiting=(), quiet=()):
    """The object behind data/recap.json, None without a collection that has a stream to show:
    {collection id: what its page tells}, and under NO_TRIP the challenges of none. A stream younger than the delay (D-107) is in no
    number; `later` says how many wait."""
    first_seen = _first_visits(conn, waiting)
    blocked, out = takeout.blocked_of(conn), {}
    away = found.journeys(conn, waiting)
    for cid, kind in conn.execute("SELECT id, kind FROM collections ORDER BY id").fetchall():
        rows = conn.execute(
            f"SELECT v.id, {EFF_TITLE}, {EFF_DATE}, COALESCE(v.duration, 0), COALESCE(n_tokens, 0) "
            f"FROM video_collections vc JOIN videos v ON v.id=vc.video_id LEFT JOIN tokens t "
            f"ON t.video_id=v.id WHERE vc.collection_id=? AND v.off_site=0 ORDER BY v.id",
            (cid,)).fetchall()
        shown = [r for r in rows if r[0] not in waiting]
        if not shown:
            continue
        days, streams = defaultdict(lambda: [0.0, set()]), set()
        for vid, title, date, dur, _ in shown:
            key, _ = stats.stream_of(vid, title or "", date)
            streams.add(key)
            if date:
                days[date][0] += dur
                days[date][1].add(key)
        vids = {r[0] for r in shown}
        entry = {"hours": round(sum(r[3] for r in shown) / 3600, 1), "streams": len(streams),
                 "days": [[d, round(s / 3600, 1), len(keys)] for d, (s, keys) in sorted(days.items())]}
        if len(rows) > len(shown):
            entry["later"] = len(rows) - len(shown)
        if words := sum(r[4] for r in shown):
            entry["words"], entry["different"] = words, _different(conn, vids)
        if been := _countries(conn, vids, first_seen):
            entry["countries"] = been
        if kind == "trip" and days and (on := next((j for j in away if j[0] <= max(days) and min(days) <= j[1]), None)):
            entry["away"] = on                # the whole time away from home that it is a part of (D-283)
        if told := _challenges(conn, waiting, blocked, quiet, cid=cid):
            entry["challenges"] = told
        chosen = conn.execute("SELECT key, word FROM trip_words WHERE collection_id=?", (cid,)).fetchall()
        if words and (said := _said(conn, chosen, vids, words, waiting, blocked)):
            entry["said"] = said
        out[str(cid)] = entry
    if told := _challenges(conn, waiting, blocked, quiet, cid=int(NO_TRIP)):
        out[NO_TRIP] = {"challenges": told}
    return out or None


def _marks(ids):
    return ",".join(str(int(i)) for i in sorted(ids))


def _different(conn, vids):
    return conn.execute(f"SELECT count(DISTINCT word_id) FROM postings WHERE video_id IN "
                        f"({_marks(vids)})").fetchone()[0]


class First(NamedTuple):
    """The first stream of each country, as far as anybody knows."""
    by: dict            # {country: (its number in the order of the first visits, the video of that visit)}
    until: str | None   # checks.sure_until

    def number(self, code, vids, date):
        """For the streams `vids`, whose first one in `code` is of `date`: the number of the country
        when it was new, 0 when an earlier stream had been there, -1 when nobody knows, because a
        stream before that day is not checked (D-159)."""
        if not checks.sure(date, self.until):
            return -1
        n, vid = self.by[code]
        return n if vid in vids else 0


def _first_visits(conn, waiting):
    out = {}
    for code, vid in conn.execute(
            f"SELECT p.country, v.id FROM visits p JOIN videos v ON v.id=p.video_id "
            f"WHERE v.off_site=0 AND p.kind='stream' AND NOT {elsewhere.ASIDE} "
            f"ORDER BY COALESCE({EFF_DATE}, '9999'), v.id, p.country"):
        if vid not in waiting:
            out.setdefault(code, (len(out) + 1, vid))
    return First(out, checks.sure_until(conn))


def _countries(conn, vids, first_seen):
    """[[code, name, number]] in the order of the visits; the number is First.number."""
    dates = dict(conn.execute(f"SELECT country, MIN({EFF_DATE}) FROM visits JOIN videos v ON v.id=video_id "
                              f"WHERE kind='stream' AND video_id IN ({_marks(vids)}) GROUP BY country"))
    found = sorted((first_seen.by[c][0], c) for c in dates if c in places.world())
    return [[c, places.world()[c][0], first_seen.number(c, vids, dates[c])] for _, c in found]


def _challenges(conn, waiting, blocked, quiet, cid=None, year=None):
    """Those of a trip, or of a year: the year of its moment, without one that of the trip's last
    stream. A challenge whose moment is cut, waits, or belongs to a video that left the site
    goes with it: its title tells the same. One without a moment needs a stream of its trip that may be seen, and
    words about a hotel in it wait as long as a stream of the trip is new; of any stream, for one of no trip."""
    out, of_year = [], (f"substr(COALESCE({EFF_DATE}, (SELECT MAX(COALESCE(x.date_override, x.stream_date)) FROM video_collections vc "
                        "JOIN videos x ON x.id=vc.video_id WHERE vc.collection_id=c.collection_id AND x.off_site=0)), 1, 4)=?")
    of_trips = conn.execute("SELECT collection_id, video_id, held FROM video_collections JOIN videos ON id=video_id WHERE off_site=0").fetchall()
    seen, new = {trip for trip, vid, _ in of_trips if vid not in waiting}, {trip for trip, _, held in of_trips if held is not None}
    seen.add(int(NO_TRIP))
    if conn.execute("SELECT 1 FROM videos WHERE off_site=0 AND held IS NOT NULL LIMIT 1").fetchone():
        new.add(int(NO_TRIP))
    for trip, title, status, have, of, unit, note, vid, t, off, cuts, held in conn.execute(
            "SELECT c.collection_id, c.title, c.status, c.have, c.target, c.unit, c.note, c.video_id, c.t, v.off_site, v.cuts, v.held "
            f"FROM challenges c LEFT JOIN videos v ON v.id=c.video_id WHERE {of_year if year else 'c.collection_id=?'} "
            "ORDER BY c.seq", (year or cid,)):
        title = takeout.clean(title, blocked)
        if not title or not vid and (trip not in seen or trip in new and any(takeout.names(x, quiet) for x in (title, note))) or vid and (off or vid in waiting or takeout.shut(t, cuts, held, quiet, title, note)):
            continue
        entry = {"title": title, "status": status}
        if of:
            entry["have"], entry["of"] = have, of
            if unit := unit and takeout.clean(unit, blocked):
                entry["unit"] = unit
        if note := note and takeout.clean(note, blocked):
            entry["note"] = note
        if vid:
            entry["v"], entry["t"] = vid, t
        if year:
            entry["c"] = trip
        out.append(entry)
    return out


def _said(conn, chosen, vids, words, waiting, blocked):
    """[[word, times, how many times as often as elsewhere]], the most unusual first; the last
    value is 0 for a word that no other stream has."""
    skip = vids | set(waiting)
    (rest,) = conn.execute(f"SELECT COALESCE(SUM(n_tokens), 0) FROM tokens t JOIN videos v ON "
                           f"v.id=t.video_id WHERE v.off_site=0 AND v.id NOT IN ({_marks(skip)})").fetchone()
    out = []
    for key, word in chosen:
        here = elsewhere = 0
        for vid, n in conn.execute(
                "SELECT p.video_id, p.n FROM words w JOIN postings p ON p.word_id=w.id "
                "JOIN videos v ON v.id=p.video_id WHERE w.word=? AND v.off_site=0", (key,)):
            here += n if vid in vids else 0
            elsewhere += n if vid not in skip else 0
        if here and takeout.clean(word, blocked):
            out.append([word, here, round(here / words / (elsewhere / rest), 1) if elsewhere else 0])
    return sorted(out, key=lambda x: (-(x[2] or 1e9), -x[1], x[0]))


# --- the commands --------------------------------------------------------------------

def _trip(conn, slug):
    row = conn.execute("SELECT id, title FROM collections WHERE slug=?", (slug,)).fetchone()
    if not row:
        have = ", ".join(s for (s,) in conn.execute("SELECT slug FROM collections ORDER BY slug"))
        raise SystemExit(f"recap: no collection {slug!r}; there are: {have or 'none'}")
    return row


def _read_or_exit(root):
    try:
        return read(root)
    except Broken as e:
        raise SystemExit(f"{FILE}: {e}; fix the file first")


def unusual(conn, vids, stopwords=(), least=MIN_RATIO):
    """[(how many times as often as in the other streams, times, word)] of these videos, the most
    unusual first; 1e9 for a word that no other stream has."""
    marks, found = _marks(vids), []
    ((here, streams), (every,)) = (conn.execute(
        f"SELECT COALESCE(SUM(n_tokens), 0), count(*) FROM tokens WHERE video_id IN ({marks})").fetchone(),
        conn.execute("SELECT COALESCE(SUM(n_tokens), 0) FROM tokens t JOIN videos v ON v.id=t.video_id WHERE v.off_site=0").fetchone())
    for wid, word, n in conn.execute(         # its videos first: joined any other way, every word is read
            f"SELECT w.id, w.word, s.n FROM (SELECT word_id, SUM(n) AS n FROM postings WHERE video_id IN "
            f"({marks}) GROUP BY word_id HAVING SUM(n)>=? AND count(*)>=?) s JOIN words w ON w.id=s.word_id",
            (MIN_TIMES, min(MIN_STREAMS, streams))).fetchall():
        if word in stopwords or any(c.isdigit() for c in word):
            continue
        (total,) = conn.execute("SELECT SUM(p.n) FROM postings p JOIN videos v ON v.id=p.video_id "
                                "WHERE p.word_id=? AND v.off_site=0", (wid,)).fetchone()
        ratio = n / here / ((total - n) / (every - here)) if total > n else 1e9
        if ratio >= least:
            found.append((ratio, n, word))
    return sorted(found, key=lambda f: (-f[0], -f[1], f[2]))


def suggest(conn, root, slug, stopwords=()):
    """Print what a person may want to write down; nothing is written."""
    cid, title = _trip(conn, slug)
    have = {key for trip, key in _read_or_exit(root)[1] if trip == slug}
    vids = [vid for (vid,) in conn.execute("SELECT id FROM videos v JOIN video_collections ON video_id=v.id "
                                           "WHERE collection_id=? AND off_site=0", (cid,))]
    streams, found = len(vids), unusual(conn, vids, stopwords)
    print(f"Only a list; nothing is written.\n{title}: words said far more often than in other streams "
          "(* = on the page)")
    for ratio, n, word in found[:LISTED]:
        print(f"  {'*' if word in have else ' '} {word:<20} {n:>6} times  "
              + ("only here" if ratio == 1e9 else f"{ratio:.0f} times as often"))
    print("The program can not tell a place from a person: leave out the names of people.\n"
          f"  vodlore recap words {slug} WORD WORD ...")
    hits = [(yid, None, text) for yid, text in conn.execute(
        f"SELECT v.youtube_id, {EFF_TITLE} FROM video_collections vc JOIN videos v ON v.id=vc.video_id "
        f"WHERE vc.collection_id=? AND v.off_site=0 AND {EFF_TITLE} LIKE '%challenge%' "
        f"ORDER BY {EFF_DATE}, v.id", (cid,))]
    hits += conn.execute(
        f"SELECT v.youtube_id, c.t, c.title FROM video_collections vc JOIN videos v ON v.id=vc.video_id "
        f"JOIN chapters c ON c.video_id=v.id WHERE vc.collection_id=? AND v.off_site=0 "
        f"AND c.title LIKE '%challenge%' ORDER BY {EFF_DATE}, v.id, c.t", (cid,)).fetchall()
    shared = [h for h in hits if h[1] is None]
    print(f"\n{len(hits)} stream(s) and chapter(s) with \"challenge\" in the title")
    if len(shared) >= max(4, streams / 2):  # the trip itself is the challenge
        print(f"  {len(shared)} streams of this trip have it, so the trip itself may be one, for example:")
        hits = [shared[-1], *(h for h in hits if h[1] is not None)]
    for yid, t, text in hits:
        print(f"  https://youtu.be/{yid}" + (f"?t={int(t)}" if t is not None else "") + f"  {text}")
    print(f'  vodlore recap challenge {slug} "TITLE" --done --link LINK')


def _told(conn, slug):
    """What a page shows now, and how to take it back: nobody should have to guess."""
    cid, title = (int(NO_TRIP), "all years") if slug == NO_TRIP else _trip(conn, slug)
    words = [w for (w,) in conn.execute("SELECT word FROM trip_words WHERE collection_id=? ORDER BY word", (cid,))]
    print(f"The page of {title!r} shows after the next `vodlore export`:\n  words: {', '.join(words) or 'none'}")
    for name, status in conn.execute("SELECT title, status FROM challenges WHERE collection_id=? ORDER BY seq", (cid,)):
        print(f"  challenge: {name} ({'not finished' if status == 'open' else status})")
    print(f"To take something back, delete its block in {FILE}.")


def add_words(conn, root, slug, words, dry=False):
    """Append the words that are not there yet as one block."""
    _trip(conn, slug)
    have, new = {key for trip, key in _read_or_exit(root)[1] if trip == slug}, {}
    for text in words:
        try:
            key = one_word(text)
        except ValueError as e:
            raise SystemExit(f"recap: {e}")
        if not conn.execute("SELECT 1 FROM words WHERE word=?", (key,)).fetchone():
            raise SystemExit(f"recap: {text!r} was never said in this archive")
        if key in have:
            print(f"  already there: {text}")
        else:
            new[key] = text.strip()
    if dry or not new:
        print(f"recap: would write {len(new)}" if new else "recap: nothing new to write")
        return len(new)
    diary.append(Path(root) / FILE, FIRST, ["", "[[words]]", f"trip = {diary.quoted(slug)}",
                                            f"words = [{', '.join(diary.quoted(w) for w in new.values())}]"])
    apply(conn, root)
    _told(conn, slug)
    return len(new)


def add_challenge(conn, root, slug, title, status="open", link=None, have=None, of=None, unit=None,
                  note=None, dry=False):
    """Append one challenge; everything is checked before the file is touched."""
    cid = int(NO_TRIP) if slug == NO_TRIP else _trip(conn, slug)[0]
    title = " ".join(title.split())
    if not title:
        raise SystemExit("recap: give the challenge a title")
    if any(c[0] == slug and c[1] == title for c in _read_or_exit(root)[0]):
        raise SystemExit(f"recap: {title!r} is already in {FILE}; change it there")
    if (have is None) != (of is None) or of is not None and (of <= 0 or have < 0):
        raise SystemExit("recap: a bar needs both --have and --of, and --of more than 0")
    out = ["", "[[challenge]]", *([f"trip = {diary.quoted(slug)}"] if cid else []), f"title = {diary.quoted(title)}", f'status = "{status}"']
    if of is not None:
        out += [f"have = {have:g}", f"of = {of:g}"] + ([f"unit = {diary.quoted(unit)}"] if unit else [])
    if note:
        out.append(f"note = {diary.quoted(note)}")
    if link:
        try:
            yid, t = parse_link(link)
        except ValueError as e:
            raise SystemExit(f"recap: {e}")
        row = conn.execute(f"SELECT v.id, {EFF_DATE}, {EFF_TITLE}, duration, cuts FROM videos v "
                           "WHERE youtube_id=?", (yid,)).fetchone()
        if not row or cid and not conn.execute("SELECT 1 FROM video_collections WHERE video_id=? AND "
                                       "collection_id=?", (row[0], cid)).fetchone():
            raise SystemExit(f"recap: {yid} is not a video of {slug if cid else 'this archive'}")
        if row[3] and t >= row[3]:
            raise SystemExit(f"recap: {clock(t)} is after the end of {yid} ({clock(row[3])})")
        if takeout.in_cut(t, json.loads(row[4] or "[]")):
            raise SystemExit(f"recap: {clock(t)} of {yid} is taken out in data/overrides.toml")
        out += [f'video = "{yid}"  # {diary.comment(row[1], row[2])}', f't = "{clock(t)}"']
    print("\n".join(out[1:]))
    if dry:
        print("recap: would write this")
        return
    diary.append(Path(root) / FILE, FIRST, out)
    apply(conn, root)
    _told(conn, slug)
