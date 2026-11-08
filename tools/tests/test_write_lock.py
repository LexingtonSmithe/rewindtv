"""One writer at a time, as the services take it (foundations R4.1, R4.2, R17.2): `services._run.writing`."""
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from rewind.services._run import writing
from rewind.store import connect, lock

TOOLS = Path(__file__).resolve().parent.parent


def test_a_writer_holds_the_lock_for_its_run_and_gives_it_back(f2):
    with writing("request"):
        held = lock.holder()
        assert (held["command"], held["pid"], held["host"]) == ("request", os.getpid(), socket.gethostname())
    assert lock.holder() is None


def test_a_second_writer_exits_at_once_naming_the_holder(f2):
    """A writer in another process holds it: this one exits before doing anything, saying who has it."""
    holder = subprocess.Popen(
        [sys.executable, "-c",
         "import sys, time; sys.path.insert(0, sys.argv[1]);"
         "from rewind.store import lock; lock.acquire('request'); print('held', flush=True); time.sleep(60)",
         str(TOOLS)],
        env={**os.environ, "REWIND_DATABASE": str(f2.path)}, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        ran = []
        with pytest.raises(SystemExit) as refused:
            with writing("request"):
                ran.append(True)
        message = str(refused.value)
        assert ran == [] and "`request`" in message and f"pid {holder.pid}" in message
        assert lock.holder("request")["pid"] == holder.pid   # left alone
    finally:
        holder.kill()
        holder.wait()


def test_a_dead_writers_lock_is_taken_over_saying_so(f2, capsys):
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    with connect.transaction() as conn:
        conn.execute("INSERT INTO run_locks (command, pid, host, since) VALUES ('request', ?, ?, '2026-01-01')",
                     (gone.pid, socket.gethostname()))
    with writing("request"):
        assert lock.holder()["command"] == "request"
    assert "Taking over the write lock from `request`" in capsys.readouterr().err
    assert lock.holder() is None


def test_the_lock_is_given_back_when_the_run_fails(f2):
    with pytest.raises(RuntimeError):
        with writing("request"):
            raise RuntimeError("the run failed")
    assert lock.holder() is None


# ---------- migration 16 and migrate-schema running alone (write-lock R1.3, design 1) ----------

def at_migration_15(tmp_path):
    """A database as it was before migration 16: the one-row write_lock, no run_locks."""
    import sqlite3

    from rewind.store import migrations, schema
    path = tmp_path / "at15.db"
    schema.open_new(path).close()
    raw = sqlite3.connect(path, isolation_level=None)
    raw.execute("DROP TABLE run_locks")
    raw.execute("CREATE TABLE write_lock (id INTEGER PRIMARY KEY CHECK (id = 1), command TEXT NOT NULL, "
                "pid INTEGER NOT NULL, host TEXT NOT NULL, since TEXT NOT NULL) STRICT")
    raw.execute("DELETE FROM schema_migrations WHERE number = 16")
    raw.close()
    return path, migrations


def test_migration_16_replaces_the_write_lock_with_run_guards(tmp_path):
    import io
    import sqlite3
    path, migrations = at_migration_15(tmp_path)
    assert migrations.migrate_schema(path, out=io.StringIO()) == [16]
    conn = sqlite3.connect(path)
    have = {n for (n,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "run_locks" in have and "write_lock" not in have
    assert conn.execute("SELECT COUNT(*) FROM run_locks").fetchone()[0] == 0   # (its own guard given back)
    conn.close()


def test_migrate_schema_is_refused_while_the_old_write_lock_is_held(tmp_path):
    import io
    import sqlite3

    from rewind.store.migrations import CannotMigrate
    path, migrations = at_migration_15(tmp_path)
    raw = sqlite3.connect(path, isolation_level=None)
    raw.execute("INSERT INTO write_lock (id, command, pid, host, since) VALUES (1, 'loudness', 1, 'another-machine', "
                "'then')")
    raw.close()
    with pytest.raises(CannotMigrate, match="`migrate-schema` must run alone: `loudness`"):
        migrations.migrate_schema(path, out=io.StringIO())


def test_migrate_schema_is_refused_while_a_command_runs_and_guards_its_own_run(f2, monkeypatch):
    """Refused while anything runs; while it runs, its own guard is there, so every command is refused (the refusal
    itself: test_store_lock.test_a_schema_command_runs_alone)."""
    import io

    from rewind.store import migrations
    from rewind.store.migrations import CannotMigrate
    seen = []
    later = migrations.Migration(migrations.LATEST + 1, "a test change", lambda conn: seen.append(
        [tuple(r) for r in conn.execute("SELECT command, pid FROM run_locks")]))
    monkeypatch.setattr(migrations, "MIGRATIONS", [*migrations.MIGRATIONS, later])
    monkeypatch.setattr(migrations, "LATEST", later.number)
    with connect.transaction() as conn:
        conn.execute("INSERT INTO run_locks (command, pid, host, since) VALUES ('loudness', 1, 'another-machine', "
                     "'then')")
    connect.close()
    with pytest.raises(CannotMigrate, match="must run alone: `loudness`"):
        migrations.migrate_schema(f2.path, out=io.StringIO())
    with connect.transaction() as conn:
        conn.execute("DELETE FROM run_locks")
    connect.close()
    assert migrations.migrate_schema(f2.path, out=io.StringIO()) == [later.number]
    assert seen == [[("migrate-schema", os.getpid())]]
    assert lock.holders() == []   # (given back)
