"""receive.py - the program on the server that takes what people send (T-118, D-161, D-165 to D-167, DESIGN
section 27). Python alone: with suggestions.py, diary.py and feedback.py it goes into one file, `receive.pyz`, and nothing
is installed there.

    python3 receive.pyz receive.toml        behind nginx, which hands it what is asked below <site>send/

It knows nothing of the archive. The computer of the owner asks it (`sync`, with a key); it never asks back.
Who only logs in leaves nothing here: who they are stands in a signed cookie of their own browser, for an hour.

    GET  /in?to=PAGE   to Discord             GET  /ideas    what the team said yes to, and how many want each
    GET  /back         from Discord           GET  /me       who I am here, and what of mine waits
    POST /send         an idea or changes     POST /want     I want to see this
    POST /report       tell the team          POST /out      log out
    GET  /waiting      the team's list        POST /answer   yes, or no
    POST /ignore       a person               POST /sync     the owner's computer
    POST /pick         the streamer's yes, later or no to an idea for the site
and what feedback.py has: /proof, /feedback, /read.

The unit gives it 128 MB (sending.SERVICE). So what lies here has a limit in bytes, a list stops at LIST bytes and says
what is left, and stored JSON goes out as it lies, without being read: Python takes four bytes a letter for a text with
one emoji in it.
"""

import base64
import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from . import suggestions
from .diary import Broken, visible
from .feedback import BODY, TABLES as MORE_TABLES, Feedback

DISCORD = "https://discord.com"
HOUR, DAY = 3600, 86400
SESSION, LOGIN = HOUR, 600                 # seconds that a cookie counts
NEW_HERE, NEW_ACCOUNT = 7 * DAY, 30 * DAY
A_DAY = {"send": {"team": 200, "member": 20, "new": 3}, "want": {"team": 200, "member": 100, "new": 30},
         "report": {"team": 50, "member": 10, "new": 3}, "feedback": {"team": 50, "member": 10, "new": 3},
         "pick": {"team": 300, "member": 300, "new": 300}}
WAITS, WAITS_NEW = 2000, 300               # things that wait, all together; and those of new people
SHOWN, WHYS = 100, 20                      # of them on one page of the team; reasons of one report
MB = 1024 * 1024
ROOM, ALL = {"team": 8 * MB, "member": MB, "new": MB // 2}, 50 * MB          # bytes that lie here of one person, and of all together
LIST = 2 * MB                              # bytes of one answer to the team, and of one to the owner's computer
NAMES, FORGOTTEN = 90 * DAY, 180 * DAY     # who sent it is known so long after a yes; what nobody answers goes
ANSWER, WAIT = 64 * 1024, 5                # bytes and seconds that Discord gets
SMALL, SYNC = 4096, 8 * MB        # bytes of a press; of what the owner's computer says
AT_ONCE, LOGINS, LARGE, PATIENCE = 32, 8, 4, 10      # requests worked at the same time, logins, and files that are read; seconds for a silent connection
NONE = "none"
PAGE = re.compile(r"[a-z-]{1,40}\.html(\?[A-Za-z0-9=&%._-]{0,200})?")
BESIDE = re.compile(rf"{PAGE.pattern}|extra/[a-z0-9-]{{1,40}}/(\?[A-Za-z0-9=&%._-]{{0,200}})?")      # or a page the operator put beside the site
ID, NUMBER, COUNTRY = re.compile(r"[0-9a-f]{12}"), re.compile(r"\d{15,20}"), re.compile(r"[A-Z]{2}")
TABLES = """
CREATE TABLE IF NOT EXISTS sent (id TEXT PRIMARY KEY, at REAL, kind TEXT, body TEXT, person TEXT, name TEXT, was TEXT, since TEXT,
    state TEXT, by TEXT, answered REAL, size INTEGER, n INTEGER, named INTEGER);
CREATE TABLE IF NOT EXISTS known (id TEXT PRIMARY KEY, country TEXT, name TEXT);
CREATE TABLE IF NOT EXISTS wants (idea TEXT, person TEXT, PRIMARY KEY (idea, person));
CREATE TABLE IF NOT EXISTS reports (idea TEXT, person TEXT, why TEXT, at REAL, PRIMARY KEY (idea, person));
CREATE TABLE IF NOT EXISTS pressed (person TEXT, what TEXT, at REAL);
CREATE TABLE IF NOT EXISTS team (number TEXT PRIMARY KEY, name TEXT);
CREATE TABLE IF NOT EXISTS ignored (person TEXT PRIMARY KEY, name TEXT);
CREATE TABLE IF NOT EXISTS gone (idea TEXT PRIMARY KEY, at REAL);
CREATE TABLE IF NOT EXISTS countries (code TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS pickers (number TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS picks (idea TEXT PRIMARY KEY, pick TEXT, name TEXT, taken INTEGER);
"""


class No(Exception):
    """An answer that is a refusal; its text is for the person."""

    def __init__(self, status, why):
        super().__init__(why)
        self.status = status


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def one_line(text, most=60):
    """A name without what can not be seen or turns other text around."""
    text = visible(str(text)[:10 * most])
    return " ".join(text.split())[:most] or "somebody"


class Receiver(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128

    def __init__(self, conf, discord=DISCORD, now=time.time):
        self.conf, self.discord, self.now = conf, discord, now
        self.site = conf["site"]
        at = urlsplit(self.site)
        self.origin = f"{at.scheme}://{at.netloc}"
        self.key, self.lock, self.busy = secrets.token_bytes(32), threading.RLock(), threading.BoundedSemaphore(AT_ONCE)
        self.logins = threading.BoundedSemaphore(LOGINS)          # they wait for Discord, and nobody else has to
        self.large = threading.BoundedSemaphore(LARGE)            # a file of the largest size takes some MB while it is read
        home = Path(conf["data"])
        home.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(home / "receive.db", check_same_thread=False, isolation_level=None)
        self.db.executescript("PRAGMA journal_mode=WAL; PRAGMA secure_delete=ON; " + TABLES + MORE_TABLES)
        if not self.db.execute("SELECT 1 FROM pragma_table_info('sent') WHERE name='voice'").fetchone():
            self.db.execute("ALTER TABLE sent ADD COLUMN voice TEXT")          # who of the team said yes, as `person`; a database from before has none
        self.feedback = Feedback(self, No, BESIDE)
        self.salt = _salt(home / "salt")
        self.public = None                   # the answer to /ideas until something changes
        super().__init__(("127.0.0.1", conf["port"]), Answer)

    def handle_error(self, request, address):
        """A line in the log without what was sent."""
        kind, e, at = sys.exc_info()
        while at and at.tb_next:
            at = at.tb_next
        print(f"receive: {kind.__name__} in {at.tb_frame.f_code.co_name}, line {at.tb_lineno}" if at else f"receive: {kind.__name__}", file=sys.stderr, flush=True)

    @contextlib.contextmanager
    def write(self):
        """The database, one after the other, all of it or nothing."""
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield self.db
                self.db.execute("COMMIT")            # a full disk says so here
            except BaseException:
                if self.db.in_transaction:            # SQLite ends some of them itself
                    self.db.execute("ROLLBACK")
                raise
            finally:
                self.public = None

    def read(self, sql, *values):
        with self.lock:
            return self.db.execute(sql, values).fetchall()

    # --- who somebody is ------------------------------------------------------------------

    def sign(self, kind, what, seconds):
        body = b64(json.dumps(what | {"cookie": kind, "until": int(self.now() + seconds)}).encode())
        return f"{body}.{b64(hmac.digest(self.key, body.encode(), 'sha256'))}"

    def signed(self, kind, cookie):
        body, _, mark = (cookie or "").partition(".")
        if not hmac.compare_digest(mark.encode(), b64(hmac.digest(self.key, body.encode(), "sha256")).encode()):
            return None
        what = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return what if what.pop("cookie") == kind and what.pop("until") > self.now() else None

    def person(self, number):
        """What stands for somebody in the database. The secret for it lies in a file beside it: who has only the
        database can not try out the numbers of all members."""
        return hmac.digest(self.salt, number.encode(), "sha256").hex()[:32]

    def is_team(self, who):
        """Asked at each press, so that somebody who is taken off the list is off it at once."""
        return bool(self.read("SELECT 1 FROM team WHERE number=?", who["number"]))

    def ask(self, path, form=None, token=None):
        """(status, answer) of Discord; never more than ANSWER bytes, never longer than WAIT seconds in all."""
        app = f"{self.conf['client']}:{self.conf['secret']}"
        auth = f"Bearer {token}" if token else "Basic " + base64.b64encode(app.encode()).decode()
        ask = urllib.request.Request(self.discord + path, urlencode(form).encode() if form else None,
                                     {"Authorization": auth, "User-Agent": f"DiscordBot ({self.origin}, 1)"})
        end, got = time.monotonic() + WAIT, b""
        try:
            with urllib.request.build_opener(Straight).open(ask, timeout=WAIT) as r:
                while part := r.read1(16384):
                    got += part
                    if len(got) > ANSWER or time.monotonic() > end:
                        raise No(502, "Discord does not answer now. Try again later.")
                return r.status, json.loads(got or b"{}")
        except urllib.error.HTTPError as e:
            e.close()
            if e.code in (400, 401, 403, 404):
                return e.code, {}
            raise No(502, "Discord does not answer now. Try again later.")
        except (OSError, ValueError, RecursionError):
            raise No(502, "Discord does not answer now. Try again later.")

    def came_back(self, code, verifier):
        """Who came back from Discord. Its token is given back at once: nothing is asked later."""
        status, got = self.ask("/api/oauth2/token", {"grant_type": "authorization_code", "code": code, "redirect_uri": f"{self.site}send/back", "code_verifier": verifier})
        if status != 200 or not isinstance(got, dict) or not isinstance(token := got.get("access_token"), str):
            raise No(400, "This login is over. Begin again.")
        try:
            status, m = self.ask(f"/api/users/@me/guilds/{self.conf['server']}/member", token=token)
        finally:
            with contextlib.suppress(No):          # it ends by itself after a week
                self.ask("/api/oauth2/token/revoke", {"token": token})
        if status == 404:
            raise No(403, "You are not on the Discord server of this site.")
        try:
            if status != 200:
                raise ValueError
            number, joined = m["user"]["id"], datetime.fromisoformat(m["joined_at"])
            if not NUMBER.fullmatch(number):
                raise ValueError
            name = one_line(m.get("nick") or m["user"].get("global_name") or m["user"]["username"])
        except (ValueError, KeyError, TypeError, AttributeError):
            raise No(502, "Discord does not answer now. Try again later.")
        made, now = (int(number) >> 22) / 1000 + 1420070400, self.now()          # the first bits of the number are a time
        new = m.get("pending") or now - joined.timestamp() < NEW_HERE or now - made < NEW_ACCOUNT
        return {"number": number, "name": name, "is": "new" if new else "member", "since": joined.astimezone(timezone.utc).date().isoformat()}

    # --- what is sent ---------------------------------------------------------------------

    def _tidy(self, db):
        """A no can be taken back for a day; then nothing of it is left."""
        db.execute("DELETE FROM pressed WHERE at<?", (self.now() - DAY,))
        db.execute("DELETE FROM sent WHERE state='no' AND answered<?", (self.now() - DAY,))

    def count(self, db, who, what):
        """One press more, or no: a count of its own, so that an answer of the team gives nobody a press back."""
        self._tidy(db)
        person, most = self.person(who["number"]), A_DAY[what]["team" if self.is_team(who) else who["is"]]
        if db.execute("SELECT COUNT(*) FROM pressed WHERE person=? AND what=?", (person, what)).fetchone()[0] >= most:
            raise No(429, "That is enough for today. Thank you.")
        db.execute("INSERT INTO pressed VALUES (?, ?, ?)", (person, what, self.now()))

    def send(self, who, asked):
        try:
            named = asked.pop("named", False)
            if len(asked) != 1 or not asked.keys() <= {"idea", "file"} or not isinstance(named, bool):
                raise Broken("it is neither an idea nor a file of changes")
            kind, body = ("idea", suggestions.idea(asked["idea"])) if "idea" in asked else ("changes", suggestions.parse(asked["file"] if isinstance(asked["file"], str) else ""))
            if kind == "changes":            # what is taken here has to be taken there, with the name and a day in it
                suggestions.fits(suggestions.filed(who["name"], "2026-12-31", body["changes"]))
        except Broken as e:
            raise No(422, f"This can not be taken: {e}.")
        n, body, country = 1 if kind == "idea" else len(body["changes"]), json.dumps(body, ensure_ascii=False), body.get("country")
        size, person = len(body.encode()), self.person(who["number"])
        with self.write() as db:
            if kind == "idea" and not db.execute("SELECT 1 FROM countries WHERE code=?", (country,)).fetchone():
                raise No(422, "This country takes no ideas.")
            self.count(db, who, "send")
            team, ignored = self.is_team(who), db.execute("SELECT 1 FROM ignored WHERE person=?", (person,)).fetchone()
            waits = dict(db.execute("SELECT was='new', COUNT(*) FROM sent WHERE state='waiting' GROUP BY 1"))
            # Who is ignored has a room of all apart from the others', and the team has only its own.
            mine, all_ = db.execute("SELECT TOTAL(size) FILTER (WHERE person=?), TOTAL(size) FILTER (WHERE (state='ignored')=?) FROM sent WHERE state!='yes' OR by!=''",
                                    (person, bool(ignored))).fetchone()
            if (not team and (sum(waits.values()) >= WAITS or all_ + size > ALL) or who["is"] == "new" and waits.get(1, 0) >= WAITS_NEW
                    or mine + size > ROOM["team" if team else who["is"]]):
                raise No(503, "Too much waits already. Try again in a few days.")
            if ignored and not team and kind == "changes":
                body = ""                    # they see how many they sent and not which; the size goes on counting for them
            db.execute("INSERT INTO sent VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (secrets.token_hex(6), self.now(), kind, body, person, who["name"], who["is"], who["since"],
                        "yes" if team else "ignored" if ignored else "waiting",          # who is ignored gets the same answer
                        who["name"] if team else None, self.now() if team else None, size, n, int(named), person if team else None))
        return {"sent": n}

    def _there(self, db, asked):
        """The id of an idea that the page shows. A file of changes has a yes, too, and no page shows it."""
        i = asked.get("id")
        if not isinstance(i, str) or not (db.execute("SELECT 1 FROM known WHERE id=? AND id NOT IN (SELECT idea FROM gone)", (i,)).fetchone()
                                          or db.execute("SELECT 1 FROM sent WHERE id=? AND kind='idea' AND state='yes'", (i,)).fetchone()):
            raise No(404, "This idea is not there any more.")
        return i

    def want(self, who, asked):
        with self.write() as db:
            i, person = self._there(db, asked), self.person(who["number"])
            self.count(db, who, "want")
            if asked.get("on"):
                db.execute("INSERT OR IGNORE INTO wants VALUES (?, ?)", (i, person))
            else:
                db.execute("DELETE FROM wants WHERE idea=? AND person=?", (i, person))
            return {"want": self._wants_of(person, i)}

    def _wants_of(self, person, idea):
        """How many want it, for one who looks: who is ignored counts for nobody else, and sees no difference."""
        return self.read("SELECT COUNT(*) FROM wants WHERE idea=? AND (person=? OR person NOT IN (SELECT person FROM ignored))", idea, person)[0][0]

    def picks(self, who):
        return bool(self.read("SELECT 1 FROM pickers WHERE number=?", who["number"]))

    def pick(self, who, asked):
        """What the streamer says to an idea for the site: yes, later, no, or "" for nothing said. It is on the page at once and
        goes into the archive with the next sync (`taken`)."""
        if not self.picks(who):
            raise No(403, "Only the streamer picks.")
        if asked.get("pick") not in (*suggestions.PICKS, ""):
            raise No(422, "Yes, later or no?")
        with self.write() as db:
            i = self._there(db, asked)
            if not db.execute("SELECT 1 FROM known WHERE id=? AND country=? UNION SELECT 1 FROM sent WHERE id=? AND json_extract(body, '$.country')=?", (i, suggestions.SITE, i, suggestions.SITE)).fetchone():
                raise No(404, "This idea is not there any more.")
            self.count(db, who, "pick")
            db.execute("INSERT OR REPLACE INTO picks VALUES (?, ?, ?, 0)", (i, asked["pick"], who["name"]))
        return {}

    def report(self, who, asked):
        try:
            why = suggestions._line(asked.get("why", ""), 200, "it", empty=True)
        except Broken as e:
            raise No(422, f"This can not be taken: {e}.")
        with self.write() as db:
            i = self._there(db, asked)
            self.count(db, who, "report")
            db.execute("INSERT OR REPLACE INTO reports VALUES (?, ?, ?, ?)", (i, self.person(who["number"]), why, self.now()))
        return {}

    def ideas(self):
        """{"ideas": {country: [{id, name, what, links, by}]}, "wants": {id: how many}, "picks": {id: what the streamer said, "" for nothing}}"""
        with self.lock:
            if self.public is None:
                found = {}
                for i, body, name in self.db.execute("SELECT id, body, name FROM (SELECT id, body, CASE WHEN named THEN name END AS name, answered FROM sent WHERE state='yes' AND kind='idea') ORDER BY answered"):
                    body = json.loads(body)
                    found.setdefault(body.pop("country"), []).append({"id": i} | {k: v for k, v in body.items() if v} | ({"by": name} if name else {}))
                gone = [i for (i,) in self.db.execute("SELECT idea FROM gone")]
                self.public = json.dumps({"ideas": found, "wants": self._wants(), "gone": gone, "picks": dict(self.db.execute("SELECT idea, pick FROM picks ORDER BY idea"))}, ensure_ascii=False).encode()
            return self.public

    def _wants(self):
        return dict(self.db.execute("SELECT idea, COUNT(*) FROM wants WHERE idea NOT IN (SELECT idea FROM gone) AND person NOT IN (SELECT person FROM ignored) GROUP BY idea ORDER BY idea"))

    def me(self, who):
        person = self.person(who["number"])
        waits = "FROM sent WHERE person=? AND state IN ('waiting', 'ignored') AND kind="
        return {"name": who["name"], "is": "team" if self.is_team(who) else who["is"], "number": who["number"], "picks": self.picks(who),
                "waiting": [json.loads(body) for (body,) in self.read(f"SELECT body {waits}'idea' ORDER BY at DESC LIMIT 50", person)],
                "changes": self.read(f"SELECT COALESCE(SUM(n), 0) {waits}'changes'", person)[0][0],
                "wants": {i: self._wants_of(person, i) for (i,) in self.read("SELECT idea FROM wants WHERE person=?", person)}}

    # --- the team -------------------------------------------------------------------------

    def waiting(self):
        """What waits, the people that are here for longer first; then the ideas that somebody reported. As bytes."""
        waits = "FROM sent WHERE state='waiting'"
        rows = self._some(f"SELECT id, size {waits} ORDER BY was='new', at LIMIT ?", SHOWN)
        told = self.read("SELECT r.idea, COALESCE(k.name, json_extract(s.body, '$.name')), COALESCE(k.country, json_extract(s.body, '$.country')), r.why FROM reports r "
                         "LEFT JOIN known k ON k.id=r.idea LEFT JOIN sent s ON s.id=r.idea AND s.kind='idea' WHERE COALESCE(k.id, s.id) IS NOT NULL AND r.idea NOT IN (SELECT idea FROM gone) AND r.person NOT IN (SELECT person FROM ignored) ORDER BY r.at LIMIT ?", SHOWN * WHYS)
        reported = {}
        for i, name, country, why in told:
            if len(reported) == SHOWN and i not in reported:
                continue
            reported.setdefault(i, {"id": i, "name": name, "country": country, "times": 0, "why": []})
            reported[i]["times"] += 1
            reported[i]["why"] += [why] if why and len(reported[i]["why"]) < WHYS else []
        lines = []
        for i in rows:
            for at, kind, body, person, name, was, since, named in self.read("SELECT at, kind, CAST(body AS BLOB), person, name, was, since, named FROM sent WHERE id=? AND state='waiting'", i):
                lines.append(_with({"id": i, "at": int(at), "person": person, "name": name, "is": was, "since": since, "named": bool(named)}, kind, body))
        refused = [{"id": i, "from": name, "idea": idea, "changes": n} for i, name, idea, n in self.read(
            "SELECT id, name, CASE kind WHEN 'idea' THEN json_extract(body, '$.name') END, n FROM sent WHERE state='refused' ORDER BY answered LIMIT ?", SHOWN)]
        return _with({"left": self.read(f"SELECT COUNT(*) {waits}")[0][0] - len(rows), "reported": list(reported.values()), "refused": refused,
                      "ignored": [{"person": p, "name": n} for p, n in self.read("SELECT person, name FROM ignored ORDER BY name")]}, "rows", _list(lines))

    def _some(self, sql, *values):
        """The first ids of a question for (id, size) that LIST bytes hold, at least one."""
        out, room = [], LIST
        for i, size in self.read(sql, *values):
            if out and size > room:
                break
            out.append(i)
            room -= size
        return out

    def _away(self, db, idea):
        """An idea that was on the site goes, here at once and in the archive with the next sync."""
        db.execute("UPDATE sent SET state='no', answered=? WHERE id=? AND state='yes'", (self.now(), idea))
        db.execute("INSERT OR IGNORE INTO gone VALUES (?, ?)", (idea, self.now()))

    def answer(self, who, asked):
        """`yes` true or false for something that waits, `idea` its text as the team wants it; for an idea that
        was reported: true keeps it, false takes it away; null takes the last answer back."""
        i, yes = asked.get("id"), asked.get("yes", 0)
        if not isinstance(i, str) or not (yes is None or isinstance(yes, bool)):
            raise No(422, "Yes or no?")
        with self.write() as db:
            self._tidy(db)
            if yes is None:
                return self._back(db, who, i)
            if not yes and db.execute("UPDATE sent SET state='no', by=?, answered=? WHERE id=? AND state='refused'", (who["name"], self.now(), i)).rowcount:
                return {}
            row = db.execute("SELECT kind, body FROM sent WHERE id=? AND state='waiting'", (i,)).fetchone()
            if not row:
                self._there(db, asked)
                if yes:
                    db.execute("DELETE FROM reports WHERE idea=?", (i,))
                else:
                    self._away(db, i)
                return {}
            if not yes:
                db.execute("UPDATE sent SET state='no', by=?, answered=? WHERE id=?", (who["name"], self.now(), i))          # nobody is told
                return {}
            body = row[1]
            if row[0] == "idea" and "idea" in asked:
                try:
                    body = json.dumps(suggestions.idea(asked["idea"]), ensure_ascii=False)
                except Broken as e:
                    raise No(422, f"This can not be taken: {e}.")
            db.execute("UPDATE sent SET state='yes', by=?, answered=?, body=?, voice=? WHERE id=?", (who["name"], self.now(), body, self.person(who["number"]), i))
        return {}

    def _back(self, db, who, i):
        if db.execute("DELETE FROM gone WHERE idea=?", (i,)).rowcount:           # it was on the site
            db.execute("UPDATE sent SET state='yes', by=?, answered=? WHERE id=? AND state='no'", (who["name"], self.now(), i))
            self._there(db, {"id": i})
        elif not db.execute("UPDATE sent SET state='waiting', by=NULL, answered=NULL WHERE id=? AND (state='no' OR state='yes' AND by!='')", (i,)).rowcount:
            raise No(404, "It is in the archive already, or a day has passed.")
        return {}

    def ignore(self, asked):
        """Nothing of a person is shown any more, and what the site took from them goes; their presses and reports stay and
        count for nobody. `on` false takes that back for what they send from then on."""
        person, on = asked.get("person"), asked.get("on")
        if not isinstance(person, str) or not isinstance(on, bool):
            raise No(422, "Whom?")
        with self.write() as db:
            if not on:
                db.execute("DELETE FROM ignored WHERE person=?", (person,))
                return {}
            name = db.execute("SELECT name FROM sent WHERE person=? ORDER BY at DESC", (person,)).fetchone()
            name = name or db.execute("SELECT name FROM feedback WHERE person=?", (person,)).fetchone()
            if not name:
                raise No(404, "Nothing of this person is here.")
            db.execute("DELETE FROM feedback WHERE person=?", (person,))
            db.execute("INSERT OR IGNORE INTO ignored VALUES (?, ?)", (person, name[0]))
            db.execute("UPDATE sent SET state='ignored' WHERE person=? AND (state='waiting' OR state='yes' AND kind='changes')", (person,))
            db.execute("UPDATE sent SET body='' WHERE person=? AND state='ignored' AND kind='changes'", (person,))
            db.execute("UPDATE sent SET state='no', answered=? WHERE person=? AND state='refused'", (self.now(), person))
            for (i,) in db.execute("SELECT id FROM sent WHERE person=? AND state='yes'", (person,)).fetchall():
                self._away(db, i)
        return {}

    # --- the owner's computer -------------------------------------------------------------

    def sync(self, asked):
        """{"team": [[number, name]], "ideas": [[id, country, name]] of the archive, "countries": [codes that take
        ideas], "feedback": whether the site has the button, "got": [ids that the archive has taken or does not show], "back": [ids that were taken away and stay after all],
        "refused": [ids of what it can not read: the team sees them, and they are not sent again], "pickers": [numbers of who may pick],
        "picked": [[id, what the archive says to an idea for the site]], "took": [[id, pick] that it has taken]}
        -> {"ideas": [...], "changes": [...], "wants": {}, "gone": [ids], "waiting": n, "more": whether something with a
        yes did not fit; it comes when `got` has named what did, "picks": [[id, pick, name]] that are new, "kinds": [the kinds of changes
        that this program can read]}. As bytes."""
        try:
            team = [(n, one_line(name)) for n, name in asked["team"] if NUMBER.fullmatch(n)]
            known = [(i, c, one_line(name, 80)) for i, c, name in asked["ideas"] if ID.fullmatch(i) and COUNTRY.fullmatch(c)]
            countries, got = [(c,) for c in asked["countries"] if COUNTRY.fullmatch(c)], [(i,) for i in asked["got"] if ID.fullmatch(i)]
            back, refused = ([(i,) for i in asked[k] if ID.fullmatch(i)] for k in ("back", "refused"))
            pickers = [(n,) for n in asked.get("pickers", ()) if NUMBER.fullmatch(n)]          # a computer from before says nothing of them
            picked, took = ([(i, p) for i, p in asked.get(k, ()) if ID.fullmatch(i) and p in (*suggestions.PICKS, "")] for k in ("picked", "took"))
        except (KeyError, ValueError, TypeError):
            raise No(422, "This is no sync of this version.")
        now = self.now()
        with self.write() as db:
            for table, rows, values in (("team", team, "?, ?"), ("known", known, "?, ?, ?"), ("countries", countries, "?"), ("pickers", pickers, "?")):
                db.execute(f"DELETE FROM {table}")
                db.executemany(f"INSERT OR REPLACE INTO {table} VALUES ({values})", rows)
            self.feedback.switch(db, asked.get("feedback") is True)
            db.executemany("DELETE FROM sent WHERE id=? AND state='yes'", got)
            db.executemany("DELETE FROM gone WHERE idea=?", back)
            db.executemany("UPDATE sent SET state='refused' WHERE id=? AND state='yes' AND by!=''", refused)
            db.execute("DELETE FROM gone WHERE at<?", (now - FORGOTTEN,))          # not at once: the pages show it until the next upload
            # an idea that the archive had and has no more was taken away there
            db.execute("DELETE FROM sent WHERE state='yes' AND by='' AND id NOT IN (SELECT id FROM known)")
            db.execute("UPDATE sent SET state='yes', by='' WHERE state IN ('yes', 'waiting') AND id IN (SELECT id FROM known)")
            self._tidy(db)
            # What was taken is the archive's from then on: an answer that the desk took back does not come again.
            db.executemany("UPDATE picks SET taken=1 WHERE idea=? AND pick=?", took)
            db.execute("DELETE FROM picks WHERE taken=1")
            db.executemany("INSERT OR IGNORE INTO picks VALUES (?, ?, '', 1)", picked)
            for table in ("wants", "reports", "picks"):
                db.execute(f"DELETE FROM {table} WHERE idea NOT IN (SELECT id FROM known) AND idea NOT IN (SELECT id FROM sent WHERE state='yes')")
            db.execute("UPDATE sent SET person=NULL, since=NULL, voice=NULL WHERE state IN ('yes', 'refused') AND answered<?", (now - NAMES,))
            db.execute("DELETE FROM sent WHERE state IN ('waiting', 'ignored', 'refused') AND at<?", (now - FORGOTTEN,))
            self.feedback.tidy(db, now - FORGOTTEN)
            said, found = "FROM sent WHERE state='yes' AND by!=''", {"idea": [], "changes": []}
            rows, voices = self._some(f"SELECT id, size {said} ORDER BY answered, rowid"), {self.person(n): n for n, _ in team}
            for i in rows:
                kind, body, name, named, at, voice = db.execute("SELECT kind, CAST(CASE kind WHEN 'idea' THEN body ELSE json_extract(body, '$.changes') END AS BLOB), name, named, answered, voice FROM sent WHERE id=?", (i,)).fetchone()
                found[kind].append(_with({"id": i, "by": name if named else ""}, "idea", body) if kind == "idea"
                                   else _with({"id": i, "from": name, "day": datetime.fromtimestamp(at, timezone.utc).date().isoformat(), "team": voices.get(voice, "")}, "changes", body))
            rest = {"wants": self._wants(), "feedback": self.feedback.waits(db), "gone": [i for (i,) in db.execute("SELECT idea FROM gone")],
                    "waiting": db.execute("SELECT COUNT(*) FROM sent WHERE state='waiting'").fetchone()[0], "more": db.execute(f"SELECT COUNT(*) {said}").fetchone()[0] > len(rows),
                    "picks": db.execute("SELECT idea, pick, name FROM picks WHERE taken=0 ORDER BY rowid").fetchall(), "kinds": sorted(suggestions.KIND)}
            return _with(rest, "ideas", _list(found["idea"]), "changes", _list(found["changes"]))


def _with(what, *more):
    """An object as bytes; `more` are names, each with a value that is JSON already."""
    parts = [json.dumps(what, ensure_ascii=False).encode("utf-8", "replace")[:-1]]
    for name, value in zip(more[::2], more[1::2]):
        parts += [b", " if len(parts) > 1 or what else b"", json.dumps(name).encode(), b": ", value]
    return b"".join([*parts, b"}"])


def _list(rows):
    return b"[" + b", ".join(rows) + b"]"


def _salt(path):
    """The secret for the marks of people, made at the first start and readable for this program alone."""
    with contextlib.suppress(FileExistsError), open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        f.write(secrets.token_hex(32))
    said = path.read_text(encoding="utf-8")
    if not re.fullmatch(r"[0-9a-f]{64}", said):
        raise SystemExit(f"receive: {path} was cut off. Move it away: a new one is made, and nobody is known by their old mark")
    return bytes.fromhex(said)


class Straight(urllib.request.HTTPRedirectHandler):
    """Discord's answers are where they are asked; nothing sends the application's secret elsewhere."""

    def redirect_request(self, *_):
        return None


class Answer(BaseHTTPRequestHandler):
    timeout = PATIENCE
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "receive", ""

    def log_message(self, *args):
        """Nothing: nginx has a log, and what stands after "?" here is a code."""

    def cookie(self, name):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return v
        return None

    def say(self, status, what, headers=(), keep="no-store"):
        body = b"" if status == 304 else what if isinstance(what, bytes) else json.dumps(what, ensure_ascii=False).encode("utf-8", "replace")
        self.send_response(status)
        for k, v in (*(("Content-Type", "application/json"), ("Content-Length", str(len(body))))[:0 if status == 304 else 2], ("Cache-Control", keep), ("Referrer-Policy", "no-referrer"),
                     ("X-Content-Type-Options", "nosniff"), ("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"), ("Connection", "close"), *headers):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def send_error(self, code, *_):
        """What the server itself refuses, in the same form as all else."""
        self.say(code, {"error": "This can not be read."})

    def set(self, name, value, seconds):
        return "Set-Cookie", f"__Host-{name}={value}; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age={seconds}"

    def who(self, team=False):
        who = self.server.signed("person", self.cookie("__Host-me"))
        if not who:
            raise No(401, "Log in first.")
        if team and not self.server.is_team(who):
            raise No(403, "Only the team sees this.")
        return who

    def body(self, most):
        """What was sent, as bytes: with a length and not too long."""
        if self.headers.get("Transfer-Encoding") or not re.fullmatch(r"\d{1,9}", self.headers.get("Content-Length", "")):
            raise No(411, "It has no length.")
        n = int(self.headers["Content-Length"])
        if n > most:
            raise No(413, "It is too large.")
        end, got = time.monotonic() + PATIENCE, b""
        while len(got) < n:
            part = self.rfile.read1(min(65536, n - len(got)))
            if not part or time.monotonic() > end:
                raise No(408, "It was cut off.")
            got += part
        return got

    def object(self, got):
        try:
            found = json.loads(got)
        except (ValueError, RecursionError):
            raise No(422, "This is no JSON.")
        if not isinstance(found, dict):
            raise No(422, "This is no JSON.")
        return found

    def work(self, do):
        try:
            try:
                do()
            except No as e:
                self.say(e.status, {"error": str(e)})
            except (ArithmeticError, LookupError, TypeError, ValueError, AttributeError, sqlite3.Error):
                self.server.handle_error(None, None)
                self.say(500, {"error": "Something went wrong here. Try again later."})
        except OSError:                                   # silent too long, or gone before the answer
            self.close_connection = True

    @contextlib.contextmanager
    def turn(self, of=None):
        """One of AT_ONCE. Taken only after everything has arrived, so that a slow sender holds nobody up."""
        of = of or self.server.busy
        if not of.acquire(timeout=2):
            raise No(503, "Too many at once. Try again.")
        try:
            yield
        finally:
            of.release()

    def do_GET(self):
        self.work(self.get)

    def do_POST(self):
        self.work(self.post)

    def get(self):
        s = self.server
        try:
            at = urlsplit(self.path)
            q = {k: v[0] for k, v in parse_qs(at.query, max_num_fields=20).items()}
        except ValueError:
            raise No(400, "This can not be read.")
        if at.path == "/back":
            with self.turn(s.logins):
                return self.back(q)
        with self.turn():
            if at.path == "/ideas":
                said = s.ideas()                    # each visitor asks at each page: mostly nothing is new
                mark = f'"{hashlib.sha256(said).hexdigest()[:20]}"'
                if self.headers.get("If-None-Match", "").removeprefix("W/") == mark:
                    return self.say(304, None, [("ETag", mark)], keep="no-cache")
                return self.say(200, said, [("ETag", mark)], keep="no-cache")
            if at.path == "/me":
                who = s.signed("person", self.cookie("__Host-me"))
                return self.say(200, s.me(who) if who else {})               # nobody: no error, each visitor is asked
            if at.path == "/waiting":
                self.who(team=True)
                return self.say(200, s.waiting())
            if at.path == "/read":
                self.who(team=True)
                return self.say(200, s.feedback.list())
            if at.path == "/proof":
                return self.say(200, s.feedback.proof())
            if at.path == "/in":
                if not s.conf["client"]:
                    raise No(404, "This site has no login.")
                state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
                going = {"state": state, "verifier": verifier, "to": to if PAGE.fullmatch(to := q.get("to", "")) else "index.html"}
                ask = urlencode({"response_type": "code", "client_id": s.conf["client"], "scope": "identify guilds.members.read", "state": state, "redirect_uri": f"{s.site}send/back",
                                 "code_challenge": b64(hashlib.sha256(verifier.encode()).digest()), "code_challenge_method": "S256", "prompt": "none"})
                return self.say(302, {}, [("Location", f"{s.discord}/oauth2/authorize?{ask}"), self.set("going", s.sign("login", going, LOGIN), LOGIN)])
        raise No(404, "There is nothing here.")

    def back(self, q):
        """A person reads this answer in the browser, so each way ends on a page of the site."""
        s, going = self.server, self.server.signed("login", self.cookie("__Host-going"))
        try:
            if not going or not hmac.compare_digest(going["state"].encode(), q.get("state", "").encode()):
                raise No(400, "This login did not begin in this browser. Begin again.")
            if "code" not in q:
                raise No(400, "You did not log in.")
            who = s.came_back(q["code"], going["verifier"])
        except No as e:
            to = going["to"] if going else "index.html"
            why = {400: "again", 403: "server"}.get(e.status, "discord")
            return self.say(302, {}, [("Location", f"{s.site}{to}{'&' if '?' in to else '?'}login={why}"), self.set("going", "", 0)])
        return self.say(302, {}, [("Location", s.site + going["to"]), self.set("me", s.sign("person", who, SESSION), SESSION), self.set("going", "", 0)])

    def post(self):
        s = self.server
        if self.path == "/sync":                 # its own header: a site behind a password has another use for "Authorization"
            key = hashlib.sha256(self.headers.get("X-Key", "").encode("utf-8", "replace")).hexdigest()
            if not hmac.compare_digest(key, s.conf["key"]):
                raise No(401, "This is not the key.")
            asked = self.body(SYNC)
            with self.turn():
                asked = self.object(asked)
                return self.say(200, s.feedback.desk(asked["heard"]) if "heard" in asked else s.sync(asked))
        if self.headers.get("Origin") != s.origin:
            raise No(403, "This did not come from the site.")
        if self.path == "/feedback":             # the one press that needs no login
            who, asked = s.signed("person", self.cookie("__Host-me")), self.body(BODY)
            with self.turn():
                return self.say(200, s.feedback.send(who, asked, self.headers.get("X-Proof", "")))
        do = {"/send": (s.send, False), "/want": (s.want, False), "/pick": (s.pick, False), "/report": (s.report, False), "/answer": (s.answer, True), "/ignore": (lambda _, x: s.ignore(x), True), "/read": (s.feedback.put_away, True),
              "/out": (None, False)}.get(self.path)
        if not do:
            raise No(404, "There is nothing here.")
        if self.path == "/out":
            return self.say(200, {}, [self.set("me", "", 0)])
        who, asked = self.who(team=do[1]), self.body(suggestions.MAX_BYTES + SMALL if self.path == "/send" else SMALL)
        with self.turn(s.large if len(asked) > SMALL else s.busy):          # read only now: 32 of the largest at once would need more than there is
            return self.say(200, do[0](who, self.object(asked)))


def settings(path):
    """The settings file; SystemExit says what is wrong with it."""
    try:
        raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SystemExit(f"receive: {path}: {e}")
    site, key = raw.get("site", ""), raw.get("key", "")
    if not isinstance(site, str) or not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?/([A-Za-z0-9._-]+/)*", site):
        raise SystemExit(f"receive: {path}: site is the address of the site; it begins with https:// and ends with /")
    if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
        raise SystemExit(f"receive: {path}: key is the line that `vodlore receive setup` wrote")
    login = bool(raw.get("client") or raw.get("server"))          # both empty: feedback alone, and nobody logs in
    for k in ("client", "server"):
        if login and (not isinstance(raw.get(k), str) or not NUMBER.fullmatch(raw[k])):
            raise SystemExit(f"receive: {path}: {k} is a number of Discord in quotes, 15 to 20 digits")
    secret = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "discord-secret" if "CREDENTIALS_DIRECTORY" in os.environ else Path(path).with_name("discord-secret")
    try:
        said = secret.read_text(encoding="utf-8").strip() if login else NONE
    except (OSError, ValueError) as e:
        raise SystemExit(f"receive: the secret of the Discord application is missing: {e}")
    if login and said == NONE:                      # what the unit gives when there is no such file
        raise SystemExit("receive: the secret of the Discord application is missing: write it into discord-secret beside the settings")
    if login and not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", said):
        raise SystemExit(f"receive: {secret} does not hold the secret of a Discord application")
    port = raw.get("port", 8437)
    if not isinstance(port, int) or not 1024 <= port <= 65535:
        raise SystemExit(f"receive: {path}: port is a number from 1024 to 65535")
    return {"site": site, "key": key, "client": raw["client"] if login else "", "server": raw["server"] if login else "", "secret": said, "port": port,
            "data": os.environ.get("STATE_DIRECTORY") or raw.get("data") or str(Path(path).parent / "data")}


def main():
    if len(sys.argv) != 2:
        raise SystemExit("receive: python3 receive.pyz receive.toml")
    os.umask(0o077)
    s = Receiver(settings(sys.argv[1]))
    print(f"receive: ready on 127.0.0.1:{s.server_port} for {s.site}" + ("" if s.conf["client"] else ", for feedback alone: client and server are empty"), flush=True)
    with contextlib.suppress(KeyboardInterrupt):
        s.serve_forever()
