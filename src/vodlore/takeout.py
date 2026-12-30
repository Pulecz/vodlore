"""What the operator takes out of the site: a stretch of a stream, or a word (D-106).

Both are written in `data/overrides.toml` and stored by overrides.apply:

    blocked_words = ["Jane Doe"]
    [videos.dQw4w9WgXcQ]
    cut = ["1:02:10-1:05:00"]

They act where captions become tokens (the indexer), so search, pages, clips and supercuts
agree; the caption file itself is never changed. Titles and chapter names pass through
`clean` on export. A video remembers what was taken out of it (`videos.taken_out`), so only
videos that a changed entry touches are indexed again.

A new stream also keeps minutes back for a while, by itself (D-123): those around "hotel",
"check in" and the like, with random ones so that a hole does not point at them. In a town that
somebody comes back to they stay hidden (D-196, geo.returns). See Held.
"""

import functools, hashlib, json, math, re, secrets

from . import nights
from .tokenizer import tokenize

SPAN = re.compile(r"^\s*(\d+(?::\d{1,2}){0,2})\s*-\s*(\d+(?::\d{1,2}){0,2})\s*$")
# What people say when they want something kept out; `takeout suggest` takes another query.
ASKED = ("don't clip|dont clip|do not clip|no clip|don't post this|delete the vod|"
         "delete this vod|deleted the vod|delete that vod")


def seconds(text):
    """'1:02:10' | '62:10' | '3730' -> seconds."""
    total = 0
    for part in text.split(":"):
        total = total * 60 + int(part)
    return total


def parse_span(text):
    """'1:02:10-1:05:00' -> [3730, 3900]; ValueError says what is wrong."""
    m = SPAN.match(text) if isinstance(text, str) else None
    if not m:
        raise ValueError(f'a cut looks like "1:02:10-1:05:00", got {text!r}')
    a, b = seconds(m[1]), seconds(m[2])
    if b <= a:
        raise ValueError(f"the cut {text!r} ends before it starts")
    return [a, b]


RULE = 2                     # how a word is found; with another one, texts with a blocked word are read again
APOSTROPHES = dict.fromkeys(map(ord, "\u02b9\u02bb\u02bc\u02bd\u02ee\ua78b\ua78c"), "'")      # letters, to Unicode


def _bare(tok):
    """A word without the apostrophes around it. The tokenizer keeps them: the hotel in quotes and
    the house of James are words of their own there."""
    return tok.translate(APOSTROPHES).strip("'")


@functools.lru_cache(maxsize=None)          # one entry per distinct word, as in the tokenizer
def _forms(tok):
    """What `tok` is in a list of blocked words: itself, and without its possessive "'s"."""
    if tok.isascii() and "'" not in tok:
        return (tok,)
    bare = _bare(tok)
    return tuple({f for f in (bare, bare.removesuffix("'s").rstrip("'")) if f})


def phrases(words):
    """Blocked entries as token tuples, longest first, without empty ones."""
    return sorted({p for p in (tuple(filter(None, map(_bare, tokenize(w)))) for w in words) if p},
                  key=lambda p: (-len(p), p))


def _same(tok, want):
    """The word itself, in quotes too, or its possessive: "james" also takes out "james's" and "james'"."""
    return want in _forms(tok)


def _hits(toks, blocked):
    """(positions of `toks` that belong to a blocked phrase, the phrases found)."""
    gone, found, first = set(), set(), {}
    for p in blocked:
        first.setdefault(p[0], []).append(p)
    for i, tok in enumerate(toks):
        for p in (p for f in _forms(tok) for p in first.get(f, ())):
            if len(p) <= len(toks) - i and all(_same(toks[i + k], p[k]) for k in range(len(p))):
                gone.update(range(i, i + len(p)))
                found.add(" ".join(p))
    return gone, found


# The random button never opens a chapter with one of these words, unless `[site]
# never_random` says otherwise (D-114). Everything else on the site still shows it.
NEVER_RANDOM = ("stalker", "stalkers", "stalking", "stalked", "creep", "creeps", "creepy", "harassed", "harassing",
                "harassment", "assault", "assaulted", "attacked", "threatened", "kidnapped", "break in", "broke in")


def never_random(cfg):
    return _listed(cfg, "never_random", NEVER_RANDOM, '["stalker", "break in"]')


def not_said_most(cfg):
    """Words that stay out of "Said most" on the Words page, a first name for example."""
    return _listed(cfg, "not_said_most", (), '["alex", "sam"]')


def _listed(cfg, key, default, example):
    words = cfg.site.get(key, default)
    if not isinstance(words, (list, tuple)) or not all(isinstance(w, str) for w in words):
        raise SystemExit(f"[site] {key} must be a list of words, for example {example}")
    return phrases(words)


def names(text, words):
    """Whether `text` holds one of the `phrases`."""
    return bool(words and text and _hits(tokenize(text), words)[1])


def shut_towns(conn):
    """A function that says whether a town may not be on the site: (name, latitude, longitude) ->
    "word" for a blocked word in its name, "place" when it lies in a private place, else None.
    Confirming a town and hiding it later are two days, so every reader of the towns asks here."""
    blocked, zones = blocked_of(conn), nights.Zones(conn, nights=False)
    return lambda name, lat, lon: "word" if clean(name, blocked) != name else "place" if zones.holds_private((lon, lat)) else None


# Words that say where somebody sleeps tonight. `[site] hold_words` adds more, for a channel
# in another language or for a word of its own.
HOLD = ("hotel", "hotels", "motel", "motels", "hostel", "hostels", "airbnb", "airbnbs", "air bnb", "check in",
        "checking in", "checked in", "checkin", "reception", "lobby", "front desk", "my room", "our room",
        "room number", "guest house", "guesthouse", "ryokan", "apartment", "landlord")
HOLD_S = 60                  # the minute before and after such a word
DECOYS = 2                   # random stretches for each real one
NOT_LOOKED = '{"rev":"","spans":[]}'      # videos.held of a new stream before anybody read its words


def hotel_words(cfg=None):
    """The `phrases` of HOLD and of `[site] hold_words`."""
    return sorted({*phrases(HOLD), *(_listed(cfg, "hold_words", (), '["gasthof", "zimmer"]') if cfg else ())})


def shut(t, cuts, held, quiet=(), *texts):
    """Whether second `t` of a stream may not be on the site now: it is cut or it waits, or `texts`
    that a person wrote about it name one of `quiet` while the stream is new (D-162). `held` is None
    for a stream of which nothing waits any more, and for no other (Held.mark)."""
    return in_cut(t, _gaps(cuts, held)) or held is not None and any(names(x, quiet) for x in texts)


@functools.lru_cache(maxsize=8192)
def _gaps(cuts, held):
    """spans() read back; a page asks for the same stream at hundreds of its seconds."""
    return tuple((a, b) for a, b in json.loads(spans(cuts, held) or "[]"))


def shut_between(first, last, cuts, held):
    """Whether one of the whole seconds from `first` to `last` is cut or waits."""
    return any((x := max(first, math.ceil(a))) <= last and x < b for a, b in _gaps(cuts, held))


def chosen(conn):
    """{video id: [(from, to)]} of what a person picked: moments with their clip, challenges, confirmed counts."""
    out = {}
    for vid, t, length in conn.execute("SELECT video_id, t, COALESCE(clip, 0) FROM moments UNION SELECT video_id, t, 0 FROM challenges "
                                       "WHERE video_id IS NOT NULL AND t IS NOT NULL UNION SELECT video_id, t, 0 FROM counts ORDER BY 1, 2, 3"):
        out.setdefault(vid, []).append((t, t + length))
    return out


def _apart(a, b, others):
    return all(b < c or d < a for c, d in others)


def _free(a, b, picked):
    """Whether a stretch leaves all of these on the site. It may lie right beside one, because a real one may, too:
    a gap that is nearer than a random one ever comes would be known for a real one."""
    return all(b <= c or a >= d and a > c for c, d in picked)


class Held:
    """The minutes that wait. `fresh` = the ids of the videos that are new enough (geo.fresh), `stay` = those
    whose minutes stay hidden (geo.returns), new or not; `picked` = what no random stretch may cover (chosen).
    `videos.held` = {"rev": the words they were looked for with, "spans": [[from, to], ...]}. Every
    new stream has one, also without captions: its chapters and moments wait by it (D-182). Its
    `rev` is "" until its words were looked through.

    The random stretches are kept, never drawn anew: what two copies of the site had in common
    would be the real ones. So nothing in the row says which are which, either. One of them moves in one
    case: a person chose a moment in it. For two weeks that moment could wait, for good it can not."""

    def __init__(self, cfg, fresh, stay=(), picked=None, rng=None):
        on = cfg.site.get("hold_minutes", True)
        if not isinstance(on, bool):
            raise SystemExit(f"[site] hold_minutes must be true or false, got {on!r}")
        self.words = hotel_words(cfg)
        self.stay = set(stay) if on else set()
        self.fresh = set(fresh) | self.stay if on else set()
        self.picked = picked or {}
        self.rev = hashlib.sha1(json.dumps([RULE, self.words]).encode()).hexdigest()[:8]
        self.rng = rng or secrets.SystemRandom()

    def _rev(self, vid, spans):
        """What `held` of this video was made with: the words, and what was chosen in one of its stretches."""
        near = [p for p in self.picked.get(vid, ()) if not all(_free(*s, [p]) for s in spans)]
        return f"{self.rev}.{hashlib.sha1(json.dumps(near).encode()).hexdigest()[:6]}" if near else self.rev

    def unmarked(self, conn):
        """The new streams that nothing calls new yet."""
        return self.fresh & {vid for (vid,) in conn.execute("SELECT id FROM videos WHERE held IS NULL")}

    def mark(self, conn):
        """Call every new stream new, and those without words not new any more when their time has come;
        one with words is read again for that (due)."""
        conn.executemany("UPDATE videos SET held=? WHERE id=?", [(NOT_LOOKED, vid) for vid in sorted(self.unmarked(conn))])
        past = [(vid,) for (vid,) in conn.execute("SELECT id FROM videos WHERE held IS NOT NULL AND "
                                                  "NOT (indexed_at IS NOT NULL AND subs_status IS 'fetched')") if vid not in self.fresh]
        conn.executemany("UPDATE videos SET held=NULL, export_dirty=1 WHERE id=?", past)

    def due(self, conn, shows=False):
        """(ids to look through, ids whose minutes may show again) among the indexed videos. `shows`: only
        those that show what they should not; a new moment in a random stretch is no reason to stop."""
        look, free = set(), set()
        for vid, held in conn.execute("SELECT id, held FROM videos WHERE indexed_at IS NOT NULL "
                                      "AND subs_status='fetched'").fetchall():
            if vid not in self.fresh:
                if held is not None:
                    free.add(vid)
            elif held is None or (was := json.loads(held))["rev"] != self._rev(vid, was["spans"]) and not (shows and was["rev"].split(".")[0] == self.rev):
                look.add(vid)
        return look, free

    def make(self, vid, words, duration, old=None):
        """What `videos.held` has to say, None when nothing waits. `words` = [(seconds, raw)]."""
        if vid not in self.fresh:
            return None
        spans = json.loads(old)["spans"] if old else []
        flat = [(t, tok) for t, raw in words for tok in tokenize(raw)]
        gone, _ = _hits([tok for _, tok in flat], self.words)
        real = []
        for t in sorted({flat[i][0] for i in gone}):
            a, b = max(0, int(t) - HOLD_S), int(t) + 1 + HOLD_S
            if real and a <= real[-1][1]:
                real[-1][1] = b
            else:
                real.append([a, b])
        picked = self.picked.get(vid, ())
        moved = [s for s in spans if not _free(*s, picked) and _apart(*s, real)]
        spans, new = [s for s in spans if s not in moved], []
        for a, b in real:
            if any(c <= a and b <= d for c, d in spans):
                continue
            # one that touches an older one is one gap with it, so the random ones get that length (never two)
            while near := [s for s in spans if s[0] <= b and a <= s[1]]:
                a, b = min(a, *(s[0] for s in near)), max(b, *(s[1] for s in near))
                spans, new = [s for s in spans if s not in near], [s for s in new if s not in near]
            spans.append([a, b])
            new.append([a, b])
        end = max(int(duration or 0), int(words[-1][0]) if words else 0)
        for a, b in [*new * DECOYS, *moved]:
            for _ in range(200):                  # a full video has no room left: then fewer
                x = self.rng.randint(0, max(0, end - (b - a)))
                if _apart(x, x + b - a, spans) and _free(x, x + b - a, picked):
                    spans.append([x, x + b - a])
                    break
        return json.dumps({"rev": self._rev(vid, spans), "spans": sorted(spans)}, separators=(",", ":"))


def spans(cuts, held):
    """The stretches of `videos.cuts` and `videos.held` together, as stored: JSON or None."""
    wait = json.loads(held)["spans"] if held else []
    return json.dumps(sorted(json.loads(cuts or "[]") + wait), separators=(",", ":")) if wait else cuts


def less(ranges, gaps):
    """[(from, to)] without what lies in one of `gaps`; a range with a gap in it becomes two."""
    out = []
    for a, b in ranges:
        for x, y in sorted(gaps):
            if x < b and a < y:
                if a < x:
                    out.append((a, x))
                a = max(a, y)
        if a < b:
            out.append((a, b))
    return out


def in_cut(t, cuts):
    return any(a <= t < b for a, b in cuts)


def apply(words, cuts, blocked):
    """(words left, blocked phrases found). `words` = [(seconds, raw)]; raw is one word, or a
    whole line from a hand-edited SRT. Such a line has one time for all its words, so it goes
    as a whole when it reaches into a cut."""
    if cuts:
        kept = []
        for i, (t, raw) in enumerate(words):
            n = len(raw.split())
            end = t if n < 2 else t + 1 + 0.6 * n    # how long the line is spoken, at most
            if i + 1 < len(words):
                end = min(end, words[i + 1][0])
            if not any(a <= t < b or t < a < end for a, b in cuts):
                kept.append((t, raw))
        words = kept
    if not blocked:
        return words, set()
    pieces = []                                  # (index of the entry, piece, its tokens)
    for i, (_, raw) in enumerate(words):
        for piece in re.findall(r"\s*\S+", raw):
            pieces.append((i, piece, tokenize(piece)))
    flat = [(n, tok) for n, (_, _, toks) in enumerate(pieces) for tok in toks]
    gone, found = _hits([tok for _, tok in flat], blocked)
    if not found:
        return words, found
    drop = {flat[k][0] for k in gone}
    left = {}
    for n, (i, piece, _) in enumerate(pieces):
        if n not in drop:
            left.setdefault(i, []).append(piece)
    return [(t, "".join(left[i])) for i, (t, _) in enumerate(words) if i in left], found


def clean(text, blocked):
    """A title or chapter name without its blocked words."""
    if not text or not blocked:
        return text
    left, found = apply([(0, text)], [], blocked)
    return " ".join(left[0][1].split()) if found and left else "" if found else text


def blocked_of(conn):
    return phrases(w for (w,) in conn.execute("SELECT word FROM blocked_words"))


def record(cuts, blocked, found, counts):
    """The JSON kept per video: its cuts, the phrases taken out, and those whose words all
    occur without forming the phrase (so they are not looked for again on every run)."""
    have = {f for tok in counts for f in _forms(tok)} if blocked else ()
    miss = [" ".join(p) for p in blocked if " ".join(p) not in found and all(w in have for w in p)]
    if not (cuts or found or miss):
        return None
    return json.dumps({"rule": RULE, "cut": cuts, "hit": sorted(found), "miss": sorted(miss)},
                      separators=(",", ":"), ensure_ascii=False)


def pending(conn):
    """Ids of indexed videos whose index does not yet carry the current entries."""
    blocked = blocked_of(conn)
    now = {" ".join(p) for p in blocked}
    out, known = set(), {}
    for vid, cuts, taken in conn.execute(
            "SELECT id, cuts, taken_out FROM videos WHERE indexed_at IS NOT NULL "
            "AND subs_status='fetched' AND (cuts IS NOT NULL OR taken_out IS NOT NULL)"):
        t = json.loads(taken) if taken else {"cut": [], "hit": [], "miss": []}
        known[vid] = set(t["hit"]) | set(t["miss"]) if t.get("rule") == RULE else set()
        if json.loads(cuts or "[]") != t["cut"] or set(t["hit"]) - now:
            out.add(vid)
    for p in blocked:
        sets = [{v for i, word in conn.execute("SELECT id, word FROM words WHERE instr(word, ?)", (max(w.split("'"), key=len),)).fetchall()
                 if _same(word, w) for (v,) in conn.execute("SELECT video_id FROM postings WHERE word_id=?", (i,))} for w in p]
        out |= {v for v in set.intersection(*sets) if " ".join(p) not in known.get(v, ())}
    return out


def asks(conn, query=None, before=30, after=15):
    """[{video, title, date, t, from, to, text}]: the minutes where somebody asks to keep
    something out and that are not out yet."""
    from . import tokens
    from .search import candidates, context, occurrences
    out, query = [], query or ASKED
    found = candidates(conn, query)
    for vid, yid, title, date, cuts in conn.execute(
            "SELECT id, youtube_id, COALESCE(title_override, title), COALESCE(date_override, stream_date) d, cuts FROM videos "
            "WHERE off_site=0 ORDER BY d IS NULL, d, id").fetchall():
        if vid not in found:
            continue
        (blob,) = conn.execute("SELECT blob FROM tokens WHERE video_id=?", (vid,)).fetchone()
        words = tokens.decode(blob)
        for s, e in occurrences(words, query):
            if in_cut(s, json.loads(cuts or "[]")):
                continue
            out.append({"video": yid, "title": title, "date": date, "t": s, "from": max(0, int(s) - before), "to": int(e) + after,
                        "text": context(words, s, e, 6)})
    return out


def suggest(conn, query=None, before=30, after=15):
    """Print asks(), each with the line to paste into overrides.toml. Returns how many."""
    from .subs import fmt_ts
    n = 0
    for m in asks(conn, query, before, after):
        print(f"{m['date'] or 'undated'}  https://youtu.be/{m['video']}?t={m['from']}\n"
              f"  {m['text']}\n"
              f"  [videos.{m['video']}]\n  cut = [\"{clock(m['from'])}-{clock(m['to'])}\"]")
        n += 1
    print(f"{n} place(s); listen first, then paste into data/overrides.toml what should go "
          f"({fmt_ts(before)[3:8]} before, {fmt_ts(after)[3:8]} after)")
    return n


def clock(s):
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"
