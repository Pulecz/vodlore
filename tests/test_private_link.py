"""T-091: the site as the streamer's team gets it: in a folder of a server that has other sites
too, behind a password, with strict headers. Every page has to work there and to ask nobody else."""

import base64
import functools
import http.server
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from tests.test_browser import LEAP_DAY, TIMEOUT_MS, browser, told_site, trip_site  # noqa: F401  (fixtures)
from tests.test_every_page import PAGES, quiet
from vodlore import serve

pytestmark = pytest.mark.browser
# What docs/MANUAL.md tells an operator to send. Inline styles: the map library and the bars.
POLICY = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; worker-src blob:; "
          "frame-src https://www.youtube-nocookie.com; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
FOLDER, LOGIN = "/shared/streams/", ("team", "not a real one")


class Private(serve.RangeHandler):
    def send_head(self):
        if self.headers.get("Authorization") != "Basic " + base64.b64encode(":".join(LOGIN).encode()).decode():
            self.send_response(401)
            self.send_header("WWW-Authenticate", "Basic realm=\"streams\"")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        if not self.path.startswith(FOLDER):
            self.server.strayed.append(self.path)
            self.send_error(404)
            return None
        self.path = "/" + self.path.removeprefix(FOLDER)
        return super().send_head()

    def end_headers(self):
        self.send_header("Content-Security-Policy", POLICY)
        super().end_headers()

    def log_message(self, *_):
        pass


@pytest.fixture(scope="module")
def private(told_site):  # noqa: F811
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Private, directory=str(told_site["root"] / "site")))
    server.strayed = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.url = f"http://127.0.0.1:{server.server_address[1]}{FOLDER}"
    yield server
    server.shutdown()
    server.server_close()


def test_without_the_password_there_is_nothing(private):
    for path in ("index.html", "data/videos.json", "lang/ko.json", "extra/team/index.html"):
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(private.url + path, timeout=5)
        assert refused.value.code == 401 and b"stream" not in refused.value.read().lower(), path


@pytest.mark.parametrize("path", PAGES)
def test_every_page_works_in_a_folder_behind_a_password(browser, private, path):  # noqa: F811
    context = browser.new_context(http_credentials={"username": LOGIN[0], "password": LOGIN[1]}, locale="ko-KR")
    tab = context.new_page()
    tab.set_default_timeout(TIMEOUT_MS)
    tab.add_init_script(LEAP_DAY)
    asked, wrong = [], []
    tab.on("request", lambda r: asked.append(r.url.removeprefix("blob:")))
    tab.on("console", lambda m: wrong.append(m.text) if m.type == "error" and "404" not in m.text else None)
    tab.on("pageerror", lambda e: wrong.append(str(e)))
    private.strayed.clear()
    tab.goto(private.url + path)
    quiet(tab)
    assert not tab.get_by_role("alert").count() and tab.locator("html").get_attribute("lang") == "ko"
    if tab.locator("#map").count():
        tab.locator("#map canvas").first.wait_for(state="attached")
    base = private.url.split("/shared")[0]
    assert private.strayed == [] and wrong == [] and not [u for u in asked if not u.startswith((base, "data:"))]
    context.close()


def test_the_page_for_the_team_works_there_too(browser, private, told_site):  # noqa: F811
    root = told_site["root"]
    subprocess.run([sys.executable, "-I", str(Path(__file__).parent.parent / "scripts/team_page.py"), str(root), "--no-pictures"], check=True, capture_output=True)
    try:
        context = browser.new_context(http_credentials={"username": LOGIN[0], "password": LOGIN[1]}, locale="ko-KR")
        tab = context.new_page()
        wrong = []
        tab.on("console", lambda m: wrong.append(m.text) if m.type == "error" and "404" not in m.text else None)
        tab.goto(private.url + "extra/team/index.html")
        assert tab.locator("h1.ko").is_visible() and tab.locator("h1.en").is_hidden(), "the language of the browser"
        tab.get_by_role("button", name="English").click()
        assert tab.locator("h1.en").is_visible() and tab.locator("h1.ko").is_hidden() and wrong == []
        tab.get_by_role("link", name="Open the site").click()
        tab.locator("#videos > li").first.wait_for()
        context.close()
    finally:
        shutil.rmtree(root / "site/extra/team")
