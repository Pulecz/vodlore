"""receive.py - the program on the server that takes what people send (T-118, D-161, D-165 to D-167, DESIGN
section 27). Python alone: with suggestions.py and diary.py it goes into one file, `receive.pyz`, and nothing
is installed there.

    python3 receive.pyz receive.toml        behind nginx, which hands it what is asked below <site>send/

It knows nothing of the archive. The computer of the owner asks it (`sync`, with a key); it never asks back.
Who only logs in leaves nothing here: who they are stands in a signed cookie of their own browser, for an hour.

    GET  /in?to=PAGE   to Discord             GET  /ideas    what the team said yes to, and how many want each
    GET  /back         from Discord           GET  /me       who I am here, and what of mine waits
    POST /send         an idea or changes     POST /want     I want to see this
    POST /report       tell the team          POST /out      log out
    GET  /waiting      the team's list        POST /answer   yes, or no
    POST /ignore       a person, for good     POST /sync     the owner's computer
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
from .diary import Broken

DISCORD = "https://discord.com"
HOUR, DAY = 3600, 86400
SESSION, LOGIN = HOUR, 600                 # seconds that a cookie counts
NEW_HERE, NEW_ACCOUNT = 7 * DAY, 30 * DAY
A_DAY = {"send": {"team": 200, "member": 20, "new": 3}, "want": {"team": 200, "member": 100, "new": 30},
         "report": {"team": 50, "member": 10, "new": 3}}
WAITS, WAITS_NEW = 2000, 300               # things that wait, all together; and those of new people
SHOWN = 100                                # of them on one page of the team
NAMES, FORGOTTEN = 90 * DAY, 180 * DAY     # who sent it is known so long after a yes; what nobody answers goes
ANSWER, WAIT = 64 * 1024, 5                # bytes and seconds that Discord gets
SMALL, SYNC = 4096, 8 * 1024 * 1024        # bytes of a press; of what the owner's computer says
AT_ONCE, LOGINS, PATIENCE = 32, 8, 10      # requests worked at the same time, and logins; seconds for a silent connection
PAGE = re.compile(r"[a-z-]{1,40}\.html(\?[A-Za-z0-9=&%._-]{0,200})?")
ID, NUMBER, COUNTRY = re.compile(r"[0-9a-f]{12}"), re.compile(r"\d{15,20}"), re.compile(r"[A-Z]{2}")
TABLES = """
CREATE TABLE IF NOT EXISTS sent (id TEXT PRIMARY KEY, at REAL, kind TEXT, body TEXT, person TEXT, name TEXT, was TEXT, since TEXT,
    state TEXT, by TEXT, answered REAL);
CREATE TABLE IF NOT EXISTS known (id TEXT PRIMARY KEY, country TEXT, name TEXT);
CREATE TABLE IF NOT EXISTS wants (idea TEXT, person TEXT, PRIMARY KEY (idea, person));
CREATE TABLE IF NOT EXISTS reports (idea TEXT, person TEXT, why TEXT, at REAL, PRIMARY KEY (idea, person));
CREATE TABLE IF NOT EXISTS pressed (person TEXT, what TEXT, at REAL);
CREATE TABLE IF NOT EXISTS team (number TEXT PRIMARY KEY, name TEXT);
CREATE TABLE IF NOT EXISTS ignored (person TEXT PRIMARY KEY, name TEXT);
CREATE TABLE IF NOT EXISTS gone (idea TEXT PRIMARY KEY, at REAL);
CREATE TABLE IF NOT EXISTS countries (code TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS kept (key TEXT PRIMARY KEY, value TEXT);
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
    text = "".join(c for c in str(text)[:10 * most] if c.isprintable())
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
        home = Path(conf["data"])
        home.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(home / "receive.db", check_same_thread=False, isolation_level=None)
        self.db.executescript("PRAGMA journal_mode=WAL; PRAGMA secure_delete=ON; " + TABLES)
        self.db.execute("INSERT OR IGNORE INTO kept VALUES ('salt', ?)", (secrets.token_hex(32),))
        self.salt = bytes.fromhex(self.db.execute("SELECT value FROM kept WHERE key='salt'").fetchone()[0])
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
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            self.db.execute("COMMIT")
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
        """What stands for somebody in the database: nobody can get the Discord number back from it alone."""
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
            if not isinstance(asked, dict) or len(asked) != 1 or not asked.keys() <= {"idea", "file"}:
                raise Broken("it is neither an idea nor a file of changes")
            kind, body = ("idea", suggestions.idea(asked["idea"])) if "idea" in asked else ("changes", suggestions.parse(asked["file"] if isinstance(asked["file"], str) else ""))
        except Broken as e:
            raise No(422, f"This can not be taken: {e}.")
        with self.write() as db:
            if kind == "idea" and not db.execute("SELECT 1 FROM countries WHERE code=?", (body["country"],)).fetchone():
                raise No(422, "This country takes no ideas.")
            self.count(db, who, "send")
            ignored = db.execute("SELECT 1 FROM ignored WHERE person=?", (self.person(who["number"]),)).fetchone()
            waits = dict(db.execute("SELECT was='new', COUNT(*) FROM sent WHERE state='waiting' GROUP BY 1"))
            if not self.is_team(who) and sum(waits.values()) >= WAITS or who["is"] == "new" and waits.get(1, 0) >= WAITS_NEW:
                raise No(503, "Too much waits already. Try again in a few days.")
            team = self.is_team(who)
            db.execute("INSERT INTO sent VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (secrets.token_hex(6), self.now(), kind, json.dumps(body, ensure_ascii=False), self.person(who["number"]), who["name"], who["is"], who["since"],
                        "yes" if team else "ignored" if ignored else "waiting",          # who is ignored gets the same answer
                        who["name"] if team else None, self.now() if team else None))
        return {"sent": 1 if kind == "idea" else len(body["changes"])}

    def _there(self, db, asked):
        """The id of an idea that the page shows."""
        i = asked.get("id")
        if not isinstance(i, str) or not (db.execute("SELECT 1 FROM known WHERE id=? AND id NOT IN (SELECT idea FROM gone)", (i,)).fetchone()
                                          or db.execute("SELECT 1 FROM sent WHERE id=? AND state='yes'", (i,)).fetchone()):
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
            return {"want": db.execute("SELECT COUNT(*) FROM wants WHERE idea=?", (i,)).fetchone()[0]}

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
        """{"ideas": {country: [{id, name, what, links, by}]}, "wants": {id: how many}}"""
        with self.lock:
            if self.public is None:
                found = {}
                for i, body, name in self.db.execute("SELECT id, body, name FROM sent WHERE state='yes' AND kind='idea' ORDER BY answered"):
                    body = json.loads(body)
                    found.setdefault(body.pop("country"), []).append({"id": i} | {k: v for k, v in body.items() if v} | {"by": name})
                gone = [i for (i,) in self.db.execute("SELECT idea FROM gone")]
                self.public = json.dumps({"ideas": found, "wants": self._wants(), "gone": gone}, ensure_ascii=False).encode()
            return self.public

    def _wants(self):
        return dict(self.db.execute("SELECT idea, COUNT(*) FROM wants WHERE idea NOT IN (SELECT idea FROM gone) GROUP BY idea ORDER BY idea"))

    def me(self, who):
        person = self.person(who["number"])
        mine = self.read("SELECT kind, body FROM sent WHERE person=? AND state IN ('waiting', 'ignored') ORDER BY at DESC LIMIT 50", person)
        return {"name": who["name"], "is": "team" if self.is_team(who) else who["is"], "number": who["number"],
                "waiting": [json.loads(body) for kind, body in mine if kind == "idea"],
                "changes": sum(len(json.loads(body)["changes"]) for kind, body in mine if kind == "changes"),
                "wants": [i for (i,) in self.read("SELECT idea FROM wants WHERE person=?", person)]}

    # --- the team -------------------------------------------------------------------------

    def waiting(self):
        """What waits, the people that are here for longer first; then the ideas that somebody reported."""
        rows = self.read("SELECT id, at, kind, body, person, name, was, since FROM sent WHERE state='waiting' ORDER BY was='new', at LIMIT ?", SHOWN)
        told = self.read("SELECT r.idea, COALESCE(k.name, json_extract(s.body, '$.name')), COALESCE(k.country, json_extract(s.body, '$.country')), r.why FROM reports r "
                         "LEFT JOIN known k ON k.id=r.idea LEFT JOIN sent s ON s.id=r.idea WHERE r.idea NOT IN (SELECT idea FROM gone) ORDER BY r.at")
        reported = {}
        for i, name, country, why in told:
            reported.setdefault(i, {"id": i, "name": name, "country": country, "times": 0, "why": []})
            reported[i]["times"] += 1
            reported[i]["why"] += [why] if why else []
        return {"rows": [{"id": i, "at": int(at), kind: json.loads(body), "person": person, "name": name, "is": was, "since": since} for i, at, kind, body, person, name, was, since in rows],
                "left": self.read("SELECT COUNT(*) FROM sent WHERE state='waiting'")[0][0] - len(rows), "reported": list(reported.values()),
                "ignored": [{"person": p, "name": n} for p, n in self.read("SELECT person, name FROM ignored ORDER BY name")]}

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
            db.execute("UPDATE sent SET state='yes', by=?, answered=?, body=? WHERE id=?", (who["name"], self.now(), body, i))
        return {}

    def _back(self, db, who, i):
        if db.execute("DELETE FROM gone WHERE idea=?", (i,)).rowcount:           # it was on the site
            db.execute("UPDATE sent SET state='yes', by=?, answered=? WHERE id=? AND state='no'", (who["name"], self.now(), i))
            self._there(db, {"id": i})
        elif not db.execute("UPDATE sent SET state='waiting', by=NULL, answered=NULL WHERE id=? AND (state='no' OR state='yes' AND by!='')", (i,)).rowcount:
            raise No(404, "It is in the archive already, or a day has passed.")
        return {}

    def ignore(self, asked):
        """Nothing of a person is shown any more, and what the site took from them goes; `on` false takes that back
        for what they send from then on."""
        person, on = asked.get("person"), asked.get("on")
        if not isinstance(person, str) or not isinstance(on, bool):
            raise No(422, "Whom?")
        with self.write() as db:
            if not on:
                db.execute("DELETE FROM ignored WHERE person=?", (person,))
                return {}
            name = db.execute("SELECT name FROM sent WHERE person=? ORDER BY at DESC", (person,)).fetchone()
            if not name:
                raise No(404, "Nothing of this person is here.")
            db.execute("INSERT OR IGNORE INTO ignored VALUES (?, ?)", (person, name[0]))
            db.execute("UPDATE sent SET state='ignored' WHERE person=? AND (state='waiting' OR state='yes' AND kind='changes')", (person,))
            for (i,) in db.execute("SELECT id FROM sent WHERE person=? AND state='yes'", (person,)).fetchall():
                self._away(db, i)
            db.execute("DELETE FROM wants WHERE person=?", (person,))
            db.execute("DELETE FROM reports WHERE person=?", (person,))
        return {}

    # --- the owner's computer -------------------------------------------------------------

    def sync(self, asked):
        """{"team": [[number, name]], "ideas": [[id, country, name]] of the archive, "countries": [codes that take
        ideas], "got": [ids that the archive has taken or does not show], "back": [ids that were taken away and stay after all]}
        -> {"ideas": [...], "changes": [...], "wants": {}, "gone": [ids], "waiting": n}"""
        try:
            team = [(n, one_line(name)) for n, name in asked["team"] if NUMBER.fullmatch(n)]
            known = [(i, c, one_line(name, 80)) for i, c, name in asked["ideas"] if ID.fullmatch(i) and COUNTRY.fullmatch(c)]
            countries, got = [(c,) for c in asked["countries"] if COUNTRY.fullmatch(c)], [(i,) for i in asked["got"] if ID.fullmatch(i)]
            back = [(i,) for i in asked["back"] if ID.fullmatch(i)]
        except (KeyError, ValueError, TypeError):
            raise No(422, "This is no sync of this version.")
        now = self.now()
        with self.write() as db:
            for table, rows, values in (("team", team, "?, ?"), ("known", known, "?, ?, ?"), ("countries", countries, "?")):
                db.execute(f"DELETE FROM {table}")
                db.executemany(f"INSERT OR REPLACE INTO {table} VALUES ({values})", rows)
            db.executemany("DELETE FROM sent WHERE id=? AND state='yes'", got)
            db.executemany("DELETE FROM gone WHERE idea=?", back)
            db.execute("DELETE FROM gone WHERE at<?", (now - FORGOTTEN,))          # not at once: the pages show it until the next upload
            # an idea that the archive had and has no more was taken away there
            db.execute("DELETE FROM sent WHERE state='yes' AND by='' AND id NOT IN (SELECT id FROM known)")
            db.execute("UPDATE sent SET state='yes', by='' WHERE state IN ('yes', 'waiting') AND id IN (SELECT id FROM known)")
            self._tidy(db)
            for table in ("wants", "reports"):
                db.execute(f"DELETE FROM {table} WHERE idea NOT IN (SELECT id FROM known) AND idea NOT IN (SELECT id FROM sent WHERE state='yes')")
            db.execute("UPDATE sent SET person=NULL, since=NULL WHERE state='yes' AND answered<?", (now - NAMES,))
            db.execute("DELETE FROM sent WHERE state IN ('waiting', 'ignored') AND at<?", (now - FORGOTTEN,))
            rows = db.execute("SELECT id, kind, body, name, answered FROM sent WHERE state='yes' AND by!='' ORDER BY answered").fetchall()
            return {"ideas": [{"id": i, "by": name} | json.loads(body) for i, kind, body, name, _ in rows if kind == "idea"],
                    "changes": [{"id": i, "from": name, "day": datetime.fromtimestamp(at, timezone.utc).date().isoformat(), "changes": json.loads(body)["changes"]}
                                for i, kind, body, name, at in rows if kind == "changes"],
                    "wants": self._wants(), "gone": [i for (i,) in db.execute("SELECT idea FROM gone")],
                    "waiting": db.execute("SELECT COUNT(*) FROM sent WHERE state='waiting'").fetchone()[0]}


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
        """What was sent: with a length and not too long."""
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
            if at.path == "/in":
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
                return self.say(200, s.sync(asked))
        if self.headers.get("Origin") != s.origin:
            raise No(403, "This did not come from the site.")
        do = {"/send": (s.send, False), "/want": (s.want, False), "/report": (s.report, False), "/answer": (s.answer, True), "/ignore": (lambda _, x: s.ignore(x), True),
              "/out": (None, False)}.get(self.path)
        if not do:
            raise No(404, "There is nothing here.")
        if self.path == "/out":
            return self.say(200, {}, [self.set("me", "", 0)])
        who, asked = self.who(team=do[1]), self.body(suggestions.MAX_BYTES + SMALL if self.path == "/send" else SMALL)
        with self.turn():
            return self.say(200, do[0](who, asked))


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
    for k in ("client", "server"):
        if not isinstance(raw.get(k), str) or not NUMBER.fullmatch(raw[k]):
            raise SystemExit(f"receive: {path}: {k} is a number of Discord in quotes, 15 to 20 digits")
    secret = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "discord-secret" if "CREDENTIALS_DIRECTORY" in os.environ else Path(path).with_name("discord-secret")
    try:
        said = secret.read_text(encoding="utf-8").strip()
    except (OSError, ValueError) as e:
        raise SystemExit(f"receive: the secret of the Discord application is missing: {e}")
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", said):
        raise SystemExit(f"receive: {secret} does not hold the secret of a Discord application")
    port = raw.get("port", 8437)
    if not isinstance(port, int) or not 1024 <= port <= 65535:
        raise SystemExit(f"receive: {path}: port is a number from 1024 to 65535")
    return {"site": site, "key": key, "client": raw["client"], "server": raw["server"], "secret": said, "port": port,
            "data": os.environ.get("STATE_DIRECTORY") or raw.get("data") or str(Path(path).parent / "data")}


def main():
    if len(sys.argv) != 2:
        raise SystemExit("receive: python3 receive.pyz receive.toml")
    os.umask(0o077)
    s = Receiver(settings(sys.argv[1]))
    print(f"receive: ready on 127.0.0.1:{s.server_port} for {s.site}", flush=True)
    with contextlib.suppress(KeyboardInterrupt):
        s.serve_forever()
