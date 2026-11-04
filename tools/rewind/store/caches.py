"""Owner of `web_cache`: answers from Wikipedia, TVmaze and TMDB, by request (archive.org's metadata is kept with its
item, see archive). Only this module writes it."""
import json

from .connect import connection, now, transaction

MISSING = object()   # web_cache_get's answer for a request never made (a cached None means "nothing found")


def web_cache_get(key):
    """The cached answer, or MISSING if this request hasn't been made (None: asked, nothing found)."""
    row = connection().execute("SELECT value FROM web_cache WHERE key = ?", (key,)).fetchone()
    if row is None:
        return MISSING
    return None if row[0] is None else json.loads(row[0])


def web_cache_put(key, value):
    """Remember the answer (None: nothing found), stamped with when it was fetched."""
    with transaction() as conn:
        conn.execute("INSERT OR REPLACE INTO web_cache (key, value, fetched_at) VALUES (?, ?, ?)",
                     (key, None if value is None else json.dumps(value), now()))
