"""The part of the desk's page "Ideas" that keeps them (T-128): type one in or paste a message, change it,
say that it is done. What is typed here has the yes of the team (D-167). Each answer is one block in
data/diary/ideas.toml with its Undo. An idea for the site itself (D-265) stands among them, and what the streamer said
to it can be said here, too, when they told it in another way."""

from . import diary, edits, goal, guide, ideas, moments, places, takeout, wishes
from .door import Refused


HERE = "This site"               # in the place of a country's name


def _land(code):
    return HERE if code == ideas.SITE else places.world()[code][0]


def _line(text):
    """One line without what cannot be printed."""
    return " ".join(diary.visible(w) for w in text.split()) if isinstance(text, str) else ""


class IdeaList:
    def __init__(self, desk):
        self.desk = desk

    def _file(self):
        try:
            return edits._text(self.desk.root / ideas.FILE) or "", ideas.read(self.desk.root)
        except ideas.Broken as e:
            raise Refused(409, f"{ideas.FILE} can not be read: {e}. Correct it by hand first.")

    def list(self, query=None):
        """Every idea with its block, the open ones first and the newest of them on top."""
        text, found = self._file()
        with self.desk.db() as conn:
            blocked = takeout.blocked_of(conn)
        rows = [i | {"ref": ref, "land": _land(i["country"]), "hidden": ideas.hidden(i, blocked) is not None}
                for i, ref in zip(found, edits.KINDS["idea"].entries(text))]
        return {"ideas": sorted(reversed(rows), key=lambda r: r["video"] is not None), "world": [*([[ideas.SITE, HERE]] if self._on(rows) else []), *([c, n] for c, (n, _) in sorted(places.world().items(), key=lambda x: x[1][0]))],
                "long": ideas.LONG, "links": ideas.LINKS}

    def _on(self, rows):
        """Whether the form takes an idea for the site: with the page "Ideas", or when one is there."""
        return self.desk.cfg().features.get("ideas") is True or any(r["country"] == ideas.SITE for r in rows)

    def pick(self, asked):
        """What the streamer said to an idea for the site: yes, later, no, or "" to take it back."""
        text, found = self._file()
        ref, pick = self._ref(asked, text), asked.get("pick")
        if ref is None or ref["country"] != ideas.SITE or pick not in (*ideas.PICKS, ""):
            raise Refused(400, "no such idea")
        if ref.get("pick", "") == pick:
            return self.list() | {"saved": None}
        with self.desk.db() as conn:
            i = ref.get("id") or ideas.id_of(conn, ref["country"], ref["name"].strip())
        return self._wrote(f"The streamer's {pick}: {ref['name']}" if pick else f"No answer of the streamer any more: {ref['name']}", ref, ideas.with_pick(ref, i, pick))

    def guide(self, query):
        """Sights out of the travel guide for a name of a town or a thing, in one country or in all (D-184)."""
        code, text = query.get("c") or None, _line(query.get("q") or "")
        if code is not None and code not in places.world():
            raise Refused(422, "Write the name of a country from the list.", "guide-country")
        never = goal.never(self.desk.root)
        with self.desk.db() as conn:
            blocked = takeout.blocked_of(conn)
        some = [s for s in guide.find(text, code) if s.country not in never and takeout.clean(f"{s.name}. {s.what}", blocked) == f"{s.name}. {s.what}"]
        return {"sights": [{"name": s.name, "what": s.what, "land": places.world()[s.country][0], "article": s.article, "link": guide.link(s)} for s in some], "from": guide.stamp()}

    def _ref(self, asked, text):
        if (ref := asked.get("ref")) is not None and ref not in edits.KINDS["idea"].entries(text):
            raise Refused(409, "The file changed meanwhile.", ask="reload")
        return ref

    def idea(self, asked):
        """Keep a new one, or change one (`ref`: its block as it stands in the file), or take it away."""
        text, found = self._file()
        ref = self._ref(asked, text)
        if asked.get("away"):
            if ref is None:
                raise Refused(400, "no such idea")
            return self._wrote(f"Idea taken away: {ref['name']}", ref, None)
        code = asked.get("country")
        if not isinstance(code, str) or code not in places.world() and code != ideas.SITE:
            raise Refused(422, "Write the name of a country from the list.", "idea-country")
        if ref and ref["country"] != code and ideas.SITE in (ref["country"], code) and any(k in ref for k in ("video", *ideas.OF_SITE)):
            raise Refused(422, "An idea for this site and one for a country are two things: take this one away and write the other.", "idea-country")
        if code in goal.never(self.desk.root):
            raise Refused(422, f"{places.world()[code][0]} is on the list \"Not going there\".", "idea-country")
        new = {"country": code}
        for key, most in ideas.LONG.items():
            new[key] = _line(asked.get(key))
            if len(new[key]) > most:
                raise Refused(422, f"At most {most} letters.", f"idea-{key}")
        if not new["name"]:
            raise Refused(422, "What is it called?", "idea-name")
        links = asked.get("links")
        links = [x for x in links.split() if x] if isinstance(links, str) else []
        if len(links) > ideas.LINKS or not all(diary.outside(x) for x in links):
            raise Refused(422, f"At most {ideas.LINKS} addresses, one in a line, and each begins with https://", "idea-links")
        with self.desk.db() as conn:
            blocked, was = takeout.blocked_of(conn), ref and (ref.get("id") or ideas.id_of(conn, ref["country"], ref["name"].strip()))
        if key := ideas.hidden(new | {"links": links}, blocked):
            raise Refused(422, "A word in it is one that never appears on the site.", f"idea-{key}")
        if any(i["country"] == code and i["name"].lower() == new["name"].lower() and block != ref for i, block in zip(found, edits.KINDS["idea"].entries(text))):
            raise Refused(409, "This idea is there already.")
        new = {k: v for k, v in (new | {"links": links}).items() if v} | {k: ref[k] for k in ("video", "t", *sorted(ideas.OF_SITE)) if ref and k in ref}
        if ref and ("id" in ref or (ref["country"], ref["name"].strip()) != (code, new["name"])):
            new["id"] = was          # who wanted it wants it under another name, too
        if new == ref:
            return self.list() | {"saved": None}
        return self._wrote(f"{'Idea changed' if ref else 'Idea'} for {_land(code) if code != ideas.SITE else 'this site'}: {new['name']}", ref, new)

    def done(self, asked):
        """It was done, in this second of a stream; or it is open again (`again`)."""
        text, _ = self._file()
        if (ref := self._ref(asked, text)) is None:
            raise Refused(400, "no such idea")
        if ref["country"] == ideas.SITE:
            raise Refused(422, "Only an idea for a country is done in a stream. Take this one away when it is built.")
        new = {k: v for k, v in ref.items() if k not in ("video", "t")}
        if asked.get("again"):
            return self._wrote(f"Open again: {ref['name']}", ref, new)
        try:
            yid, t = moments.parse_link(str(asked.get("link") or ""))
        except ValueError:
            raise Refused(422, "Paste the YouTube link of the second in which it is done: Share, then \"Start at\".", "idea-link")
        with self.desk.db() as conn:
            row = wishes.about(conn, yid)
        if not row:
            raise Refused(422, "This stream is not on the site.", "idea-link")
        if row[3] and t >= row[3]:
            raise Refused(422, f"The stream is only {moments.clock(row[3])} long.", "idea-link")
        if takeout.in_cut(t, row[4]):
            raise Refused(422, "This minute is taken out of the site.", "idea-link")
        return self._wrote(f"Done: {ref['name']}", ref, new | {"video": yid, "t": moments.clock(t)})

    def _wrote(self, what, old, new):
        saved = self.desk.edits.make(what, [("idea", str(ideas.FILE), [old] if old else [], [new] if new else [])])["id"]
        return self.list() | {"saved": saved}

