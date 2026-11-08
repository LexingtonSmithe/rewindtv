"""The `enrich` command: find one missing piece of what the panel shows for exactly the titles it is given, and save it.
Nothing else: it does not retag, rescore, schedule or build the site, and it chooses neither its titles nor its field.

    enrich LIST --field episode-summary|title-summary|wikipedia-link
    enrich LIST --field F --replace --confirmed NAME
                    replace a value that is already stored: a data-changing run (steering: historic-data-changes), so
                    it is refused unless a confirmed correction is named.

LIST is a flat list of names (the request-list format), normally `data-reports enrichment-gaps --field F`'s. A title on
it that already holds the field is flagged, not skipped or overwritten: the run says "you asked me to enrich ... and
there is data already there", shows the stored value beside what was found, and keeps the stored one. (The source is
still asked, so the two can be compared; the stored value is never fetched again.)

One title at a time, saved as it goes, so a run that is stopped keeps every title it finished and can be run again.
Written after every run (also a stopped one), in the request-list format with the reason as a comment:
reports/function_reports/enrich_not_found.txt (what could not be found) and enrich_held.txt (the held values).
"""
import sys
import time

from ..config import FUNCTION_REPORTS
from ..library.progress import clock, say, step
from ..library.request_list import keys_for, read_list
from ..library.steps import enrich
from ..library.timings import Timings
from ..store import gaps, title_values, titles
from ._run import writing

NOT_FOUND_FILE = FUNCTION_REPORTS / "enrich_not_found.txt"
HELD_FILE = FUNCTION_REPORTS / "enrich_held.txt"
TIMINGS_FILE = FUNCTION_REPORTS / "enrich_timings.tsv"
NOT_FOUND_HEADER = ("# Titles enrich could not find {field} for, with why (re-feedable: `enrich LIST --field {field}`). "
                    "A hand correction in catalogue/corrections/ can supply what is not found.\n")
HELD_HEADER = ("# Titles already holding {field}: the stored value was kept (re-feed with `enrich LIST --field {field} "
               "--replace --confirmed NAME` to replace them).\n")
KINDS = {field: gaps.APPLIES_TO[field] for field in gaps.FIELDS}
COLUMN = gaps.COLUMN


def one_line(text, limit=200):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def find_for_title(field, title):
    """The step's answer for this title and field."""
    return {gaps.EPISODE_SUMMARY: enrich.episode_summaries, gaps.TITLE_SUMMARY: enrich.title_summary,
            gaps.WIKIPEDIA_LINK: enrich.wikipedia_link}[field](title)


def save_field(field, key, title, found, replace):
    """Hand what was found to the owner. Returns ("saved" | "held" | "none", the held entry or None)."""
    if field == gaps.EPISODE_SUMMARY:
        stored = {e["tvmaze_id"]: e["summary"] for e in title.get("episodes", []) if e.get("summary")}
        counts = titles.save_episode_summaries(key, found.value, replace)
        if counts["held"]:
            sample = next(i for i in found.value if stored.get(i))
            return "held", {"stored": f"{counts['held']} episodes already have a summary, e.g. {one_line(stored[sample])}",
                            "found": one_line(found.value[sample])}, counts
        return "saved", None, counts
    column = COLUMN[field]
    stored = title.get(column)
    if field == gaps.WIKIPEDIA_LINK and "wikipedia_link" in title_values.of_title(key):   # (the owner's word stands)
        return "held", {"stored": one_line(stored or "none, set by the owner"), "found": one_line(found.value or
                                                                                                    "(nothing found)")}, None
    if not found.value:
        return ("held", {"stored": one_line(stored), "found": "(nothing found)"}, None) if stored and not replace \
            else ("none", None, None)
    outcome, held_value = titles.save_enrichment(key, column, found.value, replace)
    if outcome == "held":
        return "held", {"stored": one_line(held_value), "found": one_line(found.value)}, None
    return "saved", None, None


def write_lists(field, not_found, held):
    """The two function reports, in the request-list format: a comment for the reason, then the name."""
    NOT_FOUND_FILE.parent.mkdir(parents=True, exist_ok=True)
    NOT_FOUND_FILE.write_text(NOT_FOUND_HEADER.format(field=field) + "".join(
        f"# {name}: {why}\n{name}\n" for name, why in not_found), encoding="utf-8")
    HELD_FILE.write_text(HELD_HEADER.format(field=field) + "".join(
        f"# {name}: stored: {h['stored']}\n# {name}: found: {h['found']}\n{name}\n" for name, h in held),
        encoding="utf-8")


def run(list_path, field, replace=False, confirmed=None):
    """Enrich `field` for the titles of `list_path`. Returns `{"saved", "held", "not_found", "skipped"}`: how many
    titles were filled, held (a value was already there), not found, and not applicable to the field (a film has no
    episodes; a segment needs no summary or link)."""
    if field not in gaps.FIELDS:
        sys.exit(f"No field called {field!r}. It can enrich: {', '.join(gaps.FIELDS)}")
    if replace and not confirmed:
        sys.exit("enrich --replace overwrites values already stored, which changes stored data: it runs only for a "
                 "confirmed correction (steering: historic-data-changes). Name it: --replace --confirmed NAME")
    names = titles.names()
    wanted, missing = keys_for(read_list(list_path), names)
    if missing:
        say(f"Not in the catalogue, skipped ({len(missing)}): " + ", ".join(missing))
    if replace:
        say(f"Confirmed correction {confirmed!r}: replacing {field} on up to {len(wanted)} titles")
    counts = {"saved": 0, "held": 0, "not_found": 0, "skipped": 0}
    not_found, held, sources, started = [], [], {}, time.monotonic()
    episodes = {"saved": 0, "held": 0}
    timings = Timings("enrich", TIMINGS_FILE)
    with writing("enrich"):
        try:
            for i, key in enumerate(wanted, 1):
                title = titles.title(key)
                if title is None:   # named in the list but gone from the catalogue since names() was read; skip it
                    counts["skipped"] += 1
                    say(f"  {key}: no longer in the catalogue, skipped")
                    continue
                name = title["name"]
                if title["kind"] not in KINDS[field]:
                    counts["skipped"] += 1
                    say(f"  {name}: a {title['kind']} has no {field}, skipped")
                    continue
                with timings.timed(name) as times, step(f"Enriching {i}/{len(wanted)} {name}", quiet=len(wanted) == 1):
                    found = find_for_title(field, title)
                    outcome, entry, detail = save_field(field, key, title, found, replace)
                    times["status"] = outcome if found.value or outcome == "held" else "not found"
                if outcome == "held":
                    counts["held"] += 1
                    held.append((name, entry))
                    say(f"  You asked me to enrich {name} {field} and there is data already there: kept "
                        f"({entry['stored']}); found: {entry['found']}")
                if found.value:
                    sources[found.source] = sources.get(found.source, 0) + 1
                    if outcome == "saved":
                        counts["saved"] += 1
                    if detail:
                        episodes["saved"] += detail["saved"]
                        episodes["held"] += detail["held"]
                        if detail["unmatched"]:
                            say(f"  {name}: {detail['unmatched']} TVmaze episodes are not among its stored episodes")
                else:
                    counts["not_found"] += outcome != "held"
                    if outcome != "held":
                        not_found.append((name, found.why))
        finally:   # (a stopped run still says what it did; each finished title is already saved)
            write_lists(field, not_found, held)
    where = ", ".join(f"{n} from {s}" for s, n in sorted(sources.items()))
    say(f"Enriched {field} for {len(wanted)} titles in {clock(time.monotonic() - started)}: {counts['saved']} saved"
        + (f" ({where})" if where else "") + f", {counts['held']} held (value kept), {counts['not_found']} not found"
        + (f", {counts['skipped']} not applicable" if counts["skipped"] else ""))
    if field == gaps.EPISODE_SUMMARY:
        say(f"Episodes: {episodes['saved']:,} summaries saved, {episodes['held']:,} already had one (kept)")
    say(f"Not found -> {NOT_FOUND_FILE}\nHeld -> {HELD_FILE}")
    timings.slowest()
    return counts
