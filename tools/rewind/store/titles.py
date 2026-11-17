"""Owner of `titles`, `shows`, `films`, `segments`, `events`, `episodes` and the label tables (`title_genres`,
`title_countries`, `title_dayparts`, `title_seasonal`, `episode_seasonal`): each title the catalogue has, a show's or
an event's episodes, and what tagging says about them. An event's episodes are found by who played and the date, not
by number (`_save_event_episodes`), and `requested_via` is set once, never changed. A title and its children change
together, in one transaction. The shapes (`Title`, `Episode`, `Labels`, `Renown`) are the contract's section 5: plain
dicts.

How `save` treats what it is given (so a retrieval never wipes what tagging or a human set):
- provenance is carried forward: `origin` never reverts from `requested`, and `requested_at`, `requested_as` and
  `links_checked_at` keep their stored value when the incoming one is None;
- what `enrich` found is carried forward too: `summary` and `wikipedia_link` keep their stored value when the
  incoming one is None, and an episode's `summary` keeps its stored value unless the incoming episode has one (a
  re-request with nothing to say never erases it);
- `labels` and `renown` of None leave the stored ones alone (use `save_labels` / `save_renown` to change them);
- an episode's `rating`, `rating_source`, `special_kind`, `aired_in_season` and `seasonal` are kept when the incoming
  episode leaves the key out (a key present, even as None, sets it);
- an episode no longer listed is removed unless a copy is placed on it (then it stays: the copy is real).

`save_enrichment` and `save_episode_summaries` are how `enrich` writes: one column, and a value already there is
"held" (kept, and reported) unless `replace` is asked for (R4.4a).

An Episode's `seasonal` is None, a name, or (the one episode that is both Christmas and Halloween) a list of names;
`save` takes either form.
"""
import collections
import re
import unicodedata

from . import copies, owner_requests, title_values
from .connect import chunks, connection, transaction
from .lookups import id_of

TAG_VERSION = "1"      # default stamps; the services pass the rules' own version (foundations R13)
RENOWN_VERSION = "1"

TITLE_SELECT = (
    "SELECT t.id, t.key, k.name, t.name, t.year, t.summary, t.wikipedia_link, t.language, t.origin, t.requested_at, "
    "t.requested_as, t.links_checked_at, r.name, rs.name, t.rerated, au.name, aus.name, t.animated, ans.name, fo.name, fos.name, "
    "t.renown_score, t.renown_confidence, t.wikipedia_views, t.tmdb_votes, t.resolve_version, t.tag_version, "
    "t.renown_version, rq.name "
    "FROM titles t JOIN title_kinds k ON k.id = t.kind_id LEFT JOIN ratings r ON r.id = t.rating_id "
    "LEFT JOIN request_sources rq ON rq.id = t.requested_via "
    "LEFT JOIN value_sources rs ON rs.id = t.rating_source_id LEFT JOIN audiences au ON au.id = t.audience_id "
    "LEFT JOIN value_sources aus ON aus.id = t.audience_source_id "
    "LEFT JOIN value_sources ans ON ans.id = t.animated_source_id "
    "LEFT JOIN first_shown_on_channels fo ON fo.id = t.first_shown_on_id "
    "LEFT JOIN value_sources fos ON fos.id = t.first_shown_on_source_id")
EPISODE_FIELDS = ("rating", "rating_source", "special_kind", "aired_in_season", "seasonal", "summary")
ENRICHED = ("summary", "wikipedia_link")   # the title columns `enrich` fills
EPISODIC = ("show", "event")               # the kinds that have episodes (library.kinds says the same above the store)


class UnknownTitle(KeyError):
    """A title key the store doesn't have."""

    def __str__(self):
        return f"no title {self.args[0]!r}"


def _where_keys(keys):
    return f"WHERE t.key IN ({','.join('?' * len(keys))})"


def _extensions(conn, rows, out):
    ids = {r[0]: r[1] for r in rows}
    for batch in chunks(list(ids)):
        marks = ",".join("?" * len(batch))
        for (tid, tvmaze, tmdb, tvmaze_name, tvmaze_type, network, runtime, link, matched, fmt, fmt_src,
             first_year, last_year) in conn.execute(
                "SELECT s.title_id, s.tvmaze_id, s.tmdb_id, s.tvmaze_name, s.tvmaze_type, s.network, s.runtime, "
                "s.link, s.matched, fo.name, vs.name, s.first_year, s.last_year FROM shows s "
                "LEFT JOIN formats fo ON fo.id = s.format_id LEFT JOIN value_sources vs ON vs.id = s.format_source_id "
                f"WHERE s.title_id IN ({marks})", batch):
            out[ids[tid]].update(tvmaze_id=tvmaze, tmdb_id=tmdb, tvmaze_name=tvmaze_name, tvmaze_type=tvmaze_type,
                                 network=network, runtime=runtime, link=link, matched=matched,
                                 first_year=first_year, last_year=last_year)
            out[ids[tid]]["_format"] = (fmt, fmt_src)
        for tid, tmdb, release_year, runtime, matched in conn.execute(
                f"SELECT title_id, tmdb_id, release_year, runtime, matched FROM films WHERE title_id IN ({marks})",
                batch):
            out[ids[tid]].update(tmdb_id=tmdb, release_year=release_year, runtime=runtime, matched=matched)
        for tid, role, recorded_on, region, channel in conn.execute(
                "SELECT s.title_id, r.name, s.recorded_on, s.region, c.name FROM segments s "
                "JOIN segment_roles r ON r.id = s.role_id LEFT JOIN recording_channels c ON c.id = s.channel_id "
                f"WHERE s.title_id IN ({marks})", batch):
            out[ids[tid]].update(role=role, recorded_on=recorded_on, region=region, channel=channel)
        if not _has_table(conn, "events"):   # (before migration 15)
            continue
        for tid, movie, tv, tvmaze, matched, fmt, fmt_src in conn.execute(
                "SELECT e.title_id, e.tmdb_movie_id, e.tmdb_tv_id, e.tvmaze_id, e.matched, fo.name, vs.name FROM events e "
                "LEFT JOIN formats fo ON fo.id = e.format_id LEFT JOIN value_sources vs ON vs.id = e.format_source_id "
                f"WHERE e.title_id IN ({marks})", batch):
            out[ids[tid]].update(tmdb_movie_id=movie, tmdb_tv_id=tv, tvmaze_id=tvmaze, matched=matched)
            out[ids[tid]]["_format"] = (fmt, fmt_src)


def _labels(conn, ids, out):
    """Fill each tagged title's `labels` (`ids`: {title id: key})."""
    genres, countries, dayparts, seasonal = ({} for _ in range(4))
    for batch in chunks(list(ids)):
        marks = ",".join("?" * len(batch))
        for tid, name, role, source in conn.execute(
                "SELECT tg.title_id, g.name, tg.role, vs.name FROM title_genres tg JOIN genres g ON g.id = tg.genre_id "
                f"JOIN value_sources vs ON vs.id = tg.source_id WHERE tg.title_id IN ({marks}) "
                "ORDER BY tg.title_id, tg.sort, g.id", batch):
            genres.setdefault(tid, []).append({"name": name, "role": role, "source": source})
        for tid, name, source in conn.execute(
                "SELECT tc.title_id, c.name, vs.name FROM title_countries tc JOIN countries c ON c.id = tc.country_id "
                f"JOIN value_sources vs ON vs.id = tc.source_id WHERE tc.title_id IN ({marks}) "
                "ORDER BY tc.title_id, tc.sort, c.id", batch):
            countries.setdefault(tid, []).append({"name": name, "source": source})
        for tid, name in conn.execute(
                "SELECT td.title_id, d.name FROM title_dayparts td JOIN dayparts d ON d.id = td.daypart_id "
                f"WHERE td.title_id IN ({marks}) ORDER BY td.title_id, d.sort", batch):
            dayparts.setdefault(tid, []).append(name)
        for tid, name in conn.execute(
                "SELECT ts.title_id, s.name FROM title_seasonal ts JOIN seasonal_kinds s ON s.id = ts.seasonal_kind_id "
                f"WHERE ts.title_id IN ({marks}) ORDER BY ts.title_id, s.sort", batch):
            seasonal.setdefault(tid, []).append(name)
    for tid, key in ids.items():
        t = out[key]
        fmt, fmt_src = t.pop("_format", (None, None))
        row = t.pop("_labels")
        (rating, rating_src, rerated, audience, audience_src, animated, animated_src, shown_on, shown_on_src) = row
        labels = {"genres": genres.get(tid, []), "rating": rating, "rating_source": rating_src,
                  "rerated_from": rerated, "audience": audience, "audience_source": audience_src,
                  "animated": None if animated is None else bool(animated), "animated_source": animated_src,
                  "first_shown_on": shown_on, "first_shown_on_source": shown_on_src,
                  "countries": countries.get(tid, []), "dayparts": dayparts.get(tid, []),
                  "seasonal": seasonal.get(tid, [])}
        if t["kind"] in EPISODIC:
            labels.update(format=fmt, format_source=fmt_src)
        t["labels"] = labels


def _episodes(conn, ids, out):
    shows = {tid: key for tid, key in ids.items() if out[key]["kind"] in EPISODIC}
    for key in shows.values():
        out[key]["episodes"] = []
    by_id = {}
    summary_col = "e.summary" if _has_column(conn, "episodes", "summary") else "NULL"   # NULL before migration 4
    for batch in chunks(list(shows)):
        marks = ",".join("?" * len(batch))
        for (eid, show, season, number, title, aired, tvmaze, special, listed, kind, in_season, rating,
             rating_src, summary) in conn.execute(
                "SELECT e.id, e.show_id, e.season_number, e.episode_number, e.title, e.aired, e.tvmaze_id, e.special, "
                f"e.special_listed, sk.name, e.aired_in_season, r.name, vs.name, {summary_col} FROM episodes e "
                "LEFT JOIN special_kinds sk ON sk.id = e.special_kind_id LEFT JOIN ratings r ON r.id = e.rating_id "
                f"LEFT JOIN value_sources vs ON vs.id = e.rating_source_id WHERE e.show_id IN ({marks}) "
                "ORDER BY e.show_id, e.season_number, e.episode_number", batch):
            e = {"season_number": season, "episode_number": number, "title": title, "aired": aired,
                 "tvmaze_id": tvmaze, "special": bool(special), "special_listed": bool(listed),
                 "special_kind": kind, "aired_in_season": in_season, "seasonal": None, "rating": rating,
                 "rating_source": rating_src, "summary": summary}
            by_id[eid] = e
            out[shows[show]]["episodes"].append(e)
    for batch in chunks(list(by_id)):
        for eid, name in conn.execute(
                "SELECT es.episode_id, s.name FROM episode_seasonal es JOIN seasonal_kinds s "
                f"ON s.id = es.seasonal_kind_id WHERE es.episode_id IN ({','.join('?' * len(batch))}) "
                "ORDER BY es.episode_id, s.sort", batch):
            seen = by_id[eid]["seasonal"]
            by_id[eid]["seasonal"] = name if seen is None else [*([seen] if isinstance(seen, str) else seen), name]


def _has_table(conn, name):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def _has_column(conn, table, name):
    """Whether `table.name` exists yet. A plan run before a schema migration (the enrichment columns, migration 4)
    sees it absent; the title read then treats it as NULL, the way `archive.files_without_language` tolerates the
    language column's absence. Once migrated the column is present (title-matching R6.8)."""
    return any(r[1] == name for r in conn.execute(f"PRAGMA table_info({table})"))


def _title_select(conn):
    """TITLE_SELECT, with columns later migrations add read as NULL when they aren't in the file yet: the enrichment
    column `titles.wikipedia_link` (migration 4) and `titles.requested_via` (migration 15). Lets a back-fill's plan
    read titles on a database not yet migrated."""
    select = TITLE_SELECT
    if not _has_column(conn, "titles", "wikipedia_link"):
        select = select.replace("t.summary, t.wikipedia_link", "t.summary, NULL")
    if not _has_column(conn, "titles", "requested_via"):
        select = select.replace("t.renown_version, rq.name ", "t.renown_version, NULL ").replace(
            "LEFT JOIN request_sources rq ON rq.id = t.requested_via ", "")
    return select


def _load(conn, where, args):
    rows = conn.execute(f"{_title_select(conn)} {where} ORDER BY t.key", args).fetchall()
    out, ids, tagged = {}, {}, {}
    for r in rows:
        (tid, key, kind, name, year, summary, wikipedia_link, language, origin, requested_at, requested_as, checked, rating,
         rating_src, rerated, audience, audience_src, animated, animated_src, shown_on, shown_on_src, score,
         confidence, views, votes, resolve, tag, renown_v, via) = r
        t = {"key": key, "kind": kind, "name": name, "year": year, "summary": summary,
             "wikipedia_link": wikipedia_link, "language": language,
             "origin": origin, "requested_at": requested_at, "requested_as": requested_as,
             "links_checked_at": checked, "requested_via": via, "labels": None,
             "renown": None if renown_v is None else {"score": score, "renown_confidence": confidence,
                                                     "wikipedia_views": views, "tmdb_votes": votes},
             "stamps": {"resolve": resolve, "tag": tag, "renown": renown_v}}
        t["_labels"] = (rating, rating_src, rerated, audience, audience_src, animated, animated_src, shown_on,
                        shown_on_src)
        out[key], ids[tid] = t, key
        if tag is not None:
            tagged[tid] = key
    _extensions(conn, rows, out)
    _labels(conn, tagged, out)
    for t in out.values():
        t.pop("_labels", None)
        t.pop("_format", None)
    _episodes(conn, ids, out)
    return out


def title(key):
    """A Title (a show with its `episodes`), or None."""
    return titles([key]).get(key)


def titles(keys):
    """{key: Title} for those that exist."""
    return titles_on(connection(), keys)


def titles_on(conn, keys):
    """{key: Title} for those that exist, read on a given connection (for a migration, which owns its own
    connection: the back-fill reads the titles its copies belong to, title-matching R6.8)."""
    out = {}
    for batch in chunks(list(dict.fromkeys(keys))):
        out.update(_load(conn, _where_keys(batch), batch))
    return out


def title_keys(kind=None):
    """Every title key (of a kind, if given), in order."""
    if kind is None:
        rows = connection().execute("SELECT key FROM titles ORDER BY key")
    else:
        rows = connection().execute("SELECT t.key FROM titles t JOIN title_kinds k ON k.id = t.kind_id "
                                    "WHERE k.name = ? ORDER BY t.key", (kind,))
    return [k for (k,) in rows]


def by_request(name_keys):
    """The Titles whose `requested_as` is one of these name keys, in key order."""
    conn = connection()
    out = {}
    for batch in chunks(list(dict.fromkeys(name_keys))):
        out.update(_load(conn, f"WHERE t.requested_as IN ({','.join('?' * len(batch))})", batch))
    return list(out.values())


def requested_without_line():
    """`[(key, name)]` for every requested title the import brought across with no line recorded
    (`origin = 'requested'`, `requested_as IS NULL`): the ones R5 must find by name, not by `requested_as` (R5.2)."""
    return list(connection().execute(
        "SELECT key, name FROM titles WHERE origin = 'requested' AND requested_as IS NULL ORDER BY key"))


def renown_sources(exclude_key=None):
    """The raw renown sources of every title that has any (but `exclude_key`'s own): a list of
    `(wikipedia_views, tmdb_votes)` (each None or a positive number), for ranking a title against the catalogue when
    its renown is scored."""
    return [(views or None, votes or None) for views, votes in connection().execute(
        "SELECT wikipedia_views, tmdb_votes FROM titles WHERE (wikipedia_views > 0 OR tmdb_votes > 0) AND key IS NOT ?",
        (exclude_key,))]


def names():
    """{title key: name} for every title (to find the ones a list of names asks for)."""
    return dict(connection().execute("SELECT key, name FROM titles ORDER BY key"))


def kinds():
    """{title key: kind} for every title (to tell a list's `[TV]` line from its `[FILM]` one: request-kind-tag R6)."""
    return dict(connection().execute(
        "SELECT t.key, k.name FROM titles t JOIN title_kinds k ON k.id = t.kind_id ORDER BY t.key"))


def show_genres():
    """{show name: [genre names]} for every tagged show (what an off-air tape's genres are worked out from)."""
    out = {}
    for name, genre in connection().execute(
            "SELECT t.name, g.name FROM title_genres tg JOIN titles t ON t.id = tg.title_id "
            "JOIN genres g ON g.id = tg.genre_id JOIN title_kinds k ON k.id = t.kind_id "
            "WHERE k.name = 'show' AND tg.role = 'genre' ORDER BY t.id, tg.sort"):
        out.setdefault(name, []).append(genre)
    return out


def _write_labels(conn, tid, kind, labels, version):
    conn.execute(
        "UPDATE titles SET rating_id = ?, rating_source_id = ?, rerated = ?, audience_id = ?, audience_source_id = ?, "
        "animated = ?, animated_source_id = ?, first_shown_on_id = ?, first_shown_on_source_id = ?, tag_version = ? "
        "WHERE id = ?",
        (id_of(conn, "ratings", labels.get("rating")), id_of(conn, "value_sources", labels.get("rating_source")),
         labels.get("rerated_from"), id_of(conn, "audiences", labels.get("audience")),
         id_of(conn, "value_sources", labels.get("audience_source")),
         None if labels.get("animated") is None else int(bool(labels["animated"])),
         id_of(conn, "value_sources", labels.get("animated_source")),
         id_of(conn, "first_shown_on_channels", labels.get("first_shown_on")),
         id_of(conn, "value_sources", labels.get("first_shown_on_source")), version, tid))
    if kind in EPISODIC:
        conn.execute(f"UPDATE {'shows' if kind == 'show' else 'events'} SET format_id = ?, format_source_id = ? "
                     "WHERE title_id = ?", (id_of(conn, "formats", labels.get("format")),
                                            id_of(conn, "value_sources", labels.get("format_source")), tid))
    conn.execute("DELETE FROM title_genres WHERE title_id = ?", (tid,))
    conn.execute("DELETE FROM title_countries WHERE title_id = ?", (tid,))
    conn.execute("DELETE FROM title_dayparts WHERE title_id = ?", (tid,))
    conn.execute("DELETE FROM title_seasonal WHERE title_id = ?", (tid,))
    for i, g in enumerate(labels.get("genres") or []):
        conn.execute("INSERT INTO title_genres (title_id, genre_id, role, source_id, sort) VALUES (?, ?, ?, ?, ?)",
                     (tid, _genre_id(conn, g["name"]), g["role"],
                      id_of(conn, "value_sources", g.get("source") or "none"), i))
    for i, c in enumerate(labels.get("countries") or []):
        conn.execute("INSERT INTO title_countries (title_id, country_id, source_id, sort) VALUES (?, ?, ?, ?)",
                     (tid, id_of(conn, "countries", c["name"]), id_of(conn, "value_sources", c.get("source") or "none"),
                      i))
    for name in labels.get("dayparts") or []:
        conn.execute("INSERT INTO title_dayparts (title_id, daypart_id) VALUES (?, ?)",
                     (tid, id_of(conn, "dayparts", name)))
    for name in labels.get("seasonal") or []:
        conn.execute("INSERT INTO title_seasonal (title_id, seasonal_kind_id) VALUES (?, ?)",
                     (tid, id_of(conn, "seasonal_kinds", name)))


def _genre_id(conn, name):
    row = conn.execute("SELECT id FROM genres WHERE name = ?", (name,)).fetchone()
    if row is None:
        raise KeyError(f"{name!r} is not in the genre table")
    return row[0]


def _save_extension(conn, tid, t):
    kind = t["kind"]
    if kind == "show":
        conn.execute(
            "INSERT INTO shows (title_id, tvmaze_id, tmdb_id, tvmaze_name, tvmaze_type, network, runtime, link, matched, "
            "first_year, last_year) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (title_id) DO UPDATE SET "
            "tvmaze_id = excluded.tvmaze_id, tmdb_id = excluded.tmdb_id, tvmaze_name = excluded.tvmaze_name, "
            "tvmaze_type = excluded.tvmaze_type, network = excluded.network, runtime = excluded.runtime, "
            "link = excluded.link, matched = excluded.matched, first_year = excluded.first_year, "
            "last_year = excluded.last_year",
            (tid, t.get("tvmaze_id"), t.get("tmdb_id"), t.get("tvmaze_name"), t.get("tvmaze_type"), t.get("network"),
             t.get("runtime"), t.get("link"), t.get("matched"), t.get("first_year"), t.get("last_year")))
    elif kind == "film":
        conn.execute(
            "INSERT INTO films (title_id, tmdb_id, release_year, runtime, matched) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (title_id) DO UPDATE SET tmdb_id = excluded.tmdb_id, release_year = excluded.release_year, "
            "runtime = excluded.runtime, matched = excluded.matched",
            (tid, t.get("tmdb_id"), t.get("release_year"), t.get("runtime"), t.get("matched")))
    elif kind == "event":
        conn.execute(
            "INSERT INTO events (title_id, tmdb_movie_id, tmdb_tv_id, tvmaze_id, matched) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (title_id) DO UPDATE SET tmdb_movie_id = excluded.tmdb_movie_id, "
            "tmdb_tv_id = excluded.tmdb_tv_id, tvmaze_id = excluded.tvmaze_id, matched = excluded.matched",
            (tid, t.get("tmdb_movie_id"), t.get("tmdb_tv_id"), t.get("tvmaze_id"), t.get("matched")))
    elif kind == "segment":
        conn.execute(
            "INSERT INTO segments (title_id, role_id, recorded_on, region, channel_id) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (title_id) DO UPDATE SET role_id = excluded.role_id, recorded_on = excluded.recorded_on, "
            "region = excluded.region, channel_id = excluded.channel_id",
            (tid, id_of(conn, "segment_roles", t["role"]), t.get("recorded_on"), t.get("region"),
             id_of(conn, "recording_channels", t.get("channel"))))


def _seasonal_names(value):
    return [] if value is None else [value] if isinstance(value, str) else list(value)


def _save_episodes(conn, tid, episodes):
    known = {(s, n): (eid, ) for eid, s, n in conn.execute(
        "SELECT id, season_number, episode_number FROM episodes WHERE show_id = ?", (tid,))}
    listed = set()
    for e in episodes:
        at = (e["season_number"], e["episode_number"])
        if at in listed:
            raise ValueError(f"episode {at[0]}x{at[1]} listed twice")
        listed.add(at)
        base = (e.get("title"), e.get("aired"), e.get("tvmaze_id"), int(bool(e.get("special"))),
                int(bool(e.get("special_listed"))))
        if at in known:
            eid = known[at][0]
            conn.execute("UPDATE episodes SET title = ?, aired = ?, tvmaze_id = ?, special = ?, special_listed = ? "
                         "WHERE id = ?", (*base, eid))
        else:
            eid = conn.execute("INSERT INTO episodes (show_id, season_number, episode_number, title, aired, tvmaze_id, "
                               "special, special_listed) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (tid, *at, *base)).lastrowid
        if e.get("summary") is not None:   # (an episode with nothing to say leaves the stored one alone)
            conn.execute("UPDATE episodes SET summary = ? WHERE id = ?", (e["summary"], eid))
        if "rating" in e or "rating_source" in e:
            conn.execute("UPDATE episodes SET rating_id = ?, rating_source_id = ? WHERE id = ?",
                         (id_of(conn, "ratings", e.get("rating")), id_of(conn, "value_sources", e.get("rating_source")),
                          eid))
        if "special_kind" in e:
            conn.execute("UPDATE episodes SET special_kind_id = ? WHERE id = ?",
                         (id_of(conn, "special_kinds", e["special_kind"]), eid))
        if "aired_in_season" in e:
            conn.execute("UPDATE episodes SET aired_in_season = ? WHERE id = ?", (e["aired_in_season"], eid))
        if "seasonal" in e:
            conn.execute("DELETE FROM episode_seasonal WHERE episode_id = ?", (eid,))
            for name in _seasonal_names(e["seasonal"]):
                conn.execute("INSERT INTO episode_seasonal (episode_id, seasonal_kind_id) VALUES (?, ?)",
                             (eid, id_of(conn, "seasonal_kinds", name)))
    for at, (eid,) in known.items():
        if at not in listed and not conn.execute("SELECT 1 FROM copies WHERE episode_id = ?", (eid,)).fetchone():
            conn.execute("DELETE FROM episode_seasonal WHERE episode_id = ?", (eid,))
            conn.execute("DELETE FROM episodes WHERE id = ?", (eid,))


def event_fold(text):
    """How an event episode's "who played" is compared (link-request design 7): accents off, lower case, anything
    but letters and digits a space. The store's own fold (it can't reach library.text); the library passes the text
    as the owner wrote it."""
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _save_event_episodes(conn, tid, episodes):
    """An event's episodes (link-request design 7): one season, each found by its identity — its folded title and
    its date — never by its number, so a later episode dated earlier renumbers the rest without moving a copy onto
    the wrong match. Numbered by date, then the order first seen on the day; an event episode is never deleted here."""
    stored = conn.execute("SELECT id, title, aired, episode_number FROM episodes WHERE show_id = ? AND season_number = 1",
                          (tid,)).fetchall()
    known = {(event_fold(title), aired): (eid, number) for eid, title, aired, number in stored}
    order = {eid: number for eid, number in known.values()}
    first_new = max(order.values(), default=0) + 1
    for i, e in enumerate(episodes):
        at = (event_fold(e.get("title")), e.get("aired"))
        if not at[0]:
            raise ValueError("an event episode needs a title (who played)")
        if at in known:
            eid = known[at][0]
            if e.get("summary") is not None:
                conn.execute("UPDATE episodes SET summary = ? WHERE id = ?", (e["summary"], eid))
            continue
        # a new episode, numbered past the rest for now (the unique index), re-sequenced below
        number = 100000 + first_new + i
        eid = conn.execute("INSERT INTO episodes (show_id, season_number, episode_number, title, aired, summary) "
                           "VALUES (?, 1, ?, ?, ?, ?)", (tid, number, e.get("title"), e.get("aired"),
                                                         e.get("summary"))).lastrowid
        known[at] = (eid, number)
        order[eid] = number
    aired = {eid: a for (_, a), (eid, _) in known.items()}
    sequence = sorted(order, key=lambda eid: (aired[eid] or "9999", order[eid]))
    for i, eid in enumerate(sequence, 1):   # two passes, by id: no moment where two episodes share a number
        conn.execute("UPDATE episodes SET episode_number = ? WHERE id = ?", (-i, eid))
    conn.execute("UPDATE episodes SET episode_number = -episode_number WHERE show_id = ? AND episode_number < 0", (tid,))


def event_episode(key, title, aired):
    """(season, number) of an event's episode by its identity (its title, as written, and its date), or None."""
    conn = connection()
    wanted = (event_fold(title), aired)
    for season, number, t, a in conn.execute(
            "SELECT e.season_number, e.episode_number, e.title, e.aired FROM episodes e JOIN titles t ON t.id = e.show_id "
            "WHERE t.key = ?", (key,)):
        if (event_fold(t), a) == wanted:
            return season, number
    return None


def event_titles(query=""):
    """`[{key, name, year, episodes}]` of the held event titles whose name holds `query` (folded), for choosing an
    existing tournament (back-office R3.6). Every event when `query` is empty."""
    wanted = event_fold(query)
    rows = connection().execute(
        "SELECT t.key, t.name, t.year, (SELECT COUNT(*) FROM episodes e WHERE e.show_id = t.id) FROM titles t "
        "JOIN title_kinds k ON k.id = t.kind_id WHERE k.name = 'event' ORDER BY t.name")
    return [{"key": key, "name": name, "year": year, "episodes": n} for key, name, year, n in rows
            if wanted in event_fold(name)]


def _write_renown(conn, tid, renown, version):
    conn.execute("UPDATE titles SET renown_score = ?, renown_confidence = ?, wikipedia_views = ?, tmdb_votes = ?, "
                 "renown_version = ? WHERE id = ?",
                 (renown.get("score"), renown.get("renown_confidence"), renown.get("wikipedia_views"),
                  renown.get("tmdb_votes"), version, tid))


def save(title):
    """Create or replace one Title with its extension and episodes (and labels / renown, if it carries them), in one
    transaction, carrying provenance forward (see the module docstring). A key's kind never changes: `delete` it
    first."""
    stamps = title.get("stamps") or {}
    if not stamps.get("resolve"):
        raise ValueError(f"title {title['key']!r}: stamps.resolve is needed (the rules version that resolved it)")
    with transaction() as conn:
        kind_id = id_of(conn, "title_kinds", title["kind"])
        via_col = _has_column(conn, "titles", "requested_via")   # (migration 15)
        row = conn.execute("SELECT id, kind_id, origin, requested_at, requested_as, links_checked_at, summary, "
                           f"wikipedia_link, {'requested_via' if via_col else 'NULL'} FROM titles WHERE key = ?",
                           (title["key"],)).fetchone()
        if row and row[1] != kind_id:
            raise ValueError(f"title {title['key']!r} is stored as another kind than {title['kind']!r}")
        prior = {"origin": row[2], "requested_at": row[3], "requested_as": row[4],
                 "links_checked_at": row[5], "summary": row[6], "wikipedia_link": row[7]} if row else {}
        merged = {c: title.get(c) if title.get(c) is not None else prior.get(c)
                  for c in ("requested_at", "requested_as", "links_checked_at", "summary", "wikipedia_link")}
        origin = "requested" if "requested" in (prior.get("origin"), title.get("origin")) else "discovered"
        values = (title["name"], title.get("year"), merged["summary"], merged["wikipedia_link"], title.get("language"),
                  origin, merged["requested_at"], merged["requested_as"], merged["links_checked_at"], stamps["resolve"])
        if row:
            tid = row[0]
            conn.execute("UPDATE titles SET name = ?, year = ?, summary = ?, wikipedia_link = ?, language = ?, "
                         "origin = ?, requested_at = ?, requested_as = ?, links_checked_at = ?, resolve_version = ? "
                         "WHERE id = ?", (*values, tid))
        else:
            tid = conn.execute("INSERT INTO titles (name, year, summary, wikipedia_link, language, origin, requested_at, "
                               "requested_as, links_checked_at, resolve_version, key, kind_id) "
                               "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                               (*values, title["key"], kind_id)).lastrowid
        if via_col and title.get("requested_via") is not None and (row is None or row[8] is None):
            # how the title was asked for: set once, never changed (a later request only adds copies: link-request R3.4)
            conn.execute("UPDATE titles SET requested_via = ? WHERE id = ?",
                         (id_of(conn, "request_sources", title["requested_via"]), tid))
        _save_extension(conn, tid, title)
        if title["kind"] == "show" and "episodes" in title:
            _save_episodes(conn, tid, title["episodes"])
        elif title["kind"] == "event" and "episodes" in title:
            _save_event_episodes(conn, tid, title["episodes"])
        if title.get("labels") is not None:
            _write_labels(conn, tid, title["kind"], title["labels"], stamps.get("tag") or TAG_VERSION)
        if title.get("renown") is not None:
            _write_renown(conn, tid, title["renown"], stamps.get("renown") or RENOWN_VERSION)


def _need(conn, key):
    row = conn.execute("SELECT t.id, k.name FROM titles t JOIN title_kinds k ON k.id = t.kind_id WHERE t.key = ?",
                       (key,)).fetchone()
    if row is None:
        raise UnknownTitle(key)
    return row


def save_labels(key, labels, version=TAG_VERSION):
    """Replace a title's labels and their sources, and stamp `tag_version`. If `labels` has `episodes` (a list of
    `{season_number, episode_number, rating, rating_source}`), the show's episode ratings are replaced with those:
    episodes not listed lose theirs."""
    with transaction() as conn:
        tid, kind = _need(conn, key)
        _write_labels(conn, tid, kind, labels, version)
        if "episodes" in labels:
            conn.execute("UPDATE episodes SET rating_id = NULL, rating_source_id = NULL WHERE show_id = ?", (tid,))
            for e in labels["episodes"]:
                cur = conn.execute("UPDATE episodes SET rating_id = ?, rating_source_id = ? WHERE show_id = ? AND "
                                   "season_number = ? AND episode_number = ?",
                                   (id_of(conn, "ratings", e.get("rating")),
                                    id_of(conn, "value_sources", e.get("rating_source")), tid, e["season_number"],
                                    e["episode_number"]))
                if cur.rowcount != 1:
                    raise KeyError(f"{key}: no episode {e['season_number']}x{e['episode_number']} to rate")


def seed_candidates(conn):
    """Every show and film, for the Wikipedia-list seed (retire-programmes-json R2), on the caller's connection:
    `[{id, key, kind, name, first_year, last_year, network, wikipedia_link}]` (a film's years and network None)."""
    link = "t.wikipedia_link" if _has_column(conn, "titles", "wikipedia_link") else "NULL"   # before migration 4
    rows = conn.execute(
        f"SELECT t.id, t.key, k.name, t.name, s.first_year, s.last_year, s.network, {link}, t.year "
        "FROM titles t JOIN title_kinds k ON k.id = t.kind_id LEFT JOIN shows s ON s.title_id = t.id "
        "WHERE k.name IN ('show', 'film') ORDER BY t.id")
    return [{"id": r[0], "key": r[1], "kind": r[2], "name": r[3], "first_year": r[4] or r[8], "last_year": r[5],
             "network": r[6], "wikipedia_link": r[7]} for r in rows]


def fill_wikipedia_link(conn, title_id, link):
    """Set a title's Wikipedia link only where it has none, on the caller's connection (the seed migration's).
    Returns whether it was set."""
    return conn.execute("UPDATE titles SET wikipedia_link = ? WHERE id = ? AND wikipedia_link IS NULL",
                        (link, title_id)).rowcount == 1


def save_enrichment(key, field, value, replace=False):
    """Fill one title column that `enrich` finds (`summary` or `wikipedia_link`) with `value`. Returns
    `("saved", None)`, or `("held", stored)` when the title already has a value and `replace` is false: nothing is
    written then (R4.4a). Only the one column changes."""
    if field not in ENRICHED:
        raise ValueError(f"{field!r} is not a column enrich fills (summary, wikipedia_link)")
    if not value:
        raise ValueError(f"{key}: nothing to save for {field}")
    with transaction() as conn:
        tid, _ = _need(conn, key)
        stored = conn.execute(f"SELECT {field} FROM titles WHERE id = ?", (tid,)).fetchone()[0]
        if stored and not replace:
            return "held", stored
        conn.execute(f"UPDATE titles SET {field} = ? WHERE id = ?", (value, tid))
    return "saved", None


def set_wikipedia_link(key, link):
    """Set (or, with None, empty) a title's Wikipedia link: the owner's word, from the Titles page. `save_enrichment`
    only fills; this replaces."""
    with transaction() as conn:
        tid, _ = _need(conn, key)
        conn.execute("UPDATE titles SET wikipedia_link = ? WHERE id = ?", (link or None, tid))


def save_episode_summaries(key, summaries, replace=False):
    """Fill a show's episode summaries, `{tvmaze episode id: text}`, matching `episodes.tvmaze_id`; only that column,
    in one transaction. An episode that already has a summary is "held" (kept) unless `replace`; an id the show has
    no episode for is "unmatched"; an empty text is ignored. Returns `{"saved": n, "held": n, "unmatched": n}`."""
    counts = {"saved": 0, "held": 0, "unmatched": 0}
    with transaction() as conn:
        tid, kind = _need(conn, key)
        if kind != "show":
            raise ValueError(f"{key} is a {kind}: only a show has episodes")
        stored = {}
        for eid, tvmaze, summary in conn.execute(
                "SELECT id, tvmaze_id, summary FROM episodes WHERE show_id = ? AND tvmaze_id IS NOT NULL", (tid,)):
            stored.setdefault(tvmaze, []).append((eid, summary))
        for tvmaze, text in summaries.items():
            if not text:
                continue
            if tvmaze not in stored:
                counts["unmatched"] += 1
                continue
            for eid, summary in stored[tvmaze]:
                if summary and not replace:
                    counts["held"] += 1
                else:
                    conn.execute("UPDATE episodes SET summary = ? WHERE id = ?", (text, eid))
                    counts["saved"] += 1
    return counts


def save_renown(key, renown, version=RENOWN_VERSION):
    """Keep a title's renown (`score`, `renown_confidence`, `wikipedia_views`, `tmdb_votes`) and stamp
    `renown_version`."""
    with transaction() as conn:
        _write_renown(conn, _need(conn, key)[0], renown, version)


def delete(key, force=False):
    """Remove a title, its episodes, labels and copies. A `requested` title (it records a human's request) is kept
    unless `force`. Returns True if it was deleted."""
    with transaction() as conn:
        row = conn.execute("SELECT id, origin FROM titles WHERE key = ?", (key,)).fetchone()
        if row is None or (row[1] == "requested" and not force):
            return False
        tid = row[0]
        if _has_table(conn, "owner_requests"):
            owner_requests.detach_title(conn, tid)   # (kept as history, before the copies they name go)
        if _has_table(conn, "title_values"):
            title_values.delete_for_title(conn, tid)   # (the owner's values go with their title)
        copies.delete_for_title(key)
        conn.execute("DELETE FROM episode_seasonal WHERE episode_id IN (SELECT id FROM episodes WHERE show_id = ?)",
                     (tid,))
        conn.execute("DELETE FROM episodes WHERE show_id = ?", (tid,))
        conn.execute("DELETE FROM title_genres WHERE title_id = ?", (tid,))
        conn.execute("DELETE FROM title_countries WHERE title_id = ?", (tid,))
        conn.execute("DELETE FROM title_dayparts WHERE title_id = ?", (tid,))
        conn.execute("DELETE FROM title_seasonal WHERE title_id = ?", (tid,))
        conn.execute("DELETE FROM shows WHERE title_id = ?", (tid,))
        conn.execute("DELETE FROM films WHERE title_id = ?", (tid,))
        conn.execute("DELETE FROM segments WHERE title_id = ?", (tid,))
        if _has_table(conn, "events"):
            conn.execute("DELETE FROM events WHERE title_id = ?", (tid,))
        conn.execute("DELETE FROM titles WHERE id = ?", (tid,))
    return True


# ---------- the catalogue's titles, as its readers take them ----------

EPISODIC = ("show", "event")   # the kinds with episodes (library/kinds.py; the store reaches nothing above it)


def _set_present(out, key, value):
    """Set only a known value: a missing one is left out, not written as None."""
    if value is not None:
        out[key] = value


def _title_labels(conn):
    """{title id: {"genres": [...], "subjects": [...], "countries": [...], "dayparts": [...], "seasonal": [...]}}."""
    out = collections.defaultdict(lambda: collections.defaultdict(list))
    for tid, name, role in conn.execute("SELECT tg.title_id, g.name, tg.role FROM title_genres tg "
                                        "JOIN genres g ON g.id = tg.genre_id ORDER BY tg.title_id, tg.sort"):
        out[tid]["genres" if role == "genre" else "subjects"].append(name)
    for tid, name in conn.execute("SELECT tc.title_id, c.name FROM title_countries tc JOIN countries c "
                                  "ON c.id = tc.country_id ORDER BY tc.title_id, tc.sort"):
        out[tid]["countries"].append(name)
    for tid, name in conn.execute("SELECT td.title_id, d.name FROM title_dayparts td JOIN dayparts d "
                                  "ON d.id = td.daypart_id ORDER BY td.title_id, d.sort"):
        out[tid]["dayparts"].append(name)
    for tid, name in conn.execute("SELECT ts.title_id, s.name FROM title_seasonal ts JOIN seasonal_kinds s "
                                  "ON s.id = ts.seasonal_kind_id ORDER BY ts.title_id, s.sort"):
        out[tid]["seasonal"].append(name)
    return out


def _decade(year):
    return f"{str(year)[2]}0s" if year else None


def catalogue_titles(kind=None, conn=None):
    """Every title (or every one of a `kind`), as the scheduler, the site, the shop and the reports read
    them: its columns, labels, and `seasons` and `episodes` lists. Not yet measured: what its copies give
    (copies, availability, completeness) is the library's to count (`library.catalogue.titles`), as the store
    reaches nothing above it."""
    conn = conn or connection()
    labels = _title_labels(conn)
    sources = dict(conn.execute("SELECT id, name FROM value_sources"))
    titles = {}
    where, args = ("WHERE k.name = ?", (kind,)) if kind else ("", ())
    for row in conn.execute(
            "SELECT t.id, t.key, k.name, t.name, t.year, t.summary, t.language, t.origin, t.links_checked_at, "
            "t.requested_at, r.name, t.rating_source_id, t.rerated, au.name, t.audience_source_id, t.animated, "
            "fs.name, t.renown_score, t.renown_confidence, t.wikipedia_views, t.tmdb_votes, t.tag_version, "
            "s.tvmaze_id, s.tmdb_id, s.tvmaze_name, s.tvmaze_type, s.network, s.runtime, s.link, s.matched, "
            "fo.name, s.first_year, s.last_year, f.tmdb_id, f.matched, sr.name, sg.recorded_on, sg.region, "
            "t.first_shown_on_source_id, t.animated_source_id, s.format_source_id, t.wikipedia_link, "
            "ev.tmdb_movie_id, ev.tmdb_tv_id, ev.tvmaze_id, ev.matched, fe.name, ev.format_source_id "
            "FROM titles t JOIN title_kinds k ON k.id = t.kind_id LEFT JOIN ratings r ON r.id = t.rating_id "
            "LEFT JOIN audiences au ON au.id = t.audience_id "
            "LEFT JOIN first_shown_on_channels fs ON fs.id = t.first_shown_on_id "
            "LEFT JOIN shows s ON s.title_id = t.id LEFT JOIN formats fo ON fo.id = s.format_id "
            "LEFT JOIN films f ON f.title_id = t.id LEFT JOIN segments sg ON sg.title_id = t.id "
            "LEFT JOIN events ev ON ev.title_id = t.id LEFT JOIN formats fe ON fe.id = ev.format_id "
            f"LEFT JOIN segment_roles sr ON sr.id = sg.role_id {where} ORDER BY t.name", args):
        (tid, key, k, name, year, summary, language, origin, checked, requested, rating, rating_src, rerated,
         audience, audience_src, animated, first_shown_on, score, renown_conf, views, votes, tag_version,
         tvmaze, s_tmdb, tvmaze_name, tvmaze_type, network, runtime, link, s_matched, fmt, first_year, last_year,
         f_tmdb, f_matched, role, recorded_on, region, fso_src, anim_src, fmt_src, wikipedia_link,
         e_movie, e_tv, e_tvmaze, e_matched, e_fmt, e_fmt_src) = row
        if k == "event":   # (link-request design 2: an event's listing, if any, and its format are on `events`)
            tvmaze, fmt, fmt_src = e_tvmaze, e_fmt, e_fmt_src
        t = {"key": key, "kind": k, "name": name, "year": year, "tvmaze": tvmaze,
             "tmdb": s_tmdb if k == "show" else (e_movie or e_tv) if k == "event" else f_tmdb,
             "origin": origin, "links_checked_at": checked, "requested_at": requested}
        _set_present(t, "language", language)
        _set_present(t, "wikipedia_link", wikipedia_link)   # the panel's "about the show" link (scheduler-rebuild R2)
        if k == "show":
            years = [first_year, last_year] if first_year is not None else []
            t.update(matched=s_matched, years=sorted(set(years)))
            for f, v in (("tvmaze_name", tvmaze_name), ("tvmaze_type", tvmaze_type), ("network", network),
                         ("runtime", runtime), ("summary", summary), ("link", link)):
                _set_present(t, f, v)
        elif k == "film":
            _set_present(t, "matched", f_matched)
            _set_present(t, "summary", summary)
        elif k == "event":
            _set_present(t, "matched", e_matched)
            _set_present(t, "summary", summary)
        else:
            _set_present(t, "role", role)
            _set_present(t, "date", recorded_on)
            _set_present(t, "region", region)
        if tag_version is not None:
            lab = labels.get(tid, {})
            hand = sorted({f for f, sid in (("first_shown_on", fso_src), ("animated", anim_src), ("format", fmt_src),
                                            ("audience", audience_src), ("rating", rating_src))
                           if sid is not None and sources.get(sid) == "hand"})
            t.update(genres=list(lab.get("genres", [])), subjects=list(lab.get("subjects", [])),
                     rating=rating, rating_source=sources.get(rating_src), rerated=rerated,
                     countries=list(lab.get("countries", [])), audience=audience, hand=hand,
                     renown={"tmdb_votes": votes, "wikipedia_views": views, "score": score,
                             "renown_confidence": renown_conf})
            if animated is not None:
                t["animated"] = bool(animated)
            if k in EPISODIC:
                t.update(format=fmt, dayparts=list(lab.get("dayparts", [])), first_shown_on=first_shown_on)
            elif k == "film":
                t["seasonal"] = list(lab.get("seasonal", []))
                if first_shown_on is not None:
                    t["first_shown_on"] = first_shown_on
            else:
                t["first_shown_on"] = first_shown_on
        t["seasons"], t["episodes"] = [], []
        t["_id"] = tid
        titles[tid] = t
    seasonal = collections.defaultdict(list)
    for eid, name in conn.execute("SELECT es.episode_id, s.name FROM episode_seasonal es JOIN seasonal_kinds s "
                                  "ON s.id = es.seasonal_kind_id ORDER BY es.episode_id, s.sort"):
        seasonal[eid].append(name)
    for row in conn.execute(
            "SELECT e.id, e.show_id, e.season_number, e.episode_number, e.title, e.aired, e.tvmaze_id, e.special, "
            "e.special_listed, sk.name, e.aired_in_season, r.name, vs.name, e.summary FROM episodes e "
            "LEFT JOIN special_kinds sk ON sk.id = e.special_kind_id LEFT JOIN ratings r ON r.id = e.rating_id "
            "LEFT JOIN value_sources vs ON vs.id = e.rating_source_id "
            "ORDER BY e.show_id, e.season_number, e.episode_number"):
        eid, show, season, number, title, aired, tvmaze, special, listed, skind, ais, rating, rsrc, summary = row
        if show not in titles:
            continue
        e = {"season": season, "number": number, "title": title, "aired": aired, "tvmaze": tvmaze,
             "special": bool(special), "special_listed": bool(listed), "seasonal": seasonal.get(eid, [])}
        _set_present(e, "summary", summary)   # the episode blurb, for the panel (scheduler-rebuild R2)
        _set_present(e, "special_kind", skind)
        _set_present(e, "aired_in_season", ais)
        if rating:
            e["rating"], e["rating_source"] = rating, rsrc
        titles[show]["episodes"].append(e)
    for t in titles.values():
        del t["_id"]
        if t["kind"] in EPISODIC:
            t["seasons"] = _seasons(t["episodes"])
    return list(titles.values())


def _seasons(episodes):
    """A show's seasons as today's rows, from its episodes (season figures are a view in F2, R11.4)."""
    by_number = collections.defaultdict(list)
    for e in episodes:
        by_number[e["season"]].append(e)
    seasons = []
    for number in sorted(by_number):
        eps = by_number[number]
        regular = [e for e in eps if e["season"] and not e["special"]]
        ys = sorted(int(e["aired"][:4]) for e in eps if e.get("aired"))
        s = {"number": number, "first_aired": min((e["aired"] for e in regular if e.get("aired")), default=None),
             "year": ys[0] if ys else None, "decade": _decade(ys[0]) if ys else None}
        if number:
            s["episodes_listed"] = len(regular)
        seasons.append(s)
    return seasons
