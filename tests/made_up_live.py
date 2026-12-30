"""A made-up Twitch and Kick for the tests of live.py: the login of an application and the one question that it asks,
with the answers that their own pages describe. `mood` makes it slow, broken, endless or odd."""

import json
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

NAME, CLIENT, SECRETS = "mara", "made-up-client", {"twitch": "made-up-secret-of-twitch", "kick": "made-up-secret-of-kick"}


def text(at):
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Both(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        self.since, self.mood, self.tokens, self.asked, self.lasts, self.go = {}, "", {}, [], 3600, threading.Event()
        super().__init__(("127.0.0.1", 0), Page)
        self.url = f"http://127.0.0.1:{self.server_port}"
        threading.Thread(target=self.serve_forever, args=(0.02,), daemon=True).start()

    def handle_error(self, *_):
        pass


class Page(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def say(self, status, what, headers=()):
        body = what if isinstance(what, bytes) else json.dumps(what).encode()
        self.send_response(status)
        for k, v in (("Content-Type", "application/json"), ("Content-Length", str(len(body))), *headers):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def moody(self):
        d, mood = self.server, self.server.mood
        if mood == "slow":
            self.send_response(200)
            self.end_headers()
            while not d.go.wait(0.05):               # a byte now and then: the time of one read never ends
                self.wfile.write(b" ")
                self.wfile.flush()
        elif mood == "elsewhere":
            self.say(302, {}, [("Location", d.url + "/thief")])
        elif mood == "too many":
            self.say(429, {}, [("Ratelimit-Reset", str(int(time.time()) + 400))])
        elif mood == "endless":
            self.send_response(200)
            self.end_headers()
            while True:
                self.wfile.write(b" " * 65536)
        elif mood:
            self.say(*{"down": (503, {}), "a list": (200, ["what"]), "no JSON": (200, b"<html>"), "deep": (200, b"[" * 60000), "no data": (200, {"data": "x"}), "odd data": (200, {"data": [1]})}[mood])
        return bool(mood)

    def do_POST(self):
        d, key = self.server, self.path.split("/")[1]
        q = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
        d.asked.append(self.path)
        if d.mood != "after the login" and self.moody():
            return None
        if q != {"client_id": CLIENT, "client_secret": SECRETS[key], "grant_type": "client_credentials"}:
            return self.say(403, {"message": "invalid client secret"})
        token = f"token-{len(d.asked)}"
        d.tokens[token] = key
        return self.say(200, {"access_token": token, "token_type": "bearer", "expires_in": d.lasts if key == "twitch" else str(d.lasts)})

    def do_GET(self):
        d, at = self.server, urlsplit(self.path)
        d.asked.append(at.path)
        key, q = at.path.split("/")[1], {k: v[0] for k, v in parse_qs(at.query).items()}
        if self.moody():
            return None
        if d.tokens.get(self.headers.get("Authorization", "").removeprefix("Bearer ")) != key or key == "twitch" and self.headers.get("Client-Id") != CLIENT:
            return self.say(401, {"message": "Invalid OAuth token"})
        since = d.since.get(key)
        if key == "twitch":
            assert q == {"user_login": NAME}
            return self.say(200, {"data": [{"user_login": NAME, "user_name": "Mara", "type": "live", "title": "at the Harbour Inn", "started_at": text(since)}] if since else [], "pagination": {}})
        assert q == {"slug": NAME}
        return self.say(200, {"data": [{"slug": NAME, "stream_title": "at the Harbour Inn", "stream": {"is_live": bool(since), "start_time": text(since) if since else "0001-01-01T00:00:00Z"}}], "message": "OK"})
