"""Read-only: which titles we would display are missing a piece of enrichment (enrichment-display R3), from the tables
alone. It writes nothing, so it has no owner's rules to keep (`enrich` writes through `store.titles`).

A title is *displayable* when it has a usable copy (`usable_copies`: placed, not replaced, file not broken, not known
unplayable) that isn't marked nsfw: only those are worth enriching, since a title with nothing to play is never
shown. A segment needs no summary or link, so only shows and films are asked about, and only a show has episodes.
"""
from typing import NamedTuple

from .connect import connection

EPISODE_SUMMARY, TITLE_SUMMARY, WIKIPEDIA_LINK = "episode-summary", "title-summary", "wikipedia-link"
FIELDS = (EPISODE_SUMMARY, TITLE_SUMMARY, WIKIPEDIA_LINK)
APPLIES_TO = {EPISODE_SUMMARY: ("show",), TITLE_SUMMARY: ("show", "film"), WIKIPEDIA_LINK: ("show", "film")}
COLUMN = {TITLE_SUMMARY: "summary", WIKIPEDIA_LINK: "wikipedia_link"}

DISPLAYABLE = ("t.id IN (SELECT c.title_id FROM usable_copies c JOIN media_files f ON f.id = c.media_file_id "
               "WHERE f.nsfw = 0)")


class Gap(NamedTuple):
    key: str
    name: str
    kind: str
    detail: str   # what is missing, in words ("12 of 24 episodes"), or "" when the title is simply missing it


def _check(field):
    if field not in FIELDS:
        raise ValueError(f"{field!r} is not a field enrichment can fill ({', '.join(FIELDS)})")


def displayable_titles(kinds=None):
    """Every displayable title (of these kinds, if given) as `(key, name, kind)`, by name."""
    marks = "" if kinds is None else f" AND k.name IN ({','.join('?' * len(kinds))})"
    return [tuple(r) for r in connection().execute(
        "SELECT t.key, t.name, k.name FROM titles t JOIN title_kinds k ON k.id = t.kind_id "
        f"WHERE {DISPLAYABLE}{marks} ORDER BY t.name COLLATE NOCASE, t.key", () if kinds is None else tuple(kinds))]


def missing(field):
    """The displayable titles missing `field`, as Gaps by name. `episode-summary`: shows with an episode (regular or
    special) that has no summary, the detail saying how many; `title-summary` and `wikipedia-link`: shows and films
    whose column is empty."""
    _check(field)
    conn = connection()
    if field == EPISODE_SUMMARY:
        rows = conn.execute(
            "SELECT t.key, t.name, k.name, SUM(e.summary IS NULL OR e.summary = ''), COUNT(*) FROM titles t "
            "JOIN title_kinds k ON k.id = t.kind_id JOIN episodes e ON e.show_id = t.id "
            f"WHERE k.name = 'show' AND {DISPLAYABLE} GROUP BY t.id HAVING SUM(e.summary IS NULL OR e.summary = '') > 0 "
            "ORDER BY t.name COLLATE NOCASE, t.key")
        return [Gap(key, name, kind, f"{lacking:,} of {total:,} episodes") for key, name, kind, lacking, total in rows]
    kinds = APPLIES_TO[field]
    column = COLUMN[field]
    return [Gap(key, name, kind, "") for key, name, kind in conn.execute(
        "SELECT t.key, t.name, k.name FROM titles t JOIN title_kinds k ON k.id = t.kind_id "
        f"WHERE k.name IN ({','.join('?' * len(kinds))}) AND {DISPLAYABLE} AND (t.{column} IS NULL OR t.{column} = '') "
        "ORDER BY t.name COLLATE NOCASE, t.key", kinds)]


def counts():
    """`{field: (missing, displayable)}`: how many of the displayable titles the field applies to are missing it."""
    return {field: (len(missing(field)), len(displayable_titles(APPLIES_TO[field]))) for field in FIELDS}
