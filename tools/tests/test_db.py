import io
import json
import sqlite3
import threading

import pytest

from rewind import db, store
from rewind.config import DATABASE
from rewind.store import migrations


def test_items_round_trip(database):
    entries = [
        {"id": "a", "kind": "tape", "status": "ok", "channel": "ITV", "title": "A"},
        {"id": "b", "key": "b/1.mp4", "kind": "episode", "status": "ok", "channel": "CBBC", "file": "1.mp4"},
        {"id": "c", "kind": "film", "status": "rejected", "reason": "film: no year"},
    ]
    store.items.save_items(entries)
    assert store.items.load_items() == entries   # sorted by key: a, b/1.mp4, c

    entries[0]["playable"] = False
    store.items.update_item(entries[0])
    assert store.items.load_items()[0]["playable"] is False

    store.items.save_items(entries[1:])   # a crawl replaces the whole catalogue
    assert [e["id"] for e in store.items.load_items()] == ["b", "c"]


def test_loudness(database):
    store.loudness.save_loudness("a/1.mp4", -23.5)
    store.loudness.save_loudness("a/2.mp4", None)   # couldn't be measured: remembered so it isn't tried again
    assert store.loudness.loudness() == {"a/1.mp4": -23.5, "a/2.mp4": None}


def test_caches(database):
    meta = {"metadata": {"identifier": "x", "title": "X"}, "files": [{"name": "x.mp4"}]}
    store.caches.save_archive_meta("x", meta)
    assert store.caches.archive_meta("x") == meta
    assert store.caches.archive_meta("y") is None
    assert store.caches.archive_identifiers() == {"x"}

    assert store.caches.web_cache_get("wiki_search_x") is store.caches.MISSING
    store.caches.web_cache_put("wiki_search_x", None)   # "nothing found" is an answer too
    assert store.caches.web_cache_get("wiki_search_x") is None


def test_writes_from_several_threads(database):
    """The crawl reads and caches metadata from a dozen threads at once."""
    def write(n):
        for i in range(20):
            store.caches.save_archive_meta(f"{n}-{i}", {"n": n, "i": i})

    threads = [threading.Thread(target=write, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(store.caches.archive_identifiers()) == 160


def red_dwarf():
    show = {"key": "tvmaze:152", "kind": "show", "name": "Red Dwarf", "year": 1988, "tvmaze": 152, "tmdb": 326,
            "genres": ["Sitcom", "Sci-Fi & Fantasy"], "first_shown_on": "BBC Two"}
    seasons = [{"number": 0, "first_aired": None, "year": None},
               {"number": 1, "first_aired": "1988-02-15", "year": 1988, "decade": "80s"}]
    episodes = [{"season": 1, "number": 1, "title": "The End", "aired": "1988-02-15"},
                {"season": 1, "number": 2, "title": "Future Echoes", "aired": "1988-02-22"},
                {"season": 0, "number": 1, "title": "Smeg Ups", "aired": "1994-01-01", "special": True}]
    return show, seasons, episodes


def test_titles_round_trip(database):
    show, seasons, episodes = red_dwarf()
    store.titles.save_title(show, seasons, episodes, [{"item": "rd-s01e01", "season": 1, "number": 1, "how": "numbers"}])
    [loaded] = store.titles.load_titles()
    assert {k: loaded[k] for k in show} == show   # columns and JSON data both come back
    assert [s["number"] for s in loaded["seasons"]] == [0, 1]
    assert loaded["seasons"][1]["decade"] == "80s"
    assert [(e["season"], e["number"]) for e in loaded["episodes"]] == [(0, 1), (1, 1), (1, 2)]
    assert loaded["episodes"][0]["special"] is True
    assert store.matches.load_matches() == {"rd-s01e01": {"title": "tvmaze:152", "season": 1, "number": 1, "how": "numbers"}}


def test_saving_a_title_again_replaces_it(database):
    show, seasons, episodes = red_dwarf()
    store.titles.save_title(show, seasons, episodes, [{"item": "a", "season": 1, "number": 1, "how": "numbers"}])
    store.titles.save_title({**show, "genres": ["Sitcom"]}, seasons[1:], episodes[:1])   # matches not given: kept as they were
    [loaded] = store.titles.load_titles()
    assert loaded["genres"] == ["Sitcom"]
    assert len(loaded["seasons"]) == 1 and len(loaded["episodes"]) == 1
    assert list(store.matches.load_matches()) == ["a"]
    store.matches.save_matches(show["key"], [{"item": "b", "season": None, "number": None, "how": "none"}])
    assert store.matches.load_matches() == {"b": {"title": "tvmaze:152", "season": None, "number": None, "how": "none"}}
    store.titles.delete_title(show["key"])
    assert store.titles.load_titles() == [] and store.matches.load_matches() == {}


def test_a_crawl_leaves_titles_alone(database):
    show, seasons, episodes = red_dwarf()
    store.titles.save_title(show, seasons, episodes, [{"item": "a", "season": 1, "number": 1, "how": "numbers"}])
    store.items.save_items([{"id": "a", "kind": "episode", "status": "ok"}])   # the crawl replaces every item
    assert len(store.titles.load_titles()) == 1 and len(store.matches.load_matches()) == 1


def test_load_titles_by_kind(database):
    show, seasons, episodes = red_dwarf()
    store.titles.save_title(show, seasons, episodes)
    store.titles.save_title({"key": "tmdb-film:14433", "kind": "film", "name": "Zulu", "year": 1964, "tvmaze": None,
                             "tmdb": 14433})
    assert [t["name"] for t in store.titles.load_titles("film")] == ["Zulu"]
    assert [t["name"] for t in store.titles.load_titles("show")] == ["Red Dwarf"]
    assert len(store.titles.load_titles()) == 2


def test_title_origin_defaults_to_discovered(database):
    show, seasons, episodes = red_dwarf()
    store.titles.save_title(show, seasons, episodes)   # saved without an origin
    [loaded] = store.titles.load_titles()
    assert loaded["origin"] == "discovered"
    assert loaded["links_checked_at"] is None and loaded["requested_at"] is None


def test_title_provenance_round_trips(database):
    show, seasons, episodes = red_dwarf()
    requested = {**show, "origin": "requested", "requested_at": "2026-11-02T10:00:00Z",
                 "links_checked_at": "2026-11-02T10:05:00Z"}
    store.titles.save_title(requested, seasons, episodes)
    [loaded] = store.titles.load_titles()
    assert loaded["origin"] == "requested"
    assert loaded["requested_at"] == "2026-11-02T10:00:00Z"
    assert loaded["links_checked_at"] == "2026-11-02T10:05:00Z"


def test_save_title_keeps_provenance_when_rewritten_without_it(database):
    """match rebuilds a title row knowing nothing of the provenance columns; the rewrite must not lose them."""
    show, seasons, episodes = red_dwarf()
    store.titles.save_title({**show, "origin": "requested", "requested_at": "2026-11-02T10:00:00Z",
                   "links_checked_at": "2026-11-02T10:05:00Z"}, seasons, episodes)
    # a provenance-blind rewrite (as match does): fresh row, no origin/timestamps, changed label
    store.titles.save_title({**show, "genres": ["Sitcom"]}, seasons, episodes)
    [loaded] = store.titles.load_titles()
    assert loaded["genres"] == ["Sitcom"]                       # the rebuild's change took
    assert loaded["origin"] == "requested"                      # ...but provenance was carried forward
    assert loaded["requested_at"] == "2026-11-02T10:00:00Z"
    assert loaded["links_checked_at"] == "2026-11-02T10:05:00Z"


def test_origin_is_one_directional(database):
    show, seasons, episodes = red_dwarf()
    store.titles.save_title({**show, "origin": "requested"}, seasons, episodes)
    store.titles.save_title({**show, "origin": "discovered"}, seasons, episodes)   # a rebuild can't revert it
    assert store.titles.load_titles()[0]["origin"] == "requested"


def test_a_requested_title_is_not_auto_deleted(database):
    show, seasons, episodes = red_dwarf()
    store.titles.save_title({**show, "origin": "requested"}, seasons, episodes)
    assert store.titles.delete_title(show["key"]) is False          # kept: it records a human's request
    assert len(store.titles.load_titles()) == 1
    assert store.titles.delete_title(show["key"], force=True) is True   # an explicit removal still works
    assert store.titles.load_titles() == []


def test_a_discovered_title_is_deleted_normally(database):
    show, seasons, episodes = red_dwarf()
    store.titles.save_title(show, seasons, episodes)                # origin defaults to discovered
    assert store.titles.delete_title(show["key"]) is True
    assert store.titles.load_titles() == []


# ---------- schema migrations (foundations R1) ----------

def pre_provenance_db(path):
    """A database as made before the provenance columns: a titles table without them, one title in it."""
    with sqlite3.connect(path) as old:
        old.execute("CREATE TABLE titles (key TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, "
                    "year INTEGER, tvmaze INTEGER, tmdb INTEGER, data TEXT NOT NULL)")
        old.execute("INSERT INTO titles (key, kind, name, year, tvmaze, tmdb, data) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    ("tvmaze:152", "show", "Red Dwarf", 1988, 152, 326, json.dumps({"genres": ["Sitcom"]})))
    old.close()
    return path


def test_a_new_database_is_built_to_the_latest_schema_and_recorded(database):
    store.titles.load_titles()   # opening it builds it
    rows = db.connection().execute("SELECT number, name FROM schema_migrations ORDER BY number").fetchall()
    assert [n for n, _ in rows] == [m.number for m in migrations.MIGRATIONS]


def test_an_existing_database_behind_the_code_refuses_to_open(tmp_path, monkeypatch):
    """Opening applies no migrations to an existing database: it says to run migrate-schema (R1.1)."""
    monkeypatch.setattr(DATABASE, "path", pre_provenance_db(tmp_path / "old.db"))
    with pytest.raises(migrations.SchemaBehind, match="migrate-schema"):
        store.titles.load_titles()
    with sqlite3.connect(DATABASE.path) as raw:   # and nothing was changed by trying
        assert "origin" not in {r[1] for r in raw.execute("PRAGMA table_info(titles)")}


def test_migrate_schema_backs_up_then_brings_an_old_database_up_to_date(tmp_path, monkeypatch):
    """The baseline adds the columns an older database lacks, existing rows defaulting, after a backup (R1.2, R1.4)."""
    path = pre_provenance_db(tmp_path / "old.db")
    out = io.StringIO()
    assert migrations.migrate_schema(path, out=out) == [1]
    [backup] = list(tmp_path.glob("old.*.backup.db"))
    with sqlite3.connect(backup) as b:   # the backup is the database as it was
        assert "origin" not in {r[1] for r in b.execute("PRAGMA table_info(titles)")}
    monkeypatch.setattr(DATABASE, "path", path)
    [loaded] = store.titles.load_titles()
    assert loaded["name"] == "Red Dwarf" and loaded["genres"] == ["Sitcom"]   # existing data intact
    assert loaded["origin"] == "discovered"                                   # back-filled by the default
    assert loaded["links_checked_at"] is None and loaded["requested_at"] is None
    assert migrations.migrate_schema(path, out=out) == []                     # run once: nothing left to do
    assert "up to date" in out.getvalue()


def test_a_second_backup_the_same_day_does_not_overwrite_the_first(tmp_path):
    path = pre_provenance_db(tmp_path / "old.db")
    first, second = migrations.backup(path), migrations.backup(path)
    assert first != second and first.exists() and second.exists()


def test_a_database_from_before_titles_is_refused_not_dropped(tmp_path):
    """The old setup dropped the `shows` table on open. Nothing drops on open now; the baseline refuses it."""
    path = tmp_path / "ancient.db"
    with sqlite3.connect(path) as old:
        old.executescript("CREATE TABLE shows (key TEXT PRIMARY KEY, data TEXT); INSERT INTO shows VALUES ('x', '{}');")
    old.close()
    with pytest.raises(migrations.CannotMigrate, match="shows"):
        migrations.migrate_schema(path, out=io.StringIO())
    with sqlite3.connect(path) as raw:   # left exactly as it was
        assert raw.execute("SELECT key FROM shows").fetchall() == [("x",)]
        assert raw.execute("SELECT 1 FROM sqlite_master WHERE name = 'schema_migrations'").fetchone() is None


def test_a_data_changing_migration_waits_for_yes_after_its_plan(tmp_path, monkeypatch):
    """A migration that changes stored data shows its plan and runs only with --yes (R1.3)."""
    path = tmp_path / "plan.db"
    monkeypatch.setattr(DATABASE, "path", path)
    store.titles.save_title({"key": "a", "kind": "film", "name": "A", "year": 1990, "tvmaze": None, "tmdb": None})
    ran = []
    renamer = migrations.Migration(
        len(migrations.MIGRATIONS) + 1, "rename every title", lambda conn: ran.append(True)
        or conn.execute("UPDATE titles SET name = name || '!'"), changes_data=True,
        plan=lambda conn: f"{conn.execute('SELECT COUNT(*) FROM titles').fetchone()[0]} titles renamed")
    monkeypatch.setattr(migrations, "MIGRATIONS", [*migrations.MIGRATIONS, renamer])

    out = io.StringIO()
    assert migrations.migrate_schema(path, out=out) == []                  # not without --yes
    assert "1 titles renamed" in out.getvalue() and ran == []
    assert migrations.migrate_schema(path, show_plan=True, out=out) == []  # --plan only shows
    assert ran == []
    assert migrations.migrate_schema(path, yes=True, out=out) == [renamer.number]
    with sqlite3.connect(path) as raw:
        assert raw.execute("SELECT name FROM titles").fetchone() == ("A!",)


def test_a_failing_migration_leaves_the_database_at_the_last_good_one(tmp_path, monkeypatch):
    path = tmp_path / "fail.db"
    monkeypatch.setattr(DATABASE, "path", path)
    store.titles.load_titles()   # built to the latest
    n = len(migrations.MIGRATIONS)

    def breaks(conn):
        conn.execute("CREATE TABLE half_done (x)")
        raise RuntimeError("went wrong")
    monkeypatch.setattr(migrations, "MIGRATIONS", [*migrations.MIGRATIONS,
                                                   migrations.Migration(n + 1, "fine", lambda c: c.execute(
                                                       "CREATE TABLE fine (x)")),
                                                   migrations.Migration(n + 2, "breaks", breaks)])
    with pytest.raises(RuntimeError, match="went wrong"):
        migrations.migrate_schema(path, out=io.StringIO())
    with sqlite3.connect(path) as raw:
        assert {r[0] for r in raw.execute("SELECT number FROM schema_migrations")} == set(range(1, n + 2))
        tables = {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "fine" in tables and "half_done" not in tables   # the failed one rolled back whole
