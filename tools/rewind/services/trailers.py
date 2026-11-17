"""The `trailers` command (rewind-video phase 2, design 3): find film trailers on archive.org for the years it's given,
and keep the ones of their era for Rewind Video's pre-roll. Nothing else: `loudness` measures them, `vhs-schedule`
puts them in the pool, and the owner deploys.

For each year (the list in), one search; then for each upload, one at a time:

1. screened: the owner's excluded uploads, uploads already held as trailers, and uploads already held as anything
   else (a trailer search never rewrites a film's or a show's upload) are left alone;
2. classified (`library.trailers.classify_trailer`): a trailer a video file, or why not;
3. each trailer matched to the TMDB film it advertises (`resolve.choose_tmdb_film`) and rated
   (`library.trailers.rate`);
4. link-checked, outside any transaction; one that doesn't play is left out;
5. saved in one transaction: the upload and its files (kind `trailer`, loudness not yet measured) and a `trailers`
   row each.

What it kept and turned away goes to reports/function_reports/trailers.txt. archive.org has the odd bad minute: a
search or an upload that can't be fetched is noted as failed and the run carries on, and the report is written however
the run ends. Running it again picks up what failed (it leaves alone what it already holds).
"""
import http.client
import urllib.error
from datetime import datetime, timezone

from ..config import FUNCTION_REPORTS
from ..library import catalogue
from ..library import trailers as rules
from ..library.progress import say
from ..library.sources.archive import item_metadata, probe_link
from ..library.sources.tmdb import tmdb_movie, tmdb_search_movie
from ..library.steps.find import find_trailers
from ..library.steps.link_check import check
from ..library.steps.resolve import choose_tmdb_film
from ..library.text import as_list, strip_html
from ..store import archive, upload_excludes
from ..store import trailers as store
from ..store.connect import transaction
from ._run import writing

REPORT = FUNCTION_REPORTS / "trailers.txt"
RECHECK_REPORT = FUNCTION_REPORTS / "trailers_recheck.txt"
# What a source can throw when archive.org or TMDB doesn't answer: the upload (or year) is failed, the run goes on
FETCH_FAILED = (urllib.error.URLError, OSError, http.client.HTTPException, ValueError, KeyError)


def parse_years(text):
    """'1985-2010' or '1997' -> the years, in order. Anything else is refused."""
    text = str(text).strip()
    try:
        first, _, last = text.partition("-")
        lo, hi = int(first), int(last or first)
    except ValueError:
        raise ValueError(f"--years takes a year or a range, like 1997 or 1985-2010, not {text!r}") from None
    if not 1900 <= lo <= hi <= 2100:
        raise ValueError(f"--years must run forwards, between 1900 and 2100: {text!r}")
    return list(range(lo, hi + 1))


def _text(v):
    return strip_html(" ".join(str(x) for x in as_list(v)))


def _first(v):
    """The first of a metadata field archive.org may give as one value or a list ("date": ["2002", "2002-05-01"])."""
    values = [str(x) for x in as_list(v) if x not in (None, "")]
    return values[0] if values else None


def _held_otherwise(identifier):
    """Whether an upload is held as something other than a trailer: classified (ok, or turned away) by another
    retrieval. One only fetched and not yet classified ("not classified": its metadata kept by a look, a trailer run's
    included) isn't held, so a trailer run can still take it."""
    held = archive.item(identifier)
    return bool(held) and not (held["status"] == "rejected" and held["reason"] == "not classified")


def run(years, *, find=find_trailers, metadata=item_metadata, search=tmdb_search_movie, details=tmdb_movie,
        probe=probe_link, now=None):
    """Find and keep the trailers dated `years`. The sources are passed in so the tests can stand in for them.
    Returns {"kept": [...], "turned away": [...], "failed": [...], "left": [...]}, each a line for the report."""
    now = now or datetime.now(timezone.utc)
    stamp = now.isoformat(timespec="seconds")
    log = {"kept": [], "turned away": [], "failed": [], "left": []}
    try:
        with writing("trailers"):
            excluded = upload_excludes.reasons()
            held_trailers = store.identifiers()
            held = {t["tmdb"]: t["rating"] for t in catalogue.titles(kind="film")
                    if t.get("tmdb") and t.get("rating")}
            for year in years:
                try:
                    hits = find(year)
                except FETCH_FAILED as e:
                    log["failed"].append(f"the search for {year}: {e}")
                    say(f"Trailers dated {year}: the search failed ({e}); run again for this year")
                    continue
                say(f"Trailers dated {year}: {len(hits)} uploads to look at")
                for identifier, found_title in hits.items():
                    why = ("excluded by you" if identifier in excluded else "already held as a trailer"
                           if identifier in held_trailers else "already held as another upload"
                           if _held_otherwise(identifier) else None)
                    if why:
                        log["left"].append(f"{identifier}: {why}")
                        continue
                    try:
                        _one(identifier, found_title, held, metadata, search, details, probe, stamp, log)
                    except FETCH_FAILED as e:
                        log["failed"].append(f"{identifier}: couldn't be fetched ({e})")
                        continue
                    held_trailers.add(identifier)
    finally:
        _report(years, log, stamp)   # (however the run ends, Ctrl+C included)
    say(f"Trailers: {len(log['kept'])} kept, {len(log['turned away'])} turned away, {len(log['failed'])} failed "
        f"(run again for those), {len(log['left'])} left alone -> {REPORT}")
    return log


def _one(identifier, found_title, held, metadata, search, details, probe, stamp, log):
    """One upload, from its metadata to saved (or turned away, with why)."""
    meta = metadata(identifier)
    md, files = meta.get("metadata", {}), meta.get("files", [])
    title = _text(md.get("title")) or found_title
    desc = _text(md.get("description"))
    found = rules.classify_trailer(identifier, md, files, title, desc)
    if isinstance(found, str):
        log["turned away"].append(f"{identifier}: {found} ({title})")
        return
    keep = []
    for t in found:
        tmdb_id = _film_on_tmdb(t, search)
        if tmdb_id is None:
            log["turned away"].append(f"{identifier}/{t['file']}: no film called {t['film']} ({t['year']}) on TMDB")
            continue
        rating, source = rules.rate(tmdb_id, held, details)
        state = check({"identifier": identifier, "file_name": t["file"], "playable": None, "fail_count": 0}, stamp,
                      probe=probe)
        if not state["playable"]:
            log["turned away"].append(f"{identifier}/{t['file']}: doesn't play")
            continue
        keep.append((t, tmdb_id, rating, source))
    if not keep:
        return
    item = {"identifier": identifier, "title": title, "description": desc[:4000], "date": _first(md.get("date")),
            "year": rules.year_of(md), "region": None,
            "added_at": _first(md.get("addeddate")) or _first(md.get("publicdate")),
            "status": "ok", "reason": None, "recorded_from": None}
    rows = [{"identifier": identifier, "file_name": t["file"], "kind": "trailer", "title": t["label"], "year": t["year"],
             "duration": t["length"], "chapters": [], "timing": None, "nudity": None, "playable": True,
             "checked_at": stamp, "fail_count": 0, "language": "English"} for t, *_ in keep]
    with transaction() as conn:
        ids = archive.save_classified_in(conn, item, rows)
        for t, tmdb_id, rating, source in keep:
            store.save(conn, ids[t["file"]], t["film"], t["year"], rating, source, film_tmdb_id=tmdb_id)
    for t, tmdb_id, rating, source in keep:
        log["kept"].append(f"{identifier}/{t['file']}: {t['film']} ({t['year']}) tmdb:{tmdb_id}, rated {rating} "
                           f"({source})")


class TmdbUnreachable(OSError):
    """TMDB didn't answer (or there's no key): the upload is failed, to be tried again, never kept unmatched."""


def _film_on_tmdb(t, search):
    """The TMDB film a trailer advertises, or None: a trailer is kept only for a film TMDB knows (owner, 12 Nov 2026:
    what matched none was mostly games, demos and promotions)."""
    for name in rules.names_of(t["film"]):
        try:
            tmdb_id, _how = choose_tmdb_film(name, t["year"], search=search)
        except Exception as e:   # (no key, or TMDB down: say so rather than guess)
            raise TmdbUnreachable(f"TMDB: {e}") from e
        if tmdb_id is not None:
            return tmdb_id
    return None


def recheck(apply=False, *, search=tmdb_search_movie, details=tmdb_movie, now=None):
    """Judge the trailers already held again by today's rules (a correction of stored data: steering
    historic-data-changes), from the archive.org metadata kept with each upload, so archive.org isn't asked again. Each
    is kept as it is, changed (a better film match or rating), or removed (not a film's trailer, or no film on TMDB).
    Without `apply` it only writes the plan (RECHECK_REPORT) and changes nothing; with it, each upload's changes are
    one transaction, and a removed trailer's file goes too (so `loudness` doesn't measure it), its upload turned away
    with why once it has no files left. Returns the plan."""
    stamp = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    plan = {"kept": [], "changed": [], "removed": [], "unjudged": []}
    with writing("trailers"):
        held_films = {t["tmdb"]: t["rating"] for t in catalogue.titles(kind="film")
                      if t.get("tmdb") and t.get("rating")}
        by_upload = {}
        for row in store.held():
            by_upload.setdefault(row["identifier"], []).append(row)
        say(f"Rechecking {sum(map(len, by_upload.values()))} trailers in {len(by_upload)} uploads"
            + ("" if apply else " (plan only: nothing will change)"))
        for identifier, rows in by_upload.items():
            try:
                decisions = _judge(identifier, rows, held_films, search, details)
            except TmdbUnreachable as e:
                plan["unjudged"] += [f"{identifier}/{r['file']}: {e}" for r in rows]
                continue
            for kind, row, after, why in decisions:
                plan[kind].append(_line(kind, row, after, why))
            if apply:
                _apply(identifier, decisions)
        _recheck_report(plan, apply, stamp)
    say(f"Recheck: {len(plan['kept'])} kept, {len(plan['changed'])} changed, {len(plan['removed'])} removed, "
        f"{len(plan['unjudged'])} not judged -> {RECHECK_REPORT}"
        + ("" if apply else "\nNothing has changed. Read the plan, then run again with --yes to apply it."))
    return plan


def _judge(identifier, rows, held_films, search, details):
    """[(kept | changed | removed | unjudged, row, after, why)] for one upload's held trailers."""
    meta = archive.raw_metadata(identifier)
    if not meta:
        return [("unjudged", r, None, "no archive.org details kept") for r in rows]
    md, files = meta.get("metadata", {}), meta.get("files", [])
    title, desc = _text(md.get("title")), _text(md.get("description"))
    found = rules.classify_trailer(identifier, md, files, title, desc)
    out = []
    for row in rows:
        if isinstance(found, str):
            out.append(("removed", row, None, found))
            continue
        t = next((x for x in found if x["file"] == row["file"]), None)
        if t is None:
            out.append(("removed", row, None, "not a film's trailer by today's rules"))
            continue
        tmdb_id = _film_on_tmdb(t, search)
        if tmdb_id is None:
            out.append(("removed", row, None, f"no film called {t['film']} ({t['year']}) on TMDB"))
            continue
        rating, source = rules.rate(tmdb_id, held_films, details)
        after = {"film_name": t["film"], "film_year": t["year"], "film_tmdb_id": tmdb_id, "rating": rating,
                 "rating_source": source}
        same = all(row[k] == v for k, v in after.items())
        out.append(("kept" if same else "changed", row, after, None))
    return out


def _apply(identifier, decisions):
    removed = [row["media_file_id"] for kind, row, _, _ in decisions if kind == "removed"]
    with transaction() as conn:
        for kind, row, after, _ in decisions:
            if kind == "changed":
                store.save(conn, row["media_file_id"], after["film_name"], after["film_year"], after["rating"],
                           after["rating_source"], film_tmdb_id=after["film_tmdb_id"])
            elif kind == "removed":
                store.delete(conn, row["media_file_id"])
        archive.drop_unused_files(conn, removed)
        why = next((w for kind, _, _, w in decisions if kind == "removed"), None)
        if why:
            archive.reject_if_empty(conn, identifier, f"not a film trailer: {why}")


def _line(kind, row, after, why):
    before = f"{row['film_name']} ({row['film_year']}) tmdb:{row['film_tmdb_id']}, {row['rating']} ({row['rating_source']})"
    where = f"{row['identifier']}/{row['file']}"
    if kind == "changed":
        return (f"{where}: {before} -> {after['film_name']} ({after['film_year']}) tmdb:{after['film_tmdb_id']}, "
                f"{after['rating']} ({after['rating_source']})")
    if kind == "removed" or kind == "unjudged":
        return f"{where}: {before}: {why}"
    return f"{where}: {before}"


def _recheck_report(plan, apply, stamp):
    head = "trailers --recheck --yes (applied)" if apply else "trailers --recheck (plan only: nothing changed)"
    lines = [f"{head}, {stamp}", ""]
    for section in ("removed", "changed", "unjudged", "kept"):
        lines += [f"{section.capitalize()} ({len(plan[section])}):", *(f"  {x}" for x in plan[section]), ""]
    RECHECK_REPORT.parent.mkdir(parents=True, exist_ok=True)
    RECHECK_REPORT.write_text("\n".join(lines), encoding="utf-8")


def _report(years, log, stamp):
    span = f"{years[0]}-{years[-1]}" if len(years) > 1 else str(years[0])
    lines = [f"trailers --years {span}, {stamp}", ""]
    for section in ("kept", "turned away", "failed", "left"):
        lines += [f"{section.capitalize()} ({len(log[section])}):", *(f"  {x}" for x in log[section]), ""]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines), encoding="utf-8")
