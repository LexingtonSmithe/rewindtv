"""The `backup` command (back-office design 6, R4.3): a whole copy of the live database, so the owner's requests (and
everything else that takes hours to rebuild) survive the file being lost. It writes nothing to the database and
nothing to `catalogue/`.

Backups go in `REWIND_BACKUP_DIR`, else `%OneDrive%\\Rewind TV backups`, named `rewind-<UTC yyyymmddThhmmssZ>.db`.
`latest()` is the newest one's time, for the back office's notice. (The command itself is back-office task 11.)
"""
import os
import re
from datetime import datetime, timezone
from pathlib import Path

NAME = re.compile(r"^rewind-(\d{8}T\d{6}Z)\.db$")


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
