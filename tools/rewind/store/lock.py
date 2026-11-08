"""Owner of `run_locks` (write-lock spec, design 1): a **run guard per command**, recorded in the database file itself
so it travels with it. A command that writes takes its own guard for its run (`acquire`), gives it back (`release`,
also at exit), and a second run of the same command is refused with the holder named; different commands run at the
same time. The guard is not a hold on the database: each save is its own short transaction, and SQLite queues them.

`migrate-schema` and `import-legacy` change the database's shape, so they run alone (EXCLUSIVE): refused while any
guard is held, and every other command refused while they hold theirs.

A holder whose process has died is taken over, saying so. A holder on another machine can't be tested, so it is never
taken over (the file was copied: remove the row by hand only when sure).
"""
import atexit
import os
import socket
import sqlite3
import sys

from .connect import connection, now, transaction
from .processes import alive as _alive

EXCLUSIVE = ("migrate-schema", "import-legacy")   # they change the database's shape: they run alone (R1.3)
_HELD = set()   # the guards this process holds: given back at exit only while there are any


def _describe(h):
    return f"`{h['command']}` (pid {h['pid']} on {h['host']}, since {h['since']})"


class Locked(RuntimeError):
    """A run can't start: `holder` is the guard in the way ({command, pid, host, since}), `holders` all of them."""

    def __init__(self, holder, holders=None, wanted=None):
        self.holder = holder
        self.holders = list(holders or [holder])
        if wanted in EXCLUSIVE and any(h["command"] != wanted for h in self.holders):
            message = (f"`{wanted}` must run alone: " + ", ".join(_describe(h) for h in self.holders)
                       + (" is" if len(self.holders) == 1 else " are") + " running. Wait for them to finish, or stop them.")
        else:
            message = (f"The database is being written by {_describe(holder)}. Wait for it to finish, or stop it.")
        super().__init__(message)


def _rows(conn):
    return [dict(zip(("command", "pid", "host", "since"), r))
            for r in conn.execute("SELECT command, pid, host, since FROM run_locks ORDER BY since, command")]


def _is_live(h, host):
    return h["host"] != host or _alive(h["pid"])


def holders():
    """Every live guard, oldest first: [{command, pid, host, since}] (a dead process's is left out)."""
    host = socket.gethostname()
    return [h for h in _rows(connection()) if _is_live(h, host)]


def holder(command=None):
    """The live guard for `command` (or the oldest live guard of any command), or None."""
    return next((h for h in holders() if command is None or h["command"] == command), None)


def acquire(command):
    """Take `command`'s run guard. Raises Locked if `command` already runs (in a live process, this one included), if
    an exclusive command runs, or, for an exclusive command, if anything runs. Takes over a dead process's guard
    (saying so on stderr, for this command)."""
    host = socket.gethostname()
    with transaction() as conn:
        live = []
        for h in _rows(conn):
            if _is_live(h, host):
                live.append(h)
                continue
            if h["command"] == command:
                print(f"Taking over the write lock from `{h['command']}` (pid {h['pid']}, since {h['since']}): that "
                      "process is no longer running.", file=sys.stderr)
            conn.execute("DELETE FROM run_locks WHERE command = ?", (h["command"],))   # (a dead process's)
        clash = [h for h in live if h["command"] == command or h["command"] in EXCLUSIVE or command in EXCLUSIVE]
        if clash:
            same = next((h for h in clash if h["command"] == command), None)
            raise Locked(same or clash[0], clash, command)
        conn.execute("INSERT INTO run_locks (command, pid, host, since) VALUES (?, ?, ?, ?)",
                     (command, os.getpid(), host, now()))
    if not _HELD:
        atexit.register(release)
    _HELD.add(command)


def release(command=None):
    """Give back this process's guard for `command` (or all of them). Safe to call again, or when the database is
    gone."""
    try:
        with transaction() as conn:
            conn.execute("DELETE FROM run_locks WHERE pid = ? AND host = ?" + (" AND command = ?" if command else ""),
                         (os.getpid(), socket.gethostname(), *([command] if command else [])))
    except (OSError, sqlite3.Error):
        pass
    finally:
        _HELD.difference_update([command] if command else list(_HELD))
        if not _HELD:
            atexit.unregister(release)
