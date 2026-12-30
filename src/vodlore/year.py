"""The numbers of one year, for its page and its show (T-094, D-144, DESIGN section 17).

data/years.json = {"2026": {...}} with every year that has a stream on the site. A video
without a date is in no year. Hours, streams and words count at once, as on the stats page.
What tells a place waits like a route does (D-107), so countries, confirmed words and
challenges leave fresh streams out, and `later` names those: no photo of one leaves the site (D-154)."""

import datetime
from collections import defaultdict

from . import elsewhere, moments, recap, stats, takeout
from .report import EFF_DATE, EFF_TITLE

NAME = "data/years.json"
LONGEST = 3


def build(conn, waiting=(), quiet=()):
    """The object of years.json, None without a dated stream."""
    first_seen, blocked = recap._first_visits(conn, waiting), takeout.blocked_of(conn)
    return {year: _year(conn, year, rows, set(waiting), first_seen, blocked, quiet)
            for year, rows in sorted(_videos(conn).items())} or None


def _videos(conn):
    """{"2026": [(id, title, date, seconds, words or None), ...]}"""
    out = defaultdict(list)
    for vid, title, date, dur, words in conn.execute(
            f"SELECT v.id, COALESCE({EFF_TITLE}, ''), {EFF_DATE}, COALESCE(v.duration, 0), n_tokens "
            f"FROM videos v LEFT JOIN tokens t ON t.video_id=v.id "
            f"WHERE v.off_site=0 AND {EFF_DATE} IS NOT NULL ORDER BY v.id"):
        out[date[:4]].append((vid, title, date, dur, words))
    return out


def pictured(conn, have, waiting=()):
    """The videos whose picture a year shows over the whole screen (D-150), the newest first: with
    a chosen moment, the longest of a month and of a trip, the first of the longest stream, and one in each
    country that was new. `have`: those with a picture."""
    rows = {r[0]: r for of_year in _videos(conn).values() for r in of_year if r[0] in have}
    out, best = {m["v"] for m in moments.build(conn, waiting) or ()}, {}
    trips = conn.execute("SELECT video_id, collection_id FROM video_collections").fetchall()
    for key, vid in [*((r[2][:7], r[0]) for r in rows.values()), *((cid, vid) for vid, cid in trips if vid in rows)]:
        if key not in best or rows[vid][3] > rows[best[key]][3]:
            best[key] = vid
    out.update(best.values())
    first_seen = recap._first_visits(conn, waiting)
    for of_year in _videos(conn).values():
        out.update(vid for _, vid, _ in _longest(of_year)[0][:1])
        out.update(c[5] for c in _countries(conn, {r[0]: r[2] for r in of_year if r[0] not in waiting}, first_seen) if c[2] > 0)
    return sorted(out & set(rows), key=lambda vid: (rows[vid][2], vid), reverse=True)


def _longest(rows):
    """([(seconds, first video, parts)] of the longest streams of one year, how many streams)."""
    parts = defaultdict(list)
    for vid, title, date, dur, _ in rows:
        key, part = stats.stream_of(vid, title, date)
        parts[key].append((part, vid, dur))
    found = sorted((-sum(d for _, _, d in p), min(p)[1], len(p)) for p in parts.values())
    return [(-dur, vid, n) for dur, vid, n in found[:LONGEST] if dur], len(parts)


def _year(conn, year, rows, waiting, first_seen, blocked, quiet):
    seconds, live, by_day = [0.0] * 12, [set() for _ in range(12)], defaultdict(float)
    for _, _, date, dur, _ in rows:
        month = int(date[5:7]) - 1
        seconds[month] += dur
        live[month].add(date)
        by_day[date] += dur
    dates, vids = sorted(set().union(*live)), {r[0] for r in rows}
    longest, streams = _longest(rows)
    out = {"videos": len(rows), "streams": streams, "hours": stats._hours(sum(seconds)), "days": len(dates),
           "first": dates[0], "last": dates[-1], "runs": _runs(dates),
           "months": [[stats._hours(s), len(d)] for s, d in zip(seconds, live)],
           "longest": [[vid, round(dur), n] for dur, vid, n in longest]}
    if words := sum(r[4] or 0 for r in rows):
        out["words"], out["different"] = words, recap._different(conn, vids)
    own = {vid for (vid,) in conn.execute(f"SELECT id FROM videos WHERE youtube_id {elsewhere.OWN}")} & vids
    if own:
        out["absent"] = len(own)               # YouTube does not have them (D-227)
    if silent := sum(r[4] is None and r[0] not in own for r in rows):
        out["silent"] = silent
    if weeks := stats.weeks_of(by_day):
        week = min(weeks, key=lambda w: (-weeks[w], w))
        out["week"] = [week, stats._hours(weeks[week])]
    old = {r[0]: r[2] for r in rows if r[0] not in waiting}
    if len(old) < len(rows):
        out["later"] = [r[0] for r in rows if r[0] not in old]
    if been := _countries(conn, old, first_seen):
        out["countries"] = been
    if told := recap._challenges(conn, waiting, blocked, quiet, year=year):
        out["challenges"] = told
    if heard := sum(r[4] or 0 for r in rows if r[0] in old):
        chosen = conn.execute("SELECT key, word FROM year_words WHERE year=?", (year,)).fetchall()
        if said := recap._said(conn, chosen, set(old), heard, waiting, blocked):
            out["said"] = said
    return out


def _runs(dates):
    """[days, [[from, to], ...]]: the longest runs of days live, all that are equally long."""
    runs, last = [], None
    for text in dates:
        day = datetime.date.fromisoformat(text)
        if last and (day - last).days == 1:
            runs[-1][1:] = [text, runs[-1][2] + 1]
        else:
            runs.append([text, text, 1])
        last = day
    most = max(n for _, _, n in runs)
    return [most, [[a, b] for a, b, n in runs if n == most]]


def _countries(conn, dates, first_seen):
    """[[code, name, number, first day, months, video for its picture, streams, hours, last day]] in
    the order of the visits of this year. The number is recap.First.number. The video is the first that was in this
    country alone: one that crossed a border may show the other side."""
    seen, been = defaultdict(set), defaultdict(int)
    length = dict(conn.execute("SELECT id, COALESCE(duration, 0) FROM videos"))
    for vid, code in conn.execute("SELECT video_id, country FROM visits WHERE kind='stream'"):
        been[vid] += 1
        if vid in dates and code in recap.places.world():
            seen[code].add((dates[vid], vid))
    return [[code, recap.places.world()[code][0], first_seen.number(code, dates, min(at)[0]),
             min(at)[0], sorted({int(d[5:7]) for d, _ in at}), min(at, key=lambda x: (been[x[1]] > 1, x))[1],
             len(at), round(sum(length[vid] for _, vid in at) / 3600), max(at)[0]]
            for code, at in sorted(seen.items(), key=lambda x: (min(x[1]), x[0]))]
