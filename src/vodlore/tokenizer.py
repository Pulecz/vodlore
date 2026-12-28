"""The tokenizer (DESIGN.md "Tokenizer", rev 8) - single owner of the fold+split
rule; site/wordlib.js mirrors it EXACTLY (shared fixture:
tests/fixtures/tokenizer_parity.json, run by pytest AND deno).

Invariant: page tokenizer == CLI tokenizer, or page counts != CLI counts.
Rule changes bump REV (part of parse_fp -> auto-reindex) and require a slug/
export review. Fold uses lower(), NOT casefold(): casefold('ß')='ss' while JS
toLowerCase keeps 'ß' - the runtimes must fold byte-identically.
"""

import functools, unicodedata

REV = 1


def fold(s):
    """Word-key normalization: ’->', lower, NFKD, strip combining marks, NFC.
    The final NFC recompose matters for Hangul: NFKD splits 안 into conjoining
    jamo - visually identical, byte-different - and word keys must be stable
    bytes. Applied to word KEYS only - contexts/blobs keep raw text."""
    s = unicodedata.normalize("NFKD", s.replace("’", "'").lower())
    s = "".join(c for c in s if not unicodedata.category(c).startswith("M"))
    return unicodedata.normalize("NFC", s)


def spelling(raw):
    """The one word in a raw token as it was written, or None when it holds none or several:
    '"Schön,' -> 'Schön'. Capitals and accents stay, the signs around the word go."""
    s = unicodedata.normalize("NFC", raw.replace("’", "'"))
    ends = [i for i, c in enumerate(s) if _is_word_char(c) or unicodedata.category(c)[0] == "M"]
    s = s[ends[0]:ends[-1] + 1] if ends else ""
    return s if len(tokenize(s)) == 1 else None


@functools.lru_cache(maxsize=None)  # few thousand distinct chars in practice
def _is_word_char(c):
    return c == "'" or unicodedata.category(c)[0] in "LN"


@functools.lru_cache(maxsize=None)  # one entry per distinct raw caption word
def keys(raw):
    """tokenize() of a raw caption word, remembered: an archive says the same words again."""
    return tuple(tokenize(raw))


def tokenize(s):
    """Folded string -> word keys: maximal runs of Letter/Number/'-chars.
    On pure-ASCII input this equals the old WORD_RE [0-9a-z']+ on lowered text
    (pinned by the wayword parity gate)."""
    out, cur = [], []
    for c in fold(s):
        if _is_word_char(c):
            cur.append(c)
        elif cur:
            out.append("".join(cur))
            cur = []
    if cur:
        out.append("".join(cur))
    return out
