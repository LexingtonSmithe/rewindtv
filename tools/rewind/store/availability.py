"""Read-only: how much of each title there is to play, and each season's figures, from the views `title_availability`,
`episode_availability` and `season_figures` (foundations R14). Measures are never stored, so they can't go stale.
`completeness` is regular episodes available over regular episodes listed, rounded to three places; None where the
show has no episode list to measure against (a show not on TVmaze, a film, a segment), as `tag.completeness` gives.
"""
from .connect import chunks, connection


def _completeness(available, listed):
    return round(available / listed, 3) if listed else None


def of_titles(keys):
    """{key: Availability} for those that exist: `copies`, `episodes_listed`, `episodes_available`, `only_broken`,
    `completeness`, `available`."""
    conn = connection()
    out = {}
    for batch in chunks(list(dict.fromkeys(keys))):
        for key, copies, listed, available, broken, usable in conn.execute(
                "SELECT t.key, a.copies, a.episodes_listed, a.episodes_available, a.only_broken, a.available "
                "FROM title_availability a JOIN titles t ON t.id = a.title_id "
                f"WHERE t.key IN ({','.join('?' * len(batch))})", batch):
            out[key] = {"copies": copies, "episodes_listed": listed, "episodes_available": available,
                        "only_broken": broken, "completeness": _completeness(available, listed),
                        "available": bool(usable)}
    return out


def seasons(key):
    """A show's SeasonFigures, in season order. A season with listed episodes takes its year from them; a season a
    show has copies on but no episodes for (not on TVmaze) takes its year from its copies' uploads."""
    conn = connection()
    out = {}
    for season, year, first_aired, listed, available in conn.execute(
            "SELECT s.season_number, s.year, s.first_aired, s.episodes_listed, s.episodes_available "
            "FROM season_figures s JOIN titles t ON t.id = s.show_id WHERE t.key = ? ORDER BY s.season_number", (key,)):
        out[season] = {"season_number": season, "year": year, "first_aired": first_aired,
                       "episodes_listed": listed, "episodes_available": available,
                       "completeness": _completeness(available, listed)}
    for season, year in conn.execute(
            "SELECT c.season_number, MIN(COALESCE(f.year, a.year)) FROM copies c JOIN titles t ON t.id = c.title_id "
            "JOIN media_files f ON f.id = c.media_file_id JOIN archive_items a ON a.id = f.item_id "
            "WHERE t.key = ? AND c.replaced_by IS NULL AND c.season_number IS NOT NULL GROUP BY c.season_number", (key,)):
        out.setdefault(season, {"season_number": season, "year": year, "first_aired": None, "episodes_listed": 0,
                                "episodes_available": 0, "completeness": None})
    return [out[s] for s in sorted(out)]
