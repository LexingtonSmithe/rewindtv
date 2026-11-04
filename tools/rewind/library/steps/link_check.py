"""Checking that a video still loads. archive.org has the odd bad day, so a failure is counted, not believed: a 4xx
(it isn't there) drops the file at once, anything else drops it only on the third failure over separate runs, and a
file that loads clears the count. "Dropped" is the file's `playable = false`: availability is a view, so the titles
that held it lose it at once."""
from datetime import datetime, timedelta, timezone

from ..sources.archive import probe_link

RECHECK_DAYS = 14         # how often a playable video's link is checked again
LINK_CHECKS_AT_ONCE = 4   # each is a 1 KB request, but there are thousands: a few at a time, politely
FAILS_TO_DROP = 3


def stale_before(now=None):
    """The time before which a confirmed link is checked again (ISO, UTC, to the second)."""
    now = now or datetime.now(timezone.utc)
    return (now - timedelta(days=RECHECK_DAYS)).replace(microsecond=0).isoformat()


def is_due(f, stale):
    """Never confirmed playable, or last checked before `stale`."""
    return f["playable"] is not True or not f["checked_at"] or f["checked_at"] < stale


def check(f, checked_at, probe=probe_link):
    """Check one file (a MediaFile; `probe(identifier, file_name)` says "ok", "gone" or "failed"). Returns its new
    link state {playable, checked_at, fail_count, dropped}: `playable` is unchanged by a failure that doesn't drop it."""
    result = probe(f["identifier"], f["file_name"])
    if result == "ok":
        return {"playable": True, "checked_at": checked_at, "fail_count": 0, "dropped": False}
    fails = (f.get("fail_count") or 0) + 1
    dropped = result == "gone" or fails >= FAILS_TO_DROP
    return {"playable": False if dropped else f["playable"], "checked_at": checked_at, "fail_count": fails,
            "dropped": dropped}
