"""The desk's page "Ideas" (T-127, DESIGN section 28): what the streamer said they want to do one day, country by
country, each line with "Play here". A person who listened writes it down in a sentence, or says no.

A yes is one block in data/diary/wishes.toml with its Undo; a no is kept with the questions that were put aside."""

from . import edits, goal, moments, places, takeout, wishes
from .door import Refused
from .report import EFF_DATE, EFF_TITLE

MOST = 30                    # lines of one country that are shown at once
SHORT = 14                   # words of the proposed sentence
NEAR = 30                    # seconds: a line this close to a kept wish is answered


def proposed(text):
    """What stands in the field before somebody writes: the line from its phrase on."""
    m = wishes.WISH.search(text.lower())
    words = text[m.start() if m else 0:].split()[:SHORT]
    return " ".join(words)[:1].upper() + " ".join(words)[1:]


class Wishlist:
    def __init__(self, desk):
        self.desk = desk

    def _file(self):
        try:
            return edits._text(self.desk.root / wishes.FILE) or "", wishes.read(self.desk.root)
        except wishes.Broken as e:
            raise Refused(409, f"{wishes.FILE} can not be read: {e}. Correct it by hand first.")

    def list(self, query=None):
        """Every country with a line or a wish; with `country` also its lines."""
        code = (query or {}).get("country") or ""
        if code and code not in places.world():
            raise Refused(404, "no such country")
        text, kept = self._file()
        never = goal.never(self.desk.root)
        blocks = edits.KINDS["wish"].entries(text)
        with self.desk.db() as conn:
            about = {vid: (y, title, date) for vid, y, title, date in conn.execute(f"SELECT id, youtube_id, {EFF_TITLE}, {EFF_DATE} FROM videos")}
            codes = {}
            for vid, c in conn.execute("SELECT video_id, country FROM visits WHERE kind='stream' ORDER BY country"):
                codes.setdefault(vid, []).append(c)
            been, found, unread = {c for cs in codes.values() for c in cs}, wishes.lines(conn, codes), len(wishes.unread(conn))
        said_no, near = set(self.desk.edits.left()), {}
        for w in kept:
            near.setdefault(w["video"], []).append(w["t"])

        def open_(line):
            yid = about[line[0]][0]
            return f"wish:{yid}:{line[1]}" not in said_no and not any(abs(line[1] - t) <= NEAR for t in near.get(yid, ()))
        left = {c: list(filter(open_, lines)) for c, lines in found.items()}
        rows = [{"code": c, "name": places.world()[c][0], "been": c in been, "n": len(left.get(c, ())), "kept": sum(w["country"] == c for w in kept)}
                for c in {*left, *(w["country"] for w in kept)} if c in places.world() and (c not in never or c in been)]
        out = {"countries": sorted((r for r in rows if r["n"] or r["kept"]), key=lambda r: (r["been"], -r["n"], r["name"])), "unread": unread,
               "world": [[c, n] for c, (n, _) in sorted(places.world().items(), key=lambda x: x[1][0])]}
        if code:
            when = {y: (title, date) for y, title, date in about.values()}
            out |= {"code": code, "name": places.world()[code][0], "of": len(left.get(code, ())),
                    "lines": [{"video": about[vid][0], "title": about[vid][1], "date": about[vid][2], "t": t, "text": text, "what": proposed(text)}
                              for vid, t, text, _ in left.get(code, ())[:MOST]],
                    "kept": [{"ref": ref, "video": w["video"], "t": w["t"], "what": w["what"], "title": when.get(w["video"], ("", None))[0], "date": when.get(w["video"], ("", None))[1]}
                             for w, ref in zip(kept, blocks) if w["country"] == code]}
        return out

    def wish(self, asked):
        """Keep one, or take it away (`away`: the block as it stands in the file)."""
        text, kept = self._file()
        if (ref := asked.get("away")) is not None:
            if ref not in edits.KINDS["wish"].entries(text):
                raise Refused(409, "The file changed meanwhile.", ask="reload")
            return self._wrote(f"Wish taken away: {ref['what']}", [ref], [], asked)
        code, what, yid, t = asked.get("country"), asked.get("what"), asked.get("video"), asked.get("t")
        if code not in places.world():
            raise Refused(422, "Write the name of a country from the list.", "wish-country")
        what = " ".join("".join(c for c in w if c.isprintable()) for w in what.split()) if isinstance(what, str) else ""
        if not 0 < len(what) <= wishes.LONGEST:
            raise Refused(422, f"Write what it is, at most {wishes.LONGEST} letters.", "wish-what")
        if isinstance(t, bool) or not isinstance(t, int) or t < 0:
            raise Refused(400, "no such second")
        with self.desk.db() as conn:
            row = wishes.about(conn, yid) if isinstance(yid, str) else None
            blocked = takeout.blocked_of(conn)
        if not row or row[3] and t >= row[3]:
            raise Refused(404, "This second is in no stream of the site.")
        if takeout.in_cut(t, row[4]):
            raise Refused(422, "This minute is taken out of the site.")
        if takeout.clean(what, blocked) != what:
            raise Refused(422, "A word in it is one that never appears on the site.", "wish-what")
        if any(w["video"] == yid and w["t"] == t and w["country"] == code for w in kept):
            raise Refused(409, "It is kept already.")
        return self._wrote(f"Wish for {places.world()[code][0]}: {what}", [], [{"country": code, "video": yid, "t": moments.clock(t), "what": what}], asked)

    def _wrote(self, what, old, new, asked):
        saved = self.desk.edits.make(what, [("wish", str(wishes.FILE), old, new)])["id"]
        return self.list({"country": asked.get("page")}) | {"saved": saved}

    def nowish(self, asked):
        """This line is none; `aside` false: it is asked again."""
        yid, t = asked.get("video"), asked.get("t")
        if not isinstance(yid, str) or not wishes.diary.YID_RE.fullmatch(yid) or isinstance(t, bool) or not isinstance(t, int):
            raise Refused(400, "no such line")
        self.desk.edits.leave(f"wish:{yid}:{t}", asked.get("aside") is not False)
        return self.list({"country": asked.get("page")})
