"""Saves hold the database only while they write (write-lock R2): a save made while another writer's transaction is
open waits, and past the timeout fails with Busy naming the commands running; no source is asked, and ffmpeg isn't
run, inside a transaction (the suite runs with that guard on)."""
import sqlite3
import threading

import pytest

from rewind.library.sources import archive, fetch
from rewind.library.steps import loudness
from rewind.store import connect, lock


def other_writer(path, hold, release):
    """Another process's long transaction, as a thread with its own connection."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute("BEGIN IMMEDIATE")
    hold.set()
    release.wait(10)
    conn.execute("ROLLBACK")
    conn.close()


def test_a_save_that_waits_past_the_timeout_says_the_database_was_busy_and_who_runs(f2, monkeypatch):
    lock.acquire("loudness")
    monkeypatch.setattr(connect, "BUSY_TIMEOUT", 0.2)
    connect.close()
    hold, release = threading.Event(), threading.Event()
    t = threading.Thread(target=other_writer, args=(f2.path, hold, release))
    t.start()
    try:
        assert hold.wait(5)
        with pytest.raises(connect.Busy, match=r"stayed busy for 0.2s \(`loudness` is running\)"):
            with connect.transaction() as conn:
                conn.execute("DELETE FROM web_cache")
    finally:
        release.set()
        t.join()
        connect.close()
    lock.release("loudness")


def test_a_save_waits_its_turn_while_a_short_one_finishes(f2):
    hold, release = threading.Event(), threading.Event()
    t = threading.Thread(target=other_writer, args=(f2.path, hold, release))
    t.start()
    assert hold.wait(5)
    threading.Timer(0.3, release.set).start()   # (the other save ends in a moment)
    with connect.transaction() as conn:
        conn.execute("INSERT INTO web_cache (key, value, fetched_at) VALUES ('k', NULL, 'now')")
    t.join()
    assert connect.connection().execute("SELECT COUNT(*) FROM web_cache").fetchone()[0] == 1


@pytest.mark.parametrize("ask", [
    lambda: fetch.get("tvmaze", "/shows/1"),
    lambda: fetch.cached("wiki_search_x", lambda: {}),
    lambda: archive.item_metadata("never-fetched-item"),
    lambda: archive.probe_link("an-item", "a.mp4"),
    lambda: loudness.measure_loudness({"id": "an-item", "file": "a.mp4", "duration": 1800.0}),
], ids=["tvmaze/tmdb", "wikipedia", "archive metadata", "link check", "ffmpeg"])
def test_no_source_is_asked_inside_a_transaction(f2, ask):
    with pytest.raises(connect.InTransaction, match="inside a database transaction"):
        with connect.transaction():
            ask()


def test_outside_a_transaction_the_guard_lets_the_source_be_asked(f2, monkeypatch):
    monkeypatch.setattr(fetch, "fetch_json", lambda url, timeout=60: {"id": 1})
    monkeypatch.setattr(fetch, "PAUSE", {"tvmaze": 0, "tmdb": 0})
    assert fetch.get("tvmaze", "/shows/1") == {"id": 1}
