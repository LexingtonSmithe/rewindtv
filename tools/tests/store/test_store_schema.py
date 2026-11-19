"""The F2 schema (foundations R9–R15, contract sections 2–3): it builds, its lookups are seeded, and its rules hold."""
import re
import sqlite3

import pytest

from rewind.store import migrations, schema


@pytest.fixture
def f2(tmp_path):
    conn = schema.open_new(tmp_path / "f2.db")
    yield conn
    conn.close()


def one(conn, sql, *args):
    return conn.execute(sql, args).fetchone()[0]


def lookup(conn, table, name):
    return one(conn, f"SELECT id FROM {table} WHERE name = ?", name)


def title(conn, key, kind, name="X"):
    return conn.execute("INSERT INTO titles (key, kind_id, name, resolve_version) VALUES (?, ?, ?, 'legacy')",
                        (key, lookup(conn, "title_kinds", kind), name)).lastrowid


def media_file(conn, identifier="up", file_name="a.mp4", kind="episode", **cols):
    item = conn.execute("INSERT INTO archive_items (identifier, status) VALUES (?, 'ok')", (identifier,)).lastrowid
    names = ", ".join(["item_id", "file_name", "key", "kind_id", *cols])
    marks = ", ".join("?" * (4 + len(cols)))
    return conn.execute(f"INSERT INTO media_files ({names}) VALUES ({marks})",
                        (item, file_name, f"{identifier}/{file_name}", lookup(conn, "media_kinds", kind),
                         *cols.values())).lastrowid


def test_it_is_built_new_and_recorded(f2, tmp_path):
    assert [r[0] for r in f2.execute("SELECT number FROM schema_migrations")] == list(range(1, migrations.LATEST + 1))
    with pytest.raises(FileExistsError):
        schema.open_new(tmp_path / "f2.db")   # only ever built new


def test_lookups_are_seeded_in_order(f2):
    assert [r[0] for r in f2.execute("SELECT name FROM ratings ORDER BY sort")] == ["U", "PG", "12", "15", "18"]
    assert one(f2, "SELECT COUNT(*) FROM first_shown_on_channels") == 13
    assert one(f2, "SELECT strength FROM match_methods WHERE name = 'order'") == 0.5
    assert one(f2, "SELECT COUNT(*) FROM advert_categories") == 24


def test_the_genre_table_has_parents_words_and_subjects(f2):
    sitcom = f2.execute("SELECT g.name, p.name FROM genres g JOIN genres p ON p.id = g.parent_id "
                        "WHERE g.name = 'Sitcom'").fetchone()
    assert sitcom == ("Sitcom", "Comedy")
    assert one(f2, "SELECT COUNT(*) FROM genres WHERE parent_id IS NULL") == 18   # 17, and Romance (35)
    assert one(f2, "SELECT takes_subject FROM genres WHERE name = 'Quiz'") == 1
    assert one(f2, "SELECT COUNT(*) FROM genre_words") == one(f2, "SELECT COUNT(*) FROM genres")


def test_romance_joins_the_genre_table_after_drama(f2):
    from rewind.library import tags
    stored = [r[0] for r in f2.execute("SELECT name FROM genres ORDER BY sort")]
    assert stored == tags.ENTRIES   # the database's order is the code's
    assert one(f2, "SELECT COUNT(*) FROM genre_words") == one(f2, "SELECT COUNT(*) FROM genres")


def test_a_bad_genre_seed_fails_the_migration_whole(tmp_path, monkeypatch):
    data = schema.seed()
    data["genres"][0]["subs"].append({"name": "Broken", "takes_subject": False, "patterns": ["(unclosed"]})
    monkeypatch.setattr(schema, "seed", lambda: data)
    with pytest.raises(re.error):
        schema.open_new(tmp_path / "bad.db")
    assert not (tmp_path / "bad.db").exists()   # nothing half-built left behind


def test_an_extension_row_must_match_its_titles_kind(f2):
    film = title(f2, "tmdb-film:1", "film")
    with pytest.raises(sqlite3.IntegrityError, match="kind show"):
        f2.execute("INSERT INTO shows (title_id) VALUES (?)", (film,))
    with pytest.raises(sqlite3.IntegrityError, match="needs a show"):
        f2.execute("INSERT INTO episodes (show_id, season_number, episode_number) VALUES (?, 1, 1)", (film,))
    f2.execute("INSERT INTO films (title_id) VALUES (?)", (film,))   # its own kind is fine


def test_foreign_keys_and_strict_types_are_enforced(f2):
    with pytest.raises(sqlite3.IntegrityError):
        f2.execute("INSERT INTO titles (key, kind_id, name, resolve_version) VALUES ('k', 999, 'X', 'legacy')")
    with pytest.raises(sqlite3.IntegrityError):
        f2.execute("INSERT INTO titles (key, kind_id, name, year, resolve_version) VALUES ('k', 1, 'X', 'abc', 'v')")


def test_a_file_is_placed_once_per_place(f2):
    show = title(f2, "tvmaze:1", "show")
    ep = f2.execute("INSERT INTO episodes (show_id, season_number, episode_number) VALUES (?, 1, 1)", (show,)).lastrowid
    f = media_file(f2)
    numbers = lookup(f2, "match_methods", "numbers")
    place = "INSERT INTO copies (media_file_id, title_id, episode_id, method_id, placed_at, place_version) " \
            "VALUES (?, ?, ?, ?, 'now', 'legacy')"
    f2.execute(place, (f, show, ep, numbers))
    with pytest.raises(sqlite3.IntegrityError):
        f2.execute(place, (f, show, ep, numbers))
    other = title(f2, "tvmaze:2", "show")   # but the same file may be a copy of another title too
    f2.execute(place, (f, other, None, numbers))


def test_availability_views_count_only_usable_copies(f2):
    show = title(f2, "tvmaze:1", "show")
    eps = [f2.execute("INSERT INTO episodes (show_id, season_number, episode_number, aired) VALUES (?, 1, ?, ?)",
                      (show, n, f"1990-01-0{n}")).lastrowid for n in (1, 2, 3)]
    good, broken, unchecked = (media_file(f2, f"u{n}", playable=p) for n, p in ((1, 1), (2, 0), (3, None)))
    numbers = lookup(f2, "match_methods", "numbers")
    for f, e in ((good, eps[0]), (broken, eps[1]), (unchecked, eps[2])):
        f2.execute("INSERT INTO copies (media_file_id, title_id, episode_id, method_id, placed_at, place_version) "
                   "VALUES (?, ?, ?, ?, 'now', 'legacy')", (f, show, e, numbers))
    row = f2.execute("SELECT copies, episodes_listed, episodes_available, only_broken, available "
                     "FROM title_availability WHERE title_id = ?", (show,)).fetchone()
    assert row == (3, 3, 2, 1, 1)   # an unchecked copy counts, as the schedule counts it
    season = f2.execute("SELECT year, first_aired, episodes_listed, episodes_available FROM season_figures "
                        "WHERE show_id = ? AND season_number = 1", (show,)).fetchone()
    assert season == (1990, "1990-01-01", 3, 2)


def test_copy_scores_weigh_a_placing_by_order_at_half(f2):
    film = title(f2, "tmdb-film:1", "film")
    f = media_file(f2, kind="film")
    copy = f2.execute("INSERT INTO copies (media_file_id, title_id, method_id, placed_at, place_version) "
                      "VALUES (?, ?, ?, 'now', '1')", (f, film, lookup(f2, "match_methods", "order"))).lastrowid
    for check, result in (("placing", "agrees"), ("runtime", "agrees"), ("date", "unknown"), ("language", "disagrees")):
        f2.execute("INSERT INTO copy_checks (copy_id, check_id, result) VALUES (?, ?, ?)",
                   (copy, lookup(f2, "copy_check_kinds", check), result))
    row = f2.execute("SELECT agrees, disagrees, unknown, basis, total FROM copy_scores WHERE copy_id = ?",
                     (copy,)).fetchone()
    assert row == (1.5, 1, 1, 3, 4)
