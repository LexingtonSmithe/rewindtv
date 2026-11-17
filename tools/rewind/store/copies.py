"""Owner of `copies` and `copy_checks`: where a file sits in the catalogue (a title, and a show's episode), how it got
there (`how`, a match method), the rules versions that placed and checked it, and the checks that make up its
confidence. A better copy displaces a worse one (`replaced_by`); displaced copies stay as history, out of every
read here. A Copy is the contract's section 5 dict; `file_key` is `(identifier, file_name)`.

`place_version` comes from the Copy's `stamps.place`; the checks' `confidence_version` from `stamps.confidence`, or
the `version` given to `set_checks` (default CONFIDENCE_VERSION).
"""
from . import archive
from .connect import chunks, connection, now, transaction
from .lookups import id_of

CONFIDENCE_VERSION = "2"   # the checks' rules stamp (2: every check recorded where the copy is placed, R3.7)

# The two named levels of copy confidence, as `(agrees, basis)` floors (title-matching R6.5). A copy at or above
# "settled" is left alone (R3.5). These are set from the real spread of the back-filled catalogue (R6.8): with
# `settled = (4, 4)` a copy placed by `numbers`/`title` with its link and runtime checks agreeing is settled (full
# agreement over four or more checks), while one placed by `order` (which counts half) or `date` alone, or with any
# disagreement, is not. "placed" is None: R3.1/R3.2 already reject an upload that contradicts the title at placement,
# so there is no extra placing floor; a placed copy is simply one the rules put somewhere.
LEVELS = {"settled": (4, 4), "placed": None}

COPY_SELECT = (
    "SELECT c.id, t.key, a.identifier, f.file_name, COALESCE(e.season_number, c.season_number), e.episode_number, "
    "c.start_s, c.end_s, m.name, c.placed_at, c.place_version, c.confidence_version, c.replaced_by, c.media_file_id, "
    "c.wrong_reason "
    "FROM copies c JOIN titles t ON t.id = c.title_id JOIN media_files f ON f.id = c.media_file_id "
    "JOIN archive_items a ON a.id = f.item_id JOIN match_methods m ON m.id = c.method_id "
    "LEFT JOIN episodes e ON e.id = c.episode_id")


class UnknownEpisode(KeyError):
    """A copy placed on an episode the show doesn't list."""

    def __str__(self):
        return f"no episode {self.args[0]!r}"


def _copies(conn, where, args):
    rows = conn.execute(f"{COPY_SELECT} {where} ORDER BY c.id", args).fetchall()
    found = archive.files_by_id([r[13] for r in rows])
    return [{"id": cid, "title_key": key, "file_key": (identifier, file_name), "season_number": season,
             "episode_number": number, "start_s": start, "end_s": end, "how": how, "placed_at": placed_at,
             "stamps": {"place": place, "confidence": confidence}, "replaced_by": replaced_by,
             "wrong_reason": wrong_reason, "file": found[fid]}
            for (cid, key, identifier, file_name, season, number, start, end, how, placed_at, place, confidence,
                 replaced_by, fid, wrong_reason) in rows]


def of_title(key):
    """The title's Copys not displaced, each with its file's facts."""
    return of_titles([key])[key]


def of_titles(keys):
    """{key: [Copy]} for each key given (an empty list for a title with none)."""
    conn = connection()
    out = {k: [] for k in keys}
    for batch in chunks(list(out)):
        for c in _copies(conn, f"WHERE c.replaced_by IS NULL AND t.key IN ({','.join('?' * len(batch))})", batch):
            out[c["title_key"]].append(c)
    return out


def _title_id(conn, key):
    row = conn.execute("SELECT id FROM titles WHERE key = ?", (key,)).fetchone()
    if row is None:
        raise KeyError(f"no title {key!r}")
    return row[0]


def _insert(conn, copy):
    """Insert one Copy (its checks are recorded by the caller). Returns its id."""
    tid = _title_id(conn, copy["title_key"])
    fid = archive.file_id(tuple(copy["file_key"]), conn)
    if fid is None:
        raise archive.UnknownFile(copy["file_key"])
    number, season = copy.get("episode_number"), copy.get("season_number")
    episode_id = None
    if number is not None:
        row = conn.execute("SELECT id FROM episodes WHERE show_id = ? AND season_number = ? AND episode_number = ?",
                           (tid, season, number)).fetchone()
        if row is None:
            raise UnknownEpisode(f"{copy['title_key']} {season}x{number}")
        episode_id, season = row[0], None   # (an episode copy's season is the episode's own)
    stamps = copy.get("stamps") or {}
    if not stamps.get("place"):
        raise ValueError(f"copy of {copy['title_key']}: stamps.place is needed (the rules version that placed it)")
    method_id, placed_at = id_of(conn, "match_methods", copy["how"]), copy.get("placed_at") or now()
    # A file displaced from this very spot and placed back here: its old row comes back live with the new placing,
    # rather than a second row that would clash with it on `copies_once` (which covers displaced rows too). Its
    # `wrong_reason` stays: a copy marked wrong is still wrong. A live row in the spot still raises IntegrityError.
    row = conn.execute(
        "SELECT id FROM copies WHERE replaced_by IS NOT NULL AND media_file_id = ? AND title_id = ? "
        "AND IFNULL(episode_id, 0) = IFNULL(?, 0) AND IFNULL(season_number, -1) = IFNULL(?, -1) "
        "AND IFNULL(start_s, -1) = IFNULL(?, -1)", (fid, tid, episode_id, season, copy.get("start_s"))).fetchone()
    if row is not None:
        conn.execute("DELETE FROM copy_checks WHERE copy_id = ?", (row[0],))
        conn.execute("UPDATE copies SET replaced_by = NULL, end_s = ?, method_id = ?, placed_at = ?, "
                     "place_version = ?, confidence_version = NULL WHERE id = ?",
                     (copy.get("end_s"), method_id, placed_at, stamps["place"], row[0]))
        return row[0]
    return conn.execute(
        "INSERT INTO copies (media_file_id, title_id, episode_id, season_number, start_s, end_s, method_id, placed_at, "
        "place_version, confidence_version) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (fid, tid, episode_id, season, copy.get("start_s"), copy.get("end_s"), method_id, placed_at, stamps["place"],
         None)).lastrowid


def _record_checks(conn, copy_id, checks, version):
    conn.execute("DELETE FROM copy_checks WHERE copy_id = ?", (copy_id,))
    for c in checks:
        conn.execute("INSERT INTO copy_checks (copy_id, check_id, result, detail) VALUES (?, ?, ?, ?)",
                     (copy_id, id_of(conn, "copy_check_kinds", c["check"]), c["result"], c.get("detail")))
    conn.execute("UPDATE copies SET confidence_version = ? WHERE id = ?", (version if checks else None, copy_id))


def rank_key(score):
    """How a copy ranks (R6.3), higher is better: no disagreement over any, then the more checks made (basis), then
    the larger share of them agreeing. `score` is a Score: `agrees`, `disagrees`, `basis`."""
    basis = score["basis"]
    return (score["disagrees"] == 0, basis, score["agrees"] / basis if basis else 0.0)


def outranks(a, b):
    """Whether Score `a` ranks above Score `b`."""
    return rank_key(a) > rank_key(b)


def meets(score, floor):
    """Whether a Score is at or above a floor `(agrees, basis)` (None: no floor). A copy with no checks recorded
    (`total` 0, or no Score) is neutral and passes: the import's copies have none until they are back-filled."""
    if floor is None or score is None or score.get("total", 1) == 0:
        return True
    return rank_key(score) >= rank_key({"disagrees": 0, "basis": floor[1], "agrees": floor[0]})


def is_settled(score):
    """Whether a copy is settled (R3.5): at or above LEVELS["settled"]. Playable is the caller's to check."""
    return meets(score, LEVELS["settled"])


def score_from_checks(checks, strength=1.0):
    """The Score of checks not yet stored: the `copy_scores` view in Python, so a copy about to be added can be
    ranked against one held. A placing check counts for the placing method's `strength`."""
    agrees = sum(strength if c["check"] == "placing" else 1 for c in checks if c["result"] == "agrees")
    disagrees = sum(c["result"] == "disagrees" for c in checks)
    basis = sum(c["result"] in ("agrees", "disagrees") for c in checks)
    return {"agrees": agrees, "disagrees": disagrees, "unknown": sum(c["result"] == "unknown" for c in checks),
            "basis": basis, "score": agrees / basis if basis else 0.0, "total": len(checks)}


def strengths():
    """{match method: strength}: how much a placing by that method counts as agreeing."""
    return dict(connection().execute("SELECT name, strength FROM match_methods"))


def rank_copy(playable, score):
    """How a copy ranks against another of the same spot (R6.3, and R4.1's first two steps), higher is better: a copy
    checked and playable over one never checked (`playable` None) over one known dead (False), then `rank_key` of its
    Score (None, or a copy with no checks: neutral). Ties are the pick's to break; the library's, not this owner's."""
    tier = 0 if playable is False else 2 if playable else 1
    return (tier, rank_key(score or {"agrees": 0, "disagrees": 0, "basis": 0}))
def label(score):
    """A Score as `agrees/basis of total` (R6.2): "2/2 of 9" reads as weak, a perfect score on almost nothing. `order`
    counts half, so agrees may be fractional ("1.5/2 of 9")."""
    return f"{score['agrees']:g}/{score['basis']} of {score['total']}"
def level_of(score):
    """Where a Score sits against the levels (R6.4): "unscored" (no checks recorded), "disagreeing" (any check
    disagrees), "strong" (at or above LEVELS["settled"]) or "weak" (below it). A copy with no Score is unscored."""
    if score is None or score["total"] == 0:
        return "unscored"
    if score["disagrees"]:
        return "disagreeing"
    return "strong" if is_settled(score) else "weak"
def checks_of(copy_ids):
    """{copy_id: [{check, result, detail}]} in the order the check kinds are listed, for each copy given (an empty
    list for one with none)."""
    conn = connection()
    out = {cid: [] for cid in copy_ids}
    for batch in chunks(list(out)):
        for cid, name, result, detail in conn.execute(
                "SELECT k.copy_id, n.name, k.result, k.detail FROM copy_checks k "
                "JOIN copy_check_kinds n ON n.id = k.check_id "
                f"WHERE k.copy_id IN ({','.join('?' * len(batch))}) ORDER BY k.copy_id, n.sort", batch):
            out[cid].append({"check": name, "result": result, "detail": detail})
    return out
def _usable(copy):
    """Whether a copy may play: it isn't marked wrong for its title, its file isn't marked broken and wasn't found
    dead (never checked counts)."""
    return (copy.get("wrong_reason") is None and copy["file"]["broken"] is None
            and copy["file"]["playable"] is not False)
def review(keys=None):
    """What `data-reports low-confidence` and the per-title spread (R6.4) read, from one pass over the live copies of
    these titles (every title with a copy when `keys` is None):
      "spread": {title key: {"strong", "weak", "disagreeing", "unscored"}} (counts of its copies, by `level_of`),
      "rows":   [{title_key, copy_id, file_key, season_number, episode_number, usable, score, level, checks}] for the
                copies that are weak or disagreeing, in title key then copy order,
      "open":   {title key: [(season, number)]} episodes whose every usable copy is weak or disagreeing (R3.5 would
                look for a better one); an unscored copy is neutral, as it is for `is_settled`.
    A computed read, not a SQL view: the levels are Python constants that are set from the real spread (R6.5), and a
    view would hold a second copy of them."""
    conn = connection()
    if keys is None:
        keys = [k for (k,) in conn.execute("SELECT DISTINCT t.key FROM copies c JOIN titles t ON t.id = c.title_id "
                                           "WHERE c.replaced_by IS NULL ORDER BY t.key")]
    found = of_titles(sorted(set(keys)))
    got = scores([c["id"] for cs in found.values() for c in cs])
    spread, flagged, open_eps = {}, [], {}
    for key, cs in found.items():
        counts = spread[key] = dict.fromkeys(("strong", "weak", "disagreeing", "unscored"), 0)
        usable_by_spot = {}
        for c in cs:
            level = level_of(got.get(c["id"]))
            counts[level] += 1
            if level in ("weak", "disagreeing"):
                flagged.append((key, c, level))
            if c["episode_number"] is not None and _usable(c):
                usable_by_spot.setdefault((c["season_number"], c["episode_number"]), []).append(level)
        spots = sorted(s for s, levels in usable_by_spot.items() if all(lv in ("weak", "disagreeing") for lv in levels))
        if spots:
            open_eps[key] = spots
    checks = checks_of([c["id"] for _, c, _ in flagged])
    rows = [{"title_key": key, "copy_id": c["id"], "file_key": c["file_key"], "season_number": c["season_number"],
             "episode_number": c["episode_number"], "usable": _usable(c), "score": got[c["id"]], "level": level,
             "checks": checks[c["id"]]} for key, c, level in flagged]
    return {"spread": spread, "rows": rows, "open": open_eps}
def spread(keys=None):
    """{title key: {"strong", "weak", "disagreeing", "unscored"}} counts of each title's copies (R6.4)."""
    return review(keys)["spread"]
def weak_rows(keys=None):
    """The copies that are weak or disagreeing, with their score and checks (see `review`)."""
    return review(keys)["rows"]
def weak_only_episodes(keys=None):
    """{title key: [(season, number)]} episodes held only by weak or disagreeing copies (see `review`)."""
    return review(keys)["open"]
def place(key, copies):
    """Replace a title's placements (displaced ones too) with these Copys, in one transaction. A Copy may carry
    `checks` (a list of CopyChecks), recorded with it."""
    with transaction() as conn:
        tid = _title_id(conn, key)
        _delete_title_copies(conn, tid)
        for copy in copies:
            if copy["title_key"] != key:
                raise ValueError(f"copy of {copy['title_key']!r} given for {key!r}")
            copy_id = _insert(conn, copy)
            if copy.get("checks"):
                _record_checks(conn, copy_id, copy["checks"], (copy.get("stamps") or {}).get("confidence")
                               or CONFIDENCE_VERSION)


def add(copy, checks=()):
    """One new Copy with its CopyChecks. Returns its id. A file already placed in that spot raises IntegrityError."""
    with transaction() as conn:
        copy_id = _insert(conn, copy)
        if checks:
            _record_checks(conn, copy_id, checks, (copy.get("stamps") or {}).get("confidence") or CONFIDENCE_VERSION)
    return copy_id


def replace(old_id, copy, checks=()):
    """A better copy displaces `old_id` (which keeps its row, with `replaced_by` set). Returns the new id."""
    with transaction() as conn:
        if conn.execute("SELECT 1 FROM copies WHERE id = ? AND replaced_by IS NULL", (old_id,)).fetchone() is None:
            raise KeyError(f"no copy {old_id} to replace (or it is already displaced)")
        new_id = _insert(conn, copy)
        if checks:
            _record_checks(conn, new_id, checks, (copy.get("stamps") or {}).get("confidence") or CONFIDENCE_VERSION)
        conn.execute("UPDATE copies SET replaced_by = ? WHERE id = ?", (new_id, old_id))
    return new_id


def without_checks(conn):
    """The live copies that have no checks recorded (the import's, until back-filled): [(copy id, title key,
    file_key, season, number, how)], in copy order. A read on a given connection, for the back-fill's plan and apply
    (title-matching R6.8)."""
    return [(cid, key, (identifier, file_name), season, number, how)
            for cid, key, identifier, file_name, season, number, how in conn.execute(
                "SELECT c.id, t.key, a.identifier, f.file_name, COALESCE(e.season_number, c.season_number), "
                "e.episode_number, m.name FROM copies c JOIN titles t ON t.id = c.title_id "
                "JOIN media_files f ON f.id = c.media_file_id JOIN archive_items a ON a.id = f.item_id "
                "JOIN match_methods m ON m.id = c.method_id LEFT JOIN episodes e ON e.id = c.episode_id "
                "WHERE c.replaced_by IS NULL AND NOT EXISTS (SELECT 1 FROM copy_checks k WHERE k.copy_id = c.id) "
                "ORDER BY c.id")]


def fill_checks(conn, rows, version=CONFIDENCE_VERSION):
    """Back-fill the checks of copies that have none (title-matching R6.8), on a given connection (the migration owns
    the transaction). `rows` is {copy id: [CopyCheck]}. Idempotent: a copy that already has checks is skipped, so a
    re-run changes nothing. Returns how many copies were filled."""
    filled = 0
    for copy_id, checks in rows.items():
        if conn.execute("SELECT 1 FROM copy_checks WHERE copy_id = ?", (copy_id,)).fetchone():
            continue   # already has checks (a re-run, or placed since): leave it
        if conn.execute("SELECT 1 FROM copies WHERE id = ? AND replaced_by IS NULL", (copy_id,)).fetchone() is None:
            continue   # gone or displaced since the plan was read
        _record_checks(conn, copy_id, checks, version)
        filled += 1
    return filled


def multi_copy_spots(conn):
    """The spots that hold more than one live copy and the one-copy-per-spot rule (title-matching R3.5) would collapse
    to a single keeper, on a given connection (migration 8 owns the transaction): the episode spots (a copy placed on
    an `episode_id`) and the film titles (`kind = film`, which carry no episode). A show's copies placed on no episode
    (`episode_id IS NULL`) and segments are left out — they are for `request --source recheck` to place, not a backlog
    collapse. Returns [(spot, [copy])] where `spot` is `("episode", episode_id)` or `("film", title_id)` and each copy
    is `{id, item (the file key, for the coin flip), playable (0/1/None), broken (why/None), score (a Score or None)}`,
    in spot then copy order. `score` is the `copy_scores` view's Score, so the keeper is picked with the schedule's
    exact ordering (`library.copies.pick`). A read for migration 8's plan and apply; writes nothing."""
    rows = conn.execute(
        "SELECT CASE WHEN c.episode_id IS NOT NULL THEN 'episode' ELSE 'film' END AS spot_kind, "
        "CASE WHEN c.episode_id IS NOT NULL THEN c.episode_id ELSE c.title_id END AS spot_id, "
        "c.id, f.key, f.playable, f.broken, "
        "s.agrees, s.disagrees, s.unknown, s.basis, s.total "
        "FROM copies c JOIN titles t ON t.id = c.title_id JOIN title_kinds k ON k.id = t.kind_id "
        "JOIN media_files f ON f.id = c.media_file_id JOIN copy_scores s ON s.copy_id = c.id "
        "WHERE c.replaced_by IS NULL AND (c.episode_id IS NOT NULL OR k.name = 'film') "
        "ORDER BY spot_kind, spot_id, c.id").fetchall()
    by_spot = {}
    for kind, spot_id, cid, key, playable, broken, agrees, disagrees, unknown, basis, total in rows:
        score = None if total == 0 else {"agrees": agrees, "disagrees": disagrees, "unknown": unknown,
                                         "basis": basis, "score": agrees / basis if basis else 0.0, "total": total}
        playable = None if playable is None else bool(playable)
        by_spot.setdefault((kind, spot_id), []).append(
            {"id": cid, "item": key, "playable": playable, "broken": broken, "score": score})
    return [(spot, cs) for spot, cs in by_spot.items() if len(cs) > 1]


def displace_extras(conn, keeper_id, extra_ids):
    """Displace the extra live copies of a spot in favour of its keeper (title-matching R3.5), on a given connection
    (migration 8 owns the transaction): `UPDATE copies SET replaced_by = <keeper> WHERE id IN (<extras>)`, pointing
    `replaced_by` at the keeper that stays live. Mirrors `replace`'s displacement (the row, its checks, its file and
    archive item all stay; only `replaced_by` is set) without minting a new row, since the keeper already exists. Sets
    `replaced_by` only where it is still NULL, so a re-run or a race displaces nothing twice. Setting `replaced_by`
    touches none of the `copies_once` UNIQUE columns, so it cannot clash. Returns the ids it displaced."""
    done = []
    for batch in chunks([i for i in extra_ids if i != keeper_id]):
        marks = ",".join("?" * len(batch))
        conn.execute(f"UPDATE copies SET replaced_by = ? WHERE replaced_by IS NULL AND id IN ({marks})",
                     (keeper_id, *batch))
        done.extend(i for (i,) in conn.execute(
            f"SELECT id FROM copies WHERE replaced_by = ? AND id IN ({marks})", (keeper_id, *batch)))
    return done


def spot_of(conn, copy_id):
    """The spot a copy sits in, `(episode_id, title_id)`, on a given connection; raises KeyError if the copy is
    gone. The trigger reads this to revive the right spot (an episode copy by `episode_id`, a film by `title_id`)."""
    row = conn.execute("SELECT episode_id, title_id FROM copies WHERE id = ?", (copy_id,)).fetchone()
    if row is None:
        raise KeyError(f"no copy {copy_id}")
    return (row[0], row[1])


def revive_spot(conn, *, episode_id=None, title_id=None, exclude_ids=()):
    """Bring a spot's displaced copies back live so the pick reconsiders them (R1.2): clear `replaced_by` on the
    displaced copies of one spot — an episode (by `episode_id`) or a film (`title_id`, and no episode) — except the
    ids in `exclude_ids` (the copy found wrong). Runs on the caller's connection/transaction, like `displace_extras`
    (the caller — the wrongness trigger — owns the transaction and the report log, R1.4). The only new clearer of
    `replaced_by` besides `_delete_title_copies`.

    A revived copy must not clash on the `copies_once` UNIQUE index (R1.3): a candidate is skipped where a live copy
    (`replaced_by IS NULL`) of the same `(media_file_id, title_id, episode_id, season_number, start_s)` already
    exists, rather than erroring. Siblings are distinct files, so a consolidation-displaced sibling never clashes;
    this is a guard, not an expected path. Returns the revived copy ids (sorted)."""
    if (episode_id is None) == (title_id is None):
        raise ValueError("revive_spot needs exactly one of episode_id or title_id")
    if episode_id is not None:
        where, args = "episode_id = ?", (episode_id,)
    else:
        where, args = "title_id = ? AND episode_id IS NULL", (title_id,)
    exclude = set(exclude_ids)
    candidates = [cid for (cid,) in conn.execute(
        f"SELECT id FROM copies WHERE replaced_by IS NOT NULL AND {where} ORDER BY id", args)
        if cid not in exclude]
    revived = []
    for cid in candidates:
        clash = conn.execute(
            "SELECT 1 FROM copies live JOIN copies c ON c.id = ? WHERE live.id != c.id AND live.replaced_by IS NULL "
            "AND live.media_file_id = c.media_file_id AND live.title_id = c.title_id "
            "AND IFNULL(live.episode_id, 0) = IFNULL(c.episode_id, 0) "
            "AND IFNULL(live.season_number, -1) = IFNULL(c.season_number, -1) "
            "AND IFNULL(live.start_s, -1) = IFNULL(c.start_s, -1)", (cid,)).fetchone()
        if clash:
            continue   # a live copy already holds this exact (file, spot): skip, don't clash the index (R1.3)
        conn.execute("UPDATE copies SET replaced_by = NULL WHERE id = ?", (cid,))
        revived.append(cid)
    return sorted(revived)


def live_copies_of_file(file_key):
    """The live copies of a file: `[(copy_id, episode_id, title_id)]` in copy order, for the viewer-reports trigger
    to find the copy a reported file is (a file plays for several titles, so there may be none, one, or several)."""
    conn = connection()
    return [(cid, eid, tid) for cid, eid, tid in conn.execute(
        "SELECT c.id, c.episode_id, c.title_id FROM copies c JOIN media_files f ON f.id = c.media_file_id "
        "JOIN archive_items a ON a.id = f.item_id "
        "WHERE c.replaced_by IS NULL AND a.identifier = ? AND f.file_name = ? ORDER BY c.id", file_key)]


def live_copies_of_item(identifier, conn=None):
    """The live copies (not displaced, not marked wrong) of any file of an archive.org item, each as {id, title_key,
    title_name, kind, season, episode, episode_title, file_name, episode_id, title_id}, for the upload-excludes prompt
    and the marking that follows it."""
    rows = (conn or connection()).execute(
        "SELECT c.id, t.key, t.name, k.name, COALESCE(e.season_number, c.season_number), e.episode_number, e.title, "
        "f.file_name, c.episode_id, c.title_id FROM copies c JOIN titles t ON t.id = c.title_id "
        "JOIN title_kinds k ON k.id = t.kind_id JOIN media_files f ON f.id = c.media_file_id "
        "JOIN archive_items a ON a.id = f.item_id LEFT JOIN episodes e ON e.id = c.episode_id "
        "WHERE a.identifier = ? AND c.replaced_by IS NULL AND c.wrong_reason IS NULL ORDER BY t.name, c.id",
        (identifier,)).fetchall()
    return [{"id": cid, "title_key": key, "title_name": name, "kind": kind, "season": season, "episode": episode,
             "episode_title": episode_title, "file_name": file_name, "episode_id": episode_id, "title_id": title_id}
            for cid, key, name, kind, season, episode, episode_title, file_name, episode_id, title_id in rows]


def placed_dates():
    """{title key: (first, last)}: when each title's earliest and latest copy still in use (not displaced) was placed,
    for the Titles report's Added and Last copy columns."""
    return {key: (first, last) for key, first, last in connection().execute(
        "SELECT t.key, MIN(c.placed_at), MAX(c.placed_at) FROM copies c JOIN titles t ON t.id = c.title_id "
        "WHERE c.replaced_by IS NULL GROUP BY t.key")}


def copy_ids_of_item(conn, identifier):
    """Every copy id of any file of an archive.org item, live or not (so reviving a spot never brings back another
    copy of an upload the owner has excluded)."""
    return {cid for (cid,) in conn.execute(
        "SELECT c.id FROM copies c JOIN media_files f ON f.id = c.media_file_id JOIN archive_items a ON a.id = f.item_id "
        "WHERE a.identifier = ?", (identifier,))}


def _set_wrong(conn, copy_id, why):
    """Mark or clear a copy's `wrong_reason` on a given connection (so a caller can mark + revive in one
    transaction). `why` None clears it. Raises KeyError if the copy is gone."""
    if conn.execute("SELECT 1 FROM copies WHERE id = ?", (copy_id,)).fetchone() is None:
        raise KeyError(f"no copy {copy_id}")
    conn.execute("UPDATE copies SET wrong_reason = ? WHERE id = ?", (why, copy_id))


def mark_wrong(copy_id, why):
    """Mark a copy wrong for its title (R2.1): a copy-level state, distinct from the file-level `broken` (the same
    file may be a correct copy of another title). Excluded from the pick, availability and `held` like an unusable
    copy; the row, its checks and its file stay (reversible)."""
    with transaction() as conn:
        _set_wrong(conn, copy_id, why)


def clear_wrong(copy_id):
    """Undo `mark_wrong` (R2.3): the copy is usable again."""
    with transaction() as conn:
        _set_wrong(conn, copy_id, None)


def set_checks(copy_id, checks, version=CONFIDENCE_VERSION):
    """Record or redo a copy's checks, stamping `confidence_version`."""
    with transaction() as conn:
        if conn.execute("SELECT 1 FROM copies WHERE id = ?", (copy_id,)).fetchone() is None:
            raise KeyError(f"no copy {copy_id}")
        _record_checks(conn, copy_id, checks, version)


def _put_check(conn, copy_id, check):
    kind = id_of(conn, "copy_check_kinds", check["check"])
    conn.execute("DELETE FROM copy_checks WHERE copy_id = ? AND check_id = ?", (copy_id, kind))
    conn.execute("INSERT INTO copy_checks (copy_id, check_id, result, detail) VALUES (?, ?, ?, ?)",
                 (copy_id, kind, check["result"], check.get("detail")))


def set_check(copy_id, check):
    """Record or redo one check of a copy (`{check, result, detail}`), leaving the others and the stamp alone."""
    with transaction() as conn:
        if conn.execute("SELECT 1 FROM copies WHERE id = ?", (copy_id,)).fetchone() is None:
            raise KeyError(f"no copy {copy_id}")
        _put_check(conn, copy_id, check)


def record_link(file_key, playable):
    """Redo the `link` check of every live copy of a file that records one, now the file's link state is `playable`
    (True, False, or None for unknown): a check is redone when its input changes (R3.7). A copy with no link check
    (the import's, until back-filled) is left as it is. Returns how many copies were redone."""
    result = "unknown" if playable is None else "agrees" if playable else "disagrees"
    with transaction() as conn:
        kind = id_of(conn, "copy_check_kinds", "link")
        ids = [i for (i,) in conn.execute(
            "SELECT c.id FROM copies c JOIN media_files f ON f.id = c.media_file_id "
            "JOIN archive_items a ON a.id = f.item_id JOIN copy_checks k ON k.copy_id = c.id AND k.check_id = ? "
            "WHERE c.replaced_by IS NULL AND a.identifier = ? AND f.file_name = ?", (kind, *file_key))]
        for copy_id in ids:
            _put_check(conn, copy_id, {"check": "link", "result": result, "detail": None})
    return len(ids)


def scores(copy_ids):
    """{copy_id: Score} from the `copy_scores` view: `agrees` (a placing check counts for its method's strength),
    `disagrees`, `unknown`, `basis` (checks that could be made), `score` (agrees out of basis, 0 with none) and
    `total` (checks recorded)."""
    conn = connection()
    out = {}
    for batch in chunks(list(dict.fromkeys(copy_ids))):
        for cid, agrees, disagrees, unknown, basis, total in conn.execute(
                "SELECT copy_id, agrees, disagrees, unknown, basis, total FROM copy_scores "
                f"WHERE copy_id IN ({','.join('?' * len(batch))})", batch):
            out[cid] = {"agrees": agrees, "disagrees": disagrees, "unknown": unknown, "basis": basis,
                        "score": agrees / basis if basis else 0.0, "total": total}
    return out


def titles_of_files(file_keys):
    """{file_key: [title key]} for the files with a copy not displaced (the titles a file plays for)."""
    conn = connection()
    out = {}
    for batch in chunks(list(dict.fromkeys(file_keys)), 250):
        marks = ",".join("(?, ?)" for _ in batch)
        args = [part for fk in batch for part in fk]
        for identifier, file_name, key in conn.execute(
                "SELECT a.identifier, f.file_name, t.key FROM copies c JOIN titles t ON t.id = c.title_id "
                "JOIN media_files f ON f.id = c.media_file_id JOIN archive_items a ON a.id = f.item_id "
                f"WHERE c.replaced_by IS NULL AND (a.identifier, f.file_name) IN (VALUES {marks}) ORDER BY t.key",
                args):
            out.setdefault((identifier, file_name), []).append(key)
    return out


def _delete_title_copies(conn, title_id):
    ids = [i for (i,) in conn.execute("SELECT id FROM copies WHERE title_id = ?", (title_id,))]
    for batch in chunks(ids):
        marks = ",".join("?" * len(batch))
        conn.execute(f"UPDATE copies SET replaced_by = NULL WHERE replaced_by IN ({marks})", batch)
        conn.execute(f"DELETE FROM copy_checks WHERE copy_id IN ({marks})", batch)
        conn.execute(f"DELETE FROM copies WHERE id IN ({marks})", batch)


def delete_for_title(key):
    """Remove every copy of a title, displaced ones too (the title is going: see titles.delete)."""
    with transaction() as conn:
        _delete_title_copies(conn, _title_id(conn, key))


def placements(conn=None):
    """{file key: {title, season, number, how, wrong_reason, score}} for every copy not displaced, as the scheduler,
    the site, the shop and the reports read them. `score` is the copy's confidence parts (`agrees`, `disagrees`,
    `basis`, `total`, from the `copy_scores` view), for the readers that rank or filter by it."""
    conn = conn or connection()
    return {key: {"title": title, "season": season, "number": number, "how": how, "wrong_reason": wrong_reason,
                  "score": {"agrees": agrees, "disagrees": disagrees, "basis": basis, "total": total}}
            for key, title, season, number, how, wrong_reason, agrees, disagrees, basis, total in conn.execute(
                "SELECT f.key, t.key, COALESCE(e.season_number, c.season_number), e.episode_number, m.name, "
                "c.wrong_reason, s.agrees, s.disagrees, s.basis, s.total "
                "FROM copies c JOIN media_files f ON f.id = c.media_file_id JOIN titles t ON t.id = c.title_id "
                "LEFT JOIN episodes e ON e.id = c.episode_id JOIN match_methods m ON m.id = c.method_id "
                "JOIN copy_scores s ON s.copy_id = c.id WHERE c.replaced_by IS NULL")}
