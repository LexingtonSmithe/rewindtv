"""The confirmed corrections worked out from stored data (title-matching R4.4, R6.8): the files' language and the
copies' checks, each the evidence half of a data-changing migration. On temp databases only; no network, nothing
touches the live database or the real reports/."""
import io
import sqlite3

import pytest

from rewind.library.steps import backfill
from rewind.store import archive, connect, copies, migrations, schema


def _migration_4_db(path):
    """A database built to migration 1 then brought through the schema-column migrations (2, 3, 4), so the
    data-changing back-fills (5, 6) are pending. Returns nothing; open it through the `f2` route's owners after
    pointing DATABASE at it."""
    raw = sqlite3.connect(path, isolation_level=None)
    raw.execute(migrations.RECORD + " STRICT")
    raw.execute("BEGIN")
    schema.create(raw)
    raw.execute("INSERT INTO schema_migrations (number, name, applied_at) VALUES (1, 'the schema', 'then')")
    raw.execute("COMMIT")
    migrations.run(raw, [m for m in migrations.MIGRATIONS if m.number in (2, 3, 4)])
    raw.close()


def _small_catalogue(f2):
    """A show with one episode and two unscored copies (as the import leaves them), one file with no language and a
    German-dubbed one, through the owners."""
    f2.show("tvmaze:1", "Red Dwarf", episodes=[(1, 1)])
    f2.file("eng", "a.mp4", title="Red Dwarf S01E01", duration=1800.0,
            item={"title": "Red Dwarf S01E01", "description": "BBC Two"})
    f2.file("ger", "b.mp4", title="Red Dwarf S01E01 German dub", duration=1800.0,
            item={"title": "Red Dwarf S01E01 German dub", "description": "auf Deutsch"})
    c1 = f2.place("tvmaze:1", ("eng", "a.mp4"), 1, 1, how="numbers")   # no checks: unscored
    c2 = f2.place("tvmaze:1", ("ger", "b.mp4"), 1, 1, how="numbers")
    return c1, c2


def test_the_language_plan_counts_and_writes_nothing(f2):
    _small_catalogue(f2)
    conn = connect.connection()
    before = {r for r in conn.execute("SELECT id, language FROM media_files")}
    text = backfill.plan_language(conn)
    assert "files with no language yet" in text
    assert {r for r in conn.execute("SELECT id, language FROM media_files")} == before   # nothing written


def test_the_language_back_fill_fills_files_and_flags_a_mismatch(f2):
    _small_catalogue(f2)
    # A file whose stored archive.org metadata says English, but whose text says German dub: the field stands, the
    # mismatch is flagged, both kept (R4.4).
    f2.file("conf", "c.mp4", title="A Show (German dub)", duration=1800.0,
            item={"title": "A Show (German dub)", "description": "auf Deutsch"})
    archive.save_raw_metadata("conf", {"metadata": {"language": "English"}})
    conn = connect.connection()
    conn.execute("BEGIN")
    backfill.apply_language(conn)
    conn.execute("COMMIT")
    eng = archive.file("eng", "a.mp4")
    ger = archive.file("ger", "b.mp4")
    conf = archive.file("conf", "c.mp4")
    # The English file has no archive.org language field stored and no cue, so nothing is said (left None).
    assert eng["language"] is None
    # The German file's text cue gives German; with no field there is no mismatch.
    assert ger["language"] == "German"
    assert ger["language_mismatch"] is None
    # The conflicting file: the field (English) stands; the mismatch is noted, both kept.
    assert conf["language"] == "English"
    assert conf["language_mismatch"] == "field=English; text=German"


def test_the_checks_back_fill_fills_every_unscored_copy_and_is_idempotent(f2):
    c1, c2 = _small_catalogue(f2)
    conn = connect.connection()
    conn.execute("BEGIN")
    backfill.apply_language(conn)   # language first (migration 5 runs before 6)
    filled = backfill.apply_checks(conn)
    conn.execute("COMMIT")
    assert filled == 2
    got = copies.scores([c1, c2])
    assert got[c1]["total"] > 0 and got[c2]["total"] > 0
    # German file: its language check disagrees (only English agrees, R4.4).
    checks = copies.checks_of([c2])[c2]
    assert any(c["check"] == "language" and c["result"] == "disagrees" for c in checks)
    # A re-run changes nothing.
    conn.execute("BEGIN")
    assert backfill.apply_checks(conn) == 0
    conn.execute("COMMIT")


def test_migrate_schema_plan_then_yes_runs_the_back_fill(f2, monkeypatch):
    from rewind.config import DATABASE
    from rewind.services.migrate_schema import HOOKS
    # Build a catalogue through the owners (on a fresh f2 database, at LATEST), then rewind the record so 4 and 5 are
    # pending again with the data in place — the state a real database is in after the import, before the back-fill.
    cid, ger_id = _small_catalogue(f2)
    path = DATABASE.path
    connect.close()
    with sqlite3.connect(path) as raw:
        raw.execute("DELETE FROM schema_migrations WHERE number IN (5, 6)")
        raw.commit()
    connect._checked.clear()

    out = io.StringIO()
    # --plan shows the plans and writes nothing.
    assert migrations.migrate_schema(path, show_plan=True, out=out, hooks=HOOKS) == []
    assert "copies with no checks get them" in out.getvalue()
    with sqlite3.connect(path) as raw:
        assert raw.execute("SELECT COUNT(*) FROM copy_checks").fetchone() == (0,)

    # --yes runs the corrections 5, 6 (2, 3, 4 were already applied to this file).
    assert migrations.migrate_schema(path, yes=True, out=out, hooks=HOOKS) == [5, 6]
    connect.close()
    connect._checked.clear()
    assert copies.scores([cid])[cid]["total"] > 0           # the checks were back-filled
    assert archive.file("ger", "b.mp4")["language"] == "German"   # the language was back-filled


def test_the_plan_runs_on_a_database_still_at_migration_1_without_the_schema_columns(f2, monkeypatch):
    """The ordering invariant (foundations R1): `migrate-schema --plan` on a live database at migration 1 must show
    every data-changing migration's plan without crashing, even though the schema-column migrations (2, 3, 4) have
    not been applied yet. The checks back-fill's plan reads titles through store.titles.TITLE_SELECT, which selects
    the enrichment columns (migration 4); before this was guarded, that plan crashed with
    `no such column: t.wikipedia_link`. Build a catalogue through the owners, then rewind it to migration 1 with the
    enrichment columns dropped — the exact shape of a real database before the back-fill."""
    from rewind.config import DATABASE
    from rewind.services.migrate_schema import HOOKS
    _small_catalogue(f2)                 # a show, an episode, two unscored copies, two files
    path = DATABASE.path
    connect.close()
    with sqlite3.connect(path) as raw:
        raw.execute("DELETE FROM schema_migrations WHERE number > 1")   # back to migration 1
        raw.execute("ALTER TABLE titles DROP COLUMN wikipedia_link")    # migration 4 (not applied yet)
        raw.execute("ALTER TABLE episodes DROP COLUMN summary")         # migration 4 (not applied yet)
        raw.execute("ALTER TABLE media_files DROP COLUMN language")           # migration 3 (not applied yet)
        raw.execute("ALTER TABLE media_files DROP COLUMN language_mismatch")  # migration 3 (not applied yet)
        raw.commit()
    connect._checked.clear()
    monkeypatch.setattr(migrations, "_programme_links", lambda: {})     # no network, no legacy file

    out = io.StringIO()
    assert migrations.migrate_schema(path, show_plan=True, out=out, hooks=HOOKS) == []   # --plan only shows
    text = out.getvalue()
    assert "files with no language yet" in text        # migration 5's plan ran
    assert "copies with no checks get them" in text    # migration 6's plan ran (the one that used to crash)
    assert "After migration 4 adds titles.wikipedia_link" in text   # migration 7's plan ran
    with sqlite3.connect(path) as raw:                              # --plan wrote nothing
        assert migrations.applied(raw) == {1}
        assert raw.execute("SELECT COUNT(*) FROM copy_checks").fetchone() == (0,)


def test_a_data_changing_migration_with_no_hook_cannot_run(tmp_path):
    path = tmp_path / "rewind.db"
    _migration_4_db(path)
    with pytest.raises(migrations.CannotMigrate, match="needs a hook"):
        migrations.migrate_schema(path, yes=True, out=io.StringIO(), hooks={})


def test_a_failing_hook_rolls_the_whole_migration_back(tmp_path):
    path = tmp_path / "rewind.db"
    _migration_4_db(path)

    def boom(conn):
        conn.execute("INSERT INTO genres (name, sort) VALUES ('Botched', 999)")
        raise RuntimeError("hook broke")
    hooks = {5: (boom, lambda conn: "5 files"), 6: (lambda conn: None, lambda conn: "6 copies")}
    with pytest.raises(RuntimeError, match="hook broke"):
        migrations.migrate_schema(path, yes=True, out=io.StringIO(), hooks=hooks)
    with sqlite3.connect(path) as raw:
        assert 5 not in migrations.applied(raw)                      # migration 5 rolled back
        assert raw.execute("SELECT COUNT(*) FROM genres WHERE name = 'Botched'").fetchone() == (0,)   # write undone


def test_a_fresh_database_is_at_latest_without_running_the_back_fill(tmp_path):
    path = tmp_path / "fresh.db"
    schema.open_new(path).close()
    with sqlite3.connect(path) as raw:
        assert migrations.applied(raw) == set(range(1, migrations.LATEST + 1))   # 4 and 5 recorded, not run
        assert raw.execute("SELECT COUNT(*) FROM copy_checks").fetchone() == (0,)
