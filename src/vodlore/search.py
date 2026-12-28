"""Word/phrase matching + slugging, copied verbatim from wayword.

`occurrences` is the single sliding matcher (|-alternation union, longest alt wins)
mirrored by site/wordlib.js `slideMatchAny`; `slugify` determinism is load-bearing
(exported per-word filenames). Keep both in lockstep with the JS mirror.
M2 adds the DB-backed candidate prefilter (postings/FTS5) around these primitives.
"""

import bisect, hashlib, re
from pathlib import Path

from .tokenizer import keys, tokenize


def occurrences(words, query):
    """Yield (start, end) for each match of a word/phrase, or ANY of several `|`-separated
    alternatives (`shut up|shut your|wonder`) - union of matches. Longest alternative wins at a
    position (so `shut up` beats `shut`). No `|` = a single word/phrase (unchanged).
    M2: tokenization/folding via tokenizer.tokenize (ASCII-identical to old WORD_RE)."""
    alts = sorted((q for q in (tokenize(a) for a in query.split("|")) if q),
                  key=len, reverse=True)
    if not alts:
        return
    toks = [tok for _, raw in words for tok in keys(raw)]
    longest = {}  # where an alternative stands -> its words; the longest is looked for first
    for q in alts:
        i = -1
        while True:
            try:
                i = toks.index(q[0], i + 1)  # list.index, not a loop: 28,000 words a stream
            except ValueError:
                break
            if toks[i:i + len(q)] == q:
                longest.setdefault(i, len(q))
    if not longest:
        return
    begins = [start for start, raw in words for _ in keys(raw)]
    free = 0
    for i in sorted(longest):
        if i >= free:
            free = i + longest[i]
            yield (begins[i], begins[free - 1] + 0.4)  # small tail past last onset


def context(words, s, e, pad=1.5, starts=None):
    """`starts` = the times of `words`; with them only the window is read."""
    if starts is not None:
        words = words[bisect.bisect_left(starts, s - pad):bisect.bisect_right(starts, e + pad)]
    return " ".join(raw.strip() for st, raw in words if s - pad <= st <= e + pad).strip()


AROUND_WORDS, AROUND_S = 3, 0.75  # what a moment on the site carries on each side, at least


class Around:
    """The words around each word of one video, as the site shows them (D-117): at least
    AROUND_WORDS words on each side, also across a pause, and AROUND_S seconds."""

    def __init__(self, words):
        self.starts = [t for t, _ in words]
        self.texts = [raw.strip() for _, raw in words]
        self.toks, self.before = [], [0]  # every word key in order; how many stand before entry i
        for _, raw in words:
            self.toks += keys(raw)
            self.before.append(len(self.toks))

    def moments(self, i):
        """(word key, text around it, how many equal keys stand before it in that text) of entry i."""
        t, before = self.starts[i], self.before
        early = bisect.bisect_left(self.starts, t - AROUND_S)
        late = bisect.bisect_right(self.starts, t + AROUND_S)
        for at in range(before[i], before[i + 1]):
            lo = min(early, max(0, bisect.bisect_right(before, at - AROUND_WORDS) - 1))
            hi = max(late, min(len(self.texts), bisect.bisect_left(before, at + 1 + AROUND_WORDS)))
            tok = self.toks[at]
            yield tok, " ".join(self.texts[lo:hi]).strip(), self.toks[before[lo]:at].count(tok)


SLUG_CLEAN_MAX = 40   # chars of the readable part; a file name is capped at 255 bytes
SLUG_HASH_HEX = 12    # 48 bits: every non-ASCII word shares the readable part "w"


def slugify(word):
    """word -> filesystem-safe slug: bounded readable part + hash suffix (D-046).
    Hash the raw word so distinct words never share a file even when their
    cleaned forms collide (rose with and without an accent, don't/dont, every
    Hangul word -> "w").
    The scheme is stored in words.slug; changing it needs a DB migration."""
    clean = re.sub(r"[^a-z0-9]+", "_", word.lower()).strip("_")
    clean = clean[:SLUG_CLEAN_MAX].rstrip("_") or "w"
    return f"{clean}_{hashlib.sha1(word.encode('utf-8')).hexdigest()[:SLUG_HASH_HEX]}"


def candidates(conn, query):
    """DB prefilter (M2): |-alternation union of per-alt candidate video ids.

    Per alternative: intersect the postings video-sets of its tokens, then -
    when the optional fts table exists - narrow by a double-quoted phrase MATCH.
    FTS is a guaranteed superset of true matches (both sides pass the same
    normalize->unicode61 transform, DESIGN.md "Data store"), so intersecting it
    never drops a hit; without fts the postings intersection alone is the same
    results with a few more blob decodes. Exactness ALWAYS comes from
    occurrences() on decoded blobs afterwards."""
    from .tokenizer import tokenize as _tok  # explicit: query uses the same fold
    from . import db as _db

    use_fts = _db.has_fts(conn)
    ids = set()
    for alt in query.split("|"):
        toks = _tok(alt)
        if not toks:
            continue
        sets = []
        for t in toks:
            row = conn.execute("SELECT id FROM words WHERE word=?", (t,)).fetchone()
            if row is None:
                sets = None  # word not in vocabulary -> this alt matches nothing
                break
            sets.append({vid for (vid,) in conn.execute(
                "SELECT video_id FROM postings WHERE word_id=?", (row[0],))})
        if not sets:
            continue
        alt_ids = set.intersection(*sets)
        if use_fts and alt_ids and len(toks) > 1:  # single word: postings is exact
            phrase = '"' + " ".join(toks) + '"'
            alt_ids &= {r[0] for r in conn.execute(
                "SELECT rowid FROM fts WHERE fts MATCH ?", (phrase,))}
        ids |= alt_ids
    return ids


def read_stopwords(path):
    return {ln.strip().lower() for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()}
