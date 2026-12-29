"""Counters (T-093, D-143, DESIGN section 19): how often something is said, or happened.
`data/diary/counters.toml` is the truth; the desk writes it (counting.py), or a person does:

    [[counter]]
    id = "cats-petted"
    name = "Cats petted"
    words = ["petting the cat", "meow"]
    every = true             # each time it is said counts; without it only what a person confirmed
    trip = "island-loop"     # only this trip; leave out for all streams
    show = true              # on the site; without it only the desk shows it

    [[count]]
    counter = "cats-petted"
    video = "<youtube id>"
    t = "1:02:45"
    no = true                # somebody looked, and it does not count

Saying is not doing: for "how often she says it" the word index is enough, for "how often it
happened" somebody has to listen. A broken file is skipped loudly and the last good state stays.
"""

import hashlib, json, re
from collections import defaultdict
from pathlib import Path

from . import diary, takeout, tokens, ui
from .diary import Broken
from .moments import seconds
from .report import EFF_DATE
from .search import candidates, occurrences
from .tokenizer import fold, tokenize

FILE = diary.DIR / "counters.toml"
FIRST = "# Counters: \"Counters\" in the manual."
KNOWN = {"counter": {"id", "name", "words", "every", "trip", "show"}, "count": {"counter", "video", "t", "no"}}
ID = diary.COUNTER_RE
MOST_WORDS, NAME = 20, 80
GAP = 20 * 60                # one place to look at for each 20 minutes: a story says its word ten times
BATCH = 20                   # streams that are read between two writes


def parse(text):
    """(counters as dicts with every key, {(counter, youtube id, second): whether it counts})."""
    found, counts = {}, {}
    blocks = diary.sections(text, KNOWN)
    for _, i, b in (x for x in blocks if x[0] == "counter"):
        where, cid, name, words = f"counter {i}", b.get("id"), b.get("name"), b.get("words", [])
        if not isinstance(cid, str) or not ID.fullmatch(cid):
            raise Broken(f"{where}: id is a short name of small letters, like \"cats-petted\"")
        if cid in found:
            raise Broken(f"{where}: there are two counters {cid!r}")
        if not isinstance(name, str) or not name.strip():
            raise Broken(f"{where}: a counter needs a name")
        if not isinstance(words, list) or len(words) > MOST_WORDS or not all(isinstance(w, str) and tokenize(w) for w in words):
            raise Broken(f"{where}: words look like [\"meow\", \"petting the cat\"], at most {MOST_WORDS}")
        for k in ("every", "show"):
            if not isinstance(b.get(k, False), bool):
                raise Broken(f"{where}: {k} is true or false")
        if b.get("every") and not words:
            raise Broken(f"{where}: to count every mention it needs words")
        trip = b.get("trip")
        if trip is not None and (not isinstance(trip, str) or not trip.strip()):
            raise Broken(f"{where}: trip is the short name of a collection, like \"island-loop\"")
        found[cid] = {"id": cid, "name": " ".join(name.split()), "words": [" ".join(w.split()) for w in words],
                      "every": b.get("every", False), "trip": trip, "show": b.get("show", False)}
    for _, i, b in (x for x in blocks if x[0] == "count"):
        where = f"count {i}"
        if b.get("counter") not in found:
            raise Broken(f"{where}: there is no counter {b.get('counter')!r}")
        if not isinstance(b.get("video"), str) or not diary.YID_RE.fullmatch(b["video"]):
            raise Broken(f"{where}: video must be an 11-letter youtube id")
        if not isinstance(b.get("no", False), bool):
            raise Broken(f"{where}: no is true or false")
        try:
            counts[b["counter"], b["video"], seconds(b.get("t"))] = not b.get("no", False)
        except ValueError as e:
            raise Broken(f"{where}: {e}")
    return list(found.values()), counts


def read(root):
    path = Path(root) / FILE
    try:
        return parse(path.read_text(encoding="utf-8")) if path.exists() else ([], {})
    except UnicodeDecodeError as e:
        raise Broken(f"invalid TOML - {e}")


def apply(conn, root):
    """Sync the tables `counters` and `counts` with the file; it runs after the collections are
    read. Returns False for a broken file, which changes nothing."""
    try:
        found, counts = read(root)
    except Broken as e:
        ui.warn(f"{FILE}: {e} - file SKIPPED, the counters of the last good file are kept")
        return False
    cols = dict(conn.execute("SELECT slug, id FROM collections"))
    ids = dict(conn.execute("SELECT youtube_id, id FROM videos"))
    for trip in sorted({c["trip"] for c in found} - {None} - set(cols)):
        ui.warn(f"{FILE}: there is no collection {trip!r}; its counters are left out")
    ui.warn_missing(FILE, {y for _, y, _ in counts} - set(ids), "what was counted there waits until it has them")
    rows = [(i, c["id"], c["name"], json.dumps(c["words"], ensure_ascii=False), int(c["every"]), cols.get(c["trip"]), int(c["show"]))
            for i, c in enumerate(found, 1) if c["trip"] is None or c["trip"] in cols]
    said = {(cid, ids[y], t) for (cid, y, t), yes in counts.items() if yes and y in ids}
    if rows != conn.execute("SELECT * FROM counters ORDER BY seq").fetchall() or said != set(conn.execute("SELECT * FROM counts")):
        with conn:
            conn.execute("DELETE FROM counters")
            conn.execute("DELETE FROM counts")
            conn.executemany("INSERT INTO counters VALUES (?,?,?,?,?,?,?)", rows)
            conn.executemany("INSERT INTO counts VALUES (?,?,?)", sorted(said))
            keep = {q for c in found if (q := query(c["words"]))}
            for (q,) in conn.execute("SELECT DISTINCT query FROM counted").fetchall():
                if q not in keep:                          # nobody asks for these words any more
                    conn.execute("DELETE FROM counted WHERE query=?", (q,))
        print(f"counters: {len(rows)} in the archive, {len(said)} time(s) confirmed by hand")
    return True


# --- counting ------------------------------------------------------------------------------

def query(words):
    """The words as the search takes them: "meow|petting the cat"; one spelling for each."""
    return "|".join(sorted({" ".join(tokenize(w)) for w in words} - {""}))


def unread(conn, words):
    """The streams that may have these words and were not read for them yet."""
    q = query(words)
    if not q:
        return []
    have = {v for (v,) in conn.execute("SELECT video_id FROM counted WHERE query=?", (q,))}
    return sorted(candidates(conn, q) - have)


def read_streams(conn, words, tell=None, stop=lambda: False):
    """Find the words in every stream that may have them. A stream takes 25 ms and most have
    50,000 words, so what was found is kept until its words change (the triggers of `counted`)."""
    q, left = query(words), unread(conn, words)
    near = re.compile("|".join(".{0,40}?".join(map(re.escape, a.split())) for a in q.split("|")), re.S)
    blob = "SELECT blob FROM tokens WHERE video_id=?"
    for i in range(0, len(left), BATCH):
        if stop():
            return
        found = []
        for vid in left[i:i + BATCH]:
            row = conn.execute(blob, (vid,)).fetchone()
            said = tokens.decode(row[0]) if row else []
            at = [int(s) for s, _ in occurrences(said, q)] if near.search(fold(" ".join(w for _, w in said))) else []
            found.append((vid, row, json.dumps(at)))
        with conn:                    # held for a moment only: an index may want to write at the same time
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            for vid, row, at in found:
                if conn.execute(blob, (vid,)).fetchone() == row:      # else its words are new, and it is read again
                    conn.execute("INSERT OR REPLACE INTO counted VALUES (?,?,?)", (q, vid, at))
        if tell:
            tell(min(i + BATCH, len(left)), len(left))


def said(conn, words):
    """{video id: [second, ...]} of the streams that were read for these words."""
    return {v: found for v, at in conn.execute("SELECT video_id, at FROM counted WHERE query=?", (query(words),)) if (found := json.loads(at))}


def plain(words):
    """The keys of words that all stand alone; None with a phrase among them. The word index
    counts those, and it says the same numbers as the Words page."""
    keys = {tuple(tokenize(w)) for w in words}
    return sorted(k[0] for k in keys) if all(len(k) == 1 for k in keys) else None


def times(conn, words):
    """{video id: how often these words are said in it}, also of streams that left the site."""
    alone = plain(words)
    if alone is None:
        return {v: len(at) for v, at in said(conn, words).items()}
    out = defaultdict(int)
    for word in alone:
        for vid, n in conn.execute("SELECT p.video_id, p.n FROM words w JOIN postings p ON p.word_id=w.id WHERE w.word=?", (word,)):
            out[vid] += n
    return dict(out)


def places(found, answered):
    """[(video id, second)]: one place for each GAP in which the words fall, without those near
    a second that somebody answered. `answered` = {video id: [second, ...]}."""
    out = []
    for vid, at in found.items():
        last = None
        for t in sorted(at):
            if last is None or t - last >= GAP:
                last = t
                if all(abs(t - a) >= GAP for a in answered.get(vid, ())):
                    out.append((vid, t))
    return out


# --- the export ----------------------------------------------------------------------------

def site_id(conn, cid):
    """What the site calls a counter. Its own id is made from its name, and the name can hold a
    word that is blocked later; a sum of the id alone could be tried out with a list of names."""
    (secret,) = conn.execute("SELECT value FROM site_secret").fetchone()
    return "c" + hashlib.sha256(f"{secret}:{cid}".encode()).hexdigest()[:12]


def build(conn, waiting=()):
    """The list behind data/counters.json, None without a counter on the site. Every mention
    counts where the Words page counts it. What a person confirmed is a moment, so it goes with
    a cut minute and waits with a fresh stream (D-106, D-107); a trip leaves out fresh streams
    in all its numbers."""
    blocked, out = takeout.blocked_of(conn), []
    rows = conn.execute("SELECT id, name, words, every, collection_id FROM counters WHERE show=1 ORDER BY seq").fetchall()
    if not rows:
        return None
    dates = dict(conn.execute(f"SELECT v.id, {EFF_DATE} FROM videos v WHERE v.off_site=0"))
    member = defaultdict(set)
    for vid, cid in conn.execute("SELECT video_id, collection_id FROM video_collections"):
        member[cid].add(vid)
    for name_id, name, words, every, only in rows:
        name = takeout.clean(name, blocked)
        words = [w for w in json.loads(words) if takeout.clean(w, blocked) == w]
        if not name or every and not words:
            continue
        entry = {"id": site_id(conn, name_id), "name": name} | ({"trip": only} if only else {})
        if every:
            if plain(words) is None and unread(conn, words):
                with ui.progress() as bar:
                    task = bar.add_task(f"counting \"{name}\"", total=None)
                    read_streams(conn, words, lambda done, of: bar.update(task, completed=done, total=of))
            n = {v: k for v, k in times(conn, words).items() if v in dates and (not only or v in member[only] and v not in waiting)}
            entry |= {"every": 1, "q": "|".join(words)}
        else:
            at = [[vid, t] for vid, t, cuts, held in conn.execute("SELECT c.video_id, c.t, v.cuts, v.held FROM counts c JOIN videos v ON v.id=c.video_id "
                                                            "WHERE c.counter=? AND v.off_site=0 ORDER BY c.video_id, c.t", (name_id,))
                  if vid not in waiting and not takeout.shut(t, cuts, held) and (not only or vid in member[only])]
            n = defaultdict(int)
            for vid, _ in at:
                n[vid] += 1
            entry["at"] = sorted(at, key=lambda x: (dates[x[0]] or "", *x))
        years = defaultdict(int)
        for vid, k in n.items():
            years[dates[vid][:4] if dates[vid] else "undated"] += k
        entry |= {"n": sum(n.values()), "years": sorted(map(list, years.items()))}
        trips = {}
        for cid in [only] if only else sorted(member):
            days = defaultdict(int)
            for vid in member[cid] & n.keys() - set(waiting):
                days[dates[vid] or ""] += n[vid]
            if days:
                trips[str(cid)] = [sum(days.values()), sorted([d, k] for d, k in days.items() if d)]
        out.append(entry | {"trips": trips})
    return out or None

