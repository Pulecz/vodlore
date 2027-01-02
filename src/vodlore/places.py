"""Countries a stream came from (D-050 to D-052, T-038).

`data/diary/places.toml` is the truth, and only what stands there reaches the site:

    [[visit]]
    country = "KR"
    videos = ["<youtube id>", ...]
    kind = "stream"          # or "transit": a layover, outside every count

    [[reject]]               # a title that names a country nobody was in
    country = "US"
    videos = ["<youtube id>"]

    [[border]]               # from this second on the stream is in the other country (D-232)
    video = "<youtube id>"
    t = "2:09:18"
    from = "SE"
    to = "NO"

`suggest` reads titles and never writes; `confirm`, `add` and `reject` append blocks to the
file and never touch what is there. A reject wins over a visit. A broken file is skipped
loudly and the archive keeps the last good state, like overrides.toml.
"""

import datetime
import difflib
import functools
import json
import math
import re
from pathlib import Path

from . import checks, diary, geo, moments, takeout, trips, ui
from .diary import Broken
from .report import EFF_DATE, EFF_TITLE
from .tokenizer import fold

FILE = diary.DIR / "places.toml"
FIRST = "# Countries visited. Delete a line to undo it."
KNOWN = {"visit": {"country", "videos", "kind"}, "reject": {"country", "videos"}, "border": {"video", "t", "from", "to"}}
KINDS = ("stream", "transit")
FLAG_RE = re.compile("[\U0001F1E6-\U0001F1FF]{2}")
HOME_NATION_RE = re.compile("\U0001F3F4[\U000E0061-\U000E007A]+\U000E007F")  # England, ...
SAME_FLAG = {"UM": "US"}     # looks like the US flag and is typed for it
ALONE_DAYS = 14              # a flag with no other stream of its country this near is doubtful
NEAR_DEG = 0.3               # the outlines are coarse: a point just off the coast is on land
SHARE, PASS_KM = 0.1, 3      # a day is in a country for 3 km of the way, or a tenth of it
UN = frozenset("""
AF AL DZ AD AO AG AR AM AU AT AZ BS BH BD BB BY BE BZ BJ BT BO BA BW BR BN BG BF BI CV KH CM
CA CF TD CL CN CO KM CG CD CR CI HR CU CY CZ DK DJ DM DO EC EG SV GQ ER EE SZ ET FJ FI FR GA
GM GE DE GH GR GD GT GN GW GY HT HN HU IS IN ID IR IQ IE IL IT JM JP JO KZ KE KI KP KR KW KG
LA LV LB LS LR LY LI LT LU MG MW MY MV ML MT MH MR MU MX FM MD MC MN ME MA MZ MM NA NR NP NL
NZ NI NE NG MK NO OM PK PW PA PG PY PE PH PL PT QA RO RU RW KN LC VC WS SM ST SA SN RS SC SL
SG SK SI SB SO ZA SS ES LK SD SR SE CH SY TJ TZ TH TL TG TO TT TN TR TM TV UG UA AE GB US UY
UZ VU VE VN YE ZM ZW""".split())     # the 193 members (D-102)


# --- the list of countries -----------------------------------------------------------

@functools.cache
def _shapes():
    """[(code, name, continent, rings, box)] of the packaged outlines; a shape without a
    country code of its own (three of 243) has the code None."""
    data = json.loads((Path(__file__).resolve().parent / "countries.json").read_text("ascii"))
    return [(None if c["a2"] == "-99" else c["a2"], c["name"], c["continent"], c["rings"],
             (min(p[0] for r in c["rings"] for p in r), min(p[1] for r in c["rings"] for p in r),
              max(p[0] for r in c["rings"] for p in r), max(p[1] for r in c["rings"] for p in r)))
            for c in data["countries"]]


# The outlines call the continent of these islands "Seven seas"; this is where the United
# Nations count them (the M49 list of regions).
AT_SEA = {"MV": "Asia", "MU": "Africa", "SC": "Africa", "SH": "Africa", "IO": "Africa",
          "TF": "Africa", "GS": "South America", "HM": "Oceania"}


@functools.cache
def world():
    """{code: (name, continent)}, 238 of them. A code with several shapes (Australia and two
    groups of its islands) is called after the largest."""
    best = {}
    for code, name, continent, rings, _ in _shapes():
        size = sum(len(r) for r in rings)
        if code and size > best.get(code, (0,))[0]:
            best[code] = (size, name, AT_SEA.get(code, continent))
    return {code: best[code][1:] for code in sorted(best)}


def middle(code):
    """The longitude in the middle of a country's largest outline: where it stands from east to west when no town of it is known (D-257)."""
    boxes = [(min(p[0] for p in ring), min(p[1] for p in ring), max(p[0] for p in ring), max(p[1] for p in ring))
             for c, _, _, rings, _ in _shapes() if c == code for ring in rings]
    w, _, e, _ = max(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
    return round((w + e) / 2, 1)


def outlines(codes=None):
    """The shapes as GeoJSON for the globe: `c` the code, empty for one that is not in `codes`, `n` the name. The outlines have no
    holes; a country that lies inside another (Lesotho) is cut out of it here, or its colour
    would be painted over."""
    features = []
    for i, (code, name, _, rings, box) in enumerate(_shapes()):
        inside = [q for j, (_, _, _, others, b) in enumerate(_shapes()) if j != i
                  and box[0] < b[0] and box[1] < b[1] and b[2] < box[2] and b[3] < box[3]
                  for q in others]
        polygons = [[r] + [q for q in inside if all(_in_ring(x, y, r) for x, y in q)]
                    for r in rings]
        features.append({"type": "Feature", "id": i, "properties": {"c": code if code and (codes is None or code in codes) else "", "n": name},
                         "geometry": {"type": "MultiPolygon", "coordinates": polygons}})
    return {"type": "FeatureCollection", "features": features}


def _in_ring(x, y, ring):
    inside = False
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0) + x0:
            inside = not inside
    return inside


def _gap2(x, y, ring):
    """Squared distance to the ring's edge in degrees of latitude."""
    kx, best = math.cos(math.radians(y)), math.inf
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        ax, ay, dx, dy = (x0 - x) * kx, y0 - y, (x1 - x0) * kx, y1 - y0
        u = min(1, max(0, -(ax * dx + ay * dy) / (dx * dx + dy * dy or 1)))
        best = min(best, (ax + u * dx) ** 2 + (ay + u * dy) ** 2)
    return best


def country_at(lon, lat):
    """The code of the country at a point, the nearest one within NEAR_DEG, or None."""
    about = [(code, rings, box) for code, _, _, rings, box in _shapes()
             if code and box[0] - 1 <= lon <= box[2] + 1 and box[1] - NEAR_DEG <= lat <= box[3] + NEAR_DEG]
    inside = [((e - w) * (n - s), code) for code, rings, (w, s, e, n) in about
              if w <= lon <= e and s <= lat <= n and any(_in_ring(lon, lat, r) for r in rings)]
    if inside:
        return min(inside)[1]                      # a country inside another is the smaller
    near, best = None, NEAR_DEG ** 2               # the way to every edge is measured only off the land: it is slow
    for code, rings, _ in about:
        d = min(_gap2(lon, lat, r) for r in rings)
        if d < best:
            near, best = code, d
    return near


@functools.lru_cache(maxsize=1)
def states():
    """[(code, name, is a state, rings, path on the map, box)] of the US with Washington DC (D-185)."""
    rows = json.loads(Path(__file__).with_name("states.json").read_text(encoding="ascii"))["US"]
    return [(s["code"], s["name"], bool(s["state"]), s["rings"], s["path"], (min(x for r in s["rings"] for x, _ in r), min(y for r in s["rings"] for _, y in r),
                                                                          max(x for r in s["rings"] for x, _ in r), max(y for r in s["rings"] for _, y in r))) for s in rows]


def state_at(lon, lat):
    """The code of the state at a point of the US, on its coast the nearest one within NEAR_DEG, or None."""
    for code, _, state, rings, _, _ in states():                # the capital first: its outline is a few points, and the middle of the town lies on it
        if not state and any(_in_ring(lon, lat, r) or _gap2(lon, lat, r) < 0.02 ** 2 for r in rings):
            return code
    inside = [(len(r), code) for code, _, _, rings, _, (w, s, e, n) in states() if w <= lon <= e and s <= lat <= n for r in rings if _in_ring(lon, lat, r)]
    if inside:
        return min(inside)[1]
    near = [(min(_gap2(lon, lat, r) for r in rings), code) for code, _, _, rings, _, _ in states()]
    return min(near)[1] if min(near)[0] < NEAR_DEG ** 2 else None


# --- the file ------------------------------------------------------------------------

def _check_code(code):
    if code not in world():
        by_name = {fold(name): c for c, (name, _) in world().items()}
        hint = by_name.get(fold(str(code))) or (code.upper() if str(code).upper() in world() else None)
        if not hint:
            hit = difflib.get_close_matches(fold(str(code)), by_name, 1)
            hint = by_name[hit[0]] if hit else None
        raise Broken(f"country {code!r} is not a two-letter code of the list"
                      + (f" - did you mean \"{hint}\" ({world()[hint][0]})?" if hint else ""))
    return code


def read(root):
    """({youtube id: {code: kind}}, {(youtube id, code)} rejected) of places.toml."""
    return _read(list(diary.blocks(Path(root) / FILE, KNOWN)))


def parse(text):
    """read() of a text."""
    return _read(list(diary.sections(text, KNOWN)))


def _borders(blocks):
    """{youtube id: [(second, code before, code after), ...]} of the [[border]] blocks, in the order of the day."""
    out = {}
    for section, i, b in blocks:
        if section != "border":
            continue
        try:
            gone, came, t = _check_code(b.get("from")), _check_code(b.get("to")), moments.seconds(b.get("t"))
        except Broken as e:
            raise Broken(f"border {i}: {e}")
        except (TypeError, ValueError):
            raise Broken(f"border {i}: t is a time like \"2:09:18\"")
        if not isinstance(b.get("video"), str) or not diary.KEY_RE.fullmatch(b["video"]):
            raise Broken(f"border {i}: video is the id of the stream, 11 letters")
        if gone == came or t <= 0:
            raise Broken(f"border {i}: it goes from one country into another one, after the start")
        out.setdefault(b["video"], []).append((t, gone, came))
    for yid, rows in out.items():
        rows.sort()
        for (t, _, there), (u, here, _) in zip(rows, rows[1:]):
            if t == u or there != here:
                raise Broken(f"border: {yid} is in {there} from {takeout.clock(t)} on, and leaves {here} at {takeout.clock(u)}")
    return out


def _read(blocks):
    visits, rejected = {}, set()
    _borders(blocks)
    for section, i, b in blocks:
        if section == "border":
            continue
        where = f"{section} {i}"
        try:
            code = _check_code(b.get("country"))
        except Broken as e:
            raise Broken(f"{where}: {e}")
        ids = b.get("videos")
        if not isinstance(ids, list) or not all(isinstance(y, str) and diary.KEY_RE.fullmatch(y)
                                                for y in ids):
            raise Broken(f"{where}: videos must be a list of 11-letter youtube ids")
        kind = b.get("kind", "stream")
        if kind not in KINDS:
            raise Broken(f"{where}: kind must be \"stream\" or \"transit\", got {kind!r}")
        for yid in ids:
            if section == "reject":
                rejected.add((yid, code))
            else:       # said twice: a real visit wins over a layover
                old = visits.setdefault(yid, {}).get(code)
                visits[yid][code] = "stream" if "stream" in (old, kind) else kind
    return visits, rejected


def apply(conn, root):
    """Sync the tables `visits` and `borders` with places.toml. Returns False for a broken file, which
    changes nothing."""
    try:
        blocks = list(diary.blocks(Path(root) / FILE, KNOWN))
        (visits, rejected), borders = _read(blocks), _borders(blocks)
    except Broken as e:
        ui.warn(f"{FILE}: {e} - file SKIPPED, the places of the last good "
                "file are kept")
        return False
    ids = dict(conn.execute("SELECT youtube_id, id FROM videos"))
    unknown = [y for y in visits if y not in ids]
    ui.warn_missing(FILE, unknown, "their places wait until it has them")
    rows = {(ids[y], code, kind) for y, codes in visits.items() if y in ids
            for code, kind in codes.items() if (y, code) not in rejected}
    if rows != set(conn.execute("SELECT video_id, country, kind FROM visits")):
        with conn:
            conn.execute("DELETE FROM visits")
            conn.executemany("INSERT INTO visits VALUES (?,?,?)", sorted(rows))
        print(f"places: {len(rows)} visit(s) in {len({c for _, c, _ in rows})} countries")
    there = {(vid, code) for vid, code, kind in rows if kind == "stream"}
    fits = {y: all((ids[y], c) in there for _, *codes in some for c in codes) for y, some in borders.items() if y in ids}
    if odd := [y for y, good in fits.items() if not good]:
        ui.warn(f"{FILE}: {len(odd)} border(s) with a country that the stream is not in, left out, e.g. {odd[0]}")
    lines = {(ids[y], *b) for y, good in fits.items() if good for b in borders[y]}
    if lines != set(conn.execute("SELECT video_id, t, gone, came FROM borders")):
        with conn:
            conn.execute("DELETE FROM borders")
            conn.executemany("INSERT INTO borders VALUES (?,?,?,?)", sorted(lines))
    return True


def parts(conn):
    """{video id: [(second, code), ...]} of the streams that cross a border: from which second on which country, the
    first from 0. All other streams are in one country, or nobody has said when they change it."""
    out = {}
    for vid, t, gone, came in conn.execute("SELECT video_id, t, gone, came FROM borders ORDER BY video_id, t"):
        out.setdefault(vid, [(0, gone)]).append((t, came))
    return out


def code_at(codes, pieces, t):
    """The country at second `t` of a stream that is in `codes`; `pieces`: its entry of parts(). None where nothing says it."""
    if pieces:
        return next(code for begin, code in reversed(pieces) if begin <= max(0, t))
    return codes[0] if len(codes) == 1 else None


def _append(root, section, by_code, titles, note, kind="stream"):
    """Add one block per country at the end of places.toml, each id with its date and title
    beside it, so the file can be read and corrected by eye."""
    out = []
    for code, yids in sorted(by_code.items()):
        out += block(section, code, [(y, diary.comment(*titles.get(y, (None, "")))) for y in yids], note, kind)
    diary.append(Path(root) / FILE, FIRST, out)


def block(section, code, videos, note, kind="stream"):
    """The lines of one block; `videos` [(youtube id, the comment beside it)]."""
    return ["", f"[[{section}]]  # {world()[code][0]}; {datetime.date.today()}, {note}", f'country = "{code}"',
            *([f'kind = "{kind}"'] if section == "visit" and kind != "stream" else []),
            "videos = [", *(f'  "{y}",' + (said and f"  # {said}") for y, said in videos), "]"]


# --- what the titles say -------------------------------------------------------------

def flags(title):
    """The countries whose flag is in a title, as codes, in order. May hold codes that are
    not in the list; the caller reports those."""
    text = HOME_NATION_RE.sub("\U0001F1EC\U0001F1E7", title or "")
    out = []
    for pair in FLAG_RE.findall(text):
        code = "".join(chr(ord(c) - 0x1F1E6 + 65) for c in pair)
        code = SAME_FLAG.get(code, code)
        if code not in out:
            out.append(code)
    return out


@functools.cache
def _name_re():
    names = {fold(name): code for code, (name, _) in world().items() if "." not in name}
    names |= {"usa": "US", "united kingdom": "GB", "korea": "KR", "czech republic": "CZ"}
    pattern = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(rf"(?<!\w)(?:{pattern})(?!\w)"), names


def named(title):
    """The countries a title names in words."""
    rx, names = _name_re()
    return list(dict.fromkeys(names[m] for m in rx.findall(fold(title or ""))))


def candidates(conn, root):
    """Every video whose title names a country and that nothing is decided about for it, without
    the streams that somebody checked: [{id, yid, date, title, code, how}], how = "flag" (the only flag), "flags" (one of
    several) or "name"; "alone" marks a single flag far from any other of its country."""
    visits, rejected = read(root)
    out, near, checked = [], {}, checks.holding(conn, "countries")
    for vid, yid, date, title in conn.execute(
            f"SELECT id, youtube_id, {EFF_DATE}, {EFF_TITLE} FROM videos ORDER BY id"):
        seen = flags(title)
        for code in seen:
            if len(seen) == 1 and date:
                near.setdefault(code, []).append(datetime.date.fromisoformat(date).toordinal())
        for code in seen or named(title):
            if vid in checked or code in visits.get(yid, {}) or (yid, code) in rejected:
                continue
            how = "name" if not seen else "flag" if len(seen) == 1 else "flags"
            out.append({"id": vid, "yid": yid, "date": date, "title": title, "code": code, "how": how})
    for days in near.values():
        days.sort()
    for c in out:
        if c["how"] == "flag":
            at = c["date"] and datetime.date.fromisoformat(c["date"]).toordinal()
            c["alone"] = at is None or sum(abs(d - at) <= ALONE_DAYS for d in near[c["code"]]) < 2
    return out


def suggest(conn, root, code=None, alone=False):
    """Print what the titles name. Without a code a table; with one, or with `alone`, the
    titles themselves, to be read before anything is confirmed."""
    cands = _read_or_exit(candidates, conn, root)
    if code or alone:
        if code:
            _exit_on_broken(_check_code, code)
        rows = [c for c in cands if (not code or c["code"] == code) and (not alone or c.get("alone"))]
        for c in sorted(rows, key=lambda c: (c["code"], c["date"] or "")):
            print(f"{c['code']}  {c['yid']}  {c['date'] or 'undated   '}  {c['how']:5}  {c['title']}")
        print(f"{len(rows)} title(s). Not a visit: `vodlore places reject <CODE> <id>...`")
        return len(rows)
    n = {}
    for c in cands:
        row = n.setdefault(c["code"], dict.fromkeys(("flag", "alone", "flags", "name"), 0))
        row[c["how"]] += 1
        row["alone"] += bool(c.get("alone"))
    print(f"{'':4}{'':26}{'one flag':>9}{'(alone)':>9}{'several':>9}{'in words':>9}")
    for c, row in sorted(n.items(), key=lambda kv: (-kv[1]["flag"], kv[0])):
        name = world()[c][0] if c in world() else "NOT IN THE LIST"
        print(f"{c:4}{name[:25]:26}{row['flag']:9}{row['alone']:9}{row['flags']:9}{row['name']:9}")
    print("\nNothing of this is on the site. A single flag is mostly a visit; one that is alone, "
          f"with no other\nof its country within {ALONE_DAYS} days, is often a plan. Read those first: "
          "`vodlore places suggest --alone`,\nreject the wrong ones, then `vodlore places confirm "
          "--single-flag`. Several flags or a name in words:\n`vodlore places suggest KR`, then "
          "`vodlore places add KR <id>...`.")
    return len(cands)


def _exit_on_broken(fn, *args):
    try:
        return fn(*args)
    except Broken as e:
        raise SystemExit(f"places: {e}")


def _read_or_exit(fn, conn, root):
    try:
        return fn(conn, root)
    except Broken as e:
        raise SystemExit(f"places: {Path(root) / FILE}: {e}; fix the file first")


def _titles(conn):
    return {y: (d, t) for y, d, t in conn.execute(
        f"SELECT youtube_id, {EFF_DATE}, {EFF_TITLE} FROM videos")}


def confirm_flags(conn, root, code=None, dry=False):
    """Write every title with exactly one flag as a visit."""
    if code:
        _exit_on_broken(_check_code, code)
    by_code, odd = {}, {}
    for c in _read_or_exit(candidates, conn, root):
        if c["how"] == "flag" and (not code or c["code"] == code):
            (by_code if c["code"] in world() else odd).setdefault(c["code"], []).append(c["yid"])
    for c, yids in odd.items():
        print(f"places: the flag {c} is not in the list of countries; left out: {', '.join(yids)}")
    return _write(conn, root, "visit", by_code, "places confirm --single-flag", dry)


def _write(conn, root, section, by_code, note, dry, kind="stream"):
    n = sum(map(len, by_code.values()))
    for code, yids in sorted(by_code.items()):
        print(f"  {code} {world()[code][0]}: {len(yids)}")
    if dry or not n:
        print(f"places: would write {n} {section}(s)" if dry else "places: nothing new to write")
        return n
    _append(root, section, by_code, _titles(conn), note, kind)
    print(f"places: wrote {n} {section}(s) into {FILE}")
    apply(conn, root)
    return n


def add(conn, root, code, yids, kind="stream", section="visit", trip=None, dry=False):
    """`places add` and `places reject`: named videos, or all of a trip."""
    _exit_on_broken(_check_code, code)
    visits, rejected = _read_or_exit(lambda c, r: read(r), conn, root)
    if trip:
        yids = [*yids, *(y for (y,) in conn.execute(
            "SELECT v.youtube_id FROM videos v JOIN video_collections vc ON vc.video_id=v.id "
            "JOIN collections c ON c.id=vc.collection_id WHERE c.slug=? ORDER BY v.id", (trip,)))]
    if not yids:
        raise SystemExit("places: name at least one video id" + (
            f"; the collection {trip!r} has no videos" if trip else ", or a trip with --trip"))
    known = _titles(conn)
    wrong = [y for y in yids if y not in known]
    if wrong:
        raise SystemExit(f"places: not in the archive: {', '.join(wrong[:5])}")
    if section == "visit":
        no = [y for y in yids if (y, code) in rejected]
        if no:
            raise SystemExit(f"places: rejected for {code} before: {', '.join(no[:5])}; delete "
                             f"those lines from {FILE} first")
        yids = [y for y in yids if visits.get(y, {}).get(code) not in ("stream", kind)]
    else:
        yids = [y for y in yids if (y, code) not in rejected]
    by_code = {code: list(dict.fromkeys(yids))} if yids else {}
    return _write(conn, root, section, by_code, f"places {'add' if section == 'visit' else 'reject'}",
                  dry, kind)


# --- what the routes say -------------------------------------------------------------

def _shares(line):
    """{code: km} along [[lon, lat, km], ...], by the middle of each stretch."""
    out = {}
    for (x0, y0, k0), (x1, y1, k1) in zip(line, line[1:]):
        steps = max(1, math.ceil((k1 - k0) / 2))        # a thinned line has long stretches
        for i in range(steps):
            u = (i + 0.5) / steps
            code = country_at(x0 + u * (x1 - x0), y0 + u * (y1 - y0))
            if code:
                out[code] = out.get(code, 0) + (k1 - k0) / steps
    return out


def _between(lines, a, b):
    """The parts of a day's lines between two kilometres."""
    for line in lines:
        part = [p for p in line if a <= p[2] <= b]
        for p, q in zip(line, line[1:]):
            for k in (a, b):
                if p[2] < k < q[2]:
                    u = (k - p[2]) / (q[2] - p[2])
                    part.append([p[0] + u * (q[0] - p[0]), p[1] + u * (q[1] - p[1]), k])
        part.sort(key=lambda p: p[2])
        if len(part) > 1:
            yield part


def of_route(entry):
    """{video id: [codes]} of one trip of trips.build: the countries under the part of the
    way each video covers. A video that stood still belongs to where it stood."""
    out = {}
    for vid, v in entry["videos"].items():
        lines = entry.get("days", {}).get(str(v.get("day")))
        if not lines or not v.get("a") or v["day"] in entry.get("guess", ()):      # a straight line crosses countries
            continue
        a, b = v["a"][0][1], v["a"][-1][1]
        km = {}
        for part in _between(lines, a, b):
            for code, n in _shares(part).items():
                km[code] = km.get(code, 0) + n
        codes = [c for c, n in km.items() if n >= PASS_KM or n >= SHARE * (b - a)]
        if not codes:
            at = min((p for line in lines for p in line), key=lambda p: abs(p[2] - a))
            codes = [c for c in [country_at(at[0], at[1])] if c]
        out[int(vid)] = codes
    return out


def confirm_trips(conn, root, slug=None, dry=False):
    """Write the countries a trip's route passes, per video, as visits."""
    visits, rejected = _read_or_exit(lambda c, r: read(r), conn, root)
    built = trips.build(conn, geo.build(conn, hide=None)) or {"trips": {}}
    name = dict(conn.execute("SELECT id, slug FROM collections"))
    yid = dict(conn.execute("SELECT id, youtube_id FROM videos"))
    if slug and slug not in name.values():
        raise SystemExit(f"places: no collection {slug!r}")
    total = 0
    for cid, entry in built["trips"].items():
        trip = name[int(cid)]
        if slug and trip != slug or len(entry.get("days", ())) == len(entry.get("guess", ())):
            continue
        by_code, found = {}, of_route(entry)
        for vid, codes in found.items():
            for code in codes:
                if code not in visits.get(yid[vid], {}) and (yid[vid], code) not in rejected:
                    by_code.setdefault(code, []).append(yid[vid])
        rest = len(entry["videos"]) - len(found)
        print(f"{trip}: {len(found)} video(s) on the route"
              + (f", {rest} without a place on it (add those by hand)" if rest else ""))
        total += _write(conn, root, "visit", by_code, f"places confirm --trips, {trip}", dry)
    if not built["trips"]:
        print("places: no trip has a route")
    return total


# --- the export ----------------------------------------------------------------------

def build(conn, waiting=()):
    """The object behind data/places.json, None without a visit that may show: every country
    of the list as [code, name, continent, is a UN member, [video ids], [layover ids]].
    `waiting` are videos too young for their place to be told (D-107). `sure`: checks.sure_until,
    so a first visit is one only before that day (D-159). `told`: how many streams have a country,
    and of how many. `towns`: [code, name, latitude, longitude, [video ids]] of what a person said (D-164), without
    those that are hidden (takeout.shut_towns). `parts`: {video id: [[second, code], ...]} of a stream that crossed a border (D-232).
    `lon`: {code: longitude} of the countries without such a town (D-257)."""
    seen = {}
    for vid, code, kind in conn.execute(
            "SELECT p.video_id, p.country, p.kind FROM visits p JOIN videos v ON v.id=p.video_id "
            "WHERE v.off_site=0 ORDER BY p.video_id"):
        if vid not in waiting and code in world():
            seen.setdefault(code, {"stream": [], "transit": []})[kind].append(vid)
    if not seen:
        return None
    (streams,) = conn.execute("SELECT count(*) FROM videos WHERE off_site=0").fetchone()
    told = {vid for kinds in seen.values() for vids in kinds.values() for vid in vids}
    towns, shut = {}, takeout.shut_towns(conn)
    for vid, *town in conn.execute("SELECT t.video_id, t.country, t.name, t.lat, t.lon FROM towns t JOIN videos v ON v.id=t.video_id "
                                   "WHERE v.off_site=0 ORDER BY t.country, t.name, t.lat, t.video_id"):
        if vid not in waiting and not shut(*town[1:]):
            towns.setdefault(tuple(town), []).append(vid)
    cross = {str(vid): [[t, code] for t, code in rows] for vid, rows in parts(conn).items() if vid in told}
    alone = {code: middle(code) for code in sorted(seen.keys() - {town[0] for town in towns})}
    return ({"parts": cross} if cross else {}) | ({"lon": alone} if alone else {}) | ({"towns": [[*town, vids] for town, vids in towns.items()]} if towns else {}) | {
            "countries": [[code, name, continent, int(code in UN),
                           *(seen.get(code, {}).get(k, []) for k in KINDS)]
                          for code, (name, continent) in world().items()],
            "sure": checks.sure_until(conn), "told": [len(told), streams], "of": [len(world()), len(UN)]}
