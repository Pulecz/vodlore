"""The desk page "Guests" (T-229, D-267): who else is in the streams. A new one needs the address of their channel. Titles that
name them count by themselves; of the chapters that do, this page asks, one by one or all of a person at once, and of the
notes of other people (D-273), whose plain ones are one press for each person. Each answer is a change of data/diary/people.toml with its Undo."""

from . import diary, edits, people, takeout
from .door import Refused
from .report import EFF_DATE, EFF_TITLE

ASKED = 40                       # chapters of one person on the page at once


class GuestList:
    def __init__(self, desk):
        self.desk = desk

    def _file(self):
        try:
            text = edits._text(self.desk.root / people.FILE) or ""
            return text, people.parse(text)
        except people.Broken as e:
            raise Refused(409, f"{people.FILE} can not be read: {e}. Correct it by hand first.")

    def _notes(self):
        try:
            return people.notes(self.desk.root)
        except people.Broken as e:
            raise Refused(409, f"{people.NOTES} can not be read: {e}. Correct it by hand first.")

    def _noted(self, guest, rows, notes):
        """[(key, note, whether it says so plainly)] that name them, where nothing was said yet and no title does; the plain ones first."""
        rx, said, out = people.named(guest), {*guest["here"], *guest["not_here"]}, []
        for _, key, title in reversed(rows):
            if key in notes and key not in said and (found := list(rx.finditer(notes[key]))) and not rx.search(title or ""):
                out.append((key, notes[key], any(people.plainly(notes[key], m) for m in found)))
        return sorted(out, key=lambda n: not n[2])

    def _named_in(self, conn, guest, rows, noted=()):
        """[(key, second, chapter)] that name them, one of a stream, where nothing was said yet and no title does. `noted`: streams
        that a note asks about already."""
        rx, said = people.named(guest), {*guest["here"], *guest["not_here"], *noted}
        open_ = {vid: key for vid, key, title in rows if key not in said and not rx.search(title or "")}
        out = {}
        for vid, t, text in conn.execute("SELECT video_id, t, title FROM chapters ORDER BY video_id DESC, seq"):
            if vid in open_ and vid not in out and rx.search(text or ""):
                out[vid] = (open_[vid], int(t), text)
        return list(out.values())

    def list(self, query=None):
        """Everybody on the list with the number of their streams, of the chapters to answer and of the notes, the plain ones and
        the others; with `name` also those and the streams."""
        (_, found), notes = self._file(), self._notes()
        name, out = (query or {}).get("name") or "", {"guests": [], "one": None}
        with self.desk.db() as conn:
            rows = people.streams(conn)
            about = {key: {"video": key, "title": title, "date": date} for key, title, date in conn.execute(f"SELECT youtube_id, {EFF_TITLE}, {EFF_DATE} FROM videos")}
            key_of = {vid: key for vid, key, _ in rows}
            for g in found:
                on, noted = people.where(g, rows), self._noted(g, rows, notes)
                asks, plain = self._named_in(conn, g, rows, [key for key, _, _ in noted]), sum(n[2] for n in noted)
                out["guests"].append({k: g[k] for k in ("name", "link", "titles")} | {"n": len(on), "asks": len(asks), "plain": plain, "noted": len(noted) - plain})
                if g["name"] == name:
                    out["one"] = {"name": name, "asks": [about[key] | {"t": t, "chapter": text} for key, t, text in asks[:ASKED]],
                                  "notes": [about[key] | {"note": text, "plain": plain} for key, text, plain in sorted(noted, key=lambda n: n[2])[:ASKED]],
                                  "on": sorted((about[key_of[vid]] for vid in on), key=lambda s: s["date"] or "", reverse=True)}
        out["guests"].sort(key=lambda g: (-g["n"], g["name"].lower()))
        return out

    def _block(self, text, name):
        block = next((b for b in edits.KINDS["guest"].entries(text) if b["name"].strip() == name), None)
        if block is None:
            raise Refused(409, "The file changed meanwhile.", ask="reload")
        return block

    def guest(self, asked):
        """Put somebody on the list, change them (`was`: the name so far), or take them off it (`away`: the name)."""
        text, found = self._file()
        if (away := asked.get("away")) is not None:
            return self._wrote(f"Off the list of guests: {away}", self._block(text, away), None)
        old = self._block(text, asked["was"]) if asked.get("was") else None
        name, link = (asked.get(k).strip() if isinstance(asked.get(k), str) else "" for k in ("name", "link"))
        ways = [w for x in str(asked.get("titles") or "").split(",") if (w := " ".join(x.split()))]
        if not people.SHORT <= len(name) <= people.LONG or diary.visible(name) != name:
            raise Refused(422, f"Write a name of {people.SHORT} to {people.LONG} letters.", "guest-name")
        if not diary.outside(link):
            raise Refused(422, "Paste the address of their channel; it begins with https://. Somebody without a public channel does not belong on this list.", "guest-link")
        if len(ways) > people.WAYS or not all(people.SHORT <= len(w) <= people.LONG and diary.visible(w) == w for w in ways):
            raise Refused(422, f"At most {people.WAYS} names of {people.SHORT} to {people.LONG} letters, with commas between them.", "guest-titles")
        taken = {n.lower() for g in found if not old or g["name"] != old["name"].strip() for n in (g["name"], *g["titles"])}
        if twice := next((n for n in (name, *ways) if n.lower() in taken), None):
            raise Refused(409, f"\"{twice}\" is on the list already.")
        with self.desk.db() as conn:
            if takeout.clean(name, blocked := takeout.blocked_of(conn)) != name or any(takeout.clean(w, blocked) != w for w in ways):
                raise Refused(422, "A word in it is one that never appears on the site.", "guest-name")
        new = {"name": name, "link": link} | ({"titles": ways} if ways else {}) | {k: old[k] for k in ("here", "not_here") if old and old.get(k)}
        if new == old:
            return self.list({"name": name}) | {"saved": None}
        return self._wrote(f"{'Guest changed' if old else 'Guest'}: {name}", old, new, name)

    def said(self, asked):
        """Whether they are in these streams: `videos`, or all that the page would ask about: the chapters (`all` true), or the notes
        that say so plainly (`all` "notes")."""
        text, found = self._file()
        name, yes, some = asked.get("name"), asked.get("yes"), asked.get("videos")
        guest = next((g for g in found if g["name"] == name), None)
        if guest is None or not isinstance(yes, bool):
            raise Refused(409, "The file changed meanwhile.", ask="reload")
        if (every := asked.get("all")) is True or every == "notes":
            with self.desk.db() as conn:
                rows = people.streams(conn)
                noted = self._noted(guest, rows, self._notes())
                some = [key for key, _, plain in noted if plain] if every == "notes" else [key for key, _, _ in self._named_in(conn, guest, rows, [key for key, _, _ in noted])]
        if not isinstance(some, list) or not some or not all(isinstance(y, str) and diary.KEY_RE.fullmatch(y) for y in some):
            raise Refused(400, "no such stream")
        old = self._block(text, name)
        return self._wrote(f"{name}: {'in' if yes else 'not in'} {f'{len(some)} streams' if len(some) > 1 else 'a stream'}", old, with_said(old, some, yes), name)

    def _wrote(self, what, old, new, name=None):
        saved = self.desk.edits.make(what, [("guest", str(people.FILE), [old] if old else [], [new] if new else [])])["id"]
        return self.list({"name": name}) | {"saved": saved}


def with_said(block, videos, yes):
    """A block of the file with an answer about some streams."""
    here, away = ([y for y in block.get(k, []) if y not in videos] for k in ("here", "not_here"))
    (here if yes else away).extend(dict.fromkeys(videos))
    return {k: v for k, v in block.items() if k not in ("here", "not_here")} | ({"here": here} if here else {}) | ({"not_here": away} if away else {})
