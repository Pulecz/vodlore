"""The desk's page "Where" (T-114, D-160): stay after stay, a person says in which country it was.

What the stays are comes from stays.py. An answer writes the countries of its streams into
places.toml and a tick with a name and a day into data/checks/countries.toml, as one change with
one Undo. The sheet of a year (T-132, D-168) answers many stays with one press, and each of them is
still a change of its own. Nothing here is read by a program afterwards as anything but the word of a person.
"""

import datetime
import json
from collections import Counter

from . import checks, compare, edits, geo, goal, moments, places, reading, stays, takeout, towns
from .door import Refused
from .report import EFF_DATE, EFF_TITLE


LINES = 5                    # lines that speak for the country
AGAINST = 3                  # and for the one that comes next, when it is not clear
CHAPTERS = 2                 # of them, the names of chapters
LOST = 12                    # countries that are named and lie in no stay
LOOK = 12                    # streams of a stay whose words are read for them
MOST = 6                     # countries of one stretch
TOWNS = 200                  # towns of one answer
MEANT = 8                    # towns shown for one name
ROWS = 400                   # stays of one sheet
TITLES = 3                   # of a stay that its row shows
GROUP = "where"              # of the log: hundreds of stays push no other change out of it


class Where:
    def __init__(self, desk):
        self.desk = desk
        self.routes = None, {}

    # --- what the page shows -------------------------------------------------------------------

    def _routes(self, conn):
        """The routes take a second to read, so they are kept until a file of them changes."""
        files = [p for d in (geo.DIR, "data/collections") for p in (self.desk.root / d).rglob("*") if p.is_file()]
        stamp = len(files), max((p.stat().st_mtime_ns for p in files), default=0)
        if self.routes[0] != stamp:
            self.routes = stamp, stays.routes(conn)
        return self.routes[1]

    def _stays(self, conn):
        return stays.propose(conn, self._routes(conn), reading.found(conn))

    def list(self, query=None):
        with self.desk.db() as conn:
            found, yid, aside = self._stays(conn), dict(conn.execute("SELECT id, youtube_id FROM videos")), set(self.desk.edits.left())
            until = checks.sure_until(conn)
            (undated,) = conn.execute(f"SELECT count(*) FROM videos WHERE off_site=0 AND {EFF_DATE} IS NULL").fetchone()
            who = self.desk.checklist.last(conn)
            (read,) = conn.execute("SELECT count(*) FROM read_where").fetchone()
            count, held = self._count(conn, found, aside), checks.holding(conn, "towns")
            (bare,) = conn.execute("SELECT count(*) FROM videos v WHERE off_site=0 AND EXISTS (SELECT 1 FROM visits p WHERE p.video_id=v.id AND p.kind='stream') "
                                   "AND NOT EXISTS (SELECT 1 FROM towns t WHERE t.video_id=v.id)").fetchone()
        rows = [{"video": yid[s["videos"][0]], "code": s["code"], "name": _name(s["code"]), "from": s["from"], "to": s["to"], "n": len(s["videos"]), "towns": all(vid in held for vid in s["videos"]),
                 "state": _state(s, yid, aside)} for s in found]
        return {"stays": rows, "sheets": _sheets(rows), "all": sum(r["n"] for r in rows), "checked": sum(r["n"] for r in rows if r["state"] == "checked"), "undated": undated, "count": count,
                "until": until, "bare": bare, "compared": (self.desk.root / compare.FILE).is_file(), "read": read, "who": who, "world": [[c, n] for c, (n, _) in sorted(places.world().items(), key=lambda x: x[1][0])]}

    def sheets(self, conn, found):
        """[(year, how many stays its sheet has), ...]"""
        yid, aside, held = dict(conn.execute("SELECT id, youtube_id FROM videos")), set(self.desk.edits.left()), checks.holding(conn, "towns")
        return _sheets([{"code": s["code"], "from": s["from"], "state": _state(s, yid, aside), "towns": all(v in held for v in s["videos"])} for s in found])

    def _count(self, conn, found, aside):
        """The goal, the own counts, how many countries are found, and which are named and in no stay."""
        text, broken = edits._text(self.desk.root / goal.FILE) or "", None
        try:
            want, own, never = goal.parse(text)
            refs = edits.KINDS["own"].entries(text)
        except goal.Broken as e:
            want, own, never, refs, broken = None, [], [], [], f"{goal.FILE} can not be read: {e}. Correct it by hand first."
        about = {y: (vid, title, date) for vid, y, title, date in conn.execute(f"SELECT id, youtube_id, {EFF_TITLE}, {EFF_DATE} FROM videos")}
        name = {vid: (y, title, date) for y, (vid, title, date) in about.items()}
        noted = {}
        for vid, code in conn.execute("SELECT p.video_id, p.country FROM visits p JOIN videos v ON v.id=p.video_id WHERE v.off_site=0 AND p.kind='stream' ORDER BY p.country"):
            noted.setdefault(vid, []).append(code)
        there = {c for codes in noted.values() for c in codes}
        all_of_them = there | {s["code"] for s in found} - {stays.NOWHERE}
        at = {vid: s["code"] for s in found for vid in s["videos"]}
        rows = []
        for code, lines in stays.lost(conn, all_of_them):
            if f"lost:{code}" in aside or code in never or len(rows) == LOST:
                continue
            vid, t, text, by = lines[0]
            y, title, date = name[vid]
            codes = noted.get(vid) or [at[vid]] if at.get(vid) else noted.get(vid, [])
            rows.append({"code": code, "name": _name(code), "video": y, "title": title, "date": date, "t": t, "text": text, "by": by, "more": len(lines) - 1,
                         "with": [{"code": c, "name": _name(c)} for c in codes]})
        own = [{"n": e["n"], "video": e["video"], "t": e["t"], "day": e["day"] or about.get(e["video"], (0, 0, None))[2], "ref": ref} for e, ref in zip(own, refs)]
        return {"goal": want, "own": sorted(own, key=lambda e: e["day"] or ""), "found": len(there), "proposed": len(all_of_them), "lost": rows, "broken": broken,
                "never": sorted(({"code": c, "name": _name(c), "been": c in there} for c in set(never)), key=lambda c: c["name"])}

    def sheet(self, year):
        """The stays of one year that need no closer look: the clear ones, and those whose country is
        checked and whose towns are not. The archive is read once for all of them."""
        with self.desk.db() as conn:
            found, aside, held = self._stays(conn), set(self.desk.edits.left()), checks.holding(conn, "towns")
            about = {vid: (y, title, date) for vid, y, title, date in conn.execute(f"SELECT id, youtube_id, {EFF_TITLE}, {EFF_DATE} FROM videos")}
            yid, look = {vid: a[0] for vid, a in about.items()}, self._looker(conn, found)
            rows = []
            for s in (s for s in found if s["from"].startswith(year)):
                row = {"code": s["code"], "name": _name(s["code"]), "from": s["from"], "to": s["to"], "n": len(s["videos"]), "says": s["says"],
                       "state": _state(s, yid, aside), "towns": all(vid in held for vid in s["videos"])}
                if not _on_sheet(row):
                    continue
                pic = next((yid[v] for v in s["videos"] if (self.desk.root / f"data/pictures/{yid[v]}.jpg").is_file()), None)
                rows.append(row | {"video": yid[s["videos"][0]], "videos": [yid[v] for v in s["videos"]], "towns": look(s["videos"]), "pic": pic,
                                   "streams": [{"video": yid[v], "title": about[v][1], "date": about[v][2]} for v in s["videos"]]})
        return {"year": year, "rows": rows, "titles": TITLES}

    def stay(self, yid):
        """The stay in which this stream lies: its streams, and what speaks for and against it."""
        with self.desk.db() as conn:
            row = conn.execute("SELECT id FROM videos WHERE youtube_id=?", (yid,)).fetchone()
            found = self._stays(conn)
            s = next((s for s in found if row and row[0] in s["videos"]), None)
            if not s:
                raise Refused(404, "This stream is on no page of the site or has no date.")
            about = {vid: (y, title, date) for vid, y, title, date in conn.execute(f"SELECT id, youtube_id, {EFF_TITLE}, {EFF_DATE} FROM videos")}
            noted, held = checks.POINTS["countries"][1](conn), checks.holding(conn, "countries")
            read = {vid: (code, certainty, t, said) for vid, code, certainty, t, said in conn.execute("SELECT video_id, country, certainty, t, said FROM read_where")}
            ticks = {vid: (day, by, was) for vid, day, by, was in conn.execute("SELECT video_id, day, by, was FROM checks WHERE point='countries'")}
            others, chapters = s["others"][:3], stays.chapters(conn)
            speak = self._speak(conn, s["videos"], s["code"], read, LINES)
            if not s["clear"] and others:
                speak += self._speak(conn, s["videos"], others[0], read, AGAINST)
            there = self._looker(conn, found, closely=True)(s["videos"])
        pictures = self.desk.root / "data/pictures"

        def stream(vid):
            y, title, date = about[vid]
            named = [c for c in places.flags(title) or places.named(title) if c in places.world()]
            out = {"video": y, "title": title, "date": date, "pic": (pictures / f"{y}.jpg").is_file(), "noted": noted.get(vid, ""), "title_says": named}
            if vid in chapters:
                out["chapters"] = [{"code": c, "name": _name(c), "n": n} for c, n in chapters[vid].most_common(3)]
            if vid in read and read[vid][0]:
                out["read"] = {"code": read[vid][0], "name": _name(read[vid][0]), "how": read[vid][1]}
            if vid in ticks:
                out["tick"] = {"day": ticks[vid][0], "by": ticks[vid][1], "was": ticks[vid][2], "holds": vid in held}
            return out
        return {"video": yid, "code": s["code"], "name": _name(s["code"]), "from": s["from"], "to": s["to"], "checked": s["checked"], "clear": s["clear"],
                "says": s["says"], "against": s["against"], "others": [{"code": c, "name": _name(c)} for c in others], "towns": there,
                "streams": [stream(vid) for vid in s["videos"]],
                "lines": [{"video": about[vid][0], "title": about[vid][1], "date": about[vid][2], "code": code, "name": _name(code), "t": t, "text": text, "by": by}
                          for vid, code, t, text, by in speak]}

    @staticmethod
    def _speak(conn, vids, code, read, most):
        """[(video id, code, second, text, "read", "chapter" or "said")]: the lines the model named, the
        sure ones first, the names of chapters, then the lines in which the country is named, from all over the stay."""
        if not code:
            return []
        model = sorted((v for v in vids if v in read and read[v][0] == code and read[v][3] and read[v][1] != "guess"), key=lambda v: read[v][1] != "sure")
        named = {}
        for v in vids:
            for t, title in conn.execute("SELECT t, title FROM chapters WHERE video_id=? ORDER BY seq", (v,)):
                if code in stays.named_in(title or ""):
                    named.setdefault(v, (v, code, int(t), title, "chapter"))
        named = _spread(list(named.values()), CHAPTERS)
        out = [(v, code, read[v][2], read[v][3], "read") for v in _spread(model[:LOOK], most - len(named))] + named
        said, seen = stays.said(conn), {v for v, *_ in out}
        left = [v for v in vids if v not in seen]
        loud = sorted((v for v in left if code in said.get(v, ())), key=lambda v: -said[v][code])[:LOOK]
        for v in loud + _spread([v for v in left if v not in loud], LOOK - len(loud)):
            if len(out) == most:
                break
            out += [(v, code, t, text, "said") for t, text in stays.lines(conn, v, [code], 1)]
        order = {v: i for i, v in enumerate(vids)}
        return sorted(out, key=lambda x: (order[x[0]], x[2]))

    # --- towns ------------------------------------------------------------------------------------

    def _looker(self, conn, found, vids=(), code=None, closely=False):
        """-> f(video ids): their [{name, code, at, videos, sure, noted, line}] in the order of the visits:
        what somebody noted, and for streams whose towns nobody checked what is proposed. What that needs is
        read here, once. `code`: as if `vids` had been in that country. `closely`: with all that a person wants to
        know before the press, `why` it is there, how `far` from where the streamer was before, and the other
        places with the `same` name (D-280)."""
        codes = {vid: [s["code"]] for s in found for vid in s["videos"] if s["code"]}
        noted = {}
        for vid, c in conn.execute("SELECT video_id, country FROM visits WHERE kind='stream' ORDER BY country"):
            noted.setdefault(vid, []).append(c)
        codes |= noted
        if code:
            codes |= {vid: [code] for vid in vids}
        yid, date = {}, {}
        for vid, y, d in conn.execute(f"SELECT id, youtube_id, {EFF_DATE} FROM videos"):
            yid[vid], date[vid] = y, d
        held, finder, shut = checks.holding(conn, "towns"), towns.Finder(conn, codes), takeout.shut_towns(conn)
        known = towns.Known(conn) if closely else None

        def add(out, vid, c, town, line, sure, noted, source=""):
            t = out.setdefault((c, *town), {"name": town[0], "code": c, "country": _name(c), "at": list(town[1:]), "videos": [], "sure": False, "noted": False, "best": -1})
            if why := shut(*town):
                t["shut"] = why
            t["videos"].append(yid[vid])
            t["sure"], t["noted"] = t["sure"] or sure, t["noted"] or noted
            if line and line[0] > t["best"]:
                t["best"], t["line"] = line[0], {"video": yid[vid], "date": date[vid], "t": line[1], "text": line[2], "by": line[3]}
            if closely and len(t["videos"]) == 1:
                t["why"], t["far"] = [], known.far(vid, town[1:])
                if same := known.same(vid, c, *town):
                    t["same"] = same
                if km := known.jump(vid, town[1:]):
                    t["jump"] = km
                if noted:
                    t["why"].append({"by": "list"} if source == compare.SOURCE else {"by": "hand"} | ({"who": held[vid][1], "day": held[vid][0]} if vid in held else {}))
                t["why"] += [w | {"video": yid[vid]} for w in finder.says(vid, c, town[0])]

        def of(vids):
            out = {}
            for vid in vids:
                have = set()
                for c, name, lat, lon, source in conn.execute("SELECT country, name, lat, lon, source FROM towns WHERE video_id=? ORDER BY name", (vid,)):
                    if not code or c == code:
                        add(out, vid, c, (name, lat, lon), None, True, True, source)
                        have.add((c, name))
                for points, c, town, source in finder.of(vid) if vid not in held else ():
                    if (c, town.name) not in have:
                        line = (points, *source["chapter"], "chapter") if "chapter" in source else (points, None, source["title"], "title")
                        add(out, vid, c, town[:3], line, points >= towns.SURE, False)
            for t in out.values():
                del t["best"]
            return list(out.values())
        return of

    def towns(self, asked):
        """The towns of these streams if they were in that country, or those that somebody means by a name."""
        yids, code, name = _videos(asked), asked.get("code"), asked.get("name")
        if code not in places.world():
            raise Refused(400, "no such country")
        if name is not None:
            if not isinstance(name, str) or not (meant := towns.named(code, name)):
                raise Refused(422, f"There is no such town in the list of {_name(code)}. A quarter or a village below 1,000 people is not in it; take the next larger one.", "town-name")
            with self.desk.db() as conn:
                shut = takeout.shut_towns(conn)
                return {"meant": [{"name": t.name, "code": code, "country": _name(code), "at": [t.lat, t.lon], "people": t.people}
                                  | ({"shut": why} if (why := shut(t.name, t.lat, t.lon)) else {}) for t in meant[:MEANT]]}
        with self.desk.db() as conn:
            ids = dict(conn.execute("SELECT youtube_id, id FROM videos"))
            vids = [ids[y] for y in yids if y in ids]
            return {"towns": self._looker(conn, self._stays(conn), vids, code, closely=True)(vids)}

    # --- what a press writes ---------------------------------------------------------------------

    def rights(self, asked):
        """A sheet: each of `rows` is an answer as `_answer` takes it, and a change with an Undo of its own. A
        row that can not be right is found before the first one is written."""
        rows, who, about, seen = asked.get("rows"), self.desk.checklist.who(asked.get("who") or ""), self._streams(), set()
        if not isinstance(rows, list) or not 0 < len(rows) <= ROWS or not all(isinstance(r, dict) for r in rows):
            raise Refused(400, "no such rows")
        try:
            noted = {_town(e) for e in edits.KINDS["town"].entries(edits._text(self.desk.root / towns.FILE) or "")}
        except edits.BROKEN as e:
            raise Refused(409, f"A file can not be read: {e}. Correct it by hand first.")
        for r in rows:
            yids = _videos(r)
            if seen & set(yids):
                raise Refused(400, "a stream stands in two rows")
            seen.update(yids)
            _known(yids, about)
            _codes(r.get("codes"))
            _chosen(r.get("towns"), noted)
        saved = []
        try:
            for r in rows:
                saved.append(self._answer(r, who, about))
        except Refused:                       # a file was changed by hand meanwhile: what is written stays written
            self.desk.reread_ticks()
            raise
        return self._after([i for i in saved if i]) | {"each": saved}

    def _streams(self):
        with self.desk.db() as conn:
            return {y: (vid, date, title) for vid, y, date, title in conn.execute(f"SELECT id, youtube_id, {EFF_DATE}, {EFF_TITLE} FROM videos")}

    def _answer(self, asked, who, about, settles=None, by="", answer=None, group=GROUP, **how):
        """Writes one answer; -> the id of its change, None when all of it was said before. `parts` of it, for one
        stream: [[second or None, code], ...], in which country from when on; None: nobody knows it to the second. `settles`: keys
        of questions of the other list that it answers. `by`, `answer`: the person who sent it, and what it answers (inbox.py)."""
        yids, codes = _known(_videos(asked), about), _codes(asked.get("codes"))
        parts = _parts(asked.get("parts"), yids)
        if parts:
            codes = {c: k for c, k in codes.items() if k == "transit"} | {c: "stream" for _, c in parts}
        have, lies, kind, cross = {}, {}, edits.KINDS["visit"], {}
        try:
            for e in kind.entries(edits._text(self.desk.root / places.FILE) or ""):
                have.setdefault(e["video"], []).append(e)
            for e in edits.KINDS["border"].entries(edits._text(self.desk.root / places.FILE) or ""):
                cross.setdefault(e["video"], []).append(e)
            ticks, seen, looked = ({e["video"]: e for e in edits.KINDS[f"tick {p}"].entries(edits._text(checks.path_of(self.desk.root, p)) or "")} for p in ("countries", "towns", "border"))
            for e in edits.KINDS["town"].entries(edits._text(self.desk.root / towns.FILE) or ""):
                lies.setdefault(e["video"], []).append(e)
        except edits.BROKEN as e:
            raise Refused(409, f"A file can not be read: {e}. Correct it by hand first.")
        gone, new, went, came, today = [], [], [], [], datetime.date.today().isoformat()
        chosen = _chosen(asked.get("towns"), {_town(e) for es in lies.values() for e in es})
        out, into, untick, tick_t = [], [], [], []           # the same four for the towns
        shut, open_, unlook, look = [], [], [], []           # and for the borders
        for y in yids:
            note = checks.diary.comment(*about[y][1:])
            want, old = self._of(codes, have.get(y, ()), len(yids)), have.get(y, [])
            stay = [e for e in old if want.get(e["country"]) == e["kind"] or e["kind"] == "reject" and e["country"] not in want]
            gone += [e for e in old if e not in stay]
            new += [{"video": y, "country": c, "kind": k, "#": note} for c, k in want.items() if not any((e["country"], e["kind"]) == (c, k) for e in stay)]
            old = cross.get(y, [])
            if parts and all(t is not None for t, _ in parts):
                rows = [(t, gone_, c) for (_, gone_), (t, c) in zip(parts, parts[1:])]
                fresh = [{"video": y, "t": takeout.clock(t), "from": a, "to": b} for t, a, b in rows]
                shut += [e for e in old if e not in fresh]
                open_ += [{**e, "#": note} for e in fresh if e not in old]
                tick = {"video": y, "day": today, "by": who, "was": checks.borders(rows)}
                if not (before := looked.get(y)) or before["was"] != tick["was"]:
                    unlook += [before] if before else []
                    look.append({**tick, "#": note})
            elif parts or any(want.get(e[k]) != "stream" for e in old for k in ("from", "to")):
                shut += old                                   # one that does not fit any more says nothing true
            old = lies.get(y, [])
            keep = [e for e in old if want.get(e["country"]) == "stream" and (chosen is None or y in chosen.get(_town(e), ()))]
            out += [e for e in old if e not in keep]
            more = [{"video": y, "name": name, "country": c, "at": [lat, lon], "#": note} for (c, name, lat, lon), where in (chosen or {}).items()
                    if y in where and want.get(c) == "stream" and not any(_town(e) == (c, name, lat, lon) for e in keep)]
            into += more
            if chosen is not None:
                tick = {"video": y, "day": today, "by": who, "was": checks.towns({(e["name"], e["country"]) for e in keep + more})}
                if not (before := seen.get(y)) or before["was"] != tick["was"]:
                    untick += [before] if before else []
                    tick_t.append({**tick, "#": note})
            tick = {"video": y, "day": today, "by": who, "was": checks.countries(want)}
            if (before := ticks.get(y)) and before["was"] == tick["was"]:
                continue                                      # it holds already, whoever said it first
            went += [before] if before else []
            came.append({**tick, "#": note})
        if not (gone or new or came or out or into or tick_t or shut or open_ or look or settles):
            return None
        dates = sorted(about[y][1] or "" for y in yids)
        said = " and ".join(_name(c) + (" (airport)" if k == "transit" else "") for c, k in codes.items()) or "no country"
        if open_:
            said = _name(parts[0][1]) + "".join(f", from {takeout.clock(t)} on {_name(c)}" for t, c in parts[1:])
        what = f"{said}: {_n(len(yids))}, " + (dates[0] if dates[0] == dates[-1] else f"{dates[0]} to {dates[-1]}")
        changes = [("visit", str(places.FILE), gone, new)] if gone or new else []
        changes += [("border", str(places.FILE), shut, open_)] if shut or open_ else []
        changes += [("tick border", str(checks.DIR / "border.toml"), unlook, look)] if look else []
        changes += [("tick countries", str(checks.DIR / "countries.toml"), went, came)] if came else []
        changes += [("town", str(towns.FILE), out, into)] if out or into else []
        changes += [("tick towns", str(checks.DIR / "towns.toml"), untick, tick_t)] if tick_t else []
        if n := len({_town(e)[:2] for e in into}):
            what += f"; {n} town{'' if n == 1 else 's'}"
        # a town out of the other list that was not there: that list does not ask for it again
        what += by
        other = [answer] * bool(answer) + [compare.asked_of(e["video"], "town", f"{e['name']} {e['country']}") for e in out if e.get("from") == compare.SOURCE] + (settles or [])
        return self.desk.edits.make(what, changes, group=group, **how, **({"answer": "\n".join(other)} if other else {}))["id"]

    @staticmethod
    def _of(codes, old, n):
        """{code: kind} of one stream. In a stretch of several, a stream that somebody noted with this
        country and another one, a day at a border, keeps both; and an airport stays an airport."""
        was = {}
        for e in old:
            if e["kind"] != "reject" and was.get(e["country"]) != "stream":
                was[e["country"]] = e["kind"]
        if n > 1 and any(was.get(c) == "stream" for c in codes):
            return was | codes
        return {c: k for c, k in was.items() if n > 1 and k == "transit"} | codes

    def nobody(self, asked):
        """A country that something names, and nobody was there: it is not shown again."""
        if (code := asked.get("code")) not in places.world():
            raise Refused(400, "no such country")
        self.desk.edits.leave(f"lost:{code}", asked.get("aside") is not False)
        return self.list()

    def goal(self, asked):
        """How many countries it should become; none: there is no goal."""
        want, old = _number(asked.get("countries"), "goal-n"), edits.KINDS["goal"].entries(self._file())
        new = [{"countries": want}] if want else []
        if new == old:
            return self.list() | {"saved": None, "note": None}
        what = f"The goal: {want} countries" if want else "No goal any more"
        return self._wrote(what, "goal", old, new)

    def own(self, asked):
        """How many it is by the streamer's own count, with the second in which that was said."""
        text, ref = self._file(), asked.get("ref")
        if ref is not None and ref not in edits.KINDS["own"].entries(text):
            raise Refused(409, "The file changed meanwhile.", ask="reload")
        if asked.get("away"):
            if ref is None:
                raise Refused(400, "no such count")
            what, new = f"Own count taken away: {ref['countries']} countries", []
        else:
            n = _number(asked.get("countries"), "own-n")
            if not n:
                raise Refused(422, "How many countries was it?", "own-n")
            try:
                yid, t = moments.parse_link(str(asked.get("link") or ""))
            except ValueError:
                raise Refused(422, "Paste the YouTube link of the second in which it is said: Share, then \"Start at\".", "own-link")
            with self.desk.db() as conn:
                row = conn.execute(f"SELECT {EFF_DATE}, duration, cuts FROM videos WHERE youtube_id=? AND off_site=0", (yid,)).fetchone()
            if not row or not row[0]:
                raise Refused(422, "This stream is not on the site, or it has no date.", "own-link")
            if row[1] and t >= row[1]:
                raise Refused(422, f"The stream is only {moments.clock(row[1])} long.", "own-link")
            if takeout.in_cut(t, json.loads(row[2] or "[]")):
                raise Refused(422, "This minute is taken out of the site.", "own-link")
            new = [{"countries": n, "video": yid, "t": moments.clock(t)}]
            what = f"Own count: {n} countries, {row[0]}"
        if new == [ref]:
            return self.list() | {"saved": None, "note": None}
        return self._wrote(what, "own", [ref] if ref else [], new)

    def never(self, asked):
        """"Not going there": the country leaves the list of those that are left, the wishes and the ideas."""
        if (code := asked.get("code")) not in places.world():
            raise Refused(422, "Write the name of a country from the list.", "never-country")
        old, away = [b for b in edits.KINDS["never"].entries(self._file()) if b["country"] == code], bool(asked.get("away"))
        if bool(old) != away:
            return self.list() | {"saved": None, "note": None}
        what = f"{'Back on the list' if away else 'Not going there'}: {_name(code)}"
        return self._wrote(what, "never", old, [] if away else [{"country": code}])

    def _wrote(self, what, kind, old, new):
        saved = self.desk.edits.make(what, [(kind, str(goal.FILE), old, new)])["id"]
        return self.list() | {"saved": saved, "note": None}

    def _file(self):
        text = edits._text(self.desk.root / goal.FILE) or ""
        try:
            goal.parse(text)
        except goal.Broken as e:
            raise Refused(409, f"{goal.FILE} can not be read: {e}. Correct it by hand first.")
        return text

    def _after(self, saved):
        """The database reads the files, and the page gets the stays as they are now. `saved`: the id of a
        change, or those of a sheet."""
        note = self.desk.reread_ticks() if saved else None
        return self.list() | {"saved": saved, "note": note}


def _state(s, yid, aside):
    return "checked" if s["checked"] else "aside" if f"where:{yid[s['videos'][0]]}" in aside else "clear" if s["clear"] else "open"


def _sheets(rows):
    return sorted(Counter(r["from"][:4] for r in rows if _on_sheet(r)).items())


def _on_sheet(row):
    """`row`: a stay as `list` shows it."""
    return row["state"] == "clear" or row["state"] == "checked" and bool(row["code"]) and not row["towns"]


def _known(yids, about):
    if missing := [y for y in yids if y not in about]:
        raise Refused(404, f"no such stream: {missing[0]}")
    return yids


def _parts(said, yids):
    """[(second or None, code), ...] of an answer that says from when on a stream was where; None without one."""
    if said is None:
        return None
    if len(yids) != 1 or not isinstance(said, list) or not 0 < len(said) <= MOST:
        raise Refused(400, "no such parts")
    out = []
    for i, row in enumerate(said):
        t, code = row if isinstance(row, list) and len(row) == 2 else (None, None)
        if code not in places.world():
            raise Refused(400, "no such country")
        try:
            t = moments.seconds(t) if i and t not in (None, "") else None if i else 0
        except (TypeError, ValueError):
            raise Refused(422, "A time looks like 2:09:18.", f"from-{i}")
        if out and out[-1][1] == code:
            raise Refused(422, f"{_name(code)} stands there twice, one after the other.", f"from-{i}")
        if t is not None and out and out[-1][0] is not None and t <= out[-1][0]:
            raise Refused(422, "Each country begins later than the one before it.", f"from-{i}")
        out.append((t, code))
    return out


def _town(e):
    return (e["country"], e["name"], *map(float, e["at"]))


def _chosen(said, have):
    """{(code, name, lat, lon): {youtube ids}} of an answer, None when nothing was said about towns. Each is in
    the list of towns, or in the file already."""
    if said is None:
        return None
    if not isinstance(said, list) or len(said) > TOWNS:
        raise Refused(400, "no such towns")
    out = {}
    for t in said:
        try:
            key = (t["code"], t["name"], *map(float, t["at"]))
            good = key in have or key[0] in places.world() and any(key[1:] == x[:3] for x in towns.named(*key[:2]))
        except (KeyError, TypeError, ValueError, AttributeError):
            good = False
        if not good:
            raise Refused(400, "no such town")
        out.setdefault(key, set()).update(_videos(t))
    return out


def _number(said, field):
    """A whole number from 1 to 1,000, None for an empty field."""
    if said in (None, ""):
        return None
    if isinstance(said, bool) or not isinstance(said, int) or not 1 <= said <= goal.MOST:
        raise Refused(422, f"A whole number, from 1 to {goal.MOST:,}.", field)
    return said


def _name(code):
    return places.world()[code][0] if code else ""


def _n(n):
    return f"{n:,} stream{'' if n == 1 else 's'}"


def _spread(have, most):
    """At most `most` of them, from all over the list."""
    return have if len(have) <= most else [have[i * len(have) // most] for i in range(most)]


def _videos(asked):
    yids = asked.get("videos")
    if not isinstance(yids, list) or not 0 < len(yids) <= 10_000 or not all(isinstance(y, str) and checks.diary.KEY_RE.fullmatch(y) for y in yids):
        raise Refused(400, "no such streams")
    return list(dict.fromkeys(yids))


def _codes(said):
    if not isinstance(said, list) or len(said) > MOST or not all(isinstance(c, list) and len(c) == 2 and isinstance(c[0], str) and isinstance(c[1], bool) for c in said):
        raise Refused(400, "no such countries")
    if wrong := [c for c, _ in said if c not in places.world()]:
        raise Refused(422, f"{wrong[0]} is not in the list of countries.", "country")
    return {c: "transit" if airport else "stream" for c, airport in said}
