"""The command line: crawl, schedule, programmes, loudness. See the package docstring for what each does."""
import argparse
import sys

from . import __doc__ as PACKAGE_DOC
from .channels import ON_AIR
from .config import DATABASE
from .crawl import crawl
from .loudness import measure_all
from .migrate import migrate
from .programmes import build_programmes
from .schedule import schedule_all


def main(argv=None):
    ap = argparse.ArgumentParser(description=PACKAGE_DOC.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("crawl", help="update the catalogue")
    c.add_argument("--full", action="store_true", help="search the whole archive, not just recent uploads")
    c.add_argument("--quick", action="store_true", help="no searching or link checks")
    s = sub.add_parser("schedule", help="write web/public/schedule-N.json for each channel from the catalogue")
    s.add_argument("--seed", type=int, default=1997, help="change to shuffle the running order")
    s.add_argument("--channel", type=int, choices=sorted(ON_AIR.values()), help="just this channel number")
    sub.add_parser("programmes", help="rebuild catalogue/programmes.json from Wikipedia")
    sub.add_parser("loudness", help="measure each video's loudness, for levelling the volume (needs ffmpeg)")
    sub.add_parser("migrate", help="import the old JSON catalogue and caches into the database")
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
    else:
        schedule_all(args.seed, args.channel)
