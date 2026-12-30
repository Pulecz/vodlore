"""The desk's list "No town yet" (T-147, D-196): stays whose country is known and whose town is not.

What such a stream says about hotels stays hidden, because nobody can say whether the streamer came back
there. One press gives a town to a whole stay or to a few of its streams, and each town says before the
press what follows from it. A press writes into towns.toml and data/checks/towns.toml, as one change with one
Undo; the country of a stream is not touched.
"""

import bisect
import datetime
import functools
import itertools
from collections import Counter, defaultdict

from . import checks, edits, geo, takeout, towns, where
from .door import Refused
from .report import EFF_DATE, EFF_TITLE

OFTEN = 6                    # towns of a country that stand on every row, those with the most streams


class Townless:
    def __init__(self, desk):
        self.desk = desk

    def list(self, query=None):
        """The stays, those first where a town opens something: a country seen once, then the longest."""
        with self.desk.db() as conn:
            about = {vid: (y, title, date) for vid, y, title, date in conn.execute(f"SELECT id, youtube_id, {EFF_TITLE}, {EFF_DATE} FROM videos WHERE off_site=0")}
            noted, have, often = defaultdict(set), set(), defaultdict(Counter)
            for vid, code in conn.execute("SELECT video_id, country FROM visits WHERE kind='stream'"):
                noted[vid].add(code)
            for vid, code, *town in conn.execute("SELECT video_id, country, name, lat, lon FROM towns"):
                have.add(vid)
                often[code][tuple(town)] += 1
            found, says = self.desk.where._stays(conn), _Follows(conn)
            finder = towns.Finder(conn, {vid: sorted(codes) for vid, codes in noted.items()})
            in_land = defaultdict(set)
            for vid, codes in noted.items():
                for code in codes if vid in says.stays.day else ():
                    in_land[code].add(says.stays.day[vid])
            once = {code for code, when in in_land.items() if not geo.came_back(sorted(when))}
            rows = []
            for s in found:
                vids = [v for v in s["videos"] if v in about and v not in have and s["code"] in noted[v]]
                if not vids:
                    continue
                maybe = {tuple(town[:3]): source for v in vids for _, code, town, source in finder.of(v) if code == s["code"]}
                names = [*maybe, *(t for t, _ in often[s["code"]].most_common(OFTEN) if t not in maybe)]
                rows.append({"code": s["code"], "name": where._name(s["code"]), "from": about[vids[0]][2], "to": about[vids[-1]][2], "of": len(s["videos"]), "once": s["code"] in once,
                             "pic": next((about[v][0] for v in vids if (self.desk.root / f"data/pictures/{about[v][0]}.jpg").is_file()), None),
                             "towns": [says.town(t, s["code"], vids) | ({"why": _why(maybe[t])} if t in maybe else {}) for t in names],
                             "streams": [{"video": about[v][0], "title": about[v][1], "date": about[v][2]} for v in vids]})
            who = self.desk.checklist.last(conn)
        rows.sort(key=lambda r: (not r["once"], -len(r["streams"]), r["from"]))
        return {"rows": rows, "streams": sum(len(r["streams"]) for r in rows), "who": who}

    def named(self, asked):
        """The towns that somebody means by a name, each with the visits that are known."""
        meant = self.desk.where.towns(asked)["meant"]
        with self.desk.db() as conn:
            says = _Follows(conn)
            ids = dict(conn.execute("SELECT youtube_id, id FROM videos"))
            return {"meant": [t | says.town((t["name"], *t["at"]), t["code"], [ids[y] for y in asked["videos"] if y in ids]) for t in meant]}

    def put(self, asked):
        """These streams were in this town, too: `videos`, `town` {code, name, at}, `who`."""
        yids, who, about = where._videos(asked), self.desk.checklist.who(asked.get("who") or ""), self.desk.where._streams()
        where._known(yids, about)
        town = asked.get("town") if isinstance(asked.get("town"), dict) else {}
        try:
            lies = edits.KINDS["town"].entries(edits._text(self.desk.root / towns.FILE) or "")
            ticks = {e["video"]: e for e in edits.KINDS["tick towns"].entries(edits._text(checks.path_of(self.desk.root, "towns")) or "")}
        except edits.BROKEN as e:
            raise Refused(409, f"A file can not be read: {e}. Correct it by hand first.")
        [key] = where._chosen([town | {"videos": yids}], {where._town(e) for e in lies})
        with self.desk.db() as conn:
            there = {y for (y,) in conn.execute("SELECT v.youtube_id FROM visits p JOIN videos v ON v.id=p.video_id WHERE p.kind='stream' AND p.country=?", (key[0],))}
        if not there.issuperset(yids):
            raise Refused(422, f"Not all of these streams are noted for {where._name(key[0])}. Say the country first.")
        had = defaultdict(set)
        for e in lies:
            had[e["video"]].add(where._town(e))
        yids = [y for y in yids if key not in had[y]]
        if not yids:
            return {"saved": None, "note": None}
        note = {y: checks.diary.comment(*about[y][1:]) for y in yids}
        new = [{"video": y, "name": key[1], "country": key[0], "at": list(key[2:]), "#": note[y]} for y in yids]
        came = [{"video": y, "day": datetime.date.today().isoformat(), "by": who, "was": checks.towns({(n, c) for c, n, *_ in had[y] | {key}}), "#": note[y]} for y in yids]
        dates = sorted(about[y][1] or "" for y in yids)
        what = f"{key[1]}, {where._name(key[0])}: {where._n(len(yids))}, " + (dates[0] if dates[0] == dates[-1] else f"{dates[0]} to {dates[-1]}")
        saved = self.desk.edits.make(what, [("town", str(towns.FILE), [], new), ("tick towns", str(checks.DIR / "towns.toml"), [ticks[y] for y in yids if y in ticks], came)], group=where.GROUP)["id"]
        return {"saved": saved, "note": self.desk.reread_ticks()}


class _Follows:
    """What the page needs to say what follows from a town, for any choice of streams."""

    def __init__(self, conn):
        self.stays, self.shut = geo.Stays(conn), takeout.shut_towns(conn)
        self.of = functools.cache(self.stays.of)

    def town(self, town, code, vids):
        """`back`: somebody came back to it already. `days`: the first and the last day there, None for a town
        that is new; when it was one visit, these two are enough to see whether another day makes it two. `away`:
        days with a stream elsewhere, those that can lie between two visits when any of the streams `vids` get this town."""
        name, lat, lon = town
        days, away = self.of(lat, lon, code)
        between = _between([*days, *(self.stays.day[v] for v in vids if v in self.stays.day)], away)
        return {"name": name, "at": [lat, lon], "back": geo.came_back(days, away), "days": [days[0].isoformat(), days[-1].isoformat()] if days else None,
                "away": [d.isoformat() for d in between]} | ({"shut": why} if (why := self.shut(name, lat, lon)) else {})


def _between(days, away):
    """Those of `away`, sorted, that say all of it for any choice out of `days`: one for each gap, and every one that is one of `days`."""
    days = sorted(set(days))
    first = (away[i] for a, b in itertools.pairwise(days) if (i := bisect.bisect_right(away, a)) < bisect.bisect_left(away, b))
    return sorted({*first, *set(days).intersection(away)})


def _why(source):
    return source["chapter"][1] if "chapter" in source else source["title"]
