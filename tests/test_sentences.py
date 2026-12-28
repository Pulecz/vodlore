"""A sentence found from the moments of one of its words (D-117). Python makes the moments and
counts the truth; tests/js/sentences.test.js finds the sentences in them with the page's own
code. The shared file is made here from a seed and pinned, so both sides read the same cases."""

import json, random

import pytest

from vodlore.search import AROUND_WORDS, Around, occurrences
from vodlore.tokenizer import tokenize

SENTENCES = ["end of the road", "the end", "the end of the", "no no", "no no no", "of the", "road", "the road the",
             "end of the road no end of", "no end of the end of the road", "of the road", "the end the end"]


def streams():
    """Few words, many repeats, and every kind of time: fast speech, pauses, two words at once,
    a sign without a word, whole lines."""
    rnd = random.Random(117)
    out = []
    for lines in (False, False, True):
        t, words = 0.0, []
        for _ in range(170):
            t += rnd.choice([0, 0.08, 0.2, 0.2, 0.3, 0.3, 0.45, 0.8, 1.6, 9.0])
            n = rnd.choice([1, 1, 2, 5, 9]) if lines else 1
            raw = " ".join(rnd.choice(["The", "end", "end.", "of", "of", "the", "the", "road,", "road", "no", "No!"]) for _ in range(n))
            words.append((round(t, 3), rnd.choice([raw, raw, raw, raw, raw, raw, ">>"])))
        out.append(words)
    return out


def made():
    cases = []
    for words in streams():
        around, moments = Around(words), []
        for i, (t, _) in enumerate(words):
            moments += [[tok, round(t * 10), ctx, nth] for tok, ctx, nth in around.moments(i)]
        cases.append({"moments": moments, "times": {s: len(list(occurrences(words, s))) for s in SENTENCES}})
    return cases


def written(cases):
    """The file's text, some moments on a line, so that a person can read it."""
    def lines(case):
        rows = [json.dumps(m, separators=(",", ":")) for m in case["moments"]]
        few = [",".join(rows[i:i + 4]) for i in range(0, len(rows), 4)]
        rest = {k: v for k, v in case.items() if k != "moments"}
        return json.dumps(rest)[:-1] + ", \"moments\": [\n" + ",\n".join(few) + "\n]}"
    return "{\"_comment\": \"made by tests/test_sentences.py\", \"cases\": [\n" + ",\n".join(map(lines, cases)) + "\n]}\n"


def test_the_shared_file_is_what_the_export_makes(fixtures):
    pinned = json.loads((fixtures / "sentences_parity.json").read_text())
    assert pinned["cases"] == made(), "after a wanted change: uv run python tests/test_sentences.py"


def test_a_moment_carries_enough_words_and_says_which_one_it_is():
    for words in streams():
        around = Around(words)
        flat = [k for _, raw in words for k in tokenize(raw)]
        at = 0
        for i in range(len(words)):
            for tok, ctx, nth in around.moments(i):
                got = tokenize(ctx)
                here = [j for j, w in enumerate(got) if w == tok][nth]
                assert here >= min(AROUND_WORDS, at) and len(got) - here - 1 >= min(AROUND_WORDS, len(flat) - at - 1)
                assert got == flat[at - here:at - here + len(got)], "the words around are the stream's own, in place"
                at += 1
        assert at == len(flat)


@pytest.mark.parametrize("query, words, found", [
    ("no no", "no no no", [(0.0, 1.4)]),                          # a match ends before the next begins
    ("shut up|shut", "shut up shut", [(0.0, 1.4), (2.0, 2.4)]),       # the longest wins where both stand
    ("b c|a b", "a b c", [(0.0, 1.4)]),
    ("a|a b c", "a b a b c", [(0.0, 0.4), (2.0, 4.4)]),
    ("x", "a b", []),
    ("|", "a b", []),
])
def test_occurrences_from_left_to_right(query, words, found):
    assert list(occurrences([(float(i), w) for i, w in enumerate(words.split())], query)) == found


if __name__ == "__main__":
    from pathlib import Path
    path = Path(__file__).parent / "fixtures" / "sentences_parity.json"
    path.write_text(written(made()))
    print(path, path.stat().st_size)
