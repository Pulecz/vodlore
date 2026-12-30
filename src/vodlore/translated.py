"""Translated tracks in search and on the site (T-033, D-093).

`import_all` (part of `vodlore index`) reads `data/translated/<id>.<lang>.srt` into tables of
their own. The word index never sees them: a count of what was said stays a count of what was
said. A line leaves with what was taken out (D-106): when it reaches into a cut, when it holds
a blocked word, and when the original under it lost a word, because a blocked name comes back
from a translation in another spelling."""

import bisect, hashlib, json, re, zlib
from collections import Counter
from pathlib import Path

from . import archive, fixes, takeout
from .search import occurrences
from .subs import BadSubs, parse_sub, srt_cues, track_lang
from .tokenizer import REV, tokenize
from .translate import DIR
from .ui import console, warn

NAME = re.compile(r"^([\w-]+)\.([A-Za-z0-9-]+)$")     # <youtube id>.<lang>
ROUND = 0.002                                         # a cue's time is written in milliseconds
RULES = 2                                             # a change of _lines reads every file again
OTHER_SCRIPT = {"ar", "hi", "ja", "ko", "ru", "th", "uk", "zh"}


def _state(subs_sha1, cuts, blocked, by_hand=None):
    """What a row was made from, apart from its own file; the export compares it."""
    more = [*([json.loads(by_hand)["sha"]] if by_hand else ()), *([takeout.RULE] if blocked else ())]
    return hashlib.sha1(json.dumps([RULES, REV, subs_sha1, cuts, blocked, *more]).encode()).hexdigest()


def import_all(conn, cfg, root):
    """Bring the tables in line with the files. Returns how many tracks changed."""
    root, blocked = Path(root), takeout.blocked_of(conn)
    have = {(v, lang): (sha, state) for v, lang, sha, state in conn.execute(
        "SELECT video_id, lang, file_sha1, state FROM tr_tokens")}
    found, changed, n = set(), 0, 0
    for p in sorted((root / DIR).glob("*.srt")):
        m = NAME.match(p.stem)
        row = m and conn.execute("SELECT id, subs_path, subs_sha1, cuts, held, fixes FROM videos WHERE "
                                 "youtube_id=? AND indexed_at IS NOT NULL", (m[1],)).fetchone()
        if not row:
            continue
        vid, subs_path, subs_sha1, cuts, held, by_hand = row
        cuts = takeout.spans(cuts, held)
        key, sha = (vid, m[2]), hashlib.sha1(p.read_bytes()).hexdigest()
        found.add(key)
        state = _state(subs_sha1, cuts, blocked, by_hand)
        if have.get(key) == (sha, state):
            continue
        try:
            said, cues = parse_sub(archive.own_file(root, subs_path), cfg.collapse_gap, cfg.censor_token), srt_cues(p, cfg.censor_token)
        except (OSError, BadSubs) as e:                # nobody knows what must go from it: not on the site until it is repaired
            found.discard(key)
            warn(f"{p.name}: it or its original {e.strerror if isinstance(e, OSError) else e} - left out for now")
            continue
        if by_hand:                                    # beside the translation stands what was said
            said, _ = fixes.apply(said, [fixes.Fix(*f) for f in json.loads(by_hand)["fixes"]])
        lines = _lines(cues, said,
                       json.loads(cuts or "[]"), blocked,
                       mixed=m[2] == "en" and track_lang(subs_path) in OTHER_SCRIPT)
        words = Counter(w for line in lines for w in set(tokenize(line[2])))
        with conn:
            _drop(conn, *key)
            conn.execute("INSERT INTO tr_tokens (video_id, lang, file_sha1, state, lines, blob) "
                         "VALUES (?,?,?,?,?,?)", (*key, sha, state, len(lines), zlib.compress(
                             json.dumps(lines, ensure_ascii=False, separators=(",", ":")).encode())))
            conn.executemany("INSERT INTO tr_postings (lang, word, video_id, n) VALUES (?,?,?,?)",
                             ((m[2], w, vid, k) for w, k in words.items()))
        changed, n = changed + 1, n + len(lines)
    for key in have.keys() - found:
        with conn:
            _drop(conn, *key)
        changed += 1
    if changed:
        console.print(f"index: {changed} translated track(s) changed, {n} lines read")
    return changed


def _drop(conn, vid, lang):
    conn.execute("DELETE FROM tr_postings WHERE lang=? AND video_id=?", (lang, vid))
    conn.execute("DELETE FROM tr_tokens WHERE lang=? AND video_id=?", (lang, vid))


def _lines(cues, said, cuts, blocked, mixed=False):
    """[[from, to, translated, original]], times in tenths of a second. A line the program
    left as it was is not listed: it was said, and the word index has it. `mixed`: an English
    line in a stream of another script was said in English too, and the program only tidied
    it ("seres have you seen" became "series have you seen")."""
    kept, _ = takeout.apply(said, cuts, blocked)
    gone = sorted(t for t, _ in (Counter(said) - Counter(kept)))
    starts = [t for t, _ in kept]
    out = []
    for a, b, text in cues:
        lost = bisect.bisect_left(gone, a - ROUND) < bisect.bisect_left(gone, b - ROUND)
        if (lost or any(x < b and a < y for x, y in cuts)
                or takeout.apply([(a, text)], [], blocked)[1]):
            continue
        words = kept[bisect.bisect_left(starts, a - ROUND):bisect.bisect_left(starts, b - ROUND)]
        original = " ".join(" ".join(raw for _, raw in words).split())
        english = mixed and original and not any(c.isalpha() and c > "\u024f" for c in original)
        if not english and tokenize(text) != tokenize(original):
            out.append([round(a * 10), round(b * 10), " ".join(text.split()), original])
    return out


def pending(conn):
    """How many tracks were read before the last change of a takeout or an original."""
    blocked = takeout.blocked_of(conn)
    return sum(state != _state(sha, takeout.spans(cuts, held), blocked, by_hand) for state, sha, cuts, held, by_hand in conn.execute(
        "SELECT t.state, v.subs_sha1, v.cuts, v.held, v.fixes FROM tr_tokens t JOIN videos v ON v.id=t.video_id"))


def candidates(conn, lang, query):
    """Ids of the videos whose translation has every word of one of the `|` alternatives."""
    out = set()
    for toks in filter(None, map(tokenize, query.split("|"))):
        out |= set.intersection(*({v for (v,) in conn.execute(
            "SELECT video_id FROM tr_postings WHERE lang=? AND word=?", (lang, t))} for t in toks))
    return out


def matches(conn, vid, lang, query):
    """The lines of one video that hold the query: [(seconds, translated, original)]."""
    (blob,) = conn.execute("SELECT blob FROM tr_tokens WHERE video_id=? AND lang=?",
                           (vid, lang)).fetchone()
    return [(a / 10, text, original) for a, _, text, original in json.loads(zlib.decompress(blob))
            if next(occurrences([(0, text)], query), None)]


def of_site(conn):
    """{lang: [video ids]} of what the site may show."""
    out = {}
    for lang, vid in conn.execute("SELECT t.lang, t.video_id FROM tr_tokens t JOIN videos v ON "
                                  "v.id=t.video_id WHERE v.off_site=0 AND t.lines>0 ORDER BY 1, 2"):
        out.setdefault(lang, []).append(vid)
    return out


def rev(conn):
    """A key of all that emit would write, None for nothing; `update` compares it with the
    site's. Not `export_dirty`: that writes every word of the video again (8,903 words for
    three streams) though no count changed."""
    rows = conn.execute("SELECT t.lang, t.video_id, t.file_sha1, t.state FROM tr_tokens t JOIN videos v "
                        "ON v.id=t.video_id WHERE v.off_site=0 AND t.lines>0 ORDER BY 1, 2").fetchall()
    return hashlib.sha1(json.dumps(rows).encode()).hexdigest()[:12] if rows else None


def emit(conn, w, stopset, emit_shards):
    """data/tr/<lang>/: each video's lines, and which videos have a word. Every run writes
    all of them through the sha gate. Returns the languages."""
    shown = of_site(conn)
    for lang, vids in shown.items():
        for vid in vids:
            (blob,) = conn.execute("SELECT blob FROM tr_tokens WHERE video_id=? AND lang=?",
                                   (vid, lang)).fetchone()
            w.emit(f"data/tr/{lang}/{vid}.json", zlib.decompress(blob))
        ok, words = set(vids), {}
        for word, vid in conn.execute("SELECT word, video_id FROM tr_postings WHERE lang=? "
                                      "ORDER BY word, video_id", (lang,)):
            if vid in ok and word not in stopset:
                words.setdefault(word, []).append(vid)
        emit_shards(w, f"data/tr/{lang}/", words)
    return list(shown)
