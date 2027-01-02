#!/usr/bin/env python
"""Take the pictures of the manual on the site (site/help.js, D-268): the list of the team, the cards that the streamer picks
and a question of the desk, which a visitor can not open. Not its first page: that one says what is hidden.

`python scripts/manual_pictures.py` from the repo root, after a change of one of these pages. The archive is the made-up one of
scripts/demo.py, the people and Discord are those of the tests, and everything runs on this computer. It writes
site/manual-*.jpg; look at them before they are committed.
"""

import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO), str(REPO / "src")]
from playwright.sync_api import sync_playwright  # noqa: E402

from tests.front import KEY, Front  # noqa: E402
from tests.made_up_discord import PEOPLE  # noqa: E402
from tests.test_sending import Visitor  # noqa: E402
from vodlore import admin, archive, db, export, ideas, sending, suggestions, team  # noqa: E402

SIZE = {"width": 1200, "height": 750}
CARDS = [("Then and now", "Places that were visited twice: the first picture beside the last one.", "m", "yes"),
         ("A passport with stamps", "One stamp for each country with its first day, to save as a picture.", "s", ""),
         ("A quiet night", "The map in dark colours, for people who watch in bed.", "s", "later")]
SENT = [("Ben", {"country": "NO", "name": "The bridge at Loen", "what": "You walk over it on a rope, 200 metres above the ground.", "links": ["https://example.org/bridge"]}),
        ("Bob", {"country": "DE", "name": "Soup museum", "what": "Mara talks about soup all day, and there is a whole house for it.", "links": []})]


def main():
    out = REPO / "site"
    with tempfile.TemporaryDirectory(dir=Path.home() / ".cache") as tmp:
        root = Path(tmp) / "demo"
        subprocess.run([sys.executable, str(REPO / "scripts/demo.py"), str(root)], check=True, stdout=subprocess.DEVNULL)
        toml = root / archive.CONFIG_NAME
        toml.write_text(toml.read_text(encoding="utf-8").replace("[features]", "[features]\nsend = true\nideas = true\nfeedback = true\nsuggest_changes = true", 1), encoding="utf-8")
        (root / ideas.FILE).parent.mkdir(parents=True, exist_ok=True)
        (root / ideas.FILE).write_text("\n".join(f"[[idea]]\ncountry = \"XX\"\nname = \"{n}\"\nwhat = \"{w}\"\nsize = \"{s}\"\nrobot = true\n" + (f"pick = \"{p}\"\n" if p else "") for n, w, s, p in CARDS), encoding="utf-8")
        conn = db.connect(root / "archive.db")
        export.export(conn, archive.load_config(toml), root)
        front = Front(root / "site", Path(tmp) / "server")
        (root / team.DIR).mkdir(parents=True, exist_ok=True)
        (root / sending.KEYS).write_text(f"site = \"{front.site}\"\nkey = \"{KEY}\"\n", encoding="utf-8")
        (root / team.TEAM).write_text(f"[[person]]\nname = \"Ana\"\nnumber = \"{PEOPLE['Ana']['id']}\"\npicks = true\n", encoding="utf-8")
        sending.sync(conn, root)
        for who, idea in SENT:
            Visitor(front, who).post("/send", {"idea": idea, "named": True})
        seen = conn.execute("SELECT youtube_id FROM videos WHERE off_site=0 AND subs_path IS NOT NULL ORDER BY stream_date DESC LIMIT 1").fetchone()[0]
        change = {"kind": "where", "video": seen, "was": ["NO"], "parts": [[0, "NO"], [7758, "SE"]], "towns": None, "note": "You see the sign at the border."}
        Visitor(front, "new here").post("/send", {"file": suggestions.filed("Cleo", "2026-12-31", [change])})
        desk = admin.Server(root)
        threading.Thread(target=desk.serve_forever, args=(0.02,), daemon=True).start()
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=shutil.which("chromium"))
            page = browser.new_context(viewport=SIZE, color_scheme="dark", locale="en-US", extra_http_headers={"X-Who": "Ana"}).new_page()

            def take(name, height=SIZE["height"]):
                page.set_viewport_size({**SIZE, "height": height})
                page.screenshot(path=out / f"manual-{name}.jpg", type="jpeg", quality=72)
            page.goto(front.site + "team.html")
            page.get_by_role("button", name="Log in with Discord").click()
            page.locator(".team-rows li").nth(len(SENT)).wait_for()
            take("team")
            page.goto(front.site + "ideas.html")
            page.locator(".picks").nth(len(CARDS) - 1).wait_for()
            page.locator("#next").evaluate("(e) => e.scrollIntoView({ block: 'start' })")
            take("pick")
            page.goto(desk.address + "#check")
            page.locator("#page-check h2").first.wait_for()
            page.wait_for_load_state("networkidle")
            take("desk")
            browser.close()
        desk.shutdown(), desk.server_close(), desk.desk.close(), front.close(), conn.close()
    print(*(f"{f.relative_to(REPO)} {f.stat().st_size // 1024} KB" for f in sorted(out.glob("manual-*.jpg"))), sep="\n")


if __name__ == "__main__":
    main()
