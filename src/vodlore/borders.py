"""Which streams may cross a border, and at which second (D-232, DESIGN section 28).

A stream that says one country and is half in another one shows wrong pictures in the game and on the page of the
country. Three things tell of it: the local model read that the streamer arrives in a second country (reading.py),
somebody noted two countries and no second, or somebody in it speaks of crossing a border. Nothing here writes: the
desk asks, and until a person has answered, the game leaves such a stream out.
"""

import re
from collections import defaultdict

from . import checks, db, places, stays
from .report import EFF_DATE
from .tokenizer import fold

SPOKEN = '"cross the border" OR "crossed the border" OR "crossing the border" OR "cross border" OR "crossed border"'
CROSS_RE = re.compile(r"\b(?:cross(?:ed|ing|es)?|bo(?:a)?rder|enter(?:ed|ing)?|welcome to|arriv\w+|reach\w*)\b")
WORDS_RE = re.compile(r"\bcross(?:ed|ing)?(?: the)? border\b")
SURE, TWO, SAID = "sure", "two", "said"          # the order in which they are asked
LINES = 3                    # that speak for it
OPENING = 600                # seconds: "Welcome to ..." at the start is no border


def unseen(conn):
    """[(video id, SURE, TWO or SAID, code before, code after)] of what nobody has answered yet; a code is "" where
    nothing says it. The most certain first, of those the newest stream first."""
    codes, done = defaultdict(list), checks.holding(conn, "border").keys() | places.parts(conn).keys()
    for vid, code in conn.execute("SELECT video_id, country FROM visits WHERE kind='stream' ORDER BY country"):
        codes[vid].append(code)
    dates = [(vid, date) for vid, date in conn.execute(f"SELECT id, {EFF_DATE} d FROM videos WHERE off_site=0 ORDER BY d IS NULL, d DESC, id DESC")]
    read = {vid: row for vid, *row in conn.execute("SELECT video_id, country, crossed, certainty FROM read_where WHERE crossed<>''")}
    # an archive without the index of the captions (`init --no-fts`) knows the first two kinds only
    spoken = {vid for (vid,) in conn.execute("SELECT rowid FROM fts WHERE fts MATCH ?", (SPOKEN,))} if db.has_fts(conn) else set()
    out = []
    for vid, _ in dates:
        have = codes.get(vid, [])
        if vid in done or not have:
            continue
        gone, came, how = read.get(vid, ("", "", ""))
        fits = {gone, came} & set(have)
        if len(have) > 1:
            out.append((vid, TWO, *((gone, came) if fits == set(have) else ("", ""))))
        elif how == "sure" and fits:
            out.append((vid, SURE, gone, came))
        elif how or vid in spoken:
            out.append((vid, SAID, *((gone, came) if fits else (have[0], ""))))
    order = (SURE, TWO, SAID)
    return sorted(out, key=lambda r: order.index(r[1]))


def waiting(conn):
    """The ids of those that the game leaves out until somebody has answered."""
    return {vid for vid, *_ in unseen(conn)}


def _around(conn, vid):
    """(country of the stream before, of the one after), "" where it is not one."""
    date = conn.execute(f"SELECT {EFF_DATE} FROM videos WHERE id=?", (vid,)).fetchone()[0]
    out = []
    for less, down in (("<", "DESC"), (">", "ASC")):
        row = date and conn.execute(
            f"SELECT (SELECT group_concat(country) FROM visits p WHERE p.video_id=v.id AND p.kind='stream') AS c FROM videos v WHERE v.off_site=0 AND {EFF_DATE} {less} ? AND c IS NOT NULL "
            f"ORDER BY {EFF_DATE} {down} LIMIT 1", (date,)).fetchone()
        out.append(row[0] if row and "," not in row[0] else "")
    return out


def propose(conn, vid, gone, came):
    """({"parts": [[second or None, code], ...], "lines": [[second, text, "chapter", "said" or "read"], ...]}) for one stream: where it
    was from which second on. A code is "" and a second None where nothing says it."""
    have = [c for (c,) in conn.execute("SELECT country FROM visits WHERE video_id=? AND kind='stream' ORDER BY country", (vid,))]
    marks = [(int(t), title, stays.named_in(title)) for t, title in conn.execute("SELECT t, title FROM chapters WHERE video_id=? ORDER BY t", (vid,))
             if title and t >= OPENING and CROSS_RE.search(fold(title))]
    named = [c for _, _, codes in marks if len(codes) == 1 for c in codes]           # a chapter arrives in the second one
    if not (gone and came):
        before, after = _around(conn, vid)
        if len(have) > 1:
            came = next((c for c in named if c in have), "") or (after if after in have else next((c for c in have if c != before), ""))
            gone = next(c for c in have if c != came)
        elif before and before not in have and have[0] in named:
            gone, came = before, have[0]
        else:
            gone, came = have[0], after if after in named and after not in have else ""
    elif next((c for c in named if c in (gone, came)), "") == gone:
        gone, came = came, gone                                                      # the model had them the wrong way round
    known, parts, lines = {gone, came, *have} - {""}, [[0, gone]], []
    for t, title, codes in marks:
        there = [c for c in codes if c in known and c != parts[-1][1]]
        if len(there) == 1:
            parts.append([t, there[0]])
            lines.append([t, title, "chapter"])
    words = stays.spoken(conn, vid)
    spoken = [i for i, (_, w) in enumerate(words) if fold(w).startswith("cross") and WORDS_RE.search(" ".join(fold(x).strip(".,!?") for _, x in words[i:i + 3]))]
    said = [[int(words[max(0, i - 8)][0]), " ".join(w for _, w in words[max(0, i - 8):i + 12]), "said"] for i in spoken]
    if len(parts) == 1:
        parts.append([None, came])
    for line in said:
        if len(lines) < LINES and all(abs(line[0] - t) > 300 for t, *_ in lines):
            lines.append(line)
    row = conn.execute("SELECT t, said FROM read_where WHERE video_id=? AND said IS NOT NULL AND crossed<>''", (vid,)).fetchone()
    if row and len(lines) < LINES:
        lines.append([row[0], row[1], "read"])
    return {"parts": parts, "lines": sorted(lines)}
