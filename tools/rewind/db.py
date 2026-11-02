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
    shows        each show (or film) the catalogue has, as matched to TVmaze and TMDB, with its labels in `data`
    seasons      each show's seasons: when each first aired (season 0 holds the specials)
    episodes     each show's episodes as the listing gives them: season, number, title, air date
    matches      which episode each upload is, and which rule said so (see listings_tv)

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
CREATE TABLE IF NOT EXISTS shows (
    key      TEXT PRIMARY KEY,   -- "tvmaze:123", or "name:red dwarf" when it isn't on TVmaze
    kind     TEXT NOT NULL,      -- show or film
    name     TEXT NOT NULL,      -- as listed ("Red Dwarf"): what includes and excludes name
    year     INTEGER,            -- first aired (a film's year)
    tvmaze   INTEGER,
    tmdb     INTEGER,
    data     TEXT NOT NULL       -- JSON: labels, rating and its source, measures, summary, link
);
CREATE TABLE IF NOT EXISTS seasons (
    show        TEXT NOT NULL,   -- shows.key
    number      INTEGER NOT NULL,   -- 0 holds the specials outside the regular seasons
    first_aired TEXT,            -- its first regular episode's date
    data        TEXT NOT NULL,   -- JSON: year, decade, rating where it differs from the show's, completeness
    PRIMARY KEY (show, number)
);
CREATE TABLE IF NOT EXISTS episodes (
    show     TEXT NOT NULL,
    season   INTEGER NOT NULL,
    number   INTEGER NOT NULL,
    title    TEXT,
    aired    TEXT,
    data     TEXT NOT NULL,      -- JSON: special, seasonal, a rating raised by viewers' reports, TVmaze id
    PRIMARY KEY (show, season, number)
);
CREATE TABLE IF NOT EXISTS matches (
    item     TEXT PRIMARY KEY,   -- items.key: the upload (or file of one) that is this episode
    show     TEXT NOT NULL,
    season   INTEGER,
    number   INTEGER,
    how      TEXT NOT NULL       -- numbers, date, title, order, hand or none
);
CREATE INDEX IF NOT EXISTS matches_by_show ON matches (show);
"""

UPGRADES = ["ALTER TABLE loudness ADD COLUMN estimated INTEGER NOT NULL DEFAULT 0"]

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


# ---------- shows, seasons, episodes and matches ----------
# A show is a dict of its columns ("key", "kind", "name", "year", "tvmaze", "tmdb") and whatever is in its JSON `data`
# (labels, rating, measures…); likewise a season ("number", "first_aired") and an episode ("season", "number",
# "title", "aired"). The JSON keys can't take a column's name.

SHOW_COLUMNS = ("key", "kind", "name", "year", "tvmaze", "tmdb")
SEASON_COLUMNS = ("number", "first_aired")
EPISODE_COLUMNS = ("season", "number", "title", "aired")


def _split(row, columns):
    return [row.get(c) for c in columns], json.dumps({k: v for k, v in row.items() if k not in columns},
                                                     ensure_ascii=False)


def save_show(show, seasons=(), episodes=(), matches=None):
    """Replace one show, its seasons and episodes, and (if given) its matches, in one transaction."""
    key = show["key"]
    cols, data = _split(show, SHOW_COLUMNS)
    with transaction() as conn:
        conn.execute("INSERT OR REPLACE INTO shows (key, kind, name, year, tvmaze, tmdb, data) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (*cols, data))
        conn.execute("DELETE FROM seasons WHERE show = ?", (key,))
        conn.execute("DELETE FROM episodes WHERE show = ?", (key,))
        conn.executemany("INSERT INTO seasons (show, number, first_aired, data) VALUES (?, ?, ?, ?)",
                         [(key, *c, d) for c, d in (_split(s, SEASON_COLUMNS) for s in seasons)])
        conn.executemany("INSERT INTO episodes (show, season, number, title, aired, data) VALUES (?, ?, ?, ?, ?, ?)",
                         [(key, *c, d) for c, d in (_split(e, EPISODE_COLUMNS) for e in episodes)])
        if matches is not None:
            _replace_matches(conn, key, matches)


def _replace_matches(conn, show_key, matches):
    conn.execute("DELETE FROM matches WHERE show = ?", (show_key,))
    # (an upload re-matched to another show leaves the old show's row: INSERT OR REPLACE moves it)
    conn.executemany("INSERT OR REPLACE INTO matches (item, show, season, number, how) VALUES (?, ?, ?, ?, ?)",
                     [(m["item"], show_key, m.get("season"), m.get("number"), m["how"]) for m in matches])


def save_matches(show_key, matches):
    """Replace which episode each of a show's uploads is."""
    with transaction() as conn:
        _replace_matches(conn, show_key, matches)


def delete_show(key):
    with transaction() as conn:
        for table, column in (("shows", "key"), ("seasons", "show"), ("episodes", "show"), ("matches", "show")):
            conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (key,))


def _row(columns, values, data):
    return {**json.loads(data), **dict(zip(columns, values))}


def load_shows():
    """Every show, each with its "seasons" and "episodes" as lists (in order)."""
    conn = connection()
    shows = {r[0]: _row(SHOW_COLUMNS, r[:6], r[6]) for r in conn.execute(
        "SELECT key, kind, name, year, tvmaze, tmdb, data FROM shows ORDER BY name")}
    for s in shows.values():
        s["seasons"], s["episodes"] = [], []
    for show, number, first, data in conn.execute(
            "SELECT show, number, first_aired, data FROM seasons ORDER BY show, number"):
        if show in shows:
            shows[show]["seasons"].append(_row(SEASON_COLUMNS, (number, first), data))
    for show, *values, data in conn.execute(
            "SELECT show, season, number, title, aired, data FROM episodes ORDER BY show, season, number"):
        if show in shows:
            shows[show]["episodes"].append(_row(EPISODE_COLUMNS, values, data))
    return list(shows.values())


def load_matches():
    """items.key -> {"show", "season", "number", "how"}."""
    return {item: {"show": show, "season": season, "number": number, "how": how}
            for item, show, season, number, how in connection().execute(
                "SELECT item, show, season, number, how FROM matches")}
