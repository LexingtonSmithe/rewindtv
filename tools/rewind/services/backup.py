"""The `backup` command (back-office design 6, R4.3): a whole copy of the live database, so the owner's requests (and
everything else that takes hours to rebuild) survive the file being lost. It writes nothing to the database and
nothing to `catalogue/`.

Backups go in `REWIND_BACKUP_DIR`, else `%OneDrive%\\Rewind TV backups`, named `rewind-<UTC yyyymmddThhmmssZ>.db`.
`latest()` is the newest one's time, for the back office's notice.

    backup [--keep N]

copies the live database with SQLite's online backup (consistent while other commands run, so it takes no write lock)
into `<name>.db.partial`, checks the copy (`PRAGMA integrity_check`), and only then renames it to `.db`; a copy that
fails is deleted and the command fails. The newest N backups (7) are kept and older ones deleted; a `.partial` left
over a day by a run that was stopped is cleared. Restoring is in CLAUDE.md.
"""
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..library.progress import say
from ..store import connect

NAME = re.compile(r"^rewind-(\d{8}T\d{6}Z)\.db$")
PARTIAL = re.compile(r"^rewind-\d{8}T\d{6}Z\.db\.partial$")
KEEP = 7
NO_FOLDER = ("No backup folder: set REWIND_BACKUP_DIR to the folder backups go in (a OneDrive folder is a good "
             "place), then run backup again.")


def folder():
    """Where backups go: `REWIND_BACKUP_DIR`, else a folder in OneDrive, else None (not set up)."""
    if os.environ.get("REWIND_BACKUP_DIR"):
        return Path(os.environ["REWIND_BACKUP_DIR"])
    if os.environ.get("OneDrive"):
        return Path(os.environ["OneDrive"]) / "Rewind TV backups"
    return None


def backups(where=None):
    """The backups in the folder, newest first: [(time as ISO, path)]."""
    where = where or folder()
    if where is None or not where.exists():
        return []
    found = []
    for p in where.iterdir():
        m = NAME.match(p.name)
        if m and p.is_file():
            when = datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            found.append((when.isoformat(timespec="seconds"), p))
    return sorted(found, reverse=True)


def latest(where=None):
    """The newest backup's time (ISO, UTC), or None if there's none."""
    found = backups(where)
    return found[0][0] if found else None


def clear_stale_partials(where, now=None):
    """Delete `.partial` copies a stopped run left more than a day ago. Returns how many."""
    now = now or datetime.now(timezone.utc)
    cleared = 0
    for p in where.iterdir():
        if PARTIAL.match(p.name) and datetime.fromtimestamp(p.stat().st_mtime, timezone.utc) < now - timedelta(days=1):
            p.unlink()
            cleared += 1
    return cleared


def prune(where, keep):
    """Keep the newest `keep` backups, deleting the rest. Returns the deleted paths."""
    old = [p for _, p in backups(where)[keep:]]
    for p in old:
        p.unlink()
    return old


def run(keep=KEEP, where=None, now=None):
    """The `backup` command: a checked copy of the live database in the backup folder; the newest `keep` kept.
    Returns the new backup's path."""
    if keep < 1:
        sys.exit("--keep must be at least 1")
    where = where or folder()
    if where is None:
        sys.exit(NO_FOLDER)
    where.mkdir(parents=True, exist_ok=True)
    now = now or datetime.now(timezone.utc)
    clear_stale_partials(where, now)
    target = where / f"rewind-{now.strftime('%Y%m%dT%H%M%SZ')}.db"
    if target.exists():
        sys.exit(f"{target.name} is already there: wait a second and run backup again")
    partial = target.with_name(target.name + ".partial")
    try:
        result = connect.copy_to(partial)
    except BaseException:
        partial.unlink(missing_ok=True)   # (a full disk, Ctrl+C: nothing half-made is left)
        raise
    if result != "ok":
        partial.unlink(missing_ok=True)
        sys.exit(f"The copy failed its check ({result}): nothing kept. The live database is untouched.")
    partial.replace(target)
    gone = prune(where, keep)
    size = target.stat().st_size / 1_000_000
    say(f"Backed up to {target} ({size:,.0f} MB); {min(len(backups(where)), keep)} kept"
        + (f", {len(gone)} older removed" if gone else ""))
    return target
