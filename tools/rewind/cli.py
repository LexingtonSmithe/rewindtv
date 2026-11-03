"""The command line: crawl, schedule, programmes, loudness, match, tag, reports. See the package docstring."""
import argparse
import sys
from pathlib import Path

from . import __doc__ as PACKAGE_DOC
from .channels import ON_AIR
from .config import DATABASE, ROOT
from .crawl import crawl
from .loudness import measure_all
from .migrate import migrate
from .profiles import all_profile_ids
from .programmes import build_programmes
from .reports import process_reports
from .schedule import schedule_all


def main(argv=None):
    ap = argparse.ArgumentParser(description=PACKAGE_DOC.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("crawl", help="update the catalogue")
    c.add_argument("--full", action="store_true", help="search the whole archive, not just recent uploads")
    c.add_argument("--quick", action="store_true", help="no searching or link checks")
    s = sub.add_parser("schedule", help="write each profile's schedules (web/public/schedules/<id>/) from the catalogue")
    s.add_argument("--seed", type=int, default=1997, help="change to shuffle the running order")
    s.add_argument("--channel", type=int, choices=sorted(ON_AIR.values()), help="just this channel number")
    s.add_argument("--profile", choices=all_profile_ids(), help="just this profile (default: every one)")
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
    rq = sub.add_parser("request", help="acquire programmes and films from a flat list: resolve, tag and search "
                                        "archive.org for a copy of each named title")
    rq.add_argument("list", type=Path, help="the flat list to work through (one name per line, alternates after |)")
    rq.add_argument("--source", choices=["human", "recheck"], required=True,
                    help="human: resolve, tag and search each name; recheck: search already-known titles only")
    rq.add_argument("--refresh", action="store_true", help="ask TVmaze and TMDB again instead of using what's cached")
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
    elif args.cmd == "request":
        from .request import run as request
        request(args.list if args.list.is_absolute() else ROOT / args.list, args.source, args.refresh)
    elif args.cmd == "reports":
        process_reports(not args.no_pull, args.out if not args.out or args.out.is_absolute() else ROOT / args.out)
    else:
        schedule_all(args.seed, args.channel, args.profile)
