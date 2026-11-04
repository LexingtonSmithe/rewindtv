"""Owner of `write_lock` (foundations R4): one writer at a time, recorded in the database file itself so it travels
with it. A service that writes takes it for its run (`acquire`), gives it back (`release`, also at exit), and a
second writer is refused with the holder named. A holder whose process has died is taken over, saying so.
A holder on another machine can't be tested, so it is never taken over (the file was copied: remove the row by
hand only when sure).
"""
import atexit
import os
import socket
import sqlite3
import sys

from .connect import connection, now, transaction


class Locked(RuntimeError):
    """Another live process holds the write lock. `holder` is `{command, pid, host, since}`."""

    def __init__(self, holder):
        self.holder = holder
        super().__init__(f"The database is being written by `{holder['command']}` (pid {holder['pid']} on "
                         f"{holder['host']}, since {holder['since']}). Wait for it to finish, or stop it.")


def _alive(pid):
    """Is there a running process with this pid?"""
    if pid == os.getpid():
        return True
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        handle = kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.get_last_error() == 5   # access denied: it exists, we can't look inside
        try:
            code = wintypes.DWORD()
            return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def holder():
    """`{command, pid, host, since}` of whoever holds the lock, or None."""
    row = connection().execute("SELECT command, pid, host, since FROM write_lock WHERE id = 1").fetchone()
    return dict(zip(("command", "pid", "host", "since"), row)) if row else None


def acquire(command):
    """Take the write lock for this run. Raises Locked if a live process holds it (this one included); takes over a
    dead holder's, saying so on stderr."""
    host = socket.gethostname()
    with transaction() as conn:
        current = holder()
        if current:
            if current["host"] != host or _alive(current["pid"]):
                raise Locked(current)
            print(f"Taking over the write lock from `{current['command']}` (pid {current['pid']}, since "
                  f"{current['since']}): that process is no longer running.", file=sys.stderr)
        conn.execute("INSERT OR REPLACE INTO write_lock (id, command, pid, host, since) VALUES (1, ?, ?, ?, ?)",
                     (command, os.getpid(), host, now()))
    atexit.register(release)


def release():
    """Give the lock back, if this process holds it. Safe to call again, or when the database is gone."""
    try:
        with transaction() as conn:
            conn.execute("DELETE FROM write_lock WHERE id = 1 AND pid = ? AND host = ?",
                         (os.getpid(), socket.gethostname()))
    except (OSError, sqlite3.Error):
        pass
    atexit.unregister(release)
