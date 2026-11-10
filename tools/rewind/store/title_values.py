"""Owner of `title_values` and `name_pins` (title-values spec, design 1): the owner's own values.

- `title_values`: per title, each field the owner has set (a label, `genres+`/`genres-`, subjects, a season's rating,
  an episode made special or regular), as JSON in the shape tag reads, with its source (`hand`, or
  `hand-link` for an unlisted title's or event's own value), when, the request it came with, and a note. `tag` lays a
  title's values over what its rules work out. A title's values go with it when it's deleted.
- `name_pins`: which TVmaze or TMDB listing a **name** means (or that it's on neither), read by `request`'s resolve
  before any title exists.

The store checks only the field names and that a value is JSON; whether a genre, channel or rating exists is the
library's (`library/title_values.check`), which the store can't import.
"""
import json

from .connect import connection, now, transaction
from .lookups import id_of

FIELDS = ("genres", "genres+", "genres-", "subjects", "rating", "first_shown_on", "countries", "format", "animated",
          "audience", "seasons", "special", "after_watershed", "wikipedia_link")
# The values tag lays over what its rules work out (the Wikipedia link isn't a label: it's the title's column).
LABEL_FIELDS = FIELDS[:-1]
SOURCES = ("hand", "hand-link")
SERVICES = ("tvmaze", "tmdb")


def _title_id(conn, key):
    row = conn.execute("SELECT id FROM titles WHERE key = ?", (key,)).fetchone()
    if row is None:
        raise KeyError(f"no title {key!r}")
    return row[0]


def _rows(conn, where, args):
    return conn.execute(
        "SELECT t.key, v.field, v.value, s.name, v.set_at, v.request_id, v.note FROM title_values v "
        f"JOIN titles t ON t.id = v.title_id JOIN value_sources s ON s.id = v.source_id {where} "
        "ORDER BY t.key, v.field", args).fetchall()


def of_title(key):
    """A title's values: {field: value} ({} if it has none)."""
    return {field: json.loads(value) for _, field, value, *_ in _rows(connection(), "WHERE t.key = ?", (key,))}


def labels_of(key):
    """A title's values that are labels, for tag: {field: value}."""
    return {f: v for f, v in of_title(key).items() if f in LABEL_FIELDS}


def details_of(key):
    """A title's values with how each was set: {field: {value, source, set_at, request_id, note}}."""
    return {field: {"value": json.loads(value), "source": source, "set_at": set_at, "request_id": request_id,
                    "note": note}
            for _, field, value, source, set_at, request_id, note in _rows(connection(), "WHERE t.key = ?", (key,))}


def sources_of(key):
    """{field: "hand" | "hand-link"} for a title's values."""
    return {field: d["source"] for field, d in details_of(key).items()}


def all_values():
    """{title key: {field: value}} for every title with values."""
    out = {}
    for key, field, value, *_ in _rows(connection(), "", ()):
        out.setdefault(key, {})[field] = json.loads(value)
    return out


def set(key, field, value, source="hand", request_id=None, note=None):   # noqa: A001 (the owner's verb)
    """Set one of a title's values (replacing what was there), in the caller's transaction if there is one."""
    with transaction() as conn:
        put(conn, _title_id(conn, key), field, value, source, request_id, note)


def put(conn, title_id, field, value, source="hand", request_id=None, note=None, set_at=None):
    """`set` on a given connection, by the title's id (for migration 18's move, inside the migration)."""
    if field not in FIELDS:
        raise ValueError(f"{field!r} isn't a title value (one of {', '.join(FIELDS)})")
    if source not in SOURCES:
        raise ValueError(f"source must be one of {SOURCES}, not {source!r}")
    conn.execute(
        "INSERT INTO title_values (title_id, field, value, source_id, set_at, request_id, note) "
        "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (title_id, field) DO UPDATE SET value = excluded.value, "
        "source_id = excluded.source_id, set_at = excluded.set_at, request_id = excluded.request_id, "
        "note = excluded.note",
        (title_id, field, json.dumps(value, ensure_ascii=False, sort_keys=True), id_of(conn, "value_sources", source),
         set_at or now(), request_id, note))


def values_in(conn):
    """{title id: {field: value}} for every title with values, read on a given connection (migration 18's plan)."""
    out = {}
    for title_id, field, value in conn.execute("SELECT title_id, field, value FROM title_values"):
        out.setdefault(title_id, {})[field] = json.loads(value)
    return out


def clear(key, field):
    """Take one of a title's values away (the rules' value comes back at its next tag)."""
    with transaction() as conn:
        conn.execute("DELETE FROM title_values WHERE title_id = ? AND field = ?", (_title_id(conn, key), field))


def delete_for_title(conn, title_id):
    """A title's values go with it. Called by store.titles.delete, in its transaction."""
    conn.execute("DELETE FROM title_values WHERE title_id = ?", (title_id,))


def pins(name_key):
    """Which listings a name is pinned to: {"tvmaze": id or None, "tmdb": ...}, only the services pinned (None: on
    neither). {} when the name has no pins."""
    return {service: listing for service, listing in connection().execute(
        "SELECT service, listing_id FROM name_pins WHERE name_key = ? ORDER BY service", (name_key,))}


def set_pin(name_key, service, listing_id, note=None):
    with transaction() as conn:
        put_pin(conn, name_key, service, listing_id, note)


def put_pin(conn, name_key, service, listing_id, note=None):
    """`set_pin` on a given connection (for migration 18's move)."""
    if service not in SERVICES:
        raise ValueError(f"service must be one of {SERVICES}, not {service!r}")
    conn.execute("INSERT INTO name_pins (name_key, service, listing_id, note) VALUES (?, ?, ?, ?) "
                 "ON CONFLICT (name_key, service) DO UPDATE SET listing_id = excluded.listing_id, "
                 "note = excluded.note", (name_key, service, listing_id, note))
