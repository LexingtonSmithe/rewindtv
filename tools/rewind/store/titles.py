"""Owner of `titles`, `seasons` and `episodes`: each title the catalogue has (a show, a film or a segment), a show's
seasons and episodes as the listing gives them. Only this module writes these tables; a title's matches change with
it, through the matches owner, in the same transaction.

A title is a dict of its columns ("key", "kind", "name", "year", "tvmaze", "tmdb", and the provenance columns) and
whatever is in its JSON `data` (labels, rating, measures…); likewise a season ("number", "first_aired") and an
episode ("season", "number", "title", "aired"). The JSON keys can't take a column's name.
"""
import json

from ..db import connection, transaction
from . import matches as matches_owner

TITLE_COLUMNS = ("key", "kind", "name", "year", "tvmaze", "tmdb", "origin", "links_checked_at", "requested_at")
SEASON_COLUMNS = ("number", "first_aired")
EPISODE_COLUMNS = ("season", "number", "title", "aired")
PROVENANCE_COLUMNS = ("origin", "links_checked_at", "requested_at")


def _split(row, columns):
    return [row.get(c) for c in columns], json.dumps({k: v for k, v in row.items() if k not in columns},
                                                     ensure_ascii=False)


def _keep_provenance(conn, title):
    """Carry a title's provenance forward when it's rewritten (incremental-catalogue R3). `match` rebuilds a title
    row from the listings and knows nothing of these columns, so without this a re-match would revert a `requested`
    title to `discovered` and null its timestamps. Any column the caller sets explicitly wins; otherwise the stored
    value is kept. `origin` is one-directional: once `requested`, it never reverts to `discovered`."""
    row = conn.execute("SELECT origin, links_checked_at, requested_at FROM titles WHERE key = ?",
                       (title["key"],)).fetchone()
    prior = dict(zip(PROVENANCE_COLUMNS, row)) if row else {}
    merged = dict(title)
    for col in PROVENANCE_COLUMNS:
        if title.get(col) is None and prior.get(col) is not None:
            merged[col] = prior[col]
    # once requested, stays requested, whatever a later rebuild claims
    if prior.get("origin") == "requested" or title.get("origin") == "requested":
        merged["origin"] = "requested"
    merged["origin"] = merged.get("origin") or "discovered"   # a title saved without one is 'discovered'
    return merged


def save_title(title, seasons=(), episodes=(), matches=None):
    """Replace one title, its seasons and episodes (a show's), and (if given) its matches, in one transaction.
    Provenance columns (origin, links_checked_at, requested_at) are carried forward on a rewrite (_keep_provenance)."""
    key = title["key"]
    with transaction() as conn:
        title = _keep_provenance(conn, title)
        cols, data = _split(title, TITLE_COLUMNS)
        conn.execute(
            "INSERT OR REPLACE INTO titles (key, kind, name, year, tvmaze, tmdb, origin, links_checked_at, "
            "requested_at, data) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (*cols, data))
        conn.execute("DELETE FROM seasons WHERE title_key = ?", (key,))
        conn.execute("DELETE FROM episodes WHERE title_key = ?", (key,))
        conn.executemany("INSERT INTO seasons (title_key, number, first_aired, data) VALUES (?, ?, ?, ?)",
                         [(key, *c, d) for c, d in (_split(s, SEASON_COLUMNS) for s in seasons)])
        conn.executemany("INSERT INTO episodes (title_key, season, number, title, aired, data) VALUES (?, ?, ?, ?, ?, ?)",
                         [(key, *c, d) for c, d in (_split(e, EPISODE_COLUMNS) for e in episodes)])
        if matches is not None:
            matches_owner.replace(conn, key, matches)


def delete_title(key, force=False):
    """Remove a title and its seasons/episodes/matches. A `requested` title is kept (it records a human's request,
    so losing its only copy mustn't silently erase it) unless `force` (an explicit removal, e.g. a hand `wanted:
    false`). Returns True if it was deleted."""
    with transaction() as conn:
        if not force:
            row = conn.execute("SELECT origin FROM titles WHERE key = ?", (key,)).fetchone()
            if row and row[0] == "requested":
                return False
        for table, column in (("titles", "key"), ("seasons", "title_key"), ("episodes", "title_key")):
            conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (key,))
        matches_owner.delete_for_title(conn, key)
    return True


def _row(columns, values, data):
    return {**json.loads(data), **dict(zip(columns, values))}


def load_titles(kind=None):
    """Every title (or every one of a `kind`), each with its "seasons" and "episodes" as lists, in order."""
    conn = connection()
    where, args = ("WHERE kind = ?", (kind,)) if kind else ("", ())
    titles = {r[0]: _row(TITLE_COLUMNS, r[:9], r[9]) for r in conn.execute(
        f"SELECT key, kind, name, year, tvmaze, tmdb, origin, links_checked_at, requested_at, data "
        f"FROM titles {where} ORDER BY name", args)}
    for t in titles.values():
        t["seasons"], t["episodes"] = [], []
    for key, number, first, data in conn.execute(
            "SELECT title_key, number, first_aired, data FROM seasons ORDER BY title_key, number"):
        if key in titles:
            titles[key]["seasons"].append(_row(SEASON_COLUMNS, (number, first), data))
    for key, *values, data in conn.execute(
            "SELECT title_key, season, number, title, aired, data FROM episodes ORDER BY title_key, season, number"):
        if key in titles:
            titles[key]["episodes"].append(_row(EPISODE_COLUMNS, values, data))
    return list(titles.values())
