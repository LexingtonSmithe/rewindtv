"""Owner of `archive_items`, `media_files` and `adverts`: what archive.org says an upload is (`ArchiveItem`) and the
playable files it holds (`MediaFile`), with the state of each file: its link check, viewers' marks (broken, nsfw)
and whether its loudness has been measured. `file_key` is `(identifier, file_name)` everywhere outside the store.
"""
import json
import zlib

from .connect import chunks, connection, transaction
from .lookups import id_of

FILE_SELECT = (
    "SELECT f.id, a.identifier, f.file_name, f.key, f.title, f.year, k.name, f.duration, f.chapters, tm.name, "
    "n.name, f.playable, f.checked_at, f.fail_count, f.broken, f.nsfw, f.loudness_check, ac.name, ar.name, co.name, "
    "ad.year, ad.media_file_id, f.language, f.language_mismatch "
    "FROM media_files f JOIN archive_items a ON a.id = f.item_id JOIN media_kinds k ON k.id = f.kind_id "
    "LEFT JOIN timings tm ON tm.id = f.timing_id LEFT JOIN nudity_levels n ON n.id = f.nudity_id "
    "LEFT JOIN adverts ad ON ad.media_file_id = f.id LEFT JOIN advert_categories ac ON ac.id = ad.category_id "
    "LEFT JOIN ratings ar ON ar.id = ad.age_rating_id LEFT JOIN countries co ON co.id = ad.country_id")


class UnknownFile(KeyError):
    """A file_key the store doesn't have."""

    def __str__(self):
        return f"no media file {self.args[0]!r}"


def media_file(row):
    """A MediaFile dict from a FILE_SELECT row (also used by the owners that return a copy's file)."""
    (_, identifier, file_name, _key, title, year, kind, duration, chapters, timing, nudity, playable, checked_at,
     fail_count, broken, nsfw, loudness_check, category, age_rating, country, advert_year, advert_id, language,
     language_mismatch) = row
    out = {"identifier": identifier, "file_name": file_name, "title": title, "year": year, "kind": kind,
           "duration": duration, "chapters": json.loads(chapters) if chapters else [], "timing": timing,
           "nudity": nudity, "playable": None if playable is None else bool(playable), "checked_at": checked_at,
           "fail_count": fail_count, "broken": broken, "nsfw": bool(nsfw), "loudness_check": bool(loudness_check),
           "language": language, "language_mismatch": language_mismatch}
    if advert_id is not None:
        out["advert"] = {"category": category, "age_rating": age_rating, "country": country, "year": advert_year}
    return out


def files_by_id(ids):
    """{media file id: MediaFile} (for the owners that hold file ids)."""
    conn = connection()
    out = {}
    for batch in chunks(sorted(set(ids))):
        for row in conn.execute(f"{FILE_SELECT} WHERE f.id IN ({','.join('?' * len(batch))})", batch):
            out[row[0]] = media_file(row)
    return out


def file_id(file_key, conn=None):
    """The internal id of a file (an opaque handle for the owners), or None."""
    identifier, file_name = file_key
    row = (conn or connection()).execute(
        "SELECT f.id FROM media_files f JOIN archive_items a ON a.id = f.item_id "
        "WHERE a.identifier = ? AND f.file_name = ?", (identifier, file_name)).fetchone()
    return row[0] if row else None


def _need_file(conn, file_key):
    fid = file_id(file_key, conn)
    if fid is None:
        raise UnknownFile(file_key)
    return fid


def item(identifier):
    """An ArchiveItem, or None."""
    row = connection().execute(
        "SELECT a.identifier, a.title, a.description, a.date, a.year, a.region, a.added_at, a.status, a.reason, rc.name "
        "FROM archive_items a LEFT JOIN recording_channels rc ON rc.id = a.recorded_from_id "
        "WHERE a.identifier = ?", (identifier,)).fetchone()
    keys = ("identifier", "title", "description", "date", "year", "region", "added_at", "status", "reason",
            "recorded_from")
    return dict(zip(keys, row)) if row else None


def raw_metadata(identifier, conn=None):
    """archive.org's metadata for the upload as fetched, or None."""
    row = (conn or connection()).execute("SELECT raw FROM archive_items WHERE identifier = ? AND raw IS NOT NULL",
                               (identifier,)).fetchone()
    return json.loads(zlib.decompress(row[0])) if row else None


def save_raw_metadata(identifier, meta):
    """Keep archive.org's metadata (compressed, for good). An identifier not yet classified becomes a rejected item
    with the reason `not classified`, until `save_classified` says what it is."""
    blob = zlib.compress(json.dumps(meta).encode(), 6)
    with transaction() as conn:
        conn.execute("INSERT INTO archive_items (identifier, status, reason) VALUES (?, 'rejected', 'not classified') "
                     "ON CONFLICT (identifier) DO NOTHING", (identifier,))
        conn.execute("UPDATE archive_items SET raw = ?, fetched_at = datetime('now') WHERE identifier = ?",
                     (blob, identifier))


def known_identifiers():
    """Every identifier whose metadata is kept."""
    return {i for (i,) in connection().execute("SELECT identifier FROM archive_items WHERE raw IS NOT NULL")}


def _save_item(conn, it):
    values = (it.get("title"), it.get("description"), it.get("date"), it.get("year"), it.get("region"),
              it.get("added_at"), it["status"], it.get("reason"), id_of(conn, "recording_channels", it.get("recorded_from")))
    row = conn.execute("SELECT id FROM archive_items WHERE identifier = ?", (it["identifier"],)).fetchone()
    if row:   # (an update, not a replace: the files, the raw metadata and the item's id stay)
        conn.execute("UPDATE archive_items SET title = ?, description = ?, date = ?, year = ?, region = ?, "
                     "added_at = ?, status = ?, reason = ?, recorded_from_id = ? WHERE id = ?", (*values, row[0]))
        return row[0]
    return conn.execute("INSERT INTO archive_items (title, description, date, year, region, added_at, status, reason, "
                        "recorded_from_id, identifier) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (*values, it["identifier"])).lastrowid


def _save_file(conn, item_id, identifier, f):
    chapters = json.dumps(f.get("chapters") or [], ensure_ascii=False)
    described = (f.get("title"), f.get("year"), id_of(conn, "media_kinds", f["kind"]), f.get("duration"), chapters,
                 id_of(conn, "timings", f.get("timing")), id_of(conn, "nudity_levels", f.get("nudity")))
    row = conn.execute("SELECT id FROM media_files WHERE item_id = ? AND file_name = ?",
                       (item_id, f["file_name"])).fetchone()
    if row:   # what the store knows of the file (link state, marks, loudness_check) is kept; the description and language change
        conn.execute("UPDATE media_files SET title = ?, year = ?, kind_id = ?, duration = ?, chapters = ?, "
                     "timing_id = ?, nudity_id = ?, language = COALESCE(?, language), "
                     "language_mismatch = CASE WHEN ? IS NULL THEN language_mismatch ELSE ? END WHERE id = ?",
                     (*described, f.get("language"), f.get("language"), f.get("language_mismatch"), row[0]))
        fid = row[0]
    else:
        playable = f.get("playable")
        fid = conn.execute(
            "INSERT INTO media_files (item_id, file_name, key, title, year, kind_id, duration, chapters, timing_id, "
            "nudity_id, playable, checked_at, fail_count, broken, nsfw, loudness_check, language, language_mismatch) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
            (item_id, f["file_name"], f"{identifier}/{f['file_name']}", *described,
             None if playable is None else int(bool(playable)), f.get("checked_at"), f.get("fail_count") or 0,
             f.get("broken"), int(bool(f.get("nsfw"))), f.get("language"), f.get("language_mismatch"))).lastrowid
    advert = f.get("advert")
    if advert:
        conn.execute("INSERT OR REPLACE INTO adverts (media_file_id, category_id, age_rating_id, country_id, year) "
                     "VALUES (?, ?, ?, ?, ?)",
                     (fid, id_of(conn, "advert_categories", advert["category"]),
                      id_of(conn, "ratings", advert.get("age_rating")), id_of(conn, "countries", advert.get("country")),
                      advert.get("year")))
    return fid


def save_classified(item, files):
    """Record an upload's classification (an ArchiveItem) and its accepted files (MediaFiles), keeping what the store
    already knows of each file: its link state, marks and `loudness_check`. A new file starts with its loudness
    unmeasured. Files the store has for the item that aren't listed now are left alone (copies may rest on them)."""
    with transaction() as conn:
        save_classified_in(conn, item, files)


def save_classified_in(conn, item, files):
    """save_classified on the caller's connection, so a service can save what rests on the files (a trailer's row) in
    the same transaction. Returns {file name: media file id}."""
    item_id = _save_item(conn, item)
    ids = {}
    for f in files:
        if f["identifier"] != item["identifier"]:
            raise ValueError(f"file {f['identifier']}/{f['file_name']} given with item {item['identifier']}")
        ids[f["file_name"]] = _save_file(conn, item_id, item["identifier"], f)
    return ids


def drop_unused_files(conn, file_ids):
    """Delete files nothing rests on (no copy, advert, trailer, loudness or viewer report), on the caller's
    connection: a trailer recheck's files that turn out not to be trailers, so `loudness` doesn't spend hours on them.
    Returns how many went. A file something rests on is kept."""
    gone = 0
    for fid in file_ids:
        gone += conn.execute(
            "DELETE FROM media_files WHERE id = ? AND NOT EXISTS (SELECT 1 FROM copies WHERE media_file_id = ?) "
            "AND NOT EXISTS (SELECT 1 FROM adverts WHERE media_file_id = ?) "
            "AND NOT EXISTS (SELECT 1 FROM trailers WHERE media_file_id = ?) "
            "AND NOT EXISTS (SELECT 1 FROM loudness WHERE media_file_id = ?) "
            "AND NOT EXISTS (SELECT 1 FROM viewer_reports WHERE media_file_id = ?)", (fid,) * 6).rowcount
    return gone


def reject_if_empty(conn, identifier, reason):
    """An upload left with no files is turned away, with why, so later searches leave it alone. Returns whether it was."""
    return conn.execute(
        "UPDATE archive_items SET status = 'rejected', reason = ? WHERE identifier = ? "
        "AND NOT EXISTS (SELECT 1 FROM media_files f WHERE f.item_id = archive_items.id)",
        (reason, identifier)).rowcount > 0


def _has_language_column(conn):
    """Whether `media_files.language` exists yet (migration 3). A plan run before the schema migrations have been
    applied sees it absent: every file is then "without language"."""
    return any(r[1] == "language" for r in conn.execute("PRAGMA table_info(media_files)"))


def files_without_language(conn):
    """The files whose `language` isn't set yet, with their item's identifier (so the back-fill can read the item's
    stored metadata): [(file id, identifier, file_name)] in file order. A read on a given connection, for the
    language back-fill's plan and apply (title-matching R4.4). Before the column exists (a plan run before the schema
    migrations), every file counts as without a language."""
    column = "f.language IS NULL" if _has_language_column(conn) else "1 = 1"
    return conn.execute(f"SELECT f.id, a.identifier, f.file_name FROM media_files f "
                        f"JOIN archive_items a ON a.id = f.item_id WHERE {column} "
                        f"ORDER BY f.id").fetchall()


def fill_language(conn, answers):
    """Back-fill `language` and `language_mismatch` for files that have no language yet (title-matching R4.4), on a
    given connection (the migration owns the transaction). `answers` is {file id: (language, mismatch)}; a file whose
    language is None is left out (nothing to say). Idempotent: a file whose language is already set is skipped.
    Returns how many files were filled."""
    filled = 0
    for fid, (language, mismatch) in answers.items():
        if language is None:
            continue
        if conn.execute("SELECT 1 FROM media_files WHERE id = ? AND language IS NULL", (fid,)).fetchone() is None:
            continue
        conn.execute("UPDATE media_files SET language = ?, language_mismatch = ? WHERE id = ?",
                     (language, mismatch, fid))
        filled += 1
    return filled


def language_mismatches():
    """{file_key: (language, mismatch)} for every file whose stored text pointed to a different language than its
    field (title-matching R4.4), for the `language` data-report."""
    return {(identifier, file_name): (language, mismatch) for identifier, file_name, language, mismatch
            in connection().execute(
                "SELECT a.identifier, f.file_name, f.language, f.language_mismatch FROM media_files f "
                "JOIN archive_items a ON a.id = f.item_id WHERE f.language_mismatch IS NOT NULL "
                "ORDER BY a.identifier, f.file_name")}


def file(identifier, file_name):
    """A MediaFile, or None."""
    return files([(identifier, file_name)]).get((identifier, file_name))


def files(file_keys):
    """{(identifier, file_name): MediaFile} for those that exist."""
    conn = connection()
    out = {}
    wanted = list(dict.fromkeys(file_keys))
    for batch in chunks(wanted, 250):
        marks = ",".join("(?, ?)" for _ in batch)
        args = [part for fk in batch for part in fk]
        for row in conn.execute(f"{FILE_SELECT} WHERE (a.identifier, f.file_name) IN (VALUES {marks})", args):
            out[(row[1], row[2])] = media_file(row)
    return out


def files_due_link_check(stale_before, only=None):
    """Files never confirmed playable or last checked before `stale_before` (an ISO time), of `only` (file keys) if
    given: a list of MediaFiles in key order."""
    due = "(f.playable IS NOT 1 OR f.checked_at IS NULL OR f.checked_at < ?)"
    if only is not None:
        return [f for f in _in_key_order(files(only)) if _is_due(f, stale_before)]
    rows = connection().execute(f"{FILE_SELECT} WHERE {due} ORDER BY a.identifier, f.file_name", (stale_before,))
    return [media_file(r) for r in rows]


def _is_due(f, stale_before):
    return f["playable"] is not True or f["checked_at"] is None or f["checked_at"] < stale_before


def _in_key_order(found):
    return [found[k] for k in sorted(found)]


def set_link_state(file_key, playable, checked_at, fail_count):
    """After a link check: whether it played (None: couldn't tell), when, and how many checks in a row failed."""
    with transaction() as conn:
        fid = _need_file(conn, file_key)
        conn.execute("UPDATE media_files SET playable = ?, checked_at = ?, fail_count = ? WHERE id = ?",
                     (None if playable is None else int(bool(playable)), checked_at, fail_count, fid))


def mark_broken(file_key, why):
    """Viewers' reports found the file broken (`why`); None clears the mark."""
    with transaction() as conn:
        conn.execute("UPDATE media_files SET broken = ? WHERE id = ?", (why, _need_file(conn, file_key)))


def mark_nsfw(file_key):
    with transaction() as conn:
        conn.execute("UPDATE media_files SET nsfw = 1 WHERE id = ?", (_need_file(conn, file_key),))


def files_needing_loudness(only=None):
    """MediaFiles whose `loudness_check` is false (of `only`, if given), in key order."""
    if only is not None:
        return [f for f in _in_key_order(files(only)) if not f["loudness_check"]]
    rows = connection().execute(f"{FILE_SELECT} WHERE f.loudness_check = 0 ORDER BY a.identifier, f.file_name")
    return [media_file(r) for r in rows]


def set_loudness_check(file_key, done):
    with transaction() as conn:
        conn.execute("UPDATE media_files SET loudness_check = ? WHERE id = ?",
                     (int(bool(done)), _need_file(conn, file_key)))


# ---------- the catalogue's files, as its readers take them ----------

ARCHIVE = "archive.org"
COUNTRY_BACK = {"GB": "uk", "US": "us"}   # adverts' countries, lower-case as the readers expect ("uk")


def _set_present(out, key, value):
    """Set only a known value: a missing one is left out, not written as None."""
    if value is not None:
        out[key] = value


def catalogue_files(conn=None):
    """Every file in the current catalogue (one with a live copy, or an advert), and every upload turned away with
    a reason, as the scheduler, the site, the shop and the reports read them: one dict each, keyed by its `key`
    (else its identifier). What the crawl-era rows carried and the catalogue now works out is filled in here: an
    upload's `programme` is the name of the show it's a copy of; `soap`/`news`, that show's Soap/News genre;
    `special`, the copy was placed as one; a tape's `channel`, where it was recorded; `source`, archive.org."""
    conn = conn or connection()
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
        _set_present(e, "item_title", item_title)   # the archive item's own title (place.item_series)
        for k, v in (("added", added), ("year", year), ("duration", duration),
                     ("chapters", json.loads(chapters) if chapters else None), ("timing", timing),
                     ("nudity", nudity)):
            _set_present(e, k, v)
        e["description"] = description   # every accepted file had one (possibly empty)
        if kind != "film":   # and every one but a film had a date and region, even when not known
            e["region"], e["date"] = region, date
        else:
            _set_present(e, "region", region)
            _set_present(e, "date", date)
        if checked is not None or fails:
            e["checked"], e["fails"] = checked, fails
        _set_present(e, "playable", None if playable is None else bool(playable))
        _set_present(e, "broken", broken)   # so the pick (library.copies.usable) drops a broken file, not only availability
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
        _set_present(e, "year", year)
        out.append(e)
    out.sort(key=lambda e: e.get("key", e["id"]))
    return out
