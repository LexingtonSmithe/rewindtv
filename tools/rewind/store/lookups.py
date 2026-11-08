"""Owner of the lookups and the genre table (foundations R12): the closed sets, read by `name` in code, never by id.
The store turns names into ids and back for its other owners (`id_of`, `name_of`). The lookups are seeded by the
schema migration and change by later migrations, so this owner only reads.
"""
from . import schema
from .connect import connection


class UnknownName(KeyError):
    """A name that isn't in the lookup it was looked up in (the value isn't one of the closed set)."""

    def __str__(self):
        return self.args[0]


def _check(lookup):
    if lookup not in schema.LOOKUPS + schema.ADDED_LOOKUPS:
        raise ValueError(f"{lookup!r} is not a lookup")


def names(lookup, conn=None):
    """The names of a lookup's rows, in `sort` order. `conn` for a read inside a migration."""
    _check(lookup)
    return [n for (n,) in (conn or connection()).execute(f"SELECT name FROM {lookup} ORDER BY sort, id")]


def id_of(conn, lookup, name):
    """The id of `name` in `lookup` (for the store's own owners); None for None; UnknownName if it isn't there."""
    if name is None:
        return None
    _check(lookup)
    row = conn.execute(f"SELECT id FROM {lookup} WHERE name = ?", (name,)).fetchone()
    if row is None:
        raise UnknownName(f"{name!r} is not in {lookup}")
    return row[0]


def name_of(conn, lookup, id_):
    """The name for an id (None for None)."""
    if id_ is None:
        return None
    _check(lookup)
    return conn.execute(f"SELECT name FROM {lookup} WHERE id = ?", (id_,)).fetchone()[0]


def genre_table():
    """Every genre: `{name, parent, sort, takes_subject, patterns}`, in `sort` order (a genre before its subs)."""
    conn = connection()
    patterns = {}
    for gid, pattern in conn.execute("SELECT genre_id, pattern FROM genre_words ORDER BY genre_id, rowid"):
        patterns.setdefault(gid, []).append(pattern)
    return [{"name": name, "parent": parent, "sort": sort, "takes_subject": bool(takes),
             "patterns": patterns.get(gid, [])}
            for gid, name, parent, sort, takes in conn.execute(
                "SELECT g.id, g.name, p.name, g.sort, g.takes_subject FROM genres g "
                "LEFT JOIN genres p ON p.id = g.parent_id ORDER BY g.sort, g.id")]
