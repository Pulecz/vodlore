"""What the operator's own files say, brought into the database: every command that changes the
archive does this first, and the admin's desk after each change."""

from . import chapters, checks, collections, counters, db, elsewhere, geo, moments, overrides, places, recap, sounds, towns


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


def files(conn, root):
    """The files that need the videos: collections, routes, what a trip tells."""
    missing = set()
    collections.import_all(conn, root, missing)
    geo.import_all(conn, root, told=missing)
    recap.apply(conn, root)
    counters.apply(conn, root)
    checks.apply(conn, root)              # last: a tick is compared with what the others say

