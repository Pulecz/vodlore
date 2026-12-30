"""The desk's page "Game" (T-160, D-204): the pictures that the next days ask with, and taking one out."""

import datetime
import json
import re
import threading

import pytest

from tests.helpers import give_pictures, seed_archive
from tests.test_admin import files
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from vodlore import admin, export, frames, guess, indexer, places
from vodlore.door import Refused

SECONDS = (300, 900, 1800, 3300)


@pytest.fixture
def arch(tmp_path):
    """Sixteen streams in four countries, each with four frames of the place; the last is the largest of its third."""
    root, cfg, conn = seed_archive(tmp_path / "arch")
    yids = [(f"{code.lower()}{n:09}", code) for code in ("NO", "CH", "DE", "JP") for n in range(4)]
    for yid, _ in yids:
        conn.execute("INSERT INTO videos (youtube_id, title, duration, stream_date, subs_status) VALUES (?,?,3600,'2020-03-04','none')", (yid, f"Stream {yid}"))
        conn.executemany("INSERT INTO chapters (video_id, seq, t, title) SELECT id, ?, ?, ? FROM videos WHERE youtube_id=?",
                         [(i, t, f"Exploring the {name}", yid) for i, (t, name) in enumerate(zip(SECONDS, ("Old Pier Market", "Stone Castle", "Kelp Beach", "Goat Park"), strict=True))])
    conn.commit()
    for yid, code in yids:
        places.add(conn, root, code, [yid])
    give_pictures(root, *[y for y, _ in yids])
    small = (root / "data/pictures" / f"{yids[0][0]}.jpg").read_bytes()
    (root / frames.DIR).mkdir(parents=True)
    for yid, _ in yids:
        for t in SECONDS:
            (root / frames.DIR / f"{yid}_{t}_{t + 40}.jpg").write_bytes(small + b"\0" * t)
    indexer.index(conn, cfg, root)
    return root, cfg, conn


@pytest.fixture
def desk(arch):
    d = admin.Desk(arch[0])
    yield d
    d.close()


def exported(arch):
    root, cfg, conn = arch
    export.export(conn, cfg, root)
    return json.loads((root / "site/data/guess.json").read_text(encoding="utf-8")), {p.name for p in (root / "site/data/pictures/at").iterdir()}


def shown(said, day=1):
    return [(q["video"], [p["t"] for p in q["pictures"]]) for q in said["days"][day]["ten"]]


def test_it_shows_what_the_next_export_asks_with(desk, arch):
    root, _, conn = arch
    before = files(root)
    said = desk.gamelist.list()
    assert files(root) == before and conn.execute("SELECT COUNT(*) FROM guess_days").fetchone() == (0,), "looking writes nothing"
    assert len(said["days"]) == 5 and said["left"] == 25 and said["out"] == []
    today = datetime.datetime.now(datetime.UTC).date()
    assert [d["day"] for d in said["days"][:2]] == [today.isoformat(), (today + datetime.timedelta(1)).isoformat()]
    first = said["days"][0]["ten"][0]
    assert first["country"] in ("Norway", "Switzerland", "Germany", "Japan") and first["title"].startswith("Stream ") and first["date"] == "2020-03-04"
    assert [p["t"] for p in first["pictures"]] == [300, 900, 3300] or [p["t"] for p in first["pictures"]] == [300, 1800, 3300], first["pictures"]
    assert first["pictures"][0]["file"] == f"at/{first['video']}_300_340.jpg" and (root / "data/pictures" / first["pictures"][0]["file"]).exists()
    game, _ = exported(arch)
    ids = dict(conn.execute("SELECT id, youtube_id FROM videos"))
    assert [[(ids[q[0]], q[2]) for q in day] for day in game["days"][:5]] == [shown(said, n) for n in range(5)]


def test_a_picture_that_is_taken_out(desk, arch):
    root = arch[0]
    before = files(root)
    (video, (a, b, c)), *_ = shown(desk.gamelist.list())
    said = desk.gamelist.picture({"video": video, "t": b, "off": "game"})
    here = [ts for day in range(5) for v, ts in shown(said, day) if v == video]
    assert here and all(len(ts) == 3 and b not in ts for ts in here), "the next best one of the stream is in its place"
    assert (root / guess.FILE).read_text(encoding="utf-8") == f'{guess.FIRST}\n\n[[picture]]\nvideo = "{video}"\nt = "0:{b // 60:02}:00"\noff = "game"\n'
    assert [(p["video"], p["t"], p["off"], p["file"]) for p in said["out"]] == [(video, b, "game", f"at/{video}_{b}_{b + 40}.jpg")]
    game, there = exported(arch)
    number = arch[2].execute("SELECT id FROM videos WHERE youtube_id=?", (video,)).fetchone()[0]
    assert f"{number}_{b}.jpg" in there and not [q for d in game["days"] for q in d if q[0] == number and b in q[2]], "it is still on the page of its country"
    away = desk.gamelist.picture({"video": video, "t": b, "off": "site"})
    assert (root / guess.FILE).read_text(encoding="utf-8").count("[[picture]]") == 1 and away["out"][0]["off"] == "site"
    assert f"{number}_{b}.jpg" not in exported(arch)[1]
    assert desk.gamelist.picture({"video": video, "t": b, "off": "site"})["saved"] is None, "said already"
    back = desk.gamelist.picture({"video": video, "t": b, "off": None})
    assert back["out"] == [] and not (root / guess.FILE).exists()
    for done in (back, away, said):
        desk.undo({"ids": [done["saved"]]})
    assert {k: v for k, v in files(root).items() if "site/" not in str(k) and "desk" not in str(k)} == {k: v for k, v in before.items() if "site/" not in str(k) and "desk" not in str(k)}


@pytest.mark.parametrize("bad, why", [({"off": "all"}, "no such answer"), ({"video": "short"}, "no such picture"), ({"t": "0:05:00"}, "no such picture"), ({"t": True}, "no such picture"), ({"t": -1}, "no such picture"), ({"video": None}, "no such picture")])
def test_what_is_refused(desk, arch, bad, why):
    before = files(arch[0])
    with pytest.raises(Refused, match=why):
        desk.gamelist.picture({"video": "no000000000", "t": 300, "off": "game"} | bad)
    with pytest.raises(Refused, match="not a number"):
        desk.gamelist.list({"days": "many"})
    assert files(arch[0]) == before


def test_a_broken_file_is_said_and_not_written_over(desk, arch):
    path = arch[0] / guess.FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('[[picture]]\nvideo = "no000000000"\nt = "0:05:00"\noff = "all"\n', encoding="utf-8")
    for do in (desk.gamelist.list, lambda: desk.gamelist.picture({"video": "no000000000", "t": 300, "off": "game"})):
        with pytest.raises(Refused, match="Correct it by hand first"):
            do()
    assert path.read_text(encoding="utf-8").endswith('off = "all"\n')
    assert [name for name, _ in admin.broken_files(arch[0])] == [str(guess.FILE)]


def test_switched_off(arch):
    root = arch[0]
    path = root / "vodlore.toml"
    path.write_text(path.read_text(encoding="utf-8").replace("[features]", "[features]\nguess = false", 1), encoding="utf-8")
    d = admin.Desk(root)
    assert d.gamelist.list() == {"off": True, "days": [], "left": 0, "out": []}
    d.close()


@pytest.mark.browser
def test_by_hand(page, arch):  # noqa: F811
    server = admin.Server(arch[0])
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        page.goto(server.address)
        page.get_by_role("link", name="Game", exact=True).click()
        days = page.locator("#page-game section[id^=game-2]")
        days.first.wait_for()
        assert days.count() == 5 and days.first.locator(".game-ten > li").count() == 10
        served = page.evaluate("async () => { const r = await fetch(document.querySelector('#page-game img').src); return [r.status, r.headers.get('content-type'), (await r.arrayBuffer()).byteLength]; }")
        assert served == [200, "image/jpeg", 284 + SECONDS[0]], "the file is served"
        press = days.first.get_by_role("button", name=re.compile("^Not in the game")).first
        name = press.get_attribute("aria-label").removeprefix("Not in the game: ")
        press.click()
        page.get_by_text("The game does not ask with it any more.").wait_for()
        assert page.locator("#game-out li").count() == 1 and "not in the game" in page.inner_text("#game-out")
        assert name.split(", ")[1] in page.locator("#game-out img").get_attribute("alt")
        page.get_by_role("button", name="Undo").click()
        page.get_by_text("Taken back.").wait_for()
        assert page.locator("#game-out").count() == 0
        page.get_by_role("button", name=re.compile("^Off the site")).first.click()
        page.get_by_text("nowhere on the site after the next export").wait_for()
        page.get_by_role("button", name=re.compile("^Put it back")).click()
        page.get_by_text("It can come up again.").wait_for()
        page.get_by_role("button", name="Show 5 more days of 25").click()
        days.nth(9).wait_for()
        page.set_viewport_size({"width": 390, "height": 800})
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        assert_clean(page)
    finally:
        server.shutdown()
        server.server_close()
        server.desk.close()
