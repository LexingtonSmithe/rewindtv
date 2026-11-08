"""Owner of `owner_requests` (back-office R4.1, link-request design 2): the database's record of what the owner asked
for. A row per saved request: when, how (`request_sources`: `link` for the back office's "add by link"), the request
itself as JSON (its link, file, kind, listing, spot, the labels given and the overrides made), and what it added to.

Only saves are recorded; a refused request writes nothing. A row outlives its title: when a title is deleted, its rows
are detached (`title_id` and `copy_id` set NULL) and kept as history.
"""
import json

from .connect import connection, transaction
from .lookups import id_of, name_of

OUTCOMES = ("added", "held")


def record(made_at, via, request, title_key, copy_id, outcome):
    """Record one saved request; returns its id. `request` is a JSON-able dict. Runs in the caller's transaction when
    there is one (the save and its record go together)."""
    if outcome not in OUTCOMES:
        raise ValueError(f"outcome must be one of {OUTCOMES}, not {outcome!r}")
    with transaction() as conn:
        row = conn.execute("SELECT id FROM titles WHERE key = ?", (title_key,)).fetchone()
        if row is None:
            raise KeyError(f"no title {title_key!r}")
        return conn.execute(
            "INSERT INTO owner_requests (made_at, via_id, request, title_id, copy_id, outcome) VALUES (?, ?, ?, ?, ?, ?)",
            (made_at, id_of(conn, "request_sources", via), json.dumps(request, ensure_ascii=False, sort_keys=True),
             row[0], copy_id, outcome)).lastrowid


def _rows(conn, where="", args=()):
    rows = conn.execute("SELECT r.id, r.made_at, r.via_id, r.request, t.key, r.copy_id, r.outcome FROM owner_requests r "
                        f"LEFT JOIN titles t ON t.id = r.title_id {where} ORDER BY r.made_at, r.id", args).fetchall()
    return [{"id": i, "made_at": made, "via": name_of(conn, "request_sources", via), "request": json.loads(req),
             "title_key": key, "copy_id": copy_id, "outcome": outcome}
            for i, made, via, req, key, copy_id, outcome in rows]


def of_title(key):
    """The requests recorded against a title, oldest first."""
    conn = connection()
    return _rows(conn, "WHERE t.key = ?", (key,))


def since(when, conn=None):
    """The requests recorded after `when` (an ISO timestamp), oldest first: what a backup made before then misses.
    `conn` for a read inside a migration."""
    return _rows(conn or connection(), "WHERE r.made_at > ?", (when,))


def detach_title(conn, title_id):
    """Keep a deleted title's requests as history: their `title_id` and `copy_id` set NULL. Called by
    store.titles.delete, in its transaction, before the title and its copies go."""
    conn.execute("UPDATE owner_requests SET title_id = NULL, copy_id = NULL WHERE title_id = ?", (title_id,))
