"""The command line: crawl, schedule, programmes, loudness, profiles. See the package docstring for what each does."""
import argparse
import sys
from pathlib import Path

from . import __doc__ as PACKAGE_DOC
from .channels import ON_AIR
from .config import DATABASE, ROOT
from .crawl import crawl
from .loudness import measure_all
from .migrate import migrate
from .profiles import all_profile_ids, import_lists, load_profile, profile_ids, report
from .programmes import build_programmes
from .reports import process_reports
from .schedule import schedule_all


def main(argv=None):
    ap = argparse.ArgumentParser(description=PACKAGE_DOC.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("crawl", help="update the catalogue")
    c.add_argument("--full", action="store_true", help="search the whole archive, not just recent uploads")
    c.add_argument("--quick", action="store_true", help="no searching or link checks")
    s = sub.add_parser("schedule", help="write each profile's schedule-N.json from the catalogue")
    s.add_argument("--seed", type=int, default=1997, help="change to shuffle the running order")
    s.add_argument("--channel", type=int, choices=sorted(ON_AIR.values()), help="just this channel number")
    s.add_argument("--profile", choices=all_profile_ids(), help="just this profile (default: every one)")
    s.add_argument("--compare", action="store_true",
                   help="list, per Classic channel, today's programmes against the version 2 preset's (writes nothing)")
    p = sub.add_parser("profile", help="import a profile's lists of programmes, or report what was found for them")
    p.add_argument("id", choices=profile_ids())
    p.add_argument("--import", dest="folder", type=Path, help="read each channel's list from this folder")
    p.add_argument("--report", type=int, metavar="N", help="write a report on channel N's programmes")
    p.add_argument("--out", type=Path, help="where the report goes (default: <id>/<list>_report.md)")
    sub.add_parser("programmes", help="rebuild catalogue/programmes.json from Wikipedia")
    sub.add_parser("loudness", help="measure each video's loudness, for levelling the volume (needs ffmpeg)")
    sub.add_parser("migrate", help="import the old JSON catalogue and caches into the database")
    r = sub.add_parser("reports", help="pull viewers' reports from the site, act on them, and write the reports page")
    r.add_argument("--no-pull", action="store_true", help="just deal with reports already pulled")
    r.add_argument("--out", type=Path, help="where the page goes (default: reports/reports.html)")
    m = sub.add_parser("match", help="match each programme to TVmaze and TMDB, and each upload to its episode")
    m.add_argument("--show", metavar="NAME", help="just this programme")
    m.add_argument("--refresh", action="store_true", help="ask TVmaze and TMDB again instead of using what's cached")
    m.add_argument("--report-only", action="store_true", help="just write reports/matches.md from what's matched")
    sub.add_parser("tag", help="work out every show's, film's and tape's genres, labels, rating and measures "
                              "(match runs this at the end)")
    ap.epilog = f"Data is kept in {DATABASE.path} (set REWIND_DATABASE to move it)."
    args = ap.parse_args(argv)
    print(f"Database: {DATABASE.path}", file=sys.stderr)
    if args.cmd == "migrate":
        migrate()
    elif args.cmd == "crawl":
        crawl(args.full, args.quick)
    elif args.cmd == "programmes":
        build_programmes()
    elif args.cmd == "loudness":
        measure_all()
    elif args.cmd == "match":
        from .match import run
        from .match_report import write_report
        write_report() if args.report_only else run(args.show, args.refresh)
    elif args.cmd == "tag":
        from .tag import run as tag
        tag()
    elif args.cmd == "reports":
        process_reports(not args.no_pull, args.out if not args.out or args.out.is_absolute() else ROOT / args.out)
    elif args.cmd == "profile":
        if args.folder:
            import_lists(args.id, args.folder if args.folder.is_absolute() else ROOT / args.folder)
        if args.report:
            out = args.out
            if not out:
                ch = next((c for c in load_profile(args.id)["channels"] if c["number"] == args.report), {})
                out = ROOT / args.id / f"{Path(ch.get('file') or f'channel-{args.report}').stem}_report.md"
            out.parent.mkdir(parents=True, exist_ok=True)
            report(args.id, args.report, out)
    elif args.cmd == "schedule" and args.compare:
        from . import db
        from .copies import copies as build_copies
        from .schedule import compare_classic
        cat = {"items": db.load_items(), "updated": db.get_state("updated")}
        if not cat["items"]:
            sys.exit("No catalogue yet: run `python -I tools/catalogue.py crawl` (or `migrate`) first.")
        titles = db.load_titles()
        if not titles:
            sys.exit("No tagged catalogue yet: run `python -I tools/catalogue.py match` (it runs `tag`) first.")
        items = {t.get("key", t["id"]): t for t in cat["items"]}
        compare_classic(cat, titles, build_copies(db.load_matches(), items), args.seed)
    else:
        schedule_all(args.seed, args.channel, args.profile)
