"""What the Words page offers before a search, data/words/top.json (T-063, DESIGN section 14):

    {"words": 12345678, "different": 98765, "most": [["boat", 7675], ...],
     "try": [{"q": "boat", "n": 7675, "in": 959, "v": 12, "t": 3601, "text": "is that a boat over there"},
             {"q": "thank you so much", "v": ...}, {"q": "path|castle", "v": ...}]}

"Said most" has no list of filler words, which would need one for each language. A word that
half of the streams say is a filler here, and a word that hardly any stream says is the noise of
one odd evening.

The three examples are one word, words in a row, and one or the other. They come from the archive itself, or
from `[site] try`, so each of them finds something: with it goes one line where it was said, of the newest
stream with a picture, for the page to play (D-205). A sentence has no number, which would take minutes to count.
"""

from collections import Counter, defaultdict

from . import takeout, tokens, ui
from .report import EFF_DATE
from .search import candidates, occurrences
from .tokenizer import keys, spelling

NEWEST = 40                     # streams that say how a word is written, and give the sentence
SMALL_SHARE = 0.02              # written small this often: its capital is only a sentence's beginning
SHOWN = 24
LEAST, MOST = 0.05, 0.5         # of the streams with words
YOUNG = 20                      # fewer streams have no shares: 5 % of them is not one stream
FEW = 5                         # fewer words than this left over: no limits either
TRIED = 5000                    # the most frequent words that are looked at
SENTENCE = (4, 6)               # words
PAUSE = 2.0                     # seconds without a word end a run of words
LINE, ENOUGH = (5, 16), 9       # words of the line that an example plays; it grows until it has so many
LOOKED = 40                     # streams that are read for it, the newest first
ENDS = ".?!\u3002\uff1f\uff01"


def newest_talk(conn):
    """[[(seconds, raw), ...], ...] of the newest streams."""
    return [tokens.decode(blob) for (blob,) in conn.execute(
        f"SELECT t.blob FROM tokens t JOIN videos v ON v.id = t.video_id WHERE v.off_site=0 "
        f"ORDER BY {EFF_DATE} DESC, v.id DESC LIMIT ?", (NEWEST,))]


def spellings(talk):
    """`{word: how it is usually written}` from `newest_talk`; None for a mark that the
    captions put in brackets ([Music]) and nobody said. The keys are folded (`schon`, `i'm`),
    which is right for finding a word and wrong for showing it. A capital counts only when
    the word is almost never written small: captions begin sentences with one."""
    raws = Counter()
    for words in talk:
        raws.update(part for _, raw in words for part in raw.split())      # .srt: whole lines
    forms, marks, said = defaultdict(Counter), Counter(), Counter()
    for raw, n in raws.items():
        for key in keys(raw):
            said[key] += n
            if raw.startswith("[") or raw.endswith("]"):
                marks[key] += n
        if form := spelling(raw):
            forms[keys(raw)[0]][form] += n

    def usual(counts):
        small = Counter()
        for form, n in counts.items():
            small[form.lower()] += n
        best = max(small, key=lambda f: (small[f], f))
        if counts[best] >= SMALL_SHARE * small[best]:
            return best
        return max((f for f in counts if f.lower() == best), key=lambda f: (counts[f], f))
    out = {key: usual(counts) for key, counts in forms.items()}
    return out | {key: None for key, n in marks.items() if 2 * n > said[key]}


def sentence(talk, stopwords, quiet, written):
    """The sentence said in most of the streams, or without full stops in the captions the most
    common run of words; None when nothing comes back in a second stream. It is a plain one,
    "thank you so much": the sentences that belong to one archive are song lines and bots."""
    whole, runs = defaultdict(set), defaultdict(set)
    least, most = SENTENCE
    for n, words in enumerate(talk):
        now, good, run, last = [], True, [], 0.0
        for t, raw in words:
            for part in raw.split():
                found = keys(part)
                if not found or "[" in part or "]" in part:
                    now, good, run = [], not found and good, []
                    continue
                if t - last > PAUSE:
                    run = []
                last = t
                now.extend(found)
                run = [*run, *found][-least:]
                if len(run) == least:
                    runs[tuple(run)].add(n)
                if part[-1] in ENDS:
                    if good and least <= len(now) <= most:
                        whole[tuple(now)].add(n)
                    now, good = [], True
    for found in (whole, runs):
        fit = [(len(streams), len(s), s) for s, streams in found.items() if len(streams) > 1 and len(set(s)) == len(s)
               and any(w not in stopwords for w in s) and not takeout.names(" ".join(s), quiet)]
        if fit:
            best = min(fit, key=lambda f: (-f[0], -f[1], f[2]))[2]
            return _as_said(talk, best, written)
    return None


def _as_said(talk, wanted, written):
    """The sentence as its own captions spell it: folded, two Japanese syllables are one key. Its
    capitals are the usual ones of each word, or the first word would always have one."""
    forms = [Counter() for _ in wanted]
    for words in talk:
        flat = [(k, part) for _, raw in words for part in raw.split() for k in keys(part)]
        for i in range(len(flat) - len(wanted) + 1):
            if flat[i][0] == wanted[0] and tuple(k for k, _ in flat[i:i + len(wanted)]) == wanted:
                for count, (k, part) in zip(forms, flat[i:]):
                    count[(spelling(part) or k).lower()] += 1
    out = []
    for word, count in zip(wanted, forms):
        form = max(count, key=lambda f: (count[f], f))
        usual = written.get(word) or word
        out.append(usual if usual.lower() == form else form)
    return " ".join(out)


def kind(query):
    """Which of the three examples a query is: 0 one word, 1 words in a row, 2 one or the other."""
    parts = [p for p in query.split("|") if keys(p)]
    return 2 if len(parts) > 1 else int(bool(parts) and len(keys(parts[0])) > 1)


def own_tries(site):
    """`[site] try`, the operator's own examples; SystemExit on what is none."""
    wanted = site.get("try", [])
    if not isinstance(wanted, list) or not all(isinstance(q, str) and keys(q) and q.isprintable() and len(q) <= 60 for q in wanted) or len({kind(q) for q in wanted}) < len(wanted):
        raise SystemExit("vodlore.toml: site.try is a list of at most three examples: one word, words in a row, two with a | between them; "
                         'for example try = ["ferry", "your mom", "goat|ferry"]')
    return {kind(q): q for q in wanted}


def _line(words, start, end):
    """What was said around a match, up to the next pause on each side."""
    first = next(i for i, (t, _) in enumerate(words) if t >= start)
    last = max(i for i, (t, _) in enumerate(words) if t < end)
    said, size = [words[i][1].strip() for i in range(first, last + 1)], lambda: sum(len(x.split()) for x in said)
    more = True
    while more and size() < ENOUGH:
        more = False
        if last + 1 < len(words) and words[last + 1][0] - words[last][0] <= PAUSE:
            last, more = last + 1, True
            said.append(words[last][1].strip())
        if first and size() < ENOUGH and words[first][0] - words[first - 1][0] <= PAUSE:
            first, more = first - 1, True
            said.insert(0, words[first][1].strip())
    return " ".join(said)


def example(conn, query, quiet, pictured, live, shown=()):
    """{v, t, text}: a line where it was said, {} when no line is one to show, None when no stream says it. `quiet` as in
    build, `pictured` = the videos with a picture: they come first, `live` = those that play,
    `shown` = the videos of the examples before it: another one is better."""
    found, said = candidates(conn, query), None
    newest = [v for (v,) in conn.execute("SELECT v.id FROM videos v JOIN tokens t ON t.video_id=v.id WHERE v.off_site=0 "       # one without its text is still in postings
                                         f"ORDER BY {EFF_DATE} DESC, v.id DESC") if v in found and v in live]
    for vid in sorted(newest, key=lambda v: (v not in pictured, v in shown))[:LOOKED]:
        (blob,) = conn.execute("SELECT blob FROM tokens WHERE video_id=?", (vid,)).fetchone()
        words = tokens.decode(blob)
        for start, end in occurrences(words, query):
            text, said = _line(words, start, end), {}
            if LINE[0] <= len(text.split()) <= LINE[1] and "[" not in text and not takeout.names(text, quiet):
                return {"v": vid, "t": int(start), "text": text}
    return said


def build(conn, entries, stats, stopwords, quiet, tries=None, pictured=()):
    """`entries` = [(word, times, word id)] without the stopwords; `stats` = data/stats.json.
    `quiet` = the `phrases` that never come up unasked: [site] never_random, not_said_most, the hotel words.
    `tries` = own_tries(), `pictured` = the videos with a picture."""
    talk = newest_talk(conn)
    written = spellings(talk)
    (streams,) = conn.execute("SELECT count(*) FROM tokens t JOIN videos v ON v.id=t.video_id "
                              "WHERE v.off_site=0 AND t.n_tokens > 0").fetchone()
    top = []
    for word, n, wid in sorted(entries, key=lambda e: (-e[1], e[0]))[:TRIED]:
        shown = written.get(word, word)
        if shown and not (word.isascii() and len(word) == 1) and not word.isdigit() and not takeout.names(word, quiet):
            top.append((shown, n, wid))

    def videos(wid):
        return conn.execute("SELECT count(*) FROM postings p JOIN videos v ON v.id=p.video_id "
                            "WHERE p.word_id=? AND v.off_site=0", (wid,)).fetchone()[0]
    most = []
    for shown, n, wid in top:
        if LEAST * streams <= videos(wid) < MOST * streams:
            most.append((shown, n, wid))
            if len(most) == SHOWN:
                break
    if streams < YOUNG or len(most) < FEW:
        most = top[:SHOWN]
    out = {"words": stats["words"], "different": stats["different"], "most": [[s, n] for s, n, _ in most]}
    plain = [m for m in most if m[0] == m[0].lower()] or most       # a capital may be somebody's name
    wanted = {0: plain[0][0] if plain else None, 1: sentence(talk, stopwords, quiet, written), 2: f"{plain[1][0]}|{plain[2][0]}" if len(plain) > 2 else None}
    live, shown = {v for (v,) in conn.execute("SELECT id FROM videos WHERE yt_removed_at IS NULL")}, []
    for n, q in sorted((wanted | (tries or {})).items()):
        line = q and example(conn, q, quiet, pictured, live, {e.get("v") for e in shown})
        if q and line is None and tries and n in tries:
            ui.warn(f"vodlore.toml: site.try: {q!r} was never said in a stream of this site. The page has no such example.")
        if q and line is not None:
            entry = next((e for e in entries if n == 0 and e[0] == keys(q)[0]), None)
            shown.append({"q": q} | ({"n": entry[1], "in": videos(entry[2])} if entry else {}) | line)
    if shown:
        out["try"] = shown
    return out
