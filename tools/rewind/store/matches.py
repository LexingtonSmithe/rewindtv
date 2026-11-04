"""Owner of `matches`: which title (and episode) each upload is, and which rule said so. Only this module writes the
table; the titles owner calls `replace`/`delete_for_title` inside its own transaction when it saves or removes a
title, so a title and its matches change together."""
from ..db import connection, transaction


def replace(conn, title_key, matches):
    """Within the caller's transaction: replace a title's matches with these."""
    conn.execute("DELETE FROM matches WHERE title_key = ?", (title_key,))
    # (an upload re-matched to another title leaves the old title's row: INSERT OR REPLACE moves it)
    conn.executemany("INSERT OR REPLACE INTO matches (item, title_key, season, number, how) VALUES (?, ?, ?, ?, ?)",
                     [(m["item"], title_key, m.get("season"), m.get("number"), m["how"]) for m in matches])


def delete_for_title(conn, title_key):
    """Within the caller's transaction: remove a title's matches."""
    conn.execute("DELETE FROM matches WHERE title_key = ?", (title_key,))


def save_matches(title_key, matches):
    """Replace which title (and episode) each of a title's uploads is."""
    with transaction() as conn:
        replace(conn, title_key, matches)


def load_matches():
    """items.key -> {"title", "season", "number", "how"}, "title" being the title's key."""
    return {item: {"title": key, "season": season, "number": number, "how": how}
            for item, key, season, number, how in connection().execute(
                "SELECT item, title_key, season, number, how FROM matches")}
