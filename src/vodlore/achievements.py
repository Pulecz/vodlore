"""Achievements (T-044, D-102): what the confirmed visits add up to. The rules are data, in
achievements.toml beside this file and in the archive's `data/diary/achievements.toml`; each one
that is reached names the stream that completed it."""

from pathlib import Path

from . import checks, diary, elsewhere, places, ui
from .diary import Broken
from .report import EFF_DATE

FILE = diary.DIR / "achievements.toml"
KNOWN = {"achievement": {"name", "of", "countries", "count"}}


def read(path):
    """[(name, {country: what it counts as}, how many are needed)]; raises Broken."""
    world, out = places.world(), []
    continents = {c for _, c in world.values()}
    for _, i, b in diary.blocks(path, KNOWN):
        name, of, codes = b.get("name"), b.get("of"), b.get("countries")
        where = f"achievement {i}"
        if not isinstance(name, str) or not name.strip():
            raise Broken(f"{where}: give it a name")
        if (of is None) == (codes is None):
            raise Broken(f"{where} ({name}): write one of `of` and `countries`")
        if codes is not None:
            bad = [c for c in codes if c not in world] if isinstance(codes, list) else [codes]
            if bad or not codes:
                raise Broken(f'{where} ({name}): countries look like ["DK", "FI"], got {bad or codes!r}')
            members = {c: c for c in codes}
        elif of == "countries":
            members = {c: c for c in world}
        elif of == "un":
            members = {c: c for c in places.UN}
        elif of == "continents":
            members = {c: continent for c, (_, continent) in world.items()}
        elif of in continents:
            members = {c: c for c, (_, continent) in world.items() if continent == of}
        else:
            raise Broken(f"{where} ({name}): of is \"countries\", \"continents\", \"un\" or one of "
                         + ", ".join(sorted(continents)))
        most = len(set(members.values()))
        count = b.get("count", most)
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= most:
            raise Broken(f"{where} ({name}): count is a number from 1 to {most}")
        out.append((" ".join(name.split()), members, count))
    return out


def rules(root):
    """The packaged ones and the archive's own; a broken own file is skipped loudly."""
    out = read(Path(__file__).resolve().parent / "achievements.toml")
    try:
        return out + read(Path(root) / FILE)
    except Broken as e:
        ui.warn(f"{FILE}: {e} - file SKIPPED")
        return out


def build(conn, root, waiting=()):
    """The list behind data/achievements.json, None without a visit that may show: [{name,
    have, of, v}, ...], `v` the stream that completed it, reached ones first and in order. Without
    `v` nobody knows which it was: a stream before it is not checked (D-159). A stream without a
    date counts after all others."""
    until = checks.sure_until(conn)
    visits = [(code, vid, date) for vid, code, date in conn.execute(
        f"SELECT p.video_id, p.country, {EFF_DATE} FROM visits p JOIN videos v ON v.id=p.video_id "
        f"WHERE v.off_site=0 AND p.kind='stream' AND NOT {elsewhere.ASIDE} "
        f"ORDER BY COALESCE({EFF_DATE}, '9999'), p.video_id, p.country") if vid not in waiting]
    if not visits:
        return None
    reached, ahead = [], []
    for name, members, count in rules(root):
        seen, by = set(), None
        for at, (code, vid, date) in enumerate(visits):
            if code in members and members[code] not in seen:
                seen.add(members[code])
                if len(seen) == count:
                    by = (at, {"v": vid} if checks.sure(date, until) else {})
        entry = {"name": name, "have": min(len(seen), count), "of": count}
        if by:
            reached.append((by[0], {**entry, **by[1]}))
        else:
            ahead.append(entry)
    ahead.sort(key=lambda e: -e["have"] / e["of"])
    return [e for _, e in sorted(reached, key=lambda x: x[0])] + ahead
