"""The `import-legacy` command: fill a new-schema database from today's one, which is only read."""
import sys
from pathlib import Path

from ..config import DATABASE
from ..store.f2 import import_legacy as importer


def run(target=None):
    """Fill a new F2 database at `target` from the current (old) one, which is opened read-only. Refuses a target that
    already holds anything (the new file is only ever built new: a wrong result is fixed by correcting the import,
    deleting the file and running it again), or that is the old file itself."""
    old = DATABASE.path
    target = Path(target) if target else old.with_name("rewind-f2.db")
    target = target if target.is_absolute() else Path.cwd() / target
    if not old.exists():
        sys.exit(f"No database to import from at {old}.")
    if target.resolve() == old.resolve():
        sys.exit("The target is the database being imported from: give --target a new file.")
    if target.exists() and target.stat().st_size:
        sys.exit(f"{target} already exists and isn't empty: the new database is only ever built new. "
                 "Delete it (or choose another --target) and run again.")
    target.unlink(missing_ok=True)   # (an empty file: nothing to lose)
    target.parent.mkdir(parents=True, exist_ok=True)
    print(f"Importing {old} (read-only) into {target} …", file=sys.stderr)
    path, report = importer.import_legacy(old, target, importer.REPORT_DIR)
    placed = sum(len(v) for v in report.unplaced.values())
    print(f"Wrote {target}: {sum(report.written.values())} rows from {sum(report.read.values())} read, "
          f"{placed} value(s) not placed. Report: {path}", file=sys.stderr)
