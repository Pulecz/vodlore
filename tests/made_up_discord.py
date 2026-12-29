"""A made-up Discord for the tests of receive.py: the addresses that a login needs, as strict as its own pages
say they are (topics/oauth2, resources/user): a code works once, for one address, with the proof that belongs to
its challenge. The browser says in a header who sits at it, or it is Ben; `mood` makes it slow, broken, endless or odd."""

import base64
import hashlib
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

CLIENT, SECRET, SERVER = "100000000000000001", "made-up-secret-of-an-application", "200000000000000002"


def number(day):
    """The number of an account that was made on this day: its first bits are the time."""
    return str(int((time.mktime(time.strptime(day, "%Y-%m-%d")) * 1000 - 1420070400000)) << 22)


def member(day, joined, name, **more):
    return {"id": number(day), "joined_at": f"{joined}T10:00:00.000000+00:00", "name": name, "pending": False} | more


def day(ago):
    return time.strftime("%Y-%m-%d", time.localtime(time.time() - ago * 86400))


PEOPLE = {
    "Ana": member("2017-02-01", "2020-05-01", "Ana"), "Ben": member("2018-03-01", "2024-06-01", "Ben"), "Bob": member("2018-03-02", "2024-06-01", "Bob"),
    "new here": member("2018-04-01", day(0), "Cleo"), "new account": member(day(5), "2026-01-01", "Dan"),
    "not through the rules": member("2018-05-01", "2024-01-01", "Eve", pending=True), "not here": {"id": number("2019-01-01"), "name": "Finn", "joined_at": None},
    "odd name": member("2018-06-01", "2024-01-01", "<b>Gus</b>\u202e\u0007\n" + "x" * 500)}


class Discord(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        self.codes, self.tokens, self.mood, self.asked, self.agents, self.go = {}, {}, "", [], set(), threading.Event()
        super().__init__(("127.0.0.1", 0), Page)
        self.url = f"http://127.0.0.1:{self.server_port}"
        threading.Thread(target=self.serve_forever, args=(0.02,), daemon=True).start()

    def handle_error(self, *_):
        pass


class Page(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def say(self, status, what, headers=()):
        body = json.dumps(what).encode()
        self.send_response(status)
        for k, v in (("Content-Type", "application/json"), ("Content-Length", str(len(body))), *headers):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def moody(self):
        mood = self.server.mood
        if mood == "slow":
            self.server.go.wait(30)
        elif mood == "elsewhere":
            self.say(302, {}, [("Location", self.server.url + "/oauth2/authorize?thief")])
        elif mood in ("down", "too many"):
            self.say({"down": 503, "too many": 429}[mood], {})
        elif mood == "odd":
            self.say(200, ["what", 1])
        elif mood == "endless":
            self.send_response(200)
            self.end_headers()
            try:
                while True:
                    self.wfile.write(b" " * 65536)
            except OSError:
                pass
        return bool(mood)

    def do_GET(self):
        d, at = self.server, urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(at.query).items()}
        d.asked.append(at.path)
        if at.path == "/oauth2/authorize":
            if q.get("client_id") != CLIENT or q.get("response_type") != "code" or q.get("code_challenge_method") != "S256":
                return self.say(400, {"error": "invalid_request"})
            code = secrets.token_urlsafe(16)
            d.codes[code] = (q.get("as", self.headers.get("X-Who", "Ben")), q["redirect_uri"], q["code_challenge"], q["scope"])
            return self.say(302, {}, [("Location", f"{q['redirect_uri']}?{urlencode({'code': code, 'state': q.get('state', '')})}")])
        d.agents.add(self.headers.get("User-Agent"))
        if self.moody():
            return None
        who = d.tokens.get(self.headers.get("Authorization", "").removeprefix("Bearer "))
        if not who or "guilds.members.read" not in who[1]:
            return self.say(401, {"message": "401: Unauthorized"})
        p = PEOPLE[who[0]]
        if at.path != f"/api/users/@me/guilds/{SERVER}/member" or p["joined_at"] is None:
            return self.say(404, {"message": "Unknown Guild", "code": 10004})
        return self.say(200, {"user": {"id": p["id"], "username": p["name"].lower()[:32], "global_name": p["name"]}, "nick": None, "avatar": None,
                              "roles": [], "joined_at": p["joined_at"], "pending": p["pending"], "flags": 0})

    def do_POST(self):
        d, q = self.server, {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
        d.asked.append(self.path)
        if self.moody():
            return None
        if self.headers.get("Authorization") != "Basic " + base64.b64encode(f"{CLIENT}:{SECRET}".encode()).decode():
            return self.say(401, {"error": "invalid_client"})
        if self.path == "/api/oauth2/token/revoke":
            d.tokens.pop(q["token"], None)
            return self.say(200, {})
        who, address, challenge, scope = d.codes.pop(q.get("code"), (None,) * 4)
        proof = base64.urlsafe_b64encode(hashlib.sha256(q.get("code_verifier", "").encode()).digest()).rstrip(b"=").decode()
        if not who or q.get("redirect_uri") != address or proof != challenge:
            return self.say(400, {"error": "invalid_grant"})
        token = secrets.token_urlsafe(24)
        d.tokens[token] = (who, scope)
        return self.say(200, {"access_token": token, "token_type": "Bearer", "expires_in": 604800, "refresh_token": secrets.token_urlsafe(24), "scope": scope})

