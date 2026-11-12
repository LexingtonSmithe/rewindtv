"""The architecture's rules, checked (foundations R17.2; steering: architecture-principles).

One owner per table (R2): only the store package writes the database. A write anywhere else would bypass the
owner's rules (provenance carried forward, a title and its matches changed together, …)."""
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "rewind"
STORE = PACKAGE / "store"
WRITES = re.compile(r"\b(INSERT|UPDATE|DELETE|REPLACE)\b")   # SQL that changes a table (upper case, as written)
REACHES_IN = re.compile(r"\bsqlite3\.connect\s*\(")   # opening a database file directly


def modules_outside_store():
    return [p for p in PACKAGE.rglob("*.py") if STORE not in p.parents]


def test_only_the_store_writes_the_database():
    offenders = [f"{p.relative_to(PACKAGE)}:{n}: {line.strip()}"
                 for p in modules_outside_store()
                 for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
                 if WRITES.search(line) and not line.lstrip().startswith("#")]
    assert offenders == [], "SQL that writes belongs in a store owner (foundations R2):\n" + "\n".join(offenders)


def test_nothing_outside_the_store_opens_the_database():
    offenders = [f"{p.relative_to(PACKAGE)}:{n}: {line.strip()}"
                 for p in modules_outside_store()
                 for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
                 if REACHES_IN.search(line)]
    assert offenders == [], "Open the database through store.connect, never sqlite3 directly:\n" + "\n".join(
        offenders)


def test_only_the_move_reads_titles_json():
    """Title-values R5.4: the owner's values live in the database; titles.json is read only by migration 18's step
    (and named in the migration list, which records it)."""
    allowed = {PACKAGE / "library" / "steps" / "title_values_import.py", STORE / "migrations.py"}
    offenders = [str(p.relative_to(PACKAGE)) for p in PACKAGE.rglob("*.py")
                 if p not in allowed and "titles.json" in p.read_text(encoding="utf-8")]
    assert offenders == [], "Nothing reads titles.json any more (title-values R5.4):\n" + "\n".join(offenders)


def test_only_the_move_reads_uploads_json():
    """Upload-excludes R2.3: the owner's excludes live in the database; uploads.json is read only by migration 22's
    step (named in the migration list and the table's owner, which say where its rows came from)."""
    allowed = {PACKAGE / "library" / "steps" / "upload_excludes_import.py", STORE / "migrations.py",
               STORE / "upload_excludes.py"}
    offenders = [str(p.relative_to(PACKAGE)) for p in PACKAGE.rglob("*.py")
                 if p not in allowed and "uploads.json" in p.read_text(encoding="utf-8")]
    assert offenders == [], "Nothing reads uploads.json any more (upload-excludes R2.3):\n" + "\n".join(offenders)


def test_only_the_move_reads_the_retired_hand_lists():
    """retire-hand-lists R4.3: the after-watershed, soaps, news and distinct-names lists are read only by migration 24's
    step."""
    retired = ("after_watershed.json", "soaps.json", "news.json", "distinct_names.json")
    allowed = {PACKAGE / "library" / "steps" / "hand_lists_import.py"}
    offenders = [f"{p.relative_to(PACKAGE)}: {name}" for p in PACKAGE.rglob("*.py") if p not in allowed
                 for name in retired if name in p.read_text(encoding="utf-8")]
    assert offenders == [], "Nothing reads the retired hand lists any more:\n" + "\n".join(offenders)


F2 = STORE
# Which F2 owner writes which tables (the architecture doc's "who writes what"; plan phase A). Nothing else may.
F2_OWNERS = {
    "lock.py": {"run_locks"},
    "archive.py": {"archive_items", "media_files", "adverts"},
    "loudness.py": {"loudness"},
    "titles.py": {"titles", "shows", "films", "segments", "events", "episodes", "title_genres", "title_countries",
                  "title_dayparts", "title_seasonal", "episode_seasonal"},
    "owner_requests.py": {"owner_requests"},
    "title_values.py": {"title_values", "name_pins"},
    "upload_excludes.py": {"upload_excludes"},
    "copies.py": {"copies", "copy_checks"},
    "caches.py": {"web_cache"},
    "viewer_reports.py": {"viewer_reports"},
    "wikipedia.py": {"wikipedia_entries"},
    "trailers.py": {"trailers"},
    "vhs_shelves.py": {"vhs_shelves"},
}
# schema.py builds (and seeds) a new file; import_legacy.py fills a new file once, until the legacy store is retired.
F2_BUILDERS = {"schema.py", "import_legacy.py", "migrations.py"}
TABLE_WRITES = (re.compile(r"\bINSERT\s+(?:OR\s+\w+\s+)?INTO\s+(\w+)"), re.compile(r"\bUPDATE\s+(\w+)\s+SET\b"),
                re.compile(r"\bDELETE\s+FROM\s+(\w+)"))


def tables_written(path):
    text = path.read_text(encoding="utf-8")
    return {t for pattern in TABLE_WRITES for t in pattern.findall(text)}


def test_each_f2_table_is_written_only_by_its_owner():
    problems = []
    for path in sorted(F2.glob("*.py")):
        if path.name in F2_BUILDERS or path.name == "__init__.py":
            continue
        written, allowed = tables_written(path), F2_OWNERS.get(path.name, set())
        if written - allowed:
            problems.append(f"{path.name} writes {sorted(written - allowed)}, owned by another module")
    assert problems == [], "\n".join(problems)


def test_the_f2_owners_between_them_own_every_table_a_service_may_write():
    """A table with no owner (or two) is a hole in the rule; the lookups and genre tables are the schema's (seeded
    there, changed by migrations), the migration record is migrations'."""
    import sqlite3

    from rewind.store import schema
    owned = [t for tables in F2_OWNERS.values() for t in tables]
    assert len(owned) == len(set(owned)), "a table has two owners"
    memory = sqlite3.connect(":memory:")
    memory.execute("CREATE TABLE schema_migrations (number INTEGER)")
    schema.create(memory)
    from rewind.store import migrations
    for m in migrations.MIGRATIONS[1:]:   # the tables later migrations add (wikipedia_entries, 10)
        if not m.changes_data:
            m.apply(memory)
    tables = {n for (n,) in memory.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    seeded = set(schema.LOOKUPS) | set(schema.ADDED_LOOKUPS) | {"genres", "genre_words", "schema_migrations"}
    assert tables - seeded - set(owned) == set(), "tables nobody owns"
    assert set(owned) - tables == set(), "owned tables that don't exist"


def test_only_the_connection_and_the_builders_open_an_f2_file():
    offenders = [p.name for p in sorted(F2.glob("*.py"))
                 if p.name not in F2_BUILDERS | {"connect.py"} and "sqlite3.connect(" in p.read_text(encoding="utf-8")]
    assert offenders == [], f"open the database through store.connect: {offenders}"


def test_f2_owners_import_only_the_shared_config_and_each_other():
    """Owners may call another owner (a title's copies go with it); they may not reach up into services or the library."""
    reaching_up = re.compile(r"^\s*(?:from\s+(?:\.\.\.|rewind\.)(?!config\b)|import\s+rewind\b)")
    offenders = [f"{p.name}: {line.strip()}" for p in sorted(F2.glob("*.py")) if p.name not in F2_BUILDERS | {"bridge.py"}
                 for line in p.read_text(encoding="utf-8").splitlines() if reaching_up.match(line)]
    assert offenders == [], "\n".join(offenders)


def test_nothing_but_the_migrations_reads_the_retired_programme_list():
    """retire-programmes-json R5.3: catalogue/programmes.json is gone; only store/migrations.py still names its path
    (for migrations 7 and 11, which find nothing and do nothing without it). Everything else reads the list from
    the database (store.wikipedia, through library.listed)."""
    import pathlib
    root = pathlib.Path(__file__).resolve().parent.parent / "rewind"
    naming = sorted(str(p.relative_to(root)) for p in root.rglob("*.py")
                    if '"programmes.json"' in p.read_text(encoding="utf-8"))
    assert naming == [str(pathlib.Path("store/migrations.py"))]
    assert not (root.parent.parent / "catalogue" / "programmes.json").exists()
