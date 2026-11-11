"""Migration 7 (enrichment-display R5.3): seed titles.wikipedia_link from catalogue/programmes.json, once, with a plan,
as a confirmed data-changing correction. It fills only NULL links, matches by folded name, and is the only reader of
the legacy file for this. No network."""
import io
import json
import sqlite3

import pytest

from rewind.store import migrations, schema

READ_THE_FILE = migrations._programme_links   # the real reader, before any test fakes it


@pytest.fixture
def db_with_titles(tmp_path, monkeypatch):
    """A database at migration 6 (every migration but the seed; the enrichment columns are in, none filled) with
    four titles: one that matches a programmes.json entry by name, one whose accents must be folded to match, one
    already holding a link, and one that matches nothing."""
    path = tmp_path / "rewind.db"
    raw = sqlite3.connect(path, isolation_level=None)
    raw.execute(migrations.RECORD + " STRICT")
    raw.execute("BEGIN")
    schema.create(raw)
    # Everything but the seed (migration 7): 2, 3, 4 add columns; 5, 6 change data only. Migrations 8 (consolidate)
    # and 9 (copies.wrong_reason) are recorded too, so only 7 is left pending — this fixture tests the seed in
    # isolation, with no copies to consolidate.
    # (10, 11: Wikipedia entries; 13: siblings; 14: views; 15: link requests; 16: run guards; 17-19: values; 20: items;
    # 21, 22: upload excludes; 23, 24: the hand lists; 25: event files named; 26: wrestling grouped; 27: event files renamed)
    for n in [1, 2, 3, 4, 5, 6, *range(8, 28)]:
        raw.execute("INSERT INTO schema_migrations (number, name, applied_at) VALUES (?, ?, 'then')", (n, f"m{n}"))
    raw.execute("ALTER TABLE media_files ADD COLUMN language TEXT")           # migration 3
    raw.execute("ALTER TABLE media_files ADD COLUMN language_mismatch TEXT")  # migration 3
    raw.execute("ALTER TABLE episodes ADD COLUMN summary TEXT")               # migration 4
    raw.execute("ALTER TABLE titles ADD COLUMN wikipedia_link TEXT")          # migration 4
    raw.execute("ALTER TABLE copies ADD COLUMN wrong_reason TEXT")            # migration 9
    for i, (name, link) in enumerate([("Blue Peter", None), ("Pokémon", None),
                                      ("Grange Hill", "https://en.wikipedia.org/wiki/Grange_Hill_already"),
                                      ("A Made-up Show", None)], 1):
        raw.execute("INSERT INTO titles (key, name, kind_id, resolve_version, wikipedia_link) VALUES (?, ?, 1, '1', ?)",
                    (f"t{i}", name, link))
    raw.execute("COMMIT")
    raw.close()

    prog = tmp_path / "programmes.json"
    prog.write_text(json.dumps([
        {"name": "Blue Peter", "link": "https://en.wikipedia.org/wiki/Blue_Peter"},
        {"name": "Pokemon", "link": "https://en.wikipedia.org/wiki/Pokemon"},
        {"name": "Grange Hill", "link": "https://en.wikipedia.org/wiki/Grange_Hill"},
        {"name": "Nothing We Have", "link": "https://en.wikipedia.org/wiki/Nothing"},
    ]), encoding="utf-8")
    monkeypatch.setattr(migrations, "_programme_links", lambda: _links(prog))
    return path


def _links(prog):
    from rewind.library.text import name_key
    return {name_key(p["name"]): p["link"] for p in json.loads(prog.read_text(encoding="utf-8"))}


def links(path):
    with sqlite3.connect(path) as conn:
        return dict(conn.execute("SELECT name, wikipedia_link FROM titles"))


def test_the_plan_names_the_counts_a_sample_and_what_is_reversible(db_with_titles):
    out = io.StringIO()
    assert migrations.migrate_schema(db_with_titles, show_plan=True, out=out) == []   # --plan only shows
    text = out.getvalue()
    assert "2 titles would get a Wikipedia link" in text                              # Blue Peter and Pokémon
    assert "Blue Peter  ->  https://en.wikipedia.org/wiki/Blue_Peter" in text
    assert "1 titles with no link would match nothing" in text                        # A Made-up Show
    assert "Clear wikipedia_link" in text or "clear wikipedia_link" in text
    assert links(db_with_titles)["Blue Peter"] is None                                # nothing written yet


def test_the_plan_is_shown_even_before_migration_4_adds_the_column(tmp_path, monkeypatch):
    """A database still at migration 1 has no wikipedia_link column yet: --plan must describe the seed, not crash."""
    path = tmp_path / "old.db"
    raw = sqlite3.connect(path, isolation_level=None)
    raw.execute(migrations.RECORD + " STRICT")
    raw.execute("BEGIN")
    schema.create(raw)
    raw.execute("INSERT INTO schema_migrations (number, name, applied_at) VALUES (1, 'schema', 'then')")
    raw.execute("COMMIT")
    raw.close()
    monkeypatch.setattr(migrations, "_programme_links", lambda: {"a": "x", "b": "y"})
    out = io.StringIO()
    assert migrations.migrate_schema(path, show_plan=True, out=out) == []
    assert "After migration 4 adds titles.wikipedia_link" in out.getvalue() and "2 entries" in out.getvalue()


def test_without_yes_it_does_not_run(db_with_titles):
    assert migrations.migrate_schema(db_with_titles, out=io.StringIO()) == []
    assert links(db_with_titles)["Blue Peter"] is None


def test_with_yes_it_fills_only_null_links_by_folded_name_and_leaves_the_rest(db_with_titles):
    assert migrations.migrate_schema(db_with_titles, yes=True, out=io.StringIO()) == [7]
    got = links(db_with_titles)
    assert got["Blue Peter"] == "https://en.wikipedia.org/wiki/Blue_Peter"
    assert got["Pokémon"] == "https://en.wikipedia.org/wiki/Pokemon"                   # matched with accents folded
    assert got["Grange Hill"] == "https://en.wikipedia.org/wiki/Grange_Hill_already"   # already set: not touched
    assert got["A Made-up Show"] is None                                               # no entry: left for enrich


def test_the_migrations_name_fold_matches_the_librarys():
    """The one-off correction folds names itself (the store reaches nothing above it); it must agree with
    library.text.name_key so a title and its programmes.json entry still meet."""
    from rewind.library.text import name_key
    for name in ["Pokémon", "The Queen's Nose", "Gardeners’ World", "Tom & Jerry", "EastEnders", "'Allo 'Allo!",
                 "Blue Peter", None, ""]:
        assert migrations._name_key(name) == name_key(name), name


def test_programme_links_reads_the_config_file_and_folds_names(tmp_path, monkeypatch):
    prog = tmp_path / "programmes.json"
    prog.write_text(json.dumps([
        {"name": "Pokémon", "link": "https://en.wikipedia.org/wiki/Pokemon"},
        {"name": "No Link"},                                    # no link: skipped
        {"link": "https://en.wikipedia.org/wiki/No_Name"},      # no name: skipped
    ]), encoding="utf-8")
    monkeypatch.setattr(migrations, "legacy_programmes", lambda: prog)
    assert migrations._programme_links() == {"pokemon": "https://en.wikipedia.org/wiki/Pokemon"}


def test_a_new_database_records_7_without_running_it(f2):
    from rewind.store.connect import connection
    conn = connection()
    assert 7 in migrations.applied(conn)   # recorded as a data-changing migration without running (a fresh file)
    assert conn.execute("SELECT COUNT(*) FROM titles WHERE wikipedia_link IS NOT NULL").fetchone()[0] == 0


def test_with_the_list_retired_the_plan_says_so_and_the_seed_fills_nothing(db_with_titles, monkeypatch, tmp_path):
    """retire-programmes-json R5.2: once catalogue/programmes.json is gone, migration 7 still runs on a database that
    needs it, and does nothing."""
    monkeypatch.setattr(migrations, "_programme_links", READ_THE_FILE)   # (the fixture fakes the file's links)
    monkeypatch.setattr(migrations, "legacy_programmes", lambda: tmp_path / "gone.json")
    out = io.StringIO()
    assert migrations.migrate_schema(db_with_titles, show_plan=True, out=out) == []
    assert "programmes.json is gone: nothing to seed" in out.getvalue()
    assert migrations.migrate_schema(db_with_titles, yes=True, out=io.StringIO()) == [7]
    assert links(db_with_titles)["Blue Peter"] is None
