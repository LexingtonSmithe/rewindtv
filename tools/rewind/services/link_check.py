"""The `link-check` command: keep the stored copies' link checks up. A file is due when it has never been confirmed
playable, or was last checked more than RECHECK_DAYS ago. A 4xx drops it; anything else counts a failure, and the
third failure over separate runs drops it. With no list it checks every due file (adverts, tapes, films and episodes
alike); with a list of names, only the due files of those titles.

It is polite (a few checks at once, 1 KB each), saved as it goes and stoppable, and changes only the files' link
state. Availability is a view, so a title whose episode loses its only working copy shows it at once; the titles
left with nothing to play are listed in reports/function_reports/link_check_lost.txt.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from ..config import FUNCTION_REPORTS
from ..library.progress import say, step
from ..library.request_list import keys_for, read_list
from ..library.steps import link_check
from ..library.timings import Timings
from ..store import archive, availability, copies, titles
from ._run import writing

LOST_FILE = FUNCTION_REPORTS / "link_check_lost.txt"
TIMINGS_FILE = FUNCTION_REPORTS / "link_check_timings.tsv"
LOST_HEADER = ("# Titles left with nothing that plays after a link check (re-feedable: `request LIST --source "
               "recheck`).\n")


def files_of(list_path):
    """The file keys of the copies of the titles on a list of names, and the names not found."""
    names = titles.names()
    keys, missing = keys_for(read_list(list_path), names)
    files = {c["file_key"] for held in copies.of_titles(keys).values() for c in held}
    return sorted(files), missing


def run(list_path=None, probe=None, now=None):
    """Check the due files (of the list's titles, when given). `probe(identifier, file_name)` is the check itself
    ("ok", "gone" or "failed"): archive.org's, unless a test gives another. Returns {"checked", "playable",
    "dropped", "failing"}: how many files were checked, loaded, were newly dropped, and failed without being dropped
    yet."""
    only, missing = (None, []) if list_path is None else files_of(list_path)
    if missing:
        say(f"Not in the catalogue, skipped ({len(missing)}): " + ", ".join(missing))
    probe = probe or link_check.probe_link
    counts = {"checked": 0, "playable": 0, "dropped": 0, "failing": 0}
    with writing("link-check"):
        at = (now or datetime.now(timezone.utc)).replace(microsecond=0).isoformat()
        due = archive.files_due_link_check(link_check.stale_before(now), only=only)
        say(f"{len(due)} video links due")
        holders = copies.titles_of_files([(f["identifier"], f["file_name"]) for f in due])
        involved = sorted({k for ks in holders.values() for k in ks})
        before = availability.of_titles(involved)
        timings = Timings("link-check", TIMINGS_FILE)
        with timings.timed(f"{len(due)} files") as times, step("Checking links") as s:
            s.count(len(due), "links")
            with ThreadPoolExecutor(link_check.LINK_CHECKS_AT_ONCE) as pool:
                results = pool.map(lambda f: (f, link_check.check(f, at, probe)), due)
                for f, state in results:   # saved as it goes: a run stopped here keeps the checks it made
                    key = (f["identifier"], f["file_name"])
                    archive.set_link_state(key, state["playable"], state["checked_at"], state["fail_count"])
                    copies.record_link(key, state["playable"])   # (the copies' link check follows the file)
                    counts["checked"] += 1
                    if state["playable"] is True:
                        counts["playable"] += 1
                    elif state["dropped"] and f["playable"] is not False:
                        counts["dropped"] += 1
                    elif state["fail_count"] > (f.get("fail_count") or 0):
                        counts["failing"] += 1
                    s.tick()
            times["status"], times["copies"] = "checked", len(due)
        after = availability.of_titles(involved)
    lost = [k for k in involved if before.get(k, {}).get("available") and not after.get(k, {}).get("available")]
    if lost:
        names = titles.names()
        LOST_FILE.parent.mkdir(parents=True, exist_ok=True)
        LOST_FILE.write_text(LOST_HEADER + "".join(f"{names[k]}\n" for k in lost), encoding="utf-8")
        say(f"{len(lost)} titles have nothing left to play -> {LOST_FILE}")
    say(f"Checked {counts['checked']}: {counts['playable']} load, {counts['dropped']} dropped, "
        f"{counts['failing']} failing but kept (3 strikes)")
    return counts

