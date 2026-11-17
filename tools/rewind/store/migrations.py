"""Schema migrations (foundations R1): the only way the database's shape changes once it exists.

Migration 1 is the schema itself (store.schema), built only by `import-legacy` into a new file. Every later change is
a numbered migration here, run once, in its own transaction, recorded in `schema_migrations`. A database behind the
code refuses to open (store.connect raises SchemaBehind) until `migrate-schema` brings it up to date, after a
backup. A migration that changes stored data runs only once the owner has seen its plan (`migrate-schema --plan`,
then `--yes`): steering historic-data-changes.

Nothing is ever dropped when a database is opened.
"""
import json
import os
import re
import socket
import sqlite3
import sys
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .views import statements as view_statements

RECORD = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    number     INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    applied_at TEXT NOT NULL
)"""

# What marks a file as this schema's (any one missing: it isn't, and isn't migrated).
SCHEMA_TABLES = {"schema_migrations", "media_files", "copies", "titles"}   # and a lock table: LOCK_TABLES
LOCK_TABLES = ("run_locks", "write_lock")   # run_locks from migration 16 (write-lock spec); write_lock before it


class SchemaBehind(RuntimeError):
    """The database is older than the code: it needs `migrate-schema` before it can be used."""


class CannotMigrate(RuntimeError):
    """The file can't be brought up to date by a migration (it isn't this schema, or needs the owner's attention)."""


@dataclass(frozen=True)
class Migration:
    number: int
    name: str
    apply: Callable[[sqlite3.Connection], None] | None = None
    changes_data: bool = False   # True: a correction, run only with --yes after its plan has been seen
    plan: Callable[[sqlite3.Connection], str] | None = None   # counts and a before/after sample, for --plan
    # A data-changing migration whose evidence lives in the library (which the store can't import) leaves `apply` and
    # `plan` None: the service supplies them as a hook, {number: (apply(conn), plan(conn))}, at migrate_schema().


def _built_new(conn):
    raise CannotMigrate("migration 1 is the schema itself: it's only built new, by `import-legacy`")


def _sibling_method(conn):
    """A lookup row only (title-matching R3.3): an upload left unplaced because it fits a sibling better."""
    conn.execute("INSERT INTO match_methods (name, sort, strength) "
                 "SELECT 'sibling', COALESCE(MAX(sort), 0) + 1, 1 FROM match_methods "
                 "WHERE NOT EXISTS (SELECT 1 FROM match_methods WHERE name = 'sibling')")


def _language_columns(conn):
    """The language an upload is in, and a note when its text points elsewhere (title-matching R4.4). Columns only:
    the values for files already stored are a separate, confirmed back-fill."""
    conn.execute("ALTER TABLE media_files ADD COLUMN language TEXT")
    conn.execute("ALTER TABLE media_files ADD COLUMN language_mismatch TEXT")


def _enrichment_columns(conn):
    """Where enrichment-display keeps what `enrich` finds (R1): an episode's own summary and a title's Wikipedia
    page. Additive, and empty on every row; nothing is filled here."""
    conn.execute("ALTER TABLE episodes ADD COLUMN summary TEXT")
    conn.execute("ALTER TABLE titles ADD COLUMN wikipedia_link TEXT")


def _wrong_column(conn):
    """A copy marked wrong for its title (wrong-copy-fallback R2): a copy-level reason, distinct from file `broken`.
    Additive, and NULL on every row; nothing is filled here. The `usable_copies` view (store.schema) already reads
    it, so this closes the loop the base schema opens."""
    conn.execute("ALTER TABLE copies ADD COLUMN wrong_reason TEXT")


def _wikipedia_table(conn):
    """Wikipedia's popular-programme list as a source, a row per show it describes (retire-programmes-json R1.1): the
    channel and years it gives, whether it was on a children's list, its page views, the page and its summary. Owned
    by store.wikipedia. A row goes with its title (ON DELETE CASCADE), so deleting a title needs no SQL here."""
    conn.execute("""CREATE TABLE IF NOT EXISTS wikipedia_entries (
        title_id   INTEGER PRIMARY KEY REFERENCES titles (id) ON DELETE CASCADE,
        channel    TEXT,
        kids       INTEGER NOT NULL DEFAULT 0 CHECK (kids IN (0, 1)),
        views      INTEGER,
        page       TEXT,
        summary    TEXT,
        start_year INTEGER,
        end_year   INTEGER,
        seeded_at  TEXT NOT NULL
    ) STRICT""")


def _add_lookup_row(conn, lookup, name):
    """One row added to a lookup, sorted last, unless it's there already."""
    conn.execute(f"INSERT INTO {lookup} (name, sort) SELECT ?, COALESCE(MAX(sort), 0) + 1 FROM {lookup} "
                 f"WHERE NOT EXISTS (SELECT 1 FROM {lookup} WHERE name = ?)", (name, name))


def _link_requests(conn):
    """Link-request and the back office (link-request design 2). Additive: nothing stored changes.

    - `event`, a title kind (a match, a fight, a stand-up special): it has episodes, like a show;
    - `hand-link`, how a copy the owner linked by hand was placed, and the source of the labels the owner gave with it;
    - `request_sources`, how a title was asked for (`name`, `link`), the first lookup created after migration 1: it's
      in schema.ADDED_LOOKUPS, not schema.LOOKUPS, which migration 1 builds and seeds from seed.json;
    - `titles.requested_via`, NULL on every existing row (no back-fill: NULL means "before the column");
    - `events`, an event's listing ids, when it has a listing (a stand-up special TMDB lists), and its format label
      (as `shows` holds a show's: one-off or series);
    - `owner_requests`, the database's record of what the owner asked for (owned by store.owner_requests);
    - the `episodes_kind` trigger recreated (not the table) so an episode may belong to a show or an event."""
    _add_lookup_row(conn, "title_kinds", "event")
    _add_lookup_row(conn, "match_methods", "hand-link")
    _add_lookup_row(conn, "value_sources", "hand-link")
    conn.execute("CREATE TABLE request_sources (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, "
                 "sort INTEGER NOT NULL DEFAULT 0) STRICT")
    conn.executemany("INSERT INTO request_sources (name, sort) VALUES (?, ?)", [("name", 1), ("link", 2)])
    conn.execute("ALTER TABLE titles ADD COLUMN requested_via INTEGER REFERENCES request_sources (id)")
    conn.execute("""CREATE TABLE events (
        title_id      INTEGER PRIMARY KEY REFERENCES titles (id),
        tmdb_movie_id INTEGER,
        tmdb_tv_id    INTEGER,
        tvmaze_id     INTEGER,
        matched       TEXT,
        format_id        INTEGER REFERENCES formats (id),
        format_source_id INTEGER REFERENCES value_sources (id)
    ) STRICT""")
    conn.execute("CREATE TRIGGER events_kind BEFORE INSERT ON events "
                 "WHEN (SELECT k.name FROM titles t JOIN title_kinds k ON k.id = t.kind_id WHERE t.id = NEW.title_id) "
                 "IS NOT 'event' BEGIN SELECT RAISE(ABORT, 'an events row needs a title of kind event'); END")
    conn.execute("DROP TRIGGER episodes_kind")
    conn.execute("CREATE TRIGGER episodes_kind BEFORE INSERT ON episodes "
                 "WHEN (SELECT k.name FROM titles t JOIN title_kinds k ON k.id = t.kind_id WHERE t.id = NEW.show_id) "
                 "NOT IN ('show', 'event') BEGIN SELECT RAISE(ABORT, 'an episode needs a show or an event'); END")
    conn.execute("""CREATE TABLE owner_requests (
        id       INTEGER PRIMARY KEY,
        made_at  TEXT NOT NULL,
        via_id   INTEGER NOT NULL REFERENCES request_sources (id),
        request  TEXT NOT NULL,
        title_id INTEGER REFERENCES titles (id),
        copy_id  INTEGER REFERENCES copies (id),
        outcome  TEXT NOT NULL CHECK (outcome IN ('added', 'held'))
    ) STRICT""")
    conn.execute("CREATE INDEX owner_requests_by_title ON owner_requests (title_id)")


# ---------- migration 7: seed wikipedia_link from programmes.json (enrichment-display R5.3) ----------
# A one-off, confirmed correction, and the ONLY reader of the legacy file for this. It fills titles.wikipedia_link
# (the column added by migration 4) where it is NULL, matching a title's name to an entry's by name_key. It runs
# last, after the schema columns and the other back-fills. Shows the file does not match, and every film, get their
# link later from `enrich`. Nothing ongoing reads programmes.json for links.

def _name_key(name):
    """How names are compared, folded here so the store reaches nothing above it (it mirrors library.text.name_key:
    accents and apostrophes dropped, case and punctuation folded). A one-off correction's own small helper."""
    folded = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    folded = re.sub(r"['\u2019\u2018`]", "", folded)
    return re.sub(r"[^a-z0-9]+", " ", folded.lower().replace("&", "and")).strip()


def legacy_programmes():
    """Where the retired popular-programme list was (retire-programmes-json R5): read only by migrations 7 and 11, and
    gone now, so on a database that still needs them they find nothing and do nothing (R5.2)."""
    from ..config import ROOT
    return ROOT / "catalogue" / "programmes.json"


def _programme_links():
    """`{name_key: link}` from the legacy catalogue/programmes.json: the last entry wins if two fold to one name.
    Reads the file once, here only; {} once it has gone."""
    from ..config import load_json
    return {_name_key(p["name"]): p["link"] for p in load_json(legacy_programmes(), [])
            if p.get("name") and p.get("link")}


def _link_matches(conn):
    """The titles whose `wikipedia_link` is NULL and whose name matches a programmes.json entry: `[(id, name, link)]`.
    Done in code because the match folds accents and punctuation, which SQL can't do."""
    links = _programme_links()
    out = []
    for tid, name in conn.execute("SELECT id, name FROM titles WHERE wikipedia_link IS NULL"):
        link = links.get(_name_key(name))
        if link:
            out.append((tid, name, link))
    return out


def _seed_links(conn):
    for tid, _name, link in _link_matches(conn):
        conn.execute("UPDATE titles SET wikipedia_link = ? WHERE id = ?", (link, tid))


def _run_locks(conn):
    """write-lock spec, design 1: a run guard per command (different commands run together; one run per command), in
    place of the one database-wide write_lock row. Nothing is copied: migrate-schema runs only when nothing else
    does."""
    conn.execute("CREATE TABLE run_locks (command TEXT PRIMARY KEY, pid INTEGER NOT NULL, host TEXT NOT NULL, "
                 "since TEXT NOT NULL) STRICT")
    conn.execute("DROP TABLE IF EXISTS write_lock")


def _title_values(conn):
    """title-values spec, design 1: the owner's values on a title (one row per title and field), and listing pins by
    name. Empty: migration 18 fills them."""
    fields = "', '".join(("genres", "genres+", "genres-", "subjects", "rating", "first_shown_on", "countries", "format",
                          "animated", "audience", "seasons", "special"))
    conn.execute(f"""CREATE TABLE title_values (
        title_id   INTEGER NOT NULL REFERENCES titles(id),
        field      TEXT NOT NULL CHECK (field IN ('{fields}')),
        value      TEXT NOT NULL CHECK (json_valid(value)),
        source_id  INTEGER NOT NULL REFERENCES value_sources(id),
        set_at     TEXT NOT NULL,
        request_id INTEGER REFERENCES owner_requests(id),
        note       TEXT,
        PRIMARY KEY (title_id, field)) STRICT""")
    conn.execute("""CREATE TABLE name_pins (
        name_key   TEXT NOT NULL,
        service    TEXT NOT NULL CHECK (service IN ('tvmaze', 'tmdb')),
        listing_id INTEGER,
        note       TEXT,
        PRIMARY KEY (name_key, service)) STRICT""")


def _wikipedia_value(conn):
    """The owner's Wikipedia link as one of a title's values (title-values, the Titles page): set (or "" for none) it
    stays, and `enrich` leaves the title alone. SQLite can't change a CHECK, so the table is rebuilt with the wider
    list and its rows copied across unchanged."""
    fields = "', '".join(("genres", "genres+", "genres-", "subjects", "rating", "first_shown_on", "countries", "format",
                          "animated", "audience", "seasons", "special", "wikipedia_link"))
    conn.execute(f"""CREATE TABLE title_values_new (
        title_id   INTEGER NOT NULL REFERENCES titles(id),
        field      TEXT NOT NULL CHECK (field IN ('{fields}')),
        value      TEXT NOT NULL CHECK (json_valid(value)),
        source_id  INTEGER NOT NULL REFERENCES value_sources(id),
        set_at     TEXT NOT NULL,
        request_id INTEGER REFERENCES owner_requests(id),
        note       TEXT,
        PRIMARY KEY (title_id, field)) STRICT""")
    conn.execute("INSERT INTO title_values_new SELECT title_id, field, value, source_id, set_at, request_id, note "
                 "FROM title_values")
    conn.execute("DROP TABLE title_values")
    conn.execute("ALTER TABLE title_values_new RENAME TO title_values")


def _upload_excludes(conn):
    """upload-excludes design 1: the owner's excludes, keyed by archive.org identifier (an upload may be excluded before
    it is ever fetched, so no foreign key). Empty: migration 22 fills it."""
    conn.execute("""CREATE TABLE upload_excludes (
        identifier TEXT PRIMARY KEY CHECK (length(trim(identifier)) > 0),
        reason     TEXT NOT NULL CHECK (length(trim(reason)) > 0),
        source     TEXT NOT NULL CHECK (source IN ('hand', 'file')),
        set_at     TEXT NOT NULL,
        note       TEXT) STRICT""")


def _rewind_video(conn):
    """rewind-video design 2: the video shop's tables, both empty. `trailers` holds a trailer file and the film it
    advertises (with no foreign key to `titles`: a trailer's film is matched to a held title by TMDB id when it's
    read, so deleting a title never trips over it); `vhs_shelves` the weeks planned, by title key for the same
    reason (a shelved film that's later retired leaves its past weeks as they were)."""
    conn.execute("INSERT OR IGNORE INTO media_kinds (name, sort) VALUES ('trailer', 5)")
    conn.execute("""CREATE TABLE trailers (
        media_file_id INTEGER PRIMARY KEY REFERENCES media_files (id),
        film_tmdb_id  INTEGER,
        film_name     TEXT NOT NULL CHECK (length(trim(film_name)) > 0),
        film_year     INTEGER NOT NULL,
        rating_id     INTEGER NOT NULL REFERENCES ratings (id),
        rating_source TEXT NOT NULL CHECK (rating_source IN ('title', 'tmdb-gb', 'tmdb-us', 'unknown'))) STRICT""")
    conn.execute("""CREATE TABLE vhs_shelves (
        week_start TEXT NOT NULL,
        rating_id  INTEGER NOT NULL REFERENCES ratings (id),
        position   INTEGER NOT NULL CHECK (position >= 0),
        title_key  TEXT NOT NULL CHECK (length(trim(title_key)) > 0),
        cycle      INTEGER NOT NULL CHECK (cycle >= 0),
        PRIMARY KEY (week_start, rating_id, position)) STRICT""")


def _after_watershed(conn):
    """retire-hand-lists R1, R4.1: the owner's "made for after the watershed" as one of a title's values. SQLite can't
    change a CHECK, so the table is rebuilt with the wider list and its rows copied across unchanged (as 19 did)."""
    fields = "', '".join(("genres", "genres+", "genres-", "subjects", "rating", "first_shown_on", "countries", "format",
                          "animated", "audience", "seasons", "special", "after_watershed", "wikipedia_link"))
    conn.execute(f"""CREATE TABLE title_values_new (
        title_id   INTEGER NOT NULL REFERENCES titles(id),
        field      TEXT NOT NULL CHECK (field IN ('{fields}')),
        value      TEXT NOT NULL CHECK (json_valid(value)),
        source_id  INTEGER NOT NULL REFERENCES value_sources(id),
        set_at     TEXT NOT NULL,
        request_id INTEGER REFERENCES owner_requests(id),
        note       TEXT,
        PRIMARY KEY (title_id, field)) STRICT""")
    conn.execute("INSERT INTO title_values_new SELECT title_id, field, value, source_id, set_at, request_id, note "
                 "FROM title_values")
    conn.execute("DROP TABLE title_values")
    conn.execute("ALTER TABLE title_values_new RENAME TO title_values")


def _item_source(conn):
    """item-links R3.2: a whole archive.org item added from the Titles page is recorded as a request `via` item."""
    conn.execute("INSERT OR IGNORE INTO request_sources (name, sort) VALUES ('item', 3)")


def _seed_links_plan(conn):
    if "wikipedia_link" not in {r[1] for r in conn.execute("PRAGMA table_info(titles)")}:
        # Shown before migration 4 (which adds the column) has run: it will add it empty, then this fills it.
        n = len(_programme_links())
        return (f"After migration 4 adds titles.wikipedia_link (empty), this would fill it from catalogue/"
                f"programmes.json ({n} entries) for every title whose folded name matches one. Only NULL links are "
                "filled; reversible by clearing wikipedia_link for the filled titles. Run with --yes to see the exact "
                "counts and a sample (the column must exist first).")
    if not _programme_links():
        return "catalogue/programmes.json is gone: nothing to seed (the migration records itself and stops)."
    matches = _link_matches(conn)
    empty = conn.execute("SELECT COUNT(*) FROM titles WHERE wikipedia_link IS NULL").fetchone()[0]
    lines = [f"{len(matches)} titles would get a Wikipedia link from catalogue/programmes.json (of {empty} with none; "
             f"{len(_programme_links())} entries in the file). Only NULL links are filled; nothing already set is "
             "touched. Reversible: clear wikipedia_link for these titles.",
             "", "A sample of what would be filled (before: NULL):"]
    for _tid, name, link in matches[:8]:
        lines.append(f"  {name}  ->  {link}")
    unmatched = empty - len(matches)
    lines.append(f"\n{unmatched} titles with no link would match nothing in the file (they get theirs from `enrich`).")
    return "\n".join(lines)


# ---------- migration 12: three shows given the wrong programme's list entry (retire-programmes-json proposal A) ----------
# The retired list named Trust, Finders Keepers and Space Cadets twice each. Readers always took a name's later entry,
# so migration 11 did too, but for these three that entry is a different programme from the show. This puts the
# fitting entry on each, its values copied from the retired file (`git show d70da58:catalogue/programmes.json`).
# Targeted: a row changes only if the show holds exactly the wrong entry (by its years), so it is idempotent and
# never touches a row anyone has changed since. Confirmed by the owner, 5 Nov 2026.

_FITTING_ENTRIES = {
    # title key: (the wrong entry's start year, the fitting entry)
    "tvmaze:19741": (1999, {
        "channel": "BBC One", "kids": 0, "views": 1646, "page": "Trust (British TV series)", "start": 2003, "end": 2003,
        "summary": "Trust is a British television legal drama, produced, written and created by Simon Block, and "
                   "broadcast on BBC One from 9 January until 13 February 2003. The series starred Robson Green, with "
                   "Sarah Parish, Neil Stuke, Chiwetel Ejiofor, Eva Birthistle and Ian McShane. Only one series was "
                   "made before the programme was decommissioned by the BBC…"}),
    "tvmaze:23773": (1981, {
        "channel": "ITV", "kids": 1, "views": 1787, "page": "Finders Keepers (1991 game show)", "start": 1991,
        "end": 1996,
        "summary": "Finders Keepers is a British children's game show based on the original American format of the same "
                   "name. It was originally broadcast on ITV between 12 April 1991 and 6 August 1996, hosted by Neil "
                   "Buchanan. It was then revived from 6 January to 14 April 2006, hosted by Jeff Brazier."}),
    "tvmaze:24945": (1997, {
        "channel": "Channel 4", "kids": 0, "views": 2485, "page": "Space Cadets (TV series)", "start": 2005,
        "end": 2005,
        "summary": "Space Cadets is a British television programme made by Zeppotron (a division of Endemol UK) for "
                   "Channel 4. Presented by Johnny Vaughan, it was aired across ten consecutive nights from 7 to 16 "
                   "December 2005…"}),
}


def _wrong_entries(conn):
    """The shows of _FITTING_ENTRIES that still hold the wrong entry: [(title_id, key, name, held, fitting)]. None
    where there is no wikipedia_entries table (a file recorded past migration 10 without it: nothing to correct)."""
    out = []
    if "wikipedia_entries" not in tables(conn):
        return out
    for key, (wrong_start, fitting) in _FITTING_ENTRIES.items():
        row = conn.execute("SELECT w.title_id, t.name, w.channel, w.start_year, w.end_year, w.views FROM "
                           "wikipedia_entries w JOIN titles t ON t.id = w.title_id WHERE t.key = ? AND w.start_year = ?",
                           (key, wrong_start)).fetchone()
        if row:
            out.append((row[0], key, row[1], row[2:], fitting))
    return out


def _fit_entries(conn):
    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    for tid, _key, _name, _held, e in _wrong_entries(conn):
        conn.execute("UPDATE wikipedia_entries SET channel = ?, kids = ?, views = ?, page = ?, summary = ?, "
                     "start_year = ?, end_year = ?, seeded_at = ? WHERE title_id = ?",
                     (e["channel"], e["kids"], e["views"], e["page"], e["summary"], e["start"], e["end"], stamp, tid))


def _fit_entries_plan(conn):
    if "wikipedia_entries" not in tables(conn):
        return "After migration 10 adds wikipedia_entries and 11 fills it, this corrects up to 3 shows' entries."
    found = _wrong_entries(conn)
    lines = [f"{len(found)} of 3 shows hold another programme's list entry and would get the fitting one (only the "
             "wikipedia_entries row changes; retag them afterwards to carry it into their labels):"]
    for _tid, key, name, (channel, start, end, views), e in found:
        lines.append(f"  {name} ({key}): {channel} {start}-{end}, {views} views  ->  {e['channel']} "
                     f"{e['start']}-{e['end']}, {e['views']} views")
    return "\n".join(lines)


# ---------- migration 14: the views rebuilt from the schema ----------
# A view keeps the SQL it was created with. `usable_copies` on a database built before migration 9 has no
# `c.wrong_reason IS NULL`, so every view over it (episode_availability, title_availability, season_figures) counted
# copies marked wrong as usable, while the Python pick left them out. Dropping and recreating every view from
# store.views.VIEWS (the schema's) makes the database's views the schema's again. Idempotent; undone by restoring
# the backup.

def _rebuild_views(conn):
    statements = view_statements()
    for name, _sql in reversed(statements):
        conn.execute(f"DROP VIEW IF EXISTS {name}")
    for _name, sql in statements:
        conn.execute(sql)


_FIGURES = [
    ("usable copies", "SELECT COUNT(*) FROM usable_copies"),
    ("episodes with a usable copy", "SELECT COUNT(*) FROM episode_availability WHERE usable > 0"),
    ("episodes with copies but none usable", "SELECT COUNT(*) FROM episode_availability WHERE copies > 0 AND usable = 0"),
    ("titles available", "SELECT COUNT(*) FROM title_availability WHERE available"),
    ("regular episodes available (season_figures)", "SELECT IFNULL(SUM(episodes_available), 0) FROM season_figures"),
]
_TITLE_FIGURES = ("SELECT t.id, t.name, a.episodes_available, a.available FROM title_availability a "
                  "JOIN titles t ON t.id = a.title_id")


def _rebuild_views_plan(conn):
    """Before/after counts: the rebuild is tried inside a transaction that is rolled back, so the 'after' figures
    are the rebuilt views' own, read from this database."""
    if "wrong_reason" not in {r[1] for r in conn.execute("PRAGMA table_info(copies)")}:
        return "After migration 9 adds copies.wrong_reason, this rebuilds the views so usable_copies reads it."
    marked = conn.execute("SELECT COUNT(*) FROM copies WHERE replaced_by IS NULL AND wrong_reason IS NOT NULL"
                          ).fetchone()[0]
    before = [conn.execute(q).fetchone()[0] for _label, q in _FIGURES]
    titles_before = {tid: (eps, avail) for tid, _name, eps, avail in conn.execute(_TITLE_FIGURES)}
    conn.execute("BEGIN")
    try:
        _rebuild_views(conn)
        after = [conn.execute(q).fetchone()[0] for _label, q in _FIGURES]
        titles_after = {tid: (name, eps, avail) for tid, name, eps, avail in conn.execute(_TITLE_FIGURES)}
    finally:
        conn.execute("ROLLBACK")
    changed = sorted(((name, titles_before[tid], (eps, avail)) for tid, (name, eps, avail) in titles_after.items()
                      if titles_before.get(tid) != (eps, avail)), key=lambda c: c[1][0] - c[2][0], reverse=True)
    lines = [f"{marked} live copies are marked wrong. No stored row changes; the views are dropped and recreated from "
             "the schema, so these copies stop counting as usable. Undone by restoring the backup.", "",
             "Figure: before -> after"]
    lines += [f"  {label}: {b} -> {a}" for (label, _q), b, a in zip(_FIGURES, before, after)]
    lines.append(f"\n{len(changed)} titles' figures change (regular episodes available, available at all); "
                 "the most first:")
    for name, (eps_b, avail_b), (eps_a, avail_a) in changed[:15]:
        lines.append(f"  {name}: {eps_b} -> {eps_a} episodes" + ("" if avail_b == avail_a else
                                                              f", available {bool(avail_b)} -> {bool(avail_a)}"))
    return "\n".join(lines)


# ---------- migration 25: an event's files named by the event and who played ----------
# A file added by link was saved with no title and no chapters, and the channel's cards and the guide read the
# chapter's title: every event's night showed as a blank. A new link now names its file (link_request.file_names); this
# names the files already held the same way, from stored data alone: the file's title is the event's name, and its one
# chapter is {at 0, the event's name, episode: who played (the episode's title)}. Only a file with no title and no
# chapters, whose live copies are all on one event's one episode, is touched. Undone by restoring the backup.

_EVENT_FILES = """
SELECT mf.id, MIN(t.name), MIN(e.title), mf.file_name
FROM media_files mf
JOIN copies c ON c.media_file_id = mf.id AND c.replaced_by IS NULL
JOIN titles t ON t.id = c.title_id
JOIN title_kinds k ON k.id = t.kind_id
LEFT JOIN episodes e ON e.id = c.episode_id
WHERE mf.title IS NULL AND (mf.chapters IS NULL OR mf.chapters IN ('', '[]'))
GROUP BY mf.id
HAVING MIN(k.name) = 'event' AND MAX(k.name) = 'event' AND COUNT(DISTINCT c.title_id) = 1
   AND COUNT(DISTINCT IFNULL(c.episode_id, -1)) = 1
ORDER BY MIN(t.name), MIN(e.aired), mf.id
"""


def _event_file_names(conn):
    """[(file id, event name, chapter list, file name)] for the event files to name."""
    out = []
    for fid, name, who, file_name in conn.execute(_EVENT_FILES):
        chapter = {"at": 0, "title": name, **({"episode": who} if who else {})}
        out.append((fid, name, [chapter], file_name))
    return out


def _name_event_files(conn):
    exact = conn.execute("SELECT id FROM timings WHERE name = 'exact'").fetchone()
    for fid, name, chapters, _file in _event_file_names(conn):
        conn.execute("UPDATE media_files SET title = ?, chapters = ?, timing_id = IFNULL(timing_id, ?) WHERE id = ?",
                     (name, json.dumps(chapters, ensure_ascii=False), exact[0] if exact else None, fid))


def _name_event_files_plan(conn):
    found = _event_file_names(conn)
    events = sorted({name for _fid, name, _ch, _f in found})
    lines = [f"{len(found)} event files across {len(events)} events have no title and no chapters, so the channel's "
             "cards and the guide show them blank. Each gets the event's name as its title and one chapter: the "
             "event's name, with who played (its episode's title) as the episode. Nothing else changes; files with a "
             "title or chapters already are left alone. Run `schedule` afterwards. Undone by restoring the backup.",
             "", "A sample (file: title, chapter):"]
    seen = set()
    for _fid, name, chapters, file_name in found:   # one per event, then stop at 12
        if name in seen or len(seen) >= 12:
            continue
        seen.add(name)
        lines.append(f"  {file_name}\n    title NULL -> {name!r}; chapters [] -> {json.dumps(chapters, ensure_ascii=False)}")
    return "\n".join(lines)


# ---------- migration 26: the wrestling events grouped under their promotion ----------
# Each pay-per-view was added as an event of its own ("SummerSlam", "Backlash"), so each looked for its own Wikipedia
# page by name and many found the wrong one (Backlash the engineering term, No Way Out the 1987 film). The owner's
# naming (11 Nov 2026) follows football and racing: the event is the promotion, as the FA Cup Final or Formula One is,
# and each night is an episode by its own name, as "England vs Argentina" or "Monaco Grand Prix" is ("SummerSlam
# 2001"). The promotion was the WWF until it was renamed WWE on 6 May 2002: each night goes under the name it had.
# From stored data alone: the episodes, their copies and the owner's requests move to the new title (episode and copy
# ids kept, so nothing about a copy changes), the episodes numbered by date; the old titles, their labels and values
# go. The new titles carry the owner's values most of the old ones had, and the WWE's Wikipedia page as a value of the
# owner's, so enrich never looks "WWF" up by name. `tag` the two titles afterwards. Undone by restoring the backup.

_PROMOTIONS = (("WWF", "event:wwf", None, "2002-05-06"), ("WWE", "event:wwe", "2002-05-06", None))
_PROMOTION_LINK = "https://en.wikipedia.org/wiki/WWE"
_WRESTLING = """SELECT t.id FROM titles t JOIN title_kinds k ON k.id = t.kind_id JOIN title_genres tg ON tg.title_id = t.id
JOIN genres g ON g.id = tg.genre_id WHERE k.name = 'event' AND g.name = 'Pro Wrestling' AND t.key NOT IN (?, ?)"""


def _promotion_of(aired):
    """The promotion's name (as `_PROMOTIONS`) on a night's date; an undated night is the first's."""
    for name, _key, start, end in _PROMOTIONS:
        if (start is None or (aired or "") >= start) and (end is None or (aired or "") < end):
            return name
    return _PROMOTIONS[0][0]


def _wrestling_titles(conn):
    if "events" not in tables(conn):
        return []
    return [r[0] for r in conn.execute(_WRESTLING, [k for _n, k, _s, _e in _PROMOTIONS])]


def _wrestling_nights(conn):
    """{promotion name: [(episode id, old title name, who, aired)]} for every wrestling event's night, by date."""
    ids = _wrestling_titles(conn)
    out = {}
    if not ids:
        return out
    marks = ",".join("?" * len(ids))
    for eid, name, who, aired in conn.execute(
            f"SELECT e.id, t.name, e.title, e.aired FROM episodes e JOIN titles t ON t.id = e.show_id "
            f"WHERE e.show_id IN ({marks}) ORDER BY IFNULL(e.aired, '9999'), e.id", ids):
        out.setdefault(_promotion_of(aired), []).append((eid, name, who, aired))
    return out


def _common_values(conn, ids):
    """{field: value as stored} of the owner's values most of these titles share (the first seen on a tie)."""
    counts = {}
    marks = ",".join("?" * len(ids))
    for field, value in conn.execute(f"SELECT field, value FROM title_values WHERE title_id IN ({marks}) "
                                     "ORDER BY title_id", ids):
        counts.setdefault(field, {}).setdefault(value, 0)
        counts[field][value] += 1
    return {f: max(vs, key=vs.get) for f, vs in counts.items() if f != "wikipedia_link"}


def _group_wrestling(conn):
    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    old = _wrestling_titles(conn)
    if not old:
        return
    nights = _wrestling_nights(conn)
    marks = ",".join("?" * len(old))
    values = _common_values(conn, old)
    event_kind = conn.execute("SELECT id FROM title_kinds WHERE name = 'event'").fetchone()[0]
    hand = conn.execute("SELECT id FROM value_sources WHERE name = 'hand'").fetchone()[0]
    hand_link = conn.execute("SELECT id FROM value_sources WHERE name = 'hand-link'").fetchone()[0]
    first = conn.execute(f"SELECT MIN(requested_at), MAX(requested_via) FROM titles WHERE id IN ({marks})", old).fetchone()
    form = conn.execute(f"SELECT format_id, format_source_id FROM events WHERE title_id IN ({marks}) "
                        "AND format_id IS NOT NULL LIMIT 1", old).fetchone() or (None, None)
    for name, key, _start, _end in _PROMOTIONS:
        mine = nights.get(name)
        if not mine:
            continue
        row = conn.execute("SELECT id FROM titles WHERE key = ?", (key,)).fetchone()
        if row is None:
            year = min((int(a[:4]) for *_x, a in mine if a), default=None)
            tid = conn.execute(
                "INSERT INTO titles (key, kind_id, name, year, language, origin, requested_at, requested_as, "
                "requested_via, resolve_version, wikipedia_link) VALUES (?, ?, ?, ?, 'English', 'requested', ?, ?, ?, "
                "'1', ?)", (key, event_kind, name, year, first[0], name.lower(), first[1], _PROMOTION_LINK)).lastrowid
            conn.execute("INSERT INTO events (title_id, format_id, format_source_id) VALUES (?, ?, ?)", (tid, *form))
        else:
            tid = row[0]
        for field, value in values.items():
            conn.execute("INSERT OR IGNORE INTO title_values (title_id, field, value, source_id, set_at, note) "
                         "VALUES (?, ?, ?, ?, ?, ?)", (tid, field, value, hand_link, stamp,
                                                       "carried over from the separate wrestling events"))
        conn.execute("INSERT OR REPLACE INTO title_values (title_id, field, value, source_id, set_at, note) "
                     "VALUES (?, 'wikipedia_link', ?, ?, ?, ?)", (tid, json.dumps(_PROMOTION_LINK), hand, stamp,
                                                                  "the promotion's page, not one found by its name"))
        for eid, *_rest in mine:
            conn.execute("UPDATE episodes SET show_id = ?, season_number = 1, episode_number = ? WHERE id = ?",
                         (tid, -100000 - eid, eid))
            conn.execute("UPDATE copies SET title_id = ?, season_number = 1 WHERE episode_id = ?", (tid, eid))
            conn.execute("UPDATE owner_requests SET title_id = ? WHERE copy_id IN "
                         "(SELECT id FROM copies WHERE episode_id = ?)", (tid, eid))
        # every night of the title numbered by date (held ones too), two passes so no two share a number
        held = conn.execute("SELECT id FROM episodes WHERE show_id = ? ORDER BY IFNULL(aired, '9999'), id",
                            (tid,)).fetchall()
        for i, (eid,) in enumerate(held, 1):
            conn.execute("UPDATE episodes SET episode_number = ? WHERE id = ?", (-i, eid))
        conn.execute("UPDATE episodes SET episode_number = -episode_number WHERE show_id = ?", (tid,))
    conn.execute(f"UPDATE owner_requests SET title_id = NULL WHERE title_id IN ({marks})", old)   # (kept as history)
    for table in ("title_values", "title_genres", "title_countries", "title_dayparts", "title_seasonal", "events"):
        if table in tables(conn):
            conn.execute(f"DELETE FROM {table} WHERE title_id IN ({marks})", old)
    left = conn.execute(f"SELECT (SELECT COUNT(*) FROM episodes WHERE show_id IN ({marks})) + "
                        f"(SELECT COUNT(*) FROM copies WHERE title_id IN ({marks}))", old + old).fetchone()[0]
    if left:   # (the migration's transaction rolls back)
        raise RuntimeError(f"{left} episodes or copies were left on the old wrestling titles: nothing changed")
    conn.execute(f"DELETE FROM titles WHERE id IN ({marks})", old)


def _group_wrestling_plan(conn):
    nights = _wrestling_nights(conn)
    if not nights:
        return "No separate wrestling events are held: nothing to group."
    old = sorted({n for ns in nights.values() for _e, n, _w, _a in ns})
    eids = [e for ns in nights.values() for e, *_r in ns]
    copies_n = conn.execute(f"SELECT COUNT(*) FROM copies WHERE episode_id IN ({','.join('?' * len(eids))})",
                            eids).fetchone()[0]
    groups = " and ".join(f"{name} ({len(nights[name])} nights)" for name, *_r in _PROMOTIONS if name in nights)
    lines = [f"{len(old)} wrestling events become {groups}: {len(eids)} episodes and {copies_n} copies move, keeping "
             f"their ids, numbered by date. The {len(old)} old titles, their labels, values and Wikipedia links go "
             f"({', '.join(old)}). Each new title takes the owner's values most of the old ones had, and "
             f"{_PROMOTION_LINK} as its Wikipedia link (the owner's). Run `tag` on WWF and WWE, then `schedule`. "
             "Undone by restoring the backup.", "", "Title: night as it was -> as it will be (a sample):"]
    for name, *_r in _PROMOTIONS:
        ns = nights.get(name, [])
        for _e, was, who, aired in (ns if len(ns) <= 6 else ns[:3] + ns[-2:]):
            lines.append(f"  {was}: {who} ({aired})  ->  {name}: {who}")
    return "\n".join(lines)


# ---------- migration 27: event files renamed after their event as it is now ----------
# Migration 25 named each event file after its event as it was then ("SummerSlam"); migration 26 moved those nights to
# WWF and WWE but left the files' names, so the cards still said "SummerSlam". Every file added by link to an event
# (method hand-link, its live copies all on one event's one episode) is named again from its event and episode as
# stored now, as link_request.file_names names a new one; a file already named so is left alone. Undone by restoring
# the backup.

_EVENT_FILE_NAMES = """
SELECT mf.id, mf.file_name, mf.title, mf.chapters, MIN(t.name), MIN(e.title)
FROM media_files mf
JOIN copies c ON c.media_file_id = mf.id AND c.replaced_by IS NULL
JOIN titles t ON t.id = c.title_id
JOIN title_kinds k ON k.id = t.kind_id
JOIN match_methods m ON m.id = c.method_id
LEFT JOIN episodes e ON e.id = c.episode_id
GROUP BY mf.id
HAVING MIN(k.name) = 'event' AND MAX(k.name) = 'event' AND MIN(m.name) = 'hand-link' AND MAX(m.name) = 'hand-link'
   AND COUNT(DISTINCT c.title_id) = 1 AND COUNT(DISTINCT IFNULL(c.episode_id, -1)) = 1
ORDER BY MIN(t.name), MIN(e.aired), mf.id
"""


def _stale_event_files(conn):
    """[(file id, file name, (title, chapters) as stored, (title, chapters) wanted)] for the event files to rename."""
    out = []
    for fid, file_name, title, chapters, name, who in conn.execute(_EVENT_FILE_NAMES):
        wanted = [{"at": 0, "title": name, **({"episode": who} if who else {})}]
        held = json.loads(chapters) if chapters else []
        if (title, held) != (name, wanted):
            out.append((fid, file_name, (title, held), (name, wanted)))
    return out


def _rename_event_files(conn):
    for fid, _file, _was, (name, chapters) in _stale_event_files(conn):
        conn.execute("UPDATE media_files SET title = ?, chapters = ? WHERE id = ?",
                     (name, json.dumps(chapters, ensure_ascii=False), fid))


def _rename_event_files_plan(conn):
    found = _stale_event_files(conn)
    lines = [f"{len(found)} event files added by link carry a name their event no longer has; each is named again "
             "from its event and episode as stored now (the cards and the guide read it). Nothing else changes. Run "
             "`schedule` afterwards. Undone by restoring the backup.", "", "A sample (file: was -> will be):"]
    for _fid, file_name, (title, held), (name, wanted) in found[:4] + found[-3:] if len(found) > 7 else found:
        lines.append(f"  {file_name}: {title!r} {json.dumps(held, ensure_ascii=False)}  ->  "
                     f"{name!r} {json.dumps(wanted, ensure_ascii=False)}")
    return "\n".join(lines)


# Two legacy films carry an upload's year, not their release year (found 16 Nov 2026 by reading all 956 stored films
# against their cached TMDB details; both are the right film): key -> (stored year, TMDB's release year)
FILM_YEARS = {"tmdb-film:16288": (1983, 1987),    # Creepshow 2, matched "far" from an upload dated 1983
              "tmdb-film:114609": (1978, 1976)}   # Death Rage


def _film_years_found(conn):
    """[(title id, key, name, stored, wanted)] for each FILM_YEARS film still at the year it was found with: one
    already corrected, changed by hand or gone is left alone."""
    out = []
    for key, (was, wanted) in FILM_YEARS.items():
        row = conn.execute("SELECT t.id, t.name, t.year, f.release_year FROM titles t JOIN films f ON f.title_id = t.id "
                           "WHERE t.key = ?", (key,)).fetchone()
        if row and was in (row[2], row[3]):
            out.append((row[0], key, row[1], was, wanted))
    return out


def _film_years(conn):
    for tid, _key, _name, was, wanted in _film_years_found(conn):
        conn.execute("UPDATE titles SET year = ? WHERE id = ? AND year = ?", (wanted, tid, was))
        conn.execute("UPDATE films SET release_year = ? WHERE title_id = ? AND release_year = ?", (wanted, tid, was))


def _film_years_plan(conn):
    found = _film_years_found(conn)
    lines = [f"{len(found)} films carry an upload's year, not their release year; each title's year and its film's "
             "release year become TMDB's. The film, its copies and its TMDB match don't change. Run `site`, "
             "`schedule` and `vhs-schedule` afterwards. Undone by restoring the backup.", ""]
    lines += [f"  {key} {name}: {was} -> {wanted}" for _tid, key, name, was, wanted in found]
    return "\n".join(lines)


# Three legacy films named after their archive.org upload by the retired `match`, rip tags and all (the
# archive-title-leak investigation, 16 Nov 2026): key -> (stored name, TMDB's title). No path today names a title
# from an upload, so these are the only ones.
LEAKED_NAMES = {"tmdb-film:1270315": ("Freezer Burn Dvdripxvid", "Freezer Burn"),
                "tmdb-film:42786": ("Kitten.With.A.Whip. . .Blu Ray.H264.AAC-RARBG", "Kitten with a Whip"),
                "tmdb-film:29193": ("The. Spanish. Prisoner. . DVD. Rip", "The Spanish Prisoner")}


def _leaked_names_found(conn):
    """[(title id, key, was, wanted)] for each LEAKED_NAMES film still under its leaked name: one renamed since is left
    alone."""
    out = []
    for key, (was, wanted) in LEAKED_NAMES.items():
        row = conn.execute("SELECT id FROM titles WHERE key = ? AND name = ?", (key, was)).fetchone()
        if row:
            out.append((row[0], key, was, wanted))
    return out


def _leaked_names(conn):
    for tid, _key, was, wanted in _leaked_names_found(conn):
        conn.execute("UPDATE titles SET name = ? WHERE id = ? AND name = ?", (wanted, tid, was))


def _leaked_names_plan(conn):
    found = _leaked_names_found(conn)
    lines = [f"{len(found)} films carry their archive.org upload's title as their name; each takes TMDB's title. The "
             "film, its year, copies and TMDB match don't change. Run `site`, `schedule` and `vhs-schedule` "
             "afterwards. Undone by restoring the backup.", ""]
    lines += [f"  {key}: {was!r} -> {wanted!r}" for _tid, key, was, wanted in found]
    return "\n".join(lines)


def _file_seconds(conn):
    """How long a file really runs, as ffmpeg measured it when `loudness` took its level (None: not measured since, or
    couldn't be read). A column only: files measured before it gain a length when they're measured again."""
    conn.execute("ALTER TABLE loudness ADD COLUMN file_seconds REAL")


# The files `loudness` couldn't read before it kept a file's length (migration 31): a level of None, measured (not
# estimated), on a live copy. A file far shorter than its listing fails that way (the sample starts past its end), so
# measuring these again is how the short ones measured before are found.
def _unread(conn):
    """The query for those files. A plan can be shown on a database older than the columns it reads (`file_seconds`
    comes with migration 31, `copies.wrong_reason` with 9); before them no file has a length and no copy is marked
    wrong, so each condition is simply left out."""
    def has(table, column):
        return any(r[1] == column for r in conn.execute(f"PRAGMA table_info({table})"))
    return ("SELECT f.id FROM media_files f JOIN loudness l ON l.media_file_id = f.id "
            "WHERE l.lufs IS NULL AND l.estimated = 0 AND f.loudness_check = 1 "
            + ("AND l.file_seconds IS NULL " if has("loudness", "file_seconds") else "")
            + "AND EXISTS (SELECT 1 FROM copies c WHERE c.media_file_id = f.id AND c.replaced_by IS NULL"
            + (" AND c.wrong_reason IS NULL" if has("copies", "wrong_reason") else "") + ")")


def _remeasure_unread(conn):
    conn.execute(f"UPDATE media_files SET loudness_check = 0 WHERE id IN ({_unread(conn)})")


def _remeasure_unread_plan(conn):
    unread = _unread(conn)
    n = conn.execute(f"SELECT COUNT(*) FROM ({unread})").fetchone()[0]
    sample = conn.execute(
        f"SELECT a.identifier, f.file_name, f.duration FROM media_files f JOIN archive_items a ON a.id = f.item_id "
        f"WHERE f.id IN ({unread}) ORDER BY a.identifier LIMIT 5").fetchall()
    lines = [f"{n} files on live copies couldn't be read when `loudness` measured them, before it kept a file's "
             "length: each is queued to be measured again (`loudness_check` false). Nothing else changes now. The "
             "next `loudness` run measures them (an hour or two on your connection): a level where one can be read, "
             "the length, and a file far shorter than its listing marked broken (`short:`). Undone by restoring the "
             "backup.", "", "A sample:"]
    lines += [f"  {i}/{f} (listed {d or 0:.0f}s)" for i, f, d in sample]
    return "\n".join(lines)


MIGRATIONS = [
    Migration(1, "the schema: items and files, copies, the catalogue normalised, lookups, views", _built_new),
    # The additive schema-column migrations (2, 3, 4) run first, before any back-fill that reads those columns: for
    # any prefix applied in order to a fresh migration-1 database, every column a later migration reads already
    # exists. Migration 6's checks back-fill reads titles through store.titles.TITLE_SELECT, which selects
    # titles.wikipedia_link; that column is added by migration 4, which now runs first.
    Migration(2, "match method: sibling", _sibling_method),
    Migration(3, "media files: language and language_mismatch", _language_columns),
    Migration(4, "enrichment columns: episodes.summary, titles.wikipedia_link", _enrichment_columns),
    # 5 and 6 change stored data from stored data alone (no network); their apply/plan live in the library
    # (library.steps.backfill), supplied as hooks by services.migrate_schema (the store can't import the library).
    Migration(5, "back-fill file language from stored metadata", changes_data=True),
    Migration(6, "back-fill copy checks from stored data", changes_data=True),
    Migration(7, "seed wikipedia_link from programmes.json (where NULL)", _seed_links, changes_data=True,
              plan=_seed_links_plan),
    # 8 collapses the imported backlog to one live copy per episode and per film (title-matching R3.5, R4), the
    # one-copy-per-spot rule `plan_copies` enforces going forward. The keeper is the schedule/site pick, which the
    # store can't compute (it needs library.copies.pick), so its apply/plan live in the library
    # (library.steps.consolidate), supplied as a hook by services.migrate_schema.
    Migration(8, "consolidate the backlog to one copy per episode and per film", changes_data=True),
    # 9 adds copies.wrong_reason (a copy marked wrong for its title, wrong-copy-fallback R2): additive, NULL on every
    # row, like 3/4. It must land before migration 8 is applied to the live catalogue (R6.1): consolidation is safe
    # only when a keeper later found wrong can revive its displaced siblings.
    Migration(9, "copies: wrong_reason (a copy marked wrong for its title)", _wrong_column),
    # 10 and 11 move Wikipedia's popular-programme list (catalogue/programmes.json) into the database
    # (retire-programmes-json R1, R2). 10 is the table, additive and empty. 11 fills it, one entry per show, choosing
    # between same-name shows by years and network: that needs library.text.name_key and the network folding in
    # library.steps.tag, so its apply/plan live in the library (library.steps.wikipedia_seed), supplied as a hook.
    Migration(10, "wikipedia_entries: Wikipedia's popular-programme list, a row per show", _wikipedia_table),
    Migration(11, "seed wikipedia_entries from programmes.json, one entry per show", changes_data=True),
    Migration(12, "the fitting list entry for Trust, Finders Keepers and Space Cadets", _fit_entries,
              changes_data=True, plan=_fit_entries_plan),
    # 13 runs the sibling check over the imported copies, which came across with no family: a copy naming another
    # series sharing its title's name (TVmaze's) is marked wrong and its spot revived. The family is rebuilt with
    # library.steps.resolve and judged by screen, so its apply/plan live in the library
    # (library.steps.sibling_correction), supplied as a hook.
    Migration(13, "mark imported copies of another series sharing the name wrong", changes_data=True),
    # 14 rebuilds the views from store.views.VIEWS. A database built before migration 9 kept a `usable_copies`
    # without `c.wrong_reason IS NULL` (9 only added the column), so copies marked wrong still counted as usable in
    # every view over it. No stored row changes, but what availability and completeness report does: it waits for
    # --yes after its plan, like a correction.
    Migration(14, "views rebuilt from the schema (usable_copies leaves out copies marked wrong)", _rebuild_views,
              changes_data=True, plan=_rebuild_views_plan),
    # 15 is link-request's and the back office's schema (link-request design 2): additive only. Lookup rows (the
    # event kind, the hand-link method and value source), a new lookup (request_sources), titles.requested_via, the
    # events extension, owner_requests, and the episodes_kind trigger recreated to allow episodes on an event.
    Migration(15, "link requests: event kind and table, hand-link, request_sources, requested_via, owner_requests",
              _link_requests),
    Migration(16, "run guards: run_locks, a row per running command, in place of the one write_lock", _run_locks),
    Migration(17, "title_values and name_pins: the owner's own values on a title, and which listing a name means",
              _title_values),
    # 18 moves catalogue/corrections/titles.json and the owner's request values into 17's tables (title-values design
    # 6). Finding each entry's titles needs library.text.name_key and the value checks the library's, so its apply/plan
    # live in the library (library.steps.title_values_import), supplied as a hook.
    Migration(18, "move titles.json and the requests' values into title_values and name_pins", changes_data=True),
    Migration(19, "title_values takes wikipedia_link: the owner's Wikipedia link, kept from enrich",
              _wikipedia_value),
    Migration(20, "request_sources gains item: a whole archive.org item added from the Titles page", _item_source),
    Migration(21, "upload_excludes: the owner's \"never use this upload\", a row per archive.org identifier",
              _upload_excludes),
    # 22 moves catalogue/corrections/uploads.json's excludes into 21's table (upload-excludes design 3). Reading and
    # checking the file is the library's, so its apply/plan live there (library.steps.upload_excludes_import),
    # supplied as a hook.
    Migration(22, "move uploads.json's excludes into upload_excludes", changes_data=True),
    Migration(23, "title_values takes after_watershed: made for after the watershed, night only", _after_watershed),
    # 24 moves the after-watershed, soaps and news hand lists into title_values (retire-hand-lists R4.2). Working out
    # which values keep today's labels needs library.steps.tag, so its apply/plan live in the library
    # (library.steps.hand_lists_import), supplied as a hook.
    Migration(24, "move the after-watershed, soaps and news lists into title_values", changes_data=True),
    Migration(25, "name event files by the event and who played (they showed blank on the cards and guide)",
              _name_event_files, changes_data=True, plan=_name_event_files_plan),
    Migration(26, "group the wrestling events under their promotion, WWF then WWE, each night an episode",
              _group_wrestling, changes_data=True, plan=_group_wrestling_plan),
    Migration(27, "event files renamed after their event and episode as stored now (WWF, WWE)", _rename_event_files,
              changes_data=True, plan=_rename_event_files_plan),
    Migration(28, "Rewind Video: the trailer kind, trailers and vhs_shelves (the video shop's weeks)", _rewind_video),
    Migration(29, "Creepshow 2 and Death Rage take their release years (1987, 1976), not an upload's", _film_years,
              changes_data=True, plan=_film_years_plan),
    Migration(30, "three films named after their upload take TMDB's titles (Freezer Burn, Kitten with a Whip, "
                  "The Spanish Prisoner)", _leaked_names, changes_data=True, plan=_leaked_names_plan),
    Migration(31, "loudness keeps each file's measured length (file_seconds), so a file far shorter than its listing "
                  "is skipped", _file_seconds),
    Migration(32, "the files loudness couldn't read are queued to be measured again (finding short ones)",
              _remeasure_unread, changes_data=True, plan=_remeasure_unread_plan),
    # Migration(33, "…", apply, changes_data=…, plan=…),   <- the next change goes here
]
LATEST = MIGRATIONS[-1].number
assert [m.number for m in MIGRATIONS] == list(range(1, LATEST + 1)), "migrations must be numbered 1, 2, 3… in order"


def tables(conn):
    return {n for (n,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def is_this_schema(conn):
    have = tables(conn)
    return SCHEMA_TABLES <= have and any(t in have for t in LOCK_TABLES)


def _running(conn):
    """The commands running on this database right now ({command, pid, host, since}, a dead process's left out): the
    run guards (`run_locks`), or before migration 16 the one write lock. migrate-schema runs alone (write-lock R1.3).
    (Read here, not through store/lock.py, which imports this module.)"""
    from .processes import alive
    have, host = tables(conn), socket.gethostname()
    table = next((t for t in LOCK_TABLES if t in have), None)
    if table is None:
        return []
    rows = [dict(zip(("command", "pid", "host", "since"), r))
            for r in conn.execute(f"SELECT command, pid, host, since FROM {table}")]
    return [r for r in rows if r["host"] != host or alive(r["pid"])]


def applied(conn):
    """The numbers of the migrations this database has had."""
    return {n for (n,) in conn.execute("SELECT number FROM schema_migrations")}


def pending(conn):
    done = applied(conn)
    return [m for m in MIGRATIONS if m.number not in done]


def _apply_of(m, hooks):
    """The function that applies a migration: its own `apply`, or (for a data-changing one with none) the apply half
    of its hook. A data-changing migration with neither can't be run."""
    if m.apply is not None:
        return m.apply
    hook = (hooks or {}).get(m.number)
    if hook is None:
        raise CannotMigrate(f"migration {m.number} ({m.name}) needs a hook to run, and none was given")
    return hook[0]


def _plan_of(m, hooks):
    """The function that plans a migration (counts and a sample for --plan): its own `plan`, or the plan half of its
    hook, or None."""
    if m.plan is not None:
        return m.plan
    hook = (hooks or {}).get(m.number)
    return hook[1] if hook else None


def run(conn, migrations, hooks=None):
    """Apply these migrations in order, each in its own transaction, recording each. Stops at the first failure,
    leaving the database at the last one that succeeded. `hooks` supplies the apply for a data-changing migration
    whose evidence lives in the library (title-matching R6.8)."""
    for m in migrations:
        apply = _apply_of(m, hooks)
        conn.execute("BEGIN IMMEDIATE")
        try:
            apply(conn)
            conn.execute("INSERT INTO schema_migrations (number, name, applied_at) VALUES (?, ?, ?)",
                         (m.number, m.name, datetime.now(timezone.utc).replace(microsecond=0).isoformat()))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise


def bring_new_up_to_date(conn):
    """A database just built by `schema.open_new` holds migration 1: run the later migrations that change no stored
    data, and record the data-changing ones as applied without running them (a new file has nothing to correct)."""
    later = [m for m in MIGRATIONS if m.number > 1]
    run(conn, [m for m in later if not m.changes_data])
    for m in later:
        if m.changes_data:
            conn.execute("INSERT INTO schema_migrations (number, name, applied_at) VALUES (?, ?, ?)",
                         (m.number, m.name, datetime.now(timezone.utc).replace(microsecond=0).isoformat()))


def _guard(conn):
    """migrate-schema's own run guard, where the table for it exists (a database already at migration 16 or later):
    every writing command is refused while it's there. Returns whether it was taken."""
    if "run_locks" not in tables(conn):
        return False
    conn.execute("INSERT OR REPLACE INTO run_locks (command, pid, host, since) VALUES ('migrate-schema', ?, ?, ?)",
                 (os.getpid(), socket.gethostname(), datetime.now(timezone.utc).replace(microsecond=0).isoformat()))
    return True


def _unguard(conn, guarded):
    """Give migrate-schema's guard back (migration 16 may have just made the table, so it's looked for again)."""
    if "run_locks" in tables(conn):
        conn.execute("DELETE FROM run_locks WHERE command = 'migrate-schema' AND pid = ?", (os.getpid(),))


KEEP_BACKUPS = 3   # migrate-schema's own backups kept beside the database; `backup` keeps the longer history


def prune_backups(path, keep=KEEP_BACKUPS):
    """Remove all but the newest `keep` of migrate-schema's backups beside the database (`<stem>.<date>.backup<ext>`,
    with any `-wal`/`-shm` left beside them), oldest first. Returns what was removed."""
    path = Path(path)
    found = sorted(path.parent.glob(f"{path.stem}.*.backup{path.suffix}"), key=lambda p: p.stat().st_mtime,
                   reverse=True)
    gone = []
    for old in found[keep:]:
        for f in (old, old.with_name(old.name + "-wal"), old.with_name(old.name + "-shm")):
            if f.exists():
                f.unlink()
                gone.append(f)
    return gone


def backup(path, keep=KEEP_BACKUPS):
    """A consistent copy of the database beside it, dated (SQLite's backup, so the WAL is taken in too). Returns
    where it went. Never overwrites an earlier backup; once it's made, only the newest `keep` are kept (each is the
    whole database, about 600 MB, and they had piled up past 10 GB)."""
    path = Path(path)
    stamp = datetime.now().strftime("%Y-%m-%d")
    target = path.with_name(f"{path.stem}.{stamp}.backup{path.suffix}")
    n = 2
    while target.exists():
        target = path.with_name(f"{path.stem}.{stamp}-{n}.backup{path.suffix}")
        n += 1
    src = sqlite3.connect(path)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    prune_backups(path, keep)
    return target


def migrate_schema(path, show_plan=False, yes=False, out=sys.stderr, hooks=None):
    """The `migrate-schema` command: list what's pending; with `show_plan`, print each data-changing migration's
    plan and stop; otherwise back up and run them (data-changing ones only with `yes`). Returns the numbers run.
    `hooks` {number: (apply(conn), plan(conn))} supplies the apply/plan of a data-changing migration whose evidence
    lives in the library (title-matching R6.8)."""
    path = Path(path)
    if not path.exists():
        raise CannotMigrate(f"No database at {path} (build one with `import-legacy`)")
    conn = sqlite3.connect(path, timeout=60, isolation_level=None)
    try:
        if not is_this_schema(conn):
            raise CannotMigrate(f"{path} isn't this schema's database (it's built by `import-legacy`, not migrated)")
        conn.execute("PRAGMA foreign_keys=ON")
        waiting = pending(conn)
        if not waiting:
            print(f"Schema up to date (migration {LATEST}): {path}", file=out)
            return []
        running = [r for r in _running(conn) if not (r["pid"] == os.getpid() and r["host"] == socket.gethostname())]
        if running:   # (it runs alone: write-lock R1.3)
            raise CannotMigrate("`migrate-schema` must run alone: " + ", ".join(
                f"`{r['command']}` (pid {r['pid']} on {r['host']}, since {r['since']})" for r in running)
                + (" is" if len(running) == 1 else " are") + " running. Wait for them to finish, or stop them.")
        print(f"{len(waiting)} migration{'s' if len(waiting) > 1 else ''} to run on {path}:", file=out)
        for m in waiting:
            print(f"  {m.number}. {m.name}" + ("  [changes stored data]" if m.changes_data else ""), file=out)
        corrections = [m for m in waiting if m.changes_data]
        if show_plan or (corrections and not yes):
            for m in corrections:
                plan = _plan_of(m, hooks)
                print(f"\nPlan for {m.number}. {m.name}:\n{plan(conn) if plan else '(no plan given)'}", file=out)
            if not show_plan:
                print("\nThese change stored data: review the plan above, then run again with --yes.", file=out)
            return []
        print(f"Backed up to {backup(path)}", file=out)
        guarded = _guard(conn)   # (everything else refused while it runs: write-lock R1.3)
        try:
            run(conn, waiting, hooks)
        finally:
            _unguard(conn, guarded)
        print(f"Done: now at migration {LATEST}.", file=out)
        return [m.number for m in waiting]
    finally:
        conn.close()
