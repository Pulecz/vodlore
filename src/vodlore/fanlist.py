"""The part of the desk's page "Map" that takes a map which a fan made on Google My Maps (T-099, D-146): paste
its link, look at the pins and at the beds that were found, take it. Looking writes nothing; taking is one
change with its Undo. The link is the only thing that is asked for outside, by the program and once."""

import re
import tempfile
import unicodedata
from pathlib import Path

from . import edits, fanmap, geo, nights, trips
from .door import Refused
from .report import EFF_DATE, EFF_TITLE

PINS_SHOWN = 2000


class FanMaps:
    def __init__(self, desk):
        self.desk = desk
        self.held = None                       # (its id, its bytes): what was looked at last

    def look(self, asked):
        """What is on the map behind a link, and where it could go."""
        try:
            mid = fanmap.map_id(str(asked.get("link") or "").strip())
            if mid is None:
                raise fanmap.MapError("Paste the link of the map: https://www.google.com/maps/d/viewer?mid=...")
            raw = fanmap.load(mid)
            text = raw.decode("utf-8")
        except (fanmap.MapError, UnicodeDecodeError) as e:
            raise Refused(422, _said(e), "fan-link")
        with self.desk.db() as conn:
            have = {y: (title, date) for y, title, date in conn.execute(f"SELECT youtube_id, {EFF_TITLE}, {EFF_DATE} FROM videos")}
            long = dict(conn.execute("SELECT youtube_id, COALESCE(duration, 0) FROM videos"))
            names = {s: t for s, t in conn.execute("SELECT slug, COALESCE(title, slug) FROM collections WHERE kind='trip'")}
            of = {}
            for slug, yid in conn.execute("SELECT c.slug, v.youtube_id FROM collections c JOIN video_collections m ON m.collection_id=c.id JOIN videos v ON v.id=m.video_id WHERE c.kind='trip'"):
                of.setdefault(slug, set()).add(yid)
            trip = self._read(mid, text, None)
            order = list(dict.fromkeys(yid for yid, t, *_ in trip["anchors"] if (yid, t) in trip["pins"]))
            loaded = [s for s in names if (self.desk.root / geo.DIR / s / fanmap.file_name(mid)).exists()]
            fits = sorted((s for s in names if of.get(s, set()) & set(order)), key=lambda s: -len(of[s] & set(order)))
            if loaded:
                trip = self._read(mid, text, loaded[0])         # with what was said about its beds, and moved where China needs it
        pins = [{"video": yid, "t": t, "lat": lat, "lng": lng, "name": name} for yid, t, lat, lng, name in trip["anchors"] if (yid, t) in trip["pins"]]
        if not pins:
            raise Refused(422, "No pin of this map has the link of a stream and a time. This page can only take a map whose pins do.", "fan-link")
        beds = [{"name": n, "lat": lat, "lng": lng} for (n, lat, lng), bed in geo.beds_of(trip, long).items() if bed]
        self.held = mid, text
        lngs, lats = [p["lng"] for p in pins], [p["lat"] for p in pins]
        box = [min(lngs) - 0.05, min(lats) - 0.05, max(lngs) + 0.05, max(lats) + 0.05]
        name = re.search(r"<Document>\s*<name>(?:<!\[CDATA\[)?([^<\]]{1,200})", text)
        return {"id": mid, "name": fanmap.one_line(name[1]) if name else "", "pins": pins[:PINS_SHOWN], "count": len(pins), "beds": beds, "bbox": box, "land": trips.land(box),
                "streams": [{"video": y, "title": have[y][0], "date": have[y][1], "pins": sum(p["video"] == y for p in pins)} for y in order if y in have],
                "strange": sum(y not in have for y in order), "more": len(trip["points"]), "hidden": nights.on(self.desk.cfg()),
                "trips": [{"slug": s, "title": names[s], "streams": len(of.get(s, set()) & set(order))} for s in dict.fromkeys([*loaded, *fits])], "again": bool(loaded)}

    def take(self, asked):
        """Put the map that was looked at into a trip (`trip`), or make one of it (`title`)."""
        if self.held is None or asked.get("id") != self.held[0]:
            raise Refused(409, "Look at the map first.", "fan-link")
        mid, text = self.held
        slug, title = asked.get("trip"), None
        with self.desk.db() as conn:
            if slug is None:
                title = fanmap.one_line(asked["title"]) if isinstance(asked.get("title"), str) else ""
                if not title:
                    raise Refused(422, "What is the name of the trip?", "fan-title")
                slug = self._free(title)
            else:
                self.desk._trip(conn, slug)
            name = Path(geo.DIR) / slug / fanmap.file_name(mid)
            plan = self._read(mid, text, slug, title, conn)
        now = edits._text(self.desk.root / name)
        if now == text and title is None:
            raise Refused(409, "The map did not change since it was taken.")
        changes = [("whole", str(name), [{"sha1": edits._sha(now)}] if now else [], [edits.Whole.entry(text)])]
        if title is not None:
            changes.insert(0, ("whole", str(Path(geo.COLLECTIONS_DIR) / f"{slug}.toml"), [], [edits.Whole.entry(plan["text"])]))
        left = [y for y in plan["order"] if y not in plan["members"]]
        saved = self.desk.edits.make(f"A fan's map for {title or slug}", changes, index=True)["id"]
        self.held = None
        return {"slug": slug, "saved": saved, "left": len(left), "note": self.desk.reread()}

    def _read(self, mid, text, slug, title=None, conn=None):
        """The trip with this map in it; with a connection, all that an import checks, too."""
        with tempfile.TemporaryDirectory(prefix="vodlore-") as tmp:
            path = Path(tmp) / fanmap.file_name(mid)
            path.write_text(text, encoding="utf-8")
            try:
                if conn is not None:
                    return geo.planned(self.desk.root, slug, [path], title, conn)
                return geo.read_trip(self.desk.root / geo.DIR / slug if slug else Path(tmp) / "none", extra=[path])
            except (SystemExit, geo.GeoError) as e:
                raise Refused(422, _said(e), "fan-link")

    def _free(self, title):
        plain = "".join(c for c in unicodedata.normalize("NFKD", title.lower()) if not unicodedata.combining(c))
        base = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:56].strip("-") or "trip"
        return next(s for s in (base, *(f"{base}-{n}" for n in range(2, 1000))) if not (self.desk.root / geo.COLLECTIONS_DIR / f"{s}.toml").exists() and not (self.desk.root / geo.DIR / s).exists())


def _said(e):
    text = str(e).removeprefix("geo import: ").removesuffix(" - nothing copied")
    return text[:1].upper() + text[1:] + ("" if text.endswith((".", "?", "!")) else ".")
