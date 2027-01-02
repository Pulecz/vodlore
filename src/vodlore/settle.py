"""What the operator's own files say, brought into the database: every command that changes the
archive does this first, and the admin's desk after each change."""

from . import chapters, checks, collections, counters, db, elsewhere, found, geo, moments, overrides, places, recap, sounds, towns


def corrections(conn, cfg, root):
    """The corrections of single streams, the dates they change, and which are on the site."""
    elsewhere.apply(conn, root)
    overrides.apply(conn, root)
    db.apply_title_dates(conn, cfg, root)
    db.apply_visibility(conn, cfg)
    chapters.apply(conn, root)
    places.apply(conn, root)
    towns.apply(conn, root)
    moments.apply(conn, root)
    sounds.tidy(conn, root)


def files(conn, root, cfg=None):
    """The files that need the videos: collections, routes, what a trip tells. With `cfg`, new trips are looked for
    (D-283): not after each press on the desk, whose Undo knows only its own files."""
    missing = set()
    collections.import_all(conn, root, missing)
    if cfg and (n := found.note(conn, cfg, root)):
        print(f"trips: {n} found that nobody marked, in {found.FILE}")
        collections.import_all(conn, root)
    geo.import_all(conn, root, told=missing)
    recap.apply(conn, root)
    counters.apply(conn, root)
    checks.apply(conn, root)              # last: a tick is compared with what the others say

