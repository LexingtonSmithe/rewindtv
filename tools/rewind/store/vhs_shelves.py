"""Owner of `vhs_shelves` (rewind-video design 2): the video shop's weeks, worked out ahead by `vhs-schedule`. One row
per film on a week's shelf: when the week starts (the UTC instant of Friday 00:00 UK time, as ISO text), its rating's
shelf, its place on that shelf, the film's title key, and which time round its rating's queue it is.

A week that has begun never changes (R1.4): `replace_from` only ever replaces weeks from a given start on, and the
service passes the first week not yet begun. Films are named by title key, not id, so retiring a title leaves the
weeks it was shown in as they were.
"""
from . import lookups
from .connect import connection


def weeks(conn=None):
    """Every row, as {week_start, rating, position, title_key, cycle}, in week then rating then shelf order."""
    return [{"week_start": w, "rating": r, "position": p, "title_key": k, "cycle": c}
            for w, r, p, k, c in (conn or connection()).execute(
                "SELECT s.week_start, r.name, s.position, s.title_key, s.cycle FROM vhs_shelves s "
                "JOIN ratings r ON r.id = s.rating_id ORDER BY s.week_start, r.sort, s.position")]


def replace_from(conn, first, rows):
    """Replace every week starting at or after `first` with `rows` (each {week_start, rating, position, title_key,
    cycle}), on the caller's connection. A row for a week before `first` is refused: those weeks have begun."""
    early = [r for r in rows if r["week_start"] < first]
    if early:
        raise ValueError(f"a week that has begun can't change: {early[0]['week_start']} is before {first}")
    conn.execute("DELETE FROM vhs_shelves WHERE week_start >= ?", (first,))
    conn.executemany(
        "INSERT INTO vhs_shelves (week_start, rating_id, position, title_key, cycle) VALUES (?, ?, ?, ?, ?)",
        [(r["week_start"], lookups.id_of(conn, "ratings", r["rating"]), r["position"], r["title_key"], r["cycle"])
         for r in rows])
