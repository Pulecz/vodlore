"""tokenizer.py - fold/split rule pinned by the shared JS-parity fixture (M2)."""

import json

from vodlore import tokenizer
from vodlore.subs import WORD_RE


def test_parity_fixture(fixtures):
    cases = json.loads((fixtures / "tokenizer_parity.json").read_text())["cases"]
    for c in cases:
        assert tokenizer.tokenize(c["input"]) == c["tokens"], c["input"]


def test_ascii_identical_to_old_word_re():
    """On pure-ASCII text the unicode rule must equal WORD_RE on lowered text -
    the property the wayword parity gate rests on."""
    samples = ["Bear Spray!", "don't stop", "12 o'clock: GO-go_go", "a\tb\nc",
               "[ __ ] -> [censored]", "it's 3x3 co-op...", "'''", "x"]
    for s in samples:
        assert tokenizer.tokenize(s) == WORD_RE.findall(s.lower()), s


def test_fold_key_only_properties():
    assert tokenizer.fold("Über") == "uber"
    assert tokenizer.fold("ß") == "ß"          # NOT casefold's 'ss' (JS parity)
    assert tokenizer.fold("don’t") == "don't"
    assert tokenizer.fold("İ") == "i"


def test_rev_constant_exists():
    assert isinstance(tokenizer.REV, int) and tokenizer.REV >= 1


def test_spelling_keeps_the_word_and_drops_the_signs_around_it():
    for raw, want in [('"Schön,', "Schön"), ("Scho\u0308n", "Schön"), ("I’m", "I'm"), ("안녕!", "안녕"),
                      ("well-known", None), ("...", None), ("[Music]", "Music")]:
        assert tokenizer.spelling(raw) == want, raw
