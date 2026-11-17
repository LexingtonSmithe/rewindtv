"""Schema migrations (foundations R1) on this schema: migration 1 is the schema, built new; later ones run once, after
a backup, data-changing ones only with --yes; a database behind the code refuses to open; a file that isn't this
schema is refused, never changed."""
import io
import json
import sqlite3

import pytest

from rewind.config import DATABASE
from rewind.store import connect, migrations, schema, views

# (migrations 18, 22 and 24, the titles.json, uploads.json and hand-lists moves: their own tests)
MOVE = {18: (lambda conn: None, lambda conn: "nothing"), 22: (lambda conn: None, lambda conn: "nothing"),
             24: (lambda conn: None, lambda conn: "nothing")}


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


def test_only_the_newest_backups_are_kept_and_nothing_else_beside_the_database(built):
    """They had piled up past 10 GB: after each backup only the newest KEEP_BACKUPS stay (a leftover -wal with them),
    and nothing else beside the database is touched."""
    import os
    other = built.with_name("rewind.consolidate-before.db")
    other.write_bytes(b"not a migrate-schema backup")
    made = [migrations.backup(built, keep=99) for _ in range(5)]
    for n, p in enumerate(made):
        os.utime(p, (n * 100, n * 100))   # (oldest first, whatever the clock)
    stray = made[0].with_name(made[0].name + "-wal")
    stray.write_bytes(b"")
    gone = migrations.prune_backups(built, keep=3)
    assert sorted(p.name for p in built.parent.glob("rewind.*.backup.db")) == sorted(p.name for p in made[2:])
    assert set(gone) == {made[0], made[1], stray}
    assert built.exists() and other.exists()
    migrations.backup(built)   # (and a new backup prunes by itself, to KEEP_BACKUPS)
    assert len(list(built.parent.glob("rewind.*.backup.db"))) == migrations.KEEP_BACKUPS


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
             13: (lambda conn: None, lambda conn: "nothing"),
             18: (lambda conn: None, lambda conn: "nothing"), 22: (lambda conn: None, lambda conn: "nothing"),
             24: (lambda conn: None, lambda conn: "nothing")}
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
             13: (lambda conn: None, lambda conn: "nothing"),
             18: (lambda conn: None, lambda conn: "nothing"), 22: (lambda conn: None, lambda conn: "nothing"),
             24: (lambda conn: None, lambda conn: "nothing")}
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
    # 9, 10 and 15 change no data; 14 (the views rebuilt) waits for --yes after its plan
    assert migrations.migrate_schema(old, yes=True, out=io.StringIO(), hooks=MOVE) == [9, 10, *range(14, migrations.LATEST + 1)]
    with sqlite3.connect(old) as conn:
        assert "wrong_reason" in columns(conn, "copies")
        assert 9 in migrations.applied(conn)


def old_views(conn):
    """The views as a database built before migration 9 had them: usable_copies without `wrong_reason IS NULL`."""
    for name, _sql in reversed(views.statements()):
        conn.execute(f"DROP VIEW {name}")
    for _name, sql in views.statements():
        conn.execute(sql.replace(" AND c.wrong_reason IS NULL", ""))


def test_a_database_built_before_migration_9_stops_counting_copies_marked_wrong(tmp_path):
    """Migration 14: on a database whose views predate migration 9, a copy marked wrong still counted as usable;
    the plan shows the change without making it, and after --yes it drops out of usable_copies and season_figures."""
    old = tmp_path / "old.db"
    raw = sqlite3.connect(old, isolation_level=None)
    raw.execute(migrations.RECORD + " STRICT")
    raw.execute("BEGIN")
    schema.create(raw)
    old_views(raw)
    for n in [*range(1, 9), 11, 12, 13]:
        raw.execute("INSERT INTO schema_migrations (number, name, applied_at) VALUES (?, ?, 'then')", (n, f"m{n}"))
    raw.execute("COMMIT")
    migrations.run(raw, [m for m in migrations.MIGRATIONS if m.number in (9, 10)])   # 9 adds the column, not the view
    raw.close()
    with sqlite3.connect(old) as conn:   # a show with one episode, its only copy marked wrong
        show = conn.execute("INSERT INTO titles (key, name, kind_id, resolve_version) VALUES "
                            "('a-show', 'A Show', (SELECT id FROM title_kinds WHERE name = 'show'), '1')").lastrowid
        conn.execute("INSERT INTO shows (title_id) VALUES (?)", (show,))
        episode = conn.execute("INSERT INTO episodes (show_id, season_number, episode_number, title) "
                               "VALUES (?, 1, 1, 'One')", (show,)).lastrowid
        item = conn.execute("INSERT INTO archive_items (identifier, status) VALUES ('an-upload', 'ok')").lastrowid
        media = conn.execute("INSERT INTO media_files (item_id, file_name, key, kind_id) VALUES "
                             "(?, 'one.mp4', 'an-upload/one.mp4', (SELECT MIN(id) FROM media_kinds))",
                             (item,)).lastrowid
        copy = conn.execute("INSERT INTO copies (media_file_id, title_id, episode_id, method_id, placed_at, "
                            "place_version, wrong_reason) VALUES (?, ?, ?, (SELECT MIN(id) FROM match_methods), "
                            "'then', '1', 'another series')", (media, show, episode)).lastrowid
    with sqlite3.connect(old) as conn:   # before: the wrong copy counts
        assert conn.execute("SELECT id FROM usable_copies").fetchall() == [(copy,)]
        assert conn.execute("SELECT episodes_available FROM season_figures").fetchall() == [(1,)]

    out = io.StringIO()
    assert migrations.migrate_schema(old, out=out) == []   # waits for --yes, showing the plan
    assert "1 live copies are marked wrong" in out.getvalue()
    assert "usable copies: 1 -> 0" in out.getvalue() and "A Show: 1 -> 0 episodes" in out.getvalue()
    with sqlite3.connect(old) as conn:   # the plan changed nothing
        assert conn.execute("SELECT COUNT(*) FROM usable_copies").fetchone() == (1,)

    assert migrations.migrate_schema(old, yes=True, out=io.StringIO(), hooks=MOVE) == [*range(14, migrations.LATEST + 1)]
    with sqlite3.connect(old) as conn:
        assert conn.execute("SELECT COUNT(*) FROM usable_copies").fetchone() == (0,)
        assert conn.execute("SELECT episodes_available FROM season_figures").fetchall() == [(0,)]
        assert conn.execute("SELECT available FROM title_availability").fetchall() == [(0,)]
        assert conn.execute("SELECT COUNT(*) FROM copies").fetchone() == (1,)   # the copy itself is kept


def test_migration_25_names_event_files_by_the_event_and_who_played(built):
    """An event's night added by link had no file title or chapters (blank on the cards and guide): named from the
    event and its episode after --yes. A file with a title already, and a show's file, are left alone."""
    conn = sqlite3.connect(built, isolation_level=None)
    conn.execute("DELETE FROM schema_migrations WHERE number = 25")
    kinds = dict(conn.execute("SELECT name, id FROM title_kinds"))

    def title(key, name, kind):
        tid = conn.execute("INSERT INTO titles (key, name, kind_id, resolve_version) VALUES (?, ?, ?, '1')",
                           (key, name, kinds[kind])).lastrowid
        conn.execute(f"INSERT INTO {'events' if kind == 'event' else 'shows'} (title_id) VALUES (?)", (tid,))
        return tid

    def night(tid, number, who, file_title=None):
        ep = conn.execute("INSERT INTO episodes (show_id, season_number, episode_number, title) VALUES (?, 1, ?, ?)",
                          (tid, number, who)).lastrowid
        item = conn.execute("INSERT INTO archive_items (identifier, status) VALUES (?, 'ok')",
                            (f"up-{tid}-{number}",)).lastrowid
        media = conn.execute("INSERT INTO media_files (item_id, file_name, key, kind_id, title, chapters) VALUES "
                             "(?, 'n.mp4', ?, (SELECT MIN(id) FROM media_kinds), ?, '[]')",
                             (item, f"up-{tid}-{number}/n.mp4", file_title)).lastrowid
        conn.execute("INSERT INTO copies (media_file_id, title_id, episode_id, method_id, placed_at, place_version) "
                     "VALUES (?, ?, ?, (SELECT MIN(id) FROM match_methods), 'then', '1')", (media, tid, ep))
        return media

    cup = title("event:fa-cup-final", "FA Cup Final", "event")
    final = night(cup, 1, "Arsenal vs Chelsea")
    named = night(cup, 2, "Spurs vs Leeds", file_title="Kept as it is")
    show = night(title("tvmaze:1", "A Show", "show"), 1, "One")
    conn.close()

    out = io.StringIO()
    assert migrations.migrate_schema(built, out=out) == []   # waits for --yes, showing the plan
    assert "1 event files across 1 events" in out.getvalue() and "'FA Cup Final'" in out.getvalue()
    assert migrations.migrate_schema(built, yes=True, out=io.StringIO()) == [25]
    with sqlite3.connect(built) as conn:
        files = {i: (t, c) for i, t, c in conn.execute("SELECT id, title, chapters FROM media_files")}
        exact = conn.execute("SELECT timing_id FROM media_files WHERE id = ?", (final,)).fetchone()[0]
        assert conn.execute("SELECT name FROM timings WHERE id = ?", (exact,)).fetchone() == ("exact",)
    assert files[final][0] == "FA Cup Final"
    assert json.loads(files[final][1]) == [{"at": 0, "title": "FA Cup Final", "episode": "Arsenal vs Chelsea"}]
    assert files[named] == ("Kept as it is", "[]") and files[show] == (None, "[]")


def test_migration_26_groups_the_wrestling_events_under_wwf_then_wwe(built):
    """Each pay-per-view was its own event: its nights move to WWF (before the rename on 6 May 2002) or WWE, keeping
    their copies and the owner's requests, numbered by date; the old titles go; football is left alone."""
    conn = sqlite3.connect(built, isolation_level=None)
    conn.execute("DELETE FROM schema_migrations WHERE number IN (26, 27)")
    event =conn.execute("SELECT id FROM title_kinds WHERE name = 'event'").fetchone()[0]
    link = conn.execute("SELECT id FROM value_sources WHERE name = 'hand-link'").fetchone()[0]

    def title(key, name, genre, rating):
        tid = conn.execute("INSERT INTO titles (key, name, kind_id, origin, requested_at, resolve_version, "
                           "wikipedia_link) VALUES (?, ?, ?, 'requested', '2026-11-10', '1', 'https://wrong')",
                           (key, name, event)).lastrowid
        conn.execute("INSERT INTO events (title_id) VALUES (?)", (tid,))
        conn.execute("INSERT INTO title_genres (title_id, genre_id, role, source_id, sort) VALUES "
                     "(?, (SELECT id FROM genres WHERE name = ?), 'genre', ?, 0)", (tid, genre, link))
        conn.execute("INSERT INTO title_values (title_id, field, value, source_id, set_at) VALUES "
                     "(?, 'rating', ?, ?, 'then')", (tid, json.dumps(rating), link))
        return tid

    def night(tid, who, aired):
        ep = conn.execute("INSERT INTO episodes (show_id, season_number, episode_number, title, aired) VALUES "
                          "(?, 1, (SELECT IFNULL(MAX(episode_number), 0) + 1 FROM episodes WHERE show_id = ?), ?, ?)",
                          (tid, tid, who, aired)).lastrowid
        item = conn.execute("INSERT INTO archive_items (identifier, status) VALUES (?, 'ok')", (who,)).lastrowid
        media = conn.execute("INSERT INTO media_files (item_id, file_name, key, kind_id) VALUES "
                             "(?, 'n.mp4', ?, (SELECT MIN(id) FROM media_kinds))", (item, who)).lastrowid
        copy = conn.execute("INSERT INTO copies (media_file_id, title_id, episode_id, method_id, placed_at, "
                            "place_version) VALUES (?, ?, ?, (SELECT MIN(id) FROM match_methods), 'then', '1')",
                            (media, tid, ep)).lastrowid
        conn.execute("INSERT INTO owner_requests (made_at, via_id, request, title_id, copy_id, outcome) VALUES "
                     "('then', (SELECT MIN(id) FROM request_sources), '{}', ?, ?, 'added')", (tid, copy))
        return copy

    slam = title("event:summerslam", "SummerSlam", "Pro Wrestling", "12")
    later = night(slam, "SummerSlam 2005", "2005-08-21")
    first = night(slam, "SummerSlam 2001", "2001-08-19")
    lash = title("event:backlash", "Backlash", "Pro Wrestling", "12")
    middle = night(lash, "Backlash 2002", "2002-04-21")
    cup = title("event:fa-cup-final", "FA Cup Final", "Football", "U")
    night(cup, "Arsenal vs Chelsea", "2002-05-04")
    conn.close()

    out = io.StringIO()
    assert migrations.migrate_schema(built, out=out) == []   # waits for --yes, showing the plan
    assert "2 wrestling events become WWF (2 nights) and WWE (1 nights)" in out.getvalue()
    assert "SummerSlam: SummerSlam 2001 (2001-08-19)  ->  WWF: SummerSlam 2001" in out.getvalue()
    assert migrations.migrate_schema(built, yes=True, out=io.StringIO()) == [26, 27]
    with sqlite3.connect(built) as conn:
        names = {k: n for k, n in conn.execute("SELECT key, name FROM titles")}
        assert names == {"event:wwf": "WWF", "event:wwe": "WWE", "event:fa-cup-final": "FA Cup Final"}
        eps = conn.execute("SELECT t.name, e.episode_number, e.title FROM episodes e JOIN titles t ON t.id = e.show_id "
                           "WHERE t.key LIKE 'event:ww%' ORDER BY t.name, e.episode_number").fetchall()
        assert eps == [("WWE", 1, "SummerSlam 2005"), ("WWF", 1, "SummerSlam 2001"), ("WWF", 2, "Backlash 2002")]
        on = dict(conn.execute("SELECT c.id, t.key FROM copies c JOIN titles t ON t.id = c.title_id"))
        assert (on[first], on[middle], on[later]) == ("event:wwf", "event:wwf", "event:wwe")
        asked = dict(conn.execute("SELECT r.copy_id, t.key FROM owner_requests r JOIN titles t ON t.id = r.title_id"))
        assert asked[first] == "event:wwf" and asked[later] == "event:wwe"
        wwf = dict(conn.execute("SELECT v.field, v.value FROM title_values v JOIN titles t ON t.id = v.title_id "
                                "WHERE t.key = 'event:wwf'"))
        assert wwf == {"rating": '"12"', "wikipedia_link": '"https://en.wikipedia.org/wiki/WWE"'}
        assert conn.execute("SELECT COUNT(*) FROM events").fetchone() == (3,)


def test_migration_27_renames_event_files_after_their_event_as_it_is_now(built):
    """A file added by link to an event carries the name it had (migration 25's "SummerSlam"): named again from the
    event and episode as stored now. A file named so already, and a file placed some other way, are left alone."""
    conn = sqlite3.connect(built, isolation_level=None)
    conn.execute("DELETE FROM schema_migrations WHERE number = 27")
    tid = conn.execute("INSERT INTO titles (key, name, kind_id, resolve_version) VALUES ('event:wwf', 'WWF', "
                       "(SELECT id FROM title_kinds WHERE name = 'event'), '1')").lastrowid
    conn.execute("INSERT INTO events (title_id) VALUES (?)", (tid,))

    def night(number, who, title, chapters, method):
        ep = conn.execute("INSERT INTO episodes (show_id, season_number, episode_number, title) VALUES (?, 1, ?, ?)",
                          (tid, number, who)).lastrowid
        item = conn.execute("INSERT INTO archive_items (identifier, status) VALUES (?, 'ok')", (who,)).lastrowid
        media = conn.execute("INSERT INTO media_files (item_id, file_name, key, kind_id, title, chapters) VALUES "
                             "(?, 'n.mp4', ?, (SELECT MIN(id) FROM media_kinds), ?, ?)",
                             (item, who, title, json.dumps(chapters))).lastrowid
        conn.execute("INSERT INTO copies (media_file_id, title_id, episode_id, method_id, placed_at, place_version) "
                     "VALUES (?, ?, ?, (SELECT id FROM match_methods WHERE name = ?), 'then', '1')",
                     (media, tid, ep, method))
        return media

    stale = night(1, "SummerSlam 2001", "SummerSlam", [{"at": 0, "title": "SummerSlam", "episode": "SummerSlam 2001"}],
                  "hand-link")
    right = [{"at": 0, "title": "WWF", "episode": "Backlash 1999"}]
    named = night(2, "Backlash 1999", "WWF", right, "hand-link")
    crawled = night(3, "Royal Rumble 1990", "Royal Rumble 1990 (VHS)", [], "title")
    conn.close()

    out = io.StringIO()
    assert migrations.migrate_schema(built, show_plan=True, out=out) == []
    assert "1 event files added by link" in out.getvalue()
    assert migrations.migrate_schema(built, yes=True, out=io.StringIO()) == [27]
    with sqlite3.connect(built) as conn:
        files = {i: (t, json.loads(c)) for i, t, c in conn.execute("SELECT id, title, chapters FROM media_files")}
    assert files[stale] == ("WWF", [{"at": 0, "title": "WWF", "episode": "SummerSlam 2001"}])
    assert files[named] == ("WWF", right) and files[crawled] == ("Royal Rumble 1990 (VHS)", [])


def test_migration_29_gives_the_two_films_their_release_years_and_leaves_the_rest(built):
    """Creepshow 2 and Death Rage carried an upload's year: each takes TMDB's, on the title and the film. One whose
    year has already been changed (here Death Rage, by hand) and any other film are left alone."""
    conn = sqlite3.connect(built, isolation_level=None)
    conn.execute("DELETE FROM schema_migrations WHERE number = 29")

    def film(key, name, year, release_year):
        tid = conn.execute("INSERT INTO titles (key, name, year, kind_id, resolve_version) VALUES (?, ?, ?, "
                           "(SELECT id FROM title_kinds WHERE name = 'film'), 'legacy')", (key, name, year)).lastrowid
        conn.execute("INSERT INTO films (title_id, tmdb_id, release_year) VALUES (?, ?, ?)",
                     (tid, int(key.split(":")[1]), release_year))

    film("tmdb-film:16288", "Creepshow 2", 1983, 1983)
    film("tmdb-film:114609", "Death Rage", 1977, 1977)   # (changed since it was found: not touched)
    film("tmdb-film:694", "The Shining", 1980, 1980)
    conn.close()

    out = io.StringIO()
    assert migrations.migrate_schema(built, show_plan=True, out=out) == []
    assert "1 films carry an upload's year" in out.getvalue() and "Creepshow 2: 1983 -> 1987" in out.getvalue()
    assert migrations.migrate_schema(built, yes=True, out=io.StringIO()) == [29]
    with sqlite3.connect(built) as conn:
        years = {k: (y, r) for k, y, r in conn.execute(
            "SELECT t.key, t.year, f.release_year FROM titles t JOIN films f ON f.title_id = t.id")}
    assert years == {"tmdb-film:16288": (1987, 1987), "tmdb-film:114609": (1977, 1977),
                     "tmdb-film:694": (1980, 1980)}


def test_migration_30_gives_the_leaked_films_tmdbs_titles_and_leaves_the_rest(built):
    """Three films carried their upload's title, rip tags and all: each takes TMDB's. One renamed since (here Kitten
    with a Whip), an initialism like D.O.A. and any other film are left alone."""
    conn = sqlite3.connect(built, isolation_level=None)
    conn.execute("DELETE FROM schema_migrations WHERE number = 30")

    def film(key, name):
        conn.execute("INSERT INTO titles (key, name, kind_id, resolve_version) VALUES (?, ?, "
                      "(SELECT id FROM title_kinds WHERE name = 'film'), 'legacy')", (key, name))

    film("tmdb-film:1270315", "Freezer Burn Dvdripxvid")
    film("tmdb-film:29193", "The. Spanish. Prisoner. . DVD. Rip")
    film("tmdb-film:42786", "Kitten With A Whip")   # (renamed since: not touched)
    film("tmdb-film:18995", "D.O.A.")
    conn.close()

    out = io.StringIO()
    assert migrations.migrate_schema(built, show_plan=True, out=out) == []
    assert "2 films carry their archive.org upload's title" in out.getvalue()
    assert "'Freezer Burn Dvdripxvid' -> 'Freezer Burn'" in out.getvalue()
    assert migrations.migrate_schema(built, yes=True, out=io.StringIO()) == [30]
    with sqlite3.connect(built) as conn:
        names = dict(conn.execute("SELECT key, name FROM titles"))
    assert names == {"tmdb-film:1270315": "Freezer Burn", "tmdb-film:29193": "The Spanish Prisoner",
                     "tmdb-film:42786": "Kitten With A Whip", "tmdb-film:18995": "D.O.A."}


def test_migration_32_queues_the_unread_files_on_live_copies_and_nothing_else(built):
    """Only a file measured (not estimated) as unreadable, with no length yet, on a live copy is queued again: one
    with a level, an estimated one, one on no copy, and one whose only copy is wrong are left alone."""
    conn = sqlite3.connect(built, isolation_level=None)
    conn.execute("DELETE FROM schema_migrations WHERE number = 32")
    tid = conn.execute("INSERT INTO titles (key, name, kind_id, resolve_version) VALUES ('tvmaze:1', 'Robot Wars', "
                       "(SELECT id FROM title_kinds WHERE name = 'show'), '1')").lastrowid

    def file(name, lufs, estimated=0, copy="live"):
        item = conn.execute("INSERT INTO archive_items (identifier, status) VALUES (?, 'ok')", (name,)).lastrowid
        fid = conn.execute("INSERT INTO media_files (item_id, file_name, key, kind_id, duration, loudness_check) "
                           "VALUES (?, 'f.mp4', ?, (SELECT MIN(id) FROM media_kinds), 1740, 1)", (item, name)).lastrowid
        conn.execute("INSERT INTO loudness (media_file_id, lufs, estimated, measured_at, method_version) "
                     "VALUES (?, ?, ?, 'then', '1')", (fid, lufs, estimated))
        if copy:
            conn.execute("INSERT INTO copies (media_file_id, title_id, method_id, placed_at, place_version, "
                         "wrong_reason) VALUES (?, ?, (SELECT MIN(id) FROM match_methods), 'then', '1', ?)",
                         (fid, tid, "wrong upload" if copy == "wrong" else None))
        return fid

    unread = file("rw-s01e06", None)
    left = [file("measured", -23.0), file("estimated", None, estimated=1), file("no-copy", None, copy=None),
            file("wrong", None, copy="wrong")]
    conn.close()

    out = io.StringIO()
    assert migrations.migrate_schema(built, show_plan=True, out=out) == []
    assert "1 files on live copies couldn't be read" in out.getvalue() and "rw-s01e06/f.mp4" in out.getvalue()
    assert migrations.migrate_schema(built, yes=True, out=io.StringIO()) == [32]
    with sqlite3.connect(built) as conn:
        checks = dict(conn.execute("SELECT id, loudness_check FROM media_files"))
    assert checks[unread] == 0 and all(checks[f] == 1 for f in left)


def at_migration_14(tmp_path):
    """A database recorded up to migration 14, with one show and one film in it."""
    old = tmp_path / "old.db"
    raw = sqlite3.connect(old, isolation_level=None)
    raw.execute(migrations.RECORD + " STRICT")
    raw.execute("BEGIN")
    schema.create(raw)
    for m in migrations.MIGRATIONS[1:14]:
        if not m.changes_data:
            m.apply(raw)
    for n in range(1, 15):
        raw.execute("INSERT INTO schema_migrations (number, name, applied_at) VALUES (?, ?, 'then')", (n, f"m{n}"))
    kinds = dict(raw.execute("SELECT name, id FROM title_kinds"))
    raw.execute("INSERT INTO titles (key, name, kind_id, origin, resolve_version) "
                "VALUES ('tvmaze:1', 'A Show', ?, 'requested', '1')", (kinds["show"],))
    raw.execute("INSERT INTO titles (key, name, kind_id, resolve_version) VALUES ('tmdb-film:1', 'A Film', ?, '1')",
                (kinds["film"],))
    raw.execute("COMMIT")
    raw.close()
    return old


def test_migration_15_adds_the_link_request_schema_and_changes_nothing_stored(tmp_path):
    """link-request design 2: lookup rows, request_sources, titles.requested_via (NULL on every existing row), the
    events table, owner_requests, and episodes allowed on an event. Additive (only 18, the move after it, waits for
    --yes)."""
    old = at_migration_14(tmp_path)
    assert migrations.migrate_schema(old, yes=True, out=io.StringIO(), hooks=MOVE) == [*range(15, migrations.LATEST + 1)]
    with sqlite3.connect(old) as conn:
        assert 15 in migrations.applied(conn)
        assert conn.execute("SELECT 1 FROM title_kinds WHERE name = 'event'").fetchone()
        assert conn.execute("SELECT strength FROM match_methods WHERE name = 'hand-link'").fetchone() == (1,)
        assert conn.execute("SELECT 1 FROM value_sources WHERE name = 'hand-link'").fetchone()
        assert [n for (n,) in conn.execute("SELECT name FROM request_sources ORDER BY sort")] == ["name", "link", "item"]
        assert conn.execute("SELECT key, origin, requested_via FROM titles ORDER BY key").fetchall() == [
            ("tmdb-film:1", "discovered", None), ("tvmaze:1", "requested", None)]
        assert {"events", "owner_requests"} <= migrations.tables(conn)


def test_after_migration_15_an_episode_may_belong_to_a_show_or_an_event_only(built):
    with sqlite3.connect(built) as conn:
        kinds = dict(conn.execute("SELECT name, id FROM title_kinds"))
        for key, kind in (("show", "show"), ("event", "event"), ("film", "film"), ("segment", "segment")):
            conn.execute("INSERT INTO titles (key, name, kind_id, resolve_version) VALUES (?, ?, ?, '1')",
                         (key, key, kinds[kind]))
        ids = dict(conn.execute("SELECT key, id FROM titles"))
        for key in ("show", "event"):
            conn.execute("INSERT INTO episodes (show_id, season_number, episode_number) VALUES (?, 1, 1)", (ids[key],))
        for key in ("film", "segment"):
            with pytest.raises(sqlite3.IntegrityError, match="an episode needs a show or an event"):
                conn.execute("INSERT INTO episodes (show_id, season_number, episode_number) VALUES (?, 1, 1)",
                             (ids[key],))
        conn.execute("INSERT INTO events (title_id) VALUES (?)", (ids["event"],))
        with pytest.raises(sqlite3.IntegrityError, match="an events row needs a title of kind event"):
            conn.execute("INSERT INTO events (title_id) VALUES (?)", (ids["show"],))


def test_request_sources_is_read_like_any_lookup_and_migration_1_stays_the_seed_snapshot(built):
    """request_sources is created by migration 15, not by migration 1: seed.json doesn't name it."""
    assert "request_sources" not in schema.seed()["lookups"]
    assert "request_sources" not in schema.LOOKUPS and "request_sources" in schema.ADDED_LOOKUPS
    with sqlite3.connect(built) as conn:
        from rewind.store import lookups
        assert lookups.id_of(conn, "request_sources", "link") is not None
