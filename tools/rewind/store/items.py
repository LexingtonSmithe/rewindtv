"""Owner of `items`: every upload (or file of one) archive.org has given us, accepted or not, its entry as JSON.
Only this module writes the table (foundations R2)."""
import json

from ..db import connection, transaction


def entry_key(e):
    return e.get("key", e["id"])


def _row(e):
    return entry_key(e), e["id"], e["kind"], e["status"], e.get("channel"), json.dumps(e, ensure_ascii=False)


def load_items():
    return [json.loads(d) for (d,) in connection().execute("SELECT data FROM items ORDER BY key")]


def save_items(entries):
    """Replace the catalogue with these entries, in one transaction."""
    rows = [_row(e) for e in entries]
    with transaction() as conn:
        conn.execute("DELETE FROM items")
        conn.executemany("INSERT INTO items (key, id, kind, status, channel, data) VALUES (?, ?, ?, ?, ?, ?)", rows)


def update_item(e):
    """Write back one entry (after a link check, say)."""
    connection().execute("UPDATE items SET status = ?, channel = ?, data = ? WHERE key = ?",
                         (e["status"], e.get("channel"), json.dumps(e, ensure_ascii=False), entry_key(e)))


def add_items(entries):
    """Add (or replace) these entries without touching the rest of the catalogue, in one transaction. The crawl
    replaces everything with save_items; the requestor, which handles one named title at a time, only ever adds the
    copies it finds, so it uses this (it must never wipe what a crawl found)."""
    rows = [_row(e) for e in entries]
    with transaction() as conn:
        conn.executemany("INSERT OR REPLACE INTO items (key, id, kind, status, channel, data) VALUES (?, ?, ?, ?, ?, ?)",
                         rows)


def items_for(keys):
    """The entries for these item keys, by key (missing ones left out): the requestor checks whether a title it's
    about to handle already has a playable copy."""
    out = {}
    for key in keys:
        row = connection().execute("SELECT data FROM items WHERE key = ?", (key,)).fetchone()
        if row:
            out[key] = json.loads(row[0])
    return out
