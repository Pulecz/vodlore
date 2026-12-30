"""Per-video token-stream blob codec (M2) - zlib(json [[t_ms, raw], ...]).

The blob is the post-parse_sub stream, cache keyed by subs_sha1 + parse_fp
(DESIGN.md "Data store"). decode() returns the same [(seconds, raw), ...] shape
parse_sub emits, so occurrences()/context() run unchanged on decoded blobs.
Times stored as int milliseconds (byte-stable JSON; float seconds round-trip
through repr differently across values).
"""

import json, zlib

MOST = 16 << 20                 # bytes of one packed text when it is unpacked; the words of a stream of a whole day have about 2 MB


class Broken(ValueError):
    """What a database holds is no packed text of this program. cli.main says it in one line."""


def unpack(blob):
    """The bytes in a packed text. A small one can hold gigabytes, and searching asks nobody whose archive it is (D-199)."""
    d = zlib.decompressobj()
    try:
        text = d.decompress(blob, MOST)
    except (TypeError, zlib.error) as e:
        raise Broken(f"the words of a stream can not be unpacked - {e}") from e
    if d.unconsumed_tail or not d.eof:
        raise Broken(f"the words of a stream are cut off, or more than {MOST >> 20} MB. Is this archive from somebody else?")
    return text


def loads(blob):
    """The JSON in a packed text."""
    try:
        return json.loads(unpack(blob))
    except RecursionError as e:
        raise Broken("the words of a stream are nested without an end") from e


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
    return loads(blob)
