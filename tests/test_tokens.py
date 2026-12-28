"""tokens.py blob codec - round-trip, precision, determinism (M2)."""

from vodlore import tokens


def test_roundtrip():
    words = [(0.0, "hello"), (1.234, "wörld"), (2.5, "[censored]"), (3.0, "안녕")]
    out = tokens.decode(tokens.encode(words))
    assert out == words


def test_ms_precision_rounding():
    # sub-ms times round to the nearest ms; typical sub timings are ms-exact
    (t, _), = tokens.decode(tokens.encode([(1.2345, "x")]))
    assert t == 1.234 or t == 1.235


def test_deterministic_bytes():
    words = [(0.5, "a"), (1.0, "b")]
    assert tokens.encode(words) == tokens.encode(words)


def test_empty_stream():
    assert tokens.decode(tokens.encode([])) == []
