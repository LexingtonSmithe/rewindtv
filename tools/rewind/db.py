"""The working data, in one SQLite file: the catalogue, crawl state, loudness, and the caches of what archive.org,
Wikipedia and TVmaze told us. SQLite rather than JSON files so a crawl and a loudness run can write at the same time,
a link check updates one row rather than rewriting the lot, and the data can be queried.

    items        one row per catalogue entry (a tape, film, episode or rejection); the entry itself is `data` (JSON)
    state        crawl bookkeeping: when it last searched, which queries and programmes it has searched for
    loudness     measured loudness of each video file, by "id/file"; `estimated` when it was taken from another
                 file in the same upload (series uploads are usually recorded at one level)
    archive_meta archive.org's metadata for each item, compressed; kept forever, it doesn't change
    web_cache    answers from Wikipedia and TVmaze, by request
    reports      viewers' reports pulled from the site's D1 database, by its row number `n`, and what was done
                 about each (see reports); `handled` is empty until it's dealt with
    titles       each title the catalogue has (`kind`: a show, a film, or, later, a segment: a recorded stretch of a
                 channel), as matched to TVmaze and TMDB, with its labels in `data`
    seasons      each show's seasons: when each first aired (season 0 holds the specials)
    episodes     each show's episodes as the listing gives them: season, number, title, air date
    matches      which title (and episode) each upload is, and which rule said so (see match)

The last four are rebuilt by `match` (and later `tag`) from the items and the listings; a crawl's save_items leaves
them alone.

Each thread gets its own connection (the crawl reads metadata from a dozen threads at once).
"""
import json
import sqlite3
import threading
import zlib
from contextlib import contextmanager

from .config import DATABASE

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    key     TEXT PRIMARY KEY,   -- "id", or "id/file" for one episode of a series upload
    id      TEXT NOT NULL,      -- the archive.org identifier
    kind    TEXT NOT NULL,      -- tape, film or episode
    status  TEXT NOT NULL,      -- ok or rejected
    channel TEXT,
    data    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS items_by_id ON items (id);
CREATE INDEX IF NOT EXISTS items_by_kind ON items (kind, status);
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS loudness (key TEXT PRIMARY KEY, lufs REAL, estimated INTEGER NOT NULL DEFAULT 0,
                                     measured TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS archive_meta (identifier TEXT PRIMARY KEY, meta BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS web_cache (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS reports (n INTEGER PRIMARY KEY, data TEXT NOT NULL, outcome TEXT, handled TEXT);
CREATE TABLE IF NOT EXISTS titles (
    key      TEXT PRIMARY KEY,   -- "tvmaze:123", "tmdb-film:456", or from the name when it isn't listed
    kind     TEXT NOT NULL,      -- show, film or segment
    name     TEXT NOT NULL,      -- as listed ("Red Dwarf"): what includes and excludes name
    year     INTEGER,            -- first aired (a film's year)
    tvmaze   INTEGER,
    tmdb     INTEGER,
    origin   TEXT NOT NULL DEFAULT 'discovered',  -- how it got here: 'discovered' (crawl/metadata) or 'requested'
    links_checked_at TEXT,       -- when archive.org was last searched for a copy of it (ISO), null if never
    requested_at     TEXT,       -- when it was last requested (ISO), null if never
    data     TEXT NOT NULL       -- JSON: labels, rating and its source, measures, summary, link
);
CREATE TABLE IF NOT EXISTS seasons (
    title_key   TEXT NOT NULL,   -- titles.key (a show's)
    number      INTEGER NOT NULL,   -- 0 holds the specials outside the regular seasons
    first_aired TEXT,            -- its first regular episode's date
    data        TEXT NOT NULL,   -- JSON: year, decade, rating where it differs from the show's, completeness
    PRIMARY KEY (title_key, number)
);
CREATE TABLE IF NOT EXISTS episodes (
    title_key TEXT NOT NULL,
    season    INTEGER NOT NULL,
    number    INTEGER NOT NULL,
    title     TEXT,              -- the episode's own title ("The End")
    aired     TEXT,
    data      TEXT NOT NULL,     -- JSON: special, seasonal, a rating raised by viewers' reports, TVmaze id
    PRIMARY KEY (title_key, season, number)
);
CREATE TABLE IF NOT EXISTS matches (
    item      TEXT PRIMARY KEY,  -- items.key: the upload (or file of one)
    title_key TEXT NOT NULL,     -- the title it is
    season    INTEGER,           -- and, for a show, the episode
    number    INTEGER,
    how       TEXT NOT NULL      -- numbers, date, title, order, special, film, hand or none
);
CREATE INDEX IF NOT EXISTS matches_by_title ON matches (title_key);
"""

UPGRADES = ["ALTER TABLE loudness ADD COLUMN estimated INTEGER NOT NULL DEFAULT 0",
            # Title provenance and copy-recheck (incremental-catalogue R3): existing titles all came in via the
            # pipeline, so origin defaults to 'discovered'; the timestamps are null until the requestor/recheck set them.
            "ALTER TABLE titles ADD COLUMN origin TEXT NOT NULL DEFAULT 'discovered'",
            "ALTER TABLE titles ADD COLUMN links_checked_at TEXT",
            "ALTER TABLE titles ADD COLUMN requested_at TEXT"]
# Tables replaced since a database was made; what was in them is rebuilt (`match` rebuilds titles from the cache)
REPLACED = [("shows", ["DROP TABLE IF EXISTS shows", "DROP TABLE IF EXISTS seasons", "DROP TABLE IF EXISTS episodes",
                       "DROP TABLE IF EXISTS matches"])]

_local = threading.local()
_setup_lock = threading.Lock()
_set_up = set()


def connection():
    conn = getattr(_local, "conn", None)
    if conn is None or getattr(_local, "path", None) != DATABASE.path:
        path = DATABASE.path
        # Setting up a new file (WAL mode, the tables) needs it to itself, so it's done once, by one thread.
        with _setup_lock:
            if path not in _set_up:
                path.parent.mkdir(parents=True, exist_ok=True)
                with sqlite3.connect(path, timeout=60) as first:
                    first.execute("PRAGMA journal_mode=WAL")   # readers and a writer at once
                    for old, drops in REPLACED:
                        if first.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (old,)).fetchone():
                            for drop in drops:
                                first.execute(drop)
                    first.executescript(SCHEMA)
                    for column in UPGRADES:   # columns added since a database was made
                        try:
                            first.execute(column)
                        except sqlite3.OperationalError:
                            pass   # already there
                first.close()
                _set_up.add(path)
        conn = sqlite3.connect(path, timeout=60, isolation_level=None)   # autocommit unless in transaction()
        conn.execute("PRAGMA synchronous=NORMAL")
        _local.conn, _local.path = conn, path
    return conn


@contextmanager
def transaction():
    conn = connection()
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


# ---------- the catalogue ----------

def entry_key(e):
    return e.get("key", e["id"])


def load_items():
    return [json.loads(d) for (d,) in connection().execute("SELECT data FROM items ORDER BY key")]


def save_items(entries):
    """Replace the catalogue with these entries, in one transaction."""
    rows = [(entry_key(e), e["id"], e["kind"], e["status"], e.get("channel"), json.dumps(e, ensure_ascii=False)) for e in entries]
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
    rows = [(entry_key(e), e["id"], e["kind"], e["status"], e.get("channel"), json.dumps(e, ensure_ascii=False)) for e in entries]
    with transaction() as conn:
        conn.executemany("INSERT OR REPLACE INTO items (key, id, kind, status, channel, data) VALUES (?, ?, ?, ?, ?, ?)", rows)


def items_for(keys):
    """The entries for these item keys, by key (missing ones left out): the requestor checks whether a title it's
    about to handle already has a playable copy."""
    out = {}
    for key in keys:
        row = connection().execute("SELECT data FROM items WHERE key = ?", (key,)).fetchone()
        if row:
            out[key] = json.loads(row[0])
    return out


def get_state(key, default=None):
    row = connection().execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def set_state(key, value):
    connection().execute("INSERT OR REPLACE INTO state (key, value) VALUES (?, ?)", (key, json.dumps(value)))


# ---------- loudness ----------

def loudness(with_estimates=False):
    """"id/file" -> LUFS (None where it couldn't be measured); or -> (LUFS, estimated) with_estimates."""
    rows = connection().execute("SELECT key, lufs, estimated FROM loudness")
    return {k: (v, bool(e)) for k, v, e in rows} if with_estimates else {k: v for k, v, _ in rows}


def save_loudness(key, lufs, estimated=False):
    connection().execute("INSERT OR REPLACE INTO loudness (key, lufs, estimated) VALUES (?, ?, ?)", (key, lufs, int(estimated)))


# ---------- caches ----------

def archive_meta(identifier):
    row = connection().execute("SELECT meta FROM archive_meta WHERE identifier = ?", (identifier,)).fetchone()
    return json.loads(zlib.decompress(row[0])) if row else None


def save_archive_meta(identifier, meta):
    connection().execute("INSERT OR REPLACE INTO archive_meta (identifier, meta) VALUES (?, ?)",
                         (identifier, zlib.compress(json.dumps(meta).encode(), 6)))


def archive_identifiers():
    return {i for (i,) in connection().execute("SELECT identifier FROM archive_meta")}


_MISSING = object()


def web_cache_get(key):
    """The cached answer, or _MISSING if this request hasn't been made (a cached None means "nothing found")."""
    row = connection().execute("SELECT value FROM web_cache WHERE key = ?", (key,)).fetchone()
    return _MISSING if row is None else json.loads(row[0])


def web_cache_put(key, value):
    connection().execute("INSERT OR REPLACE INTO web_cache (key, value) VALUES (?, ?)", (key, json.dumps(value)))


# ---------- viewer reports ----------

def last_report():
    """The highest report number pulled so far (0 if none): the next pull asks for those after it."""
    return connection().execute("SELECT COALESCE(MAX(n), 0) FROM reports").fetchone()[0]


def save_reports(rows):
    """Keep reports as pulled; one already kept is left as it is (with what was done about it)."""
    connection().executemany("INSERT OR IGNORE INTO reports (n, data) VALUES (?, ?)",
                             [(int(r["n"]), json.dumps(r, ensure_ascii=False)) for r in rows])


def pending_reports():
    return [json.loads(d) for (d,) in connection().execute("SELECT data FROM reports WHERE handled IS NULL ORDER BY n")]


def handle_report(n, outcome):
    connection().execute("UPDATE reports SET outcome = ?, handled = CURRENT_TIMESTAMP WHERE n = ?", (outcome, n))


def all_reports():
    """Every report kept, each with what was done about it (`outcome`, None while pending)."""
    rows = connection().execute("SELECT data, outcome FROM reports ORDER BY n")
    return [{**json.loads(d), "outcome": outcome} for d, outcome in rows]


# ---------- titles, seasons, episodes and matches ----------
# A title is a dict of its columns ("key", "kind", "name", "year", "tvmaze", "tmdb") and whatever is in its JSON `data`
# (labels, rating, measures…); likewise a season ("number", "first_aired") and an episode ("season", "number",
# "title", "aired"). The JSON keys can't take a column's name.

TITLE_COLUMNS = ("key", "kind", "name", "year", "tvmaze", "tmdb", "origin", "links_checked_at", "requested_at")
SEASON_COLUMNS = ("number", "first_aired")
EPISODE_COLUMNS = ("season", "number", "title", "aired")


def _split(row, columns):
    return [row.get(c) for c in columns], json.dumps({k: v for k, v in row.items() if k not in columns},
                                                     ensure_ascii=False)


PROVENANCE_COLUMNS = ("origin", "links_checked_at", "requested_at")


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
            _replace_matches(conn, key, matches)


def _replace_matches(conn, title_key, matches):
    conn.execute("DELETE FROM matches WHERE title_key = ?", (title_key,))
    # (an upload re-matched to another title leaves the old title's row: INSERT OR REPLACE moves it)
    conn.executemany("INSERT OR REPLACE INTO matches (item, title_key, season, number, how) VALUES (?, ?, ?, ?, ?)",
                     [(m["item"], title_key, m.get("season"), m.get("number"), m["how"]) for m in matches])


def save_matches(title_key, matches):
    """Replace which title (and episode) each of a title's uploads is."""
    with transaction() as conn:
        _replace_matches(conn, title_key, matches)


def delete_title(key, force=False):
    """Remove a title and its seasons/episodes/matches. A `requested` title is kept (it records a human's request,
    so losing its only copy mustn't silently erase it) unless `force` (an explicit removal, e.g. a hand `wanted:
    false`). Returns True if it was deleted."""
    with transaction() as conn:
        if not force:
            row = conn.execute("SELECT origin FROM titles WHERE key = ?", (key,)).fetchone()
            if row and row[0] == "requested":
                return False
        for table, column in (("titles", "key"), ("seasons", "title_key"), ("episodes", "title_key"),
                              ("matches", "title_key")):
            conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (key,))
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


def load_matches():
    """items.key -> {"title", "season", "number", "how"}, "title" being the title's key."""
    return {item: {"title": key, "season": season, "number": number, "how": how}
            for item, key, season, number, how in connection().execute(
                "SELECT item, title_key, season, number, how FROM matches")}
