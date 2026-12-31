"""What the list of VODFrogs knows about the streams and this archive does not (D-228, DESIGN section 31).

VODFrogs (https://vodfrogs.com) keeps for some streamers every stream with its day, its length, its country and
its town, written by the people who use it. The list is one file. What is missing here is filled from it, as one
change of the desk; what is here already is never touched, and where the two differ, the desk asks.

The file is the text of strangers: it is read with limits, and what does not look like a stream is left out."""

import datetime
import itertools
import json
import re
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

from . import db, diary, edits, elsewhere, geo, places, towns
from .report import EFF_DATE, EFF_TITLE
from .tokenizer import fold

SOURCE = "vodfrogs"
HOME = elsewhere.LISTS[SOURCE][1]
FILE = Path("data") / "others" / "vodfrogs.json"
MOST = 64 << 20                  # bytes of the list; one of 2,800 streams has 2 MB
SLUG = re.compile(r"[a-z0-9_-]{1,60}", re.I)
UUID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
NATIVE = {"youtube": diary.YID_RE, "twitch": re.compile(r"[0-9]{5,20}"), "kick": re.compile(r"[0-9a-f-]{8,40}")}
SAME_TOWN = 30.0                 # km
OTHER_DAY = 1                    # days: one is only another clock
AROUND = 7                       # days within which the towns of other streams say which place a name means
NEXT = 3                         # days within which our own streams say that a country can not be right
LARGER = 10                      # times as many people: who says only the name means this one
FAR = 400.0                      # km from those towns: then it is not known which place a name means


# --- the list ------------------------------------------------------------------------------

class _AtHome(urllib.request.HTTPRedirectHandler):
    """Another address of the same site is asked, one elsewhere is not: it could be a machine at home (0199)."""

    def redirect_request(self, asked, answer, code, why, headers, url):
        if not url.startswith(HOME + "/"):
            raise SystemExit(f"compare: {asked.full_url} leads to another site, nothing was read")
        return super().redirect_request(asked, answer, code, why, headers, url)


def _get(url):
    asked = urllib.request.Request(url, headers={"User-Agent": "vodlore"})
    with urllib.request.build_opener(_AtHome).open(asked, timeout=60) as r:
        said = r.read(MOST + 1)
    if len(said) > MOST:
        raise SystemExit(f"compare: {url} has more than {MOST >> 20} MB, nothing was read")
    return said


def load(root, slug, get=_get):
    """Ask for the list of one streamer, two questions, and keep it. `slug`: the last part of the page's address."""
    slug = slug.rstrip("/").rsplit("/", 1)[-1]
    if not SLUG.fullmatch(slug):
        raise SystemExit(f"compare: {slug!r} is no page of VODFrogs; it is the last part of {HOME}/streamer/NAME")
    try:
        who = json.loads(get(f"{HOME}/api/streamer-slugs/{slug.lower()}/resolve"))
        ident = next((v for v in who.values() if isinstance(v, str) and UUID.fullmatch(v)), None) if isinstance(who, dict) else None
        if not ident:
            raise SystemExit(f"compare: VODFrogs knows no streamer {slug!r}")
        said = get(f"{HOME}/api/streamers/{ident}/calendar")
        found = streams(json.loads(said))
    except (OSError, ValueError, RecursionError) as e:
        raise SystemExit(f"compare: the list of VODFrogs can not be read: {e}")
    if not found:
        raise SystemExit("compare: the list of VODFrogs is empty or looks different now, nothing was kept")
    path = Path(root) / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(said)
    print(f"compare: {len(found)} streams in the list of VODFrogs, kept as {FILE}")
    return found


def kept(root):
    """The streams of the list as it was loaded last; [] when it never was."""
    path = Path(root) / FILE
    try:
        return streams(json.loads(path.read_bytes())) if path.exists() else []
    except (OSError, ValueError, RecursionError) as e:
        raise SystemExit(f"{FILE}: {e}; load it again with `vodlore compare NAME`")


def streams(raw):
    """[{day, began, seconds, title, where: [(code, town or "")], vods: [{place, native, start, gaps, seconds}]}], the oldest first."""
    out = {}
    for row in _list(raw, "days"):
        for s in _list(row, "streams"):
            if isinstance(s, dict) and isinstance(s.get("id"), str) and not s.get("continued") and s["id"] not in out and (one := _stream(row.get("date"), s)):
                out[s["id"]] = one
    return sorted(out.values(), key=lambda s: (s["day"], s["began"] or 0, s["title"]))


def _list(block, key):
    """What stands there as a list, and nothing for everything else."""
    said = block.get(key) if isinstance(block, dict) else None
    return said if isinstance(said, list) else []


def _stream(day, s):
    try:
        day = datetime.date.fromisoformat(day).isoformat()
        began = elsewhere.seconds_of(s["started_at"]) if s.get("started_at") else None
    except (TypeError, ValueError):
        return None
    seconds = db.number_of(s.get("duration"), below=elsewhere.LONGEST + 1)
    where = [(s.get("country"), s.get("city")), *((c.get("code"), c.get("city")) for c in _list(s, "countries") if isinstance(c, dict))]
    where = list(dict.fromkeys((c, elsewhere.one_line(t)[:80]) for c, t in where if c in places.world()))
    vods = [v for v in map(_vod, _list(s, "vods")) if v]
    return {"day": day, "began": began, "seconds": int(seconds or 0), "title": elsewhere.one_line(s.get("title")), "where": where, "home": s.get("home") is True, "vods": vods}


def _vod(v):
    if not isinstance(v, dict) or v.get("platform") not in NATIVE or not isinstance(v.get("native_id"), str) or not NATIVE[v["platform"]].fullmatch(v["native_id"]):
        return None
    def number(x):
        return db.number_of(x, below=elsewhere.LONGEST + 1)
    gaps = [(number(g.get("at")), number(g.get("skip"))) for g in _list(v, "gaps") if isinstance(g, dict)]
    if any(a is None or b is None for a, b in gaps):
        return None
    return {"place": v["platform"], "native": v["native_id"], "start": number(v.get("stream_start")) or 0, "gaps": sorted(gaps), "seconds": number(v.get("duration")) or 0}


# --- the two beside each other -------------------------------------------------------------

class Both:
    """The archive and the list. `new`: streams that are not here. `lands`, `spots`: what is missing here,
    [(youtube id, code)] and [(youtube id, code, name, lat, lon)]. `unclear`: towns whose place nobody knows.
    `other`: what differs, [{video, what, here, there}] in the order of the days, without what the desk was told
    already (`left`, the keys of `asked_of`). `double`: streams that the list has without a video, and here is one:
    [([youtube ids], stream)]. `off`: streams from there that somebody took off the site; they stay
    off, unless `again`."""

    def __init__(self, conn, said, left=(), again=False):
        self.conn, self.said, self.left, self.again, self.off = conn, said, set(left), again, 0
        self.about = {y: (vid, day, title or "") for vid, y, day, title in conn.execute(f"SELECT id, youtube_id, {EFF_DATE}, {EFF_TITLE} FROM videos")}
        self.lies, self.names = defaultdict(dict), defaultdict(list)
        for vid, code, kind in conn.execute("SELECT video_id, country, kind FROM visits"):
            self.lies[vid][code] = kind
        for vid, code, name, lat, lon, source in conn.execute("SELECT video_id, country, name, lat, lon, source FROM towns"):
            self.names[vid].append((code, name, lat, lon, source))
        # "in no country" is an answer, too; a tick without a town only says that nobody named one
        self.asked = {vid for (vid,) in conn.execute("SELECT video_id FROM checks WHERE point='countries'")}
        self.keys = {(place, native): vid for place, native, vid in conn.execute("SELECT place, native, video_id FROM recordings")}
        self.new, self.lands, self.spots, self.unclear, self.other, self.unknown, self.double = [], [], [], [], [], 0, []
        self._read()

    def _read(self):
        own = {(day, began): (y, off) for y, day, began, off in self.conn.execute(
            f"SELECT youtube_id, stream_date, stream_ts, unlisted FROM videos WHERE youtube_id {elsewhere.OWN}")}
        ids = {vid: y for y, (vid, *_) in self.about.items()}
        # videos whose stream the list does not know: it may stand there a second time, without its video
        dated = {v["native"] for s in self.said if s["began"] is not None for v in s["vods"] if v["place"] == "youtube"}
        loose = [(y, *row) for y, row in self.about.items() if y not in dated and not elsewhere.is_own(y)]
        taken, pairs = set(self.about), []
        for s in self.said:
            here = [v["native"] for v in s["vods"] if v["place"] == "youtube" and v["native"] in self.about]
            if not here:
                known = next((ids[self.keys[v["place"], v["native"]]] for v in s["vods"] if (v["place"], v["native"]) in self.keys), None)
                if known is None:
                    known, off = own.get((s["day"], s["began"]), (None, 0))
                    if off and not self.again:
                        self.off += 1
                        continue
                    if off:                                # the same key as before
                        self.new.append((known, s))
                if known is None and (same := elsewhere.shown_by(loose, s["title"], s["day"], s["seconds"])):
                    self.double.append((same, s))
                    continue
                if known is None and any(v["place"] == "youtube" for v in s["vods"]):
                    continue                               # a video that the next `vodlore discover` brings
                if known is None:
                    known = elsewhere.key(s["day"], s["began"] if s["began"] is not None else s["title"], taken)
                    taken.add(known)
                    self.new.append((known, s))
                here = [known]
            pairs += [(y, s) for y in dict.fromkeys(here)]
        self.pairs = pairs
        self.places = {y: self._spots(y) for y, _ in pairs}
        for y, s in pairs:
            self._one(y, s)

    def _spots(self, y):
        vid = self.about[y][0] if y in self.about else None
        return [(lat, lon) for *_, lat, lon, source in self.names.get(vid, ()) if not source]

    def _one(self, y, s):
        vid, day, _ = self.about.get(y, (None, s["day"], ""))
        have = {c for c, kind in self.lies.get(vid, {}).items() if kind == "stream"}
        there, theirs = {c for c, _ in s["where"]}, _day_of(y, s)
        if vid is not None and day and abs((datetime.date.fromisoformat(day) - theirs).days) > OTHER_DAY:
            self._differs(y, day, "day", day, theirs.isoformat())
            return                                         # it may be another stream: its place says nothing then
        if not there:
            return
        if vid is not None and len(s["where"]) > 1:        # one stream through several countries: which part of it was where is not said
            if have and not have & there:
                self._differs(y, day, "country", " ".join(sorted(have)), " ".join(sorted(there)))
            return
        if not have and vid not in self.asked:
            around = self._lands_near(s["day"]) if s["home"] else set()
            if around and not around & there:              # their "at home" stands at every stream that nobody looked at
                self._differs(y, day or s["day"], "country", "", " ".join(sorted(there)))
                return
            self.lands += [(y, c) for c in sorted(there)]
        elif not have & there:
            self._differs(y, day, "country", " ".join(sorted(have)), " ".join(sorted(there)))
            return
        for code, name in s["where"]:
            if not name or have and code not in have:
                continue
            here = [t for t in self.names.get(vid, ()) if t[0] == code]
            if any(t[4] == SOURCE for t in here):
                continue
            spot = self.place(code, name, y, s["day"])
            if not here:
                if spot is None:
                    self.unclear.append((y, code, name))
                    self._differs(y, day, "town", "", f"{name} {code}")
                elif not {asked_of(y, "town", f"{n} {code}") for n in (name, spot[0])} & self.left:      # nobody said "not there"
                    self.spots.append((y, code, *spot))
            elif spot is None:
                self.unknown += 0 if any(_same(name, spot, t) for t in here) else 1       # nothing to choose from: what a person wrote here stays
            elif not any(_same(name, spot, t) for t in here):
                self._differs(y, day, "town", "; ".join(f"{t[1]} {t[0]}" for t in here), f"{name} {code}", spot)

    def _differs(self, y, day, what, here, there, spot=None):
        if asked_of(y, what, there) not in self.left:
            self.other.append({"video": y, "day": day or "", "what": what, "here": here, "there": there, "spot": spot})

    def place(self, code, name, y, day):
        """(name, lat, lon) of what a name means in a country: the only one, the one in the state behind the comma, the
        one that is much larger than the others, else the one nearest to the towns of the days around. None when
        the list of towns has none, or nothing says which."""
        name, _, state = name.partition(", ")
        some = {(t.lat, t.lon): t for t in towns.named(code, name)}
        if state and len(some) > 1:
            called = {row[0]: row[1].lower() for row in places.states()} if code == "US" else {}
            some = {k: t for k, t in some.items() if called.get(places.state_at(t.lon, t.lat)) == state.lower()} or some
        first = sorted(some.values(), key=lambda t: -t.people)[:2]
        if len(first) == 2 and first[0].people >= LARGER * max(first[1].people, 1):
            return (first[0].name, first[0].lat, first[0].lon)
        if len(some) < 2:
            return next(((t.name, t.lat, t.lon) for t in some.values()), None)
        near = self._near(day, y)
        if not near:
            return None
        far, best = min((min(geo._haversine_km((t.lon, t.lat), (lon, lat)) for lat, lon in near), k) for k, t in some.items())
        return (some[best].name, *best) if far <= FAR else None

    def _near(self, day, y):
        if not hasattr(self, "by_day"):
            self.by_day = defaultdict(list)
            for k, s in self.pairs:
                self.by_day[s["day"]] += self.places[k]
                if not self.places[k]:                     # a town whose name means one place says it for its neighbours
                    self.by_day[s["day"]] += [(t.lat, t.lon) for c, n in s["where"] if n and len(only := towns.named(c, n)) == 1 for t in only]
        first = datetime.date.fromisoformat(day)
        return [p for n in range(-AROUND, AROUND + 1) for p in self.by_day.get((first + datetime.timedelta(days=n)).isoformat(), ())]

    def _lands_near(self, day):
        """The countries of our own streams on that day and up to NEXT days before and after it."""
        if not hasattr(self, "lands_by_day"):
            self.lands_by_day = defaultdict(set)
            for y, (vid, d, _) in self.about.items():
                if d and not elsewhere.is_own(y):
                    self.lands_by_day[d] |= {c for c, kind in self.lies.get(vid, {}).items() if kind == "stream"}
        first = datetime.date.fromisoformat(day)
        return set().union(*(self.lands_by_day.get((first + datetime.timedelta(days=n)).isoformat(), ()) for n in range(-NEXT, NEXT + 1)))

    # --- what the desk shows ---

    def stretches(self):
        """The differences, neighbours that say the same as one: [{what, here, there, spot, videos}]."""
        rows = sorted(self.other, key=lambda o: (o["day"], o["video"]))
        out = []
        for _, some in itertools.groupby(rows, key=lambda o: (o["what"], o["here"], o["there"]) if o["what"] != "day" else (o["video"],)):
            some = list(some)
            out.append({k: some[0][k] for k in ("what", "here", "there", "spot")} | {"videos": [o["video"] for o in some]})
        return out

    def counts(self):
        what = Counter(o["what"] for o in self.other)
        return {"new": len(self.new), "hours": round(sum(s["seconds"] for _, s in self.new) / 3600), "countries": len({y for y, _ in self.lands} - {k for k, _ in self.new}),
                "towns": len({r[0] for r in self.spots}), "unclear": len(self.unclear), "other": dict(what), "presses": len(self.stretches())}


def asked_of(y, what, there):
    """The key of a question in the desk's log, once somebody said that ours is right."""
    return f"{SOURCE}:{y}:{what}:{there}"


def told(log):
    """The questions that the desk has an answer to; one answer can be about a whole stay."""
    return {k for answer in log.answered() if answer.startswith(SOURCE + ":") for k in answer.split("\n")}


def _day_of(y, s):
    """The day of one video of a stream; a stream can go on for weeks, in one video for each day."""
    day, start = datetime.date.fromisoformat(s["day"]), next((v["start"] for v in s["vods"] if v["native"] == y), 0)
    if s["began"] is None:
        return day + datetime.timedelta(days=start // 86400)
    a, b = (datetime.datetime.fromtimestamp(s["began"] + x, datetime.UTC).date() for x in (0, start))
    return day + (b - a)


def _same(name, spot, town):
    _, mine, lat, lon, _ = town
    return fold(mine) == fold(name.partition(", ")[0]) or spot is not None and geo._haversine_km((spot[2], spot[1]), (lon, lat)) <= SAME_TOWN


# --- filling the gaps ----------------------------------------------------------------------

def recordings(conn, both):
    """Note where each stream is at Twitch and Kick, and how a second of the video lies in it. Returns how many are new."""
    ids, n = dict(conn.execute("SELECT youtube_id, id FROM videos")), 0
    long = dict(conn.execute("SELECT youtube_id, COALESCE(duration, 0) FROM videos"))
    with conn:
        for (y, *more), s in both.double:
            for v in s["vods"] if not more and elsewhere.as_long(long[y], s["seconds"]) else ():       # else nobody knows which second is which
                n += elsewhere.keep(conn, ids[y], v["place"], v["native"], elsewhere.pieces((0, ()), (v["start"], v["gaps"])), began=_began(s, v))
        for y, s in both.pairs:
            mine = next((v for v in s["vods"] if v["native"] == y), None)
            for v in s["vods"]:
                if v["place"] != "youtube" and y in ids:
                    n += elsewhere.keep(conn, ids[y], v["place"], v["native"], elsewhere.pieces((mine["start"], mine["gaps"]) if mine else (v["start"], ()), (v["start"], v["gaps"])), began=_began(s, v))
    return n


def _began(s, v):
    return None if s["began"] is None else s["began"] + round(v["start"])


def write(conn, root, both):
    """Fill what is missing, as one change of the desk. Returns the change, None when nothing was missing."""
    said = {k: diary.comment(s["day"], s["title"]) for k, s in both.new} | {y: diary.comment(day, title) for y, (_, day, title) in both.about.items()}
    new = [{"key": k, "day": s["day"], **({"began": elsewhere.began_of(s["began"])} if s["began"] is not None else {}), "seconds": s["seconds"], "title": s["title"], "from": SOURCE}
           for k, s in both.new]
    lands = [{"video": y, "country": c, "kind": "stream", "#": said[y]} for y, c in both.lands]
    spots = [{"video": y, "name": name, "country": c, "at": [lat, lon], "from": SOURCE, "#": said[y]} for y, c, name, lat, lon in both.spots]
    changes = [(kind, str(path), [], rows) for kind, path, rows in (("stream", elsewhere.FILE, new), ("visit", places.FILE, lands), ("town", towns.FILE, spots)) if rows]
    if not changes:
        return None
    what = ", ".join(f"{len(rows)} {word}" for word, rows in (("streams", new), ("countries", lands), ("towns", spots)) if rows)
    return edits.Edits(root).make(f"From VODFrogs: {what}", changes, group=SOURCE)


def report(both):
    n = both.counts()
    print(f"compare: {len(both.said)} streams there, {len(both.about)} here")
    print(f"  without a video on YouTube, not here:  {n['new']} streams, {n['hours']} hours")
    if both.double:
        print(f"    {len(both.double)} more have no video there and one here, by their title and their day: nothing to do")
    if both.off:
        print(f"    {both.off} more were taken off the site here and stay off; `--again` brings them back")
    print(f"  no country here, one there:            {n['countries']} streams")
    print(f"  no town here, one there:               {n['towns']} streams")
    print(f"  what differs: {n['presses']} questions about {sum(n['other'].values())} streams "
          f"(country {n['other'].get('country', 0)}, town {n['other'].get('town', 0)}, day {n['other'].get('day', 0)})")
    if n["unclear"]:
        print(f"    {n['unclear']} of them are towns that are not in the list of places, or are there more than once")
    if both.unknown:
        print(f"  a town here, and a name there that is in no list of places: {both.unknown} streams, left as they are")
    print(f"  recordings at Twitch and Kick: {len({(v['place'], v['native']) for s in both.said for v in s['vods'] if v['place'] != 'youtube'})}")

