"""The run guards (write-lock spec: one run per command, different commands together, the schema commands
alone) and the F2 connection (plan A1)."""
import os
import shutil
import socket
import sqlite3

import pytest

from rewind.config import DATABASE
from rewind.store import connect, lock, schema
from rewind.store.migrations import CannotMigrate, SchemaBehind


def plant(command="request", pid=999999, host=None, since="2026-01-01T00:00:00+00:00"):
    """A guard as another process would have left it."""
    with connect.transaction() as conn:
        conn.execute("INSERT OR REPLACE INTO run_locks (command, pid, host, since) VALUES (?, ?, ?, ?)",
                     (command, pid, host or socket.gethostname(), since))


def test_acquire_records_the_holder_and_release_clears_it(f2):
    assert lock.holder() is None
    lock.acquire("request")
    held = lock.holder()
    assert (held["command"], held["pid"], held["host"]) == ("request", os.getpid(), socket.gethostname())
    lock.release()
    assert lock.holder() is None


def test_a_second_run_of_the_same_command_is_refused_naming_the_holder(f2):
    lock.acquire("request")
    with pytest.raises(lock.Locked) as refused:
        lock.acquire("request")
    message = str(refused.value)
    assert "`request`" in message and f"pid {os.getpid()}" in message and refused.value.holder["since"] in message
    lock.release()


def test_a_dead_holder_is_taken_over_and_it_says_so(f2, monkeypatch, capsys):
    plant("request", pid=424242)
    monkeypatch.setattr(lock, "_alive", lambda pid: pid != 424242)   # (only the planted one is gone)
    lock.acquire("request")
    assert lock.holder()["pid"] == os.getpid()
    assert "Taking over the write lock from `request` (pid 424242" in capsys.readouterr().err
    lock.release()


def test_a_live_holder_is_not_taken_over(f2, monkeypatch):
    plant("request", pid=424242)
    monkeypatch.setattr(lock, "_alive", lambda pid: True)
    with pytest.raises(lock.Locked):
        lock.acquire("request")
    assert lock.holder("request")["pid"] == 424242


def test_a_holder_on_another_machine_is_never_taken_over(f2, monkeypatch):
    plant("request", pid=424242, host="some-other-machine")
    monkeypatch.setattr(lock, "_alive", lambda pid: False)   # (can't be known from here, so not asked)
    with pytest.raises(lock.Locked):
        lock.acquire("request")


def test_release_leaves_someone_elses_lock_alone(f2, monkeypatch):
    plant("loudness", pid=424242)
    monkeypatch.setattr(lock, "_alive", lambda pid: True)
    lock.release()
    assert lock.holder()["command"] == "loudness"


def test_different_commands_run_at_the_same_time(f2, monkeypatch):
    """A long `loudness` run no longer keeps a `request` (or anything else) out: write-lock R1.1."""
    plant("loudness", pid=424242)
    monkeypatch.setattr(lock, "_alive", lambda pid: True)
    lock.acquire("request")
    lock.acquire("tag")
    assert sorted(h["command"] for h in lock.holders()) == ["loudness", "request", "tag"]
    lock.release("request")
    assert sorted(h["command"] for h in lock.holders()) == ["loudness", "tag"]
    lock.release()
    assert [h["command"] for h in lock.holders()] == ["loudness"]


def test_a_schema_command_runs_alone(f2, monkeypatch):
    """migrate-schema and import-legacy change the database's shape: refused while anything runs, and holding everything
    else off while they run (R1.3)."""
    monkeypatch.setattr(lock, "_alive", lambda pid: True)
    plant("loudness", pid=424242)
    with pytest.raises(lock.Locked, match="`import-legacy` must run alone: `loudness`"):
        lock.acquire("import-legacy")
    with connect.transaction() as conn:
        conn.execute("DELETE FROM run_locks")
    plant("migrate-schema", pid=424242)
    with pytest.raises(lock.Locked, match="`migrate-schema`"):
        lock.acquire("request")


def test_a_dead_process_of_another_command_is_cleared_without_a_word(f2, monkeypatch, capsys):
    plant("loudness", pid=424242)
    monkeypatch.setattr(lock, "_alive", lambda pid: pid != 424242)
    lock.acquire("request")
    assert [h["command"] for h in lock.holders()] == ["request"]
    assert "Taking over" not in capsys.readouterr().err
    lock.release()


def test_the_lock_is_released_when_the_run_fails(f2):
    """What the services' `writing()` context does with it: release in `finally`."""
    with pytest.raises(RuntimeError):
        try:
            lock.acquire("request")
            raise RuntimeError("the run failed")
        finally:
            lock.release()
    assert lock.holder() is None


def test_the_row_travels_with_the_file(f2, tmp_path):
    lock.acquire("request")
    connect.close()
    copy = tmp_path / "copy.db"
    shutil.copy(f2.path, copy)
    for extra in ("-wal", "-shm"):   # (WAL: the row may still be in the side file)
        side = f2.path.with_name(f2.path.name + extra)
        if side.exists():
            shutil.copy(side, copy.with_name(copy.name + extra))
    DATABASE.path = copy
    assert lock.holder()["command"] == "request"
    DATABASE.path = f2.path
    lock.release()


def test_this_process_is_alive_and_a_huge_pid_is_not():
    assert lock._alive(os.getpid())
    assert not lock._alive(2**22 + 12345)


def test_a_database_behind_the_code_is_refused(f2, monkeypatch):
    connect.close()
    monkeypatch.setattr(connect, "LATEST", connect.LATEST + 1)
    connect._checked.clear()
    with pytest.raises(SchemaBehind, match="migrate-schema"):
        connect.connection()


def test_a_file_that_is_not_an_f2_database_is_refused(tmp_path, monkeypatch):
    old = tmp_path / "old.db"
    sqlite3.connect(old).execute("CREATE TABLE items (key TEXT)").connection.close()
    monkeypatch.setattr(DATABASE, "path", old)
    with pytest.raises(CannotMigrate, match="not an F2 database"):
        connect.connection()
    connect.close()


def test_a_missing_file_is_not_created(tmp_path, monkeypatch):
    monkeypatch.setattr(DATABASE, "path", tmp_path / "nothing.db")
    with pytest.raises(FileNotFoundError):
        connect.connection()
    assert not (tmp_path / "nothing.db").exists()


def test_connections_have_foreign_keys_on_and_nest_as_savepoints(f2):
    conn = connect.connection()
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    with pytest.raises(RuntimeError):
        with connect.transaction() as outer:
            outer.execute("INSERT INTO web_cache (key, value, fetched_at) VALUES ('a', NULL, 'x')")
            with connect.transaction() as inner:
                inner.execute("INSERT INTO web_cache (key, value, fetched_at) VALUES ('b', NULL, 'x')")
            with pytest.raises(sqlite3.IntegrityError):
                with connect.transaction() as inner:
                    inner.execute("INSERT INTO web_cache (key, value, fetched_at) VALUES ('a', NULL, 'x')")
            raise RuntimeError("roll it all back")
    assert conn.execute("SELECT COUNT(*) FROM web_cache").fetchone()[0] == 0


def test_the_schema_helper_still_builds_what_the_connection_accepts(tmp_path, monkeypatch):
    path = tmp_path / "new.db"
    schema.open_new(path).close()
    monkeypatch.setattr(DATABASE, "path", path)
    assert connect.connection().execute("SELECT MAX(number) FROM schema_migrations").fetchone()[0] == connect.LATEST
    connect.close()
