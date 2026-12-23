"""The backup command (back-office design 6, task 11): a backup of the test database to a temp folder opens with the
same tables and passes its check; the newest N are kept; a stale `.partial` is cleared; a copy that fails its check
is removed and the command fails; no folder set up fails with the message."""
import os
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from rewind.services import backup
from rewind.store import connect, owner_requests

WHEN = datetime(2026, 11, 8, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def where(tmp_path):
    """The backup folder (beside the test's database, not the same folder)."""
    folder = tmp_path / "backups"
    folder.mkdir()
    return folder


def tables(path):
    conn = sqlite3.connect(path)
    try:
        return {n for (n,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        conn.close()


def test_a_backup_is_a_whole_checked_copy_with_the_same_tables_and_rows(f2, tmp_path):
    f2.show()
    owner_requests.record("2026-11-08T11:00:00+00:00", "link", {"labels": {}}, "tvmaze:1", None, "added")
    where = tmp_path / "backups"
    path = backup.run(where=where, now=WHEN)
    assert path == where / "rewind-20261108T120000Z.db" and path.exists()
    assert not list(where.glob("*.partial"))
    assert tables(path) == tables(f2.path)
    copy = sqlite3.connect(path)
    try:
        assert copy.execute("SELECT COUNT(*) FROM owner_requests").fetchone()[0] == 1   # the owner's requests come too
        assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        copy.close()
    assert backup.latest(where) == "2026-11-08T12:00:00+00:00"


def test_the_newest_n_are_kept(f2, where):
    for days in range(5):
        backup.run(keep=3, where=where, now=WHEN + timedelta(days=days))
    assert [p.name for _, p in backup.backups(where)] == [
        "rewind-20261112T120000Z.db", "rewind-20261111T120000Z.db", "rewind-20261110T120000Z.db"]


def test_other_files_in_the_folder_are_left_alone(f2, where):
    (where / "notes.txt").write_text("mine", encoding="utf-8")
    (where / "rewind.db").write_bytes(b"not a backup")
    backup.run(keep=1, where=where, now=WHEN)
    backup.run(keep=1, where=where, now=WHEN + timedelta(days=1))
    assert sorted(p.name for p in where.iterdir()) == ["notes.txt", "rewind-20261109T120000Z.db", "rewind.db"]


def test_a_stale_partial_is_cleared_and_a_fresh_one_left(f2, where):
    stale = where / "rewind-20261101T000000Z.db.partial"
    fresh = where / "rewind-20261108T115900Z.db.partial"
    for p in (stale, fresh):
        p.write_bytes(b"half")
    old = (WHEN - timedelta(days=2)).timestamp()
    os.utime(stale, (old, old))
    os.utime(fresh, (WHEN.timestamp(), WHEN.timestamp()))
    backup.run(where=where, now=WHEN)
    assert not stale.exists() and fresh.exists()


def test_a_copy_that_fails_its_check_is_removed_and_the_command_fails(f2, where, monkeypatch):
    def bad_copy(target):
        target.write_bytes(b"garbled")
        return "*** in database main *** Page 3 is never used"
    monkeypatch.setattr(connect, "copy_to", bad_copy)
    with pytest.raises(SystemExit, match="failed its check"):
        backup.run(where=where, now=WHEN)
    assert list(where.iterdir()) == []


def test_a_copy_that_stops_part_way_leaves_nothing(f2, where, monkeypatch):
    def full_disk(target):
        target.write_bytes(b"half")
        raise OSError("No space left on device")
    monkeypatch.setattr(connect, "copy_to", full_disk)
    with pytest.raises(OSError):
        backup.run(where=where, now=WHEN)
    assert list(where.iterdir()) == []


def test_no_folder_set_up_fails_with_the_message(f2, monkeypatch):
    monkeypatch.delenv("REWIND_BACKUP_DIR", raising=False)
    monkeypatch.delenv("OneDrive", raising=False)
    with pytest.raises(SystemExit, match="set REWIND_BACKUP_DIR"):
        backup.run(now=WHEN)


def test_the_folder_comes_from_the_setting_else_onedrive(monkeypatch, tmp_path):
    monkeypatch.setenv("REWIND_BACKUP_DIR", str(tmp_path / "mine"))
    assert backup.folder() == tmp_path / "mine"
    monkeypatch.delenv("REWIND_BACKUP_DIR")
    monkeypatch.setenv("OneDrive", str(tmp_path / "OneDrive"))
    assert backup.folder() == tmp_path / "OneDrive" / "rewindbox backups"


def test_keep_must_be_at_least_one(f2, where):
    with pytest.raises(SystemExit, match="at least 1"):
        backup.run(keep=0, where=where, now=WHEN)


def test_it_takes_no_write_lock_and_writes_nothing_to_the_database(f2, where):
    from rewind.store import lock
    before = os.path.getmtime(f2.path)
    backup.run(where=where, now=WHEN)
    assert lock.holder() is None
    assert os.path.getmtime(f2.path) == before
