"""Opening an F2 database (plan decision 2): one connection per thread and path, foreign keys on, WAL, and a check that
the file is an F2 database at the schema the code expects. Only the store's owners use this; the path is
`config.DATABASE.path`. Nothing is created here: an F2 file is only ever built new, by `schema.open_new`
(`import-legacy`), and brought up to date by `migrate-schema`.
"""
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from itertools import islice

from ..config import DATABASE
from .migrations import LATEST, CannotMigrate, SchemaBehind  # noqa: F401 (LATEST: the schema the code expects)

_local = threading.local()
BUSY_TIMEOUT = 60       # seconds a save waits for another writer's transaction before giving up (R2.2)
GUARD_NETWORK = False   # the test suite turns this on: a source asked inside a transaction is then an error (R2.1)


class Busy(RuntimeError):
    """A save waited the connection's timeout for another writer's transaction and gave up (write-lock R2.2)."""


class InTransaction(RuntimeError):
    """Network (or another long wait) inside a database transaction: do it before the save (write-lock R2.1)."""


def no_transaction(what):
    """Called by the sources before they reach the network (and by loudness before ffmpeg): with GUARD_NETWORK on,
    refuses when this thread is inside a transaction. Production pays one attribute look-up."""
    if GUARD_NETWORK:
        conn = getattr(_local, "conn", None)
        if conn is not None and conn.in_transaction:
            raise InTransaction(f"{what} inside a database transaction: do it before the save")


def _running_commands():
    """The commands holding a run guard (read here, not through store/lock.py, which imports this module)."""
    import socket

    from .processes import alive
    try:
        rows = connection().execute("SELECT command, pid, host FROM run_locks ORDER BY since").fetchall()
    except sqlite3.Error:
        return []
    host = socket.gethostname()
    return [c for c, pid, h in rows if h != host or alive(pid)]


def _busy(error):
    """The Busy for a save that timed out, naming the commands running."""
    running = _running_commands()
    named = " and ".join(f"`{c}`" for c in running)
    return Busy(f"The database stayed busy for {BUSY_TIMEOUT:g}s" + (f" ({named} {'is' if len(running) == 1 else 'are'} running)"
                                                       if running else "") + f": try again. ({error})")
_checked = {}   # path -> the file's mtime when it was last verified, so a connection per thread isn't a check each
_migrating = threading.local()   # set by `migrating()`: a migration hook reading through the store, mid-migration


@contextmanager
def migrating():
    """For a data migration's library hook (migrate-schema runs alone): reads through the store are let through while
    the database is between migrations, which would otherwise refuse it as behind. Only reads: the hook writes on the
    migration's own connection, in its transaction."""
    had = getattr(_local, "conn", None)
    _migrating.on = True
    try:
        yield
    finally:
        _migrating.on = False
        if had is None:
            close()   # (a connection opened mid-migration isn't kept: the next one checks the schema again)


def now():
    """The current time as the contract stores it: ISO 8601, UTC, to the second."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def chunks(items, size=500):
    """Lists of at most `size` items (SQLite limits how many `?` one statement may carry)."""
    it = iter(items)
    while batch := list(islice(it, size)):
        yield batch


def check(conn, path):
    """Refuse a file that isn't an F2 database (CannotMigrate) or is behind the code (SchemaBehind)."""
    tables = {n for (n,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "schema_migrations" not in tables or "media_files" not in tables or not (
            "run_locks" in tables or "write_lock" in tables):   # (write_lock before migration 16)
        raise CannotMigrate(f"{path} is not an F2 database (the new schema is made by `import-legacy`)")
    latest = conn.execute("SELECT MAX(number) FROM schema_migrations").fetchone()[0] or 0
    if latest < LATEST:
        raise SchemaBehind(f"The database at {path} is at migration {latest}, the code needs {LATEST}. "
                           "Run `python -I tools/catalogue.py migrate-schema` first.")


def connection():
    """This thread's connection to the F2 database at DATABASE.path (which must already exist)."""
    path = DATABASE.path
    conn = getattr(_local, "conn", None)
    if conn is None or getattr(_local, "path", None) != path:
        close()
        if not path.exists():
            raise FileNotFoundError(f"No F2 database at {path} (build one with `import-legacy`)")
        conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT, isolation_level=None)   # autocommit unless in transaction()
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            if not getattr(_migrating, "on", False) and _checked.get(path) != path.stat().st_mtime_ns:
                check(conn, path)
                _checked[path] = path.stat().st_mtime_ns
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
        except BaseException:
            conn.close()
            raise
        _local.conn, _local.path = conn, path
    return conn


def read_only(path):
    """A fresh read-only connection to an F2 database file at `path`, for a reader that must not touch it — the
    before/after comparison (title-matching R7.3) opens the older copy, which is at an earlier migration and must be
    left exactly as it is. Not checked against LATEST (it is deliberately older) and not pooled. The caller closes
    it. Opening a database file lives here, never outside the store (architecture R2)."""
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=60)


def copy_to(target):
    """A consistent copy of the database at DATABASE.path into a new file `target` (SQLite's online backup: the WAL is
    taken in, and readers and writers carry on, so no write lock is needed), then `PRAGMA integrity_check` on the
    copy. Returns the check's first answer: "ok" when the copy is sound (back-office design 6)."""
    source = connection()
    copy = sqlite3.connect(target)
    try:
        source.backup(copy)
        return copy.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        copy.close()


def close():
    """Close this thread's connection (tests, and before a file is moved)."""
    conn = getattr(_local, "conn", None)
    if conn is not None:
        conn.close()
    _local.conn = _local.path = None


@contextmanager
def transaction():
    """One transaction; inside another, a savepoint, so an owner can call another owner's write and the whole still
    commits or rolls back together (a title's copies go with it, a loudness level and its flag are one change)."""
    conn = connection()
    if conn.in_transaction:
        conn.execute("SAVEPOINT nested")
        try:
            yield conn
            conn.execute("RELEASE nested")
        except BaseException:
            conn.execute("ROLLBACK TO nested")
            conn.execute("RELEASE nested")
            raise
        return
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as e:
        if "locked" in str(e) or "busy" in str(e):
            raise _busy(e) from e
        raise
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
