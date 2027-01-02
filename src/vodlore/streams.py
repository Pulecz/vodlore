"""The page "Streams" of the admin's desk (T-073, D-137): streams put into trips and tags, with
their day and part; and one stream with its title, its date, its chapters and its moments.

It writes the files a person would write by hand, through edits.py, so each press is one change
with an "Undo", and every line it does not concern keeps its bytes.
"""

import datetime, hashlib, json, re

from . import chapters, collections, edits, found, geo, moments, overrides, places, suggestions, takeout
from .door import Refused
from .fanmap import STREAM_RE
from .report import EFF_DATE, EFF_TITLE, TODO_WHERE
from .tokenizer import fold

NEW_DAYS = 60                # a stream this young without a trip is "new"
NEXT_DAYS = 3                # it may belong to a trip that ended this many days before
PAGE, MOST = 60, 3000        # rows of the list at first; and at most
AT_ONCE = 500                # streams that one press may move
CHAPTERS = 500
OLD = "This stream changed since the page read it. It shows it as it is now: look again, then save."


class Streams:
    def __init__(self, desk):
        self.desk = desk

    # --- the list ------------------------------------------------------------------------

    def list(self, asked):
        """`in`: "new", "none" (in no trip and no tag), "all", or the name of a collection file."""
        where, want = asked.get("in") or "new", asked.get("q") or ""
        want = [fold(y) for y in STREAM_RE.findall(want)] or fold(want).split()          # a link finds its stream, too
        most = min(MOST, int(asked["n"])) if str(asked.get("n", "")).isdigit() else PAGE
        since = (datetime.date.today() - datetime.timedelta(days=NEW_DAYS)).isoformat()
        with self.desk.db() as conn:
            trips = [{"slug": s, "title": t, "kind": k, "of": n} for s, t, k, n in conn.execute(
                f"SELECT c.slug, COALESCE(c.title, c.slug), c.kind, count(videos.id) FROM collections c "
                f"LEFT JOIN video_collections m ON m.collection_id=c.id LEFT JOIN videos ON videos.id=m.video_id "
                f"GROUP BY c.id ORDER BY max({EFF_DATE}) IS NULL, max({EFF_DATE}) DESC")]
            sql, params, order = {"new": (f"{TODO_WHERE} AND {EFF_DATE} >= ?", (since,), ""), "none": (TODO_WHERE, (), ""), "all": ("1", (), "")}.get(where) or (
                "id IN (SELECT m.video_id FROM video_collections m JOIN collections c ON c.id=m.collection_id WHERE c.slug=?)", (where,),
                "(SELECT m.day FROM video_collections m JOIN collections c ON c.id=m.collection_id WHERE c.slug=? AND m.video_id=videos.id) DESC, ")
            rows = conn.execute(f"SELECT id, youtube_id, {EFF_TITLE}, {EFF_DATE} d, duration, hidden FROM videos WHERE {sql} "
                                f"ORDER BY {order}d IS NULL, d DESC, stream_ts DESC, id DESC", (*params, *([where] if order else []))).fetchall()
            hits = [r for r in rows if all(w in fold(f"{r[2] or ''} {r[3] or ''} {r[1]}") for w in want)]
            of = {}
            for vid, slug, title, day, part in conn.execute(
                    "SELECT m.video_id, c.slug, COALESCE(c.title, c.slug), m.day, m.part FROM video_collections m JOIN collections c ON c.id=m.collection_id"):
                of.setdefault(vid, []).append({"slug": slug, "title": title, "day": day, "part": part})
            follow = self.follow(conn)
        for t in trips:
            if b := self._found().get(t["slug"]):
                t["found"] = {k: b.get(k) for k in ("from", "to", "checked")}
        return {"of": len(hits), "in": where, "trips": trips, "follow": follow and follow["slug"],
                "list": [{"video": y, "title": t, "date": d, "dur": s, "hidden": bool(h), "in": of.get(vid, [])} for vid, y, t, d, s, h in hits[:most]]}

    @staticmethod
    def follow(conn):
        """The trip to which the newest streams without one seem to belong: {slug, title, n}."""
        since = (datetime.date.today() - datetime.timedelta(days=NEW_DAYS)).isoformat()
        dates = [d for (d,) in conn.execute(f"SELECT {EFF_DATE} d FROM videos WHERE {TODO_WHERE} AND d >= ?", (since,))]
        for slug, title, first, last in conn.execute(
                f"SELECT c.slug, COALESCE(c.title, c.slug), min({EFF_DATE}), max({EFF_DATE}) last FROM collections c "
                "JOIN video_collections m ON m.collection_id=c.id JOIN videos ON videos.id=m.video_id "
                "WHERE c.kind='trip' AND c.found=0 GROUP BY c.id HAVING last IS NOT NULL ORDER BY last DESC"):
            end = (datetime.date.fromisoformat(last) + datetime.timedelta(days=NEXT_DAYS)).isoformat()
            if n := sum(first <= d <= end for d in dates):
                return {"slug": slug, "title": title, "n": n}

    def _found(self):
        """{slug: its block} of the trips that the program found (D-283); no file of a trip has that name."""
        try:
            return {b["slug"]: b for b in found.read(self.desk.root) if not b.get("no") and not (self.desk.root / _file(b["slug"])).exists()}
        except found.Broken:
            return {}                                # `check` and every index say so

    def judge(self, asked):
        """"It is right", with its name and days, or "no trip", about one that the program found."""
        b = self._found().get(asked.get("trip"))
        if not b:
            raise Refused(404, "There is no such trip any more.")
        try:
            said = suggestions.parse(suggestions.filed("", "", [{"kind": "trip"} | {k: asked.get(k) for k in ("trip", "is", "title", "first", "last")}]))["changes"][0]
        except suggestions.Broken:
            raise Refused(422, "It needs a first and a last day, and a name of at most 120 letters.")
        said["title"] = "" if said["title"] == found.title_of(b) else said["title"]
        new = found.judged(b, said)
        with self.desk.db() as conn:
            if said["is"] and not found.members(conn, new):
                raise Refused(422, "There is no stream on these days.")
        item = self.desk.edits.make(f"Trip: {found.title_of(new)}" if said["is"] else f"No trip: {found.title_of(b)}", [("trip", str(found.FILE), [b], [new])])
        return {"saved": item["id"], "note": self.desk.reread()}

    def put(self, asked):
        """Put streams into a trip or a tag, or into a new one with the name `title`."""
        yids, slug = self._videos(asked), asked.get("into")
        head, have, kind = [], [], asked.get("kind")
        if slug is None:
            from .admin import _line_of
            title = _line_of(asked.get("title"))
            if kind not in ("trip", "tag"):
                raise Refused(400, "a trip or a tag")
            slug, head = self._slug(title), [{"title": title, "kind": kind}]
        else:
            title, kind, have = self._members(slug)
        there = {e["youtube_id"] for e in have}
        yids = [y for y in yids if y not in there]
        if not yids:
            return {"saved": None, "n": 0, "slug": slug}
        with self.desk.db() as conn:
            when = {y: (d, ts, t) for y, d, ts, t in conn.execute(f"SELECT youtube_id, {EFF_DATE}, stream_ts, {EFF_TITLE} FROM videos")}
        if missing := [y for y in yids if y not in when]:
            raise Refused(404, f"no such stream: {missing[0]}")
        yids.sort(key=lambda y: (when[y][0] is None, when[y][0] or "", when[y][1] or 0, y))
        drop, add = numbered(have, yids, when) if kind == "trip" else ([], [{"youtube_id": y} for y in yids])
        for e in add:
            if e["youtube_id"] not in there:
                date, _, name = when[e["youtube_id"]]
                e["#"] = "".join(c for c in f"{date or 'undated'} {name or ''}" if c.isprintable())[:80]
        item = self.desk.edits.make(f"{_n(len(yids), 'stream')} put into {_short(title)}", [("member", _file(slug), drop, [*head, *add])])
        return {"saved": item["id"], "n": len(yids), "slug": slug, "note": self.desk.reread()}

    def out(self, asked):
        yids, slug = set(self._videos(asked)), asked.get("from")
        title, _, have = self._members(slug)
        gone = [e for e in have if e["youtube_id"] in yids]
        if not gone:
            return {"saved": None, "n": 0}
        item = self.desk.edits.make(f"{_n(len(gone), 'stream')} taken out of {_short(title)}", [("member", _file(slug), gone, [])])
        return {"saved": item["id"], "n": len(gone), "note": self.desk.reread()}

    @staticmethod
    def _videos(asked):
        yids = asked.get("videos")
        if not isinstance(yids, list) or not 0 < len(yids) <= AT_ONCE or not all(isinstance(y, str) and edits.diary.KEY_RE.fullmatch(y) for y in yids):
            raise Refused(422, f"Tick 1 to {AT_ONCE} streams.")
        return list(dict.fromkeys(yids))

    def _members(self, slug):
        """(title, kind, entries of its streams) of a collection file."""
        if not isinstance(slug, str) or not collections.SLUG_RE.match(slug):
            raise Refused(400, "no such trip")
        text = edits._text(self.desk.root / _file(slug))
        if text is None:
            raise Refused(404, "There is no trip of this name any more.")
        try:
            raw = collections.parse_text(text)
        except collections._Broken as e:
            raise Refused(409, f"{_file(slug)} can not be read: {e}. Correct it by hand first.")
        return raw.get("title") or slug, raw.get("kind", "tag"), raw.get("videos", [])

    def _slug(self, title):
        """The name of a new collection file, in letters that fit into an address."""
        base = re.sub(r"[^a-z0-9]+", "-", fold(title)).strip("-")[:50].strip("-") or f"trip-{datetime.date.today():%Y-%m}"
        n, slug = 1, base
        while any((self.desk.root / p).exists() for p in (_file(slug), f"data/geo/{slug}")):
            n += 1
            slug = f"{base}-{n}"
        return slug

    # --- one stream ------------------------------------------------------------------------

    def stream(self, yid):
        with self.desk.db() as conn:
            row = conn.execute(f"SELECT id, {EFF_TITLE}, {EFF_DATE}, title, stream_date, duration, subs_status, yt_removed_at, cuts, held "
                               "FROM videos WHERE youtube_id=?", (yid,)).fetchone()
            if not row:
                raise Refused(404, "no such stream")
            vid, title, date, yt_title, yt_date, dur, subs, removed, cuts, held = row
            slugs = [s for (s,) in conn.execute("SELECT c.slug FROM video_collections m JOIN collections c ON c.id=m.collection_id "
                                                "WHERE m.video_id=? AND c.found=0 ORDER BY c.kind DESC, c.slug", (vid,))]
            counted = [{"slug": s, "title": t, "day": day} for s, t, day in conn.execute("SELECT c.slug, COALESCE(c.title, c.slug), m.day FROM video_collections m JOIN collections c ON c.id=m.collection_id "
                                                                                           "WHERE m.video_id=? AND c.found=1 ORDER BY c.slug", (vid,))]
            rows = conn.execute("SELECT t, title FROM chapters WHERE video_id=? ORDER BY t", (vid,)).fetchall()
            cfg = self.desk.cfg()
            waits = "places" if vid in geo.fresh(conn, geo.place_limit(cfg)) else "hotels" if held and vid in geo.fresh(conn, geo.hold_limit(cfg)) and vid not in geo.returns(conn) else "again" if held else ""
            points, who = self.desk.checklist.of(conn, vid), self.desk.checklist.last(conn)
            trips = [{"slug": s, "title": t} for s, t in conn.execute(f"SELECT c.slug, COALESCE(c.title, c.slug) FROM collections c LEFT JOIN video_collections m ON m.collection_id=c.id "
                                                                      f"LEFT JOIN videos ON videos.id=m.video_id WHERE c.kind='trip' AND c.found=0 GROUP BY c.id ORDER BY max({EFF_DATE}) IS NULL, max({EFF_DATE}) DESC")]
            spot, beside, after = self._where(conn, vid), self._beside(conn, vid), self.desk.checklist.after(conn, yid)
            (off,) = conn.execute("SELECT off_site FROM videos WHERE id=?", (vid,)).fetchone()
        own = self._own(yid)
        every = trips
        trips = []
        for slug in slugs:
            name, kind, have = self._members(slug)
            e = next((e for e in have if e["youtube_id"] == yid), None)
            if e:
                trips.append({"slug": slug, "title": name, "kind": kind, "day": e.get("day"), "part": e.get("part")})
        out = {"video": yid, "title": title, "date": date, "youtube": {"title": yt_title, "date": yt_date}, "hidden": bool(own.get("hidden")),
               "trips": trips, "by_hand": bool(self._chapters(yid)), "chapters": [{"t": int(t), "title": name} for t, name in rows],
               "moments": self._moments(yid)}
        mark = hashlib.sha1(json.dumps(out, sort_keys=True).encode()).hexdigest()[:16]
        return out | {"mark": mark, "dur": dur, "removed": bool(removed), "words": subs == "fetched", "cuts": json.loads(cuts or "[]"), "waits": waits, "checklist": points, "who": who, "where": spot, "all_trips": every, **beside,
                      "spot": None if off else self.desk.questions.question("one", yid), "next": after, "rides": self.desk.rides.of(yid), "found": counted, "world": [[c, n] for c, (n, _) in sorted(places.world().items(), key=lambda x: x[1][0])],
                      "pic": (self.desk.root / f"data/pictures/{yid}.jpg").is_file()}

    @staticmethod
    def _where(conn, vid):
        """{parts: [[second or None, code, name], ...], towns: {code: [names]}, airports: [names]} of one stream."""
        kinds = conn.execute("SELECT country, kind FROM visits WHERE video_id=? ORDER BY country", (vid,)).fetchall()
        have, name = [c for c, k in kinds if k == "stream"], places.world()
        parts = places.parts(conn).get(vid) or [(None if i else 0, c) for i, c in enumerate(have)]
        lies = {}
        for code, town in conn.execute("SELECT country, name FROM towns WHERE video_id=? ORDER BY name", (vid,)):
            lies.setdefault(code, []).append(town)
        return {"parts": [[t, c, name[c][0]] for t, c in parts], "towns": lies, "airports": [name[c][0] for c, k in kinds if k == "transit"]}

    @staticmethod
    def _beside(conn, vid):
        """The stream before this one and the one after it, in the order of time."""
        rows = conn.execute(f"SELECT id, youtube_id, {EFF_DATE} d FROM videos WHERE off_site=0 AND d IS NOT NULL ORDER BY d, stream_ts, id").fetchall()
        i = next((i for i, r in enumerate(rows) if r[0] == vid), None)
        before, after = (rows[:i][-1:], rows[i + 1:][:1]) if i is not None else ([], [])
        return {name: {"video": some[0][1], "date": some[0][2]} if some else None for name, some in (("before", before), ("after", after))}

    def _own(self, yid):
        """What overrides.toml says about it."""
        try:
            return overrides.parse_text(edits._text(self.desk.root / overrides.FILE) or "")[0].get(yid, {})
        except overrides._Broken as e:
            raise Refused(409, f"{overrides.FILE} can not be read: {e}. Correct it by hand first.")

    def _chapters(self, yid):
        try:
            return edits.KINDS["chapter"].entries(edits._text(self.desk.root / _chapters(yid)) or "")
        except ValueError as e:
            raise Refused(409, f"{_chapters(yid)} can not be read: {e}. Correct it by hand first.")

    def _moments(self, yid):
        try:
            have = edits.KINDS["moment"].entries(edits._text(self.desk.root / moments.FILE) or "")
            return sorted(({"t": moments.seconds(b.get("t")), "title": b["title"], "tags": b.get("tags", []), "start": b.get("start", False), "ref": b}
                           for b in have if b.get("video") == yid), key=lambda m: m["t"])
        except (ValueError, KeyError) as e:
            raise Refused(409, f"{moments.FILE} can not be read: {e}. Correct it by hand first.")

    def _now(self, asked):
        from .admin import _yid
        now = self.stream(_yid(asked))
        if asked.get("mark") != now["mark"]:
            raise Refused(409, OLD, ask="reload")
        return now

    def _made(self, now, what, changes):
        if not changes:
            return now | {"saved": None}
        item = self.desk.edits.make(what, changes)
        note = self.desk.reread()
        return self.stream(now["video"]) | {"saved": item["id"], "note": note}

    def about(self, asked):
        """Its title, its date, whether it is on the site, and its day and part in its trips."""
        from .admin import _line_of
        now = self._now(asked)
        yid, own, changes, said = now["video"], self._own(now["video"]), [], []
        date = asked.get("date") or None
        try:
            date = date and datetime.date.fromisoformat(date).isoformat()
        except (TypeError, ValueError):
            raise Refused(422, "A date looks like 2026-12-24.", "date")
        title = _line_of(asked["title"]) if asked.get("title") else now["youtube"]["title"]
        for key, value, theirs in (("title", title, now["youtube"]["title"]), ("date", date, now["youtube"]["date"]),
                                   ("hidden", bool(asked.get("hidden")), False)):
            old, new = own.get(key), None if value == theirs else value
            if (old or None) == (new or None):
                continue
            changes.append((key, overrides.FILE, [] if old is None else [{"video": yid, key: old}], [] if not new else [{"video": yid, key: new}]))
            said.append({"title": f"its title is \"{_short(title or '')}\"", "date": f"its date is {date or 'unknown'}",
                         "hidden": "it is kept off the site" if new else "it is on the site again"}[key])
        for t in asked.get("trips") if isinstance(asked.get("trips"), list) else []:
            was = next((w for w in now["trips"] if isinstance(t, dict) and w["slug"] == t.get("slug")), None)
            if was is None:
                raise Refused(409, OLD, ask="reload")
            day, part = _whole(t.get("day"), 0, 9999, "A day"), _whole(t.get("part"), 1, 99, "A part")
            if (day, part) != (was["day"], was["part"]):
                if day is None and part is not None:
                    raise Refused(422, "A part belongs to a day: give the day too.")
                changes.append(("member", _file(t["slug"]), [_entry(yid, was["day"], was["part"])], [_entry(yid, day, part)]))
                said.append(f"{f'day {day}' if day is not None else 'no day'}{f', part {part}' if part else ''} of {_short(was['title'])}")
        return self._made(now, f"{_short(now['title'] or yid)}: {', '.join(said)}", changes)

    def chapters(self, asked):
        """All chapters of a stream as the page has them; `list` null: YouTube's again."""
        now = self._now(asked)
        yid, rows, old = now["video"], asked.get("list"), self._chapters(now["video"])
        if rows is None:
            return self._made(now, f"The chapters of {_short(now['title'] or yid)} are YouTube's again", [("chapter", _chapters(yid), old, [])] if old else [])
        if not isinstance(rows, list) or not 0 < len(rows) <= CHAPTERS:
            raise Refused(422, f"Keep 1 to {CHAPTERS} chapters, or take YouTube's again.")
        new = []
        for i, r in enumerate(rows):
            title = " ".join("".join(c for c in r["title"] if c.isprintable()).split()) if isinstance(r, dict) and isinstance(r.get("title"), str) else ""
            if not 0 < len(title) <= chapters.MAX_TITLE:
                raise Refused(422, f"Chapter {i + 1} needs a name of at most {chapters.MAX_TITLE} letters.", f"chapter-{i}-title")
            t = self._second(now, r.get("t"), f"Chapter {i + 1}", f"chapter-{i}-t")
            new.append({"t": moments.clock(t), "title": title})
        new.sort(key=lambda c: moments.seconds(c["t"]))
        if twins := [a["t"] for a, b in zip(new, new[1:]) if a["t"] == b["t"]]:
            raise Refused(422, f"Two chapters begin at {twins[0]}.")
        same = new == [{"t": moments.clock(c["t"]), "title": c["title"]} for c in now["chapters"]]
        return self._made(now, f"{_n(len(new), 'chapter')} of {_short(now['title'] or yid)} corrected", [] if same else [("chapter", _chapters(yid), old, new)])

    @staticmethod
    def _second(now, text, what, field):
        try:
            t = moments.seconds(text)
        except ValueError:
            raise Refused(422, f"{what}: a time looks like 1:02:45.", field)
        if now["dur"] and t >= now["dur"]:
            raise Refused(422, f"{what} begins after the end of the stream, which is {moments.clock(now['dur'])} long.", field)
        return t

    def moment(self, asked):
        """Set a moment, change it (`ref`: its block in the file), or take it away."""
        from .admin import _line_of
        now, ref = self._now(asked), asked.get("ref")
        old = next((m for m in now["moments"] if m["ref"] == ref), None) if ref is not None else None
        if ref is not None and old is None:
            raise Refused(409, OLD, ask="reload")
        drop, path = [ref] if ref else [], str(moments.FILE)
        if asked.get("away"):
            return self._made(now, f"Moment taken away: \"{_short(old['title'])}\"", [("moment", path, drop, [])]) if old else now
        t, title = self._second(now, asked.get("t"), "The moment", "moment-t"), _line_of(asked.get("title"))
        if takeout.in_cut(t, now["cuts"]):
            raise Refused(422, "This minute is taken out of the site, so a moment in it would not show.", "moment-t")
        if any(m["t"] == t and m["ref"] != ref for m in now["moments"]):
            raise Refused(422, f"There is a moment at {moments.clock(t)} already.", "moment-t")
        tags = [" ".join(x.split()) for x in asked.get("tags") or [] if isinstance(x, str) and x.strip()] if isinstance(asked.get("tags"), list) else []
        new = {k: v for k, v in {**(ref or {}), "video": now["video"], "t": moments.clock(t), "title": title, "tags": tags,
                                 "start": bool(asked.get("start"))}.items() if v not in ([], False)}
        return self._made(now, f"Moment: \"{_short(title)}\"", [("moment", path, drop, [new])] if new != ref else [])


# --- days and parts ------------------------------------------------------------------------

def numbered(have, new, when):
    """([entries that change], [what they become, and the new ones]) when the streams `new` come
    into a trip. `when`: {youtube id: (date, second it began, ...)}. No day that the trip has
    gets another number: its route is told by day."""
    now, days = [dict(e) for e in have], {}
    for e in have:
        date = when.get(e["youtube_id"], (None,))[0]
        if date and e.get("day") is not None:
            days[date] = max(e["day"], days.get(date, e["day"]))
    calendar = by_calendar(days)

    def gap(a, b):
        return (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days if calendar else 1
    for yid in new:
        date, e = when[yid][0], {"youtube_id": yid}
        now.append(e)
        if not date:
            continue
        if date not in days:
            before, after = max((d for d in days if d < date), default=None), min((d for d in days if d > date), default=None)
            day = 1 if before is None and after is None else days[after] - gap(date, after) if before is None else days[before] + gap(before, date)
            if before is not None and after is not None and day >= days[after]:
                day = days[before]                       # no number is free between them
            if day < 0:
                continue                                 # long before the first day: the operator knows better
            days[date] = day
        e["day"] = days[date]
        group = [x for x in now if x.get("day") == e["day"]]
        if any("part" in x for x in group):
            e["part"] = 1 + max(x.get("part", 0) for x in group)
        elif len(group) > 1:
            for n, x in enumerate(sorted(group, key=lambda x: tuple(v or 0 if i else v or "" for i, v in enumerate(when.get(x["youtube_id"], (None, 0))[:2]))), 1):
                x["part"] = n
    changed = [(a, b) for a, b in zip(have, now) if a != b]
    return [a for a, _ in changed], [*(b for _, b in changed), *now[len(have):]]


def by_calendar(days):
    """Whether a trip counts every day, or only those with a stream. {date: day}"""
    steps = [((datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days, days[b] - days[a]) for a, b in zip(sorted(days), sorted(days)[1:])]
    return sum(n == d for d, n in steps if d > 1) > sum(n == 1 for d, n in steps if d > 1)


# --- small things --------------------------------------------------------------------------

def _entry(yid, day, part):
    return {k: v for k, v in (("youtube_id", yid), ("day", day), ("part", part)) if v is not None}


def _whole(v, low, high, what):
    if v is None or v == "":
        return None
    if isinstance(v, bool) or not isinstance(v, int) or not low <= v <= high:
        raise Refused(422, f"{what} is a whole number from {low} to {high}.")
    return v


def _file(slug):
    return f"{collections.DIR}/{slug}.toml"


def _chapters(yid):
    return f"{chapters.DIR}/{yid}.toml"


def _n(n, word):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def _short(text, most=60):
    return text if len(text) <= most else text[:most - 3].rstrip() + "..."

