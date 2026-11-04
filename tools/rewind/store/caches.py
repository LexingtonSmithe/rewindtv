"""Owner of the caches: `archive_meta` (archive.org's metadata for each item, compressed, kept for good) and
`web_cache` (answers from Wikipedia, TVmaze and TMDB, by request). Only this module writes them."""
import json
import zlib

from ..db import connection


def archive_meta(identifier):
    row = connection().execute("SELECT meta FROM archive_meta WHERE identifier = ?", (identifier,)).fetchone()
    return json.loads(zlib.decompress(row[0])) if row else None


def save_archive_meta(identifier, meta):
    connection().execute("INSERT OR REPLACE INTO archive_meta (identifier, meta) VALUES (?, ?)",
                         (identifier, zlib.compress(json.dumps(meta).encode(), 6)))


def archive_identifiers():
    return {i for (i,) in connection().execute("SELECT identifier FROM archive_meta")}


MISSING = object()   # web_cache_get's answer for a request never made (a cached None means "nothing found")


def web_cache_get(key):
    """The cached answer, or MISSING if this request hasn't been made (a cached None means "nothing found")."""
    row = connection().execute("SELECT value FROM web_cache WHERE key = ?", (key,)).fetchone()
    return MISSING if row is None else json.loads(row[0])


def web_cache_put(key, value):
    connection().execute("INSERT OR REPLACE INTO web_cache (key, value) VALUES (?, ?)", (key, json.dumps(value)))
