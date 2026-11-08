"""The F2 schema (contract section 2) and its views (section 3), as migration 1 of the new database's sequence.

The lookups are seeded from seed.json: a snapshot of the closed sets as they stood in code when F2 began, so this
migration builds the same database whenever it's run. From the cut-over the database owns them (R12.3): they change
by later migrations, not by editing code.
"""
import json
import re
import sqlite3
from pathlib import Path

SEED = Path(__file__).with_name("seed.json")

LOOKUPS = ("title_kinds", "media_kinds", "ratings", "audiences", "formats", "first_shown_on_channels",
           "recording_channels", "countries", "dayparts", "seasonal_kinds", "segment_roles", "special_kinds",
           "nudity_levels", "timings", "match_methods", "copy_check_kinds", "value_sources", "advert_categories",
           "rule_kinds")
# Lookups created by a later migration (with their seed rows there), not by migration 1: `create` neither builds nor
# seeds them, so migration 1 stays the snapshot seed.json describes. lookups.py reads them like any other.
ADDED_LOOKUPS = ("request_sources",)   # migration 14

TABLES = """
CREATE TABLE write_lock (
    id      INTEGER PRIMARY KEY CHECK (id = 1),
    command TEXT NOT NULL,
    pid     INTEGER NOT NULL,
    host    TEXT NOT NULL,
    since   TEXT NOT NULL
) STRICT;

CREATE TABLE genres (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL UNIQUE,
    parent_id     INTEGER REFERENCES genres (id),
    sort          INTEGER NOT NULL DEFAULT 0,
    takes_subject INTEGER NOT NULL DEFAULT 0 CHECK (takes_subject IN (0, 1))
) STRICT;

CREATE TABLE genre_words (
    genre_id INTEGER NOT NULL REFERENCES genres (id),
    pattern  TEXT NOT NULL,
    PRIMARY KEY (genre_id, pattern)
) STRICT;

CREATE TABLE archive_items (
    id               INTEGER PRIMARY KEY,
    identifier       TEXT NOT NULL UNIQUE,
    title            TEXT,
    description      TEXT,
    date             TEXT,
    year             INTEGER,
    region           TEXT,
    added_at         TEXT,
    status           TEXT NOT NULL CHECK (status IN ('ok', 'rejected')),
    reason           TEXT,
    raw              BLOB,
    fetched_at       TEXT,
    recorded_from_id INTEGER REFERENCES recording_channels (id)
) STRICT;

CREATE TABLE media_files (
    id             INTEGER PRIMARY KEY,
    item_id        INTEGER NOT NULL REFERENCES archive_items (id),
    file_name      TEXT NOT NULL,
    key            TEXT NOT NULL UNIQUE,
    title          TEXT,
    year           INTEGER,
    kind_id        INTEGER NOT NULL REFERENCES media_kinds (id),
    duration       REAL,
    chapters       TEXT,
    timing_id      INTEGER REFERENCES timings (id),
    nudity_id      INTEGER REFERENCES nudity_levels (id),
    playable       INTEGER CHECK (playable IN (0, 1)),
    checked_at     TEXT,
    fail_count     INTEGER NOT NULL DEFAULT 0,
    broken         TEXT,
    nsfw           INTEGER NOT NULL DEFAULT 0 CHECK (nsfw IN (0, 1)),
    loudness_check INTEGER NOT NULL DEFAULT 0 CHECK (loudness_check IN (0, 1)),
    UNIQUE (item_id, file_name)
) STRICT;
CREATE INDEX media_files_by_kind ON media_files (kind_id);
CREATE INDEX media_files_due ON media_files (playable, checked_at);
CREATE INDEX media_files_unmeasured ON media_files (loudness_check) WHERE loudness_check = 0;

CREATE TABLE loudness (
    media_file_id  INTEGER PRIMARY KEY REFERENCES media_files (id),
    lufs           REAL,
    estimated      INTEGER NOT NULL DEFAULT 0 CHECK (estimated IN (0, 1)),
    measured_at    TEXT NOT NULL,
    method_version TEXT NOT NULL
) STRICT;

CREATE TABLE titles (
    id                       INTEGER PRIMARY KEY,
    key                      TEXT NOT NULL UNIQUE,
    kind_id                  INTEGER NOT NULL REFERENCES title_kinds (id),
    name                     TEXT NOT NULL,
    year                     INTEGER,
    summary                  TEXT,
    language                 TEXT,
    origin                   TEXT NOT NULL DEFAULT 'discovered' CHECK (origin IN ('discovered', 'requested')),
    requested_at             TEXT,
    requested_as             TEXT,
    links_checked_at         TEXT,
    rating_id                INTEGER REFERENCES ratings (id),
    rating_source_id         INTEGER REFERENCES value_sources (id),
    rerated                  TEXT,
    audience_id              INTEGER REFERENCES audiences (id),
    audience_source_id       INTEGER REFERENCES value_sources (id),
    animated                 INTEGER CHECK (animated IN (0, 1)),
    animated_source_id       INTEGER REFERENCES value_sources (id),
    first_shown_on_id        INTEGER REFERENCES first_shown_on_channels (id),
    first_shown_on_source_id INTEGER REFERENCES value_sources (id),
    renown_score             INTEGER,
    renown_confidence        REAL,
    wikipedia_views          INTEGER,
    tmdb_votes               INTEGER,
    resolve_version          TEXT NOT NULL,
    tag_version              TEXT,
    renown_version           TEXT
) STRICT;
CREATE INDEX titles_by_kind ON titles (kind_id);
CREATE INDEX titles_by_name ON titles (name);
CREATE INDEX titles_by_year ON titles (year);

CREATE TABLE shows (
    title_id         INTEGER PRIMARY KEY REFERENCES titles (id),
    tvmaze_id        INTEGER UNIQUE,
    tmdb_id          INTEGER,
    tvmaze_name      TEXT,
    tvmaze_type      TEXT,
    network          TEXT,
    runtime          INTEGER,
    link             TEXT,
    matched          TEXT,
    format_id        INTEGER REFERENCES formats (id),
    format_source_id INTEGER REFERENCES value_sources (id),
    first_year       INTEGER,
    last_year        INTEGER
) STRICT;

CREATE TABLE films (
    title_id     INTEGER PRIMARY KEY REFERENCES titles (id),
    tmdb_id      INTEGER UNIQUE,
    release_year INTEGER,
    runtime      INTEGER,
    matched      TEXT
) STRICT;

CREATE TABLE segments (
    title_id    INTEGER PRIMARY KEY REFERENCES titles (id),
    role_id     INTEGER NOT NULL REFERENCES segment_roles (id),
    recorded_on TEXT,
    region      TEXT,
    channel_id  INTEGER REFERENCES recording_channels (id)
) STRICT;

CREATE TABLE episodes (
    id               INTEGER PRIMARY KEY,
    show_id          INTEGER NOT NULL REFERENCES titles (id),
    season_number    INTEGER NOT NULL,
    episode_number   INTEGER NOT NULL,
    title            TEXT,
    aired            TEXT,
    tvmaze_id        INTEGER,
    special          INTEGER NOT NULL DEFAULT 0 CHECK (special IN (0, 1)),
    special_listed   INTEGER NOT NULL DEFAULT 0 CHECK (special_listed IN (0, 1)),
    special_kind_id  INTEGER REFERENCES special_kinds (id),
    aired_in_season  INTEGER,
    rating_id        INTEGER REFERENCES ratings (id),
    rating_source_id INTEGER REFERENCES value_sources (id),
    UNIQUE (show_id, season_number, episode_number)
) STRICT;

CREATE TABLE episode_seasonal (
    episode_id       INTEGER NOT NULL REFERENCES episodes (id),
    seasonal_kind_id INTEGER NOT NULL REFERENCES seasonal_kinds (id),
    PRIMARY KEY (episode_id, seasonal_kind_id)
) STRICT;

CREATE TABLE title_genres (
    title_id  INTEGER NOT NULL REFERENCES titles (id),
    genre_id  INTEGER NOT NULL REFERENCES genres (id),
    role      TEXT NOT NULL CHECK (role IN ('genre', 'subject')),
    source_id INTEGER NOT NULL REFERENCES value_sources (id),
    sort      INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (title_id, genre_id, role)
) STRICT;
CREATE INDEX title_genres_by_genre ON title_genres (genre_id, role);

CREATE TABLE title_countries (
    title_id   INTEGER NOT NULL REFERENCES titles (id),
    country_id INTEGER NOT NULL REFERENCES countries (id),
    source_id  INTEGER NOT NULL REFERENCES value_sources (id),
    sort       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (title_id, country_id)
) STRICT;

CREATE TABLE title_dayparts (
    title_id   INTEGER NOT NULL REFERENCES titles (id),
    daypart_id INTEGER NOT NULL REFERENCES dayparts (id),
    PRIMARY KEY (title_id, daypart_id)
) STRICT;

CREATE TABLE title_seasonal (
    title_id         INTEGER NOT NULL REFERENCES titles (id),
    seasonal_kind_id INTEGER NOT NULL REFERENCES seasonal_kinds (id),
    PRIMARY KEY (title_id, seasonal_kind_id)
) STRICT;

CREATE TABLE copies (
    id                 INTEGER PRIMARY KEY,
    media_file_id      INTEGER NOT NULL REFERENCES media_files (id),
    title_id           INTEGER NOT NULL REFERENCES titles (id),
    episode_id         INTEGER REFERENCES episodes (id),
    season_number      INTEGER,
    start_s            REAL,
    end_s              REAL,
    method_id          INTEGER NOT NULL REFERENCES match_methods (id),
    placed_at          TEXT NOT NULL,
    place_version      TEXT NOT NULL,
    confidence_version TEXT,
    replaced_by        INTEGER REFERENCES copies (id),
    CHECK (end_s IS NULL OR start_s IS NOT NULL)
) STRICT;
CREATE UNIQUE INDEX copies_once ON copies (media_file_id, title_id, IFNULL(episode_id, 0), IFNULL(season_number, -1),
                                           IFNULL(start_s, -1));
CREATE INDEX copies_by_title ON copies (title_id);
CREATE INDEX copies_by_episode ON copies (episode_id);
CREATE INDEX copies_by_file ON copies (media_file_id);

CREATE TABLE copy_checks (
    copy_id  INTEGER NOT NULL REFERENCES copies (id),
    check_id INTEGER NOT NULL REFERENCES copy_check_kinds (id),
    result   TEXT NOT NULL CHECK (result IN ('agrees', 'unknown', 'disagrees')),
    detail   TEXT,
    PRIMARY KEY (copy_id, check_id)
) STRICT;

CREATE TABLE adverts (
    media_file_id INTEGER PRIMARY KEY REFERENCES media_files (id),
    category_id   INTEGER NOT NULL REFERENCES advert_categories (id),
    age_rating_id INTEGER REFERENCES ratings (id),
    country_id    INTEGER REFERENCES countries (id),
    year          INTEGER
) STRICT;

CREATE TABLE web_cache (
    key        TEXT PRIMARY KEY,
    value      TEXT,
    fetched_at TEXT NOT NULL
) STRICT;

CREATE TABLE viewer_reports (
    n             INTEGER PRIMARY KEY,
    data          TEXT NOT NULL,
    media_file_id INTEGER REFERENCES media_files (id),
    outcome       TEXT,
    handled       TEXT
) STRICT;
"""

TRIGGERS = """
CREATE TRIGGER shows_kind BEFORE INSERT ON shows
WHEN (SELECT k.name FROM titles t JOIN title_kinds k ON k.id = t.kind_id WHERE t.id = NEW.title_id) IS NOT 'show'
BEGIN SELECT RAISE(ABORT, 'a shows row needs a title of kind show'); END;
CREATE TRIGGER films_kind BEFORE INSERT ON films
WHEN (SELECT k.name FROM titles t JOIN title_kinds k ON k.id = t.kind_id WHERE t.id = NEW.title_id) IS NOT 'film'
BEGIN SELECT RAISE(ABORT, 'a films row needs a title of kind film'); END;
CREATE TRIGGER segments_kind BEFORE INSERT ON segments
WHEN (SELECT k.name FROM titles t JOIN title_kinds k ON k.id = t.kind_id WHERE t.id = NEW.title_id) IS NOT 'segment'
BEGIN SELECT RAISE(ABORT, 'a segments row needs a title of kind segment'); END;
CREATE TRIGGER episodes_kind BEFORE INSERT ON episodes
WHEN (SELECT k.name FROM titles t JOIN title_kinds k ON k.id = t.kind_id WHERE t.id = NEW.show_id) IS NOT 'show'
BEGIN SELECT RAISE(ABORT, 'an episode needs a show'); END;
"""

VIEWS = """
CREATE VIEW usable_copies AS
SELECT c.* FROM copies c JOIN media_files f ON f.id = c.media_file_id
WHERE c.replaced_by IS NULL AND c.wrong_reason IS NULL AND f.broken IS NULL AND IFNULL(f.playable, 1) = 1;

CREATE VIEW episode_availability AS
SELECT e.id AS episode_id, e.show_id,
       (SELECT COUNT(*) FROM copies c WHERE c.episode_id = e.id AND c.replaced_by IS NULL) AS copies,
       (SELECT COUNT(*) FROM usable_copies u WHERE u.episode_id = e.id) AS usable
FROM episodes e;

CREATE VIEW title_availability AS
SELECT t.id AS title_id,
       (SELECT COUNT(*) FROM copies c WHERE c.title_id = t.id AND c.replaced_by IS NULL) AS copies,
       (SELECT COUNT(*) FROM episodes e WHERE e.show_id = t.id AND e.season_number > 0 AND e.special = 0)
           AS episodes_listed,
       (SELECT COUNT(*) FROM episode_availability a JOIN episodes e ON e.id = a.episode_id
        WHERE a.show_id = t.id AND e.season_number > 0 AND e.special = 0 AND a.usable > 0) AS episodes_available,
       (SELECT COUNT(*) FROM episode_availability a WHERE a.show_id = t.id AND a.copies > 0 AND a.usable = 0)
           AS only_broken,
       EXISTS (SELECT 1 FROM usable_copies u WHERE u.title_id = t.id) AS available
FROM titles t;

CREATE VIEW season_figures AS
SELECT e.show_id, e.season_number,
       MIN(CASE WHEN e.aired IS NOT NULL THEN CAST(substr(e.aired, 1, 4) AS INTEGER) END) AS year,
       MIN(CASE WHEN e.special = 0 THEN e.aired END) AS first_aired,
       SUM(e.season_number > 0 AND e.special = 0) AS episodes_listed,
       SUM(e.season_number > 0 AND e.special = 0 AND a.usable > 0) AS episodes_available,
       SUM(e.special = 1) AS specials
FROM episodes e JOIN episode_availability a ON a.episode_id = e.id
GROUP BY e.show_id, e.season_number;

CREATE VIEW copy_scores AS
SELECT c.id AS copy_id,
       IFNULL(SUM(CASE WHEN k.result = 'agrees' THEN
           CASE WHEN ck.name = 'placing' THEN m.strength ELSE 1 END END), 0) AS agrees,
       IFNULL(SUM(k.result = 'disagrees'), 0) AS disagrees,
       IFNULL(SUM(k.result = 'unknown'), 0) AS unknown,
       IFNULL(SUM(k.result IN ('agrees', 'disagrees')), 0) AS basis,
       COUNT(k.check_id) AS total
FROM copies c
JOIN match_methods m ON m.id = c.method_id
LEFT JOIN copy_checks k ON k.copy_id = c.id
LEFT JOIN copy_check_kinds ck ON ck.id = k.check_id
GROUP BY c.id;
"""


def _statements(script):
    """Split a script into statements, keeping trigger bodies (which contain `;`) whole."""
    out, current = [], []
    for line in script.splitlines():
        current.append(line)
        text = "\n".join(current).strip()
        if text.endswith(";") and (not text.upper().startswith("CREATE TRIGGER") or text.upper().endswith("END;")):
            out.append(text)
            current = []
    assert not "\n".join(current).strip(), "unterminated statement in the schema"
    return out


def seed():
    return json.loads(SEED.read_text(encoding="utf-8"))


def _seed_lookups(conn, data):
    for table in LOOKUPS:
        names = data["lookups"][table]
        assert len(set(names)) == len(names), f"{table}: a name twice"
        conn.executemany(f"INSERT INTO {table} (name, sort) VALUES (?, ?)",
                         [(name, i + 1) for i, name in enumerate(names)])
    for name, strength in data["match_method_strength"].items():
        conn.execute("UPDATE match_methods SET strength = ? WHERE name = ?", (strength, name))


def _seed_genres(conn, data):
    """The genre table, with the checks tags.py runs at import (R12.3): no name twice (folded), every pattern
    compiles, a subject only on a sub-genre."""
    folded = {}
    sort = 0
    for genre in data["genres"]:
        entries = [(genre, None)] + [(sub, genre["name"]) for sub in genre["subs"]]
        for entry, parent in entries:
            key = re.sub(r"[^a-z0-9]+", " ", entry["name"].lower()).strip()
            if key in folded:
                raise ValueError(f"genre table: {entry['name']!r} twice")
            folded[key] = entry["name"]
            if entry.get("takes_subject") and parent is None:
                raise ValueError(f"genre table: {entry['name']!r} takes a subject but isn't a sub-genre")
            for pattern in entry["patterns"]:
                re.compile(pattern)   # raises re.error: the migration fails, nothing is half-built
            sort += 1
            parent_id = conn.execute("SELECT id FROM genres WHERE name = ?", (parent,)).fetchone()[0] if parent else None
            gid = conn.execute("INSERT INTO genres (name, parent_id, sort, takes_subject) VALUES (?, ?, ?, ?)",
                               (entry["name"], parent_id, sort, int(bool(entry.get("takes_subject"))))).lastrowid
            conn.executemany("INSERT INTO genre_words (genre_id, pattern) VALUES (?, ?)",
                             [(gid, p) for p in entry["patterns"]])


def create(conn):
    """Migration 1 of the F2 sequence: every table, trigger and view, and the lookups seeded."""
    for table in LOOKUPS:
        extra = ", strength REAL NOT NULL DEFAULT 1" if table == "match_methods" else ""
        conn.execute(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, "
                     f"sort INTEGER NOT NULL DEFAULT 0{extra}) STRICT")
    for statement in _statements(TABLES) + _statements(TRIGGERS) + _statements(VIEWS):
        conn.execute(statement)
    data = seed()
    _seed_lookups(conn, data)
    _seed_genres(conn, data)


def open_new(path):
    """A new F2 database at `path` (which must not exist), built and recorded. Returns its connection."""
    from .migrations import RECORD, bring_new_up_to_date
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"{path} already exists: the F2 database is only ever built new")
    conn = sqlite3.connect(path, timeout=60, isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(RECORD + " STRICT")
        create(conn)
        conn.execute("INSERT INTO schema_migrations (number, name, applied_at) VALUES (1, ?, datetime('now'))",
                     ("F2 schema: items and files, copies, the catalogue normalised, lookups, views",))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        conn.close()
        path.unlink(missing_ok=True)
        raise
    bring_new_up_to_date(conn)   # (a new file is built at migration 1, then brought up to date)
    return conn
