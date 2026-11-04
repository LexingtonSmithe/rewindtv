"""A small saved F1 (today's) database for the import's tests: every table, and every JSON key the import knows,
used at least once, built straight with sqlite3 (no store owner writes the old shapes any more).

What it holds, by design:
- a show (`tvmaze:1`) with three episodes, a hand rating and both seasonal tags on one, labelled and scored;
- a film (`tmdb-film:1`), an advert, a tape recorded off ITV with a segment title, a rejected upload;
- an identifier with metadata but no item; a measured file; a matched file, a special, an order match;
- one match to a rejected upload (dropped), one report that resolves to a file and one that does not.
"""
import json
import sqlite3
import zlib

from rewind.store import import_legacy

# The old (F1) schema, as it stood before the cut-over: only to build a saved old database for the import tests.
BASELINE = """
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
    data     TEXT NOT NULL,      -- JSON: labels, rating and its source, measures, summary, link
    origin   TEXT NOT NULL DEFAULT 'discovered',  -- how it got here: 'discovered' (crawl/metadata) or 'requested'
    links_checked_at TEXT,       -- when archive.org was last searched for a copy of it (ISO), null if never
    requested_at     TEXT        -- when it was last requested (ISO), null if never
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

SHOW = {"genres": ["Sitcom", "Comedy"], "subjects": [], "genres_source": "listings", "rating": "PG",
        "rating_source": "hand", "rerated": "horror is rated softer today", "countries": ["GB"],
        "audience": "family", "animated": False, "format": "series", "dayparts": ["evening"],
        "first_shown_on": "BBC Two", "seasonal": [], "renown": {"score": 80, "renown_confidence": 0.9,
                                                              "wikipedia_views": 1000, "tmdb_votes": 50},
        "hand": ["rating", "animated"], "summary": "Space", "language": "English", "matched": "exact",
        "tvmaze_name": "Red Dwarf", "tvmaze_type": "Scripted", "network": "BBC Two", "runtime": 30,
        "link": "http://x", "years": [1988, 1999], "copies": 2, "completeness": 0.667, "episodes_listed": 3,
        "episodes_available": 2, "only_broken": 0, "available": True, "wanted_by": ["1"], "fingerprint": "abc",
        "names": ["red dwarf"], "uploads": 2, "decades": ["80s"], "tvmaze_genres": ["Comedy"], "country": "GB"}
FILM = {"genres": ["Drama"], "subjects": [], "genres_source": "tmdb", "rating": "12", "rating_source": "tmdb:GB",
        "countries": ["US", "GB"], "animated": True, "first_shown_on": "Other", "seasonal": ["Christmas"],
        "renown": {"tmdb_votes": 9, "wikipedia_views": None}, "summary": "Pan", "matched": "exact", "runtime": 142}
SEGMENT = {"genres": [], "subjects": [], "role": "programme", "date": "1995-01-01", "region": "London"}
EPISODES = [
    (1, 1, "Ep 1", "1988-02-15", {"tvmaze": 11, "special": False, "special_listed": False, "copies": 1,
                                  "available": True, "seasonal": ["Christmas", "Halloween"]}),
    (1, 2, "Ep 2", "1988-02-22", {"tvmaze": 12, "rating": "15", "rating_source": "reports", "copies": 1,
                                  "available": True}),
    (0, 1, "Special", None, {"special": True, "special_listed": True, "special_kind": "significant_special",
                             "aired_in_season": 1}),
]


def item(identifier, file=None, bare=False, **fields):
    """One old `items` entry: keyed "identifier/file", or (`bare`, as 938 real ones are) by the identifier alone."""
    e = {"id": identifier, "status": "ok", "title": identifier, "description": "d", "added": "2020-01-01", **fields}
    if file:
        e["file"] = file
        if not bare:
            e["key"] = f"{identifier}/{file}"
    return e.get("key", identifier), e


ITEMS = [
    item("series1", "e1.mp4", kind="episode", year=1988, duration=1700.5, region="UK", date="1988-02-15",
         chapters=[{"title": "Ep 1"}], timing="exact", playable=True, checked="2026-01-01T00:00:00+00:00", fails=0,
         programme="Red Dwarf", source="archive.org", genres=["Comedy"], channels=["BBC Two"], subjects=[]),
    item("series1", "e2.mp4", kind="episode", year=1988, duration=1750.0, region="UK", date="1988-02-22",
         playable=False, fails=2, nsfw=True, nudity="light", programme="Red Dwarf", soap=False, news=False),
    item("special1", "sp.mp4", kind="episode", year=1989, programme="Red Dwarf", special=True, region="UK",
         date="1989-12-25"),
    item("film1", "film1.mp4", kind="film", year=1991, duration=8500.0),
    item("film1b", "film1b.mp4", bare=True, kind="film", year=1991, duration=8400.0),
    item("advert1", "ad.mp4", kind="advert", category="food", audience="children", country="uk", year=1994),
    item("advert2", "ad.mp4", kind="advert", category="general", country="us", year=1995),
    item("tape1", "tape.mp4", kind="tape", channel="ITV", region="London", date="1995-01-01", timing="estimated",
         year=1995),
    item("junk1", None, kind="rejected", status="rejected", reason="not a programme", year=2001),
]
LOUDNESS = [("series1/e1.mp4", -23.0, 0), ("series1/e2.mp4", -20.0, 1), ("junk1", -19.0, 0)]
MATCHES = [("series1/e1.mp4", "tvmaze:1", 1, 1, "numbers"), ("series1/e2.mp4", "tvmaze:1", 1, 2, "order"),
           ("special1/sp.mp4", "tvmaze:1", 0, None, "special"), ("film1/film1.mp4", "tmdb-film:1", None, None, "film"),
           ("junk1", "tvmaze:1", None, None, "hand")]
REPORTS = [(1, {"n": 1, "id": "series1", "file": "e1.mp4", "what": "no sound"}, "marked broken", "2026-01-02 10:00:00"),
           (2, {"n": 2, "id": "nowhere", "file": "x.mp4"}, None, None)]


def build(path):
    """Write the saved F1 database at `path`."""
    conn = sqlite3.connect(path)
    conn.executescript(BASELINE)
    insert = "INSERT INTO items (key, id, kind, status, channel, data) VALUES (?, ?, ?, ?, ?, ?)"
    conn.executemany(insert, [(k, e["id"], e.get("kind", "rejected"), e["status"], e.get("channel"), json.dumps(e))
                              for k, e in ITEMS])
    conn.executemany("INSERT INTO loudness (key, lufs, estimated, measured) VALUES (?, ?, ?, '2025-05-05 10:00:00')",
                     LOUDNESS)
    for identifier in ("series1", "orphan"):
        conn.execute("INSERT INTO archive_meta (identifier, meta) VALUES (?, ?)",
                     (identifier, zlib.compress(json.dumps({"files": [identifier]}).encode())))
    titles = [("tvmaze:1", "show", "Red Dwarf", 1988, 1, 99, "requested", "2026-01-01T00:00:00+00:00",
               "2025-12-01T00:00:00+00:00", SHOW),
              ("tmdb-film:1", "film", "Hook", 1991, None, 879, "discovered", None, None, FILM),
              ("name:itv-night", "segment", "ITV night", 1995, None, None, "discovered", None, None, SEGMENT),
              ("name:untagged", "film", "Untagged", None, None, None, "discovered", None, None, {})]
    conn.executemany("INSERT INTO titles (key, kind, name, year, tvmaze, tmdb, origin, links_checked_at, requested_at, "
                     "data) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     [(k, kind, n, y, tv, tm, o, chk, req, json.dumps(d)) for k, kind, n, y, tv, tm, o, req, chk, d in
                      titles])
    conn.executemany("INSERT INTO episodes (title_key, season, number, title, aired, data) VALUES ('tvmaze:1', ?, ?, ?, ?, ?)",
                     [(s, n, t, a, json.dumps(d)) for s, n, t, a, d in EPISODES])
    conn.execute("INSERT INTO seasons (title_key, number, first_aired, data) VALUES ('tvmaze:1', 1, '1988-02-15', ?)",
                 (json.dumps({"year": 1988, "decade": "80s", "completeness": 0.5}),))
    conn.executemany("INSERT INTO matches (item, title_key, season, number, how) VALUES (?, ?, ?, ?, ?)", MATCHES)
    conn.execute("INSERT INTO web_cache (key, value) VALUES ('tvmaze:search:red dwarf', '[1]'), ('tvmaze:none', 'null')")
    conn.executemany("INSERT INTO reports (n, data, outcome, handled) VALUES (?, ?, ?, ?)",
                     [(n, json.dumps(d), o, h) for n, d, o, h in REPORTS])
    conn.execute("INSERT INTO state (key, value) VALUES ('last_crawl', '2026-01-01')")
    conn.commit()
    conn.close()


def known_keys():
    """Every JSON key the import knows how to treat, to check the fixture uses them all."""
    return {"titles": import_legacy.TITLE_CARRIED | import_legacy.TITLE_DROPPED,
            "episodes": import_legacy.EPISODE_CARRIED | import_legacy.EPISODE_DROPPED,
            "items": import_legacy.ITEM_CARRIED | import_legacy.ITEM_DROPPED}
