"""The desk's part of "What's new" (T-194): answer a text of the page "Feedback", say what changed, change it, take it
off. Each is one block in data/diary/news.toml with its Undo. A text that was answered goes from the server."""

import datetime

from . import diary, edits, news, takeout
from .door import Refused
from .feedback import tidy_text


class NewsList:
    def __init__(self, desk):
        self.desk = desk

    def _file(self):
        try:
            return edits._text(self.desk.root / news.FILE) or "", news.read(self.desk.root)
        except news.Broken as e:
            raise Refused(409, f"{news.FILE} can not be read: {e}. Correct it by hand first.")

    def list(self, query=None):
        """Every entry with its block, the newest first."""
        text, _ = self._file()
        with self.desk.db() as conn:
            blocked = takeout.blocked_of(conn)
        rows = [{"kind": kind, "ref": ref, "hidden": news.hidden(ref, blocked) is not None} for kind in news.KNOWN for ref in edits.KINDS[kind].entries(text)]
        return {"news": sorted(rows, key=lambda r: r["ref"]["day"], reverse=True), "long": news.LONG}

    def put(self, asked):
        """Write one, change one (`ref`: its block as it stands in the file), or take it off the page (`away`)."""
        text, _ = self._file()
        kind, ref = asked.get("kind"), asked.get("ref")
        if kind not in news.KNOWN:
            raise Refused(400, "no such thing")
        if ref is not None and ref not in edits.KINDS[kind].entries(text):
            raise Refused(409, "The file changed meanwhile.", ask="reload")
        if asked.get("away"):
            if ref is None:
                raise Refused(400, "no such entry")
            return self._wrote(kind, f"Off the page \"What's new\": {_short(ref)}", ref, None)
        new = {"day": ref["day"] if ref else datetime.date.today().isoformat()}
        for key in (k for k in ("title", "asked", "text", "link", "name") if k in news.KNOWN[kind]):
            said = asked.get(key) if isinstance(asked.get(key), str) else ""
            new[key] = tidy_text(said) if key in news.MANY else " ".join(diary.visible(w) for w in said.split())
            if len(new[key]) > news.LONG[key]:
                raise Refused(422, f"At most {news.LONG[key]} letters.", f"news-{key}")
        for key in news.NEEDS[kind]:
            if not new[key]:
                raise Refused(422, {"title": "What changed?", "asked": "What did they ask?", "text": "Write an answer."}[key], f"news-{key}")
        if new["link"] and not news.BESIDE.fullmatch(new["link"]):
            raise Refused(422, "A page of this site, like year.html?y=2026.", "news-link")
        with self.desk.db() as conn:
            if key := news.hidden(new, takeout.blocked_of(conn)):
                raise Refused(422, "A word in it is one that never appears on the site.", f"news-{key}")
        new = {k: v for k, v in new.items() if v}
        if ref and ref.get("robot") and all(new.get(k) == ref.get(k) for k in news.LONG):
            return self.list() | {"saved": None}                   # nothing was changed; with a change it is a person's text
        if new == ref:
            return self.list() | {"saved": None}
        return self._wrote(kind, f"{'Answer' if kind == 'answer' else 'What changed'}: {_short(new)}", ref, new)

    def _wrote(self, kind, what, old, new):
        saved = self.desk.edits.make(what, [(kind, str(news.FILE), [old] if old else [], [new] if new else [])])["id"]
        return self.list() | {"saved": saved}


def _short(entry):
    return " ".join((entry.get("title") or entry["asked"]).split())[:60]
