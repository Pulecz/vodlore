"""argparse dispatch only - every subcommand is a thin call into a module.

Archive lifecycle: init, discover, fetch, ingest, index, export, update, serve,
status, videos, todo, check; DB-backed search + super (M2/M4). `subs` stays a
flat file-conversion utility. The help is usage.py's; only that and the tests
import this module.
"""

import sys, time
from pathlib import Path

from . import archive, collections as collections_mod, db
from . import export as export_mod, fetch as fetch_mod, geo, indexer, ingest as ingest_mod
from . import clips, compare, edits, frames, listen, live_setup, moments, nights, photos, pictures, places, reading, recordings, report, satellite, sights, stays, subs as subs_mod, supercut, takeout, tiles, tokens, translate, twitch
from . import happened, recap, sending, settle, trust, ui, usage


def cmd_super(args):
    root, cfg, conn = _open_archive(args)
    _apply_cookies(args, cfg)
    with archive.public():                 # the video is the operator's; data/ around the clips is shut
        supercut.cmd_super(conn, cfg, root, args)
    conn.close()


def cmd_subs(args):
    with archive.public():
        subs_mod.cmd_subs(args)


def cmd_search(args):
    root, cfg, conn = _open_archive(args)
    find = report.search_translated if args.translated else report.search
    find(conn, cfg, args.query, year=args.year, date_range=args.date, limit=args.limit,
         lang=args.lang)
    conn.close()


def cmd_init(args):
    archive.init_archive(args.dir, force=args.force, fts=not args.no_fts)


def _open_archive(args):
    """(root, cfg, conn) for archive commands; caller wraps mutations in Lock."""
    root = archive.find_root(args.chdir)
    cfg = archive.load_config(root / archive.CONFIG_NAME)
    return root, cfg, _opener(args, root)(root / "archive.db")


def _opener(args, root):
    """How this command opens the database. One that only reads changes nothing in an archive that nobody said yes to;
    where opening alone would change something, it asks first (D-199)."""
    if args.func not in READS or trust.known(root):
        return db.connect
    if not (why := db.touched(root / "archive.db")):
        return db.look
    trust.ask(root, [why])
    return db.connect


def _apply_cookies(args, cfg):
    """--cookies PATH overrides [ytdlp] cookies for this run (cwd-relative)."""
    if getattr(args, "cookies", None):
        cfg.cookies = Path(args.cookies).resolve()


def cmd_discover(args):
    root, cfg, conn = _open_archive(args)
    _apply_cookies(args, cfg)
    with archive.Lock(root):
        fetch_mod.discover(conn, cfg, root, many=args.many_removed)
        settle.corrections(conn, cfg, root)  # new rows may match pending override entries
    conn.close()


def cmd_ingest(args):
    root, cfg, conn = _open_archive(args)
    with archive.Lock(root):
        ingest_mod.ingest(conn, root, args.src, symlink=args.symlink)
        settle.corrections(conn, cfg, root)
    conn.close()


def cmd_fetch(args):
    root, cfg, conn = _open_archive(args)
    _apply_cookies(args, cfg)
    with archive.Lock(root):
        recordings.look(conn, cfg)
        settle.corrections(conn, cfg, root)
        fetch_mod.fetch(conn, cfg, root, limit=args.limit, retry_none=args.retry_none,
                        retry_unavailable=args.retry_unavailable)
    conn.close()


def cmd_index(args):
    root, cfg, conn = _open_archive(args)
    with archive.Lock(root):
        settle.corrections(conn, cfg, root)
        settle.files(conn, root, cfg)
        indexer.index(conn, cfg, root, limit=args.limit)
    conn.close()


def cmd_update(args):
    """The zero-touch refresh loop (cron target): discover -> imports -> fetch ->
    index -> export. A rate-limit halt exits nonzero mid-run; status columns are
    the checkpoint, the next tick resumes exactly where this one died."""
    root, cfg, conn = _open_archive(args)
    _apply_cookies(args, cfg)
    for sentence in archive.git_tells(root):
        ui.warn(sentence)
    export_mod.not_older(root)               # before anything is fetched for pages that it may not write
    with archive.Lock(root):
        fetch_mod.discover(conn, cfg, root)
        recordings.look(conn, cfg)
        doubt = fetch_mod.in_doubt(conn)
        if sending.ready(root):
            sending.tell(conn, root)
        settle.corrections(conn, cfg, root)
        settle.files(conn, root, cfg)
        fetch_mod.fetch(conn, cfg, root, limit=args.limit)
        indexer.index(conn, cfg, root)
        _pictures(conn, cfg, root, args.limit, through=60)           # ten streams; `vodlore pictures` gets all. A refusal is told and stops nothing else
        _photos(conn, cfg, root, photos.A_RUN if args.limit is None else min(args.limit, photos.A_RUN))
        (dirty,) = conn.execute(
            "SELECT (SELECT count(*) FROM videos WHERE export_dirty=1) "
            "+ (SELECT count(*) FROM dirty_words)").fetchone()
        if (dirty or geo.export_pending(conn, root / "site", geo.place_limit(cfg), nights.on(cfg))
                or export_mod.diary_pending(conn, root / "site", geo.place_limit(cfg), cfg)):
            export_mod.export(conn, cfg, root)
        else:
            print("update: nothing dirty - export skipped")
            db.ran(conn, "export", time.time())        # the site shows everything there is
    conn.close()
    if doubt:                                          # a timer tells its owner about an error, and about nothing else
        raise SystemExit(f"update: everything else is done. {doubt} video(s) are not in the list of the channel and still on the site; what to do stands in the warning above")


def cmd_export(args):
    root, cfg, conn = _open_archive(args)
    with archive.Lock(root):
        settle.corrections(conn, cfg, root)
        settle.files(conn, root, cfg)
        export_mod.export(conn, cfg, root, full=args.full,
                          gz=True if args.gzip else None, dry=args.dry_run)
    conn.close()


def cmd_collection_seed(args):
    root, cfg, conn = _open_archive(args)
    with archive.Lock(root):
        collections_mod.seed(conn, cfg, root, args.slug, playlist=args.playlist,
                             date_range=args.date_range, title_match=args.title_match,
                             adopt=args.adopt, wayword=args.wayword)
    conn.close()


def cmd_geo_import(args):
    root = archive.find_root(args.chdir)
    with archive.Lock(root):
        conn = db.connect(root / "archive.db") if args.new is not None else None
        geo.import_files(root, args.slug, args.files, new=args.new, conn=conn)
        if conn:
            conn.close()


def cmd_tiles(args):
    if [bool(args.slug), args.world, args.satellite].count(True) != 1:
        raise SystemExit("tiles: name a trip slug, or --world for the globe base, "
                         "or --satellite for the satellite picture")
    root, cfg, conn = _open_archive(args)
    if args.satellite:               # minutes of work beside the database: no archive lock
        conn.close()
        with archive.Lock(root, ".vodlore-satellite.lock"):
            satellite.make(root, dry=args.dry_run)
        return
    with archive.Lock(root):
        settle.files(conn, root)
        tiles.cut(conn, root, slug=args.slug, world=args.world, source=args.source,
                  dry=args.dry_run, hide=nights.on(cfg))
    conn.close()


def cmd_places(args):
    root, cfg, conn = _open_archive(args)
    if args.plcmd == "read":              # runs for hours: a lock of its own, like `translate`
        conn.execute("PRAGMA busy_timeout=600000")
        try:
            with archive.Lock(root, ".vodlore-translate.lock"):
                none = reading.read(conn, cfg, limit=args.limit, year=args.year)
        except translate.ModelError as e:
            raise SystemExit(f"places read: {e}")
        except KeyboardInterrupt:
            raise SystemExit("\nplaces read: stopped; every answer so far is kept, the same command goes on from here")
        conn.close()
        sys.exit(1 if none else None)
    with archive.Lock(root):
        settle.corrections(conn, cfg, root)
        if args.plcmd == "suggest":
            places.suggest(conn, root, code=args.code, alone=args.alone)
        elif args.plcmd == "stays":
            stays.show(conn, root, year=args.year)
        elif args.plcmd == "confirm":
            if args.single_flag == args.trips:
                raise SystemExit("places confirm: name one of --single-flag and --trips")
            if args.trips:
                collections_mod.import_all(conn, root)
                geo.import_all(conn, root)
                places.confirm_trips(conn, root, slug=args.what, dry=args.dry_run)
            else:
                places.confirm_flags(conn, root, code=args.what, dry=args.dry_run)
        else:
            places.add(conn, root, args.code, args.ids, trip=args.trip, dry=args.dry_run,
                       kind="transit" if getattr(args, "transit", False) else "stream",
                       section="visit" if args.plcmd == "add" else "reject")
    conn.close()


def cmd_moments_add(args):
    root, cfg, conn = _open_archive(args)
    if args.link:
        items = [(args.link, args.title or "")]
    else:
        print("paste lines of a link and a title, then press Ctrl-D:", file=sys.stderr)
        items = moments.parse_lines(sys.stdin.read())
    with archive.Lock(root):
        settle.corrections(conn, cfg, root)
        moments.add(conn, root, items, tags=args.tag or (), start=args.start, clip=args.clip,
                    dry=args.dry_run)
    conn.close()


def cmd_recap(args):
    root, cfg, conn = _open_archive(args)
    with archive.Lock(root):
        settle.corrections(conn, cfg, root)
        settle.files(conn, root)
        if args.recmd == "suggest":
            recap.suggest(conn, root, args.trip, export_mod.stopwords(cfg, root))
        elif args.recmd == "words":
            recap.add_words(conn, root, args.trip, args.words, dry=args.dry_run)
        else:
            recap.add_challenge(conn, root, args.trip, args.title, link=args.link, have=args.have, of=args.of,
                                status="done" if args.done else "failed" if args.failed else "open",
                                unit=args.unit, note=args.note, dry=args.dry_run)
    conn.close()


def _pictures(conn, cfg, root, limit, dry=False, through=None):
    """Those of the streams, then those of a second, then `through` of those from all over a stream; after a refusal
    nothing more is asked for."""
    place_limit = geo.place_limit(cfg)
    waiting = geo.fresh(conn, place_limit)
    return (pictures.fetch(conn, root, limit=limit, dry=dry, waiting=waiting)
            and frames.fetch(conn, root, frames.spots(conn, takeout.never_random(cfg), waiting, takeout.hotel_words(cfg), sights.moved(root)), limit, dry)
            and frames.fetch(conn, root, frames.through(conn, export_mod.own_pictures(conn, place_limit, cfg, root), waiting),
                             limit if through is None else min(through, through if limit is None else limit), dry, "streams"))


def _photos(conn, cfg, root, limit=None):
    """The photos of the towns out of Wikimedia Commons (D-259); no refusal of YouTube is a reason to leave them out."""
    if cfg.features.get("guide") is not False:
        photos.fetch(root, photos.wanted(places.build(conn, geo.fresh(conn, geo.place_limit(cfg))) or {"countries": ()}), limit)


def cmd_pictures(args):
    root, cfg, conn = _open_archive(args)
    with archive.Lock(root):
        settle.corrections(conn, cfg, root)
        done = _pictures(conn, cfg, root, args.limit, args.dry_run)
        if not args.dry_run:
            _photos(conn, cfg, root, args.limit)
    conn.close()
    if not done:
        raise SystemExit(1)


def cmd_clips(args):
    root, cfg, conn = _open_archive(args)
    with archive.Lock(root):
        settle.corrections(conn, cfg, root)
    with archive.Lock(root, ".vodlore-clips.lock"):         # minutes of work beside the database
        failed = clips.make(conn, cfg, root, dry=args.dry_run, limit=args.limit)
    conn.close()
    if failed:
        raise SystemExit(f"clips: {failed} failed (above)")


def cmd_translate(args):
    """Runs for hours, so it never holds the archive lock: `update` may run beside it.
    Its own lock keeps a second translator away."""
    root, cfg, conn = _open_archive(args)
    conn.execute("PRAGMA busy_timeout=600000")     # an index or export beside it takes minutes
    try:
        with archive.Lock(root, ".vodlore-translate.lock"):
            failed = translate.translate(conn, cfg, root, to=args.to, collection=args.collection,
                                         ids=args.ids, limit=args.limit, redo=args.redo)
    except translate.ModelError as e:
        raise SystemExit(f"translate: {e}")
    conn.close()
    sys.exit(1 if failed else None)


def cmd_read(args):
    """What happened in a stream (T-116); beside `update`, with the lock of the other model runs."""
    root, cfg, conn = _open_archive(args)
    conn.execute("PRAGMA busy_timeout=600000")
    try:
        with archive.Lock(root, ".vodlore-translate.lock"):
            lost = happened.read(conn, cfg, ids=args.ids, limit=args.limit, year=args.year)
    except translate.ModelError as e:
        raise SystemExit(f"read: {e}")
    except KeyboardInterrupt:
        raise SystemExit("\nread: stopped; every stream that was done is kept, the same command goes on from here")
    conn.close()
    sys.exit(1 if lost else None)


def cmd_listen(args):
    """Runs for hours beside `update`, like `translate`: a lock of its own."""
    root, cfg, conn = _open_archive(args)
    conn.execute("PRAGMA busy_timeout=600000")
    if args.sound:
        with archive.Lock(root, listen.LOAD_LOCK):
            came = listen.load_sounds(conn, cfg, root, args.ids)
        conn.close()
        sys.exit(0 if came == len(args.ids) else 1)
    with archive.Lock(root, listen.LOCK):
        done = listen.listen(conn, cfg, root, ids=args.ids, limit=args.limit, year=args.year,
                             lang=args.lang, dry=args.dry_run)
    conn.close()
    sys.exit(1 if done["why"] else None)


def cmd_compare(args):
    root, cfg, conn = _open_archive(args)
    with archive.Lock(root):
        settle.corrections(conn, cfg, root)
        settle.files(conn, root)
        said = compare.load(root, args.name) if args.name else compare.kept(root)
        if not said:
            raise SystemExit(f"compare: there is no list yet; name the streamer, the last part of {compare.HOME}/streamer/NAME")
        both = compare.Both(conn, said, compare.told(edits.Edits(root)), again=args.again)
        compare.report(both)
        if args.write:
            done = compare.write(conn, root, both)
            settle.corrections(conn, cfg, root)
            settle.files(conn, root)
            n = compare.recordings(conn, compare.Both(conn, said))
            print(f"compare: {done['what'] if done else 'nothing was missing'}; {n} recordings noted. `vodlore export` brings it to the site, and Undo in "
                  "`vodlore admin` takes it back" if done or n else "compare: nothing was missing")
        else:
            print("compare: nothing was changed; `vodlore compare --write` fills what is missing")
    conn.close()


def cmd_twitch(args):
    """The lock of `listen`: both use the same graphics card."""
    root, cfg, conn = _open_archive(args)
    with archive.Lock(root, listen.LOCK):
        done = twitch.run(conn, cfg, root, args.channel, limit=args.limit, since=args.range, lang=args.lang, dry=args.dry_run)
    conn.close()
    sys.exit(1 if done["why"] else None)


def cmd_takeout_suggest(args):
    _, _, conn = _open_archive(args)
    takeout.suggest(conn, args.query)
    conn.close()


def cmd_receive_setup(args):
    root = archive.find_root(args.chdir)
    print(sending.steps(root, sending.setup(root, args.site)))


def cmd_live_setup(args):
    root = archive.find_root(args.chdir)
    print(live_setup.steps(live_setup.setup(root, archive.load_config(root / archive.CONFIG_NAME).live, args.site)))


def cmd_receive_sync(args):
    root, _, conn = _open_archive(args)
    with archive.Lock(root):
        done = sending.tell(conn, root)
    conn.close()
    sys.exit(None if done else 1)


def cmd_suggestions_import(args):
    root = archive.find_root(args.chdir)
    collections_mod.import_suggestions(root, args.file)


def cmd_status(args):
    _root, cfg, conn = _open_archive(args)
    report.status(conn, _root, cfg)
    conn.close()


def cmd_videos(args):
    _, _, conn = _open_archive(args)
    report.videos(conn, title=args.title, year=args.year, date_range=args.date,
                  undated=args.undated, limit=args.limit)
    conn.close()


def cmd_todo(args):
    _, _, conn = _open_archive(args)
    report.todo(conn, year=args.year)
    conn.close()


def cmd_check(args):
    root = archive.find_root(args.chdir)
    sys.exit(report.check(root, connect=_opener(args, root)) or None)


def cmd_setup(args):
    from . import setup as setup_mod
    setup_mod.run(archive.find_root(args.chdir), port=args.port,
                  browser=not args.no_browser, chdir=args.chdir)


def cmd_admin(args):
    from . import admin
    admin.run(archive.find_root(args.chdir), port=args.port, browser=not args.no_browser, chdir=args.chdir)


def cmd_serve(args):
    from . import serve as serve_mod
    root = archive.find_root(args.chdir)
    serve_mod.run(root / "site", port=args.port, lan=args.lan, strict=not trust.known(root))


def cmd_trust(args):
    trust.command(archive.find_root(args.chdir), args.forget)


# These read, or have no archive yet. Every other one, a new one too, first asks whose archive this is (D-199).
READS = {cmd_init, cmd_subs, cmd_search, cmd_status, cmd_videos, cmd_todo, cmd_check, cmd_serve, cmd_takeout_suggest, cmd_trust}


def parser():
    """All commands with their options. What the help says about each stands in usage.py."""
    ap = usage.parser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    i = sub.add_parser("init", help="create a new archive (config + SQLite store + data dirs)")
    i.add_argument("dir", nargs="?", default=".", help="target directory (default: .)")
    i.add_argument("--force", action="store_true", help="allow a non-empty directory")
    i.add_argument("--no-fts", action="store_true",
                   help="skip the optional FTS5 accelerator (search results identical)")
    i.set_defaults(func=cmd_init)

    s = sub.add_parser("search", help="search the archive: word, phrase, or |-alternation "
                       "-> youtube_id / date / timestamp / context")
    s.add_argument("query", help='e.g. "bear spray" or "shut up|shut your|wonder"')
    s.add_argument("--year", type=int, help="effective stream year")
    s.add_argument("--date", metavar="A..B", help="effective date range")
    s.add_argument("--limit", type=int, help="stop after N occurrences")
    s.add_argument("--lang", metavar="CODE",
                   help="only videos whose caption track is in this language, e.g. ko")
    s.add_argument("--translated", action="store_true",
                   help="search the translated tracks instead: what a program wrote, not what was said")
    s.set_defaults(func=cmd_search)

    sb = sub.add_parser("subs", help="export sanitized, editable SRT/VTT (dedup + tag-strip) into a folder")
    sb.add_argument("input", help="a subs dir (batch) or a single sub file")
    sb.add_argument("-o", "--out", required=True, help="output FOLDER (created; originals untouched)")
    sb.add_argument("--format", choices=["srt", "vtt"], default="srt", help="output format (default srt)")
    sb.add_argument("--gap", type=float, default=1.2, help="start a new cue after a pause > N s (default 1.2)")
    sb.add_argument("--collapse-gap", type=float, default=0.5,
                    help="merge an ASR-repeated word within N seconds (0 = keep all; default 0.5)")
    sb.add_argument("--censor", default=subs_mod.CENSOR_TOKEN,
                    help='replace YouTube "[ __ ]" bleeps (default "[censored]")')
    sb.set_defaults(func=cmd_subs)

    c = sub.add_parser("super", help="build a supercut of a word/phrase from the "
                       "archive (fetches missing clip ranges into data/clips/)")
    c.add_argument("query", nargs="?", help='word, phrase, or |-alternation (same as `search`)')
    c.add_argument("--list", metavar="FILE", help="instead of a word: a list that somebody saved on the site's "
                   "Moments page, in its order")
    c.add_argument("--collection", metavar="SLUGS",
                   help="comma-separated collection slugs; clips ordered "
                        "collection-major, then day/part")
    c.add_argument("--year", type=int, help="effective stream year")
    c.add_argument("--date", metavar="A..B", help="effective date range, "
                   "YYYY-MM-DD..YYYY-MM-DD")
    c.add_argument("--pre", type=float, help="seconds before each occurrence (1; with --list 0)")
    c.add_argument("--post", type=float, help="seconds after each occurrence (1; with --list 0)")
    c.add_argument("--gap", type=float, default=0.0, help="black+silence spacer between clips")
    c.add_argument("--captions", action="store_true",
                   help="embed a soft caption track (each clip's spoken context) as mov_text")
    c.add_argument("--order", choices=["chrono", "reverse"], default="chrono",
                   help="video order (chrono = collection day/part, else stream date)")
    c.add_argument("--order-ids", help="comma-separated youtube_ids: only those, in that order")
    c.add_argument("--order-file", help="file of youtube_ids (one/line, # comments): only those, in order")
    c.add_argument("--local-only", action="store_true",
                   help="never fetch clips; videos without a local VOD are skipped")
    c.add_argument("--yes", action="store_true",
                   help="skip the fetch confirmation for big clip batches (cron/scripts)")
    c.add_argument("--cookies", metavar="PATH",
                   help="Netscape cookie file for clip fetches (overrides [ytdlp] cookies)")
    c.add_argument("-o", "--out", help="output; extension picks format: .mp4 bake | .edl mpv-preview "
                   "| .xml FCP7/Premiere/Resolve timeline, its moments as files beside it (.edl = local VODs only)")
    c.add_argument("--demo", action="store_true", help="list matched clips + YouTube "
                   "deep links (no render, no media); query check")
    c.add_argument("--keep", action="store_true", help="keep temp segments")
    c.set_defaults(func=cmd_super)

    d = sub.add_parser("discover",
                       help="yt-dlp channel scan -> upsert video rows, stamp removals")
    d.add_argument("--cookies", metavar="PATH",
                   help="Netscape cookie file for this run (overrides [ytdlp] cookies)")
    d.add_argument("--many-removed", action="store_true",
                   help="note videos as removed even when a tenth of the channel is gone")
    d.set_defaults(func=cmd_discover)

    f = sub.add_parser("fetch",
                       help="fetch pending metadata + auto-subs (one yt-dlp call per video)")
    f.add_argument("--limit", type=int, help="cap this run at N videos")
    f.add_argument("--retry-none", action="store_true",
                   help="also retry old 'none' rows (young ones auto-retry)")
    f.add_argument("--retry-unavailable", action="store_true",
                   help="also retry 'unavailable' rows (age-gated/members-only/private)")
    f.add_argument("--cookies", metavar="PATH",
                   help="Netscape cookie file for this run (overrides [ytdlp] cookies)")
    f.set_defaults(func=cmd_fetch)

    g = sub.add_parser("ingest",
                       help="file-based discover over a local yt-dlp dir ('<title> [id].ext')")
    g.add_argument("src", help="directory of yt-dlp output (VODs / subs / info.json)")
    g.add_argument("--symlink", action="store_true",
                   help="symlink sub files into data/subs/ instead of copying")
    g.set_defaults(func=cmd_ingest)

    st = sub.add_parser("status", help="pipeline + date-source counts per stage")
    st.set_defaults(func=cmd_status)

    v = sub.add_parser("videos", help="list videos by title/time axes "
                       "(title = LIKE over titles+chapters; overrides win)")
    v.add_argument("--title", help="substring over effective title + chapter titles")
    v.add_argument("--year", type=int, help="effective stream year")
    v.add_argument("--date", metavar="A..B", help="effective date range, YYYY-MM-DD..YYYY-MM-DD")
    v.add_argument("--undated", action="store_true", help="only videos with no date")
    v.add_argument("--limit", type=int, help="max rows")
    v.set_defaults(func=cmd_videos)

    td = sub.add_parser("todo", help="cleanup scoreboard: unreviewed videos, "
                        "year -> month, newest first")
    td.add_argument("--year", type=int, help="one year only")
    td.set_defaults(func=cmd_todo)

    ck = sub.add_parser("check", help="doctor: config, tomls, DB integrity, external tools")
    ck.set_defaults(func=cmd_check)

    su = sub.add_parser("setup", help="choose channel, privacy, looks and buttons on a page "
                        "in your browser; can be run again at any time")
    su.add_argument("--port", type=int, default=0, help="a fixed port, for ssh -L (default: any free one)")
    su.add_argument("--no-browser", action="store_true", help="only print the address")
    su.set_defaults(func=cmd_setup)

    ad = sub.add_parser("admin", help="what waits for you, on a page in your browser: correct subtitles "
                        "beside the video, draw on the map; everything can be undone")
    ad.add_argument("--port", type=int, default=0, help="a fixed port, for ssh -L (default: any free one)")
    ad.add_argument("--no-browser", action="store_true", help="only print the address")
    ad.set_defaults(func=cmd_admin)

    sv = sub.add_parser("serve", help="preview the exported site over HTTP "
                        "(pages never work from file://)")
    sv.add_argument("--port", type=int, default=8000)
    sv.add_argument("--lan", action="store_true",
                    help="let other computers and phones in your network open it too")
    sv.set_defaults(func=cmd_serve)

    col = sub.add_parser("collection", help="curation tooling (membership lives in "
                         "data/collections/<slug>.toml - hand-edited)")
    colsub = col.add_subparsers(dest="colcmd", required=True)
    cs = colsub.add_parser("seed", help="write a STARTER toml (suggestions only) "
                           "from a playlist / date range / title match; re-run = sync")
    cs.add_argument("slug", help="collection slug ([a-z0-9-], names files and URLs)")
    cs.add_argument("--playlist", help="YouTube playlist URL (stored for later syncs)")
    cs.add_argument("--date-range", metavar="A..B", help="effective dates, YYYY-MM-DD..YYYY-MM-DD")
    cs.add_argument("--title-match", help="accent-folded substring over titles")
    cs.add_argument("--adopt", action="store_true",
                    help="insert out-of-channel playlist videos (collab VODs) as rows")
    cs.add_argument("--wayword", metavar="VIDEOS_TOML",
                    help="a wayword instance's data/videos.toml: its videos with their "
                    "day and part")
    cs.set_defaults(func=cmd_collection_seed)

    ge = sub.add_parser("geo", help="a trip's routes, places and moments "
                        "(files in data/geo/<slug>/, re-read by index/update/export)")
    gesub = ge.add_subparsers(dest="geocmd", required=True)
    gi = gesub.add_parser("import", help="check GPX / KML / GeoJSON / CSV files, or load a "
                          "Google map by its link, and copy them into data/geo/<slug>/; nothing is copied if one fails")
    gi.add_argument("slug", help="the trip collection's slug (data/collections/<slug>.toml)")
    gi.add_argument("files", nargs="+", help="route, place, anchors or track files, or the link of a Google map")
    gi.add_argument("--new", metavar="TITLE", help="make the trip from the streams that the map's pins name")
    gi.set_defaults(func=cmd_geo_import)

    tl = sub.add_parser("tiles", help="cut map tiles into data/tiles/ with the pmtiles "
                        "tool: a trip's corridor (street zoom) or --world (the globe)")
    tl.add_argument("slug", nargs="?", help="the trip whose corridor to cut")
    tl.add_argument("--world", action="store_true", help="cut the globe base instead")
    tl.add_argument("--satellite", action="store_true", help="make the satellite picture "
                    "of the globe: downloads 420 MB from NASA once, needs gdal")
    tl.add_argument("--source", help="a Protomaps build URL "
                    "(https://build.protomaps.com/YYYYMMDD.pmtiles) or a local .pmtiles")
    tl.add_argument("--dry-run", action="store_true",
                    help="print the box, zoom and command; run nothing")
    tl.set_defaults(func=cmd_tiles)

    li = sub.add_parser("listen", help="words for streams without captions: loads their sound, "
                        "one at a time, and lets vid2text recognise it on this computer")
    li.add_argument("ids", nargs="*", metavar="ID", help="only these videos (youtube ids); a heard one is heard again")
    li.add_argument("--limit", type=int, help="stop after N streams")
    li.add_argument("--year", help="only streams of this year")
    li.add_argument("--lang", metavar="LANG", help="the language spoken, e.g. en (default: heard in the first half minute)")
    li.add_argument("--dry-run", action="store_true", help="list the streams, load nothing")
    li.add_argument("--sound", action="store_true", help="only load the sound of these streams again, to check their words in `vodlore admin`")
    li.set_defaults(func=cmd_listen)

    co = sub.add_parser("compare", help="what the list of VODFrogs knows about the streams and this archive does not: "
                        "streams without a video, countries, towns; it only says how many")
    co.add_argument("name", nargs="?", metavar="NAME", help="load the list first: the last part of vodfrogs.com/streamer/NAME")
    co.add_argument("--write", action="store_true", help="fill what is missing, as one change with one Undo; nothing that is here is changed")
    co.add_argument("--again", action="store_true", help="also the streams that somebody took off the site before")
    co.set_defaults(func=cmd_compare)
    tw = sub.add_parser("twitch", help="find what viewers clipped live in the published videos, as "
                        "proposals for moments; no account or key")
    tw.add_argument("channel", metavar="CHANNEL", help="the name in twitch.tv/NAME")
    tw.add_argument("--limit", type=int, default=20, help="load at most N clips (default 20)")
    tw.add_argument("--range", choices=twitch.RANGES, default="all", help="the most watched clips of this time (default all)")
    tw.add_argument("--lang", metavar="LANG", help="the language spoken, e.g. en (default: heard)")
    tw.add_argument("--dry-run", action="store_true", help="list the new clips, load nothing")
    tw.set_defaults(func=cmd_twitch)

    rc = sub.add_parser("receive", help="what people send to the site with a Discord login: the program for your server, and the way from there")
    rcsub = rc.add_subparsers(dest="rccmd", required=True)
    rs = rcsub.add_parser("setup", help="write the program, its settings and a key into data/sending/")
    rs.add_argument("--site", required=True, metavar="URL", help="the address of the site, https://.../")
    rs.set_defaults(func=cmd_receive_setup)
    ry = rcsub.add_parser("sync", help="tell the server who is on the team, take what they said yes to; `update` does it, too")
    ry.set_defaults(func=cmd_receive_sync)

    lv = sub.add_parser("live", help="the pages say when the channel is live now: the program for your server that looks at Twitch, Kick and YouTube")
    lvsub = lv.add_subparsers(dest="lvcmd", required=True)
    ls = lvsub.add_parser("setup", help="write the program and its settings into data/sending/")
    ls.add_argument("--site", required=True, metavar="URL", help="the address of the site, https://.../")
    ls.set_defaults(func=cmd_live_setup)

    tr = sub.add_parser("translate", help="translate caption tracks with a local model "
                        "into data/translated/ (the [translate] list in vodlore.toml)")
    tr.add_argument("ids", nargs="*", metavar="ID", help="only these videos (youtube ids)")
    tr.add_argument("--to", metavar="LANG", help="only this target language, e.g. en")
    tr.add_argument("--collection", metavar="SLUG", help="only this trip or tag")
    tr.add_argument("--limit", type=int, help="stop after N videos")
    tr.add_argument("--redo", action="store_true",
                    help="also make again what was made from an older caption file")
    tr.set_defaults(func=cmd_translate)

    rd = sub.add_parser("read", help="let the local model read what happened in a stream, for the desk alone: "
                        "lines from which you make moments and challenges")
    rd.add_argument("ids", nargs="*", metavar="ID", help="only these videos (youtube ids); one that was read is read again")
    rd.add_argument("--limit", type=int, metavar="N", help="read N streams, the newest first")
    rd.add_argument("--year", help="only streams of this year")
    rd.set_defaults(func=cmd_read)

    pl = sub.add_parser("places", help="countries visited (data/diary/places.toml)")
    plsub = pl.add_subparsers(dest="plcmd", required=True)
    ps = plsub.add_parser("suggest", help="which countries the titles name; writes nothing")
    ps.add_argument("code", nargs="?", help="list the titles of this country, e.g. KR")
    ps.add_argument("--alone", action="store_true", help="list single flags with no other "
                    "stream of their country within two weeks (often a plan, not a visit)")
    py = plsub.add_parser("stays", help="where the streamer seems to have been, from when to when; writes nothing")
    pd = plsub.add_parser("read", help="let the local model read where each stream was; it only proposes (hours, can be stopped)")
    pd.add_argument("--limit", type=int, metavar="N", help="stop after N streams")
    for p in (py, pd):
        p.add_argument("--year", metavar="YYYY", help="only this year")
    pc = plsub.add_parser("confirm", help="write many visits in one go")
    pc.add_argument("what", nargs="?", help="only this country code, or with --trips this trip")
    pc.add_argument("--single-flag", action="store_true", help="titles with exactly one flag")
    pc.add_argument("--trips", action="store_true", help="the countries under each trip's route")
    pa = plsub.add_parser("add", help="these videos were streamed in this country")
    pa.add_argument("--transit", action="store_true", help="only passed through (a layover)")
    pr = plsub.add_parser("reject", help="these titles name a country, but nobody was there")
    for p in (pa, pr):
        p.add_argument("code", help="two-letter country code, e.g. KR")
        p.add_argument("ids", nargs="*", metavar="ID", help="youtube ids")
        p.add_argument("--trip", help="all videos of this trip")
    for p in (pc, pa, pr):
        p.add_argument("--dry-run", action="store_true", help="print the counts, write nothing")
    pl.set_defaults(func=cmd_places)

    mo = sub.add_parser("moments", help="chosen moments (data/diary/moments.toml)")
    mosub = mo.add_subparsers(dest="mocmd", required=True)
    ma = mosub.add_parser("add", help="add a moment by its YouTube link; without a link, paste "
                          "lines of link and title")
    ma.add_argument("link", nargs="?", help="a YouTube link with a time, in quotes")
    ma.add_argument("title", nargs="?", help="what happens there")
    ma.add_argument("--tag", action="append", help="may be repeated")
    ma.add_argument("--start", action="store_true", help='show it under "Start here"')
    ma.add_argument("--clip", type=int, metavar="SECONDS", help="ask for an own clip of it")
    ma.add_argument("--dry-run", action="store_true", help="check only, write nothing")
    ma.set_defaults(func=cmd_moments_add)

    re_ = sub.add_parser("recap", help="what the page of a trip or series tells (data/diary/trips.toml)")
    resub = re_.add_subparsers(dest="recmd", required=True)
    rs = resub.add_parser("suggest", help="list unusual words and possible challenges; writes nothing")
    rw = resub.add_parser("words", help="confirm words that may stand on the page")
    rc = resub.add_parser("challenge", help="add a challenge; without --done or --failed it is not finished")
    for p in (rs, rw, rc):
        p.add_argument("trip", help="the collection's short name, like island-loop" + ("; 0 for a challenge of no trip" if p is rc else ""))
        p.set_defaults(func=cmd_recap)
    rw.add_argument("words", nargs="+", metavar="WORD")
    rc.add_argument("title", help="in quotes")
    how = rc.add_mutually_exclusive_group()
    how.add_argument("--done", action="store_true")
    how.add_argument("--failed", action="store_true")
    rc.add_argument("--link", help="a YouTube link with a time, in quotes: the moment it was decided")
    rc.add_argument("--have", type=float, metavar="N", help="how far it got, with --of: draws a bar")
    rc.add_argument("--of", type=float, metavar="N", help="how much it needed")
    rc.add_argument("--unit", help="of both numbers, like km")
    rc.add_argument("--note", help="one more line, in quotes")
    for p in (rw, rc):
        p.add_argument("--dry-run", action="store_true", help="check only, write nothing")

    pi = sub.add_parser("pictures", help="get each video's small picture from YouTube, once, and the few that a page shows large")
    pi.add_argument("--limit", type=int, metavar="N", help="at most N pictures this time, the newest videos first")
    pi.add_argument("--dry-run", action="store_true", help="say how many are missing, get nothing")
    pi.set_defaults(func=cmd_pictures)

    cl = sub.add_parser("clips", help="make the own clips that chosen moments ask for")
    cl.add_argument("--limit", type=int, metavar="N", help="at most N clips this time")
    cl.add_argument("--dry-run", action="store_true", help="list them, make nothing")
    cl.set_defaults(func=cmd_clips)

    to = sub.add_parser("takeout", help="what should not be on the site "
                        "(cut and blocked_words in data/overrides.toml)")
    tosub = to.add_subparsers(dest="tocmd", required=True)
    ts = tosub.add_parser("suggest", help="list minutes where somebody asks not to clip or "
                          "to delete, each with the line to paste")
    ts.add_argument("query", nargs="?", help="other phrases to look for, a|b|c "
                    "(for a channel in another language)")
    ts.set_defaults(func=cmd_takeout_suggest)

    sg = sub.add_parser("suggestions", help="external categorization interop")
    sgsub = sg.add_subparsers(dest="sgcmd", required=True)
    si = sgsub.add_parser("import", help="JSONL {youtube_id, collection, confidence?, "
                          "note?} -> commented suggestions in collection tomls")
    si.add_argument("file")
    si.set_defaults(func=cmd_suggestions_import)

    ix = sub.add_parser("index", help="index fetched subs into the word store "
                        "(re-hash pass picks up hand-edited sub files)")
    ix.add_argument("--limit", type=int, help="cap this run at N videos")
    ix.set_defaults(func=cmd_index)

    up = sub.add_parser("update", help="discover -> fetch -> index -> export in one "
                        "shot (the cron target; resumes cleanly after a halt)")
    up.add_argument("--limit", type=int, help="fetch budget for this tick")
    up.add_argument("--cookies", metavar="PATH",
                    help="Netscape cookie file for this run (overrides [ytdlp] cookies)")
    up.set_defaults(func=cmd_update)

    ex = sub.add_parser("export", help="emit the static site (site/ inside the archive)")
    ex.add_argument("--full", action="store_true",
                    help="regenerate everything (tokenizer/slug changes)")
    ex.add_argument("--gzip", action="store_true",
                    help="also write .gz siblings (nginx gzip_static); or [export] gzip")
    ex.add_argument("--dry-run", action="store_true",
                    help="list would-write/would-delete, write nothing")
    ex.set_defaults(func=cmd_export)

    tt = sub.add_parser("trust", help="say that this archive is yours, or from somebody you trust; asked once on each computer")
    tt.add_argument("--forget", action="store_true", help="take that back")
    tt.set_defaults(func=cmd_trust)

    return usage.described(ap)


def main(argv=None):
    ap = parser()
    if not (sys.argv[1:] if argv is None else argv):
        ap.exit(2, usage.text(ap))
    args = ap.parse_args(argv)
    with archive.private(), ui.plain_output():
        if args.func not in READS or getattr(args, "lan", False):       # to everybody in the house goes what a link in it leads to
            trust.ask(archive.find_root(args.chdir))
        elif args.func is cmd_serve and (links := trust.out_of_site(archive.find_root(args.chdir))):      # and to everybody on this computer
            trust.ask(archive.find_root(args.chdir), links)
        try:
            args.func(args)
        except tokens.Broken as e:
            raise SystemExit(f"archive.db: {e}")


if __name__ == "__main__":
    main()
