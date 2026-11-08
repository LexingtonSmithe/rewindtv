"""The legacy reads (contract section 6) on the F2 schema: today's shapes, built from the new tables, so the readers
not yet rewritten (schedule, select, plan, site_catalogue, …) run unchanged on the new database, and the cut-over
comparison (R16.5) compares like with like. Temporary: each function goes when its last reader is rewritten.

Crawl-era fields the old rows carried and F2 doesn't store are worked out from the catalogue (contract decision 4):
an upload's `programme` is the name of the title it's a copy of; `soap`/`news`, that title's Soap/News genre;
`special`, the copy was placed as one; a tape's `channel`, where it was recorded; `source`, archive.org.
"""
import collections
import json
import zlib

from .connect import connection

ARCHIVE = "archive.org"
EPISODIC = ("show", "event")   # the kinds with episodes (library/kinds.py; the store reaches nothing above it)
COUNTRY_BACK = {"GB": "uk", "US": "us"}   # adverts kept them lower-case, as "uk"


def _put(out, key, value):
    """Set only what the old row would have had: a missing value is left out, not written as None."""
    if value is not None:
        out[key] = value


def load_items(conn):
    """One entry per accepted file, one per classified rejected item, as store.items.load_items() gives them."""
    names = {}
    for fid, title, genres, how in conn.execute(
            "SELECT c.media_file_id, t.name, "
            "(SELECT group_concat(g.name, '|') FROM title_genres tg JOIN genres g ON g.id = tg.genre_id "
            " WHERE tg.title_id = t.id AND tg.role = 'genre'), m.name "
            "FROM copies c JOIN titles t ON t.id = c.title_id JOIN title_kinds k ON k.id = t.kind_id "
            "JOIN match_methods m ON m.id = c.method_id WHERE c.replaced_by IS NULL "
            "ORDER BY k.name != 'show', c.id"):   # a show's name first; else whatever it's a copy of (a film)
        names.setdefault(fid, (title, set((genres or "").split("|")), how))
    out = []
    for row in conn.execute(
            "SELECT f.id, f.key, f.file_name, f.title, f.year, k.name, f.duration, f.chapters, tm.name, n.name, "
            "f.playable, f.checked_at, f.fail_count, f.nsfw, a.identifier, a.description, a.date, a.region, "
            "a.added_at, rc.name, ac.name, r.name, co.name, f.broken, a.title "
            "FROM media_files f JOIN archive_items a ON a.id = f.item_id JOIN media_kinds k ON k.id = f.kind_id "
            "LEFT JOIN timings tm ON tm.id = f.timing_id LEFT JOIN nudity_levels n ON n.id = f.nudity_id "
            "LEFT JOIN recording_channels rc ON rc.id = a.recorded_from_id "
            "LEFT JOIN adverts ad ON ad.media_file_id = f.id "
            "LEFT JOIN advert_categories ac ON ac.id = ad.category_id LEFT JOIN ratings r ON r.id = ad.age_rating_id "
            "LEFT JOIN countries co ON co.id = ad.country_id "
            # Only files still in the current catalogue: one with a live copy (not displaced by consolidation),
            # matching every other live read here. Adverts aren't copies of a title (no copy row), so they're
            # kept by kind; episode/film/tape files without a live copy are history and left out.
            "WHERE k.name = 'advert' OR EXISTS "
            "(SELECT 1 FROM copies c WHERE c.media_file_id = f.id AND c.replaced_by IS NULL)"):
        (fid, key, file_name, title, year, kind, duration, chapters, timing, nudity, playable, checked, fails, nsfw,
         identifier, description, date, region, added, recorded, category, age, country, broken, item_title) = row
        e = {"id": identifier}
        if key != identifier:
            e["key"] = key
        e.update(kind=kind, status="ok", title=title, file=file_name)
        _put(e, "item_title", item_title)   # the archive item's own title (place.item_series)
        for k, v in (("added", added), ("year", year), ("duration", duration),
                     ("chapters", json.loads(chapters) if chapters else None), ("timing", timing),
                     ("nudity", nudity)):
            _put(e, k, v)
        e["description"] = description   # every accepted file had one (possibly empty)
        if kind != "film":   # and every one but a film had a date and region, even when not known
            e["region"], e["date"] = region, date
        else:
            _put(e, "region", region)
            _put(e, "date", date)
        if checked is not None or fails:
            e["checked"], e["fails"] = checked, fails
        _put(e, "playable", None if playable is None else bool(playable))
        _put(e, "broken", broken)   # so the pick (library.copies.usable) drops a broken file, not only availability
        if nsfw:
            e["nsfw"] = True
        if kind == "tape":
            e["channel"] = recorded
        if kind == "advert":
            e.update(category=category, audience="children" if age == "U" else "general",
                     country=COUNTRY_BACK.get(country, country))
        if fid in names:
            programme, genres, how = names[fid]
            if kind == "episode":
                e["programme"] = programme
                if "Soap" in genres:
                    e["soap"] = True
                if "News" in genres:
                    e["news"] = True
            if how == "special":
                e["special"] = True
        e["source"] = ARCHIVE
        out.append(e)
    for identifier, title, reason, added, year in conn.execute(
            "SELECT identifier, title, reason, added_at, year FROM archive_items "
            "WHERE status = 'rejected' AND reason IS NOT 'not classified'"):
        e = {"id": identifier, "kind": "rejected", "title": title, "status": "rejected", "reason": reason,
             "added": added}
        _put(e, "year", year)
        out.append(e)
    out.sort(key=lambda e: e.get("key", e["id"]))
    return out


def load_matches(conn):
    """{item key: {title, season, number, how, score}} from the copies not displaced. `score` is the copy's
    confidence parts (`agrees`, `disagrees`, `basis`, `total`, from the `copy_scores` view) for the readers that
    rank or filter by it (plan's `min_copy_confidence`); legacy readers ignore it."""
    return {key: {"title": title, "season": season, "number": number, "how": how, "wrong_reason": wrong_reason,
                  "score": {"agrees": agrees, "disagrees": disagrees, "basis": basis, "total": total}}
            for key, title, season, number, how, wrong_reason, agrees, disagrees, basis, total in conn.execute(
                "SELECT f.key, t.key, COALESCE(e.season_number, c.season_number), e.episode_number, m.name, "
                "c.wrong_reason, s.agrees, s.disagrees, s.basis, s.total "
                "FROM copies c JOIN media_files f ON f.id = c.media_file_id JOIN titles t ON t.id = c.title_id "
                "LEFT JOIN episodes e ON e.id = c.episode_id JOIN match_methods m ON m.id = c.method_id "
                "JOIN copy_scores s ON s.copy_id = c.id WHERE c.replaced_by IS NULL")}

def loudness(conn, with_estimates=False):
    rows = conn.execute("SELECT a.identifier || '/' || f.file_name, l.lufs, l.estimated FROM loudness l "
                        "JOIN media_files f ON f.id = l.media_file_id JOIN archive_items a ON a.id = f.item_id")
    return {k: (v, bool(e)) for k, v, e in rows} if with_estimates else {k: v for k, v, _ in rows}


def archive_meta(conn, identifier):
    row = conn.execute("SELECT raw FROM archive_items WHERE identifier = ? AND raw IS NOT NULL",
                       (identifier,)).fetchone()
    return json.loads(zlib.decompress(row[0])) if row else None


def _labels(conn):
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


def load_titles(conn, kind=None, completeness=None, items=None, matches=None):
    """Every title (or every one of a `kind`) as store.titles.load_titles() gives it: columns, labels, measures, and
    `seasons` and `episodes` lists. `completeness` is tag's measure (passed in: the store doesn't import tag), and
    `items`/`matches` the legacy shapes the measures are counted from, as tag counts them."""
    from ..library.copies import copies as build_copies
    items = items if items is not None else {e.get("key", e["id"]): e for e in load_items(conn)}
    found = build_copies(matches if matches is not None else load_matches(conn), items)
    labels = _labels(conn)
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
        _put(t, "language", language)
        _put(t, "wikipedia_link", wikipedia_link)   # the panel's "about the show" link (scheduler-rebuild R2)
        if k == "show":
            years = [first_year, last_year] if first_year is not None else []
            t.update(matched=s_matched, years=sorted(set(years)))
            for f, v in (("tvmaze_name", tvmaze_name), ("tvmaze_type", tvmaze_type), ("network", network),
                         ("runtime", runtime), ("summary", summary), ("link", link)):
                _put(t, f, v)
        elif k == "film":
            _put(t, "matched", f_matched)
            _put(t, "summary", summary)
        elif k == "event":
            _put(t, "matched", e_matched)
            _put(t, "summary", summary)
        else:
            _put(t, "role", role)
            _put(t, "date", recorded_on)
            _put(t, "region", region)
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
        _put(e, "summary", summary)   # the episode blurb, for the panel (scheduler-rebuild R2)
        _put(e, "special_kind", skind)
        _put(e, "aired_in_season", ais)
        if rating:
            e["rating"], e["rating_source"] = rating, rsrc
        titles[show]["episodes"].append(e)
    for t in titles.values():
        del t["_id"]
        if t["kind"] in EPISODIC:
            t["seasons"] = _seasons(t["episodes"])
    out = list(titles.values())
    measure(out, found, completeness)
    return out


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


def measure(titles, found, completeness):
    """The measures tag stores, counted now from the copies (in place): per episode `copies`/`available`, per show
    completeness (and each season's), episodes listed and available, copies, only-broken; per film or segment
    `copies`/`available`. Shared with the comparison, so both sides are counted the same way, from live data."""
    from ..library.copies import available, only_broken, usable
    for t in titles:
        here = found.get(t["key"], {})
        matched = available(here)
        if t["kind"] in EPISODIC:
            for e in t["episodes"]:
                e["copies"] = len(here.get((e["season"], e["number"]), []))
                e["available"] = (e["season"], e["number"]) in matched
            # An event's episode list is the catalogue's own (made from its requests), so it's always measured.
            listed = bool(t.get("tvmaze")) or t["kind"] == "event"
            measured = completeness(t["episodes"], matched, listed) if completeness else None
            for s in t["seasons"]:
                s["completeness"] = (measured or {}).get("seasons", {}).get(s["number"])
            regular = [e for e in t["episodes"] if e["season"] and not e.get("special")]
            if "genres" in t:
                t.update(completeness=measured["show"] if measured else None,
                         episodes_listed=len(regular) if listed else None,
                         episodes_available=sum(1 for e in regular if (e["season"], e["number"]) in matched),
                         copies=sum(len(cs) for cs in here.values()), only_broken=len(only_broken(here)))
        elif "genres" in t:
            mine = [c for cs in here.values() for c in cs]
            t.update(copies=len(mine), available=any(usable(c) for c in mine))


# ---------- without a connection: the same reads for the services that still want today's shapes ----------

def legacy_items():
    """load_items() on this database."""
    return load_items(connection())


def legacy_matches():
    """load_matches() on this database."""
    return load_matches(connection())


def legacy_loudness(with_estimates=False):
    """loudness() on this database."""
    return loudness(connection(), with_estimates)


def legacy_titles(kind=None, completeness=None):
    """load_titles() on this database (`completeness`: tag's measure, passed in by the caller)."""
    return load_titles(connection(), kind, completeness)
