"""The sibling check over the imported copies (legacy-sibling-check proposal): the evidence half of data-changing
migration 13. The import brought its copies across with no `family` (see backfill), so an upload naming another series
that shares the title's name ("The Bill Dana Show S01E02" on The Bill) was placed as one of its episodes. This runs
`screen.judge` over them with the family `resolve.family` would have given: rebuilt from the TVmaze and TMDB searches
already cached (no network), with the title's own episode titles.

Only a sibling that TVmaze lists as a series is acted on: a TMDB film sibling is most often the show's own film or
video special, which wants a title of its own, not nowhere (owner's call, left out). Copies placed as specials (a
favourite's Smeg Ups) aren't judged, as `screen` doesn't judge them. HELD names the siblings the owner kept back.

A copy found to be another series' is marked wrong (`wrong_reason`, wrong-copy-fallback), never deleted, and its spot's
displaced copies are revived, so the pick can choose a real copy again. Every copy marked (live or already displaced,
so none can be revived later) and every copy revived is logged; `copies.clear_wrong` undoes one.
"""
import json
import urllib.parse

from ...config import FUNCTION_REPORTS
from ...store import copies
from ..text import name_key
from . import place, resolve, screen

WHY = "another series: "
MARKED_LOG = FUNCTION_REPORTS / "sibling_marked_wrong.tsv"

# (title key, sibling TVmaze name) the owner kept back: Robot Wars Extreme was a BBC Two run of Robot Wars itself
HELD = {("tvmaze:4724", "Robot Wars Extreme")}


def _cached(conn, key):
    row = conn.execute("SELECT value FROM web_cache WHERE key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row and row[0] else []


def _films_by_name(conn):
    """{name key: [film]} from every cached TMDB film search, by the query it was asked with."""
    out = {}
    for key, value in conn.execute("SELECT key, value FROM web_cache WHERE key LIKE 'tmdb:/search/movie?%'"):
        query = dict(urllib.parse.parse_qsl(key.split("?", 1)[1])).get("query")
        if query and value:
            out.setdefault(name_key(query), []).extend(json.loads(value) or [])
    return out


def _seen(conn, names, films):
    """The searches `resolve` would have made for these names, from the cache only: (seen, any cached)."""
    seen = {"shows": [], "films": []}
    for n in names:
        seen["shows"] += _cached(conn, "tvmaze:/search/shows?" + urllib.parse.urlencode({"q": n})) or []
        seen["films"] += films.get(name_key(n), [])
    return seen, bool(seen["shows"] or seen["films"])


def _upload_text(title, file_name, chapters):
    try:
        chapters = json.loads(chapters) if chapters else None
    except ValueError:
        chapters = None
    return place.upload_text({"title": title, "file": file_name, "chapters": chapters})


def found(conn):
    """(copies to mark, how many titles had no cached search). Each copy: {id, title_key, title, sibling, episode_id,
    live, file, episode}. Only imported copies not yet marked wrong and not placed as specials. Reads, writes
    nothing."""
    films = _films_by_name(conn)
    out, uncached = [], 0
    rows = conn.execute(
        "SELECT t.id, t.key, t.name, k.name, s.tvmaze_id, s.tvmaze_name, f.tmdb_id FROM titles t "
        "JOIN title_kinds k ON k.id = t.kind_id LEFT JOIN shows s ON s.title_id = t.id "
        "LEFT JOIN films f ON f.title_id = t.id WHERE k.name != 'segment' AND EXISTS (SELECT 1 FROM copies c "
        "WHERE c.title_id = t.id AND c.place_version = 'legacy' AND c.wrong_reason IS NULL) ORDER BY t.id").fetchall()
    for tid, key, name, kind, tvmaze, tvmaze_name, tmdb in rows:
        seen, any_cached = _seen(conn, list(dict.fromkeys(n for n in (name, tvmaze_name) if n)), films)
        if not any_cached:
            uncached += 1
            continue
        episodes = [t for (t,) in conn.execute("SELECT title FROM episodes WHERE show_id = ?", (tid,))]
        row = {"name": name, "tvmaze_name": tvmaze_name, "kind": kind, "tvmaze": tvmaze, "tmdb": tmdb}
        family = resolve.family({"name": name}, row, seen, episodes)
        if not family:
            continue
        for cid, eid, live, ftitle, fname, chapters, season, number, ep_title in conn.execute(
                "SELECT c.id, c.episode_id, c.replaced_by IS NULL, m.title, m.file_name, m.chapters, e.season_number, "
                "e.episode_number, e.title FROM copies c JOIN media_files m ON m.id = c.media_file_id "
                "JOIN match_methods mm ON mm.id = c.method_id LEFT JOIN episodes e ON e.id = c.episode_id "
                "WHERE c.title_id = ? AND c.place_version = 'legacy' AND c.wrong_reason IS NULL "
                "AND mm.name != 'special' ORDER BY c.id", (tid,)):
            verdict, sibling = screen.judge(_upload_text(ftitle, fname, chapters), family)
            if verdict != "another" or sibling["source"] != "tvmaze" or (key, sibling["name"]) in HELD:
                continue
            out.append({"id": cid, "title_key": key, "title": name, "sibling": sibling["name"], "episode_id": eid,
                        "title_id": tid, "live": bool(live), "file": fname,
                        "episode": eid and f"S{season}E{number} {ep_title}"})
    return out, uncached


def _held_live(conn, episode_id):
    """Whether an episode still has a live copy not marked wrong (then nothing is revived: one copy per spot)."""
    return conn.execute("SELECT 1 FROM copies WHERE episode_id = ? AND replaced_by IS NULL AND wrong_reason IS NULL",
                        (episode_id,)).fetchone() is not None


def apply_sibling_check(conn):
    """Migration 13: mark every copy `found` wrong ("another series: <sibling>"), then revive the displaced copies of
    each episode spot it held live and that has no other live copy left, never one marked here. Writes through the
    owner (`store.copies`), on the migration's connection; logs each mark and its revivals to sibling_marked_wrong.tsv.
    Idempotent: a copy already marked wrong isn't found again. Returns (marked, revived)."""
    marked, _ = found(conn)
    ids = {m["id"] for m in marked}
    for m in marked:
        copies._set_wrong(conn, m["id"], WHY + m["sibling"])
    revived, done = {}, set()
    for m in marked:
        spot = m["episode_id"]
        if m["live"] and spot is not None and spot not in done and not _held_live(conn, spot):
            revived[m["id"]] = copies.revive_spot(conn, episode_id=spot, exclude_ids=ids)
        done.add(spot)
    lines = ["copy_id\ttitle\tsibling\tepisode\tlive\trevived"]
    lines += [f"{m['id']}\t{m['title_key']}\t{m['sibling']}\t{m['episode'] or ''}\t{int(m['live'])}\t"
              + ",".join(str(i) for i in revived.get(m["id"], [])) for m in marked]
    MARKED_LOG.parent.mkdir(parents=True, exist_ok=True)
    MARKED_LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(marked), sum(len(r) for r in revived.values())


def plan_sibling_check(conn):
    """What migration 13 would do, without writing: counts by title and sibling, the episodes it takes copies off,
    the copies it would revive, a sample, and the undo. Reads, writes nothing."""
    marked, uncached = found(conn)
    ids = {m["id"] for m in marked}
    live = [m for m in marked if m["live"]]
    on_episodes = [m for m in live if m["episode_id"] is not None]
    revivable, emptied = set(), set()
    for spot in {m["episode_id"] for m in on_episodes}:
        others = conn.execute("SELECT 1 FROM copies WHERE episode_id = ? AND replaced_by IS NULL AND wrong_reason "
                              f"IS NULL AND id NOT IN ({','.join('?' * len(ids))})", (spot, *ids)).fetchone()
        if others:
            continue
        back = {cid for (cid,) in conn.execute(
            "SELECT id FROM copies WHERE episode_id = ? AND replaced_by IS NOT NULL", (spot,))} - ids
        revivable |= back
        if not back:
            emptied.add(spot)
    by = {}
    for m in marked:
        by.setdefault((m["title"], m["sibling"]), []).append(m)
    lines = [
        f"{len(marked):,} imported copies name another series that shares their title's name (TVmaze lists it as a "
        f"series) and would be marked wrong: {len(live):,} live ({len(on_episodes):,} on an episode), "
        f"{len(marked) - len(live):,} already displaced (marked so they can't be revived). Up to {len(revivable):,} "
        f"displaced copies of those episodes would be revived for the pick to choose from; {len(emptied):,} episodes "
        "would be left with no copy.",
        f"Families rebuilt from cached searches only; {uncached:,} titles with no cached search were skipped. "
        "TMDB film siblings, copies placed as specials, and the held siblings "
        f"({', '.join(sorted(s for _, s in HELD))}) are left alone.",
        "Nothing is dropped: only `wrong_reason` is set and `replaced_by` cleared. Undo one with "
        f"copies.clear_wrong(id); every id marked and revived is logged to {MARKED_LOG.name}.",
        "By title <- sibling: copies (on an episode)",
    ]
    for (title, sibling), ms in sorted(by.items(), key=lambda kv: -len(kv[1])):
        lines.append(f"  {title} <- {sibling}: {len(ms)} ({sum(1 for m in ms if m['live'] and m['episode_id'])})")
    sample = [m for m in on_episodes][:6]
    if sample:
        lines.append("Sample (copy: file -> was on):")
        lines.extend(f"  {m['id']}: {m['file']} -> {m['episode']}" for m in sample)
    return "\n".join(lines)
