"""`vodlore admin`: one page on the operator's own computer for everything that waits for a
person, and for doing by hand what automation got wrong (D-124, D-129, DESIGN section 24).

It stands on the wizard's door (door.py) and writes through edits.py, so every change is one
line under "Done today" with an "Undo". Nothing it writes is on the site before somebody
presses "Put them on the site", which runs `vodlore index` and `vodlore export`.
"""

import contextlib, datetime, functools, hashlib, io, itertools, json, math, os, re, sqlite3, subprocess, sys, threading, time
from pathlib import Path

from . import archive, chapters, checklist, checks, collections, counters, counting, db, differences, door, edits, fanlist, fixes, gamelist, geo, goal, guess, guestlist, happened, idealist, ideas, inbox, moments, news, newslist, nights, overrides, people, placelist, places, proposals, questions, rides, recap, sending, serve, settle, setup, sights, sounds, streams, takeout, team, teamlist, tiles, tokens, towns, townless, trips, twitch, ways, where, wishes, wishlist, yearly
from .door import Refused
from .export import data_dir_resolver
from .listen import HEARD, is_heard
from .report import EFF_DATE, EFF_TITLE, TODO_WHERE
from .search import candidates, context, occurrences
from .subs import BadSubs, parse_sub
from .tokenizer import fold, tokenize

LIST = 100                   # entries of one list on the page
PROPOSED = 10                # moments proposed at a time
MISTAKE = 6                  # words: a longer piece that was wrong once is not looked for elsewhere
FEW_POINTS = 5000            # of a line drawn by hand
YOUTUBE = "https://www.youtube-nocookie.com"
NAME = "localhost"           # YouTube refuses to play on a page whose address is a number (journal 0044)


class Desk:
    """One archive, while its desk is open."""

    def __init__(self, root, command="vodlore"):
        self.root, self.command = Path(root), command
        self.edits = edits.Edits(root)
        self.inbox = inbox.Inbox(self)
        self.streams_page = streams.Streams(self)
        self.counting = counting.Counting(self)
        self.years = yearly.Years(self)
        self.where = where.Where(self)
        self.townless = townless.Townless(self)
        self.differences = differences.Differences(self)
        self.rides = rides.Rides(self)
        self.questions = questions.Questions(self)
        self.wishlist = wishlist.Wishlist(self)
        self.placelist = placelist.Placelist(self)
        self.gamelist = gamelist.Gamelist(self)
        self.idealist = idealist.IdeaList(self)
        self.fanlist = fanlist.FanMaps(self)
        self.teamlist = teamlist.TeamList(self)
        self.newslist = newslist.NewsList(self)
        self.guestlist = guestlist.GuestList(self)
        self.happened = happened.Reading(self)
        self.checklist = checklist.Checklist(self)
        self.job = Job(root)
        self.setup = self.site = None
        self.found = None, []                                # the proposals, and what they were read from
        self.opening = threading.Lock()

    @contextlib.contextmanager
    def db(self, write=False):
        """The archive's database; a page that only looks can not change it."""
        path = (self.root / "archive.db").resolve()
        conn = db.connect(path) if write else sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        try:
            conn.execute("PRAGMA busy_timeout=5000")
            yield conn
        except sqlite3.Error as e:
            raise Refused(409, f"The archive's database can not be used now: {e}")
        finally:
            conn.close()

    def cfg(self):
        with contextlib.redirect_stderr(io.StringIO()):       # its warnings were said when the command started
            return archive.load_config(self.root / archive.CONFIG_NAME)

    # --- the first page ------------------------------------------------------------------

    def state(self):
        cfg = self.cfg()
        with self.db() as conn:
            pending = self.edits.waiting(edits.runs(conn))
            (videos,) = conn.execute("SELECT count(*) FROM videos").fetchone()
            settings = self.setup is not None and bool(self.setup.settings.changed) and self.job.began < self.setup.last
            return {"title": cfg.site.get("title") or self.root.resolve().name, "archive": str(self.root.resolve()),
                    "videos": videos, "waiting": self.waiting(conn, cfg), "protected": protected(conn, cfg),
                    "done": [{"id": i["id"], "at": time.strftime("%H:%M", time.localtime(i["at"])), "what": i["what"]}
                             for i in self.edits.today()],
                    "pending": [i["what"] if not i["undone"] else f"Taken back: {i['what']}" for i in pending],
                    "site": self.see(), "settings": settings, "job": self.job.state(), "command": self.command}

    def pending(self):
        """The part of state() that the bar on top shows, for the pages that change something every few seconds."""
        with self.db() as conn:
            left = self.edits.waiting(edits.runs(conn))
        return {"pending": [i["what"] if not i["undone"] else f"Taken back: {i['what']}" for i in left], "job": self.job.state()}

    def waiting(self, conn, cfg):
        """[{key, head, text, button, copy or list}]: what a person has to look at."""
        out = [{"key": "broken", "head": f"{name} is not read", "text": why + " What it said before still holds."}
               for name, why in broken_files(self.root)]
        out += self._new(conn)
        if lost := fixes.lost(conn):
            out.append({"key": "lost", "head": f"{_n(len(lost), 'correction')} {'does' if len(lost) == 1 else 'do'} not fit any more",
                        "text": "New captions came, and the wrong words are gone from them. Look, then forget the correction or write it anew.",
                        "button": "Look at it" if len(lost) == 1 else "Look at them",
                        "list": [{"video": yid, "t": f.at, "title": title, "meta": f"{_day(date)}, {fixes.clock(f.at)}",
                                  "text": f"\"{f.was}\" was \"{f.now}\"", "forget": {"at": f.at, "was": f.was}}
                                 for yid, title, date, f in lost[:LIST]]})
        if held := self._held(conn, cfg):
            last = max((h["until"] or "9999" for h in held if not h["stays"]), default=None)
            out.append({"key": "held", "head": f"Minutes of {_n(len(held), 'new stream')} wait"
                        + (f" until {_day(last)}" if last and last != "9999" else " until the stay is over" if last else ""),
                        "text": "Somebody said hotel, lobby or check in. The stay may still go on.", "button": "Read what waits",
                        "list": [{"title": h["title"], "meta": _day(h["date"]), "video": h["video"], "t": 0,
                                  "text": f"{_n(h['minutes'], 'minute')}, " + ("which stay hidden: a town you came back to, or none is written down" if h["stays"]
                                                                                       else "until " + (_day(h["until"]) if h["until"] else "the next place is known"))}
                                 for h in held[:LIST]]})
        none = conn.execute(f"SELECT youtube_id, {EFF_TITLE}, {EFF_DATE} d FROM videos WHERE subs_status='none' "
                            "AND off_site=0 ORDER BY d IS NULL, d DESC").fetchall()
        if none:
            out.append({"key": "silent", "head": f"{_n(len(none), 'stream')} {'has' if len(none) == 1 else 'have'} no captions",
                        "text": "They are found by title and by day, not by what was said.", "button": "Show them",
                        "list": [{"title": title or yid, "meta": _day(date)} for yid, title, date in none[:LIST]], "of": len(none)})
        return out

    def _new(self, conn):
        since = (datetime.date.today() - datetime.timedelta(days=streams.NEW_DAYS)).isoformat()
        (n,) = conn.execute(f"SELECT count(*) FROM videos WHERE {TODO_WHERE} AND {EFF_DATE} >= ?", (since,)).fetchone()
        if not n:
            return []
        text, trip = f"Of the last {streams.NEW_DAYS} days.", streams.Streams.follow(conn)
        if trip:
            text += f" {trip['n']} of them began on days that belong to {trip['title']} or follow it."
        return [{"key": "new", "head": f"{_n(n, 'new stream')} {'belongs' if n == 1 else 'belong'} to no trip yet", "text": text,
                 "go": "#streams", "button": "Sort it" if n == 1 else "Sort them"}]

    @staticmethod
    def _held(conn, cfg):
        """The new streams that keep minutes back, and the first day on which each may show; None for one that
        stays hidden (geo.returns). Older ones that do are no news: `protected` says how many they are."""
        rows = {vid: (yid, title, date, json.loads(held)["spans"]) for vid, yid, title, date, held in conn.execute(
            f"SELECT id, youtube_id, {EFF_TITLE}, {EFF_DATE} d, held FROM videos WHERE held IS NOT NULL ORDER BY d DESC")}
        hold, today = geo.held(conn, cfg), datetime.date.today()
        new = geo.fresh(conn, geo.hold_limit(cfg)) | (rows.keys() - hold.fresh)
        rows, until = {vid: r for vid, r in rows.items() if r[3] and vid in new}, {}
        for n in range(geo.hold_days(cfg) + 2):
            if not (left := rows.keys() - until.keys() - hold.stay):
                break
            day = today + datetime.timedelta(days=n)
            for vid in left - geo.fresh(conn, geo.hold_limit(cfg, day)):
                until[vid] = day.isoformat()
        return [{"video": yid, "title": title, "date": date, "until": until.get(vid), "stays": vid in hold.stay,
                 "minutes": max(1, round(sum(b - a for a, b in spans) / 60))} for vid, (yid, title, date, spans) in rows.items()]

    def asked(self):
        """The minutes in which somebody asks to keep something out, without those that are out
        already or that the operator left."""
        left, cuts = set(self.edits.left()), {}
        with contextlib.suppress(*edits.BROKEN):         # a broken file is a row of its own
            for c in edits.KINDS["cut"].entries(edits._text(self.root / overrides.FILE) or ""):
                cuts.setdefault(c["video"], []).append(takeout.parse_span(c["cut"]))
        with self.db() as conn:
            found = [a for a in takeout.asks(conn) if f"{a['video']}:{a['from']}" not in left
                     and not takeout.in_cut(a["t"], cuts.get(a["video"], ()))]
        return {"of": len(found), "list": found[:LIST]}

    def proposed(self):
        """Moments that somebody may want to choose (T-079). It reads the words of some hundred
        streams, so the page asks for it by a press, and the list is kept until the archive changes."""
        clips = p.stat().st_mtime_ns if (p := self.root / twitch.LIST).exists() else 0
        with self.db() as conn:
            stamp = proposals.stamp(conn), clips
            if self.found[0] != stamp:
                left, have = set(self.edits.left()), self._chosen()
                clipped = proposals.of_clips(conn, twitch.read(self.root), left, have)
                self.found = stamp, clipped + proposals.find(conn, left, have + [(p["video"], p["t"]) for p in clipped])
        out = proposals.open_ones(self.found[1], set(self.edits.left()), set(self._chosen()))
        return {"list": out[:PROPOSED], "of": len(out)}

    def _chosen(self):
        try:
            return [(b["video"], moments.seconds(b["t"])) for b in edits.KINDS["moment"].entries(edits._text(self.root / moments.FILE) or "")]
        except edits.BROKEN:
            return []                                       # a broken file is a row of its own

    def propose(self, asked):
        """Keep a proposal under the name that was typed, or say no to it."""
        yid, chapter = _yid(asked), int(_number(asked.get("chapter"), 0, 10 ** 6))
        if asked.get("keep"):
            now = self.streams_page.stream(yid)
            self.streams_page.moment({"video": yid, "mark": now["mark"], "t": moments.clock(int(_number(asked.get("t"), 0, 10 ** 6))), "title": asked.get("title")})
        else:
            self.edits.leave(proposals.key(yid, chapter))
        return self.state() | {"proposed": self.proposed()}

    def leave(self, asked):
        yid, a = _yid(asked), _number(asked.get("from"), 0, 10 ** 6)
        self.edits.leave(f"{yid}:{int(a)}")
        return self.asked()

    def told(self, asked):
        """The answer to a helper was sent; it does not have to be shown again."""
        self.edits.leave(f"told:{asked.get('id')}")
        return self.inbox.list()

    def cut(self, asked):
        yid = _yid(asked)
        a, b = (int(_number(asked.get(k), 0, 10 ** 6)) for k in ("from", "to"))
        if b <= a:
            raise Refused(422, "The end lies before the start.")
        text = f"{takeout.clock(a)}-{takeout.clock(b)}"
        self.edits.make(f"Taken out: {text} of {self._title(yid)}", [("cut", overrides.FILE, [], [{"video": yid, "cut": text}])], index=True)
        return self.state()

    # --- subtitles -----------------------------------------------------------------------

    def streams(self, query):
        want = fold(query or "").split()
        with self.db() as conn:
            rows = conn.execute(f"SELECT youtube_id, {EFF_TITLE}, {EFF_DATE} d, duration, {HEARD} FROM videos WHERE subs_status='fetched' "
                                "ORDER BY d IS NULL, d DESC, id DESC").fetchall()
            done = self.checklist.words(conn)
        hits = [r for r in rows if all(w in fold(f"{r[1] or ''} {r[2] or ''} {r[0]}") for w in want)]
        here = {p.stem for p, _ in sounds.kept(self.root)}

        def row(y, t, d, s, heard):
            return {"video": y, "title": t, "date": d, "dur": s, "heard": bool(heard), "sound": y in here, "checked": done.get(y)}
        check = [] if want else [r for r in rows if r[4] and r[0] not in done]
        return {"of": len(hits), "list": [row(*r) for r in hits[:LIST]], "unchecked": len(check),
                "check": [row(*r) for r in sorted(check, key=lambda r: r[0] not in here)[:LIST]]}

    def _stream(self, yid):
        """(row, words of the caption file, the text of its fixes, rev)."""
        with self.db() as conn:
            row = conn.execute(f"SELECT id, {EFF_TITLE}, {EFF_DATE}, duration, subs_path, yt_removed_at FROM videos "
                               "WHERE youtube_id=? AND subs_status='fetched' AND subs_path IS NOT NULL", (yid,)).fetchone()
        try:
            path = archive.own_file(self.root, row[4]) if row else None
        except OSError:
            path = None
        if not path or not path.is_file():
            raise Refused(404, "This stream has no captions.")
        cfg = self.cfg()
        try:
            words = _parsed(path, path.stat().st_mtime_ns, cfg.collapse_gap, cfg.censor_token)
        except BadSubs as e:
            raise Refused(409, f"The caption file of this stream {e}: {path.name}")
        try:
            text = fixes.path_of(self.root, yid).read_text(encoding="utf-8")
        except FileNotFoundError:
            text = ""
        return row, words, text, hashlib.sha1(f"{path}{path.stat().st_mtime_ns}\0{text}".encode()).hexdigest()[:16]

    def subs(self, yid):
        (_, title, date, dur, path, removed), words, text, rev = self._stream(yid)
        with self.db() as conn:
            done = self.checklist.words(conn).get(yid)
        try:
            have = fixes.parse(text)
        except fixes.Broken as e:
            raise Refused(409, f"{fixes.DIR}/{yid}.toml can not be read: {e}. Correct it by hand first.")
        return {"video": yid, "title": title, "date": date, "dur": dur, "rev": rev, "fixes": len(have), "removed": bool(removed),
                "pic": (self.root / f"data/pictures/{yid}.jpg").is_file(), "lines": fixes.lines(words, have), "heard": is_heard(path),
                "sound": sounds.of(self.root, yid) is not None, "checked": done, "command": self.command, **self.counting.of_stream(yid)}

    def checked(self, asked):
        """A person listened, and the words are good enough. The sound is not needed any more."""
        yid = _yid(asked)
        self._stream(yid)
        saved = self.checklist.write(yid, "subtitles", self.checklist.who(asked.get("who")), _short)
        freed = sounds.drop(self.root, yid)
        return self.subs(yid) | {"freed": freed, "saved": saved}

    def _line(self, asked):
        """What a line on the page asks for: (its stream, its words, blocks that go, fixes that come)."""
        yid, text = _yid(asked), asked.get("text")
        if not isinstance(text, str) or len(text) > fixes.MAX_TEXT:
            raise Refused(422, f"A line has at most {fixes.MAX_TEXT} letters.")
        _, words, old, rev = self._stream(yid)
        if asked.get("rev") != rev:
            raise Refused(409, "This stream's captions or corrections changed since the page read them. It shows them as they are now: "
                               "look again, then save.", ask="reload")
        pieces, have = fixes.split(words), fixes.entries(old)
        a, b = (int(_number(asked.get(k), 0, len(pieces))) for k in ("from", "to"))
        if a >= b:
            raise Refused(400, "no such line")
        where, _ = fixes.find(pieces, sorted(have))
        inside = [f for f, (i, j) in where.items() if i < b and a < j]
        return yid, pieces, [have[f] for f in inside], fixes.of_line(pieces, a, b, "".join(c for c in text if c.isprintable()))

    def fix(self, asked):
        yid, _, drop, new = self._line(asked)
        saved = self.write_fixes(yid, drop, new)["id"] if [fixes.one(e) for e in drop] != new else None
        return self.subs(yid) | {"saved": saved}

    def write_fixes(self, yid, drop, new, by="", **how):
        what = "; ".join(f"\"{f.was}\" is now \"{f.now}\"" if f.now else f"nobody said \"{f.was}\"" for f in new) or "as the captions have it"
        return self.edits.make(f"Subtitle: {_short(what)}, in {self._title(yid)}{by}", [("fix", _fixes(yid), drop, [fixes.entry(f) for f in new])],
                               index=True, **how)

    def forget(self, asked):
        yid, want = _yid(asked), (asked.get("at"), asked.get("was"))
        text = self._stream(yid)[2]
        gone = [e for f, e in fixes.entries(text).items() if (f.at, f.was) == want]
        if gone:
            self.edits.make(f"Correction forgotten: \"{_short(gone[0]['was'])}\", in {self._title(yid)}", [("fix", _fixes(yid), gone, [])], index=True)
        return self.state()

    def elsewhere(self, asked):
        """Where the words that this line corrects stand too, in the whole archive."""
        yid, pieces, _, new = self._line(asked)
        out = []
        with self.db() as conn:
            for f in [f for f in new if _wrong(f)][:3]:
                out.append({"was": f.was, "now": f.now, **self._find(conn, f.was)})
        return {"list": out}

    def _find(self, conn, was):
        ids = candidates(conn, was)
        if len(ids) > fixes.EVERYWHERE:
            return {"streams": len(ids), "times": None, "first": []}
        streams, times, first = 0, 0, []
        for _, yid, title, date, words, hits in self._places(conn, was, ids):
            streams, times = streams + 1, times + len(hits)
            first += [{"video": yid, "title": title, "date": date, "t": s, "text": context(words, s, e, 2.0)} for s, e in hits[:LIST - len(first)]]
        return {"streams": streams, "times": times, "first": first}

    @staticmethod
    def _places(conn, was, ids):
        """The streams of `ids` in which these words stand side by side, the oldest first."""
        near = re.compile(".{0,40}?".join(map(re.escape, tokenize(was))), re.S)     # looked for first: 20 times cheaper than to read each word
        for vid, yid, title, date in conn.execute(f"SELECT id, youtube_id, {EFF_TITLE}, {EFF_DATE} d FROM videos ORDER BY d IS NULL, d, id").fetchall():
            if vid not in ids:
                continue
            words = tokens.decode(conn.execute("SELECT blob FROM tokens WHERE video_id=?", (vid,)).fetchone()[0])
            if near.search(fold(" ".join(w for _, w in words))) and (hits := list(occurrences(words, was))):
                yield vid, yid, title, date, words, hits

    def everywhere(self, asked):
        was, now = (asked.get(k) if isinstance(asked.get(k), str) else "" for k in ("was", "now"))
        was, now = (" ".join("".join(c for c in t if c.isprintable()).split()) for t in (was, now))
        if not tokenize(was) or not now or max(len(was), len(now)) > fixes.MAX_TEXT:
            raise Refused(422, "Both the wrong words and the right ones are needed.")
        with self.db() as conn:
            ids = candidates(conn, was)
            if len(ids) <= fixes.EVERYWHERE:
                yids = [yid for _, yid, *_ in self._places(conn, was, ids)]
        if len(ids) > fixes.EVERYWHERE:
            raise Refused(409, f"\"{was}\" stands in {len(ids):,} streams. That many are not changed with one press: it is surely right in some of them.")
        changes, n, saved = [], 0, None
        for yid in yids:
            _, words, text, _ = self._stream(yid)
            if new := fixes.everywhere(fixes.split(words), was, now, sorted(fixes.entries(text))):
                changes.append(("fix", _fixes(yid), [], [fixes.entry(f) for f in new]))
                n += len(new)
        if changes:
            saved = self.edits.make(f"Subtitle: \"{_short(was)}\" is now \"{_short(now)}\", {_n(n, 'time')} in {_n(len(changes), 'stream')}", changes, index=True)["id"]
        return {"times": n, "streams": len(changes), "saved": saved}

    def _title(self, yid):
        with self.db() as conn:
            row = conn.execute(f"SELECT {EFF_TITLE} FROM videos WHERE youtube_id=?", (yid,)).fetchone()
        if not row:
            raise Refused(404, "no such stream")
        return _short(row[0] or yid)

    # --- the map -------------------------------------------------------------------------

    def trips(self):
        with self.db() as conn:
            rows = conn.execute(f"""SELECT c.slug, COALESCE(c.title, c.slug), max({EFF_DATE}) last FROM collections c
                LEFT JOIN video_collections m ON m.collection_id=c.id LEFT JOIN videos ON videos.id=m.video_id
                WHERE c.kind='trip' GROUP BY c.id ORDER BY last IS NULL, last DESC""").fetchall()
        return {"list": [{"slug": s, "title": t} for s, t, _ in rows]}

    def _trip(self, conn, slug):
        row = conn.execute("SELECT id, COALESCE(title, slug) FROM collections WHERE slug=? AND kind='trip'", (slug,)).fetchone()
        if not row:
            raise Refused(404, "There is no trip of this name.")
        return row

    def trip(self, slug, note=None):
        """A trip as it was, and what visitors get to see of it."""
        cfg, folder = self.cfg(), self.root / geo.DIR / slug
        with self.db() as conn:
            cid, title = self._trip(conn, slug)
            true = geo.build(conn, None, None, only=cid).get(cid, {"lines": {}, "markers": [], "bbox": None})
            seen = geo.build(conn, None, nights.on(cfg), only=cid).get(cid, {"lines": {}})
            videos = {}
            for day, yid, name, date in conn.execute(
                    f"SELECT m.day, youtube_id, {EFF_TITLE}, {EFF_DATE} FROM video_collections m JOIN videos ON videos.id=m.video_id "
                    "WHERE m.collection_id=? AND m.day IS NOT NULL ORDER BY m.day, m.part, videos.id", (cid,)):
                videos.setdefault(day, []).append({"video": yid, "title": name, "date": date})
            beds = {(n, lat, lng): bool(b) for n, lat, lng, b in conn.execute("SELECT name, lat, lng, bed FROM geo_beds WHERE collection_id=?", (cid,))}
            zones = [{"kind": k, "lng": x, "lat": y, "km": km} for k, x, y, km in conn.execute(
                "SELECT kind, lng, lat, km FROM hidden_zones WHERE used=1") if k == "private" or nights.on(cfg)]
            stops, lost = ways.read(conn, cid)
            spots, went = ways.places(conn, stops)
            id_of = dict(conn.execute("SELECT v.id, youtube_id FROM video_collections JOIN videos v ON v.id=video_id WHERE collection_id=?", (cid,)))
        try:
            hand, drawn = geo.read_hand(folder), self._drawn(slug)
            ordered = {e["day"] for e in self._by_hand(slug) if "stops" in e}
        except geo.GeoError as e:
            raise Refused(409, str(e))
        all_days = {*videos, *true["lines"]}
        days, of_day = [], ways.by_day(stops)

        def went_on(s):
            c = s["came"]
            why = c["why"] and {**c["why"], **({"v": id_of[c["why"]["v"]]} if "v" in c["why"] else {})}
            return {"km": round(c["km"], 1), "by": c["by"], "why": why, "line": c["line"], "said": "said" in c}
        for d in range(min(all_days), max(all_days) + 1) if all_days else ():
            km, shown = (sum(geo.Spine(line).cum[-1] for line in t["lines"].get(d, ())) for t in (true, seen))
            days.append({"day": d, "date": next((v["date"] for v in videos.get(d, ())), None), "videos": videos.get(d, []),
                         "by": "hand" if d in drawn else "file" if d in true["lines"] else None, "km": round(km, 1), "seen": round(shown, 1)})
            if here := of_day.get(d):
                days[-1] |= {"stops": [{"name": s["name"], "at": s["at"], "v": id_of[s["v"]], "t": s["t"], "from": s["from"], "before": s["day"] != d,
                                        "bed": bool(beds.get((s["name"], s["at"][1], s["at"][0])))} for s in here],
                             "legs": [went_on(s) for s in here[1:]], "went": [[spots[n][0], *by] for n, *by in went[d]], "lost": lost.get(d, []), "own": d in ordered}
        lines = {d: [[p[:2] for p in (line[i] for i in geo.thin(line, geo.ROUTE_ERROR_M / 111_200))] for line in ls]
                 for d, ls in true["lines"].items()}
        own = {(b.get("name", b.get("of")), b.get("lat", (b.get("at") or [0, 0])[0]), b.get("lng", (b.get("at") or [0, 0])[1])): b for b in hand}
        places, shown = [], {(m["name"], m["lat"], m["lng"]) for m in seen.get("markers", ())}
        for m in true["markers"]:
            if "town" in m:                          # it is said on the page of the stream
                continue
            b = own.get((m["name"], m["lat"], m["lng"]))
            ref = {"of": m["name"], "at": [m["lat"], m["lng"]]} if b is None else {"of": b["of"], "at": b["at"]} if "of" in b else {"own": b}
            at = (m["name"], m["lat"], m["lng"])
            places.append({"name": m["name"], "lat": m["lat"], "lng": m["lng"], "moments": len(m["m"]), "ref": ref, "changed": b is not None,
                           "bed": beds.get(at), "told": b is not None and "bed" in b, "seen": at in shown})
        private = [{"name": e.get("name", ""), "lat": e["lat"], "lng": e["lng"], "km": e.get("radius_km", 1), "ref": e}
                   for e in edits.KINDS["private"].entries(edits._text(self.root / nights.FILE) or "")]
        box = true["bbox"] or [-10, 35, 30, 60]
        return {"slug": slug, "title": title, "days": days, "lines": lines, "zones": zones, "places": places, "private": private,
                "hidden": [b for b in hand if b.get("hidden")], "bbox": box, "note": note, "nights": nights.on(cfg),
                "land": trips.land(box), "tiles": [n for n in ("world", slug) if (self.root / tiles.TILES / f"{n}.pmtiles").is_file()]}

    def _drawn(self, slug):
        """{day: its entry} of the days drawn by hand."""
        text = edits._text(self.root / geo.DIR / slug / geo.HAND_LINES)
        return {e["day"]: e for e in edits.KINDS["line"].entries(text or "") if "from" not in e and "stops" not in e}

    def _by_hand(self, slug):
        return edits.KINDS["line"].entries(edits._text(self.root / geo.DIR / slug / geo.HAND_LINES) or "")

    def _map(self, slug, what, changes, **how):
        """Write a change of the map and let the database read it, so the page can say what
        visitors will see."""
        item = self.edits.make(what, changes, **how)
        return self.trip(slug, self.reread()) | {"saved": item["id"]}

    def reread(self):
        """None, or why the database could not read the operator's files now."""
        try:
            with archive.Lock(self.root), self.db(write=True) as conn, contextlib.redirect_stdout(io.StringIO()):
                settle.corrections(conn, self.cfg(), self.root)
                settle.files(conn, self.root)
        except SystemExit as e:
            return f"Saved. The numbers here are from before: {e}"

    def reread_ticks(self):
        """Only the files that an answer about a stream writes: a second less than all of them."""
        try:
            with archive.Lock(self.root), self.db(write=True) as conn, contextlib.redirect_stdout(io.StringIO()):
                places.apply(conn, self.root)
                towns.apply(conn, self.root)
                checks.apply(conn, self.root)
        except SystemExit as e:
            return f"Saved. The page is from before: {e}"

    def day(self, asked):
        slug, day, line = asked.get("trip"), asked.get("day"), asked.get("line")
        with self.db() as conn:
            _, title = self._trip(conn, slug)
        if isinstance(day, bool) or not isinstance(day, int) or not 0 <= day < 10_000:
            raise Refused(400, "no such day")
        old = self._drawn(slug).get(day)
        if line is None:
            what, new = f"The line drawn for day {day} of {_short(title)} is taken away", []
        else:
            line = _line(line)
            km = geo.Spine(line).cum[-1]
            what, new = f"Day {day} of {_short(title)} has a line, {km:.0f} km", [{"day": day, "line": line}]
        if (old and [old]) == new or not (old or new):
            return self.trip(slug)
        return self._map(slug, what, [("line", f"{geo.DIR}/{slug}/{geo.HAND_LINES}", [old] if old else [], new)])

    def _a_day(self, asked):
        """(trip, its title, day, what the desk knows of that day) of a press about stops."""
        slug, day = asked.get("trip"), asked.get("day")
        with self.db() as conn:
            _, title = self._trip(conn, slug)
        have = next((d for d in self.trip(slug)["days"] if d["day"] == day and not isinstance(day, bool)), None)
        if not have or "stops" not in have:
            raise Refused(400, "no such day")
        return slug, _short(title), day, have

    def way(self, asked):
        """How it went on from one stop of a day to the next: `by`, the kind, "" for nobody knows; `line`, drawn by hand, None
        takes the line away; `forget`: as the program has it. `from` and `to` say which (D-278)."""
        slug, title, day, have = self._a_day(asked)
        ends = [asked.get("from"), asked.get("to")]
        n = next((i for i, (a, b) in enumerate(itertools.pairwise(have["stops"])) if [a["at"], b["at"]] == ends), None)
        old = next((e for e in self._by_hand(slug) if e["day"] == day and "from" in e and n is not None and max(
            ways.km(e["from"], ends[0]), ways.km(e["to"], ends[1])) <= ways.SAME_KM or [e.get("from"), e.get("to")] == ends), None)
        if n is None and not (old and asked.get("forget")):
            raise Refused(409, "These stops changed meanwhile. The page shows them as they are now.", ask="reload")
        new = {} if asked.get("forget") else {k: v for k, v in (old or {}).items() if k in ("by", "line")}
        a, b = (_short(have["stops"][i]["name"]) for i in (n, n + 1)) if n is not None else ("a stop", "another")
        what = f"Day {day} of {title}: from {a} to {b} "
        if "by" in asked:
            if asked["by"] not in (*ways.KINDS, ""):
                raise Refused(400, "no such way to travel")
            new["by"], what = asked["by"], what + (WENT[asked["by"]] if asked["by"] else "is unknown")
        elif "line" in asked:
            new.pop("line", None)
            if asked["line"] is not None:
                new["line"] = _line(asked["line"])
            what += f"has a line, {geo.Spine(new['line']).cum[-1]:.1f} km" if "line" in new else "has no line any more"
        else:
            what += "is as the program has it"
        new = [{"day": day, "from": ends[0], "to": ends[1], **new}] if new else []
        if (old and [old]) == new or not (old or new):
            return self.trip(slug)
        return self._map(slug, what, [("line", f"{geo.DIR}/{slug}/{geo.HAND_LINES}", [old] if old else [], new)])

    def stops(self, asked):
        """The stops of a day in another order, with one more or one less. `stops` None: as the program has them."""
        slug, title, day, have = self._a_day(asked)
        old = next((e for e in self._by_hand(slug) if e["day"] == day and "stops" in e), None)
        new = []
        if asked.get("stops") is not None:
            streams, rows = {v["video"] for v in have["videos"]}, asked["stops"]
            if not isinstance(rows, list) or not 1 <= len(rows) <= ways.MOST or not all(isinstance(s, dict) for s in rows):
                raise Refused(422, f"A day has 1 to {ways.MOST} stops.")
            for s in rows:
                if s.get("v") not in streams:
                    raise Refused(422, "A stop belongs to a stream of this day.")
                new.append({"name": _line_of(s.get("name")), "at": _line([s.get("at"), s.get("at")])[0], "v": s["v"],
                            "t": None if s.get("t") is None else _number(s["t"], 0, 10 ** 6), "from": "town" if s.get("from") == "town" else "hand"})
        elif not old:
            return self.trip(slug)
        what = f"Day {day} of {title}: " + (f"{len(new)} stops in this order" if new else "the stops as the program has them")
        return self._map(slug, what, [("line", f"{geo.DIR}/{slug}/{geo.HAND_LINES}", [old] if old else [], [{"day": day, "stops": new}] if new else [])])

    def place(self, asked, by="", **how):
        """Add, change, hide or take away a place, or say whether somebody slept there. `ref` says
        which: {"own": its block}, or the name and position that a file gave it."""
        slug, ref, do = asked.get("trip"), asked.get("ref"), asked.get("do")
        with self.db() as conn:
            _, title = self._trip(conn, slug)
        have = geo.read_hand(self.root / geo.DIR / slug)
        raw = edits.KINDS["place"].entries(edits._text(self.root / geo.DIR / slug / geo.HAND_PLACES) or "")
        old = None
        if ref is not None:
            if not isinstance(ref, dict):
                raise Refused(400, "no such place")
            want = ref.get("own") or ref
            old = next((r for r, b in zip(raw, have) if b == want or "of" in b and (b["of"], b["at"]) == (want.get("of"), want.get("at"))), None)
            if "own" in ref and old is None:
                raise Refused(409, "This place changed meanwhile. The page shows it as it is now.", ask="reload")
        new = {k: v for k, v in (old or {}).items() if k != "hidden"} or ({"of": _line_of(ref.get("of")), "at": _spot(ref.get("at"))} if ref else {})
        if do in ("save", "add"):
            new |= {"name": _line_of(asked.get("name")), "lat": round(_number(asked.get("lat"), -90, 90), 6),
                    "lng": round(_number(asked.get("lng"), -180, 180), 6)}
            what = f"Place {'added' if ref is None else 'changed'}: {_short(new['name'])}"
        elif do == "hide" and ref and "own" not in ref:
            new = {k: new[k] for k in ("of", "at")} | {"hidden": True}
            what = f"Place hidden: {_short(new['of'])}"
        elif do in ("slept", "awake") and ref:
            new["bed"] = do == "slept"
            what = f"{'Somebody' if new['bed'] else 'Nobody'} slept at {_short(new.get('name') or new['of'])}"
        elif do == "back" and old:
            what, new = f"Place as the files have it: {_short(old.get('of') or old['name'])}", None
        elif do == "away" and old and "of" not in old:
            what, new = f"Place taken away: {_short(old['name'])}", None
        else:
            raise Refused(400, "nothing to do")
        if old == new:
            return self.trip(slug)
        return self._map(slug, f"{what}, on the map of {_short(title)}{by}",
                         [("place", f"{geo.DIR}/{slug}/{geo.HAND_PLACES}", [old] if old else [], [new] if new else [])], **how)

    def private(self, asked):
        """A private place: inside its circle nothing shows, on no trip and no day (D-123)."""
        slug, ref = asked.get("trip"), asked.get("ref")
        have = edits.KINDS["private"].entries(edits._text(self.root / nights.FILE) or "")
        if ref is not None:
            if ref not in have:
                raise Refused(409, "This place changed meanwhile. The page shows it as it is now.", ask="reload")
            if not asked.get("sure"):
                raise Refused(409, "Everything inside this circle can then be on the site again.", ask="Take the private place away")
            return self._map(slug, "A private place taken away", [("private", nights.FILE, [ref], [])])
        new = {"name": _line_of(asked.get("name")), "lat": round(_number(asked.get("lat"), -90, 90), 6),
               "lng": round(_number(asked.get("lng"), -180, 180), 6), "radius_km": _number(asked.get("km"), 0.2, 50)}
        return self._map(slug, "A private place added", [("private", nights.FILE, [], [new])])

    def see(self):
        """The address at which this computer shows the finished site, None before there is one."""
        folder = self.root / "site"
        if self.site is None and (folder / "index.html").is_file():
            self.site = door.Server(functools.partial(_Quiet, directory=str(folder))).open()       # it holds the port of ::1, too
        return self.site and f"http://{NAME}:{self.site.server_port}/"

    def close(self):
        self.counting.close()
        self.happened.close()
        for server in filter(None, (self.setup, self.site)):
            server.shutdown()
            server.server_close()

    # --- taking back, and the site ---------------------------------------------------------

    def undo(self, asked):
        ids = asked.get("ids")
        if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
            raise Refused(400, "no such change")
        files = self.edits.undo(ids)
        if all(f in (str(places.FILE), str(towns.FILE)) or f.startswith(f"{checks.DIR}/") for f in files):
            self.reread_ticks()
        else:
            self.reread()
        return self.pending() if asked.get("short") else self.state()      # a page that is not the start page needs no more

    def write(self, asked):
        self.job.start()
        return {"job": self.job.state()}

    def settings(self, asked):
        """Open the wizard beside the desk, once."""
        if self.setup is not None and self.setup.closed.is_set():
            self.setup.shutdown()
            self.setup.server_close()
            self.setup = None
        if self.setup is None:
            self.setup = setup.Server(self.root, command=self.command).open()
        self.setup.last = time.monotonic()
        return {"address": self.setup.address}


class _Quiet(serve.RangeHandler):
    def log_message(self, *args):
        pass


class Job:
    """`vodlore index`, then `vodlore export`, as programs of their own: what they need of memory
    is given back, and what they say is shown when they fail. Before them the server is asked, when there is one:
    without an answer the site is written all the same, and the desk says so."""

    STEPS = (("receive sync", "Asking the server"), ("index", "Reading the captions"), ("export", "Writing the pages"))

    def __init__(self, root):
        self.root, self.thread, self.said, self.failed, self.silent, self.began = Path(root).absolute(), None, None, None, None, 0.0

    @property
    def runs(self):
        return self.thread is not None and self.thread.is_alive()

    def state(self):
        return {"runs": self.runs, "said": self.said, "failed": self.failed, "silent": self.silent, "seconds": round(time.monotonic() - self.began)}

    def start(self):
        if not self.runs:
            self.failed, self.silent, self.said, self.began = None, None, self.STEPS[1][1], time.monotonic()
            self.thread = threading.Thread(target=self._run)
            self.thread.start()

    def _run(self):
        for step, said in self.STEPS:
            if (asks := step == "receive sync") and not sending.ready(self.root):
                continue
            self.said = said
            # Python looks for modules in the folder it is started in, and an archive can come from somebody else. -P stops
            # that, but not an empty entry in PYTHONPATH ("/usr/x:"), which means the same folder: so it starts in /.
            r = subprocess.run([sys.executable, "-P", "-m", "vodlore.cli", "-C", str(self.root), *step.split()], cwd="/", umask=archive.usual_umask(), stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=os.environ | {"NO_COLOR": "1"})
            if not r.returncode:
                continue
            why = "\n".join(r.stdout.decode("utf-8", "replace").strip().splitlines()[-6:]) or f"{step} ended with {r.returncode}"
            if not asks:
                self.failed = why
                return
            self.silent = why


# --- small things --------------------------------------------------------------------------

_cache = {}


def _parsed(path, stamp, gap, censor):
    """The words of a caption file; the last one read is kept, a stream has up to 50,000."""
    key = (str(path), stamp, gap, censor)
    if key not in _cache:
        words = parse_sub(path, gap, censor)
        _cache.clear()
        _cache[key] = words
    return _cache[key]


def _returned(conn):
    """How many streams keep what they say about hotels for good, and how many of them for want of a town."""
    stay = geo.returns(conn)
    (bare,) = conn.execute("SELECT count(*) FROM videos WHERE id NOT IN (SELECT video_id FROM towns)").fetchone()
    return f"{_n(len(stay), 'stream')}" + (f", {bare:,} of them because no town is written down" if bare else "")


def protected(conn, cfg):
    """[{on, name, text}]: what the site keeps to itself, and what an operator switched off."""
    zones = dict(conn.execute("SELECT kind, count(*) FROM hidden_zones WHERE used=1 GROUP BY kind"))
    (days,) = conn.execute("SELECT count(*) FROM geo_routes").fetchone()
    (words,) = conn.execute("SELECT count(*) FROM blocked_words").fetchone()
    delay = cfg.site.get("place_delay_days", geo.PLACE_DELAY_DAYS)
    loud = {k: s.split(": ", 1)[1] for s in geo.loud(cfg) for k in ("hide_nights", "hold_minutes", "hold_returns") if k in s.split(":")[0]}

    def row(key, name, text):
        return {"on": key not in loud, "name": name, "text": loud.get(key, text)}
    return [row("hide_nights", "Nights are not on the map", f"{_n(days, 'day')} of the routes, {_n(zones.get('night', 0), 'hidden zone')}"),
            row("hold_minutes", "Minutes about hotels wait", f"{_n(geo.hold_days(cfg), 'day')}, with others by chance"),
            *([row("hold_returns", "Hotels of towns you come back to stay hidden", _returned(conn))] if cfg.site.get("hold_minutes", True) else []),
            row("place_delay_days", "Places wait until a stay is over", _n(delay, "day")) if delay else
            row("place_delay_days", "Places show at once", f"what is said about hotels still waits {_n(geo.hold_days(cfg), 'day')}" if cfg.site.get("hold_minutes", True) else "0 days")
            | {"on": False, "none": True},                    # a tick says "protected", and here somebody chose that it is not
            {"on": bool(zones.get("private")), "none": not zones.get("private"), "name": "Private places",
             "text": f"{_n(zones['private'], 'place')}, on no page" if zones.get("private") else
             "none given: a home on a route shows until it is marked on the map"},
            {"on": bool(words), "none": not words, "name": "Words that never appear", "text": _n(words, "word") if words else "none given"}]


def broken_files(root):
    """[(file, what is wrong)] of the operator's own files that a command would skip."""
    out = []
    root = Path(root)
    files = [(overrides.FILE, "cut"), (nights.FILE, "private"), ("data/diary/moments.toml", "moment"),
             (str(counters.FILE), "counter"), (str(recap.FILE), "challenge"), (str(places.FILE), "visit"), (str(towns.FILE), "town"), (str(goal.FILE), "goal"), (str(wishes.FILE), "wish"), (str(ideas.FILE), "idea"), (str(team.TEAM), "person"), (str(sights.FILE), "sight"), (str(guess.FILE), "picture"), (str(people.FILE), "guest"), (str(news.FILE), "answer")]
    files += [(str(checks.DIR / f"{p}.toml"), f"tick {p}") for p in checks.POINTS]
    files += [(str(p.relative_to(root)), "fix") for p in sorted((root / fixes.DIR).glob("*.toml"))]
    files += [(str(p.relative_to(root)), "chapter") for p in sorted((root / chapters.DIR).glob("*.toml"))]
    files += [(str(p.relative_to(root)), "member") for p in sorted((root / collections.DIR).glob("*.toml"))]
    files += [(str(p.relative_to(root)), "place") for p in sorted((root / geo.DIR).glob(f"*/{geo.HAND_PLACES}"))]
    for name, kind in files:
        try:
            edits.KINDS[kind].check(edits._text(root / name) or "")
        except (*edits.BROKEN, Refused) as e:
            out.append((name, f"{e}."))
    return out


def _wrong(f):
    """Whether these words are wrong wherever they stand. A word that was only missing here says
    nothing about other places."""
    was, now = tokenize(f.was), tokenize(f.now)
    return 0 < len(was) <= MISTAKE and now and was != now and now[:len(was)] != was and now[-len(was):] != was


def _day(iso):
    if not iso:
        return "undated"
    d = datetime.date.fromisoformat(iso)
    return f"{d.day} {d:%B %Y}"


def _n(n, word):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def _short(text, most=60):
    return text if len(text) <= most else text[:most - 3].rstrip() + "..."


def _fixes(yid):
    return f"{fixes.DIR}/{yid}.toml"


def _yid(asked):
    yid = asked.get("video")
    if not isinstance(yid, str) or not checks.diary.KEY_RE.fullmatch(yid):
        raise Refused(400, "no such stream")
    return yid


def _asked(query):
    """A question about a line that came in the address: it writes nothing and needs no lock."""
    try:
        return query | {k: int(query[k]) for k in ("from", "to")}
    except (KeyError, ValueError):
        return _bad()


def _bad():
    raise Refused(400, "not a position")


def _number(v, low, high):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not low <= v <= high:
        raise Refused(422, f"A number from {low} to {high} is needed.")
    return v


def _spot(at):
    return [_number(at[0], -90, 90), _number(at[1], -180, 180)] if isinstance(at, list) and len(at) == 2 else _bad()


def _line_of(text):
    text = " ".join("".join(c for c in text if c.isprintable()).split()) if isinstance(text, str) else ""
    if not 0 < len(text) <= 200:
        raise Refused(422, "A name of one line is needed, at most 200 letters.", "name")
    return text


def _line(points):
    """[[longitude, latitude], ...] that the page sent, checked."""
    if not isinstance(points, list) or not 2 <= len(points) <= FEW_POINTS:
        raise Refused(422, f"A line has 2 to {FEW_POINTS:,} points.")
    return [[round(_number(p[0], -180, 180), 6), round(_number(p[1], -90, 90), 6)] if isinstance(p, list) and len(p) == 2 else _bad() for p in points]


WENT = {"plane": "by plane", "train": "by train", "bus": "by bus", "car": "by car", "scooter": "on a scooter", "bike": "by bike", "boat": "by boat", "foot": "on foot"}


# --- the door ------------------------------------------------------------------------------

FILES = {"": ("admin_page/index.html", "text/html"), "door.js": ("setup_page/door.js", "text/javascript"),
         "player.js": ("site/player.js", "text/javascript"), "icons.js": ("site/icons.js", "text/javascript"),
         "app.css": ("site/app.css", "text/css"), "admin.css": ("admin_page/admin.css", "text/css"),
         **{f"{n}.js": (f"admin_page/{n}.js", "text/javascript") for n in ("desk", "streams", "sound", "subtitles", "draw", "stops", "fanlist", "counters", "year", "spot", "check", "countries", "sheet", "happened", "wishes", "ideas", "team", "news", "feedback", "guests", "placelist", "game")}}
TYPES = {".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".png": "image/png",
         ".pbf": "application/x-protobuf"}


class Server(door.Server):
    name = NAME

    def __init__(self, root, port=0, command="vodlore"):
        super().__init__(Handler, port)
        self.desk = Desk(root, command)


class Handler(door.Handler):
    max_body = 1024 * 1024
    # the map library works in a blob of its own and hands pictures over as blobs; YouTube's
    # player is the only thing from outside, and it is there after a press
    policy = door.policy(img_src="'self' data: blob:", media_src="'self'", worker_src="blob:", child_src="blob:", frame_src=YOUTUBE)

    def page(self, name):
        if name in FILES:
            path, kind = FILES[name]
            folder, _, file = path.partition("/")
            return data_dir_resolver(folder) / file, kind + "; charset=utf-8"
        root = self.server.desk.root
        if m := re.fullmatch(r"tiles/([a-z0-9-]{1,64}\.pmtiles)", name):
            return root / tiles.TILES / m[1], "application/octet-stream"
        if m := re.fullmatch(r"pictures/((?:at/[A-Za-z0-9_-]{11}_[0-9]{1,9}(?:_[0-9]{1,9})?|[A-Za-z0-9_-]{11})\.jpg)", name):
            return root / "data/pictures" / m[1], "image/jpeg"
        if m := re.fullmatch(rf"sound/({checks.diary.KEY_RE.pattern})", name):
            path = sounds.of(root, m[1])
            return path and (path, sounds.TYPES[path.suffix])
        if name.startswith("vendor/"):
            vendor = (data_dir_resolver("site") / "vendor").resolve()
            path = (vendor / name[7:].replace("%20", " ")).resolve()
            if path.is_relative_to(vendor) and path.suffix in TYPES:
                return path, TYPES[path.suffix]

    def get(self, name, query):
        d = self.server.desk
        kind, _, rest = name.partition("/")
        if kind == "subs" and checks.diary.KEY_RE.fullmatch(rest):
            return lambda: d.subs(rest), True
        if kind == "trip" and re.fullmatch(r"[a-z0-9-]{1,64}", rest):
            return lambda: d.trip(rest), True
        if kind == "stream" and checks.diary.KEY_RE.fullmatch(rest):
            return lambda: d.streams_page.stream(rest), True
        if kind == "happened" and checks.diary.KEY_RE.fullmatch(rest):
            return lambda: d.happened.of(rest), True
        if name == "checklist":
            return lambda: d.checklist.overview(query), False
        if name == "where":
            return d.where.list, True
        if name == "pending":
            return d.pending, True
        if name == "check":
            return d.questions.list, True
        if kind == "question" and (m := re.fullmatch(rf"([a-z]+)/((?:[a-z]+\.)?(?:{checks.diary.KEY_RE.pattern}))", rest)):
            return lambda: d.questions.question(m[1], m[2]), True
        if kind == "sheet" and re.fullmatch(r"[0-9]{4}", rest):
            return lambda: d.where.sheet(rest), True
        if name == "sort":
            return lambda: d.streams_page.list(query), False
        if name == "places":
            return lambda: d.counting.places(query), False
        if name == "guide":
            return lambda: d.idealist.guide(query), False
        if name == "ideas":
            return lambda: d.idealist.list(query), False
        if name == "team":
            return d.teamlist.list, True
        if kind == "team" and team.NUMBER.fullmatch(rest):
            return lambda: d.teamlist.changes(rest), False
        if name == "news":
            return d.newslist.list, False
        if name == "feedback":
            return d.teamlist.feedback, False
        if name == "placelist":
            return lambda: d.placelist.list(query), False
        if name == "gamelist":
            return lambda: d.gamelist.list(query), False
        if name == "guests":
            return lambda: d.guestlist.list(query), False
        if name == "wishes":
            return lambda: d.wishlist.list(query), False
        if name in ("year", "month"):
            return lambda: {"year": d.years.list, "month": d.years.month}[name](query), False
        return {"state": (d.state, True), "counters": (d.counting.list, True), "suggested": (d.inbox.list, True), "asked": (d.asked, False), "proposed": (d.proposed, False), "trips": (d.trips, True),
                "job": (d.job.state, False), "elsewhere": (lambda: d.elsewhere(_asked(query)), False), "streams": (lambda: d.streams(query.get("q")), False)}.get(name)

    def post(self, name, asked):
        d = self.server.desk
        do = {n: getattr(d, n) for n in ("fix", "checked", "forget", "everywhere", "cut", "leave", "propose", "told", "day", "way", "stops", "place", "private",
                                         "undo", "write", "settings")}.get(name)
        do = do or {"open": d.inbox.open, "accept": d.inbox.accept, "refuse": d.inbox.refuse}.get(name)
        do = do or {n: getattr(d.streams_page, n) for n in ("put", "out", "judge", "about", "chapters", "moment")}.get(name)
        do = do or {n: getattr(d.counting, n) for n in ("counter", "count", "challenge")}.get(name)
        do = do or {n: getattr(d.years, n) for n in ("pick", "word")}.get(name)
        do = do or {n: getattr(d.where, n) for n in ("rights", "goal", "own", "never", "nobody", "towns")}.get(name)
        do = do or {"named": d.townless.named, "town": d.townless.put, "differ": d.differences.answer, "said": d.questions.said, "later": d.questions.later, "doubt": d.questions.doubt, "came": d.rides.came, "noride": d.rides.noride}.get(name)
        do = do or {"wish": d.wishlist.wish, "nowish": d.wishlist.nowish, "fan-look": d.fanlist.look, "fan-take": d.fanlist.take, "idea": d.idealist.idea, "idea-done": d.idealist.done, "idea-pick": d.idealist.pick, "place-kind": d.placelist.sort, "game-picture": d.gamelist.picture, "person": d.teamlist.person, "team-back": d.teamlist.back, "guest": d.guestlist.guest, "guest-said": d.guestlist.said, "ask-server": d.teamlist.ask, "sent-away": d.teamlist.away, "heard": d.teamlist.feedback, "news-put": d.newslist.put}.get(name)
        do = do or {"tick": d.checklist.tick, "letread": d.happened.start, "noline": d.happened.refuse}.get(name)
        return do and (lambda: do(asked))


def run(root, port=0, browser=True, idle=door.IDLE, chdir=None):
    """Serve the desk until it is closed, Ctrl-C, or `idle` seconds without a request."""
    root = Path(root)
    archive.load_config(root / archive.CONFIG_NAME)     # a broken file is said here, not in the page
    db.connect(root / "archive.db").close()             # an archive from before gets today's tables
    try:
        server = Server(root, port, door.started_as(chdir))
    except OSError as e:
        raise SystemExit(f"admin: port {port} can not be used ({e.strerror}) - leave --port away, or name another")
    desk = server.desk

    def busy():
        return desk.job.runs or desk.happened.runs or desk.setup is not None and time.monotonic() - desk.setup.last < idle
    said = door.stay(server, "The admin's desk", root, browser, idle, busy)
    desk.close()
    if desk.job.runs:
        print("The site is still being written; this ends when it is done.", flush=True)
        desk.job.thread.join()
    with desk.db() as conn:
        left = len(desk.edits.waiting(edits.runs(conn)))
    print(f"The desk is {said}." if said == "closed" else f"The desk {said}.",
          f"{_n(left, 'change')} not on the site yet: run  {desk.command} index  and  {desk.command} export" if left else "Every change is on the site.")
