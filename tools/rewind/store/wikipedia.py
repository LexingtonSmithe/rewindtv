"""Wikipedia's popular-programme list, a row per show it describes (retire-programmes-json R1): the owner of
`wikipedia_entries`, its only reader and writer.

The list was built once from Wikipedia's decade categories (catalogue/programmes.json, now frozen) and moved here by
migration 11. It is a *source*, like TVmaze's and TMDB's answers: tag works a show's labels out from it each time
(its channel, its children's flag, its summary) and renown reads its page views. Nothing here is a label.
"""
from .connect import chunks, connection

FIELDS = ("channel", "kids", "views", "page", "summary", "start_year", "end_year", "link")
# (`link` is the title's own wikipedia_link, read with it: the entry's link went there, by migrations 7 and 11)
_SELECT = ("SELECT t.key, w.channel, w.kids, w.views, w.page, w.summary, w.start_year, w.end_year, t.wikipedia_link "
           "FROM wikipedia_entries w JOIN titles t ON t.id = w.title_id")


def _row(r):
    entry = dict(zip(FIELDS, r[1:]))
    entry["kids"] = bool(entry["kids"])
    return entry


def entry(key):
    """A title's entry ({channel, kids, views, page, summary, start_year, end_year, link}), or None if none."""
    r = connection().execute(f"{_SELECT} WHERE t.key = ?", (key,)).fetchone()
    return _row(r) if r else None


def entries(keys=None):
    """{title key: entry} for these titles (every title with one, when `keys` is None)."""
    conn = connection()
    if keys is None:
        return {r[0]: _row(r) for r in conn.execute(_SELECT)}
    out = {}
    for batch in chunks(list(keys)):
        marks = ",".join("?" * len(batch))
        out.update({r[0]: _row(r) for r in conn.execute(f"{_SELECT} WHERE t.key IN ({marks})", batch)})
    return out


def has_entry(conn, title_id):
    """Whether a title already has an entry, on the caller's connection (the seed is idempotent on it)."""
    return conn.execute("SELECT 1 FROM wikipedia_entries WHERE title_id = ?", (title_id,)).fetchone() is not None


def put(conn, title_id, entry, stamp):
    """Store one title's entry, on the caller's connection and transaction (the seed migration owns it). Never
    overwrites: a title that already has an entry keeps it. Returns whether a row was written."""
    if has_entry(conn, title_id):
        return False
    conn.execute("INSERT INTO wikipedia_entries (title_id, channel, kids, views, page, summary, start_year, end_year, "
                 "seeded_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (title_id, entry.get("channel"), int(bool(entry.get("kids"))), entry.get("views") or None,
                  entry.get("page"), entry.get("summary"), entry.get("start"), entry.get("end"), stamp))
    return True
