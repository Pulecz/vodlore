"""The numbers of one year, for its page and its show (T-094, D-144, DESIGN section 17).

data/years.json = {"2026": {...}} with every year that has a stream on the site. A video
without a date is in no year. Hours, streams and words count at once, as on the stats page.
What tells a place waits like a route does (D-107), so countries, confirmed words and
challenges leave fresh streams out, and `later` says how many those are."""

import datetime
from collections import defaultdict

from . import recap, stats, takeout
from .report import EFF_DATE, EFF_TITLE

NAME = "data/years.json"
LONGEST = 3


def build(conn, waiting=()):
    """The object of years.json, None without a dated stream."""
    videos = defaultdict(list)
    for vid, title, date, dur, words in conn.execute(
            f"SELECT v.id, COALESCE({EFF_TITLE}, ''), {EFF_DATE}, COALESCE(v.duration, 0), n_tokens "
            f"FROM videos v LEFT JOIN tokens t ON t.video_id=v.id "
            f"WHERE v.off_site=0 AND {EFF_DATE} IS NOT NULL ORDER BY v.id"):
        videos[date[:4]].append((vid, title, date, dur, words))
    first_seen, blocked = recap._first_visits(conn, waiting), takeout.blocked_of(conn)
    return {year: _year(conn, year, rows, set(waiting), first_seen, blocked)
            for year, rows in sorted(videos.items())} or None


def _year(conn, year, rows, waiting, first_seen, blocked):
    seconds, live = [0.0] * 12, [set() for _ in range(12)]
    weeks, parts = defaultdict(float), defaultdict(list)
    for vid, title, date, dur, _ in rows:
        month = int(date[5:7]) - 1
        seconds[month] += dur
        live[month].add(date)
        weeks[stats.week_of(date)] += dur
        key, part = stats.stream_of(vid, title, date)
        parts[key].append((part, vid, dur))
    dates, vids = sorted(set().union(*live)), {r[0] for r in rows}
    longest = sorted((-sum(d for _, _, d in p), min(p)[1], len(p)) for p in parts.values())
    out = {"videos": len(rows), "streams": len(parts), "hours": stats._hours(sum(seconds)), "days": len(dates),
           "first": dates[0], "last": dates[-1], "runs": _runs(dates),
           "months": [[stats._hours(s), len(d)] for s, d in zip(seconds, live)],
           "longest": [[vid, round(-dur), n] for dur, vid, n in longest[:LONGEST] if dur]}
    if words := sum(r[4] or 0 for r in rows):
        out["words"], out["different"] = words, recap._different(conn, vids)
    if silent := sum(r[4] is None for r in rows):
        out["silent"] = silent
    if (week := min(weeks, key=lambda w: (-weeks[w], w))) and weeks[week]:
        out["week"] = [week, stats._hours(weeks[week])]
    old = {r[0]: r[2] for r in rows if r[0] not in waiting}
    if len(old) < len(rows):
        out["later"] = len(rows) - len(old)
    if been := _countries(conn, old, first_seen):
        out["countries"] = been
    if told := recap._challenges(conn, waiting, blocked, year=year):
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
    """[[code, name, number, first day, months]] in the order of the visits of this year. The
    number is 0 for a country that an earlier year had already seen."""
    seen = defaultdict(set)
    for vid, code in conn.execute("SELECT video_id, country FROM visits WHERE kind='stream'"):
        if vid in dates and code in recap.places.world():
            seen[code].add((dates[vid], vid))
    return [[code, recap.places.world()[code][0], first_seen[code][0] if first_seen[code][1] in dates else 0,
             min(at)[0], sorted({int(d[5:7]) for d, _ in at})]
            for code, at in sorted(seen.items(), key=lambda x: (min(x[1]), x[0]))]
