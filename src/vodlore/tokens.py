"""Per-video token-stream blob codec (M2) - zlib(json [[t_ms, raw], ...]).

The blob is the post-parse_sub stream, cache keyed by subs_sha1 + parse_fp
(DESIGN.md "Data store"). decode() returns the same [(seconds, raw), ...] shape
parse_sub emits, so occurrences()/context() run unchanged on decoded blobs.
Times stored as int milliseconds (byte-stable JSON; float seconds round-trip
through repr differently across values).
"""

import json, zlib


def encode(words):
    """[(start_seconds, raw), ...] -> compressed blob."""
    payload = [[round(t * 1000), raw] for t, raw in words]
    return zlib.compress(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def decode(blob):
    """Compressed blob -> [(start_seconds, raw), ...]."""
    return [(t_ms / 1000, raw) for t_ms, raw in milliseconds(blob)]


def milliseconds(blob):
    """[[t_ms, raw], ...] as it is kept: half the time of decode(), for whoever reads every stream."""
    return json.loads(zlib.decompress(blob))
