"""The `cast` command (teletext-games R14, design 10.3): who was in exactly the titles it's given, from TMDB, saved
title by title. Nothing else: `quiz` makes No Signal's actors from it.

    cast LIST | --keys K…

LIST is a flat list of names (the request-list format), normally `data-reports cast-missing`'s. For each show or film
with a TMDB id: its top-billed cast (a film's credits, a show's whole run's), up to TOP, replacing what was held. A
title with no TMDB id, or of another kind, is noted and skipped; TMDB out of reach is noted and the run carries on.
TMDB's answers are cached for good, so a re-run asks nothing again. The report (reports/function_reports/cast.txt) is
written however the run ends.
"""
import time
from collections import Counter
from datetime import datetime, timezone

from ..config import FUNCTION_REPORTS
from ..library.progress import clock, say
from ..library.request_list import keys_for, read_list
from ..library.sources import tmdb
from ..library.sources.fetch import Unavailable
from ..store import cast as store
from ..store import titles
from ..store.connect import transaction
from ._run import writing

REPORT = FUNCTION_REPORTS / "cast.txt"
TOP = 10   # the cast kept per title


def people_of(title, films=tmdb.tmdb_credits, shows=tmdb.tmdb_tv_cast):
    """A title's top-billed cast, [{name, episodes?}], from TMDB (cached); None if TMDB has nothing. Raises
    Unavailable when TMDB can't be asked now."""
    if title["kind"] == "film":
        found = films(title["tmdb_id"])
        return [{"name": n} for n in (found or {}).get("cast", [])][:TOP] if found else None
    found = shows(title["tmdb_id"])
    return list((found or {}).get("cast", []))[:TOP] if found else None


def run(list_path=None, keys=None, films=tmdb.tmdb_credits, shows=tmdb.tmdb_tv_cast, now=None):
    """Look up the cast of the titles named. `films`/`shows` stand in for TMDB in tests. Returns a Counter of what
    happened (saved, none, no id, not a show or film, unavailable, not held)."""
    if not list_path and not keys:
        raise SystemExit("cast needs the titles to look up: a LIST (see data-reports cast-missing) or --keys")
    if keys:
        wanted, missing = list(dict.fromkeys(keys)), []
    else:
        wanted, missing = keys_for(read_list(list_path), titles.names())
    if missing:
        say(f"Not in the catalogue, skipped ({len(missing)}): " + ", ".join(missing))
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    counts, notes, started = Counter(), [], time.monotonic()
    try:
        with writing("cast"):
            held = titles.titles(wanted)
            for i, key in enumerate(wanted, 1):
                t = held.get(key)
                if t is None:
                    counts["not held"] += 1
                    notes.append(f"{key}: not in the catalogue")
                    continue
                if t["kind"] not in ("show", "film"):
                    counts["not a show or film"] += 1
                    continue
                if not t.get("tmdb_id"):
                    counts["no TMDB id"] += 1
                    notes.append(f"{t['name']}: no TMDB id")
                    continue
                try:
                    people = people_of(t, films, shows)   # (network, outside any transaction)
                except Unavailable as e:
                    counts["unavailable"] += 1
                    notes.append(f"{t['name']}: TMDB out of reach ({e}); run again")
                    continue
                with transaction() as conn:
                    n = store.save(conn, key, people or [], stamp)
                counts["saved" if n else "none on TMDB"] += 1
                if i % 100 == 0:
                    say(f"Cast {i}/{len(wanted)}")
    finally:
        _report(len(wanted), counts, notes, stamp)
    say(f"Cast for {len(wanted)} titles in {clock(time.monotonic() - started)}: "
        + ", ".join(f"{n} {what}" for what, n in sorted(counts.items())) + f" -> {REPORT}")
    return counts


def _report(asked, counts, notes, stamp):
    lines = [f"cast: {asked} titles asked", f"Run {stamp}", ""]
    lines += [f"{what}: {n}" for what, n in sorted(counts.items())]
    if notes:
        lines += ["", *notes]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
