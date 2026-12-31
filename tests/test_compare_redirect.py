"""compare.py asks one site and lets nobody send it to another address (journal 0199)."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from vodlore import compare


@pytest.fixture
def web(monkeypatch):
    """The site and another machine, both here. `asked`: who was asked for what."""
    asked, ways = [], {}

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append((self.server.name, self.path))
            to = ways.get(self.path)
            self.send_response(302 if to else 200)
            if to:
                self.send_header("Location", to)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"[]")

        def log_message(self, *_):
            pass

    servers = {}
    for name in ("site", "other"):
        servers[name] = ThreadingHTTPServer(("127.0.0.1", 0), Page)
        servers[name].name = name
        threading.Thread(target=servers[name].serve_forever, daemon=True).start()
    at = {name: f"http://127.0.0.1:{s.server_port}" for name, s in servers.items()}
    monkeypatch.setattr(compare, "HOME", at["site"])
    ways |= {"/away": f"{at['other']}/secret", "/moved": f"{at['site']}/list", "/twice": f"{at['site']}/away"}
    yield at["site"], asked
    for s in servers.values():
        s.shutdown()
        s.server_close()


def test_another_address_of_the_site_is_followed(web):
    site, asked = web
    assert compare._get(f"{site}/moved") == b"[]" and asked == [("site", "/moved"), ("site", "/list")]


@pytest.mark.parametrize("path", ["/away", "/twice"])
def test_another_machine_is_never_asked(web, path):
    site, asked = web
    with pytest.raises(SystemExit, match="leads to another site"):
        compare._get(site + path)
    assert asked[-1] == ("site", "/away") and not [x for x in asked if x[0] == "other"], "not even the request goes out"
