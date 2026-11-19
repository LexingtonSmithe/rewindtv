"""The command line: request, tag, enrich, link-check, loudness, viewer-reports, site, data-reports, schedule,
migrate-schema, backoffice, backup, vhs-schedule, trailers, trivia, cast, quiz, publish. See the package docstring."""
import argparse
import sys
from pathlib import Path

from . import __doc__ as PACKAGE_DOC
from .config import DATABASE, ROOT
from .library.channels import ON_AIR
from .library.profiles import all_profile_ids
from .store.connect import Busy
from .store.migrations import SchemaBehind


def path_arg(path):
    """A path given on the command line: relative ones are from the project folder."""
    return path if path.is_absolute() else ROOT / path


def main(argv=None):
    ap = argparse.ArgumentParser(description=PACKAGE_DOC.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    rq = sub.add_parser("request", help="acquire programmes and films from a flat list: resolve, find, place, tag and "
                                        "score each named title, one at a time")
    rq.add_argument("list", type=Path, help="the flat list to work through (one name per line, alternates after |)")
    rq.add_argument("--source", choices=["human", "recheck"], required=True,
                    help="human: resolve and retrieve each name; recheck: search already-known titles only")
    rq.add_argument("--refresh", action="store_true", help="ask TVmaze and TMDB again instead of using what's cached")
    t = sub.add_parser("tag", help="work out the labels and renown of exactly the titles you give it (no reports, "
                                   "no site)")
    t.add_argument("list", type=Path, nargs="?", help="a flat list of names (the request-list format)")
    t.add_argument("--keys", nargs="+", metavar="KEY", help="title keys instead of a list")
    t.add_argument("--all", action="store_true", dest="everything",
                   help="every title: only for a confirmed correction, named by --confirmed")
    t.add_argument("--confirmed", metavar="NAME", help="the confirmed correction that needs --all")
    lc = sub.add_parser("link-check", help="check that stored videos still load (the due ones, or a list's titles')")
    lc.add_argument("list", type=Path, nargs="?", help="a flat list of names: only their titles' copies")
    ld = sub.add_parser("loudness", help="measure the loudness of files not yet measured, for levelling the volume "
                                         "(needs ffmpeg; run by hand)")
    ld_only = ld.add_mutually_exclusive_group()
    ld_only.add_argument("list", type=Path, nargs="?", help="a flat list of names: only their titles' copies")
    ld_only.add_argument("--files", type=Path, metavar="LIST",
                         help="a list of identifier/file lines: exactly those files, measured again if measured "
                              "before (see data-reports loudness-unreadable)")
    sub.add_parser("viewer-reports", help="pull viewers' reports from the site and keep them (review and resolve "
                                          "them on the back office's Reports page)")
    sub.add_parser("site", help="write the catalogue page's data (web/public/catalogue.json and titles/)")
    dr = sub.add_parser("data-reports", help="answer a named question about the catalogue from the database "
                                             "(reports/user_reports/<name>.md and .txt); no name lists them")
    dr.add_argument("name", nargs="?",
                    help="matches, tags, missing, low-confidence, language, compare, enrichment-gaps or "
                         "cast-missing")
    dr.add_argument("--before", type=Path, help="for `compare`: a copy of the database before the change (R7.3)")
    dr.add_argument("--field", choices=["episode-summary", "title-summary", "wikipedia-link"],
                    help="for enrichment-gaps: the field to list the missing titles of (none: only the counts)")
    s = sub.add_parser("schedule", help="write each profile's schedules (web/public/schedules/<id>/) from the catalogue")
    s.add_argument("--seed", type=int, default=1997, help="change to shuffle the running order")
    s.add_argument("--film-seed", type=int, help="repeat a run's film order (default: a fresh shuffle every run)")
    s.add_argument("--channel", type=int, choices=sorted(ON_AIR.values()), help="just this channel number")
    s.add_argument("--profile", choices=all_profile_ids(), help="just this profile (default: every one)")
    sub.add_parser("vhs-schedule", help="plan the video shop's weekly shelves and write its data (web/public/vhs/)")
    tr = sub.add_parser("trailers", help="find film trailers of their era on archive.org for Rewind Video's pre-roll")
    which = tr.add_mutually_exclusive_group(required=True)
    which.add_argument("--years", help="the years to search: one (1997) or a range (1985-2010)")
    which.add_argument("--recheck", action="store_true",
                       help="judge the trailers already held again by today's rules (writes a plan; --yes applies it)")
    tr.add_argument("--yes", action="store_true", help="with --recheck: apply the plan")
    tv = sub.add_parser("trivia", help="gather quiz questions of the era from The Trivia API for the tags given")
    tv.add_argument("--tags", required=True, help="The Trivia API's tags, comma separated (era:1990s,topic:british-tv)")
    tv.add_argument("--draws", type=int, default=20, help="stop a tag after this many answers in a row bring nothing new")
    ca = sub.add_parser("cast", help="look up who was in exactly the shows and films you give it, from TMDB (No "
                                     "Signal's actors; see data-reports cast-missing)")
    ca.add_argument("list", type=Path, nargs="?", help="a flat list of names (the request-list format)")
    ca.add_argument("--keys", nargs="+", metavar="KEY", help="title keys instead of a list")
    qz = sub.add_parser("quiz", help="write the games' data (web/public/games/): the questions, today's quizzes "
                                     "planned ahead, the practice pool")
    qz.add_argument("--days", type=int, default=28, help="days to plan ahead (default 28)")
    en = sub.add_parser("enrich", help="find one missing piece (an episode summary, a title summary, a Wikipedia link) "
                                       "for exactly the titles on a list (see data-reports enrichment-gaps)")
    en.add_argument("list", type=Path, help="a flat list of names (the request-list format)")
    en.add_argument("--field", required=True, choices=["episode-summary", "title-summary", "wikipedia-link"],
                    help="which piece to find")
    en.add_argument("--replace", action="store_true",
                    help="replace a value already stored (flagged and kept otherwise): needs --confirmed")
    en.add_argument("--confirmed", metavar="NAME", help="the confirmed correction that needs --replace")
    ms = sub.add_parser("migrate-schema", help="bring the database's schema up to date (backs it up first)")
    ms.add_argument("--plan", action="store_true", help="show what the data-changing migrations would do, and stop")
    ms.add_argument("--yes", action="store_true", help="run data-changing migrations (after seeing their --plan)")
    mw = sub.add_parser("mark-wrong", help="mark one copy wrong for its title (the wrong episode, mislabelled, "
                                           "wrong language) and re-open its spot for a better copy or a recheck")
    mw.add_argument("copy_id", type=int, help="the copy id (from data-reports low-confidence, or the catalogue)")
    mw.add_argument("--reason", help="why it is wrong (kept with the mark, for the audit log)")
    bo = sub.add_parser("backoffice", help="start the back office (a page on this machine for adding titles by link) "
                                           "on any free port, and open it; Ctrl+C stops it")
    bo.add_argument("--no-browser", action="store_true", help="just print the address")
    bk = sub.add_parser("backup", help="copy the whole database to the backup folder (REWIND_BACKUP_DIR), checked, "
                                       "keeping the newest few")
    bk.add_argument("--keep", type=int, default=7, help="how many backups to keep (default 7)")
    pb = sub.add_parser("publish", help="rebuild everything the site shows (site, quiz, schedule, vhs-schedule, "
                                        "in that order) and deploy it; stops at the first that fails")
    pb.add_argument("--no-deploy", action="store_true", help="rebuild, but don't deploy")
    ap.epilog = f"Data is kept in {DATABASE.path} (set REWIND_DATABASE to move it)."
    args = ap.parse_args(argv)
    print(f"Database: {DATABASE.path}", file=sys.stderr)
    if args.cmd == "migrate-schema":
        from .services import migrate_schema
        migrate_schema.run(show_plan=args.plan, yes=args.yes)
        return
    from .library.lists import BadList
    try:
        run_command(args)
    except (SchemaBehind, Busy, BadList) as e:   # migrate-schema first; busy; or fix the hand file
        sys.exit(str(e))


def deploy_site():
    """`npm run deploy` in web/: typecheck, build, and upload whatever web/public holds. Raises if it fails."""
    import shutil
    import subprocess
    npm = shutil.which("npm")
    if not npm:
        sys.exit("publish needs npm on the PATH to deploy (everything else was rebuilt)")
    subprocess.run([npm, "run", "deploy"], cwd=ROOT / "web", check=True)


def publish(deploy=True, steps=None, deployer=deploy_site):
    """Everything the site shows, rebuilt in order and then deployed (owner, 16 Nov 2026): the catalogue page's data,
    the games' data, every profile's schedules, the video shop's. Each step is its own service under its own run
    guard, as if run by hand one after another, so the chaining is the owner's (they ask for it by name) and no
    service calls another. Stops at the first step that fails, before anything is deployed. Files still waiting for
    `loudness` are named first: they go out at the default volume. `steps` and `deployer` are for the tests."""
    from .services import quiz, schedule, site, vhs_schedule
    from .store import archive
    waiting = len(archive.files_needing_loudness())
    if waiting:
        print(f"Publish: {waiting} files haven't been measured by `loudness`; they'll play at the default volume.",
              file=sys.stderr)
    if steps is None:
        steps = [("site", site.run), ("quiz", quiz.run),
                 ("schedule", lambda: schedule.schedule_all(1997, None, None, None)),
                 ("vhs-schedule", vhs_schedule.run)]
    for name, run in steps:
        print(f"Publish: {name}...", file=sys.stderr)
        run()
    if deploy:
        print("Publish: deploying...", file=sys.stderr)
        deployer()
        print("Publish: done, deployed.", file=sys.stderr)
    else:
        print("Publish: rebuilt; not deployed (--no-deploy).", file=sys.stderr)


def run_command(args):
    """Hand the command to its service (the one place that imports them)."""
    if args.cmd == "request":
        from .services import request
        request.run(path_arg(args.list), args.source, args.refresh)
    elif args.cmd == "tag":
        from .services import tag
        tag.run(path_arg(args.list) if args.list else None, args.keys, args.everything, args.confirmed)
    elif args.cmd == "enrich":
        from .services import enrich
        enrich.run(path_arg(args.list), args.field, args.replace, args.confirmed)
    elif args.cmd == "link-check":
        from .services import link_check
        link_check.run(path_arg(args.list) if args.list else None)
    elif args.cmd == "loudness":
        from .services import loudness
        loudness.run(path_arg(args.list) if args.list else None,
                     files_path=path_arg(args.files) if args.files else None)
    elif args.cmd == "viewer-reports":
        from .services import viewer_reports
        viewer_reports.pull_reports()
    elif args.cmd == "mark-wrong":
        from .services import viewer_reports
        viewer_reports.mark_wrong(args.copy_id, args.reason)
    elif args.cmd == "site":
        from .services import site
        site.run()
    elif args.cmd == "data-reports":
        from .services import data_reports
        data_reports.run(args.name, before=args.before, field=args.field)
    elif args.cmd == "backoffice":
        from .backoffice import server
        server.run(open_browser=not args.no_browser)
    elif args.cmd == "backup":
        from .services import backup
        backup.run(keep=args.keep)
    elif args.cmd == "vhs-schedule":
        from .services import vhs_schedule
        vhs_schedule.run()
    elif args.cmd == "publish":
        publish(deploy=not args.no_deploy)
    elif args.cmd == "trivia":
        from .services import trivia
        try:
            tags = trivia.parse_tags(args.tags)
        except ValueError as e:
            sys.exit(str(e))
        trivia.run(tags, draws=args.draws)
    elif args.cmd == "cast":
        from .services import cast
        cast.run(path_arg(args.list) if args.list else None, args.keys)
    elif args.cmd == "quiz":
        from .services import quiz
        quiz.run(days=args.days)
    elif args.cmd == "trailers":
        from .services import trailers
        if args.recheck:
            trailers.recheck(apply=args.yes)
            return
        try:
            years = trailers.parse_years(args.years)
        except ValueError as e:
            sys.exit(str(e))
        trailers.run(years)
    else:
        from .services import schedule
        schedule.schedule_all(args.seed, args.channel, args.profile, args.film_seed)
