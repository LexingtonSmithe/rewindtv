"""Schema migrations (foundations R1): the only way the database's shape changes once it exists.

Migration 1 is the schema itself (store.schema), built only by `import-legacy` into a new file. Every later change is
a numbered migration here, run once, in its own transaction, recorded in `schema_migrations`. A database behind the
code refuses to open (store.connect raises SchemaBehind) until `migrate-schema` brings it up to date, after a
backup. A migration that changes stored data runs only once the owner has seen its plan (`migrate-schema --plan`,
then `--yes`): steering historic-data-changes.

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

# What marks a file as this schema's (any one missing: it isn't, and isn't migrated).
SCHEMA_TABLES = {"schema_migrations", "write_lock", "media_files", "copies", "titles"}


class SchemaBehind(RuntimeError):
    """The database is older than the code: it needs `migrate-schema` before it can be used."""


class CannotMigrate(RuntimeError):
    """The file can't be brought up to date by a migration (it isn't this schema, or needs the owner's attention)."""


@dataclass(frozen=True)
class Migration:
    number: int
    name: str
    apply: Callable[[sqlite3.Connection], None]
    changes_data: bool = False   # True: a correction, run only with --yes after its plan has been seen
    plan: Callable[[sqlite3.Connection], str] | None = None   # counts and a before/after sample, for --plan


def _built_new(conn):
    raise CannotMigrate("migration 1 is the schema itself: it's only built new, by `import-legacy`")


def _sibling_method(conn):
    """A lookup row only (title-matching R3.3): an upload left unplaced because it fits a sibling better."""
    conn.execute("INSERT INTO match_methods (name, sort, strength) "
                 "SELECT 'sibling', COALESCE(MAX(sort), 0) + 1, 1 FROM match_methods "
                 "WHERE NOT EXISTS (SELECT 1 FROM match_methods WHERE name = 'sibling')")


def _language_columns(conn):
    """The language an upload is in, and a note when its text points elsewhere (title-matching R4.4). Columns only:
    the values for files already stored are a separate, confirmed back-fill."""
    conn.execute("ALTER TABLE media_files ADD COLUMN language TEXT")
    conn.execute("ALTER TABLE media_files ADD COLUMN language_mismatch TEXT")
MIGRATIONS = [
    Migration(1, "the schema: items and files, copies, the catalogue normalised, lookups, views", _built_new),
    Migration(2, "match method: sibling", _sibling_method),
    Migration(3, "media files: language and language_mismatch", _language_columns),
    # Migration(4, "...", apply, changes_data=..., plan=...),   <- the next change goes here
]
LATEST = MIGRATIONS[-1].number
assert [m.number for m in MIGRATIONS] == list(range(1, LATEST + 1)), "migrations must be numbered 1, 2, 3… in order"


def tables(conn):
    return {n for (n,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def is_this_schema(conn):
    return SCHEMA_TABLES <= tables(conn)


def applied(conn):
    """The numbers of the migrations this database has had."""
    return {n for (n,) in conn.execute("SELECT number FROM schema_migrations")}


def pending(conn):
    done = applied(conn)
    return [m for m in MIGRATIONS if m.number not in done]


def run(conn, migrations):
    """Apply these migrations in order, each in its own transaction, recording each. Stops at the first failure,
    leaving the database at the last one that succeeded."""
    for m in migrations:
        conn.execute("BEGIN IMMEDIATE")
        try:
            m.apply(conn)
            conn.execute("INSERT INTO schema_migrations (number, name, applied_at) VALUES (?, ?, ?)",
                         (m.number, m.name, datetime.now(timezone.utc).replace(microsecond=0).isoformat()))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise


def bring_new_up_to_date(conn):
    """A database just built by `schema.open_new` holds migration 1: run the later migrations that change no stored
    data, and record the data-changing ones as applied without running them (a new file has nothing to correct)."""
    later = [m for m in MIGRATIONS if m.number > 1]
    run(conn, [m for m in later if not m.changes_data])
    for m in later:
        if m.changes_data:
            conn.execute("INSERT INTO schema_migrations (number, name, applied_at) VALUES (?, ?, ?)",
                         (m.number, m.name, datetime.now(timezone.utc).replace(microsecond=0).isoformat()))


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
    if not path.exists():
        raise CannotMigrate(f"No database at {path} (build one with `import-legacy`)")
    conn = sqlite3.connect(path, timeout=60, isolation_level=None)
    try:
        if not is_this_schema(conn):
            raise CannotMigrate(f"{path} isn't this schema's database (it's built by `import-legacy`, not migrated)")
        conn.execute("PRAGMA foreign_keys=ON")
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
