"""The architecture's rules, checked (foundations R17.2; steering: architecture-principles).

One owner per table (R2): only the store package writes the database. A write anywhere else would bypass the
owner's rules (provenance carried forward, a title and its matches changed together, …)."""
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "rewind"
STORE = PACKAGE / "store"
WRITES = re.compile(r"\b(INSERT|UPDATE|DELETE|REPLACE)\b")   # SQL that changes a table (upper case, as written)
REACHES_IN = re.compile(r"\b(connection|transaction)\s*\(")   # opening the database directly


def modules_outside_store():
    return [p for p in PACKAGE.rglob("*.py") if STORE not in p.parents and p.name != "db.py"]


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
                 if REACHES_IN.search(line) and "db." in line]
    assert offenders == [], "Read and write through a store owner, not db.connection/transaction:\n" + "\n".join(
        offenders)


F2 = STORE / "f2"
# Which F2 owner writes which tables (the architecture doc's "who writes what"; plan phase A). Nothing else may.
F2_OWNERS = {
    "lock.py": {"write_lock"},
    "archive.py": {"archive_items", "media_files", "adverts"},
    "loudness.py": {"loudness"},
    "titles.py": {"titles", "shows", "films", "segments", "episodes", "title_genres", "title_countries",
                  "title_dayparts", "title_seasonal", "episode_seasonal"},
    "copies.py": {"copies", "copy_checks"},
    "caches.py": {"web_cache"},
    "viewer_reports.py": {"viewer_reports"},
}
# schema.py builds (and seeds) a new file; import_legacy.py fills a new file once, until the legacy store is retired.
F2_BUILDERS = {"schema.py", "import_legacy.py"}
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

    from rewind.store.f2 import schema
    owned = [t for tables in F2_OWNERS.values() for t in tables]
    assert len(owned) == len(set(owned)), "a table has two owners"
    memory = sqlite3.connect(":memory:")
    memory.execute("CREATE TABLE schema_migrations (number INTEGER)")
    schema.create(memory)
    tables = {n for (n,) in memory.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    seeded = set(schema.LOOKUPS) | {"genres", "genre_words", "schema_migrations"}
    assert tables - seeded - set(owned) == set(), "tables nobody owns"
    assert set(owned) - tables == set(), "owned tables that don't exist"


def test_only_the_connection_and_the_builders_open_an_f2_file():
    offenders = [p.name for p in sorted(F2.glob("*.py"))
                 if p.name not in F2_BUILDERS | {"connect.py"} and "sqlite3.connect(" in p.read_text(encoding="utf-8")]
    assert offenders == [], f"open the database through store.f2.connect: {offenders}"


def test_f2_owners_import_only_the_shared_config_and_each_other():
    """Owners may call another owner (a title's copies go with it); they may not reach up into services or the library."""
    reaching_up = re.compile(r"^\s*(?:from\s+(?:\.\.\.|rewind\.)(?!config\b)|import\s+rewind\b)")
    offenders = [f"{p.name}: {line.strip()}" for p in sorted(F2.glob("*.py")) if p.name not in F2_BUILDERS | {"bridge.py"}
                 for line in p.read_text(encoding="utf-8").splitlines() if reaching_up.match(line)]
    assert offenders == [], "\n".join(offenders)


def test_db_keeps_only_the_connection_and_transactions():
    """db.py opens the database and runs transactions; its table functions live with their owners (R2.2)."""
    text = (PACKAGE / "db.py").read_text(encoding="utf-8")
    defined = set(re.findall(r"^def (\w+)", text, re.M))
    assert defined == {"connection", "transaction"}
    assert not WRITES.search(text)
