"""feedback.py - what anybody writes about a page, with or without a login (T-185, D-225, DESIGN section 27). A part
of receive.py on the server, in a file of its own.

    GET  /proof      what a browser without a login has to calculate      POST /feedback   {"text", "page"}
    GET  /read       the team's list                                      POST /read       put away, or back
    POST /sync       {"heard": {...}}: the same for the desk of the owner, with its key

It takes nothing before a sync said that the site has the button, and it needs no application at Discord.

Four things stand between a flood and the team. Without a login each text costs a short calculation, which is good for
that text alone. A field that no person sees catches who fills in everything. What came without a login has a heap of its
own, so it keeps nobody with a login out. And nginx counts per address (sending.NGINX): this program never learns one.

It is plain text for the team alone. No page shows it, and nothing of it goes to the archive but how many there are.
"""

import hashlib
import json
import re
import secrets

from .diary import visible

BITS = 14                          # zero bits of a proof: about 16,000 tries, half a second on a slow phone
TEXT, LINES, PAGE = 1000, 40, 240  # letters, lines, letters of an address
BODY = 8192                        # bytes: TEXT letters of four bytes, with the rest
WITHOUT, WITH = 300, 1000          # that wait: without a login, and with one
SHOWN = 50                         # on one page of the team
HOUR, DAY = 3600, 86400
TABLES = """
CREATE TABLE IF NOT EXISTS feedback (id TEXT PRIMARY KEY, at REAL, text TEXT, page TEXT, person TEXT, name TEXT, was TEXT, away REAL);
CREATE TABLE IF NOT EXISTS taken (what TEXT PRIMARY KEY);
"""


def zeros(hour, body, nonce):
    """How many zero bits this proof has for these bytes."""
    if not re.fullmatch(r"[0-9a-f]{1,16}", nonce):
        return 0
    asked = hashlib.sha256(f"feedback:{hour}:{hashlib.sha256(body).hexdigest()}".encode()).hexdigest()
    return 256 - int.from_bytes(hashlib.sha256((asked + nonce).encode()).digest(), "big").bit_length()


def tidy_text(text):
    """What somebody wrote, line by line, without what can not be seen or turns other text around."""
    lines = [" ".join(visible(re.sub(r"\s", " ", line)).split()) for line in re.split(r"\r\n|\r|\n", text)]
    if len(lines) > LINES:
        lines = [" ".join(lines)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


class Feedback:
    def __init__(self, server, no, page):
        self.server, self.no, self.page = server, no, page          # receive.No and receive.BESIDE

    def open(self):
        if not self.server.read("SELECT 1 FROM taken WHERE what='feedback'"):
            raise self.no(404, "This site takes no feedback.")

    def proof(self):
        self.open()
        return {"hour": int(self.server.now() // HOUR), "bits": BITS}

    def send(self, who, body, nonce):
        self.open()
        if not who:
            hour = int(self.server.now() // HOUR)
            if max(zeros(hour, body, nonce), zeros(hour - 1, body, nonce)) < BITS:
                raise self.no(403, "The calculation of your browser did not fit. Try again.")
        try:
            asked = json.loads(body)
            text, page, trap = asked["text"], asked["page"], asked.get("website", "")
            if not all(isinstance(x, str) for x in (text, page, trap)) or len(text) > TEXT:
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            raise self.no(422, "This can not be taken.")
        text, page = tidy_text(text), page if len(page) <= PAGE and self.page.fullmatch(page) else ""
        if not text:
            raise self.no(422, "Write something first.")
        if trap:
            return {"sent": 1}                       # the same answer, and nothing is kept
        person = self.server.person(who["number"]) if who else None
        with self.server.write() as db:
            self.tidy(db)
            if who:
                self.server.count(db, who, "feedback")
                if db.execute("SELECT 1 FROM ignored WHERE person=?", (person,)).fetchone():
                    return {"sent": 1}               # they are not told
            # A proof is good for two hours: the same text once more is the same feedback, also when it was put away.
            if db.execute("SELECT 1 FROM feedback WHERE text=? AND page=? AND person IS ?", (text, page, person)).fetchone():
                return {"sent": 1}
            if db.execute("SELECT COUNT(*) FROM feedback WHERE away IS NULL AND (person IS NULL)=?", (not who,)).fetchone()[0] >= (WITH if who else WITHOUT):
                raise self.no(503, "Too much waits already. Try again in a few days." if who else "There is no more room for feedback without a login. Log in with Discord, then it goes through.")
            db.execute("INSERT INTO feedback VALUES (?, ?, ?, ?, ?, ?, ?, NULL)", (secrets.token_hex(6), self.server.now(), text, page, person, who and who["name"], who and who["is"]))
        return {"sent": 1}

    def switch(self, db, on):
        db.execute("DELETE FROM taken")
        if on:
            db.execute("INSERT INTO taken VALUES ('feedback')")

    def tidy(self, db, forgotten=None):
        """What was put away can come back for a day. What nobody reads goes with `forgotten`, a time."""
        db.execute("DELETE FROM feedback WHERE away<? OR at<?", (self.server.now() - DAY, forgotten or 0))

    def waits(self, db):
        return db.execute("SELECT COUNT(*) FROM feedback WHERE away IS NULL").fetchone()[0]

    def list(self):
        """Who is logged in stands first, and a text with an address in it last."""
        now = self.server.now()
        rows = self.server.read("SELECT id, at, text, page, person, name, was FROM feedback WHERE away IS NULL ORDER BY person IS NULL, person IS NULL AND (text LIKE '%://%' OR text LIKE '%www.%'), at LIMIT ?", SHOWN)
        n, without = self.server.read("SELECT COUNT(*), COUNT(*) FILTER (WHERE person IS NULL) FROM feedback WHERE away IS NULL")[0]
        return {"now": now, "left": n - len(rows), "without": without,
                "rows": [{"id": i, "at": int(at), "text": text, "page": page} | ({"person": person, "name": name, "is": was} if person else {}) for i, at, text, page, person, name, was in rows]}

    def desk(self, asked):
        """What the desk asks: {} for the list, or one of the team's presses first."""
        if not isinstance(asked, dict):
            raise self.no(422, "Which one?")
        if "person" in asked:
            self.server.ignore(asked)
        elif asked:
            self.put_away(None, asked)
        return self.list()

    def put_away(self, who, asked):
        """{"id", "away": true | false} for one; {"without": a time} for all that came without a login until then, so that
        nothing goes which came after the list was read."""
        i, away, until = asked.get("id"), asked.get("away"), asked.get("without")
        with self.server.write() as db:
            self.tidy(db)
            if isinstance(until, (int, float)) and not isinstance(until, bool) and i is None:
                return {"away": db.execute("UPDATE feedback SET away=? WHERE person IS NULL AND away IS NULL AND at<=?", (self.server.now(), until)).rowcount}
            if not isinstance(i, str) or not isinstance(away, bool):
                raise self.no(422, "Which one?")
            if not db.execute("UPDATE feedback SET away=? WHERE id=?", (self.server.now() if away else None, i)).rowcount:
                raise self.no(404, "It is not there any more.")
        return {}
