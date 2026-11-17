"""Owner of `title_cast` and `cast_lookups` (teletext-games design 10.2, migration 34): a title's top-billed cast as
TMDB lists it, saved by the `cast` service, and each title it has asked about. Both go with their title (ON DELETE
CASCADE). No Signal's actors are made from them (library/hangman)."""
from .connect import connection


def save(conn, key, people, looked_at):
    """Replace a title's cast with `people` ([{name, episodes?}] in billing order) and record the lookup, on the
    caller's connection. Returns how many were saved; a title not held raises ValueError."""
    row = conn.execute("SELECT id FROM titles WHERE key = ?", (key,)).fetchone()
    if not row:
        raise ValueError(f"no title {key!r}")
    title_id = row[0]
    named = [p for p in people if (p.get("name") or "").strip()]
    conn.execute("DELETE FROM title_cast WHERE title_id = ?", (title_id,))
    conn.executemany("INSERT INTO title_cast (title_id, billing, person_name, episode_count) VALUES (?, ?, ?, ?)",
                     [(title_id, i, p["name"].strip(), p.get("episodes")) for i, p in enumerate(named, 1)])
    conn.execute("INSERT INTO cast_lookups (title_id, looked_at, cast_found) VALUES (?, ?, ?) "
                 "ON CONFLICT (title_id) DO UPDATE SET looked_at = excluded.looked_at, cast_found = excluded.cast_found",
                 (title_id, looked_at, len(named)))
    return len(named)


def cast(conn=None):
    """{title key: [person name, …]} in billing order, for every title with a cast."""
    out = {}
    for key, name in (conn or connection()).execute(
            "SELECT t.key, c.person_name FROM title_cast c JOIN titles t ON t.id = c.title_id "
            "ORDER BY t.key, c.billing"):
        out.setdefault(key, []).append(name)
    return out


def looked_up(conn=None):
    """The keys of every title the `cast` service has asked about (found or not)."""
    return {k for (k,) in (conn or connection()).execute(
        "SELECT t.key FROM cast_lookups l JOIN titles t ON t.id = l.title_id")}
