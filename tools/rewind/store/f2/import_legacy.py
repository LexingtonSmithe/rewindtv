"""`import-legacy` (foundations R16.2–R16.4, contract section 7): fill a new F2 database from today's.

Read-only on the old database; the new one must not exist yet (it's built here, so a wrong result is fixed by
correcting this, deleting the new file and running it again). Everything brought across is stamped `legacy`.
Writes a report of what came across, what couldn't be placed and why, and samples, to reports/function_reports/.
"""
import collections
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from ...config import ROOT
from . import schema

REPORT_DIR = ROOT / "reports" / "function_reports"
COUNTRY = {"uk": "GB", "us": "US"}   # adverts stored them lower-case and as "uk"
# What today's title JSON holds that F2 carries elsewhere, works out (a view), or leaves behind (contract section 7)
TITLE_CARRIED = {"genres", "subjects", "genres_source", "rating", "rating_source", "rerated", "countries", "audience",
                 "animated", "format", "dayparts", "first_shown_on", "seasonal", "renown", "hand", "summary",
                 "language", "matched", "tvmaze_name", "tvmaze_type", "network", "runtime", "link", "years", "date",
                 "region", "role"}
# measures are views; the crawl/match seed and its working go; TVmaze's raw genres and country are read from the
# cached listing, not copied onto the title (R11.6)
TITLE_DROPPED = {"copies", "completeness", "episodes_listed", "episodes_available", "only_broken", "available",
                 "wanted_by", "fingerprint", "names", "uploads", "decades", "tvmaze_genres", "country"}
EPISODE_CARRIED = {"tvmaze", "special", "special_listed", "special_kind", "aired_in_season", "seasonal", "rating",
                   "rating_source"}
EPISODE_DROPPED = {"copies", "available"}
ITEM_CARRIED = {"id", "key", "kind", "status", "title", "reason", "added", "year", "file", "duration", "description",
                "chapters", "timing", "nudity", "playable", "checked", "fails", "region", "date", "channel",
                "category", "audience", "country", "nsfw"}
ITEM_DROPPED = {"programme", "soap", "news", "special", "genres", "channels", "subjects", "source"}


def now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Report:
    """What came across, what didn't (and why), and samples, for the owner (R16.4)."""

    def __init__(self):
        self.read = collections.Counter()
        self.written = collections.Counter()
        self.unplaced = collections.defaultdict(list)
        self.samples = collections.defaultdict(list)

    def skip(self, what, why):
        self.unplaced[why].append(what)

    def sample(self, table, old, new):
        if len(self.samples[table]) < 3:
            self.samples[table].append((old, new))

    def write(self, path, old_path, new_path, seconds):
        lines = [f"# import-legacy — {now()}", "", f"From `{old_path}` (read-only) into `{new_path}`, "
                 f"in {seconds:.0f}s.", "", "## Rows", "", "| table | read | written |", "|---|---:|---:|"]
        for table in sorted(set(self.read) | set(self.written)):
            lines.append(f"| {table} | {self.read.get(table, '')} | {self.written.get(table, '')} |")
        lines += ["", "## Not placed", ""]
        if not self.unplaced:
            lines.append("Nothing: every row and value was carried across, or left behind by design (contract §7).")
        for why, whats in sorted(self.unplaced.items(), key=lambda kv: -len(kv[1])):
            shown = ", ".join(str(w) for w in whats[:12]) + (f", … ({len(whats)} in all)" if len(whats) > 12 else "")
            lines.append(f"- **{why}** ({len(whats)}): {shown}")
        lines += ["", "## Samples (old, then new)", ""]
        for table, pairs in sorted(self.samples.items()):
            lines.append(f"### {table}")
            for old, new in pairs:
                lines += ["", "```", json.dumps(old, ensure_ascii=False, default=str)[:600],
                          json.dumps(new, ensure_ascii=False, default=str)[:600], "```"]
            lines.append("")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path


class Ids:
    """Lookup and genre names -> ids in the new database."""

    def __init__(self, conn):
        self.maps = {t: dict(conn.execute(f"SELECT name, id FROM {t}")) for t in schema.LOOKUPS}
        self.maps["genres"] = dict(conn.execute("SELECT name, id FROM genres"))

    def of(self, table, name, report=None, what=None):
        if name is None:
            return None
        got = self.maps[table].get(name)
        if got is None and report is not None:
            report.skip(f"{what}: {name!r}", f"not in {table}")
        return got


def _bool(v):
    return None if v is None else int(bool(v))


def import_items(old, new, ids, report, stamp):
    """archive items (one per identifier, from items and archive_meta) and media files (one per accepted file),
    adverts and the loudness flag. Returns {item key: media file id}."""
    entries = collections.defaultdict(list)
    for (data,) in old.execute("SELECT data FROM items ORDER BY key"):
        e = json.loads(data)
        report.read["items"] += 1
        entries[e["id"]].append(e)
        for k in set(e) - ITEM_CARRIED - ITEM_DROPPED:
            report.skip(f"{e.get('key', e['id'])}.{k}", "unknown item field")
    measured = {k for (k,) in old.execute("SELECT key FROM loudness")}
    meta = {i: (m, ) for i, m in old.execute("SELECT identifier, meta FROM archive_meta")}
    report.read["archive_meta"] = len(meta)
    file_ids = {}
    for identifier in sorted(set(entries) | set(meta)):
        es = entries.get(identifier, [])
        ok = [e for e in es if e["status"] == "ok"]
        first = (ok or es or [{}])[0]
        status = "ok" if ok else "rejected"
        reason = None if ok else (first.get("reason") or ("not classified" if not es else None))
        recorded = None
        if any(e.get("kind") == "tape" for e in ok):
            ch = next(e.get("channel") for e in ok if e.get("kind") == "tape")
            recorded = ids.maps["recording_channels"].get(ch)
            if ch and recorded is None:
                report.skip(f"{identifier}: {ch!r}", "tape channel not a recording channel (left empty)")
        raw = meta.get(identifier, (None,))[0]
        item_id = new.execute(
            "INSERT INTO archive_items (identifier, title, description, date, year, region, added_at, status, reason, "
            "raw, fetched_at, recorded_from_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (identifier, first.get("title"), first.get("description"), first.get("date"),
             first.get("year") if not ok else None, first.get("region"), first.get("added"), status, reason,
             raw, stamp if raw is not None else None, recorded)).lastrowid
        report.written["archive_items"] += 1
        for e in ok:
            key = e.get("key", e["id"])
            fid = new.execute(
                "INSERT INTO media_files (item_id, file_name, key, title, year, kind_id, duration, chapters, timing_id, "
                "nudity_id, playable, checked_at, fail_count, nsfw, loudness_check) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (item_id, e["file"], key, e.get("title"), e.get("year"),
                 ids.of("media_kinds", e["kind"], report, key), e.get("duration"),
                 json.dumps(e.get("chapters") or [], ensure_ascii=False),
                 ids.of("timings", e.get("timing"), report, key), ids.of("nudity_levels", e.get("nudity"), report, key),
                 _bool(e.get("playable")), e.get("checked"), e.get("fails") or 0, int(bool(e.get("nsfw"))),
                 int(f"{e['id']}/{e['file']}" in measured))).lastrowid
            file_ids[key] = fid
            report.written["media_files"] += 1
            report.sample("media_files", e, {"key": key, "file_name": e["file"], "kind": e["kind"]})
            if e["kind"] == "advert":
                new.execute("INSERT INTO adverts (media_file_id, category_id, age_rating_id, country_id, year) "
                            "VALUES (?, ?, ?, ?, ?)",
                            (fid, ids.of("advert_categories", e.get("category") or "general", report, key),
                             ids.of("ratings", "U") if e.get("audience") == "children" else None,
                             ids.of("countries", COUNTRY.get(e.get("country"), e.get("country")), report, key),
                             e.get("year")))
                report.written["adverts"] += 1
    return file_ids


def import_loudness(old, new, report):
    files = {f"{i}/{f}": fid for fid, i, f in new.execute(
        "SELECT m.id, a.identifier, m.file_name FROM media_files m JOIN archive_items a ON a.id = m.item_id")}
    for key, lufs, estimated, measured in old.execute("SELECT key, lufs, estimated, measured FROM loudness"):
        report.read["loudness"] += 1
        fid = files.get(key)
        if fid is None:
            report.skip(key, "loudness of a rejected file (dropped: nothing plays it)")
            continue
        new.execute("INSERT INTO loudness (media_file_id, lufs, estimated, measured_at, method_version) "
                    "VALUES (?, ?, ?, ?, 'legacy')", (fid, lufs, int(bool(estimated)), measured or now()))
        report.written["loudness"] += 1


def _source(ids, name, report, what):
    return ids.of("value_sources", name or "legacy", report, what)


def import_titles(old, new, ids, report, item_channels):
    """titles, their extensions, labels and episodes. Returns {title key: title id}."""
    title_ids = {}
    for key, kind, name, year, tvmaze, tmdb, origin, checked, requested, data in old.execute(
            "SELECT key, kind, name, year, tvmaze, tmdb, origin, links_checked_at, requested_at, data FROM titles"):
        report.read["titles"] += 1
        d = json.loads(data)
        for k in set(d) - TITLE_CARRIED - TITLE_DROPPED:
            report.skip(f"{key}.{k}", "unknown title field")
        hand = set(d.get("hand") or [])
        renown = d.get("renown") or {}

        def src(field, default="legacy", hand=hand, key=key):   # (bound now: it's called inside this loop)
            return _source(ids, "hand" if field in hand else default, report, key)
        tagged = "genres" in d
        tid = new.execute(
            "INSERT INTO titles (key, kind_id, name, year, summary, language, origin, requested_at, links_checked_at, "
            "rating_id, rating_source_id, rerated, audience_id, audience_source_id, animated, animated_source_id, "
            "first_shown_on_id, first_shown_on_source_id, renown_score, renown_confidence, wikipedia_views, tmdb_votes, "
            "resolve_version, tag_version, renown_version) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'legacy', ?, ?)",
            (key, ids.of("title_kinds", kind, report, key), name, year, d.get("summary"), d.get("language"), origin,
             requested, checked,
             ids.of("ratings", d.get("rating"), report, key),
             _source(ids, d.get("rating_source"), report, key) if d.get("rating") else None, d.get("rerated"),
             ids.of("audiences", d.get("audience"), report, key), src("audience") if d.get("audience") else None,
             _bool(d.get("animated")), src("animated") if d.get("animated") is not None else None,
             ids.of("first_shown_on_channels", d.get("first_shown_on"), report, key),
             src("first_shown_on") if d.get("first_shown_on") else None,
             renown.get("score"), renown.get("renown_confidence", renown.get("confidence")),
             renown.get("wikipedia_views"), renown.get("tmdb_votes"),
             "legacy" if tagged else None, "legacy" if "score" in renown else None)).lastrowid
        title_ids[key] = tid
        report.written["titles"] += 1
        report.sample(f"titles ({kind})", {"key": key, **{k: d.get(k) for k in ("genres", "rating", "audience")}},
                      {"id": tid, "key": key})
        years = d.get("years") or []
        if kind == "show":
            new.execute("INSERT INTO shows (title_id, tvmaze_id, tmdb_id, tvmaze_name, tvmaze_type, network, runtime, "
                        "link, matched, format_id, format_source_id, first_year, last_year) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (tid, tvmaze, tmdb, d.get("tvmaze_name"), d.get("tvmaze_type"), d.get("network"),
                         d.get("runtime"), d.get("link"), d.get("matched"), ids.of("formats", d.get("format"), report, key),
                         src("format") if d.get("format") else None, years[0] if years else None,
                         years[-1] if years else None))
        elif kind == "film":
            new.execute("INSERT INTO films (title_id, tmdb_id, release_year, runtime, matched) VALUES (?, ?, ?, ?, ?)",
                        (tid, tmdb, year, d.get("runtime"), d.get("matched")))
        elif kind == "segment":
            item_key = key.split(":", 1)[1]
            new.execute("INSERT INTO segments (title_id, role_id, recorded_on, region, channel_id) VALUES (?, ?, ?, ?, ?)",
                        (tid, ids.of("segment_roles", d.get("role") or "programme", report, key), d.get("date"),
                         d.get("region"), ids.maps["recording_channels"].get(item_channels.get(item_key))))
        source = d.get("genres_source")
        for role, names, field in (("genre", d.get("genres") or [], "genres"),
                                   ("subject", d.get("subjects") or [], "subjects")):
            for i, g in enumerate(names):
                gid = ids.of("genres", g, report, f"{key} {role}")
                if gid is not None:
                    new.execute("INSERT OR IGNORE INTO title_genres (title_id, genre_id, role, source_id, sort) "
                                "VALUES (?, ?, ?, ?, ?)", (tid, gid, role, src(field, source), i))
                    report.written["title_genres"] += 1
        for i, c in enumerate(d.get("countries") or []):
            cid = ids.of("countries", c, report, key)
            if cid is not None:
                new.execute("INSERT OR IGNORE INTO title_countries (title_id, country_id, source_id, sort) "
                            "VALUES (?, ?, ?, ?)", (tid, cid, src("countries"), i))
                report.written["title_countries"] += 1
        for p in d.get("dayparts") or []:
            new.execute("INSERT OR IGNORE INTO title_dayparts (title_id, daypart_id) VALUES (?, ?)",
                        (tid, ids.of("dayparts", p, report, key)))
        for s in d.get("seasonal") or []:
            new.execute("INSERT OR IGNORE INTO title_seasonal (title_id, seasonal_kind_id) VALUES (?, ?)",
                        (tid, ids.of("seasonal_kinds", s, report, key)))
    for title_key, season, number, title, aired, data in old.execute(
            "SELECT title_key, season, number, title, aired, data FROM episodes ORDER BY title_key, season, number"):
        report.read["episodes"] += 1
        d = json.loads(data)
        for k in set(d) - EPISODE_CARRIED - EPISODE_DROPPED:
            report.skip(f"{title_key} {season}x{number}.{k}", "unknown episode field")
        eid = new.execute(
            "INSERT INTO episodes (show_id, season_number, episode_number, title, aired, tvmaze_id, special, "
            "special_listed, special_kind_id, aired_in_season, rating_id, rating_source_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (title_ids[title_key], season, number, title, aired, d.get("tvmaze"), int(bool(d.get("special"))),
             int(bool(d.get("special_listed"))), ids.of("special_kinds", d.get("special_kind"), report, title_key),
             d.get("aired_in_season"), ids.of("ratings", d.get("rating"), report, title_key),
             _source(ids, d.get("rating_source"), report, title_key) if d.get("rating") else None)).lastrowid
        report.written["episodes"] += 1
        for s in d.get("seasonal") or []:
            new.execute("INSERT OR IGNORE INTO episode_seasonal (episode_id, seasonal_kind_id) VALUES (?, ?)",
                        (eid, ids.of("seasonal_kinds", s, report, title_key)))
    for title_key, number, data in old.execute("SELECT title_key, number, data FROM seasons"):
        report.read["seasons"] += 1
        if json.loads(data).get("rating"):
            report.skip(f"{title_key} season {number}", "a season's own rating (none expected: hand ratings are "
                                                        "applied to its episodes)")
    return title_ids


def import_copies(old, new, ids, report, file_ids, title_ids, stamp):
    episodes = {(s, n, e): eid for eid, s, n, e in new.execute(
        "SELECT id, show_id, season_number, episode_number FROM episodes")}
    for item, title_key, season, number, how in old.execute("SELECT item, title_key, season, number, how FROM matches"):
        report.read["matches"] += 1
        fid, tid = file_ids.get(item), title_ids.get(title_key)
        if fid is None or tid is None:
            report.skip(f"{item} -> {title_key}",
                        "match to a rejected upload (dropped: today's copies skip rejected uploads too)")
            continue
        eid = episodes.get((tid, season, number)) if number is not None else None
        if number is not None and eid is None:
            report.skip(f"{item} -> {title_key} {season}x{number}", "match to an episode that isn't listed")
        new.execute("INSERT INTO copies (media_file_id, title_id, episode_id, season_number, method_id, placed_at, "
                    "place_version) VALUES (?, ?, ?, ?, ?, ?, 'legacy')",
                    (fid, tid, eid, season if number is None else None, ids.of("match_methods", how, report, item),
                     stamp))
        report.written["copies"] += 1


def import_caches_and_reports(old, new, report, stamp):
    for key, value in old.execute("SELECT key, value FROM web_cache"):
        report.read["web_cache"] += 1
        new.execute("INSERT INTO web_cache (key, value, fetched_at) VALUES (?, ?, ?)", (key, value, stamp))
        report.written["web_cache"] += 1
    files = dict(new.execute("SELECT key, id FROM media_files"))
    for n, data, outcome, handled in old.execute("SELECT n, data, outcome, handled FROM reports"):
        report.read["reports"] += 1
        r = json.loads(data)
        new.execute("INSERT INTO viewer_reports (n, data, media_file_id, outcome, handled) VALUES (?, ?, ?, ?, ?)",
                    (n, data, files.get(f"{r.get('id')}/{r.get('file')}"), outcome, handled))
        report.written["viewer_reports"] += 1


def import_legacy(old_path, new_path, report_dir=None):
    """Build `new_path` from `old_path`. Returns (report path, Report)."""
    started = datetime.now()
    old_path, new_path = Path(old_path), Path(new_path)
    old = sqlite3.connect(f"file:{old_path}?mode=ro", uri=True)
    new = schema.open_new(new_path)
    report, stamp = Report(), now()
    try:
        ids = Ids(new)
        new.execute("BEGIN IMMEDIATE")
        file_ids = import_items(old, new, ids, report, stamp)
        import_loudness(old, new, report)
        item_channels = {k: c for k, c in old.execute("SELECT key, channel FROM items WHERE kind = 'tape'")}
        title_ids = import_titles(old, new, ids, report, item_channels)
        import_copies(old, new, ids, report, file_ids, title_ids, stamp)
        import_caches_and_reports(old, new, report, stamp)
        problems = new.execute("PRAGMA foreign_key_check").fetchall()
        if problems:
            raise RuntimeError(f"foreign keys broken after the import: {problems[:5]}")
        new.execute("COMMIT")
    except BaseException:
        if new.in_transaction:
            new.execute("ROLLBACK")
        new.close()
        old.close()
        new_path.unlink(missing_ok=True)
        raise
    new.close()
    old.close()
    seconds = (datetime.now() - started).total_seconds()
    path = report.write((report_dir or REPORT_DIR) / "import_legacy.md", old_path, new_path, seconds)
    return path, report
