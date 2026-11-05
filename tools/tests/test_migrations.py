"""Schema migrations (foundations R1) on this schema: migration 1 is the schema, built new; later ones run once, after
a backup, data-changing ones only with --yes; a database behind the code refuses to open; a file that isn't this
schema is refused, never changed."""
import io
import sqlite3

import pytest

from rewind.config import DATABASE
from rewind.store import connect, migrations, schema


@pytest.fixture
def built(tmp_path):
    path = tmp_path / "rewind.db"
    schema.open_new(path).close()
    return path


def with_migration(monkeypatch, *extra):
    monkeypatch.setattr(migrations, "MIGRATIONS", [*migrations.MIGRATIONS, *extra])
    monkeypatch.setattr(migrations, "LATEST", extra[-1].number)


def test_a_new_database_is_at_the_latest_and_needs_nothing(built):
    out = io.StringIO()
    assert migrations.migrate_schema(built, out=out) == []
    assert f"up to date (migration {migrations.LATEST})" in out.getvalue()
    assert not list(built.parent.glob("*.backup.db"))   # nothing to run: no backup made


def test_a_database_behind_the_code_refuses_to_open_until_migrated(built, monkeypatch):
    n = migrations.LATEST + 1
    added = migrations.Migration(n, "a new table", lambda conn: conn.execute("CREATE TABLE extra (x TEXT) STRICT"))
    with_migration(monkeypatch, added)
    monkeypatch.setattr(connect, "LATEST", n)
    monkeypatch.setattr(DATABASE, "path", built)
    connect.close()
    connect._checked.clear()
    with pytest.raises(migrations.SchemaBehind, match="migrate-schema"):
        connect.connection()
    assert migrations.migrate_schema(built, out=io.StringIO()) == [n]
    [backup] = list(built.parent.glob("rewind.*.backup.db"))
    with sqlite3.connect(backup) as b:   # the backup is the database as it was
        assert "extra" not in migrations.tables(b)
    connect._checked.clear()
    assert "extra" in migrations.tables(connect.connection())
    connect.close()


def test_a_data_changing_migration_waits_for_yes_after_its_plan(built, monkeypatch):
    ran = []
    n = migrations.LATEST + 1
    renamer = migrations.Migration(n, "rename every genre", lambda conn: ran.append(True)
                                   or conn.execute("UPDATE genres SET name = name || '!'"), changes_data=True,
                                   plan=lambda conn: f"{conn.execute('SELECT COUNT(*) FROM genres').fetchone()[0]} "
                                                     "genres renamed")
    with_migration(monkeypatch, renamer)
    out = io.StringIO()
    assert migrations.migrate_schema(built, out=out) == []                  # not without --yes
    assert "genres renamed" in out.getvalue() and ran == []
    assert migrations.migrate_schema(built, show_plan=True, out=out) == []  # --plan only shows
    assert ran == []
    assert migrations.migrate_schema(built, yes=True, out=out) == [n]
    assert sqlite3.connect(built).execute("SELECT name FROM genres WHERE name = 'Comedy!'").fetchone()


def test_a_failing_migration_leaves_the_database_at_the_last_good_one(built, monkeypatch):
    def breaks(conn):
        conn.execute("CREATE TABLE half_done (x TEXT) STRICT")
        raise RuntimeError("went wrong")
    n = migrations.LATEST
    with_migration(monkeypatch, migrations.Migration(n + 1, "fine", lambda c: c.execute("CREATE TABLE fine (x TEXT) STRICT")),
                   migrations.Migration(n + 2, "breaks", breaks))
    with pytest.raises(RuntimeError, match="went wrong"):
        migrations.migrate_schema(built, out=io.StringIO())
    with sqlite3.connect(built) as raw:
        assert migrations.applied(raw) == set(range(1, n + 2))
        assert "fine" in migrations.tables(raw) and "half_done" not in migrations.tables(raw)


def test_a_file_that_isnt_this_schema_is_refused_and_left_alone(tmp_path):
    old = tmp_path / "old.db"
    with sqlite3.connect(old) as raw:
        raw.execute("CREATE TABLE items (key TEXT PRIMARY KEY, data TEXT)")
    with pytest.raises(migrations.CannotMigrate, match="isn't this schema"):
        migrations.migrate_schema(old, out=io.StringIO())
    with sqlite3.connect(old) as raw:
        assert migrations.tables(raw) == {"items"}
    with pytest.raises(migrations.CannotMigrate, match="No database"):
        migrations.migrate_schema(tmp_path / "missing.db", out=io.StringIO())


def test_a_second_backup_the_same_day_does_not_overwrite_the_first(built):
    first, second = migrations.backup(built), migrations.backup(built)
    assert first != second and first.exists() and second.exists()


def columns(conn, table):
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def test_a_new_database_has_the_sibling_match_method(built):
    with sqlite3.connect(built) as raw:
        assert raw.execute("SELECT strength FROM match_methods WHERE name = 'sibling'").fetchone() == (1,)


def test_a_database_at_migration_1_migrates_to_what_a_new_one_is(built, tmp_path):
    old = tmp_path / "old.db"
    raw = sqlite3.connect(old, isolation_level=None)
    raw.execute(migrations.RECORD + " STRICT")
    raw.execute("BEGIN")
    schema.create(raw)
    raw.execute("INSERT INTO schema_migrations (number, name, applied_at) VALUES (1, 'the schema', 'then')")
    raw.execute("COMMIT")
    raw.close()
    # 5 and 6 change stored data, so they wait for --yes (and their hooks); on this empty database the hooks have
    # nothing to fill. The schema shape (tables, views, lookups) is the same as a fresh database all the same, as
    # 5 and 6 add none.
    hooks = {5: (lambda conn: None, lambda conn: "nothing"), 6: (lambda conn: None, lambda conn: "nothing"),
             8: (lambda conn: None, lambda conn: "nothing"), 11: (lambda conn: None, lambda conn: "nothing"),
             13: (lambda conn: None, lambda conn: "nothing")}
    assert migrations.migrate_schema(old, yes=True, out=io.StringIO(), hooks=hooks) == list(range(2, migrations.LATEST + 1))

    def shape(path):
        with sqlite3.connect(path) as conn:
            return (sorted(conn.execute("SELECT type, name, sql FROM sqlite_master")),
                    conn.execute("SELECT name, sort, strength FROM match_methods ORDER BY name").fetchall())
    assert shape(old) == shape(built)


def test_a_database_at_migration_1_gains_the_enrichment_columns_empty(tmp_path, monkeypatch):
    old = tmp_path / "old.db"
    raw = sqlite3.connect(old, isolation_level=None)
    raw.execute(migrations.RECORD + " STRICT")
    raw.execute("BEGIN")
    schema.create(raw)
    raw.execute("INSERT INTO schema_migrations (number, name, applied_at) VALUES (1, 'the schema', 'then')")
    raw.execute("INSERT INTO titles (key, name, kind_id, resolve_version) VALUES ('a-show', 'A Show', 1, '1')")
    raw.execute("COMMIT")
    assert "summary" not in columns(raw, "episodes") and "wikipedia_link" not in columns(raw, "titles")
    raw.close()
    # 5 and 6 change stored data from stored data alone; on this empty database their hooks have nothing to fill.
    # 7 seeds wikipedia_link from programmes.json: mock the file empty, so A Show matches nothing.
    hooks = {5: (lambda conn: None, lambda conn: "nothing"), 6: (lambda conn: None, lambda conn: "nothing"),
             8: (lambda conn: None, lambda conn: "nothing"), 11: (lambda conn: None, lambda conn: "nothing"),
             13: (lambda conn: None, lambda conn: "nothing")}
    monkeypatch.setattr(migrations, "_programme_links", lambda: {})
    assert migrations.migrate_schema(old, yes=True, out=io.StringIO(), hooks=hooks) == list(range(2, migrations.LATEST + 1))
    with sqlite3.connect(old) as conn:
        assert "summary" in columns(conn, "episodes") and "wikipedia_link" in columns(conn, "titles")
        assert conn.execute("SELECT wikipedia_link FROM titles").fetchall() == [(None,)]
        assert 4 in migrations.applied(conn)   # the enrichment columns are migration 4 now


def test_a_new_database_has_the_enrichment_columns(built):
    with sqlite3.connect(built) as conn:
        assert "summary" in columns(conn, "episodes") and "wikipedia_link" in columns(conn, "titles")


def test_a_new_database_has_the_wrong_reason_column_and_reaches_the_latest(built):
    """Migration 9 (wrong-copy-fallback R2): a fresh DB built by open_new runs bring_new_up_to_date, which records
    every migration up to LATEST and adds copies.wrong_reason (NULL on every row)."""
    with sqlite3.connect(built) as conn:
        assert "wrong_reason" in columns(conn, "copies")
        assert migrations.applied(conn) == set(range(1, migrations.LATEST + 1))
        assert 9 in migrations.applied(conn)
    assert migrations.migrate_schema(built, out=io.StringIO()) == []   # nothing left to run


def test_a_database_at_migration_8_gains_the_wrong_reason_column(tmp_path):
    """A DB recorded up to migration 8 but not 9 gains copies.wrong_reason when migrated (an additive ADD COLUMN,
    like migrations 3/4): migrate-schema reaches it, and it is NULL on every existing copy."""
    old = tmp_path / "old.db"
    raw = sqlite3.connect(old, isolation_level=None)
    raw.execute(migrations.RECORD + " STRICT")
    raw.execute("BEGIN")
    schema.create(raw)
    for n in [*range(1, 9), 11, 12, 13]:   # (11-13 change data: recorded so they don't wait for --yes)
        raw.execute("INSERT INTO schema_migrations (number, name, applied_at) VALUES (?, ?, 'then')", (n, f"m{n}"))
    raw.execute("COMMIT")
    assert "wrong_reason" not in columns(raw, "copies")
    raw.close()
    assert migrations.migrate_schema(old, out=io.StringIO()) == [9, 10]   # 9 and 10 pending, neither changes data
    with sqlite3.connect(old) as conn:
        assert "wrong_reason" in columns(conn, "copies")
        assert 9 in migrations.applied(conn)
