"""The working data, in one SQLite file: the catalogue, crawl state, loudness, and the caches of what archive.org,
Wikipedia and TVmaze told us. SQLite rather than JSON files so a crawl and a loudness run can write at the same time,
a link check updates one row rather than rewriting the lot, and the data can be queried.

This module only opens the database (setting it up or checking its schema, see store.migrations) and runs
transactions. Each table is read and written through its owner in the store package (foundations R2): store.items,
store.state, store.loudness, store.caches, store.viewer_reports, store.titles (titles, seasons, episodes) and
store.matches. Nothing else writes to a table.

    items        one row per catalogue entry (a tape, film, episode or rejection); the entry itself is `data` (JSON)
    state        crawl bookkeeping: when it last searched, which queries and programmes it has searched for
    loudness     measured loudness of each video file, by "id/file"; `estimated` when it was taken from another
                 file in the same upload (series uploads are usually recorded at one level)
    archive_meta archive.org's metadata for each item, compressed; kept forever, it doesn't change
    web_cache    answers from Wikipedia and TVmaze, by request
    reports      viewers' reports pulled from the site's D1 database, by its row number `n`, and what was done
                 about each (see reports); `handled` is empty until it's dealt with
    titles       each title the catalogue has (`kind`: a show, a film, or, later, a segment: a recorded stretch of a
                 channel), as matched to TVmaze and TMDB, with its labels in `data`
    seasons      each show's seasons: when each first aired (season 0 holds the specials)
    episodes     each show's episodes as the listing gives them: season, number, title, air date
    matches      which title (and episode) each upload is, and which rule said so (see match)
    schema_migrations  which schema migrations have run, and when (see store.migrations)

The last four are rebuilt by `match` (and later `tag`) from the items and the listings; a crawl's save_items leaves
them alone.

Each thread gets its own connection (the crawl reads metadata from a dozen threads at once).
"""
import sqlite3
import threading
from contextlib import contextmanager

from .config import DATABASE

_local = threading.local()
_setup_lock = threading.Lock()
_set_up = set()


def connection():
    """This thread's connection to the database. The first time a database is opened in this process it's set up
    once, by one thread: WAL mode; a brand-new, empty file built straight to the latest schema; an existing one
    checked to be up to date, refusing (SchemaBehind) if it isn't, so `migrate-schema` is run first. Nothing is ever
    dropped on open."""
    conn = getattr(_local, "conn", None)
    if conn is None or getattr(_local, "path", None) != DATABASE.path:
        path = DATABASE.path
        from .store import migrations  # (here, not at the top: the store's owners import this module)
        with _setup_lock:
            if path not in _set_up:
                path.parent.mkdir(parents=True, exist_ok=True)
                first = sqlite3.connect(path, timeout=60, isolation_level=None)
                try:
                    first.execute("PRAGMA journal_mode=WAL")   # readers and a writer at once
                    if migrations.is_new(first):
                        migrations.run(first, migrations.MIGRATIONS)
                    migrations.check_current(first, path)
                finally:
                    first.close()
                _set_up.add(path)
        conn = sqlite3.connect(path, timeout=60, isolation_level=None)   # autocommit unless in transaction()
        conn.execute("PRAGMA synchronous=NORMAL")
        _local.conn, _local.path = conn, path
    return conn


@contextmanager
def transaction():
    conn = connection()
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
