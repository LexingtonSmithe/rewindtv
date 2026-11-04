"""Schema migrations (foundations R1): the only way the database's shape changes.

Each migration has a number, a name, and says whether it changes stored data. They run in number order, each once,
each in its own transaction, recorded in `schema_migrations`. A brand-new, empty database is built straight to the
latest; an existing one that's behind refuses to open until `migrate-schema` brings it up to date (after a backup).
A migration that changes stored data runs only once the owner has seen its plan (`migrate-schema --plan`, then
`--yes`): steering historic-data-changes.

Nothing is ever dropped when a database is opened.
"""
import sqlite3
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

RECORD = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    number     INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    applied_at TEXT NOT NULL
)"""

# The schema as it stood when migrations began (4 Nov 2026): migration 1 records it.
BASELINE = """
CREATE TABLE IF NOT EXISTS items (
    key     TEXT PRIMARY KEY,   -- "id", or "id/file" for one episode of a series upload
    id      TEXT NOT NULL,      -- the archive.org identifier
    kind    TEXT NOT NULL,      -- tape, film or episode
    status  TEXT NOT NULL,      -- ok or rejected
    channel TEXT,
    data    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS items_by_id ON items (id);
CREATE INDEX IF NOT EXISTS items_by_kind ON items (kind, status);
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS loudness (key TEXT PRIMARY KEY, lufs REAL, estimated INTEGER NOT NULL DEFAULT 0,
                                     measured TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS archive_meta (identifier TEXT PRIMARY KEY, meta BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS web_cache (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS reports (n INTEGER PRIMARY KEY, data TEXT NOT NULL, outcome TEXT, handled TEXT);
CREATE TABLE IF NOT EXISTS titles (
    key      TEXT PRIMARY KEY,   -- "tvmaze:123", "tmdb-film:456", or from the name when it isn't listed
    kind     TEXT NOT NULL,      -- show, film or segment
    name     TEXT NOT NULL,      -- as listed ("Red Dwarf"): what includes and excludes name
    year     INTEGER,            -- first aired (a film's year)
    tvmaze   INTEGER,
    tmdb     INTEGER,
    data     TEXT NOT NULL,      -- JSON: labels, rating and its source, measures, summary, link
    origin   TEXT NOT NULL DEFAULT 'discovered',  -- how it got here: 'discovered' (crawl/metadata) or 'requested'
    links_checked_at TEXT,       -- when archive.org was last searched for a copy of it (ISO), null if never
    requested_at     TEXT        -- when it was last requested (ISO), null if never
);
CREATE TABLE IF NOT EXISTS seasons (
    title_key   TEXT NOT NULL,   -- titles.key (a show's)
    number      INTEGER NOT NULL,   -- 0 holds the specials outside the regular seasons
    first_aired TEXT,            -- its first regular episode's date
    data        TEXT NOT NULL,   -- JSON: year, decade, rating where it differs from the show's, completeness
    PRIMARY KEY (title_key, number)
);
CREATE TABLE IF NOT EXISTS episodes (
    title_key TEXT NOT NULL,
    season    INTEGER NOT NULL,
    number    INTEGER NOT NULL,
    title     TEXT,              -- the episode's own title ("The End")
    aired     TEXT,
    data      TEXT NOT NULL,     -- JSON: special, seasonal, a rating raised by viewers' reports, TVmaze id
    PRIMARY KEY (title_key, season, number)
);
CREATE TABLE IF NOT EXISTS matches (
    item      TEXT PRIMARY KEY,  -- items.key: the upload (or file of one)
    title_key TEXT NOT NULL,     -- the title it is
    season    INTEGER,           -- and, for a show, the episode
    number    INTEGER,
    how       TEXT NOT NULL      -- numbers, date, title, order, special, film, hand or none
);
CREATE INDEX IF NOT EXISTS matches_by_title ON matches (title_key);
"""

# Columns added to databases made before them (what UPGRADES used to try, errors swallowed): table -> [(column, DDL)]
BASELINE_COLUMNS = {
    "loudness": [("estimated", "estimated INTEGER NOT NULL DEFAULT 0")],
    "titles": [("origin", "origin TEXT NOT NULL DEFAULT 'discovered'"),
               ("links_checked_at", "links_checked_at TEXT"),
               ("requested_at", "requested_at TEXT")],
}


class SchemaBehind(RuntimeError):
    """The database is older than the code: it needs `migrate-schema` before it can be used."""


class CannotMigrate(RuntimeError):
    """The database can't be brought up to date by a migration (it needs the owner's attention)."""


@dataclass(frozen=True)
class Migration:
    number: int
    name: str
    apply: Callable[[sqlite3.Connection], None]
    changes_data: bool = False   # True: a correction, run only with --yes after its plan has been seen
    plan: Callable[[sqlite3.Connection], str] | None = None   # counts and a before/after sample, for --plan


def _columns(conn, table):
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _tables(conn):
    return {n for (n,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _baseline(conn):
    """Today's tables, and the columns earlier databases lack. A database from before the titles tables (the old
    `shows` table) is refused: the old setup dropped it on open, which nothing does now."""
    if "shows" in _tables(conn):
        raise CannotMigrate("this database has the old `shows` table, from before titles; it can't be migrated. "
                            "Start from a backup made since, or a new database.")
    for table, columns in BASELINE_COLUMNS.items():
        if table in _tables(conn):
            have = _columns(conn, table)
            for name, ddl in columns:
                if name not in have:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {ddl}")
    for statement in BASELINE.split(";"):
        if statement.strip():
            conn.execute(statement)


MIGRATIONS = [
    Migration(1, "baseline: the schema as it stood when migrations began", _baseline),
]
LATEST = MIGRATIONS[-1].number
assert [m.number for m in MIGRATIONS] == list(range(1, LATEST + 1)), "migrations must be numbered 1, 2, 3… in order"


def applied(conn):
    """The numbers of the migrations this database has had."""
    if "schema_migrations" not in _tables(conn):
        return set()
    return {n for (n,) in conn.execute("SELECT number FROM schema_migrations")}


def pending(conn):
    done = applied(conn)
    return [m for m in MIGRATIONS if m.number not in done]


def is_new(conn):
    """An empty database (no tables at all): built straight to the latest, as there's nothing in it to lose."""
    return not _tables(conn)


def run(conn, migrations):
    """Apply these migrations in order, each in its own transaction, recording each. Stops at the first failure,
    leaving the database at the last one that succeeded. (The record table is made inside the transaction too, so a
    refused or failed first migration leaves no trace.)"""
    for m in migrations:
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute(RECORD)
            m.apply(conn)
            conn.execute("INSERT INTO schema_migrations (number, name, applied_at) VALUES (?, ?, ?)",
                         (m.number, m.name, datetime.now(timezone.utc).replace(microsecond=0).isoformat()))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise


def check_current(conn, path):
    """Raise SchemaBehind if this database needs migrations the code has."""
    waiting = pending(conn)
    if waiting:
        names = ", ".join(f"{m.number} ({m.name.split(':')[0]})" for m in waiting)
        raise SchemaBehind(f"The database at {path} is behind the code: migration{'s' if len(waiting) > 1 else ''} "
                           f"{names} still to run. Run `python -I tools/catalogue.py migrate-schema` first.")


def backup(path):
    """A consistent copy of the database beside it, dated (SQLite's backup, so the WAL is taken in too). Returns
    where it went. Never overwrites an earlier backup."""
    path = Path(path)
    stamp = datetime.now().strftime("%Y-%m-%d")
    target = path.with_name(f"{path.stem}.{stamp}.backup{path.suffix}")
    n = 2
    while target.exists():
        target = path.with_name(f"{path.stem}.{stamp}-{n}.backup{path.suffix}")
        n += 1
    src = sqlite3.connect(path)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return target


def migrate_schema(path, show_plan=False, yes=False, out=sys.stderr):
    """The `migrate-schema` command: list what's pending; with `show_plan`, print each data-changing migration's
    plan and stop; otherwise back up and run them (data-changing ones only with `yes`). Returns the numbers run."""
    path = Path(path)
    conn = sqlite3.connect(path, timeout=60, isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        waiting = pending(conn)
        if not waiting:
            print(f"Schema up to date (migration {LATEST}): {path}", file=out)
            return []
        print(f"{len(waiting)} migration{'s' if len(waiting) > 1 else ''} to run on {path}:", file=out)
        for m in waiting:
            print(f"  {m.number}. {m.name}" + ("  [changes stored data]" if m.changes_data else ""), file=out)
        corrections = [m for m in waiting if m.changes_data]
        if show_plan or (corrections and not yes):
            for m in corrections:
                print(f"\nPlan for {m.number}. {m.name}:\n{m.plan(conn) if m.plan else '(no plan given)'}", file=out)
            if not show_plan:
                print("\nThese change stored data: review the plan above, then run again with --yes.", file=out)
            return []
        print(f"Backed up to {backup(path)}", file=out)
        run(conn, waiting)
        print(f"Done: now at migration {LATEST}.", file=out)
        return [m.number for m in waiting]
    finally:
        conn.close()
