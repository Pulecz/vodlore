#!/usr/bin/env python
"""Build the archive of a streamer who does not exist, and its site.

`make demo` runs `python scripts/demo.py demo`. The Slow Road rides a bicycle, cooks at home and
talks about soup. Everything is invented: the person, what is said, the hotels, the pictures.
Only the towns are real. It is there to show the site to somebody, and to try a change on
something that is not anybody's life. The same day gives the same archive, byte by byte.

What it has on purpose: a trip with five nights in one hotel, a trip that is still going on (so
its last days wait), titles that repeat date and part, a stream of two parts, streams in German
with an English translation, streams without captions, and home streams that belong to no trip.
"""

import argparse
import contextlib
import datetime
import io
import json
import math
import random
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from vodlore import archive, checks, collections, counters, db, export, geo, indexer, moments, places, recap  # noqa: E402
from vodlore import pictures as small  # noqa: E402

NAME = "The Slow Road"
MARK = "DEMO.txt"
TOML = """[channel]
urls = []

[site]
title = "The Slow Road"
streamer = "Mara"
footer = "Everything on this page is made up: the person, the streams and the hotels."

[features]
play_here = false        # there is no such video
"""

# trip: slug, title, days before today it began, hours of the day's stream, [(town, lon, lat), ...];
# a town again = another night in the same bed
TRIPS = [
    ("rivers", "Rivers by bicycle", 640, [
        ("Basel", 7.589, 47.560), ("Breisach", 7.580, 48.029), ("Strasbourg", 7.752, 48.573), ("Speyer", 8.431, 49.317),
        ("Mainz", 8.247, 49.993), ("Koblenz", 7.589, 50.357), ("Koblenz", 7.589, 50.357), ("Koblenz", 7.589, 50.357),
        ("Koblenz", 7.589, 50.357), ("Koblenz", 7.589, 50.357), ("Bonn", 7.098, 50.737), ("Cologne", 6.960, 50.938),
        ("Venlo", 6.168, 51.370), ("Nijmegen", 5.865, 51.843), ("Rotterdam", 4.477, 51.924)]),
    ("shikoku", "Around Shikoku", 290, [
        ("Takamatsu", 134.046, 34.343), ("Tokushima", 134.559, 34.066), ("Hiwasa", 134.535, 33.733), ("Muroto", 134.152, 33.290),
        ("Kochi", 133.531, 33.559), ("Kochi", 133.531, 33.559), ("Shimanto", 132.934, 32.991), ("Uwajima", 132.560, 33.223),
        ("Matsuyama", 132.766, 33.839), ("Imabari", 132.998, 34.066)]),
    ("fjords", "Fjords in winter", 19, [
        ("Stavanger", 5.733, 58.970), ("Haugesund", 5.268, 59.413), ("Leirvik", 5.500, 59.780), ("Bergen", 5.322, 60.391),
        ("Bergen", 5.322, 60.391), ("Voss", 6.415, 60.629), ("Flam", 7.114, 60.863), ("Laerdal", 7.480, 61.099),
        ("Sogndal", 7.100, 61.230), ("Skei", 6.480, 61.575), ("Stryn", 6.716, 61.904), ("Stryn", 6.716, 61.904),
        ("Stryn", 6.716, 61.904), ("Stryn", 6.716, 61.904), ("Geiranger", 7.206, 62.101), ("Andalsnes", 7.687, 62.567),
        ("Molde", 7.159, 62.737), ("Molde", 7.159, 62.737)]),
]
LOOPS = [(0.14, 0.09), (-0.17, 0.05), (0.06, -0.13), (-0.08, -0.11), (0.19, -0.02)]      # days out of one bed

RIDE = ["we are back on the road and the wind is {wind}", "one more hill and then there is soup", "look at this {thing} by the {water}",
        "i think we took the wrong turn at the {thing}", "the {water} is so quiet this morning", "my legs are {feel} but we keep going",
        "somebody painted the {thing} blue", "chat what do we call this goat", "there is a {thing} on the other side of the {water}",
        "slow is the whole point of the slow road", "the map says left and my heart says right", "we have {n} kilometres to go",
        "that dog has followed us for {n} minutes", "a tractor just waved at me", "this is the best {thing} of the whole trip"]
FOOD = ["i need soup right now", "this soup has {food} in it and i love it", "who puts {food} on a sandwich", "the baker gave me a {food} for free",
        "never cook {food} when you are hungry", "chat rate this {food} from one to ten", "i burned the {food} again", "add more {food}, always more",
        "my grandmother made {food} like this", "that smells like {food} and rain"]
CHAT = ["hello chat, welcome back to the slow road", "thank you for the message", "no we are not lost, we are early", "good question, i have no idea",
        "tell me where you are watching from", "yes the bell on the bicycle is new", "i read that later, promise", "who said {food}",
        "we will not talk about the ferry", "that is a very good name for a goat"]
BED = ["let me find the hotel first", "we check in and then i eat", "the lobby smells like {food}", "good night chat, sleep well"]
FACTS = {"wind": ["behind us", "against us", "strong today", "very cold"], "water": ["river", "lake", "harbour", "canal", "sea"],
         "thing": ["bridge", "windmill", "church tower", "ferry", "lighthouse", "old barn", "tunnel", "market", "castle"],
         "feel": ["tired", "made of wood", "fine", "on strike"], "n": ["seven", "twelve", "twenty", "forty"],
         "food": ["pumpkin", "potato", "leek", "noodles", "cheese", "pickles", "ginger", "waffles", "herring", "mushrooms"]}
GERMAN = [("hallo zusammen, willkommen zur\u00fcck", "hello everybody, welcome back"), ("heute kochen wir eine suppe", "today we cook a soup"),
          ("zuerst schneiden wir die zwiebeln", "first we cut the onions"), ("die kartoffeln brauchen noch zehn minuten", "the potatoes need ten more minutes"),
          ("das riecht schon sehr gut", "that already smells very good"), ("wer hat das salz versteckt", "who has hidden the salt"),
          ("n\u00e4chste woche fahren wir weiter", "next week we ride on"), ("bis bald und gute nacht", "see you soon and good night")]
HOME = ["Soup number {n}", "Fixing the bicycle", "Rain on the window", "Planning the next road", "Bread that did not rise", "Letters from chat",
        "Cleaning the garage", "Soup number {n}", "Old maps", "A new bell"]
CHAPTERS = ["Hello chat", "Wind against us", "The blue bridge", "Soup stop", "A goat follows us", "Wrong turn", "The ferry", "Rain", "Best view so far",
            "Letters from chat", "Uphill", "Sunset", "Good night"]


def yid(n):
    return f"demo{n:07d}"


class Maker:
    """Writes the files of the archive; `lines` = how many sentences an hour of talk has."""

    def __init__(self, root, today, lines=420):
        self.root, self.today, self.lines = root, today, lines
        self.videos, self.said = [], {}

    def write(self, name, text):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def talk(self, rng, seconds, kinds, bed=False):
        """[(second, sentence)] of one stream."""
        out, n = [], max(8, int(seconds / 3600 * self.lines))
        for i in range(n):
            t = int((i + rng.random() * 0.8) * seconds / n)
            end = bed and i > n - 12
            pool = CHAT if i < 4 or rng.random() < 0.25 else BED if end and i % 3 == 0 else rng.choice(kinds)
            line = rng.choice(pool) if i else CHAT[0]
            out.append((t, line.format(**{k: rng.choice(v) for k, v in FACTS.items()})))
        return out

    def srt(self, name, cues):
        def clock(s):
            return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d},000"
        self.write(name, "\n".join(f"{i}\n{clock(t)} --> {clock(t + 3)}\n{line}\n" for i, (t, line) in enumerate(cues, 1)))

    def stream(self, day, title, hours, kinds, lang="en", bed=False, captions=True, look=0):
        """One stream on `day`; returns its number."""
        n = len(self.videos) + 1
        rng = random.Random(n)
        seconds = int(hours * 3600)
        if lang == "de":
            pairs = [(int(i * seconds / 200), rng.choice(GERMAN)) for i in range(200)]
            self.srt(f"data/subs/{yid(n)}.de.srt", [(t, de) for t, (de, _) in pairs])
            self.srt(f"data/translated/{yid(n)}.en.srt", [(t, en) for t, (_, en) in pairs])
        elif captions:
            self.srt(f"data/subs/{yid(n)}.en.srt", self.talk(rng, seconds, kinds, bed))
        marks = sorted(rng.sample(range(120, seconds, 60), k=min(len(CHAPTERS) - 2, int(hours * 4) + 1)))
        chapters = [(0, CHAPTERS[0]), *zip(marks, rng.sample(CHAPTERS[1:-1], k=len(marks)))]
        self.videos.append({"n": n, "day": day, "title": title, "seconds": seconds, "lang": lang if captions else None,
                            "chapters": chapters, "look": look})
        return n


def way(a, b, rng, bend=0.04):
    """A made-up road from a to b, about a point every kilometre."""
    n = max(12, int(math.dist(a, b) * 90))
    p, q = rng.uniform(0, 6.28), rng.uniform(0, 6.28)
    out = []
    for i in range(n + 1):
        u = i / n
        off = math.sin(u * math.pi) * bend
        out.append([round(a[0] + (b[0] - a[0]) * u + off * math.sin(5 * u + p), 5),
                    round(a[1] + (b[1] - a[1]) * u + off * math.sin(7 * u + q), 5)])
    return out


def ride(m, slug, title, ago, towns):
    """One trip: its streams, its route, its places."""
    rng = random.Random(slug)
    first = m.today - datetime.timedelta(days=ago)
    features, rows, members, out = [], [], [], 0
    for day, (a, b) in enumerate(zip(towns, towns[1:]), 1):
        date = first + datetime.timedelta(days=day - 1)
        if date >= m.today:
            break
        here, there = a[1:], b[1:]
        if here == there:                                    # a day out of the same bed
            dx, dy = LOOPS[out % len(LOOPS)]
            out += 1
            far = (here[0] + dx, here[1] + dy)
            line = way(here, far, rng, 0.02) + way(far, here, rng, 0.03)[1:]
            what = f"a day around {a[0]}"
        else:
            line, what = way(here, there, rng), f"{a[0]} to {b[0]}"
        stamp = date.strftime("%Y %m %d")
        parts = 2 if day == 3 else 1
        for part in range(1, parts + 1):
            name = f"{title.upper()} Day {day} - {what}" + (f" [ Part {part} ]" if parts > 1 else "") + f" {stamp}"
            hours = rng.uniform(1.2, 3.4) / parts
            n = m.stream(date, name, hours, (RIDE, RIDE, FOOD), bed=part == parts, captions=not (slug == "rivers" and day == 4),
                         look=TRIPS.index(next(t for t in TRIPS if t[0] == slug)) + 1)
            members.append((n, day, part if parts > 1 else None))
            for k in range(2):                               # places between the towns, each with its second
                u = (k + rng.uniform(0.5, 0.9)) / 2 / parts + (part - 1) / parts
                at = line[int(u * (len(line) - 1))]
                spot = rng.choice(["Old mill", "Ferry landing", "Goat farm", "Soup kitchen", "Blue bridge", "Lighthouse", "Market square"])
                rows.append(f"{at[1]},{at[0]},{yid(n)},{int(u * parts % 1 * hours * 3600)},{spot} {len(rows) + 1}")
        features.append({"type": "Feature", "properties": {"name": f"Day {day}"}, "geometry": {"type": "LineString", "coordinates": line}})
        features.append({"type": "Feature", "properties": {"name": f"Hotel {b[0]}"}, "geometry": {"type": "Point", "coordinates": list(there)}})
    m.write(f"data/geo/{slug}/route.geojson", json.dumps({"type": "FeatureCollection", "features": features}))
    m.write(f"data/geo/{slug}/moments.csv", "lat,lng,youtube_id,timestamp,label\n" + "\n".join(rows) + "\n")
    m.write(f"data/collections/{slug}.toml", f'title = "{title}"\nkind = "trip"\n' + "".join(
        f'\n[[videos]]\nyoutube_id = "{yid(n)}"\nday = {d}\n' + (f"part = {p}\n" if p else "") for n, d, p in members))


def at_home(m, weeks):
    """A stream on most Sundays that are not on a trip; every ninth one is in German."""
    away = [(m.today - datetime.timedelta(days=ago), m.today - datetime.timedelta(days=ago - len(t))) for _, _, ago, t in TRIPS]
    rng, cooking = random.Random("home"), []
    for w in range(weeks, 0, -1):
        date = m.today - datetime.timedelta(days=7 * w + 1)
        if any(a <= date <= b for a, b in away) or rng.random() < 0.3:
            continue
        german = w % 9 == 0
        title = "Suppe kochen auf Deutsch" if german else rng.choice(HOME).format(n=weeks - w)
        n = m.stream(date, title, rng.uniform(0.7, 2.2), (FOOD, CHAT), lang="de" if german else "en", captions=w % 17 != 3)
        if "oup" in title or german:
            cooking.append(n)
    m.write("data/collections/kitchen.toml", 'title = "In the kitchen"\nkind = "tag"\n' + "".join(
        f'\n[[videos]]\nyoutube_id = "{yid(n)}"\n' for n in cooking))


# --- pictures: a sky, a sun, hills and water, never the same twice -----------------------------

SKIES = [((24, 32, 74), (240, 150, 96)), ((70, 130, 200), (214, 232, 240)), ((40, 60, 120), (250, 190, 130)), ((90, 110, 140), (200, 205, 210))]
LANDS = [((92, 74, 60), (58, 48, 44)), ((74, 120, 72), (44, 82, 58)), ((60, 104, 84), (28, 62, 60)), ((120, 134, 152), (70, 84, 104))]


def picture(n, look, w=320, h=180):
    rng = random.Random(f"look {n}")
    (top, low), (far, near) = SKIES[rng.randrange(len(SKIES))], LANDS[look]
    sun, waves = (rng.uniform(0.15, 0.85) * w, rng.uniform(0.2, 0.5) * h, rng.uniform(9, 17) * w / 320), [rng.uniform(0, 6.28) for _ in range(4)]
    ridge = [[h * (base - amp * (math.sin(x * f / w + waves[i]) + 0.5 * math.sin(2.3 * x * f / w + waves[i + 2])))
              for x in range(w)] for i, (base, amp, f) in enumerate(((0.62, 0.10, 7), (0.78, 0.06, 11)))]
    rows = []
    for y in range(h):
        u = y / h
        sky = tuple(int(a + (b - a) * u) for a, b in zip(top, low))
        half = math.sqrt(max(0.0, sun[2] ** 2 - (y - sun[1]) ** 2))
        rows.append(b"".join(bytes(near if y > ridge[1][x] else far if y > ridge[0][x] else (255, 236, 190) if half and abs(x - sun[0]) < half
                                   else sky) for x in range(w)))
    return b"".join(rows)


def pictures(m, only=None):
    """data/pictures/, drawn here and packed by ffmpeg; without ffmpeg the streams have none. `only`:
    the large ones of these videos, drawn with twice the points and doubled again by ffmpeg."""
    if not shutil.which("ffmpeg"):
        print("demo: no ffmpeg, so the streams have no pictures")
        return
    out, w, h = (m.root / "data/pictures", 320, 180) if only is None else (m.root / "data/pictures/large", 640, 360)
    out.mkdir(parents=True, exist_ok=True)
    todo = [v for v in m.videos if (only is None or yid(v["n"]) in only) and not (out / f"{yid(v['n'])}.jpg").exists()]
    for i in range(0, len(todo), 30):
        some = todo[i:i + 30]
        with subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-i", "-",
                               *([] if only is None else ["-vf", "scale=1280:720"]), "-q:v", "4", "-start_number", "0", str(out / "new%02d.jpg")], stdin=subprocess.PIPE) as p:
            for v in some:
                p.stdin.write(picture(v["n"], v["look"], w, h))
        for k, v in enumerate(some):
            (out / f"new{k:02d}.jpg").rename(out / f"{yid(v['n'])}.jpg")


# --- all of it ---------------------------------------------------------------------------------

def build(root, today, lines=420, weeks=104):
    """The archive in `root`, indexed and exported. Returns its video count."""
    root = Path(root)
    if root.exists() and any(root.iterdir()) and not (root / MARK).exists():
        raise SystemExit(f"demo: {root} holds something else; name an empty directory")
    if not (root / "archive.db").exists():
        archive.init_archive(root)
    (root / MARK).write_text(f"{NAME} does not exist. `make demo` writes this directory again; keep nothing of yours in it.\n")
    (root / "vodlore.toml").write_text(TOML, encoding="utf-8")
    m = Maker(root, today, lines)
    for trip in TRIPS:
        ride(m, *trip)
    at_home(m, weeks)
    pictures(m)
    conn, cfg = db.connect(root / "archive.db"), archive.load_config(root / "vodlore.toml")
    with conn:
        for v in m.videos:
            subs = f"data/subs/{yid(v['n'])}.{v['lang']}.srt" if v["lang"] else None
            conn.execute(
                "INSERT INTO videos (youtube_id, title, stream_date, date_source, duration, subs_path, subs_status, discovered_at, "
                "meta_fetched_at) VALUES (?,?,?,'title',?,?,?,1,1) ON CONFLICT (youtube_id) DO UPDATE SET title=excluded.title, "
                "stream_date=excluded.stream_date, duration=excluded.duration, subs_path=excluded.subs_path, "
                "subs_status=excluded.subs_status, export_dirty=1",
                (yid(v["n"]), v["title"], v["day"].isoformat(), v["seconds"], subs, "fetched" if subs else "none"))
            (vid,) = conn.execute("SELECT id FROM videos WHERE youtube_id=?", (yid(v["n"]),)).fetchone()
            conn.execute("DELETE FROM chapters WHERE video_id=?", (vid,))
            conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (?,?,?,?)",
                             ((vid, i, t, c) for i, (t, c) in enumerate(v["chapters"])))
    collections.import_all(conn, root)
    geo.import_all(conn, root)
    noon = datetime.datetime.combine(today, datetime.time(12), datetime.timezone.utc)
    indexer.index(conn, cfg, root, now=noon.timestamp())
    with contextlib.redirect_stdout(io.StringIO()):          # every line of it says how to undo it
        diary(m, conn)
        indexer.index(conn, cfg, root, now=noon.timestamp())     # no random gap lies on a moment that was chosen
    checked(m, conn)
    pictures(m, set(small.wanted_large(conn, root)))
    export.export(conn, cfg, root, today=today)
    conn.close()
    return len(m.videos)


def diary(m, conn):
    """What only a person can say: countries, chosen moments, challenges, words of a trip, counters."""
    root = m.root
    for name in ("places", "moments", "trips", "counters"):  # written once; a second run keeps them
        if (root / f"data/diary/{name}.toml").exists():
            return places.apply(conn, root), moments.apply(conn, root), recap.apply(conn, root), counters.apply(conn, root)
    places.confirm_trips(conn, root)
    rng, trips = random.Random("diary"), [v for v in m.videos if v["look"] and v["lang"]]
    for k, v in enumerate(rng.sample(trips, k=min(16, len(trips)))):
        t, name = rng.choice(v["chapters"][1:-1] or v["chapters"])
        moments.add(conn, root, [(f"https://youtu.be/{yid(v['n'])}?t={t}", name)], tags=[["view", "food", "goats"][k % 3]], start=k < 3)
    first = {slug: next(v for v in m.videos if v["title"].startswith(title.upper())) for slug, title, *_ in TRIPS}
    for slug, title, status, have, of, unit in (
            ("rivers", "Soup in every country", "done", 5, 5, "soups"), ("rivers", "No motorway", "done", None, None, None),
            ("rivers", "Race the ferry", "failed", None, None, None), ("shikoku", "Ring every temple bell", "open", 31, 88, "bells"),
            ("shikoku", "Speak only Japanese at breakfast", "failed", None, None, None), ("fjords", "Swim in every fjord", "open", 2, 9, "fjords")):
        recap.add_challenge(conn, root, slug, title, status=status, have=have, of=of, unit=unit,
                            link=f"https://youtu.be/{yid(first[slug]['n'])}?t=60")
    for slug, words in (("rivers", ["ferry", "soup"]), ("shikoku", ["noodles", "lighthouse"]), ("fjords", ["cold", "herring"])):
        recap.add_words(conn, root, slug, words)
    with open(root / recap.FILE, "a", encoding="utf-8") as f:
        f.writelines(f"\n[[words]]\nyear = {year}\nwords = [\"goat\", \"windmill\", \"bridge\"]\n" for year in sorted({v["day"].year for v in trips}))
    recap.apply(conn, root)
    petted = sorted((yid(v["n"]), rng.choice(v["chapters"])[0] + 40) for v in rng.sample(trips, k=min(18, len(trips))))
    m.write(str(counters.FILE), "\n".join([
        "[[counter]]\nid = \"goats-petted\"\nname = \"Goats petted\"\nwords = [\"goat\", \"goats\"]\nshow = true\n",
        "[[counter]]\nid = \"soup\"\nname = \"Soup, how often it is said\"\nwords = [\"soup\"]\nevery = true\nshow = true\n",
        *(f"[[count]]\ncounter = \"goats-petted\"\nvideo = \"{video}\"\nt = \"{moments.clock(t)}\"\n" for video, t in petted)]))
    counters.apply(conn, root)
    return None


def checked(m, conn):
    """Somebody looked at the countries of every stream, so the site may say which were new."""
    now = checks.POINTS["countries"][1](conn)
    rows = conn.execute("SELECT id, youtube_id, stream_date, title FROM videos").fetchall()
    ticks = {y: ("2026-01-02", "Sam", now.get(vid, "")) for vid, y, _, _ in rows}
    m.write(str(checks.path_of("", "countries")), checks.changed("", "countries", ticks, {y: (d, t) for _, y, d, t in rows}))
    checks.apply(conn, m.root)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("dir", help="an empty directory, or one this script made")
    ap.add_argument("--today", type=datetime.date.fromisoformat, default=datetime.date.today(), help="the day it plays on, YYYY-MM-DD")
    args = ap.parse_args()
    n = build(args.dir, args.today)
    print(f"demo: {n} streams of {NAME} in {args.dir}; look at them with `vodlore -C {args.dir} serve`")


if __name__ == "__main__":
    main()
